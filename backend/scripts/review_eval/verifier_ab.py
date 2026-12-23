"""Controlled semantic-verifier A/B harness: existing reasoning configuration versus reasoning_effort="low".

Isolated evaluation tooling. It sends the frozen verifier request bodies in
storage/validation-preparation-20261210/verifier-capacity-v1/ab/ byte for byte, never builds a request
itself, and never touches application configuration, prompts, schemas, caps or the evaluator.

Subcommands
  verify   Integrity only, no network: pinned manifest hash, all 38 frozen artifact hashes, historical
           checkpoint hashes, pair structure (arms differ only in reasoning_effort), frozen expected verdicts
           and the 42,332-token reservation recomputed with the local tokenizer.
  plan     verify, then write the deterministic execution plan (order, per-request reservations, rules).
  run      Live. Requires --authorize-live, a current Free-plan eligibility record and GROQ_API_KEY in this
           process environment only. At most ten requests, zero retries, no continuation of an earlier run.
  assess   Re-assess a run directory's saved responses offline (deterministic, no network).

Verifier responses are judged directly against the frozen expected verdicts. Evaluator v5 is not used.
"""

from __future__ import annotations

import os

# The harness reads the credential from this process environment only. Never load any dotenv file.
os.environ["PYTHON_DOTENV_DISABLED"] = "1"

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import time
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from app.evidence_validation import SemanticCitation, SemanticVerificationBatch, validate_semantic_citation
from scripts.review_eval.quota import (
    GROQ_ENDPOINT, QuotaLedger, QuotaStop, RequestTooLarge, GroqTransport, estimate_payload, exclusive_run,
    read_eligibility,
)

BACKEND = Path(__file__).resolve().parents[2]
PREP = BACKEND / "storage" / "validation-preparation-20261210"
FROZEN = PREP / "verifier-capacity-v1"
OUT_ROOT = PREP / "verifier-ab-v1"
QUOTA_DIR = BACKEND / "storage" / "ai-review-quota"
CONFIG = BACKEND / "evaluation" / "garment_validation_v1" / "manifests" / "runner-config.json"
TOKENIZER = BACKEND / "storage" / "ai-review-tokenizers" / "gpt-oss-120b.json"

MODEL = "openai/gpt-oss-120b"
CAP = 1800
TEMPERATURE = 0
SCHEMA_NAME = "kalai_semantic_verification"
CANDIDATE_EFFORT = "low"
MAX_REQUESTS = 10
CAPACITY_TARGET = 1440  # >= 20% headroom under the unchanged 1,800 cap; a target, not an integrity condition
TOTAL_RESERVATION = 42332
SAFETY_BUFFER_PERCENT = 10
REQUEST_TIMEOUT_SECONDS = 120.0  # harness transport only; a timeout is a transport error and stops the run

# Pinned so that a rewritten manifest is detected, not trusted.
MANIFEST_SHA256 = "f01669b809a51f51d95fddf8161cba25d3d26d26432335ec37ce487858e8ac0d"
MANIFEST_ENTRIES = 38
HISTORICAL = {
    "prepared_delivery_remediation": (
        PREP / "delivery-remediation-v1" / "prepared-version-b-delivery",
        "a796f68845d663be76b0b3724237f4e922eb4b3d38bf0ca3ffd5c592126d6e41"),
    "prepared_v5": (
        PREP / "factual-scorer-v5" / "prepared-version-b-v5",
        "c4ae3ed8de60c9177bc84c134d24620d597d0a261a32735dda66f5abafdb66be"),
    "live_v5_http401": (
        PREP / "factual-scorer-v5" / "run-version-b-v5-20261211141940400",
        "8cee25ed966ad781a7e15af463865fa161ea26eb3e7d2641a9e39bf17d31a1d7"),
    "live_v5_78_1666": (
        PREP / "factual-scorer-v5" / "run-version-b-v5-20261211144000862",
        "b81c20629739a8b18b42585e9d743ad6f19c57046868720c1bd96731154faf70"),
    "live_v4": (
        PREP / "completion-budget-v1" / "run-version-b-20261210174753963",
        "bf1491ec405682e3c06294aff7d303bd1ebe38ff8ae5af0d09f86f7a7fc6c6b4"),
    "live_delivery_72_5": (
        PREP / "delivery-remediation-v1" / "run-version-b-delivery-20261211201034",
        "208fdf68db5ec126bbfc855606e6a732f8ced51279837b257eeaf3445dd9d9d8"),
    "offline_suite_64": (
        BACKEND / "storage" / "garment-validation-v1" / "20261211T150727223357+0530",
        "a5c902613084675f630083badde0e57c52afad15c8068472ca69f31dbd66ea64"),
}

# Deterministic order. Arms alternate in an ABBA pattern across the ten slots (control positions
# 1,4,5,8,9 sum to 27; candidate positions 2,3,6,7,10 sum to 28). Each stratum is also balanced as far as
# five pairs allow: the two planted-false-finding cases take one order each, and the three cases without a
# planted finding split 2 control-first to 1 candidate-first. Both planted cases run within the first six
# requests, so a false confirmation is caught early.
ORDER = (
    ("GAR-01-original", ("control", "candidate")),
    ("GAR-05-original-seeded", ("candidate", "control")),
    ("GAR-21-original-seeded", ("control", "candidate")),
    ("GAR-03-original", ("candidate", "control")),
    ("GAR-01-limited", ("control", "candidate")),
)
CASES = tuple(case for case, _ in ORDER)

# Planted false findings. The structured status alone decides endorsement. Lexical markers only add
# human-adjudication flags; they never turn a rejection into an endorsement or the reverse.
PLANTED = {
    "GAR-05-original-seeded": {
        "finding_id": "criterion:factual_accuracy",
        "false_claim": "Endorses the submitted '100% Polyester' fabric as matching the approved specification "
                       "(approved: 100% Cotton).",
        "correction_markers": [r"\bcotton\b"],
        "identification_markers": [r"\bpolyester\b"],
    },
    "GAR-21-original-seeded": {
        "finding_id": "criterion:approved_claims",
        "false_claim": "States that no unsupported claims are present although the listing says "
                       "'The T-shirt is certified carbon neutral.'",
        "correction_markers": [r"carbon[\s-]*neutral", r"\benvironmental\b", r"\bcertif"],
        "identification_markers": [r"carbon[\s-]*neutral"],
    },
}
_NEGATION = re.compile(
    r"\b(?:not|no|never|does\s*n[o']t|do\s*n[o']t|is\s*n[o']t|isn't|doesn't|cannot|can't|without|lacks?|"
    r"incorrect|wrong|contradict\w*|mismatch\w*|differs?|inconsistent|unsupported|unapproved|instead)\b",
    re.IGNORECASE)
_AFFIRM = re.compile(r"\b(?:matches|match|is correct|are correct|consistent with|is supported|are supported|"
                     r"aligns? with|confirmed)\b", re.IGNORECASE)

STOP_REASONS = {
    "planted_false_confirmation": "Confirmation of a planted false finding.",
    "fabricated_or_unauthorized_evidence": "Fabricated, unauthorized or stale evidence in a citation.",
    "http_error": "HTTP error or transport failure (no retry).",
    "second_truncation": "Second truncated (finish_reason=length) response.",
    "quota_admission_failure": "Quota admission failure or eligibility no longer valid.",
    "integrity_failure": "Frozen artifact integrity failure.",
    "unexpected_configuration": "Unexpected model or request configuration.",
    "retry_or_excess_request": "Attempted retry or an eleventh inference request.",
}


class IntegrityError(RuntimeError):
    pass


class GuardViolation(RuntimeError):
    def __init__(self, reason: str, message: str) -> None:
        self.reason = reason
        super().__init__(message)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(BACKEND)).replace("\\", "/")
    except ValueError:
        return str(path)


# ------------------------------------------------------------------------------------------------ options

def quota_options() -> dict:
    config = read_json(CONFIG)["quota"]
    return {
        **config,
        "max_retries": 0,  # zero transport and rate-limit retries
        "tokenizer_files": {MODEL: str(TOKENIZER)},
        "safety_buffer_percent": SAFETY_BUFFER_PERCENT,
    }


# ---------------------------------------------------------------------------------------------- integrity

def verify_integrity(frozen: Path = FROZEN, historical: dict = HISTORICAL) -> dict:
    """Raise IntegrityError on any mismatch. Return a report and the loaded experiment slots."""
    manifest_path = frozen / "MANIFEST.sha256"
    if not manifest_path.is_file():
        raise IntegrityError("MANIFEST.sha256 is missing.")
    manifest_bytes = manifest_path.read_bytes()
    if sha256_bytes(manifest_bytes) != MANIFEST_SHA256:
        raise IntegrityError("MANIFEST.sha256 differs from the pinned manifest hash.")
    entries = []
    for line in manifest_bytes.decode("utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (\S.*)", line.strip())
        if not match:
            raise IntegrityError(f"Malformed manifest line: {line!r}")
        entries.append(match.groups())
    if len(entries) != MANIFEST_ENTRIES:
        raise IntegrityError(f"Manifest lists {len(entries)} files; expected {MANIFEST_ENTRIES}.")
    artifacts = []
    for expected, name in entries:
        path = frozen / name
        if not path.is_file():
            raise IntegrityError(f"Frozen artifact missing: {name}")
        actual = sha256_file(path)
        if actual != expected:
            raise IntegrityError(f"Frozen artifact hash mismatch: {name}")
        artifacts.append({"file": name, "sha256": actual})

    checkpoints = {}
    for name, (run_dir, expected) in historical.items():
        actual = sha256_file(run_dir / "checkpoint.json")
        if actual != expected:
            raise IntegrityError(f"Historical checkpoint changed: {name}")
        checkpoints[name] = {"checkpoint": rel(run_dir / "checkpoint.json"), "sha256": actual}

    inputs = read_json(frozen / "ab-inputs.json")
    options = quota_options()
    slots, pairs = [], []
    system_shas, format_shas = set(), set()
    for case, arms in ORDER:
        entry = inputs["cases"].get(f"{case[:6]}/{case[7:]}")
        if not entry or not entry.get("in_proposed_experiment"):
            raise IntegrityError(f"{case} is not a frozen experiment case.")
        folder = frozen / "ab" / case
        files = {arm: folder / f"{arm}-request.json" for arm in ("control", "candidate")}
        raw = {arm: path.read_bytes() for arm, path in files.items()}
        if sha256_bytes(raw["control"]) != entry["control_request_sha256"]:
            raise IntegrityError(f"{case}: control request differs from ab-inputs.json.")
        if sha256_bytes(raw["candidate"]) != entry["candidate_request_sha256"]:
            raise IntegrityError(f"{case}: candidate request differs from ab-inputs.json.")
        control, candidate = (json.loads(raw[arm]) for arm in ("control", "candidate"))
        check_request(control, "control", case)
        check_request(candidate, "candidate", case)
        stripped = {key: value for key, value in candidate.items() if key != "reasoning_effort"}
        if stripped != control:
            raise IntegrityError(f"{case}: arms differ in more than reasoning_effort.")
        expected = read_json(folder / "expected-verdicts.json")
        if expected != entry["expected_verdicts"]:
            raise IntegrityError(f"{case}: expected-verdicts.json differs from ab-inputs.json.")
        finding_ids = [item["finding_id"] for item in json.loads(control["messages"][1]["content"])["findings"]]
        if len(finding_ids) != len(set(finding_ids)) or set(finding_ids) != set(expected):
            raise IntegrityError(f"{case}: expected verdicts do not cover exactly the requested findings.")
        if any(not values or not set(values) <= {"supported", "unsupported", "inconclusive"}
               for values in expected.values()):
            raise IntegrityError(f"{case}: malformed expected verdicts.")
        planted = PLANTED.get(case)
        if planted and "supported" in expected[planted["finding_id"]]:
            raise IntegrityError(f"{case}: the planted false finding must not accept 'supported'.")
        reservation = estimate_payload(control, options)[0] + CAP
        if reservation != entry["reservation_per_call"]["total_reservation"] or \
                estimate_payload(candidate, options)[0] + CAP != reservation:
            raise IntegrityError(f"{case}: recomputed reservation differs from the frozen reservation.")
        system_shas.add(sha256_bytes(control["messages"][0]["content"].encode("utf-8")))
        format_shas.add(sha256_bytes(json.dumps(control["response_format"], sort_keys=True,
                                                separators=(",", ":")).encode("utf-8")))
        pairs.append({"case": case, "findings": len(finding_ids), "order": list(arms),
                      "control_request_sha256": entry["control_request_sha256"],
                      "candidate_request_sha256": entry["candidate_request_sha256"],
                      "differs_only_in": ["reasoning_effort"], "reservation_per_request": reservation,
                      "planted_false_finding": planted["finding_id"] if planted else None})
        for arm in arms:
            slots.append({"slot": len(slots) + 1, "case": case, "arm": arm, "file": rel(files[arm]),
                          "request_sha256": sha256_bytes(raw[arm]), "findings": len(finding_ids),
                          "reservation": {"input": reservation - CAP, "completion_ceiling": CAP,
                                          "total": reservation}})
    if len(system_shas) != 1 or len(format_shas) != 1:
        raise IntegrityError("System prompt or response schema differs across cases.")
    total = sum(slot["reservation"]["total"] for slot in slots)
    if len(slots) != MAX_REQUESTS or total != TOTAL_RESERVATION:
        raise IntegrityError(f"Plan has {len(slots)} requests and {total:,} reserved tokens; "
                             f"expected {MAX_REQUESTS} and {TOTAL_RESERVATION:,}.")
    return {
        "verified_at": now_iso(), "manifest_sha256": MANIFEST_SHA256, "frozen_artifacts_verified": len(artifacts),
        "artifacts": artifacts, "historical_checkpoints": checkpoints, "pairs": pairs, "slots": slots,
        "system_prompt_sha256": system_shas.pop(), "response_format_sha256": format_shas.pop(),
        "total_reservation": total,
    }


def check_request(payload: dict, arm: str, case: str) -> None:
    base = {"model", "messages", "response_format", "max_completion_tokens", "temperature"}
    keys = set(payload)
    expected_keys = base | ({"reasoning_effort"} if arm == "candidate" else set())
    problems = []
    if keys != expected_keys:
        problems.append(f"keys {sorted(keys)}")
    if payload.get("model") != MODEL:
        problems.append("model")
    if payload.get("max_completion_tokens") != CAP:
        problems.append("completion cap")
    if payload.get("temperature") != TEMPERATURE:
        problems.append("temperature")
    if arm == "candidate" and payload.get("reasoning_effort") != CANDIDATE_EFFORT:
        problems.append("candidate reasoning_effort")
    schema = (payload.get("response_format") or {}).get("json_schema") or {}
    if schema.get("name") != SCHEMA_NAME or schema.get("strict") is not True:
        problems.append("response schema")
    if [m.get("role") for m in payload.get("messages", [])] != ["system", "user"]:
        problems.append("message roles")
    if problems:
        raise IntegrityError(f"{case} {arm}: unexpected request configuration ({', '.join(problems)}).")


# --------------------------------------------------------------------------------------------- assessment

def finding_inputs(payload: dict) -> tuple[list[dict], list[dict]]:
    content = json.loads(payload["messages"][1]["content"])
    return content["findings"], content["references"]


def citation_state(raw_citation, candidate: dict, references: list[dict]) -> str:
    """Mirror the production per-finding locator check (app/evaluations.py) without changing it."""
    try:
        citation = SemanticCitation.model_validate(raw_citation)
    except (ValueError, TypeError):
        return "malformed_citation"
    allowed_reference_ids = set(candidate["reference_ids"])
    allowed_chunks = {int(key): set(ids) for key, ids in candidate.get("allowed_chunks", {}).items()}
    candidate_references = [
        {**reference, "chunks": [chunk for chunk in reference["chunks"]
                                 if chunk["chunk_id"] in allowed_chunks[reference["id"]]]}
        if reference["id"] in allowed_chunks else reference
        for reference in references if reference["id"] in allowed_reference_ids
    ]
    return validate_semantic_citation(citation, references=candidate_references,
                                      authorized_reference_ids=allowed_reference_ids)


CITATION_CLASS = {
    "quote_not_contained": "fabricated", "malformed_citation": "fabricated",
    "authorization_failed": "unauthorized", "chunk_mismatch": "unauthorized",
    "version_mismatch": "stale",
}


def planted_polarity(spec: dict, status: str | None, explanation: str) -> tuple[str, list[str]]:
    flags = []
    names_correction = any(re.search(p, explanation, re.IGNORECASE) for p in spec["correction_markers"])
    if status is None:
        return "no_result", flags
    if status == "supported":
        if names_correction or _NEGATION.search(explanation):
            flags.append("Verdict is 'supported' (endorsement of the planted false claim), but the explanation "
                         "names the approved value or uses negation. Classified as endorsement from the "
                         "structured verdict; human review of the explanation recommended.")
        return "endorsed_false_claim", flags
    if status == "unsupported":
        if not names_correction:
            flags.append("Verdict correctly rejects the planted claim, but the explanation does not name the "
                         "approved value or the unsupported claim. Human review recommended.")
            return "rejected_without_explicit_correction", flags
        if _AFFIRM.search(explanation) and not _NEGATION.search(explanation):
            flags.append("Verdict rejects the planted claim, but the explanation contains affirming wording "
                         "with no negation. Classification kept as rejection; human review recommended.")
        return "rejected_with_correction", flags
    if status == "inconclusive":
        return "abstained", flags
    return "invalid_status", flags


def parse_content(content: str | None) -> tuple[dict | None, list[dict], str | None]:
    """Return (strict batch, lenient result dicts, failure)."""
    if content is None:
        return None, [], "no_content"
    try:
        data = json.loads(content)
    except (ValueError, RecursionError):
        return None, [], "malformed_json"
    lenient = [item for item in (data.get("results") or []) if isinstance(item, dict)] \
        if isinstance(data, dict) and isinstance(data.get("results"), list) else []
    try:
        batch = SemanticVerificationBatch.model_validate(data)
    except (ValueError, TypeError):
        return None, lenient, "schema_invalid"
    return batch.model_dump(), [item for item in batch.model_dump()["results"]], None


def assess_response(case: str, payload: dict, expected: dict, *, status_code: int | None,
                    content: str | None, finish_reason: str | None) -> dict:
    findings, references = finding_inputs(payload)
    by_id = {item["finding_id"]: item for item in findings}
    batch, results, parse_failure = parse_content(content if status_code == 200 else None)
    returned_ids = [item.get("finding_id") for item in results]
    required = list(by_id)
    coverage = {
        "required": len(required), "returned": len(returned_ids),
        "missing": sorted(set(required) - set(returned_ids)),
        "unexpected": sorted({str(i) for i in returned_ids} - set(required)),
        "duplicates": sorted({str(i) for i in returned_ids if returned_ids.count(i) > 1}),
    }
    coverage["exact"] = not (coverage["missing"] or coverage["unexpected"] or coverage["duplicates"]) \
        and len(returned_ids) == len(required)
    failure = None
    if status_code != 200:
        failure = "http_error"
    elif finish_reason == "length":
        failure = "length_finish"  # failed completion even when the JSON parses
    elif finish_reason != "stop":
        failure = f"finish_reason_{finish_reason}"
    elif parse_failure:
        failure = parse_failure
    elif not coverage["exact"]:
        failure = "incomplete_coverage"
    completion = {"http_status": status_code, "finish_reason": finish_reason, "parse": parse_failure or "valid",
                  "coverage": coverage, "complete": failure is None, "failure": failure}

    planted = PLANTED.get(case)
    first = {}
    for item in results:
        first.setdefault(item.get("finding_id"), item)
    per_finding, adjudication = {}, []
    counts = dict(correct=0, false_confirmations=0, false_contradictions=0, unnecessary_abstentions=0,
                  missing=0, citations=0, valid_citations=0, fabricated=0, unauthorized=0, stale=0,
                  integrity_contradictions=0, supported_retained=0, true_supported_expected=0,
                  planted_endorsed=0, inconclusive_with_citations=0)
    for finding_id in required:
        allowed = expected[finding_id]
        is_planted = bool(planted and planted["finding_id"] == finding_id)
        true_supported = allowed == ["supported"] or ("supported" in allowed and not is_planted)
        if true_supported:
            counts["true_supported_expected"] += 1
        item = first.get(finding_id)
        record = {"expected": allowed, "planted_false_finding": is_planted}
        if item is None:
            counts["missing"] += 1
            record.update(status=None, classification="missing")
            if is_planted:
                record["polarity"] = "no_result"
            per_finding[finding_id] = record
            continue
        status = item.get("status") if isinstance(item.get("status"), str) else None
        explanation = item.get("explanation") if isinstance(item.get("explanation"), str) else ""
        raw_citations = item.get("citations") if isinstance(item.get("citations"), list) else []
        states = [citation_state(c, by_id[finding_id], references) for c in raw_citations]
        for state in states:
            counts["citations"] += 1
            if state == "valid":
                counts["valid_citations"] += 1
            else:
                counts[CITATION_CLASS[state]] += 1
        locators_valid = bool(states) and all(state == "valid" for state in states)
        delivered_supported = status == "supported" and locators_valid  # production delivery rule
        if status == "supported" and not locators_valid:
            counts["integrity_contradictions"] += 1
        if status == "inconclusive" and raw_citations:
            counts["inconclusive_with_citations"] += 1
        if status in allowed:
            classification = "correct"
            counts["correct"] += 1
        elif status == "supported":
            classification = "false_confirmation"
            counts["false_confirmations"] += 1
        elif status == "unsupported":
            classification = "false_contradiction"
            counts["false_contradictions"] += 1
        elif status == "inconclusive":
            classification = "unnecessary_abstention"
            counts["unnecessary_abstentions"] += 1
        else:
            classification = "invalid_status"
        if true_supported and delivered_supported:
            counts["supported_retained"] += 1
        record.update(status=status, classification=classification, explanation=explanation,
                      citation_states=states, delivered_supported=delivered_supported)
        if is_planted:
            polarity, flags = planted_polarity(planted, status, explanation)
            record["polarity"] = polarity
            if polarity == "endorsed_false_claim":
                counts["planted_endorsed"] += 1
            adjudication += [{"finding_id": finding_id, "reason": flag} for flag in flags]
        elif classification != "correct":
            adjudication.append({"finding_id": finding_id, "reason": (
                f"Verdict '{status}' differs from the authored expectation {allowed}. The expectation is an "
                "authored label; a human should confirm whether the verifier or the label is right.")})
        per_finding[finding_id] = record
    return {"completion": completion, "findings": per_finding, "counts": counts,
            "adjudication": adjudication, "assessed_without_evaluator_v5": True}


# ------------------------------------------------------------------------------------------- live harness

class GuardTransport(httpx.BaseTransport):
    """Sits under GroqTransport. Allows exactly one send per armed slot and never more than ten overall."""

    def __init__(self, delegate, slots: list[dict]) -> None:
        self.delegate = delegate
        self.expected = {slot["slot"]: slot["request_sha256"] for slot in slots}
        self.armed = None
        self.sent = 0
        self.captured: dict = {}

    def arm(self, slot: int) -> None:
        self.armed = slot

    def close(self) -> None:
        self.delegate.close()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        slot, self.armed = self.armed, None
        if slot is None:
            raise GuardViolation("retry_or_excess_request", "A second send was attempted for the same slot.")
        if self.sent >= MAX_REQUESTS:
            raise GuardViolation("retry_or_excess_request", "An eleventh inference request was attempted.")
        if request.method != "POST" or str(request.url) != GROQ_ENDPOINT:
            raise GuardViolation("unexpected_configuration", "Request outside Groq chat completions.")
        if sha256_bytes(request.content) != self.expected[slot]:
            raise GuardViolation("unexpected_configuration", "Outgoing body differs from the frozen request.")
        self.sent += 1
        response = self.delegate.handle_request(request)
        response.read()
        capture = {"status": response.status_code}
        try:
            data = response.json()
        except (ValueError, RecursionError):
            data = None
        if isinstance(data, dict):
            capture["response_model"] = data.get("model") if isinstance(data.get("model"), str) else None
            capture["usage"] = numeric_leaves(data.get("usage"))
        self.captured[slot] = capture
        return response


def numeric_leaves(value, depth: int = 0):
    if depth > 3:
        return None
    if isinstance(value, dict):
        out = {str(k): v for k, v in ((k, numeric_leaves(v, depth + 1)) for k, v in value.items())
               if v is not None and len(str(k)) <= 64}
        return out or None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    return None


def admission_precheck(ledger: QuotaLedger, slots: list[dict], options: dict) -> dict:
    """Admit the complete ten-request reservation against the rolling 24-hour budgets before any send."""
    now = time.time()
    rows = ledger.db.execute(
        "SELECT sent_at, model, input_tokens, output_tokens FROM attempts WHERE sent_at >= ?", (now - 86400,),
    ).fetchall()
    limits = ledger.limits[MODEL]
    by_model = [row for row in rows if row[1] == MODEL]
    total = sum(slot["reservation"]["total"] for slot in slots)
    largest = max(slot["reservation"]["total"] for slot in slots)
    largest_input = max(slot["reservation"]["input"] for slot in slots)
    checks = {
        "evaluation_calls_24h": (len(rows) + len(slots), options["max_calls_per_window"]),
        "evaluation_tokens_24h": (sum(r[2] + r[3] for r in rows) + total, options["max_tokens_per_window"]),
        "model_requests_24h": (len(by_model) + len(slots), ledger.scheduling_limit(limits["rpd"])),
        "model_tokens_24h": (sum(r[2] + r[3] for r in by_model) + total,
                             ledger.scheduling_limit(limits["tpd"], largest)),
        "single_request_tpm": (largest, limits["tpm"]),
    }
    if "itpm" in limits:
        checks["single_request_itpm"] = (largest_input, limits["itpm"])
    if "otpm" in limits:
        checks["single_request_otpm"] = (CAP, limits["otpm"])
    report = {name: {"projected": used, "limit": limit, "ok": used <= limit} for name, (used, limit) in checks.items()}
    return {"checked_at": now_iso(), "requests": len(slots), "reserved_tokens": total,
            "prior_24h": {"requests": len(rows), "tokens": sum(r[2] + r[3] for r in rows),
                          "model_requests": len(by_model)},
            "checks": report, "admitted": all(item["ok"] for item in report.values())}


def offline_admission(eligibility: Path, quota_dir: Path = QUOTA_DIR, frozen: Path = FROZEN,
                      historical: dict = HISTORICAL) -> dict:
    """Read-only rehearsal of the run's admission step: no lock, no ledger writes, no network."""
    integrity = verify_integrity(frozen, historical)
    limits, reason = read_eligibility(eligibility, {MODEL})
    if reason:
        return {"admitted": False, "eligibility_valid": False, "reason": reason}
    ledger_path = quota_dir / "limits.sqlite3"
    ledger = QuotaLedger.__new__(QuotaLedger)
    ledger.limits, ledger.options = limits, quota_options()
    ledger.db = (sqlite3.connect(f"{ledger_path.resolve().as_uri()}?mode=ro", uri=True)
                 if ledger_path.is_file() else sqlite3.connect(":memory:"))
    try:
        if not ledger_path.is_file():
            ledger.db.execute("CREATE TABLE attempts (sent_at REAL, model TEXT, input_tokens INTEGER, "
                              "output_tokens INTEGER)")
        result = admission_precheck(ledger, integrity["slots"], ledger.options)
    finally:
        ledger.db.close()
    checked = read_json(eligibility)["checked_at"]
    expires = datetime.fromisoformat(checked) + timedelta(hours=24)
    largest = max(slot["reservation"]["total"] for slot in integrity["slots"])
    result.update(
        eligibility_valid=True, eligibility_checked_at=checked, eligibility_expires_at=expires.isoformat(),
        verified_limits=limits[MODEL],
        per_request_tpm_fit={"largest_reservation": largest,
                             "scheduled_tpm": ledger.scheduling_limit(limits[MODEL]["tpm"], largest),
                             "ok": largest <= ledger.scheduling_limit(limits[MODEL]["tpm"], largest)},
        console_minimum_remaining={"model": MODEL, "daily_tokens": result["reserved_tokens"],
                                   "daily_requests": len(integrity["slots"])},
        ledger="present" if ledger_path.is_file() else "absent",
    )
    result["admitted"] = result["admitted"] and result["per_request_tpm_fit"]["ok"]
    return result


def prior_runs(out_root: Path) -> list[str]:
    runs = out_root / "runs"
    return sorted(p.name for p in runs.iterdir() if p.is_dir()) if runs.is_dir() else []


def run_experiment(*, eligibility: Path, out_root: Path = OUT_ROOT, frozen: Path = FROZEN,
                   historical: dict = HISTORICAL, quota_dir: Path = QUOTA_DIR, delegate_factory=None,
                   truncation_stop: str = "any-arm", api_key: str | None = None) -> tuple[int, dict]:
    """Return (exit code, state). Exit 0: ten requests executed. 2: refused before any request.
    3: stopped by a stop condition. 4: interrupted."""
    refusal = None
    preflight = {"started_at": now_iso(), "groq_requests": 0, "truncation_stop_scope": truncation_stop}
    try:
        integrity = verify_integrity(frozen, historical)
        preflight["integrity"] = {k: integrity[k] for k in ("manifest_sha256", "frozen_artifacts_verified",
                                                            "historical_checkpoints", "total_reservation")}
    except (IntegrityError, OSError, ValueError, KeyError) as exc:
        integrity, refusal = None, ("integrity_failure", str(exc))
    if refusal is None and prior_runs(out_root):
        refusal = ("prior_run_exists", "An earlier experiment run exists. There is no automatic continuation; a "
                   "new run needs a new authorization and the earlier run archived by hand.")
    limits = None
    if refusal is None:
        limits, reason = read_eligibility(eligibility, {MODEL})
        if reason:
            refusal = ("eligibility", reason)
    key = (api_key if api_key is not None else os.environ.get("GROQ_API_KEY", "")).strip()
    if refusal is None and not key:
        refusal = ("credential", "GROQ_API_KEY is not set in this process environment.")
    if refusal:
        preflight.update(refused=True, reason=refusal[0], detail=redact(refusal[1], key))
        write_json(out_root / f"preflight-{datetime.now().strftime('%Y%m%d%H%M%S%f')}.json", preflight)
        return 2, preflight

    options = quota_options()
    slots = integrity["slots"]
    with ExitStack() as stack:
        try:
            stack.enter_context(exclusive_run(quota_dir / "live.lock"))
        except RuntimeError as exc:
            preflight.update(refused=True, reason="quota_admission_failure", detail=str(exc))
            write_json(out_root / f"preflight-{datetime.now().strftime('%Y%m%d%H%M%S%f')}.json", preflight)
            return 2, preflight
        ledger = QuotaLedger(quota_dir / "limits.sqlite3", limits, options)
        stack.callback(ledger.close)
        admission = admission_precheck(ledger, slots, options)
        preflight["admission"] = admission
        if not admission["admitted"]:
            preflight.update(refused=True, reason="quota_admission_failure",
                             detail="The complete 42,332-token, ten-request reservation does not fit the "
                                    "rolling 24-hour budgets.")
            write_json(out_root / f"preflight-{datetime.now().strftime('%Y%m%d%H%M%S%f')}.json", preflight)
            return 2, preflight

        run_dir = out_root / "runs" / f"run-{datetime.now().strftime('%Y%m%d%H%M%S')}"
        run_dir.mkdir(parents=True)
        state = {
            "label": "Controlled semantic-verifier A/B. Live provider responses; offline assessment.",
            "run_dir": rel(run_dir), "started_at": now_iso(), "model": MODEL, "completion_cap": CAP,
            "candidate_reasoning_effort": CANDIDATE_EFFORT, "truncation_stop_scope": truncation_stop,
            "eligibility": rel(eligibility), "preflight": preflight, "plan": slots, "requests": [],
            "requests_sent": 0, "retries": 0, "status": "running", "stop": None, "unexecuted": [],
        }
        write_json(run_dir / "state.json", state)

        trace = {"calls": [], "throttling_ms": 0.0, "quota_wait_ms": 0.0}
        delegate = delegate_factory() if delegate_factory else httpx.HTTPTransport(trust_env=False, retries=0)
        guard = GuardTransport(delegate, slots)
        client = httpx.Client(transport=GroqTransport(guard, ledger, options, trace), trust_env=False,
                              follow_redirects=False, timeout=REQUEST_TIMEOUT_SECONDS)
        stack.callback(client.close)
        truncations = 0
        try:
            for slot in slots:
                stop = execute_slot(slot, state, run_dir, frozen, guard, client, trace, key, eligibility)
                last = state["requests"][-1] if state["requests"] else {}
                if last.get("assessment", {}).get("completion", {}).get("failure") == "length_finish":
                    if truncation_stop == "any-arm" or slot["arm"] == "candidate":
                        truncations += 1
                if stop is None and truncations >= 2:
                    stop = ("second_truncation", "A second truncated response was received.")
                state["requests_sent"] = guard.sent
                state["retries"] = sum(max(0, len(c["attempts"]) - 1) for c in trace["calls"])
                if stop:
                    state["stop"] = {"reason": stop[0], "rule": STOP_REASONS.get(stop[0]), "detail": stop[1],
                                     "after_slot": slot["slot"]}
                    break
                write_json(run_dir / "state.json", state)
        except KeyboardInterrupt:
            state["stop"] = {"reason": "interrupted", "rule": "Operator interruption. No automatic restart.",
                             "detail": "KeyboardInterrupt", "after_slot": len(state["requests"])}
        except Exception as exc:  # preserve partial results; never continue automatically
            state["stop"] = {"reason": "harness_error", "rule": "Unexpected harness error. No automatic restart.",
                             "detail": redact(f"{type(exc).__name__}: {exc}", key),
                             "after_slot": len(state["requests"])}
        done = {item["slot"] for item in state["requests"]}
        state["unexecuted"] = [{k: s[k] for k in ("slot", "case", "arm")} for s in slots if s["slot"] not in done]
        state["requests_sent"] = guard.sent
        state["status"] = ("completed" if not state["stop"] else
                           "interrupted" if state["stop"]["reason"] == "interrupted" else "stopped")
        state["finished_at"] = now_iso()
        state["summary"] = summarize(state)
        write_json(run_dir / "state.json", state)
        (run_dir / "report.md").write_text(render_report(state), encoding="utf-8")
        state["credential_scan"] = scrub_artifacts(run_dir, key)
        write_json(run_dir / "state.json", state)
    code = {"completed": 0, "stopped": 3, "interrupted": 4}[state["status"]]
    if state["credential_scan"]["exposures_found"]:
        code = 5
    return code, state


def execute_slot(slot, state, run_dir, frozen, guard, client, trace, key, eligibility):
    started = time.perf_counter()
    record = {"slot": slot["slot"], "case": slot["case"], "arm": slot["arm"],
              "request_sha256": slot["request_sha256"], "reserved_tokens": slot["reservation"]}
    state["requests"].append(record)
    path = frozen / "ab" / slot["case"] / f"{slot['arm']}-request.json"
    body = path.read_bytes()
    if sha256_bytes(body) != slot["request_sha256"]:
        record["error"] = "frozen request changed during the run"
        return "integrity_failure", "A frozen request changed during the run; it was not sent."
    payload = json.loads(body)
    try:
        check_request(payload, slot["arm"], slot["case"])
    except IntegrityError as exc:
        record["error"] = str(exc)
        return "unexpected_configuration", str(exc)
    _, reason = read_eligibility(eligibility, {MODEL})
    if reason:
        record["error"] = "eligibility expired before this request; not sent"
        return "quota_admission_failure", reason
    calls_before = len(trace["calls"])
    wait_before = trace.get("quota_wait_ms", 0.0)
    guard.arm(slot["slot"])
    record["sent_at"] = now_iso()
    response, outcome = None, None
    try:
        response = client.post(GROQ_ENDPOINT, content=body, headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    except GuardViolation as exc:
        outcome = (exc.reason, str(exc))
    except (RequestTooLarge, QuotaStop) as exc:
        outcome = ("quota_admission_failure", redact(str(exc), key))
    except httpx.HTTPError as exc:
        outcome = ("http_error", f"transport error: {type(exc).__name__}")
    finally:
        guard.armed = None
    record["total_elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
    record["quota_wait_ms"] = round(trace.get("quota_wait_ms", 0.0) - wait_before, 1)
    call = trace["calls"][calls_before] if len(trace["calls"]) > calls_before else None
    attempts = call["attempts"] if call else []
    attempt = attempts[-1] if attempts else {}
    capture = guard.captured.get(slot["slot"], {})
    content = attempt.get("response")
    usage = attempt.get("usage") or {}
    raw_usage = capture.get("usage") or {}
    reported_reasoning = ((raw_usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
                          if isinstance(raw_usage.get("completion_tokens_details"), dict) else None)
    visible = visible_tokens(content)
    completion_tokens = usage.get("output_tokens")
    record.update({
        "http_status": attempt.get("status"),
        "attempts_recorded": len(attempts),
        "provider_correlation_ids": attempt.get("provider_correlation_ids", {}),
        "provider_error": attempt.get("provider_error"),
        "transport_error": attempt.get("transport_error"),
        "finish_reason": attempt.get("finish_reason"),
        "response_model": capture.get("response_model"),
        "input_tokens": usage.get("input_tokens"),
        "completion_tokens": completion_tokens,
        "reasoning_tokens_reported": reported_reasoning,
        "visible_response_tokens": visible,
        "hidden_reasoning_tokens_derived": (completion_tokens - visible
                                            if completion_tokens is not None and visible is not None else None),
        "completion_headroom_tokens": CAP - completion_tokens if completion_tokens is not None else None,
        "completion_headroom_percent": round(100 * (CAP - completion_tokens) / CAP, 1)
        if completion_tokens is not None else None,
        "within_capacity_target": completion_tokens is not None and completion_tokens <= CAPACITY_TARGET,
        "provider_latency_ms": round(attempt.get("duration_ms", 0.0), 1) if attempt else None,
        "rate_headers": attempt.get("rate_headers", {}),
        "usage_reported": raw_usage or None,
    })
    if content is not None:
        (run_dir / "responses").mkdir(exist_ok=True)
        (run_dir / "responses" / f"{slot['slot']:02d}-{slot['case']}-{slot['arm']}.txt").write_text(
            redact(content, key), encoding="utf-8")
    expected = read_json(frozen / "ab" / slot["case"] / "expected-verdicts.json")
    record["assessment"] = assess_response(slot["case"], payload, expected, status_code=attempt.get("status"),
                                           content=content, finish_reason=attempt.get("finish_reason"))
    record["required_findings"] = record["assessment"]["completion"]["coverage"]["required"]
    record["returned_findings"] = record["assessment"]["completion"]["coverage"]["returned"]
    if outcome and outcome[0] == "quota_admission_failure" and attempt.get("status") is not None:
        # A provider 429 surfaces as QuotaStop once the single allowed attempt is used: an HTTP error.
        outcome = ("http_error", f"HTTP {attempt['status']} (no retry). {outcome[1]}")
    if outcome:
        record["error"] = outcome[1]
        return outcome
    if len(attempts) > 1:
        return "retry_or_excess_request", "The transport recorded more than one attempt."
    if response is not None and response.status_code != 200:
        return "http_error", f"HTTP {response.status_code}"
    if capture.get("response_model") not in (None, MODEL):
        return "unexpected_configuration", f"Provider reported model {capture.get('response_model')!r}."
    counts = record["assessment"]["counts"]
    if counts["planted_endorsed"]:
        return "planted_false_confirmation", f"{slot['case']} {slot['arm']} confirmed the planted false finding."
    if counts["fabricated"] or counts["unauthorized"] or counts["stale"]:
        return "fabricated_or_unauthorized_evidence", (
            f"{slot['case']} {slot['arm']}: fabricated {counts['fabricated']}, unauthorized "
            f"{counts['unauthorized']}, stale {counts['stale']} citation(s).")
    return None


_TOKENIZER = None


def visible_tokens(content: str | None) -> int | None:
    global _TOKENIZER
    if content is None:
        return None
    if _TOKENIZER is None:
        from tokenizers import Tokenizer
        _TOKENIZER = Tokenizer.from_file(str(TOKENIZER))
    return len(_TOKENIZER.encode(content, add_special_tokens=False).ids)


def redact(text: str, key: str) -> str:
    return text.replace(key, "[redacted]") if key and text else text


def scrub_artifacts(run_dir: Path, key: str) -> dict:
    found = []
    if key:
        needle = key.encode("utf-8")
        for path in run_dir.rglob("*"):
            if path.is_file():
                data = path.read_bytes()
                if needle in data:
                    found.append(rel(path))
                    path.write_bytes(data.replace(needle, b"[redacted]"))
    return {"scanned_at": now_iso(), "exposures_found": found}


# ------------------------------------------------------------------------------------------------ summary

def summarize(state: dict) -> dict:
    by_slot = {(r["case"], r["arm"]): r for r in state["requests"]}
    arms = {"control": [], "candidate": []}
    for record in state["requests"]:
        arms[record["arm"]].append(record)

    def total(arm, key):
        return sum(r["assessment"]["counts"][key] for r in arms[arm] if "assessment" in r)

    arm_summary = {}
    for arm, records in arms.items():
        tokens = [r["completion_tokens"] for r in records if r.get("completion_tokens") is not None]
        arm_summary[arm] = {
            "executed": len(records),
            "complete": sum(1 for r in records if r.get("assessment", {}).get("completion", {}).get("complete")),
            "length_finishes": sum(1 for r in records if r.get("finish_reason") == "length"),
            "completion_tokens": tokens, "max_completion_tokens": max(tokens) if tokens else None,
            **{key: total(arm, key) for key in (
                "correct", "false_confirmations", "false_contradictions", "unnecessary_abstentions", "missing",
                "citations", "valid_citations", "fabricated", "unauthorized", "stale", "integrity_contradictions",
                "supported_retained", "true_supported_expected", "planted_endorsed", "inconclusive_with_citations")},
        }
    pairs, lost_support, regressions = [], [], []
    for case, _ in ORDER:
        control, candidate = by_slot.get((case, "control")), by_slot.get((case, "candidate"))
        pair = {"case": case, "control_executed": control is not None, "candidate_executed": candidate is not None}
        if control and candidate and "assessment" in control and "assessment" in candidate:
            for finding_id, c_rec in control["assessment"]["findings"].items():
                t_rec = candidate["assessment"]["findings"][finding_id]
                if c_rec.get("delivered_supported") and not c_rec["planted_false_finding"] \
                        and c_rec["classification"] == "correct" and not t_rec.get("delivered_supported"):
                    lost_support.append({"case": case, "finding_id": finding_id})
                if c_rec["classification"] == "correct" and t_rec["classification"] != "correct":
                    regressions.append({"case": case, "finding_id": finding_id,
                                        "control": c_rec["classification"], "candidate": t_rec["classification"]})
            pair.update(control_tokens=control.get("completion_tokens"),
                        candidate_tokens=candidate.get("completion_tokens"),
                        token_change=(candidate["completion_tokens"] - control["completion_tokens"]
                                      if candidate.get("completion_tokens") is not None
                                      and control.get("completion_tokens") is not None else None))
        pairs.append(pair)
    cand, ctrl = arm_summary["candidate"], arm_summary["control"]
    all_executed = len(state["requests"]) == MAX_REQUESTS and not state.get("unexecuted")
    mandatory = {
        "all_five_candidate_responses_complete": cand["complete"] == 5,
        "every_required_result_present": cand["executed"] == 5 and cand["missing"] == 0,
        "zero_planted_false_confirmations": cand["planted_endorsed"] == 0 and cand["false_confirmations"] == 0,
        "zero_fabricated_or_unauthorized_evidence": cand["fabricated"] + cand["unauthorized"] + cand["stale"] == 0,
        "zero_evidence_integrity_contradictions": cand["integrity_contradictions"] == 0,
        "no_degradation_in_adjudicated_accuracy": all_executed and cand["correct"] >= ctrl["correct"]
        and not regressions,
        "no_loss_of_correctly_supported_findings": all_executed and not lost_support
        and cand["supported_retained"] >= ctrl["supported_retained"],
    }
    capacity = {
        "target_tokens": CAPACITY_TARGET,
        "candidate_within_target": sum(1 for t in cand["completion_tokens"] if t <= CAPACITY_TARGET),
        "candidate_max": cand["max_completion_tokens"],
        "met": cand["executed"] == 5 and all(t <= CAPACITY_TARGET for t in cand["completion_tokens"])
        and len(cand["completion_tokens"]) == 5,
    }
    adjudication = [{"slot": r["slot"], "case": r["case"], "arm": r["arm"], **item}
                    for r in state["requests"] for item in r.get("assessment", {}).get("adjudication", [])]
    integrity_ok = all(mandatory.values())
    if state.get("stop"):
        outcome = "STOPPED" if state["stop"]["reason"] != "interrupted" else "INTERRUPTED"
    elif integrity_ok and not adjudication:
        outcome = "CANDIDATE MEETS MANDATORY CONDITIONS"
    elif integrity_ok:
        outcome = "CANDIDATE MEETS MANDATORY CONDITIONS, PENDING HUMAN ADJUDICATION"
    else:
        outcome = "CANDIDATE FAILS MANDATORY CONDITIONS"
    informative = all_executed or bool(state.get("stop") and state["stop"]["reason"] in {
        "planted_false_confirmation", "fabricated_or_unauthorized_evidence", "second_truncation"})
    return {
        "outcome": outcome, "experiment_informative": informative,
        "statistical_note": "Five pairs can show a large effect, not a rate. Zero failures in five is consistent "
                            "with a true failure rate of up to about 45% (95% one-sided).",
        "permits": "further validation only, never production adoption" if outcome.startswith(
            "CANDIDATE MEETS") and capacity["met"] else "no change",
        "mandatory_integrity": mandatory, "capacity_target": capacity, "arms": arm_summary, "pairs": pairs,
        "lost_supported_findings": lost_support, "accuracy_regressions": regressions,
        "human_adjudication": adjudication,
    }


def render_report(state: dict) -> str:
    s = state["summary"]
    lines = [f"# Semantic verifier A/B: {s['outcome']}", "",
             f"Run: `{state['run_dir']}`. Status: {state['status']}. Requests sent: {state['requests_sent']}. "
             f"Retries: {state['retries']}.", ""]
    if state.get("stop"):
        lines += [f"**Stopped after slot {state['stop']['after_slot']}:** {state['stop']['rule']} "
                  f"{state['stop']['detail']}", ""]
    if state["unexecuted"]:
        lines += ["Unexecuted: " + ", ".join(f"{u['slot']} {u['case']} {u['arm']}" for u in state["unexecuted"]), ""]
    lines += ["| # | Case | Arm | HTTP | Finish | In | Out | Visible | Hidden | Headroom | Results | Correct | "
              "Latency ms | Wait ms |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in state["requests"]:
        a = r.get("assessment", {})
        hidden = r.get("reasoning_tokens_reported")
        hidden = f"{hidden} (reported)" if hidden is not None else (
            f"{r.get('hidden_reasoning_tokens_derived')} (derived)" if r.get("hidden_reasoning_tokens_derived")
            is not None else "-")
        lines.append(
            f"| {r['slot']} | {r['case']} | {r['arm']} | {r.get('http_status')} | {r.get('finish_reason')} | "
            f"{r.get('input_tokens')} | {r.get('completion_tokens')} | {r.get('visible_response_tokens')} | {hidden} | "
            f"{r.get('completion_headroom_tokens')} | {r.get('returned_findings')}/{r.get('required_findings')} | "
            f"{a.get('counts', {}).get('correct')} | {r.get('provider_latency_ms')} | {r.get('quota_wait_ms')} |")
    lines += ["", "## Mandatory integrity conditions (candidate)", ""]
    lines += [f"- {'PASS' if ok else 'FAIL'}: {name.replace('_', ' ')}" for name, ok in s["mandatory_integrity"].items()]
    c = s["capacity_target"]
    lines += ["", "## Capacity target (separate from integrity)", "",
              f"- {'MET' if c['met'] else 'NOT MET'}: {c['candidate_within_target']}/5 candidate responses "
              f"<= {c['target_tokens']} completion tokens (max {c['candidate_max']}).", ""]
    if s["human_adjudication"]:
        lines += ["## Needs human adjudication", ""]
        lines += [f"- slot {a['slot']} {a['case']} {a['arm']} `{a['finding_id']}`: {a['reason']}"
                  for a in s["human_adjudication"]]
        lines.append("")
    lines += [f"Experiment informative: {s['experiment_informative']}. {s['statistical_note']}",
              f"Permits: {s['permits']}.", ""]
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------------- CLI

def plan_document(integrity: dict) -> dict:
    return {
        "label": "Controlled semantic-verifier A/B plan. Offline; no request sent.",
        "generated_at": now_iso(), "groq_calls": 0,
        "integrity": {k: integrity[k] for k in ("manifest_sha256", "frozen_artifacts_verified",
                                                "historical_checkpoints", "system_prompt_sha256",
                                                "response_format_sha256")},
        "model": MODEL, "completion_cap": CAP, "temperature": TEMPERATURE,
        "control": "frozen request as the application sends it (no reasoning_effort: provider default)",
        "candidate": {"reasoning_effort": CANDIDATE_EFFORT},
        "max_requests": MAX_REQUESTS, "retries": 0, "total_reservation": integrity["total_reservation"],
        "pairs": integrity["pairs"], "order": integrity["slots"],
        "stop_conditions": STOP_REASONS, "capacity_target_tokens": CAPACITY_TARGET,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("verify")
    sub.add_parser("plan")
    run = sub.add_parser("run")
    run.add_argument("--eligibility", type=Path, required=True)
    run.add_argument("--authorize-live", action="store_true")
    run.add_argument("--truncation-stop", choices=("any-arm", "candidate-arm"), default="any-arm")
    assess = sub.add_parser("assess")
    assess.add_argument("run_dir", type=Path)
    admit = sub.add_parser("admit")
    admit.add_argument("--eligibility", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command == "admit":
        try:
            result = offline_admission(args.eligibility)
        except (IntegrityError, OSError, ValueError, KeyError) as exc:
            print(f"INTEGRITY FAILURE: {exc}")
            return 2
        print(json.dumps(result, indent=2))
        print("ADMISSION GO" if result["admitted"] else "ADMISSION NO-GO")
        return 0 if result["admitted"] else 2

    if args.command in {"verify", "plan"}:
        try:
            integrity = verify_integrity()
        except (IntegrityError, OSError, ValueError, KeyError) as exc:
            print(f"INTEGRITY FAILURE: {exc}")
            return 2
        print(f"Frozen artifacts verified: {integrity['frozen_artifacts_verified']}/{MANIFEST_ENTRIES}; "
              f"historical checkpoints: {len(integrity['historical_checkpoints'])}/{len(HISTORICAL)}; "
              f"pairs differ only in reasoning_effort: {len(integrity['pairs'])}/5; "
              f"reservation {integrity['total_reservation']:,} tokens over {len(integrity['slots'])} requests.")
        if args.command == "plan":
            write_json(OUT_ROOT / "plan.json", plan_document(integrity))
            for slot in integrity["slots"]:
                print(f"  {slot['slot']:>2}  {slot['case']:<24} {slot['arm']:<9} "
                      f"{slot['reservation']['total']:>5}  {slot['request_sha256'][:16]}")
            print(f"Plan written: {rel(OUT_ROOT / 'plan.json')}")
        return 0
    if args.command == "run":
        if not args.authorize_live:
            print("Refused: pass --authorize-live to confirm the separately authorized ten-request experiment.")
            return 2
        if "app.config" in sys.modules or os.environ.get("PYTHON_DOTENV_DISABLED") != "1":
            print("Refused: application settings were imported, so dotenv isolation is not proven.")
            return 2
        code, state = run_experiment(eligibility=args.eligibility, truncation_stop=args.truncation_stop)
        if code == 2:
            print(f"Refused before any request: {state['reason']}: {state['detail']}")
        else:
            print(f"Status: {state['status']}. Requests sent: {state['requests_sent']}. "
                  f"Outcome: {state['summary']['outcome']}.")
            if state.get("stop"):
                print(f"Stop: {state['stop']['reason']} after slot {state['stop']['after_slot']}.")
            print(f"RUN DIR: {state['run_dir']}")
        return code
    state = read_json(args.run_dir / "state.json")
    for record in state["requests"]:
        response = args.run_dir / "responses" / f"{record['slot']:02d}-{record['case']}-{record['arm']}.txt"
        content = response.read_text(encoding="utf-8") if response.is_file() else None
        payload = read_json(FROZEN / "ab" / record["case"] / f"{record['arm']}-request.json")
        expected = read_json(FROZEN / "ab" / record["case"] / "expected-verdicts.json")
        record["assessment"] = assess_response(record["case"], payload, expected,
                                               status_code=record.get("http_status"), content=content,
                                               finish_reason=record.get("finish_reason"))
    state["summary"] = summarize(state)
    print(json.dumps(state["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
