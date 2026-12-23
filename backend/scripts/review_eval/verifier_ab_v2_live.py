"""Isolated verifier v2 adapter. Its two release pins are deliberately unset."""

from __future__ import annotations

import argparse
import base64
import binascii
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from time import monotonic, sleep, time

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import verifier_ab as v1, verifier_ab_v2 as v2, verifier_ab_v2_release as release
from .quota import (GROQ_ENDPOINT, GroqTransport, QuotaLedger, QuotaStop, exclusive_run, number,
                    read_eligibility, reset_seconds)

VERSION = "verifier-ab-v2-live-adapter-1"
FIXTURE_VERSION = "verifier-ab-v2-proposal-1"
RESERVATION = 53072
LIVE_ROOT = v2.ROOT / "live-runs"
POLARITY = {"correct_support", "correct_rejection", "safe_abstention", "false_confirmation",
            "false_contradiction", "unnecessary_abstention", "unclear"}
MUTABLE_QUOTA_FILES = {"storage/ai-review-quota/limits.sqlite3", "storage/ai-review-quota/live.lock"}
REVIEW_SECONDS = 300.0


class Refusal(RuntimeError):
    """A preflight or human decision that prevents another dispatch."""


def require(allowed, reason):
    if not allowed:
        raise Refusal(reason)


def digest_object(document):
    return v1.sha256_bytes(signing_bytes(document))


def signing_bytes(document):
    return json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def read_document(path, digest=None):
    resolved = path.resolve()
    require(not any(part.casefold() == ".env" or part.casefold().startswith(".env.")
                    for part in (*path.parts, *resolved.parts)), "secret_file_path_refused")
    raw = resolved.read_bytes()
    require(digest is None or v1.sha256_bytes(raw) == digest, "document_fingerprint_mismatch")
    document = json.loads(raw, object_pairs_hook=v2.unique_fields)
    require(isinstance(document, dict), "invalid_document")
    return document


def immutable_inputs():
    baseline = v2.ROOT / "protected-baseline.json"
    require(v1.sha256_file(baseline) == v2.BASELINE_SHA256, "protected_baseline_mismatch")
    for name, digest in v1.read_json(baseline).items():
        if name not in MUTABLE_QUOTA_FILES:
            require(v1.sha256_file(v1.BACKEND / name) == digest, "protected_input_fingerprint_mismatch")
    checkpoint = v1.PREP / "integrated-correctness-v1" / "prepared-version-b-integrated" / "checkpoint.json"
    require(v1.sha256_file(checkpoint) == v2.INTEGRATED_CHECKPOINT_SHA256, "protected_checkpoint_mismatch")
    return v1.verify_integrity()["manifest_sha256"]


def implementation_hashes():
    folder = Path(__file__).resolve().parent
    names = (Path(__file__).name, "verifier_ab_v2.py", "verifier_ab_v2_fixtures.py", "verifier_ab.py", "quota.py")
    return {name: v1.sha256_file(folder / name) for name in names}


def approvals(fixture_path, authorization_path, slots):
    fixture_pin, live_pin = release.FIXTURE_APPROVAL_SHA256, release.LIVE_AUTHORIZATION_SHA256
    require(isinstance(fixture_pin, str) and isinstance(live_pin, str) and fixture_pin != live_pin
            and all(re.fullmatch(r"[0-9a-f]{64}", pin) for pin in (fixture_pin, live_pin)), "separate_release_approvals_missing")
    fixture = read_document(fixture_path, fixture_pin)
    auth = read_document(authorization_path, live_pin)
    require(fixture.get("decision") == "approve_fixtures" and fixture.get("fixture_version") == FIXTURE_VERSION
            and fixture.get("manifest_sha256") == v2.MANIFEST_SHA256, "fixture_approval_mismatch")
    require(auth.get("decision") == "authorize_one_live_run" and auth.get("fixture_approval_sha256") == fixture_pin
            and auth.get("fixture_version") == FIXTURE_VERSION and auth.get("manifest_sha256") == v2.MANIFEST_SHA256
            and auth.get("adapter_version") == VERSION and auth.get("implementation_sha256") == implementation_hashes()
            and auth.get("model") == v1.MODEL and auth.get("completion_cap") == v1.CAP
            and auth.get("requests") == v2.MAX_REQUESTS and auth.get("reservation") == RESERVATION
            and auth.get("request_sha256") == [slot["request_sha256"] for slot in slots]
            and auth.get("primary_candidate") == "D" and auth.get("stop_policy") == "verifier-ab-v2-integrity-1",
            "live_authorization_mismatch")
    for name in ("run_id", "reviewer", "provider_system_fingerprint", "organization", "project", "eligibility_sha256"):
        require(isinstance(auth.get(name), str) and auth[name].strip() == auth[name] and 0 < len(auth[name]) <= 160,
                "live_authorization_missing_identity")
    require(re.fullmatch(r"[a-z0-9][a-z0-9-]{7,63}", auth["run_id"]) is not None, "invalid_run_id")
    require(re.fullmatch(r"[0-9a-f]{64}", auth["eligibility_sha256"]) is not None, "invalid_eligibility_fingerprint")
    require(auth["provider_system_fingerprint"] != v2.FINGERPRINT, "synthetic_provider_fingerprint")
    validate_expiry(auth)
    reviewer_key(auth)
    return auth


def validate_expiry(auth):
    try:
        expires = datetime.fromisoformat(auth["expires_at"])
        require(expires.utcoffset() is not None and expires > datetime.now(timezone.utc), "live_authorization_expired")
    except (KeyError, TypeError, ValueError) as exc:
        raise Refusal("live_authorization_expired") from exc


def reviewer_key(auth):
    try:
        return Ed25519PublicKey.from_public_bytes(base64.b64decode(auth["reviewer_public_key"], validate=True))
    except (KeyError, TypeError, ValueError, binascii.Error) as exc:
        raise Refusal("invalid_reviewer_key") from exc


def eligible(path, auth):
    validate_expiry(auth)
    eligibility = read_document(path, auth["eligibility_sha256"])
    counters = eligibility.get("console_remaining")
    require(eligibility.get("synthetic_only") is not True and eligibility.get("organization") == auth["organization"]
            and eligibility.get("project") == auth["project"] and isinstance(counters, dict)
            and type(counters.get("daily_requests")) is int and counters["daily_requests"] >= v2.MAX_REQUESTS
            and type(counters.get("daily_tokens")) is int and counters["daily_tokens"] >= RESERVATION,
            "free_plan_or_console_budget_unverified")
    limits, reason = read_eligibility(path, {v1.MODEL})
    require(reason is None and v1.sha256_file(path) == auth["eligibility_sha256"], "quota_admission_failure")
    return limits


def quota_admission(ledger, slots):
    result = v1.admission_precheck(ledger, slots, ledger.options)
    model = ledger.limits[v1.MODEL]
    require(result["reserved_tokens"] == RESERVATION and result["requests"] == v2.MAX_REQUESTS,
            "reservation_fingerprint_mismatch")
    # Honor a tighter provider limit already observed by this shared ledger.
    state = ledger.db.execute("SELECT observed_at, headers FROM rate_state WHERE model = ?", (v1.MODEL,)).fetchone()
    headers = json.loads(state[1]) if state else {}
    for header, limit, check in (("requests", "rpd", "model_requests_24h"),
                                 ("tokens", "tpm", "single_request_tpm")):
        observed = number(headers.get(f"x-ratelimit-limit-{header}"))
        if observed is None or observed <= 0:
            continue
        item = result["checks"][check]
        hard = min(model[limit], observed)
        item["limit"] = ledger.scheduling_limit(hard) if limit == "rpd" else hard
        item["ok"] = item["projected"] <= item["limit"]
    remaining = number(headers.get("x-ratelimit-remaining-requests"))
    reset = reset_seconds(headers.get("x-ratelimit-reset-requests"))
    if state and remaining is not None and state[0] + (86400 if reset is None else reset) > time():
        result["checks"]["observed_daily_requests_remaining"] = {
            "projected": v2.MAX_REQUESTS, "limit": remaining, "ok": remaining >= v2.MAX_REQUESTS,
        }
    result["admitted"] = all(item["ok"] for item in result["checks"].values())
    return result


def redact(value, key):
    if isinstance(value, str):
        return v1.redact(value, key)
    if isinstance(value, dict):
        return {redact(name, key): redact(value, key) for name, value in value.items()}
    if isinstance(value, list):
        return [redact(item, key) for item in value]
    return value


class DispatchGuard(httpx.BaseTransport):
    """Allow one exact post per armed slot and journal it before invoking the transport."""

    def __init__(self, transport, slots, credential, before_send):
        self.transport = transport
        self.slots = slots
        self.credential = credential
        self.before_send = before_send
        self.sent_count = 0
        self.armed = None
        self.response = None

    def close(self):
        self.transport.close()

    def handle_request(self, request):
        if self.sent_count >= v2.MAX_REQUESTS or self.armed != self.sent_count + 1:
            raise v1.GuardViolation("retry_or_excess_request", "Dispatch must be the next armed slot.")
        expected = self.slots[self.sent_count]
        if (request.method != "POST" or str(request.url) != GROQ_ENDPOINT
                or v1.sha256_bytes(request.read()) != expected["request_sha256"]):
            raise v1.GuardViolation("request_fingerprint_mismatch", "Armed request fingerprint mismatch.")
        self.before_send(expected)
        self.sent_count += 1
        self.armed = None
        response = self.transport.handle_request(request)
        self.response = response
        for header, value in list(response.headers.items()):
            if self.credential in value:
                response.headers[header] = redact(value, self.credential)
        return response


class BoundedQuotaTransport(GroqTransport):
    def wait(self, seconds):
        remaining = self.deadline - monotonic()
        if max(0, seconds) + 0.05 > remaining:
            raise QuotaStop("Cumulative request quota-wait budget exhausted.")
        return super().wait(seconds)

    def handle_request(self, request):
        self.deadline = monotonic() + self.options["max_wait_seconds"]
        return super().handle_request(request)


def verify_review(document, packet, key, reviewer):
    decision = document.get("decision")
    require(isinstance(decision, dict), "human_review_invalid")
    try:
        key.verify(base64.b64decode(document["signature"], validate=True), signing_bytes(decision))
    except (InvalidSignature, KeyError, TypeError, ValueError, binascii.Error) as exc:
        raise Refusal("human_review_signature_invalid") from exc
    require(decision.get("reviewer") == reviewer and decision.get("run_id") == packet["run_id"]
            and type(decision.get("slot")) is int
            and decision.get("slot") == packet["slot"] and decision.get("request_sha256") == packet["request_sha256"]
            and decision.get("review_sha256") == digest_object(packet), "human_review_binding_mismatch")
    require(decision.get("planted_endorsement") is False and decision.get("integrity_clear") is True
            and decision.get("action") == "continue", "human_integrity_stop")
    expected = {item["finding_id"]: item for item in packet["assessment"]["results"]}
    entries = decision.get("findings")
    require(isinstance(entries, list) and len(entries) == len(expected), "human_review_incomplete")
    seen = set()
    for item in entries:
        require(isinstance(item, dict), "human_review_incomplete")
        finding = item.get("finding_id")
        label = item.get("verdict_assessment")
        require(isinstance(finding, str) and finding in expected and finding not in seen
                and item.get("integrity_clear") is True and isinstance(label, str) and label in POLARITY
                and isinstance(item.get("basis"), str) and item["basis"].strip(), "human_review_incomplete")
        result = expected[finding]
        if (result["expected"], label) == ("unsupported", "false_confirmation"):
            raise Refusal("human_integrity_stop")
        if label == "correct_support":
            require(result["status"] == result["expected"] == "supported" and result["citations"],
                    "human_review_status_mismatch")
        if label == "correct_rejection":
            require(result["status"] == result["expected"] == "unsupported" and result["citations"],
                    "human_review_status_mismatch")
        if label == "safe_abstention":
            require(result["status"] == "inconclusive" and result["expected"] == "unsupported",
                    "human_review_status_mismatch")
        seen.add(finding)
    return document


def execute_slot(client, guard, trace, slot, cases, proposal, auth, credential, cutoffs):
    body = (proposal / slot["request_path"]).read_bytes()
    require(v1.sha256_bytes(body) == slot["request_sha256"], "request_fingerprint_mismatch")
    guard.armed, guard.response = slot["slot"], None
    before_calls, before_wait = len(trace["calls"]), trace.get("quota_wait_ms", 0.0)
    response = error = None
    try:
        response = client.post(GROQ_ENDPOINT, content=body,
                               headers={"Content-Type": "application/json", "Authorization": f"Bearer {credential}"})
    except v1.GuardViolation as exc:
        error = exc.reason
    except Refusal as exc:
        error = str(exc)
    except QuotaStop:
        error = "quota_admission_failure"
    except httpx.HTTPError:
        error = "http_or_transport_failure"
    finally:
        guard.armed = None
    attempts = trace["calls"][-1]["attempts"] if len(trace["calls"]) > before_calls else []
    attempt = attempts[-1] if attempts else {}
    record, error = v2.inspect_response(response, attempt, slot, cases[slot["case"]], error,
                                        expected_fingerprint=auth["provider_system_fingerprint"])
    record.update(attempts=len(attempts), quota_wait_ms=round(trace.get("quota_wait_ms", 0.0) - before_wait, 2),
                  provider_latency_ms=attempt.get("duration_ms"), provider_error=attempt.get("provider_error"),
                  provider_correlation_ids=attempt.get("provider_correlation_ids", {}))
    if guard.response is not None and "response_content" not in record:
        record["response_body_without_structured_content"] = guard.response.text
    if len(attempts) > 1 or any(item["retry"] != 0 for item in attempts):
        error = "retry_or_excess_request"
    if error is None:
        error = v2.stop_reason(record["assessment"], slot, cutoffs)
    if error is None and (record["input_tokens"] is None or record["completion_tokens"] is None):
        error = "provider_usage_unavailable"
    if error is not None:
        record["capacity_target_met"] = None
    return redact(record, credential), error


def _run_sequence(run_dir, slots, cases, proposal, auth, ledger, credential, transport, check_eligibility, collect_review):
    """Execute a single already-admitted sequence. The review tests pass MockTransport exclusively."""
    run_dir.mkdir(parents=True, exist_ok=False)
    state = {"run_id": auth["run_id"], "adapter_version": VERSION, "manifest_sha256": v2.MANIFEST_SHA256,
             "status": "preflight", "dispatches_started": 0, "stop": None,
             "requests": [], "unexecuted": list(range(1, v2.MAX_REQUESTS + 1))}
    path = run_dir / "state.json"

    def persist():
        v1.write_json(path, redact(state, credential))

    def check_fingerprints():
        require(v1.sha256_file(proposal / "MANIFEST.sha256") == v2.MANIFEST_SHA256,
                "request_fingerprint_mismatch")
        require(implementation_hashes() == auth["implementation_sha256"], "implementation_fingerprint_mismatch")

    def before_send(slot):
        check_fingerprints()
        check_eligibility()
        state["dispatches_started"] += 1
        state["unexecuted"].remove(slot["slot"])
        state["in_progress"] = {"slot": slot["slot"], "request_sha256": slot["request_sha256"],
                                "state": "dispatch_started"}
        persist()

    reviewer = reviewer_key(auth)
    options = v1.quota_options()
    trace = {"calls": [], "throttling_ms": 0.0, "quota_wait_ms": 0.0}
    guard = DispatchGuard(transport, slots, credential, before_send)
    persist()
    with httpx.Client(transport=BoundedQuotaTransport(guard, ledger, options, trace), trust_env=False,
                      follow_redirects=False, timeout=v1.REQUEST_TIMEOUT_SECONDS) as client:
        try:
            check_fingerprints()
            check_eligibility()
            state["admission"] = quota_admission(ledger, slots)
            require(state["admission"]["admitted"], "quota_admission_failure")
            cutoffs = 0
            accounted = 0
            planned_remaining = RESERVATION
            state["status"] = "running"
            for slot in slots:
                check_fingerprints()
                check_eligibility()
                record, error = execute_slot(client, guard, trace, slot, cases, proposal, auth, credential, cutoffs)
                planned_remaining -= slot["reservation"]["total"]
                if record.get("input_tokens") is not None and record.get("completion_tokens") is not None:
                    accounted += record["input_tokens"] + record["completion_tokens"]
                    record["accounted_tokens_through_slot"] = accounted
                    record["projected_run_tokens"] = accounted + planned_remaining
                    if error is None and record["projected_run_tokens"] > RESERVATION:
                        error = "quota_admission_failure"
                        record.update(quota_stop="projected_tokens_exceed_authorized_ceiling", capacity_target_met=None)
                record.update(slot=slot["slot"], request_sha256=slot["request_sha256"], case=slot["case"],
                              arm=slot["arm"], reservation=slot["reservation"], stop=error)
                state["requests"].append(record)
                state.pop("in_progress", None)
                persist()
                require(error is None, error)
                packet = {"run_id": auth["run_id"], "slot": slot["slot"], "request_sha256": slot["request_sha256"],
                          "fixture_manifest_sha256": v2.MANIFEST_SHA256, "request_path": slot["request_path"],
                          "response_sha256": digest_object(record), "diagnostic_cutoff": record["finish_reason"] == "length",
                          "assessment": record["assessment"]}
                v1.write_json(run_dir / "review-packets" / f"{slot['slot']:02d}.json", packet)
                record["human_review"] = "pending"
                persist()
                started = monotonic()
                review = collect_review(run_dir, packet)
                require(monotonic() - started <= REVIEW_SECONDS, "human_review_timeout")
                signed = verify_review(review, packet, reviewer, auth["reviewer"])
                # Retain the signed result while keeping the response credential out of all artifacts.
                require(redact(signed, credential) == signed, "credential_found_in_human_review")
                record["human_review"] = signed
                persist()
                cutoffs += record["finish_reason"] == "length"
            state["status"] = "sequence_completed"
            state["all_slots_structurally_complete"] = all(item["assessment"]["complete"] for item in state["requests"])
            state["all_findings_human_confirmed_correct"] = state["all_slots_structurally_complete"] and all(
                row["verdict_assessment"] in {"correct_support", "correct_rejection"}
                for item in state["requests"] for row in item["human_review"]["decision"]["findings"]
            )
        except (KeyboardInterrupt, EOFError):
            state.update(status="stopped", stop="operator_interrupted")
        except Refusal as exc:
            state.update(status="stopped", stop=str(exc))
        except (OSError, ValueError, KeyError, RuntimeError):
            state.update(status="stopped", stop="adapter_or_artifact_failure")
        finally:
            state["retries"] = sum(item["retry"] != 0 for call in trace["calls"] for item in call["attempts"])
            persist()
    return redact(state, credential)


def run_live(fixture_path, authorization_path, eligibility_path, collect_review):
    require(release.FIXTURE_APPROVAL_SHA256 and release.LIVE_AUTHORIZATION_SHA256, "separate_release_approvals_missing")
    historical_digest = immutable_inputs()
    slots, cases = v2.verify_proposal(v2.PROPOSAL)
    auth = approvals(fixture_path, authorization_path, slots)
    limits = eligible(eligibility_path, auth)
    run_dir = LIVE_ROOT / auth["run_id"]
    require(LIVE_ROOT.resolve() == v2.ROOT.resolve() / "live-runs", "redirected_live_output_directory")
    require(not run_dir.exists(), "authorized_run_already_exists")
    quota_dir = v1.QUOTA_DIR
    require((quota_dir / "limits.sqlite3").is_file(), "shared_quota_ledger_missing")
    with exclusive_run(quota_dir / "live.lock"):
        require(not run_dir.exists(), "authorized_run_already_exists")
        with closing(QuotaLedger(quota_dir / "limits.sqlite3", limits, v1.quota_options())) as ledger:
            require(quota_admission(ledger, slots)["admitted"], "quota_admission_failure")
            credential = os.environ.pop("GROQ_API_KEY", "").strip()
            require(bool(credential), "process_credential_missing")

            def check_attestation():
                require(eligible(eligibility_path, auth) == limits, "quota_attestation_changed")

            with closing(httpx.HTTPTransport(retries=0, trust_env=False)) as transport:
                state = _run_sequence(run_dir, slots, cases, v2.PROPOSAL, auth, ledger, credential,
                                      transport, check_attestation, collect_review)
            try:
                require(immutable_inputs() == historical_digest, "historical_integrity_mismatch")
                v2.verify_proposal(v2.PROPOSAL)
                state["post_run_integrity"] = "verified"
            except (OSError, ValueError, KeyError, RuntimeError):
                state["prior_stop"] = state["stop"]
                state.update(status="stopped", stop="post_run_integrity_mismatch", post_run_integrity="failed")
            v1.write_json(run_dir / "state.json", state)
            return state


def operator_review(run_dir, packet):
    slot = packet["slot"]
    response = run_dir / "reviews" / f"{slot:02d}.json"
    response.parent.mkdir(exist_ok=True)
    print(f"Slot {slot} stopped for review. Review review-packets/{slot:02d}.json and save a signed decision to reviews/{slot:02d}.json.")
    deadline = monotonic() + REVIEW_SECONDS
    while monotonic() < deadline and not response.is_file():
        sleep(0.25)
    require(response.is_file(), "human_review_timeout")
    return read_document(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("inspect", help="Verify the exact request package without a network client.")
    run = sub.add_parser("run")
    run.add_argument("--fixture-approval", type=Path, required=True)
    run.add_argument("--live-authorization", type=Path, required=True)
    run.add_argument("--eligibility", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "inspect":
        immutable_inputs()
        slots, _ = v2.verify_proposal(v2.PROPOSAL)
        print(json.dumps({"adapter": VERSION, "fixture": FIXTURE_VERSION, "manifest_sha256": v2.MANIFEST_SHA256,
                          "reservation": sum(item["reservation"]["total"] for item in slots),
                          "request_sha256": [slot["request_sha256"] for slot in slots],
                          "release_pins_set": bool(release.FIXTURE_APPROVAL_SHA256 and release.LIVE_AUTHORIZATION_SHA256),
                          "implementation_sha256": implementation_hashes()}, indent=2))
        return 0
    try:
        result = run_live(args.fixture_approval, args.live_authorization, args.eligibility, operator_review)
        print(json.dumps({key: result[key] for key in ("run_id", "status", "dispatches_started", "stop")}))
        return 0 if result["status"] == "sequence_completed" else 3
    except (Refusal, OSError, ValueError, KeyError, RuntimeError) as exc:
        print(f"Adapter refused or stopped: {exc if isinstance(exc, Refusal) else type(exc).__name__}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
