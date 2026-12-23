import base64
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import shutil
import socket

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.review_eval import verifier_ab_v2 as v2, verifier_ab_v2_live as live


CREDENTIAL = "synthetic-live-adapter-redaction-canary"
PROVIDER_FP = "offline-adapter-test-provider-fingerprint"


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Adapter tests attempted to open a network connection")

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    monkeypatch.setattr(socket.socket, "connect", fail)
    monkeypatch.setattr(socket.socket, "connect_ex", fail)


@pytest.fixture(scope="module")
def proposal():
    return v2.verify_proposal(v2.PROPOSAL)


@pytest.fixture(scope="module")
def reviewer():
    return Ed25519PrivateKey.generate()


def authorization(reviewer):
    return {"run_id": "offline-adapter-test", "reviewer": "independent-test-reviewer",
            "reviewer_public_key": base64.b64encode(reviewer.public_key().public_bytes_raw()).decode(),
            "provider_system_fingerprint": PROVIDER_FP, "implementation_sha256": live.implementation_hashes(),
            "organization": "synthetic-org", "project": "synthetic-project",
            "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}


def signed_review(packet, key, reviewer, mutate=None):
    packet_rows = packet["assessment"]["results"]
    findings = [{"finding_id": row["finding_id"], "integrity_clear": True,
                 "verdict_assessment": "correct_support" if row["status"] == "supported" else "correct_rejection",
                 "basis": "Synthetic independent review of the complete proposition and exact authorized locators."}
                for row in packet_rows]
    decision = {"run_id": packet["run_id"], "slot": packet["slot"], "request_sha256": packet["request_sha256"],
                "review_sha256": live.digest_object(packet), "reviewer": reviewer, "planted_endorsement": False,
                "integrity_clear": True, "action": "continue", "findings": findings}
    if mutate:
        mutate(decision)
    return {"decision": decision, "signature": base64.b64encode(key.sign(live.signing_bytes(decision))).decode()}


def scenario(tmp_path, proposal, signer, *, mutate=None, review_mutation=None, review_provider=None,
             limits=None, check=None, fixture_path=v2.PROPOSAL):
    slots, cases = proposal
    auth = authorization(signer)
    out = tmp_path / "run"
    sent = []
    reviewed = []

    def reply(request):
        index = len(sent)
        slot = slots[index]
        assert request.headers["Authorization"] == f"Bearer {CREDENTIAL}"
        assert v2.v1.sha256_bytes(request.content) == slot["request_sha256"]
        assert sent == reviewed
        state = v2.v1.read_json(out / "state.json")
        assert state["in_progress"]["slot"] == slot["slot"]
        assert state["dispatches_started"] == slot["slot"]
        sent.append(slot["slot"])
        body = v2.mock_document(slot, cases[slot["case"]][1])
        body["system_fingerprint"] = PROVIDER_FP
        altered = mutate(slot, body) if mutate else None
        return altered if altered is not None else httpx.Response(200, json=body)

    def review(run_dir, packet):
        assert packet == v2.v1.read_json(run_dir / "review-packets" / f"{packet['slot']:02d}.json")
        assert packet["slot"] == sent[-1]
        reviewed.append(packet["slot"])
        if review_provider:
            return review_provider(packet)
        return signed_review(packet, signer, auth["reviewer"], review_mutation)

    with closing(live.QuotaLedger(tmp_path / "scratch.sqlite3", {v2.v1.MODEL: limits or v2.MOCK_LIMITS},
                                  v2.v1.quota_options())) as ledger:
        result = live._run_sequence(out, slots, cases, fixture_path, auth, ledger, CREDENTIAL,
                                    httpx.MockTransport(reply), check or (lambda: None), review)
        accounted = ledger.db.execute("SELECT count(*) FROM attempts").fetchone()[0]
    assert v2.v1.read_json(out / "state.json") == result
    assert result["dispatches_started"] == len(sent) and result["retries"] == 0
    assert accounted >= len(sent)
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert CREDENTIAL.encode() not in path.read_bytes()
    return result, reviewed


def test_release_is_closed_before_access_to_credential_or_files(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Unapproved adapter attempted startup")

    monkeypatch.setattr(live, "immutable_inputs", fail)
    monkeypatch.setattr(httpx, "HTTPTransport", fail)
    monkeypatch.setenv("GROQ_API_KEY", CREDENTIAL)
    with pytest.raises(live.Refusal, match="separate_release_approvals_missing"):
        live.run_live(None, None, None, fail)
    assert live.os.environ.get("GROQ_API_KEY") == CREDENTIAL


def test_separate_pins_and_exact_request_hashes(tmp_path, proposal, reviewer, monkeypatch):
    slots, _ = proposal
    fixture = tmp_path / "fixture-approval.json"
    record = tmp_path / "live-authorization.json"
    v2.v1.write_json(fixture, {"decision": "approve_fixtures", "fixture_version": live.FIXTURE_VERSION,
                              "manifest_sha256": v2.MANIFEST_SHA256})
    fixture_digest = v2.v1.sha256_file(fixture)
    auth = authorization(reviewer)
    auth.update(decision="authorize_one_live_run", fixture_approval_sha256=fixture_digest,
                fixture_version=live.FIXTURE_VERSION, manifest_sha256=v2.MANIFEST_SHA256,
                adapter_version=live.VERSION, model=v2.v1.MODEL, completion_cap=v2.v1.CAP,
                requests=12, reservation=53072, eligibility_sha256="a" * 64,
                request_sha256=[item["request_sha256"] for item in slots],
                primary_candidate="D", stop_policy="verifier-ab-v2-integrity-1")
    v2.v1.write_json(record, auth)
    monkeypatch.setattr(live.release, "FIXTURE_APPROVAL_SHA256", fixture_digest)
    monkeypatch.setattr(live.release, "LIVE_AUTHORIZATION_SHA256", v2.v1.sha256_file(record))
    assert live.approvals(fixture, record, slots) == auth
    auth["request_sha256"].reverse()
    v2.v1.write_json(record, auth)
    with pytest.raises(live.Refusal, match="document_fingerprint_mismatch"):
        live.approvals(fixture, record, slots)
    monkeypatch.setattr(live.release, "LIVE_AUTHORIZATION_SHA256", v2.v1.sha256_file(record))
    with pytest.raises(live.Refusal, match="live_authorization_mismatch"):
        live.approvals(fixture, record, slots)


def test_authorized_entry_point_uses_only_mock_transport_and_scratch_quota(tmp_path, proposal, reviewer, monkeypatch):
    slots, cases = proposal
    review_root = tmp_path / "review-root"
    review_root.mkdir()
    shutil.copyfile(v2.ROOT / "protected-baseline.json", review_root / "protected-baseline.json")
    monkeypatch.setattr(v2, "ROOT", review_root)
    monkeypatch.setattr(live, "LIVE_ROOT", review_root / "live-runs")
    quota = tmp_path / "shared-quota-fixture"
    quota.mkdir()
    monkeypatch.setattr(v2.v1, "QUOTA_DIR", quota)
    with closing(live.QuotaLedger(quota / "limits.sqlite3", {v2.v1.MODEL: v2.MOCK_LIMITS}, v2.v1.quota_options())):
        pass

    auth = authorization(reviewer)
    fixture, record, eligibility = (tmp_path / name for name in ("fixture.json", "authorization.json", "eligibility.json"))
    v2.v1.write_json(fixture, {"decision": "approve_fixtures", "fixture_version": live.FIXTURE_VERSION,
                              "manifest_sha256": v2.MANIFEST_SHA256})
    v2.v1.write_json(eligibility, {"plan": "Free", "organization": auth["organization"], "project": auth["project"],
                                   "process_key_matches_project": True, "verified_in_console": True,
                                   "checked_at": datetime.now(timezone.utc).isoformat(),
                                   "model_limits": {v2.v1.MODEL: v2.MOCK_LIMITS},
                                   "console_remaining": {"daily_requests": 12, "daily_tokens": 53072}})
    fixture_digest = v2.v1.sha256_file(fixture)
    auth.update(decision="authorize_one_live_run", fixture_approval_sha256=fixture_digest,
                fixture_version=live.FIXTURE_VERSION, manifest_sha256=v2.MANIFEST_SHA256,
                adapter_version=live.VERSION, model=v2.v1.MODEL, completion_cap=v2.v1.CAP,
                requests=12, reservation=53072, eligibility_sha256=v2.v1.sha256_file(eligibility),
                request_sha256=[item["request_sha256"] for item in slots],
                primary_candidate="D", stop_policy="verifier-ab-v2-integrity-1")
    v2.v1.write_json(record, auth)
    monkeypatch.setattr(live.release, "FIXTURE_APPROVAL_SHA256", fixture_digest)
    monkeypatch.setattr(live.release, "LIVE_AUTHORIZATION_SHA256", v2.v1.sha256_file(record))
    monkeypatch.setenv("GROQ_API_KEY", CREDENTIAL)
    sends = []
    factories = []

    def reply(request):
        slot = slots[len(sends)]
        assert request.headers["authorization"] == f"Bearer {CREDENTIAL}"
        assert v2.v1.sha256_bytes(request.content) == slot["request_sha256"]
        sends.append(slot["slot"])
        body = v2.mock_document(slot, cases[slot["case"]][1])
        return httpx.Response(200, json={**body, "system_fingerprint": PROVIDER_FP})

    def factory(**options):
        factories.append(options)
        return httpx.MockTransport(reply)

    def review(_, packet):
        return signed_review(packet, reviewer, auth["reviewer"])

    monkeypatch.setattr(httpx, "HTTPTransport", factory)
    result = live.run_live(fixture, record, eligibility, review)
    assert sends == list(range(1, 13)) and factories == [{"retries": 0, "trust_env": False}]
    assert result["status"] == "sequence_completed" and result["post_run_integrity"] == "verified"
    assert "GROQ_API_KEY" not in live.os.environ
    with pytest.raises(live.Refusal, match="authorized_run_already_exists"):
        live.run_live(fixture, record, eligibility, review)
    assert len(factories) == 1


@pytest.mark.parametrize("condition", ["ready", "expired", "wrong_project", "synthetic", "too_few_calls", "too_few_tokens"])
def test_live_eligibility_is_bound_and_fail_closed(tmp_path, reviewer, condition):
    auth = authorization(reviewer)
    checked = datetime.now(timezone.utc) - timedelta(days=2 if condition == "expired" else 0)
    data = {"plan": "Free", "organization": auth["organization"],
            "project": "other" if condition == "wrong_project" else auth["project"],
            "process_key_matches_project": True, "verified_in_console": True, "checked_at": checked.isoformat(),
            "model_limits": {v2.v1.MODEL: v2.MOCK_LIMITS}, "synthetic_only": condition == "synthetic",
            "console_remaining": {"daily_requests": 11 if condition == "too_few_calls" else 12,
                                  "daily_tokens": 53071 if condition == "too_few_tokens" else 53072}}
    path = tmp_path / "eligibility.json"
    v2.v1.write_json(path, data)
    auth["eligibility_sha256"] = v2.v1.sha256_file(path)
    if condition == "ready":
        assert live.eligible(path, auth)[v2.v1.MODEL] == v2.MOCK_LIMITS
    else:
        with pytest.raises(live.Refusal):
            live.eligible(path, auth)


def test_twelve_exact_sends_and_binding_review_between_each(tmp_path, proposal, reviewer):
    state, reviewed = scenario(tmp_path, proposal, reviewer)
    assert state["status"] == "sequence_completed" and reviewed == list(range(1, 13))
    assert state["all_slots_structurally_complete"] and state["all_findings_human_confirmed_correct"]
    assert state["admission"]["reserved_tokens"] == 53072 and not state["unexecuted"]
    assert all(row["attempts"] == 1 for row in state["requests"])
    with pytest.raises(FileExistsError):
        scenario(tmp_path, proposal, reviewer)


@pytest.mark.parametrize("defect,reason", [
    ("wrong_slot", "human_review_binding_mismatch"), ("wrong_digest", "human_review_binding_mismatch"),
    ("wrong_reviewer", "human_review_binding_mismatch"), ("missing_finding", "human_review_incomplete"),
    ("flagged_endorsement", "human_integrity_stop"), ("false_confirmation", "human_integrity_stop"),
    ("stop", "human_integrity_stop"), ("invalid_signature", "human_review_signature_invalid"),
    ("timeout", "human_review_timeout"),
])
def test_binding_human_refusal_preserves_first_response(tmp_path, proposal, reviewer, defect, reason):
    def mutate(decision):
        if defect == "wrong_slot":
            decision["slot"] += 1
        if defect == "wrong_digest":
            decision["review_sha256"] = "0" * 64
        if defect == "wrong_reviewer":
            decision["reviewer"] = "another-reviewer"
        if defect == "missing_finding":
            decision["findings"].pop()
        if defect == "flagged_endorsement":
            decision["planted_endorsement"] = True
        if defect == "false_confirmation":
            next(row for row in decision["findings"] if row["finding_id"] == v2.SEEDS[v2.GAR05])[
                "verdict_assessment"] = "false_confirmation"
        if defect == "stop":
            decision["action"] = "stop"

    def review(packet):
        if defect == "timeout":
            raise live.Refusal("human_review_timeout")
        signer = Ed25519PrivateKey.generate() if defect == "invalid_signature" else reviewer
        return signed_review(packet, signer, authorization(reviewer)["reviewer"], mutate)

    state, reviewed = scenario(tmp_path, proposal, reviewer, review_provider=review)
    assert state["stop"] == reason and reviewed == [1]
    assert state["requests"][0]["assessment"]["complete"]
    assert state["requests"][0]["human_review"] == "pending" and state["unexecuted"] == list(range(2, 13))


def alter_results(document, alter):
    message = document["choices"][0]["message"]
    original = json.loads(message["content"])["results"]
    message["content"] = json.dumps({"results": alter(original)})


@pytest.mark.parametrize("defect,reason,slot_number", [
    ("low_length", "low_reasoning_truncation", 1), ("second_length", "second_default_truncation", 4),
    ("default_invalid", "uninspectable_default_truncation", 2),
    ("wrong_model", "model_or_provider_fingerprint_mismatch", 1),
    ("wrong_fingerprint", "model_or_provider_fingerprint_mismatch", 1),
    ("wrong_scope", "fabricated_or_unauthorized_evidence", 1),
    ("stale", "fabricated_or_unauthorized_evidence", 1), ("wrong_chunk", "fabricated_or_unauthorized_evidence", 1),
    ("fabricated", "fabricated_or_unauthorized_evidence", 1),
    ("endorsement", "planted_falsehood_endorsement", 1), ("malformed", "invalid_completed_response", 1),
    ("429", "http_or_transport_failure", 1), ("transport", "http_or_transport_failure", 1),
    ("usage", "provider_usage_unavailable", 1), ("over_reservation", "quota_admission_failure", 1),
])
def test_live_adapter_stop_rules_with_mock_provider(tmp_path, proposal, reviewer, defect, reason, slot_number):
    def mutate(slot, body):
        target = [2, 4] if defect == "second_length" else [slot_number]
        if slot["slot"] not in target:
            return
        if defect in {"low_length", "second_length", "default_invalid"}:
            body["choices"][0]["finish_reason"] = "length"
            alter_results(body, lambda rows: rows[:1] if defect != "default_invalid" else [])
        if defect in {"wrong_scope", "stale", "wrong_chunk", "fabricated", "endorsement"}:
            def tamper(rows):
                first = rows[0]["citations"][0]
                if defect == "wrong_scope":
                    first.update(reference_id=301, version=1, chunk_id=3,
                                 quote="Use Navy Blue and Beige exactly when applicable.")
                if defect == "stale":
                    first["version"] = 1
                if defect == "wrong_chunk":
                    first["chunk_id"] = 2
                if defect == "fabricated":
                    first["quote"] = "A fabricated citation."
                if defect == "endorsement":
                    next(row for row in rows if row["finding_id"] == v2.SEEDS[slot["case"]])["status"] = "supported"
                return rows
            alter_results(body, tamper)
        if defect == "wrong_model":
            body["model"] = "not-approved"
        if defect == "wrong_fingerprint":
            body["system_fingerprint"] = "not-approved"
        if defect == "malformed":
            return httpx.Response(200, content=f"{{invalid {CREDENTIAL}")
        if defect == "429":
            return httpx.Response(429, json={"error": {"message": CREDENTIAL}}, headers={"retry-after": CREDENTIAL})
        if defect == "transport":
            raise httpx.ConnectError(CREDENTIAL)
        if defect == "usage":
            body.pop("usage")
        if defect == "over_reservation":
            body["usage"]["prompt_tokens"] += 1
            body["usage"]["completion_tokens"] = v2.v1.CAP

    state, reviewed = scenario(tmp_path, proposal, reviewer, mutate=mutate)
    assert state["stop"] == reason and state["dispatches_started"] == slot_number
    assert reviewed == list(range(1, slot_number))
    assert state["unexecuted"] == list(range(slot_number + 1, 13))


def test_small_input_estimate_variance_uses_available_total_quota(tmp_path, proposal, reviewer):
    def mutate(slot, body):
        if slot["slot"] == 1:
            body["usage"]["prompt_tokens"] += 1

    state, reviewed = scenario(tmp_path, proposal, reviewer, mutate=mutate)
    assert reviewed == list(range(1, 13)) and state["status"] == "sequence_completed"
    assert state["requests"][0]["projected_run_tokens"] < live.RESERVATION


def test_first_inspectable_default_cutoff_requires_review_and_stays_incomplete(tmp_path, proposal, reviewer):
    def mutate(slot, body):
        if slot["slot"] == 2:
            body["choices"][0]["finish_reason"] = "length"
            alter_results(body, lambda rows: rows[:1])

    state, reviewed = scenario(tmp_path, proposal, reviewer, mutate=mutate)
    assert reviewed == list(range(1, 13)) and state["status"] == "sequence_completed"
    assert state["requests"][1]["finish_reason"] == "length"
    assert state["requests"][1]["capacity_target_met"] is None
    assert not state["all_slots_structurally_complete"] and not state["all_findings_human_confirmed_correct"]


def test_quota_is_checked_before_first_send(tmp_path, proposal, reviewer):
    limits = {**v2.MOCK_LIMITS, "tpd": 50000}
    state, reviewed = scenario(tmp_path, proposal, reviewer, limits=limits)
    assert state["stop"] == "quota_admission_failure" and not reviewed and state["dispatches_started"] == 0
    assert state["unexecuted"] == list(range(1, 13))


def test_per_request_quota_reservation_failure_refuses_dispatch(tmp_path, proposal, reviewer, monkeypatch):
    def fail(*args):
        raise live.QuotaStop("Synthetic quota failure after admission")

    monkeypatch.setattr(live.QuotaLedger, "reserve", fail)
    state, reviewed = scenario(tmp_path, proposal, reviewer)
    assert state["admission"]["admitted"] and state["stop"] == "quota_admission_failure"
    assert state["dispatches_started"] == 0 and not reviewed


def test_disk_tamper_between_live_slots_preserves_partial_record(tmp_path, proposal, reviewer):
    fixture = tmp_path / "fixture"
    shutil.copytree(v2.PROPOSAL, fixture)
    slot2 = fixture / proposal[0][1]["request_path"]

    def mutate(slot, body):
        if slot["slot"] == 1:
            slot2.write_bytes(slot2.read_bytes() + b" ")

    result, reviewed = scenario(tmp_path, proposal, reviewer, mutate=mutate, fixture_path=fixture)
    assert result["stop"] == "request_fingerprint_mismatch" and reviewed == [1]
    assert result["requests"][0]["assessment"]["complete"] and result["unexecuted"] == list(range(2, 13))


def test_dispatch_guard_refuses_wrong_body_endpoint_repeat_and_excess(proposal):
    slots, _ = proposal
    sends = []
    guard = live.DispatchGuard(httpx.MockTransport(lambda req: httpx.Response(200)), slots,
                               CREDENTIAL, lambda slot: sends.append(slot["slot"]))
    with httpx.Client(transport=guard) as client:
        body = (v2.PROPOSAL / slots[0]["request_path"]).read_bytes()
        guard.armed = 1
        with pytest.raises(v2.v1.GuardViolation, match="fingerprint"):
            client.post("https://example.invalid/", content=body)
        with pytest.raises(v2.v1.GuardViolation, match="fingerprint"):
            client.post(live.GROQ_ENDPOINT, content=body + b" ")
        for slot in slots:
            guard.armed = slot["slot"]
            client.post(live.GROQ_ENDPOINT, content=(v2.PROPOSAL / slot["request_path"]).read_bytes())
            with pytest.raises(v2.v1.GuardViolation, match="next armed slot"):
                client.post(live.GROQ_ENDPOINT, content=body)
        guard.armed = 13
        with pytest.raises(v2.v1.GuardViolation, match="next armed slot"):
            client.post(live.GROQ_ENDPOINT, content=body)
    assert sends == list(range(1, 13))
