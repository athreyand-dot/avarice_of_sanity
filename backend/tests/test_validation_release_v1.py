"""Targeted offline controls for the candidate-bound release entry points."""

import base64
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import httpx
import pytest

from scripts.review_eval import integrated_release_v1 as integrated
from scripts.review_eval import observation_release_v1 as observation
from scripts.review_eval import validation_release as release


live, tools = observation.live, observation.tools


@pytest.fixture(scope="module")
def candidate():
    return observation.inspect_candidate()


def test_candidate_verifies_frozen_bodies_and_historical_guard_still_refuses(candidate):
    decision, slots, _ = candidate
    assert decision["fixture_approval_sha256"] == tools.APPROVAL_SHA256
    assert slots[0]["request_sha256"] == observation.obs.FIRST_HASH
    assert [slot["slot"] for slot in slots] == list(range(1, 13))
    assert sum(slot["reservation"]["total"] for slot in slots) == 53072
    with pytest.raises(live.Refusal, match="protected_input_fingerprint_mismatch"):
        live.immutable_inputs()
    assert live.release.FIXTURE_APPROVAL_SHA256 is None
    assert live.release.LIVE_AUTHORIZATION_SHA256 is None
    assert observation.obs.release.FIXTURE_APPROVAL_SHA256 is None
    assert observation.obs.release.FIRST_SLOT_AUTHORIZATION_SHA256 is None


def test_changed_protected_bytes_fail_closed(monkeypatch):
    digest = release.digest

    def altered(path):
        return "0" * 64 if Path(path).name == "gpt-oss-120b.json" else digest(path)

    monkeypatch.setattr(release, "digest", altered)
    with pytest.raises(live.Refusal, match="protected_input_changed"):
        release.verify_candidate()


def sign(directory, decision, role, key):
    # In-memory keys are scoped to this test and never installed in machine trust.
    document = {"decision": decision, "role": role}
    signature = base64.b64encode(key.sign(live.signing_bytes(document))).decode("ascii")
    path = directory / f"{decision['action']}.{role}.json"
    tools.write_new(path, {**document, "signature": signature})
    return path


def test_exact_fixture_and_first_slot_pins_require_independent_signatures(candidate, tmp_path, monkeypatch):
    decision, slots, _ = candidate
    keys = {role: Ed25519PrivateKey.generate() for role in release.ENROLLMENT_ROLES}
    authorities = {role: {"name": role, "public_key": tools.public_key(keys[role])} for role in release.ROLES}
    monkeypatch.setattr(release, "trust", lambda: authorities)
    monkeypatch.setattr(observation, "inspect_candidate", lambda: candidate)
    for role in ("reviewer", "continuation_authorizer"):
        tools.write_new(tmp_path / f"{role}-enrollment.json", release.enrollment(role, role, keys[role], decision))
    expiry = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    eligible = {"organization": "test-organization", "project": "test-project"}
    tools.write_new(tmp_path / "eligibility.json", eligible)
    auth = {**observation.obs.first_authorization_fields(slots), **observation.enrolled_ids(tmp_path, decision), **eligible,
            "executable_release_sha256": live.digest_object(decision), "run_id": "test-run-offline",
            "expires_at": expiry, "eligibility_sha256": release.digest(tmp_path / "eligibility.json")}
    path = tmp_path / "first-slot-authorization.json"
    tools.write_new(path, auth)
    pin = release.digest(path)
    account, launch = observation.launch_decisions(decision, auth, pin)
    sign(tmp_path, decision, "release_owner", keys["release_owner"])
    with pytest.raises(live.Refusal, match="missing_signed_approval:observation-release.release_reviewer.json"):
        observation.verify_launch(tmp_path, active=False)
    sign(tmp_path, decision, "release_reviewer", keys["release_reviewer"])
    sign(tmp_path, account, "account_owner", keys["account_owner"])
    sign(tmp_path, launch, "execution_owner", keys["execution_owner"])
    with pytest.raises(live.Refusal, match="missing_signed_approval:observation-first-slot.release_owner.json"):
        observation.verify_launch(tmp_path, active=False)
    signature = sign(tmp_path, launch, "release_owner", keys["execution_owner"])
    with pytest.raises(live.Refusal, match="approval_signature_invalid"):
        observation.verify_launch(tmp_path, active=False)
    signature.unlink()
    sign(tmp_path, launch, "release_owner", keys["release_owner"])
    assert observation.verify_launch(tmp_path, active=False)[5] == pin
    auth["expires_at"] = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    path.write_text(json.dumps(auth), encoding="utf-8")
    with pytest.raises(live.Refusal, match="approval_binding_mismatch"):
        observation.verify_launch(tmp_path, active=False)


def test_enrollment_refuses_role_swapping_and_duplicate_authorities(tmp_path):
    key = Ed25519PrivateKey.generate()
    candidate = {"candidate_source_sha256": "a" * 64}
    path = tmp_path / "enrollment.json"
    tools.write_new(path, release.enrollment("reviewer", "Independent reviewer", key, candidate))
    assert release.enrolled(path, "reviewer", candidate)["public_key"] == tools.public_key(key)
    with pytest.raises(live.Refusal, match="enrollment_scope_mismatch"):
        release.enrolled(path, "continuation_authorizer", candidate)
    trust = {"version": "kalai-validation-trust-v1", "roles": {
        role: {"name": role, "public_key": tools.public_key(key)} for role in release.ROLES}}
    with pytest.raises(live.Refusal, match="authorities_must_be_independent"):
        release.checked_trust(trust)


def test_prompted_credential_is_bound_to_attested_project(monkeypatch):
    credential = "synthetic-process-credential-for-offline-test"
    evidence = {"organization": "test", "project": "one",
                "credential_binding": release.credential_commitment("test", "one", credential)}
    monkeypatch.setattr(release, "prompt_credential", lambda: credential)
    assert release.credential_for(evidence) == credential
    with pytest.raises(live.Refusal, match="does_not_match_attestation"):
        release.credential_for({**evidence, "project": "two"})


def test_final_transport_revalidates_before_delegating():
    sent = []
    transport = httpx.MockTransport(lambda request: sent.append(request) or httpx.Response(200))

    def failed():
        raise live.Refusal("candidate_changed")

    guarded = release.CheckedTransport(transport, failed)
    with pytest.raises(live.Refusal, match="candidate_changed"):
        guarded.handle_request(httpx.Request("POST", integrated.GROQ_ENDPOINT))
    assert sent == []


def test_integrated_release_exact_primary_pins_and_conservative_semantic_ceilings():
    document, _ = integrated.read_package()
    assert document["version"] == integrated.VERSION
    assert document["evaluator_v7_sha256"] == release.V7
    assert (document["max_retries"], document["max_fallbacks"], document["qualifying_live_rows"]) == (0, 0, 0)
    assert set(document["arm_plans"]) == set("ABCD")
    primaries = set()
    for arm in document["arm_plans"].values():
        assert len(arm["slots"]) == 10
        current = []
        for slot in arm["slots"]:
            measured, limit = slot["mock_reservation"], slot["reservation"]
            assert measured["total"] <= limit["total"]
            if slot["stage"] == "primary":
                assert measured == limit
                current.append((slot["case"], slot["body_sha256"], limit["completion"]))
            else:
                assert limit["completion"] == 1800 and limit["input"] == 4000
        primaries.add(tuple(current))
    assert len(primaries) == 1
    assert [(case, cap) for case, _, cap in primaries.pop()] == list(integrated.CASES.items())


def test_integrated_signed_primary_hash_refuses_drift_without_dispatch(tmp_path):
    from app.ai_provider import formal_text_response_format

    row = {"case": {"id": "GAR-01", "work_type": "text"}, "trial": 1}
    state = integrated.new_state([row], {"candidate_source_sha256": "a" * 64, "evaluator_v7_sha256": release.V7},
                                 "D", "test-run", authorization="b" * 64)
    journal = integrated.ReleaseJournal(tmp_path, state, create=True)
    sent = []
    trace = {"calls": [], "throttling_ms": 0.0}
    _, _, _, quota = integrated.inputs()
    policy = [{"reservation": {"input": 6000, "completion": 2800}, "body_sha256": "c" * 64}]
    transport = integrated.CaseTransport(journal, state, row, {**quota, "formal_text_primary_completion_cap": 2800},
                                         None, trace, httpx.MockTransport(lambda request: sent.append(request)), policy, "test")
    request = httpx.Request("POST", integrated.GROQ_ENDPOINT, json={
        "model": integrated.MODEL, "max_completion_tokens": 1600, "response_format": formal_text_response_format(False),
        "messages": [{"role": "system", "content": "Synthetic"}, {"role": "user", "content": "{}"}]})
    with pytest.raises(integrated.QuotaStop, match="signed release"):
        transport.handle_request(request)
    assert journal.attempts(row) == []
    assert sent == []


def test_integrated_fingerprint_failure_preserves_the_single_attempt(tmp_path):
    from app.ai_provider import formal_text_response_format

    row = {"case": {"id": "GAR-02", "work_type": "text"}, "trial": 1}
    state = integrated.new_state([row], {"candidate_source_sha256": "a" * 64, "evaluator_v7_sha256": release.V7},
                                 "D", "test-run", authorization="b" * 64)
    journal = integrated.ReleaseJournal(tmp_path, state, create=True)
    _, _, _, quota = integrated.inputs()
    request = httpx.Request("POST", integrated.GROQ_ENDPOINT, json={
        "model": integrated.MODEL, "max_completion_tokens": 1600, "response_format": formal_text_response_format(False),
        "messages": [{"role": "system", "content": "Synthetic"}, {"role": "user", "content": "{}"}]})
    pins = [{"reservation": {"input": 6000, "completion": 1600}, "body_sha256": sha256(request.content).hexdigest()}]
    response = {"model": integrated.MODEL, "system_fingerprint": "changed",
                "usage": {"prompt_tokens": 10, "completion_tokens": 1, "total_tokens": 11},
                "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
    trace = {"calls": [], "throttling_ms": 0.0}
    transport = integrated.CaseTransport(journal, state, row, quota, None, trace,
                                         httpx.MockTransport(lambda _: httpx.Response(200, json=response)), pins, "approved")
    with pytest.raises(integrated.QuotaStop, match="provider fingerprint changed"):
        transport.handle_request(request)
    with pytest.raises(integrated.QuotaStop, match="duplicated a stage"):
        transport.handle_request(request)
    attempt, = journal.attempts(row)
    assert attempt["disposition"] == "completed" and attempt["usage"]["total_tokens"] == 11
