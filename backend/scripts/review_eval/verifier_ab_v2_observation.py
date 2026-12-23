"""Observe the provider fingerprint on the existing first slot, then require separate continuation."""

from __future__ import annotations

import argparse
import base64
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from time import monotonic, sleep, time

import httpx
from cryptography.exceptions import InvalidSignature

from . import verifier_ab_v2 as v2, verifier_ab_v2_live as live
from . import verifier_ab_v2_observation_release as release
from . import verifier_v2_review_tools as tools
from .quota import QuotaLedger, exclusive_run, number, read_eligibility, reset_seconds

VERSION = "verifier-ab-v2-observation-1"
FIRST_HASH = "7d28a1217e596932fc078a324ea4a833120bad9f62a971da1fd978146bf7e76c"
FIRST_RESERVATION = 4453
REMAINING = 48619
CONTINUATION_PATH = "continuation-authorization.json"
SENSITIVE_HEADERS = {"authorization", "proxy-authorization", "cookie", "set-cookie", "x-api-key", "api-key"}
FINGERPRINT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,159}")
JSON_STRING = re.compile(r'"(?:\\.|[^"\\])*"')
require = live.require
v1 = v2.v1


def implementation_hashes():
    return {**live.implementation_hashes(), Path(__file__).name: v1.sha256_file(Path(__file__)),
            "verifier_v2_review_tools.py": v1.sha256_file(Path(tools.__file__)),
            "verifier_ab_v2_observation_operator.py": v1.sha256_file(
                Path(__file__).with_name("verifier_ab_v2_observation_operator.py"))}


def first_authorization_fields(slots):
    return {
        "decision": "authorize_fingerprint_observation_slot_1", "adapter_version": VERSION,
        "fixture_version": live.FIXTURE_VERSION, "fixture_approval_sha256": tools.APPROVAL_SHA256,
        "manifest_sha256": v2.MANIFEST_SHA256, "local_transport_snapshot_sha256": tools.SNAPSHOT_SHA256,
        "implementation_sha256": implementation_hashes(), "model": v1.MODEL, "completion_cap": v1.CAP,
        "capacity_target": v1.CAPACITY_TARGET, "requests": v2.MAX_REQUESTS, "reservation": live.RESERVATION,
        "max_retries": 0, "max_fallbacks": 0, "first_slot_reservation": FIRST_RESERVATION,
        "remaining_reservation": REMAINING, "first_slot": 1, "first_slot_request_sha256": FIRST_HASH,
        "request_sha256": [slot["request_sha256"] for slot in slots], "provider_system_fingerprint": None,
        "fingerprint_observation_basis": "authenticated_advance_fingerprint_unavailable",
        "primary_candidate": "D", "stop_policy": "verifier-ab-v2-integrity-1",
    }


def first_approval(path, slots):
    fixture_pin, pin = release.FIXTURE_APPROVAL_SHA256, release.FIRST_SLOT_AUTHORIZATION_SHA256
    require(fixture_pin == tools.APPROVAL_SHA256 and isinstance(pin, str) and re.fullmatch(r"[0-9a-f]{64}", pin)
            and pin != fixture_pin, "first_slot_release_approvals_missing")
    auth = live.read_document(path, pin)
    expected = first_authorization_fields(slots)
    require(all(field in auth and type(auth[field]) is type(value) and auth[field] == value
                for field, value in expected.items()), "first_slot_authorization_mismatch")
    for name in ("run_id", "reviewer", "continuation_authorizer", "organization", "project"):
        value = auth.get(name)
        require(isinstance(value, str) and 0 < len(value) <= 160 and value.strip() == value, "authority_identity_missing")
    require(re.fullmatch(r"[a-z0-9][a-z0-9-]{7,63}", auth["run_id"]) is not None, "invalid_run_id")
    require(isinstance(auth.get("eligibility_sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", auth["eligibility_sha256"]),
            "invalid_eligibility_fingerprint")
    live.validate_expiry(auth)
    reviewer = live.reviewer_key(auth)
    require(reviewer.public_bytes_raw() != owner_key(auth).public_bytes_raw(), "reviewer_and_continuation_keys_must_differ")
    return auth, pin


def owner_key(auth):
    return live.reviewer_key({"reviewer_public_key": auth.get("continuation_public_key")})


def redact_text(value, credential, depth=0):
    """Also redact a credential echoed as an escaped JSON string, keeping the rest of the body text."""
    def redact_string(match):
        try:
            decoded = json.loads(match[0])
        except ValueError:
            return match[0]
        sanitized = redact_text(decoded, credential, depth + 1) if depth < 8 and "\\" in decoded else live.redact(decoded, credential)
        return json.dumps(sanitized, ensure_ascii=False) if sanitized != decoded else match[0]

    return live.redact(JSON_STRING.sub(redact_string, value), credential)


def extract_fingerprint(response, credential):
    if response.status_code != 200:
        return None, None
    try:
        body = response.json(object_pairs_hook=v2.unique_fields)
    except (ValueError, RecursionError):
        return None, "malformed_provider_envelope"
    if not isinstance(body, dict):
        return None, "malformed_provider_envelope"
    value = body.get("system_fingerprint")
    if value is None or isinstance(value, str) and not value.strip():
        return None, "provider_fingerprint_missing_or_empty"
    if (not isinstance(value, str) or not FINGERPRINT.fullmatch(value) or credential in value
            or value == v2.FINGERPRINT):
        return None, "provider_fingerprint_malformed"
    return value, None


class ObservationGuard(live.DispatchGuard):
    """Archive the first complete envelope before assessment or quota processing returns."""

    def __init__(self, transport, slots, credential, before_send, path, expectation):
        # Capture before the ordinary guard collapses any duplicate headers during redaction.
        super().__init__(ResponseCapture(transport, self.capture), slots, credential, before_send)
        self.path, self.expectation = path, expectation
        self.envelope_sha256 = None
        self.fingerprint_error = None

    def capture(self, response):
        # Do not persist sensitive response header values in the quota trace or ledger.
        headers = []
        for name, value in response.headers.multi_items():
            redacted = "[redacted]" if name.casefold() in SENSITIVE_HEADERS else live.redact(value, self.credential)
            headers.append([live.redact(name, self.credential), redacted])
        for name in SENSITIVE_HEADERS.intersection(response.headers):
            response.headers[name] = "[redacted]"
        if self.sent_count == 1:
            response.read()
            envelope = {"status_code": response.status_code, "reason_phrase": response.reason_phrase,
                        "http_version": response.http_version,
                        "headers": headers, "body_text": redact_text(response.text, self.credential),
                        "body_encoding": response.encoding, "capture": "complete_decoded_redacted_http_response"}
            v1.write_json(self.path, live.redact(envelope, self.credential))
            self.envelope_sha256 = v1.sha256_file(self.path)
            fingerprint, self.fingerprint_error = extract_fingerprint(response, self.credential)
            if fingerprint is not None:
                self.expectation["provider_system_fingerprint"] = fingerprint


class ResponseCapture(httpx.BaseTransport):
    def __init__(self, delegate, capture):
        self.delegate, self.capture = delegate, capture

    def handle_request(self, request):
        response = self.delegate.handle_request(request)
        try:
            self.capture(response)
        except BaseException:
            response.close()
            raise
        return response

    def close(self):
        self.delegate.close()


def continuation_form(state, auth):
    observation = state["observation"]
    return {
        "action": "authorize_slots_2_through_12", "run_id": state["run_id"], "first_slot": 1,
        "first_slot_authorization_sha256": state["first_slot_authorization_sha256"],
        "manifest_sha256": v2.MANIFEST_SHA256, "first_slot_request_sha256": FIRST_HASH,
        "response_envelope_sha256": observation["response_envelope_sha256"],
        "observed_provider_fingerprint": observation["observed_provider_fingerprint"],
        "signed_reviewer_sha256": live.digest_object(state["requests"][0]["human_review"]),
        "continuation_authorizer": auth["continuation_authorizer"], "first_next_slot": 2, "last_slot": 12,
        "requests_remaining": 11, "remaining_reservation": REMAINING,
        "remaining_request_sha256": auth["request_sha256"][1:], "eligibility_sha256": None, "expires_at": None,
    }


def verify_continuation(document, state, auth, eligibility_path):
    decision = document.get("decision")
    require(isinstance(decision, dict), "invalid_continuation_document")
    try:
        owner_key(auth).verify(base64.b64decode(document["signature"], validate=True), live.signing_bytes(decision))
    except (InvalidSignature, KeyError, TypeError, ValueError) as exc:
        raise live.Refusal("invalid_continuation_signature") from exc
    expected = continuation_form(state, auth)
    require(set(expected) == set(decision) and all(expected[k] == decision[k] and type(expected[k]) is type(decision[k])
                for k in expected if k not in {"eligibility_sha256", "expires_at"}), "continuation_binding_mismatch")
    require(state["status"] == "awaiting_continuation_authorization" and state["dispatches_started"] == 1
            and "continuation" not in state, "continuation_replay_or_wrong_state")
    live.validate_expiry(auth)
    live.validate_expiry(decision)
    require(datetime.fromisoformat(decision["expires_at"]) <= datetime.fromisoformat(auth["expires_at"]),
            "continuation_exceeds_observation_expiry")
    return continuation_eligibility(decision, state, auth, eligibility_path)


def continuation_eligibility(decision, state, auth, path):
    live.validate_expiry(auth)
    live.validate_expiry(decision)
    digest = decision.get("eligibility_sha256")
    require(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest), "invalid_continuation_eligibility_hash")
    evidence = live.read_document(path, digest)
    remaining = evidence.get("console_remaining")
    require(evidence.get("synthetic_only") is not True and evidence.get("organization") == auth["organization"]
            and evidence.get("project") == auth["project"] and isinstance(remaining, dict)
            and type(remaining.get("daily_requests")) is int and remaining["daily_requests"] >= 11
            and type(remaining.get("daily_tokens")) is int and remaining["daily_tokens"] >= REMAINING,
            "continuation_free_plan_or_console_budget_unverified")
    limits, reason = read_eligibility(path, {v1.MODEL})
    require(reason is None and v1.sha256_file(path) == digest, "continuation_eligibility_invalid_or_expired")
    require(datetime.fromisoformat(evidence["checked_at"]) >= datetime.fromisoformat(state["observation"]["received_at"]),
            "continuation_eligibility_predates_observation")
    return limits


def remaining_admission(ledger, slots):
    result = v1.admission_precheck(ledger, slots, ledger.options)
    require(result["requests"] == 11 and result["reserved_tokens"] == REMAINING, "remaining_reservation_mismatch")
    observed = ledger.db.execute("SELECT observed_at, headers FROM rate_state WHERE model = ?", (v1.MODEL,)).fetchone()
    headers = json.loads(observed[1]) if observed else {}
    limits = ledger.limits[v1.MODEL]
    for kind, limit, check in (("requests", "rpd", "model_requests_24h"), ("tokens", "tpm", "single_request_tpm")):
        value = number(headers.get(f"x-ratelimit-limit-{kind}"))
        if value is not None and value > 0:
            maximum = min(value, limits[limit])
            if limit == "rpd":
                maximum = ledger.scheduling_limit(maximum)
            item = result["checks"][check]
            item.update(limit=maximum, ok=item["projected"] <= maximum)
    remaining = number(headers.get("x-ratelimit-remaining-requests"))
    reset = reset_seconds(headers.get("x-ratelimit-reset-requests"))
    if observed and remaining is not None and observed[0] + (86400 if reset is None else reset) > time():
        result["checks"]["observed_daily_requests_remaining"] = {"projected": 11, "limit": remaining, "ok": remaining >= 11}
    result["admitted"] = all(item["ok"] for item in result["checks"].values())
    return result


def approval_packet(state, slot, record):
    return {"run_id": state["run_id"], "slot": slot["slot"], "request_sha256": slot["request_sha256"],
            "fixture_manifest_sha256": v2.MANIFEST_SHA256, "request_path": slot["request_path"],
            "response_sha256": live.digest_object(record), "diagnostic_cutoff": record["finish_reason"] == "length",
            "assessment": record["assessment"]}


def review_first(document, packet, auth):
    signed = live.verify_review(document, packet, live.reviewer_key(auth), auth["reviewer"])
    decision = signed["decision"]
    require(decision.get("full_envelope_reviewed") is True
            and decision.get("fingerprint_confirmed") is True
            and decision.get("response_envelope_sha256") == packet["response_envelope_sha256"]
            and decision.get("observed_provider_fingerprint") == packet["observed_provider_fingerprint"],
            "first_review_fingerprint_or_envelope_unconfirmed")
    require(all(row["verdict_assessment"] in {"correct_support", "correct_rejection"}
                for row in decision["findings"]), "first_slot_correctness_unconfirmed")
    return signed


class ObservationRun:
    def __init__(self, run_dir, slots, cases, auth, first_pin, ledger, credential):
        require(len(slots) == 12 and slots[0]["slot"] == 1 and slots[0]["case"] == v2.GAR05
                and slots[0]["arm"] == "D" and slots[0]["request_sha256"] == FIRST_HASH
                and slots[0]["reservation"]["total"] == FIRST_RESERVATION
                and sum(slot["reservation"]["total"] for slot in slots[1:]) == REMAINING,
                "observation_slot_plan_mismatch")
        run_dir.mkdir(parents=True, exist_ok=False)
        self.path, self.slots, self.cases = run_dir, slots, cases
        self.auth, self.ledger, self.credential = auth, ledger, credential
        self.expectation = {"provider_system_fingerprint": None}
        self.trace = {"calls": [], "throttling_ms": 0.0, "quota_wait_ms": 0.0}
        self.state = {"run_id": auth["run_id"], "adapter_version": VERSION, "manifest_sha256": v2.MANIFEST_SHA256,
                      "first_slot_authorization_sha256": first_pin, "status": "preflight", "stop": None,
                      "dispatches_started": 0, "requests": [], "unexecuted": list(range(1, 13))}
        self.cutoffs, self.accounted, self.remaining = 0, 0, live.RESERVATION
        self.continuation, self.continuation_path = None, None
        self.envelope_path = self.path / "slot-01-response-envelope.json"
        self.persist()

    def persist(self):
        v1.write_json(self.path / "state.json", live.redact(self.state, self.credential))

    def check_eligibility(self, slot, initial_path):
        require(implementation_hashes() == self.auth["implementation_sha256"]
                and v1.sha256_file(v2.PROPOSAL / "MANIFEST.sha256") == v2.MANIFEST_SHA256,
                "implementation_or_manifest_fingerprint_mismatch")
        if slot == 1:
            limits = live.eligible(initial_path, self.auth)
        else:
            require(self.continuation is not None and self.state["status"] == "running", "separate_continuation_required")
            limits = continuation_eligibility(self.continuation, self.state, self.auth, self.continuation_path)
        require(limits == self.ledger.limits, "quota_attestation_limits_changed")

    def run(self, transport, initial_path, collect_review, collect_continuation):
        def before_send(slot):
            self.check_eligibility(slot["slot"], initial_path)
            self.state["dispatches_started"] += 1
            self.state["unexecuted"].remove(slot["slot"])
            self.state["in_progress"] = {"slot": slot["slot"], "state": "dispatch_started",
                                         "request_sha256": slot["request_sha256"]}
            self.persist()

        guard = ObservationGuard(transport, self.slots, self.credential, before_send, self.envelope_path, self.expectation)
        options = v1.quota_options()
        with httpx.Client(transport=live.BoundedQuotaTransport(guard, self.ledger, options, self.trace), trust_env=False,
                          follow_redirects=False, timeout=v1.REQUEST_TIMEOUT_SECONDS) as client:
            try:
                self.check_eligibility(1, initial_path)
                self.state["admission"] = live.quota_admission(self.ledger, self.slots)
                require(self.state["admission"]["admitted"], "quota_admission_failure")
                self.state["status"] = "running"
                for slot in self.slots:
                    self.check_eligibility(slot["slot"], initial_path)
                    record = self.execute(client, guard, slot)
                    self.review(slot, record, collect_review, collect_continuation)
                    self.cutoffs += record["finish_reason"] == "length"
                self.state["status"] = "sequence_completed"
                self.state["all_slots_structurally_complete"] = all(r["assessment"]["complete"] for r in self.state["requests"])
                self.state["all_findings_human_confirmed_correct"] = self.state["all_slots_structurally_complete"] and all(
                    item["verdict_assessment"] in {"correct_support", "correct_rejection"}
                    for r in self.state["requests"] for item in r["human_review"]["decision"]["findings"])
            except (KeyboardInterrupt, EOFError):
                self.state.update(status="stopped", stop="operator_interrupted")
            except live.Refusal as exc:
                self.state.update(status="stopped", stop=str(exc))
            except (OSError, ValueError, KeyError, TypeError, RuntimeError):
                self.state.update(status="stopped", stop="adapter_or_artifact_failure")
            finally:
                self.state["retries"] = sum(item["retry"] != 0 for call in self.trace["calls"] for item in call["attempts"])
                self.persist()
        return live.redact(self.state, self.credential)

    def execute(self, client, guard, slot):
        record, error = live.execute_slot(client, guard, self.trace, slot, self.cases, v2.PROPOSAL,
                                          self.expectation, self.credential, self.cutoffs)
        for field in ("response_content", "response_body_without_structured_content"):
            if isinstance(record.get(field), str):
                record[field] = redact_text(record[field], self.credential)
        if slot["slot"] == 1 and guard.envelope_sha256:
            self.state["observation"] = {"response_envelope_sha256": guard.envelope_sha256,
                                         "observed_provider_fingerprint": self.expectation["provider_system_fingerprint"],
                                         "trust_basis": "provider_reported_on_experimental_slot_1",
                                         "received_at": v1.now_iso()}
            if guard.fingerprint_error:
                error = guard.fingerprint_error
        self.remaining -= slot["reservation"]["total"]
        if record.get("input_tokens") is not None and record.get("completion_tokens") is not None:
            self.accounted += record["input_tokens"] + record["completion_tokens"]
            record["accounted_tokens_through_slot"] = self.accounted
            record["projected_run_tokens"] = self.accounted + self.remaining
            if error is None and record["projected_run_tokens"] > live.RESERVATION:
                error = "quota_admission_failure"
                record["quota_stop"] = "projected_tokens_exceed_authorized_ceiling"
        if error:
            record["capacity_target_met"] = None
        record.update(slot=slot["slot"], request_sha256=slot["request_sha256"], case=slot["case"], arm=slot["arm"],
                      reservation=slot["reservation"], stop=error)
        self.state["requests"].append(record)
        self.state.pop("in_progress", None)
        self.persist()
        require(error is None, error)
        return record

    def review(self, slot, record, collect_review, collect_continuation):
        packet = approval_packet(self.state, slot, record)
        first = slot["slot"] == 1
        if first:
            require(record["assessment"]["complete"] and self.expectation["provider_system_fingerprint"],
                    "first_slot_completion_or_fingerprint_missing")
            packet.update(self.state["observation"])
            packet["response_envelope_path"] = self.envelope_path.name
            self.state["status"] = "awaiting_first_slot_review"
        v1.write_json(self.path / "review-packets" / f"{slot['slot']:02d}.json", packet)
        record["human_review"] = "pending"
        self.persist()
        started = monotonic()
        signed = collect_review(self.path, packet)
        require(monotonic() - started <= live.REVIEW_SECONDS, "human_review_timeout")
        if first:
            signed = review_first(signed, packet, self.auth)
        else:
            signed = live.verify_review(signed, packet, live.reviewer_key(self.auth), self.auth["reviewer"])
            require(all(row["verdict_assessment"] != "unclear" for row in signed["decision"]["findings"]),
                    "human_review_requires_escalation")
        require(live.redact(signed, self.credential) == signed, "credential_found_in_human_review")
        record["human_review"] = signed
        if first:
            self.state["status"] = "awaiting_continuation_authorization"
            self.persist()
            document, eligibility_path = collect_continuation(self.path, self.state, self.auth)
            self.continue_after_review(document, eligibility_path)
        self.persist()

    def continue_after_review(self, document, path):
        require(self.continuation is None, "continuation_replay_or_wrong_state")
        require(v1.sha256_file(self.envelope_path) == self.state["observation"]["response_envelope_sha256"],
                "first_response_envelope_changed")
        packet = live.read_document(self.path / "review-packets" / "01.json")
        record = self.state["requests"][0]
        require(packet == {**approval_packet(self.state, self.slots[0], {
            key: value for key, value in record.items() if key != "human_review"
        }), **self.state["observation"], "response_envelope_path": self.envelope_path.name}, "first_review_packet_changed")
        review_first(record["human_review"], packet, self.auth)
        limits = verify_continuation(document, self.state, self.auth, path)
        require(live.redact(document, self.credential) == document, "credential_found_in_continuation")
        require(limits == self.ledger.limits, "quota_attestation_limits_changed")
        self.state["remaining_admission"] = remaining_admission(self.ledger, self.slots[1:])
        require(self.state["remaining_admission"]["admitted"], "remaining_quota_admission_failure")
        self.continuation, self.continuation_path = document["decision"], path
        self.state["continuation"] = document
        self.state["status"] = "running"
        self.persist()


def operator_continuation(run_dir, state, auth):
    approval = run_dir / CONTINUATION_PATH
    template = run_dir / "continuation-form.json"
    tools.write_new(template, continuation_form(state, auth))
    print(f"Paused after slot 1. Separate signed continuation required at {approval}.", flush=True)
    while not approval.is_file():
        live.validate_expiry(auth)
        sleep(0.25)
    return live.read_document(approval), run_dir / "continuation-eligibility.json"


def run_live(first_path, eligibility_path):
    require(release.FIXTURE_APPROVAL_SHA256 and release.FIRST_SLOT_AUTHORIZATION_SHA256,
            "first_slot_release_approvals_missing")
    slots, cases, historical = tools.verify_setup()
    auth, pin = first_approval(first_path, slots)
    limits = live.eligible(eligibility_path, auth)
    run_dir = live.LIVE_ROOT / auth["run_id"]
    require(live.LIVE_ROOT.resolve() == v2.ROOT.resolve() / "live-runs", "redirected_live_output_directory")
    require(not run_dir.exists(), "authorized_run_already_exists")
    quota = v1.QUOTA_DIR
    require((quota / "limits.sqlite3").is_file(), "shared_quota_ledger_missing")
    with exclusive_run(quota / "live.lock"):
        require(not run_dir.exists(), "authorized_run_already_exists")
        with closing(QuotaLedger(quota / "limits.sqlite3", limits, v1.quota_options())) as ledger:
            require(live.quota_admission(ledger, slots)["admitted"], "quota_admission_failure")
            credential = os.environ.pop("GROQ_API_KEY", "").strip()
            require(bool(credential), "process_credential_missing")
            run = ObservationRun(run_dir, slots, cases, auth, pin, ledger, credential)
            with closing(httpx.HTTPTransport(retries=0, trust_env=False)) as transport:
                run.run(transport, eligibility_path, live.operator_review, operator_continuation)
            try:
                require(tools.verify_setup()[2] == historical, "historical_integrity_mismatch")
                run.state["post_run_integrity"] = "verified"
            except (OSError, ValueError, KeyError, RuntimeError):
                run.state["prior_stop"] = run.state["stop"]
                run.state.update(status="stopped", stop="post_run_integrity_mismatch", post_run_integrity="failed")
            run.persist()
            return live.redact(run.state, credential)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect")
    inspect.add_argument("--first-authorization", type=Path)
    run = commands.add_parser("run")
    run.add_argument("--first-authorization", type=Path, required=True)
    run.add_argument("--eligibility", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "inspect":
            slots, _, _ = tools.verify_setup()
            if args.first_authorization is not None:
                first_approval(args.first_authorization, slots)
            print(json.dumps({"adapter": VERSION, "first_slot_hash": FIRST_HASH, "first_slot_reserved": FIRST_RESERVATION,
                              "remaining_reserved": REMAINING, "implementation_sha256": implementation_hashes(),
                              "fixture_approval_pin": release.FIXTURE_APPROVAL_SHA256,
                              "first_slot_authorization_pin": release.FIRST_SLOT_AUTHORIZATION_SHA256}, indent=2))
            return 0
        state = run_live(args.first_authorization, args.eligibility)
        print(json.dumps({name: state[name] for name in ("run_id", "status", "dispatches_started", "stop")}))
        return 0 if state["status"] == "sequence_completed" else 3
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        print(f"Observation refused: {exc if isinstance(exc, live.Refusal) else type(exc).__name__}")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
