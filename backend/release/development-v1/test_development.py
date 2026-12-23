from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2])]

import authority as a
from execute import Journal, compare, integrated_stage, journal_state, verifier


KEY = "development-mock-secret-canary"
FP = "fp_development_control"
RUN_ID = "kalai-dev-20261222050000-controls"
IDENTITY = (RUN_ID, "sealed-candidate", "signed-envelope")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args, **kwargs):
        pytest.fail("External network forbidden for development control")

    connect = socket.socket.connect

    def loopback(sock, address):
        if address[0] in {"127.0.0.1", "::1"}:
            return connect(sock, address)
        deny()

    monkeypatch.setattr(socket, "getaddrinfo", deny)
    monkeypatch.setattr(socket.socket, "connect", loopback)
    monkeypatch.setattr(socket.socket, "connect_ex", deny)


@pytest.fixture(scope="module")
def plan():
    return a.formal.verify_fixture()


@pytest.fixture
def approved(tmp_path, plan):
    key = Ed25519PrivateKey.generate()
    owner = {"windows_account": "mock-owner", "windows_sid": "S-1-5-21-1", "public_key": a.tools.public_key(key)}
    path, auth_path = tmp_path / "eligibility.json", tmp_path / "authorization.json"
    now = datetime.now(timezone.utc)
    evidence = {"plan": "Free", "organization": "fixture-org", "project": "fixture-project",
                "checked_at": now.isoformat(), "verified_in_console": True, "process_key_matches_project": True,
                "model_available_in_project": True, "model_wire_limits": {"context_tokens": 10000, "max_completion_tokens": 3000},
                "console_evidence_reference": "synthetic console test evidence", "model_limits": {a.v2.v1.MODEL: a.v2.MOCK_LIMITS},
                "console_remaining": {"daily_requests": 25, "daily_tokens": 120000},
                "credential_binding": a.release.credential_commitment("fixture-org", "fixture-project", KEY)}
    a.tools.write_new(path, evidence)
    auth = a.decision(owner, RUN_ID, IDENTITY[1], path, evidence, now)
    a.tools.write_new(auth_path, a.sign(key, auth))
    return path, auth_path, auth, owner, key, evidence


def test_owner_approved_exact_candidate_and_project(approved, plan):
    path, authorization, auth, owner, _, _ = approved
    assert a.authorize(authorization, path, owner, IDENTITY[1], RUN_ID)[0] == auth
    assert a.eligibility(path, auth, plan[0], KEY)[a.v2.v1.MODEL] == a.v2.MOCK_LIMITS


@pytest.mark.parametrize("change", ["missing", "signature", "expired", "owner", "candidate", "project", "evaluator", "cap"])
def test_invalid_authorizations(approved, change):
    path, authorization, auth, owner, key, evidence = approved
    seal = IDENTITY[1]
    signed = a.sign(key, auth)
    if change == "missing":
        authorization = authorization.with_name("missing.json")
    elif change == "signature":
        signed["signature"] = "invalid"
    elif change == "expired":
        auth = a.decision(owner, RUN_ID, seal, path, evidence, datetime.now(timezone.utc) - timedelta(hours=3))
        signed = a.sign(key, auth)
    elif change == "owner":
        owner = {**owner, "windows_sid": "S-1-5-21-2"}
    elif change == "candidate":
        seal = "candidate-drift"
    else:
        field = {"project": "project", "evaluator": "evaluator_v7_sha256", "cap": "policy_sha256"}[change]
        signed = a.sign(key, {**auth, field: "changed"})
    if change != "missing":
        authorization.write_text(json.dumps(signed), encoding="utf-8")
    with pytest.raises((a.live.Refusal, OSError)):
        a.authorize(authorization, path, owner, seal, RUN_ID)


@pytest.mark.parametrize("change", ["paid", "stale", "headroom", "wrong_key", "model_not_available", "expiry"])
def test_free_eligibility_and_headroom(approved, plan, change):
    path, _, auth, owner, _, evidence = approved
    credential = KEY
    if change == "paid":
        evidence["plan"] = "Paid"
    elif change == "stale":
        evidence["checked_at"] = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    elif change == "headroom":
        evidence["console_remaining"]["daily_tokens"] = 53071
    elif change == "model_not_available":
        evidence["model_available_in_project"] = False
    elif change == "wrong_key":
        credential = "different-project-credential"
    path.write_text(json.dumps(evidence), encoding="utf-8")
    issued = datetime.now(timezone.utc) - timedelta(hours=3 if change == "expiry" else 0)
    auth = a.decision(owner, RUN_ID, IDENTITY[1], path, evidence, issued)
    with pytest.raises(a.live.Refusal):
        a.eligibility(path, auth, plan[0], credential)


def test_formal_authority_rejects_development_signature(approved):
    _, authorization, auth, owner, key, _ = approved
    formal_decision = a.release.approval("observation-release", candidate_source_sha256=a.SOURCE_SHA)
    output = authorization.with_name("observation-release.release_owner.json")
    a.tools.write_new(output, {**a.sign(key, auth), "role": "release_owner"})
    with pytest.raises(a.live.Refusal, match="approval_binding_mismatch"):
        a.release.verify_approval(output.parent, formal_decision, {"release_owner": owner}, "release_owner")


def test_development_seal_rejects_source_and_protected_drift(monkeypatch):
    assert a.sealed()[0] == a.release.digest(a.HERE / "candidate.json")
    original = a.release.digest

    def changed(path):
        return "0" * 64 if path.name == "execute.py" else original(path)

    monkeypatch.setattr(a.release, "digest", changed)
    with pytest.raises(a.live.Refusal, match="development_seal_mismatch"):
        a.sealed()

    def changed(path):
        return "1" * 64 if path.name == "protected-baseline.json" and path.parent == a.release.RELEASE else original(path)

    monkeypatch.setattr(a.release, "digest", changed)
    with pytest.raises(a.live.Refusal):
        a.sealed()


def study(tmp_path, plan, change=None):
    slots, cases = plan
    state = {"verifier_slots": []}
    sent = []

    def response(request):
        slot = slots[len(sent)]
        assert request.headers["authorization"] == f"Bearer {KEY}"
        assert sha256(request.content).hexdigest() == slot["request_sha256"]
        sent.append(slot["slot"])
        document = a.v2.mock_document(slot, cases[slot["case"]][1])
        document["system_fingerprint"] = FP
        if change:
            change(slot, document, request)
        return httpx.Response(200, json=document)

    with closing(a.live.QuotaLedger(tmp_path / "quota.sqlite3", {a.v2.v1.MODEL: a.v2.MOCK_LIMITS},
                                   a.v2.v1.quota_options())) as ledger:
        try:
            reserved = verifier(tmp_path / "verifier", slots, cases, IDENTITY, ledger,
                                httpx.MockTransport(response), KEY, lambda: None, state, lambda: None)
        except a.live.Refusal as exc:
            state["stop"] = str(exc)
            reserved = None
        state["ledger_attempts"] = ledger.db.execute("SELECT count(*) FROM attempts").fetchone()[0]
    return state, sent, reserved


def test_verifier_runs_all_twelve_once_and_qualifies_mock_arms(tmp_path, plan):
    state, sent, reserved = study(tmp_path, plan)
    assert sent == list(range(1, 13))
    assert reserved == (12, 53072)
    assert state["provider_fingerprint"] == FP
    assert all(record["automated_assessment"]["all_correct"] for record in state["verifier_slots"])
    assert all(row["qualified"] for row in compare(state["verifier_slots"])[0].values())
    assert len(list((tmp_path / "verifier/envelopes").glob("*.json"))) == 12
    assert all(KEY.encode() not in path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
    with pytest.raises(FileExistsError):
        study(tmp_path, plan)


@pytest.mark.parametrize("failure,expected,attempts", [
    ("ambiguous", "verifier_semantic_gate_requires_adjudication", 1),
    ("false", "planted_falsehood_endorsement", 1),
    ("unauthorized", "fabricated_or_unauthorized_evidence", 1),
    ("malformed", "invalid_completed_response", 1),
    ("low-cutoff", "low_reasoning_truncation", 1),
    ("second-default-cutoff", "second_default_truncation", 4),
    ("inspectable-default-cutoff", None, 12),
    ("missing-fingerprint", "provider_fingerprint_missing_or_empty", 1),
    ("changed-fingerprint", "model_or_provider_fingerprint_mismatch", 2),
    ("transport", "http_or_transport_failure", 1),
])
def test_verifier_stop_rules(tmp_path, plan, failure, expected, attempts):
    def change(slot, document, request):
        if slot["slot"] == 2 and failure == "changed-fingerprint":
            document["system_fingerprint"] = "fp_changed"
        if slot["slot"] == 2 and failure in {"inspectable-default-cutoff", "second-default-cutoff"}:
            document["choices"][0]["finish_reason"] = "length"
        if slot["slot"] == 4 and failure == "second-default-cutoff":
            document["choices"][0]["finish_reason"] = "length"
        if slot["slot"] != 1:
            return
        if failure == "transport":
            raise httpx.ReadTimeout("synthetic interruption", request=request)
        if failure == "missing-fingerprint":
            del document["system_fingerprint"]
        choice = document["choices"][0]
        if failure == "low-cutoff":
            choice["finish_reason"] = "length"
        payload = json.loads(choice["message"]["content"])
        seed = next(row for row in payload["results"] if row["finding_id"] == "criterion:factual_accuracy")
        if failure == "ambiguous":
            seed["explanation"] = "The polyester listing may match the specification."
        if failure == "false":
            seed["status"] = "supported"
        if failure == "unauthorized":
            seed["citations"][0]["chunk_id"] = -1
        choice["message"]["content"] = "{\"results\":" if failure == "malformed" else json.dumps(payload)

    state, sent, _ = study(tmp_path, plan, change)
    assert len(sent) == attempts == state["ledger_attempts"]
    assert state.get("stop") == expected
    if failure == "transport":
        assert state["verifier_slots"][0]["dispatch_attempts"][0]["disposition"] == "uncertain"
    if failure == "inspectable-default-cutoff":
        assert not compare(state["verifier_slots"])[0]["A"]["qualified"]


def test_whole_stage_quota_refuses_before_dispatch(tmp_path, plan):
    slots, cases = plan
    with closing(a.live.QuotaLedger(tmp_path / "quota.sqlite3", {a.v2.v1.MODEL: {**a.v2.MOCK_LIMITS, "tpd": 1000}},
                                   a.v2.v1.quota_options())) as ledger:
        with pytest.raises(a.live.Refusal, match="quota_admission_refused"):
            verifier(tmp_path / "verifier", slots, cases, IDENTITY, ledger, httpx.MockTransport(lambda _: pytest.fail()),
                     KEY, lambda: None, {"verifier_slots": []}, lambda: None)
        assert ledger.db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 0


def test_journal_keeps_abandoned_send_and_refuses_duplicate(tmp_path, plan):
    row = {"case": {"id": "mock-slot", "work_type": "text"}, "trial": 1, "retryable": True}
    state = journal_state(*IDENTITY, [row])
    journal = Journal(tmp_path, state, create=True)
    slot = plan[0][0]
    request = httpx.Request("POST", a.integrated.GROQ_ENDPOINT, content=(a.v2.PROPOSAL / slot["request_path"]).read_bytes())
    delegate = httpx.MockTransport(lambda _: (_ for _ in ()).throw(KeyboardInterrupt()))
    callback = journal._transport(state, row, a.v2.v1.quota_options(), delegate)
    with pytest.raises(KeyboardInterrupt):
        callback(request)
    journal.recover(state)
    assert journal.attempts(row)[0]["disposition"] == "uncertain"
    with pytest.raises(sqlite3.IntegrityError):
        callback(request)
    assert journal.reserved_usage() == (1, 4453)


def test_integrated_stage_uses_real_endpoints_journal_v7_and_history(tmp_path):
    plans = a.live.read_document(a.integrated.PACKAGE, a.PACKAGE_SHA)["arm_plans"]
    _, _, _, quota = a.integrated.inputs()
    state = {"integrated_cases": []}
    sent = []

    def mock(request):
        sent.append(sha256(request.content).hexdigest())
        response = a.integrated.mock_response(request).json()
        response.update(model=a.integrated.MODEL, system_fingerprint=FP,
                        usage={"prompt_tokens": 2000, "completion_tokens": 300, "total_tokens": 2300})
        return httpx.Response(200, json=response)

    with closing(a.live.QuotaLedger(tmp_path / "quota.sqlite3", {a.v2.v1.MODEL: a.v2.MOCK_LIMITS}, quota)) as ledger:
        result = integrated_stage(tmp_path / "integrated", "D", plans["D"]["slots"], FP, IDENTITY, ledger,
                                  httpx.MockTransport(mock), KEY, lambda: None, state, lambda: None)
    assert sent == [slot["body_sha256"] for slot in plans["D"]["slots"]]
    assert result["run"]["source"] == "development" and result["run"]["evaluator_version"] == "kalai-review-evaluator-v7"
    assert all(case["checks"]["history"] and case["checks"]["journal"] for case in state["integrated_cases"])
    assert not result["development_smoke_qualified"] and len(state["integrated_cases"]) == 5
