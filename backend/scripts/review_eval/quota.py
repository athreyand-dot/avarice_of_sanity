"""Test-only Groq transport and a durable, single-process quota ledger."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from math import ceil
from pathlib import Path

import httpx


GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
RATE_HEADERS = (
    "retry-after", "x-ratelimit-limit-requests", "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-requests", "x-ratelimit-remaining-tokens",
    "x-ratelimit-reset-requests", "x-ratelimit-reset-tokens",
)
LIMITS = ("rpm", "rpd", "tpm", "tpd")
SPLIT_LIMITS = ("itpm", "otpm")
QWEN_VISION_MODEL = "qwen/qwen3.8-27b"


class QuotaStop(RuntimeError):
    """An interruption that should leave the current case eligible for resumption."""


class RequestTooLarge(QuotaStop):
    def __init__(self, metric: str, reserved: int, limit: int) -> None:
        self.details = {"metric": metric, "reserved_tokens": reserved, "verified_limit": limit}
        super().__init__(f"Request reserves {reserved:,} tokens against the verified {metric.upper()} limit of {limit:,}.")


def read_eligibility(path: Path | None, models: set[str]) -> tuple[dict | None, str | None]:
    if path is None:
        return None, "Free-plan eligibility for the organization and project that issued the process key is unverified."
    if any(part.casefold() == ".env" or part.casefold().startswith(".env.") for part in path.parts):
        return None, "Supply a nonsecret eligibility JSON file."
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        checked = datetime.fromisoformat(data["checked_at"])
        age = datetime.now(timezone.utc) - checked
        limits = data["model_limits"]
        valid_limits = all(
            all(type(limits[model][key]) is int and limits[model][key] > 0 for key in LIMITS)
            and all(
                type(limits[model][key]) is int and limits[model][key] > 0
                for key in SPLIT_LIMITS if key in limits[model]
            )
            for model in models
        )
        if (
            data["plan"] == "Free"
            and data["process_key_matches_project"] is True
            and data["verified_in_console"] is True
            and all(
                isinstance(data[field], str) and data[field].strip()
                and not data[field].strip().upper().startswith("YOUR_")
                for field in ("organization", "project")
            )
            and timedelta(0) <= age <= timedelta(hours=24)
            and valid_limits
        ):
            return {key: {k: limits[key][k] for k in (*LIMITS, *SPLIT_LIMITS) if k in limits[key]}
                    for key in models}, None
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None, "Free-plan attestation is incomplete, expired, or missing exact limits for a configured model."


@contextmanager
def exclusive_run(path: Path):
    """A crash releases the OS lock even if the lock file persists."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if handle.seek(0, 2) == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RuntimeError("Another evaluation is using this run or quota ledger.") from exc
        else:
            import fcntl

            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RuntimeError("Another evaluation is using this run or quota ledger.") from exc
        yield


def reset_seconds(header: str | None) -> float | None:
    if not header:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", header):
        return float(header)
    parts = re.findall(r"(\d+(?:\.\d+)?)(ms|[dhms])", header)
    if not parts or "".join(value + unit for value, unit in parts) != header:
        return None
    units = {"d": 86400, "h": 3600, "m": 60, "s": 1, "ms": 0.001}
    return sum(float(value) * units[unit] for value, unit in parts)


def retry_after_seconds(header: str | None, observed_at: float) -> float:
    numeric = reset_seconds(header)
    if numeric is not None:
        return numeric
    if header:
        try:
            return max(0.0, parsedate_to_datetime(header).timestamp() - observed_at)
        except (TypeError, ValueError, OverflowError, OSError):
            pass
    return 0.0


def number(value: object) -> int | None:
    try:
        return int(value) if isinstance(value, str) and value.isdecimal() else None
    except ValueError:
        return None


@lru_cache(maxsize=8)
def load_tokenizer(path: str):
    from tokenizers import Tokenizer

    return Tokenizer.from_file(path)


def estimate_payload(payload: dict, options: dict) -> tuple[int, int, str, int]:
    # Pad the text count for chat framing. Groq charges image tokens separately.
    messages = []
    images = 0
    for message in payload["messages"]:
        content = message["content"]
        if isinstance(content, str):
            messages.append(content)
        else:
            for item in content:
                if item["type"] == "image_url":
                    images += 1
                else:
                    messages.append(item["text"])
    response_format = payload.get("response_format") or {}
    if response_format.get("type") == "json_schema":
        # Reserve for a possible server-side grammar prompt as well as the visible messages.
        messages.append(json.dumps(response_format["json_schema"], separators=(",", ":"), ensure_ascii=True))
    tokenizer_file = options["tokenizer_files"].get(payload["model"])
    framing = options["prompt_token_overhead"]
    if tokenizer_file:
        tokenizer = load_tokenizer(tokenizer_file)
        text_tokens = sum(len(tokenizer.encode(content, add_special_tokens=False).ids) for content in messages)
        method = "model_tokenizer_with_framing_allowance"
        if (
            payload["model"] == QWEN_VISION_MODEL and payload.get("reasoning_effort") == "none"
            and [message["role"] for message in payload["messages"]] == ["system", "user"]
            and not payload.get("tools")
        ):
            # Allow 48 tokens for the short, no-tools Qwen chat template and server framing.
            framing = min(framing, 48)
    else:
        message_bytes = sum(len(content.encode("utf-8")) for content in messages)
        # Use a tighter byte ratio for the JSON-heavy evaluation messages.
        text_tokens = ceil(message_bytes / min(options["input_bytes_per_token"], 3))
        method = "conservative_utf8_estimate"
    input_tokens = framing + text_tokens + images * options["vision_input_reservation"]
    return input_tokens, payload["max_completion_tokens"], method, framing


class QuotaLedger:
    def __init__(self, path: Path, limits: dict, options: dict) -> None:
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.limits = limits
        self.options = options
        with self.db:
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS attempts (
                    id INTEGER PRIMARY KEY, sent_at REAL NOT NULL, model TEXT NOT NULL,
                    input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL
                )
            """)
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS rate_state (
                    model TEXT PRIMARY KEY, observed_at REAL NOT NULL, headers TEXT NOT NULL
                )
            """)
            self.db.execute("DELETE FROM attempts WHERE sent_at < ?", (time.time() - 86400,))

    def close(self) -> None:
        self.db.close()

    def scheduling_limit(self, hard_limit: int, reservation: int = 1) -> int:
        buffer = self.options.get("safety_buffer_percent", 10)
        return max(reservation, hard_limit * (100 - buffer) // 100)

    def reserve(self, model: str, inputs: int, outputs: int) -> int:
        now = time.time()
        minute = now - 60
        day = now - 86400
        limits = self.limits[model].copy()
        observed = self.db.execute(
            "SELECT observed_at, headers FROM rate_state WHERE model = ?", (model,),
        ).fetchone()
        headers = json.loads(observed[1]) if observed else {}
        for limit, kind in (("rpd", "requests"), ("tpm", "tokens")):
            upstream = number(headers.get(f"x-ratelimit-limit-{kind}"))
            if upstream is not None and upstream > 0:
                limits[limit] = min(limits[limit], upstream)
        rows = self.db.execute(
            "SELECT sent_at, model, input_tokens, output_tokens FROM attempts WHERE sent_at >= ?",
            (day,),
        ).fetchall()
        by_model = [row for row in rows if row[1] == model]
        recent = [row for row in by_model if row[0] >= minute]
        total = inputs + outputs
        for key, reservation in (("tpm", total), ("tpd", total), ("itpm", inputs), ("otpm", outputs)):
            if key in limits and reservation > limits[key]:
                raise RequestTooLarge(key, reservation, limits[key])
        scheduled = {
            key: self.scheduling_limit(hard, reservation)
            for key, reservation in (("rpm", 1), ("rpd", 1), ("tpm", total),
                                     ("tpd", total), ("itpm", inputs), ("otpm", outputs))
            if (hard := limits.get(key)) is not None
        }
        if (
            len(rows) >= self.options["max_calls_per_window"]
            or sum(row[2] + row[3] for row in rows) + total > self.options["max_tokens_per_window"]
            or len(by_model) >= scheduled["rpd"]
            or sum(row[2] + row[3] for row in by_model) + total > scheduled["tpd"]
        ):
            raise QuotaStop(f"A rolling 24-hour request or token budget is exhausted for {model} or the evaluation.")

        waits = []
        if recent and (
            len(recent) >= scheduled["rpm"]
            or sum(row[2] + row[3] for row in recent) + total > scheduled["tpm"]
            or sum(row[2] for row in recent) + inputs > scheduled.get("itpm", float("inf"))
            or sum(row[3] for row in recent) + outputs > scheduled.get("otpm", float("inf"))
        ):
            waits.append(min(row[0] for row in recent) + 60 - now)
        if observed:
            observed_at, _ = observed
            delay = retry_after_seconds(headers.get("retry-after"), observed_at)
            if observed_at + delay > now:
                waits.append(observed_at + delay - now)
            for kind, key, cost, fallback_reset in (
                ("requests", "rpd", 1, 86400), ("tokens", "tpm", total, 60),
            ):
                remaining = number(headers.get(f"x-ratelimit-remaining-{kind}"))
                reset = reset_seconds(headers.get(f"x-ratelimit-reset-{kind}"))
                until = observed_at + (fallback_reset if reset is None else reset)
                hard = limits[key]
                required = min(hard, cost + hard - self.scheduling_limit(hard))
                if remaining is not None and remaining < required and until > now:
                    waits.append(until - now)
        if waits:
            return -max(waits)

        with self.db:
            return self.db.execute(
                "INSERT INTO attempts (sent_at, model, input_tokens, output_tokens) VALUES (?, ?, ?, ?)",
                (now, model, inputs, outputs),
            ).lastrowid

    def record(
        self, attempt: int, model: str, headers: dict, usage: dict | None, status: int,
        *, tokens_rejected: bool = False,
    ) -> None:
        with self.db:
            if headers:
                self.db.execute(
                    "INSERT OR REPLACE INTO rate_state VALUES (?, ?, ?)",
                    (model, time.time(), json.dumps(headers)),
                )
            if usage is not None:
                self.db.execute(
                    "UPDATE attempts SET input_tokens = ?, output_tokens = ? WHERE id = ?",
                    (usage["input_tokens"], usage["output_tokens"], attempt),
                )
            elif status == 429 or tokens_rejected:
                self.db.execute(
                    "UPDATE attempts SET input_tokens = 0, output_tokens = 0 WHERE id = ?", (attempt,),
                )


def extract_response(response: httpx.Response) -> tuple[dict | None, str | None, str | None]:
    try:
        data = response.json()
        if not isinstance(data, dict):
            return None, None, None
    except (ValueError, RecursionError):
        return None, None, None
    usage = data.get("usage")
    measured = None
    if isinstance(usage, dict):
        counts = (usage.get("prompt_tokens"), usage.get("completion_tokens"))
        if all(type(value) is int and value >= 0 for value in counts):
            measured = dict(zip(("input_tokens", "output_tokens"), counts))
    choices = data.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        message = choices[0].get("message")
        if isinstance(message, dict) and isinstance(message.get("content"), str):
            return measured, message["content"], choices[0].get("finish_reason")
    return measured, None, None


def sanitized_provider_error(response: httpx.Response) -> dict | None:
    status = response.status_code
    if status < 400:
        return None
    kind, message = {
        400: ("request_validation", "Provider rejected the request parameters."),
        401: ("authentication", "Provider rejected authentication."),
        403: ("permission", "Provider denied access."),
        404: ("model_or_endpoint_unavailable", "Provider could not resolve the model or endpoint."),
        413: ("request_too_large", "Provider rejected the request size."),
        422: ("request_validation", "Provider could not process the request."),
        429: ("rate_limit", "Provider rejected the request due to a rate limit."),
    }.get(status, ("service_error", "Provider returned a service error.") if status >= 500
          else ("provider_rejection", "Provider rejected the request."))
    details = {"kind": kind, "message": message}
    # Error envelopes may echo credentials and prompt content. Copy only known codes.
    allowed = {"invalid_request_error", "invalid_api_key", "rate_limit_exceeded", "model_not_found",
               "model_decommissioned", "json_validate_failed", "invalid_json_schema", "server_error",
               "permission_denied", "authentication_error", "insufficient_quota"}
    try:
        payload = response.json()
        error = payload.get("error") if isinstance(payload, dict) else None
    except (ValueError, RecursionError):
        error = None
    if isinstance(error, dict):
        for key in ("code", "type"):
            value = error.get(key)
            if isinstance(value, str) and value in allowed:
                details[key] = value
        if "failed_generation" in error:
            generation = error["failed_generation"]
            length = len(generation) if isinstance(generation, str) else None
            outcome = "not_a_string"
            if length is not None:
                outcome = "over_diagnostic_limit"
                if length <= 65536:
                    try:
                        decoded = json.loads(generation)
                        outcome = "json_object" if isinstance(decoded, dict) else "json_non_object"
                    except (ValueError, RecursionError):
                        outcome = "invalid_json"
            details["failed_generation"] = {"present": True, "length_chars": length, "parse": outcome}
        elif details.get("code") == "json_validate_failed":
            details["failed_generation"] = {"present": False, "length_chars": None, "parse": None}
    return details


def provider_correlation_ids(response: httpx.Response, api_key: str) -> dict[str, str]:
    candidates = {name: response.headers.get(name) for name in ("x-request-id", "x-groq-request-id")}
    try:
        payload = response.json()
    except (ValueError, RecursionError):
        payload = None
    groq = payload.get("x_groq") if isinstance(payload, dict) else None
    if isinstance(groq, dict):
        candidates["x_groq.id"] = groq.get("id")
    # Accept only opaque identifiers from known fields. Error text and unknown
    # headers can contain echoed prompts or credentials.
    return {name: value for name, value in candidates.items()
            if isinstance(value, str) and (not api_key or api_key not in value)
            and re.fullmatch(r"(?:req[_-][a-zA-Z0-9_-]{1,96}|"
                             r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})", value)}


def provider_size_rejection(response: httpx.Response) -> RequestTooLarge | None:
    if response.status_code != 413:
        return None
    try:
        error = response.json().get("error", {})
    except (ValueError, AttributeError):
        return None
    if not isinstance(error, dict) or error.get("code") != "rate_limit_exceeded":
        return None
    message = error.get("message")
    if not isinstance(message, str) or not message.startswith("Request too large"):
        return None
    match = re.search(r"\(TPM\):\s*Limit\s+(\d+),\s*Requested\s+(\d+)", message, re.IGNORECASE)
    if match:
        limit, reserved = map(int, match.groups())
        if reserved > limit > 0:
            return RequestTooLarge("tpm", reserved, limit)
    return None


class GroqTransport(httpx.BaseTransport):
    def __init__(self, delegate, ledger: QuotaLedger | None, options: dict, trace: dict) -> None:
        self.delegate = delegate
        self.ledger = ledger
        self.options = options
        self.trace = trace

    def close(self) -> None:
        self.delegate.close()

    def wait(self, seconds: float) -> None:
        if seconds > self.options["max_wait_seconds"]:
            raise QuotaStop("Groq reset or backoff exceeds the configured wait budget.")
        started = time.perf_counter()
        time.sleep(max(0, seconds) + 0.05)
        self.trace["throttling_ms"] += (time.perf_counter() - started) * 1000

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.method != "POST" or str(request.url) != GROQ_ENDPOINT:
            raise QuotaStop("Evaluation transport rejected a request outside Groq chat completions.")
        payload = json.loads(request.content)
        model = payload["model"]
        # Exclude Base64 image data from reports. The deterministic fixture is in the dataset.
        user_prompt = payload["messages"][-1]["content"]
        if isinstance(user_prompt, list):
            user_prompt = next(item["text"] for item in user_prompt if item["type"] == "text")
        prompt_data = json.loads(user_prompt)
        stage = "semantic" if "findings" in prompt_data else "primary"
        supplied = prompt_data.get("references", [])
        response_format = payload.get("response_format") or {}
        schema = response_format.get("json_schema") or {}
        schema_name = schema.get("name")
        schema_version = re.search(r"_v([0-9]{1,4})$", schema_name) if isinstance(schema_name, str) else None
        override = self.options.get("formal_text_primary_completion_cap")
        original_cap = payload.get("max_completion_tokens")
        if (override is not None and model == "openai/gpt-oss-120b" and stage == "primary"
                and response_format.get("type") == "json_schema" and schema.get("strict") is True
                and schema_name == "kalai_text_review_v1"):
            payload["max_completion_tokens"] = override
        elif "max_completion_tokens" not in payload:
            payload["max_completion_tokens"] = self.options["text_completion_cap"]
        if payload["max_completion_tokens"] != original_cap:
            headers = {key: value for key, value in request.headers.items() if key != "content-length"}
            request = httpx.Request(
                request.method, request.url, headers=headers,
                content=json.dumps(payload).encode("utf-8"), extensions=request.extensions,
            )
        inputs, outputs, counting_method, framing = estimate_payload(payload, self.options)
        call = {
            "model": model, "stage": stage, "input_token_reservation": inputs,
            "output_token_reservation": outputs, "attempts": [],
            "max_completion_tokens": payload["max_completion_tokens"],
            "response_format": {"type": response_format.get("type"), "strict": schema.get("strict"),
                                "schema_name": schema_name,
                                "schema_version": int(schema_version[1]) if schema_version else None},
            "reasoning": {name: payload.get(name) for name in
                          ("reasoning_effort", "include_reasoning", "reasoning_format")},
            "system_prompt_sha256": next((
                hashlib.sha256(message["content"].encode("utf-8")).hexdigest()
                for message in payload["messages"] if message["role"] == "system"
            ), None),
            "response_format_sha256": hashlib.sha256(json.dumps(
                payload.get("response_format"), sort_keys=True, separators=(",", ":"),
            ).encode("utf-8")).hexdigest(),
            "token_counting_method": counting_method,
            "prompt_framing_allowance": framing,
            "provided_reference_ids": sorted({
                item.get("id", item.get("reference_id")) for item in supplied
                if type(item.get("id", item.get("reference_id"))) is int
            }),
            "supplied_locators": [
                {"reference_id": item["id"], "version": item["version"], "chunk_id": chunk["chunk_id"],
                 "text": chunk["text"]}
                for item in supplied for chunk in item.get("chunks", [])
            ],
            "history_patterns": prompt_data.get("history_patterns", []),
        }
        self.trace["calls"].append(call)
        if self.ledger and model not in self.ledger.limits:
            raise QuotaStop("The requested Groq model is missing from the Free-plan attestation.")
        for retry in range(self.options["max_retries"] + 1):
            reservation = None
            if self.ledger:
                try:
                    reservation = self.ledger.reserve(model, inputs, outputs)
                    while reservation < 0:
                        previous_wait = self.trace["throttling_ms"]
                        self.wait(-reservation)
                        self.trace["quota_wait_ms"] = self.trace.get("quota_wait_ms", 0) + (
                            self.trace["throttling_ms"] - previous_wait
                        )
                        reservation = self.ledger.reserve(model, inputs, outputs)
                except RequestTooLarge as exc:
                    call["quota_rejection"] = {**exc.details, "source": "preflight"}
                    raise
            attempt = {"retry": retry, "status": None, "duration_ms": 0.0}
            call["attempts"].append(attempt)
            started = time.perf_counter()
            try:
                response = self.delegate.handle_request(request)
                response.read()
            except httpx.TransportError as exc:
                attempt.update(status=None, duration_ms=(time.perf_counter() - started) * 1000,
                               transport_error=type(exc).__name__)
                if retry == self.options["max_retries"]:
                    raise
                self.wait(self.options["backoff_seconds"] * 2 ** retry)
                continue
            elapsed = (time.perf_counter() - started) * 1000
            rate_headers = {key: response.headers[key] for key in RATE_HEADERS if key in response.headers}
            usage, raw, finish = extract_response(response)
            # Parsed provider message content is preserved, including malformed application JSON.
            api_key = request.headers.get("authorization", "").removeprefix("Bearer ")
            if response.is_error:
                raw = None
            if raw and api_key:
                raw = raw.replace(api_key, "[redacted]")
            attempt.update(status=response.status_code, duration_ms=elapsed, rate_headers=rate_headers,
                           usage=usage, response=raw, finish_reason=finish)
            correlation = provider_correlation_ids(response, api_key)
            if correlation:
                attempt["provider_correlation_ids"] = correlation
            provider_error = sanitized_provider_error(response)
            if provider_error:
                attempt["provider_error"] = provider_error
            size_rejection = provider_size_rejection(response) if self.ledger else None
            if reservation is not None:
                self.ledger.record(
                    reservation, model, rate_headers, usage, response.status_code,
                    tokens_rejected=size_rejection is not None,
                )
            if size_rejection:
                call["quota_rejection"] = {**size_rejection.details, "source": "groq"}
                response.close()
                raise size_rejection
            if response.status_code not in {429, 500, 502, 503, 504}:
                return response
            if retry == self.options["max_retries"]:
                if response.status_code == 429:
                    raise QuotaStop("Groq rate-limit retries were exhausted.")
                return response
            response.close()
            self.wait(max(
                retry_after_seconds(rate_headers.get("retry-after"), time.time()),
                self.options["backoff_seconds"] * 2 ** retry,
            ))
        raise AssertionError("Retry loop did not return")
