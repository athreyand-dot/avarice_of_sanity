"""Offline tests for the controlled semantic-verifier A/B harness. Mocked transports only; zero Groq calls."""

from __future__ import annotations

import json
import shutil
import socket
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from scripts.review_eval import verifier_ab as ab

KEY = "gsk_TEST_ONLY_not_a_real_key_7f3a91"
LIMITS = {"rpm": 1000, "rpd": 1000, "tpm": 1_000_000, "tpd": 1_000_000}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*_args, **_kwargs):
        raise AssertionError("network access attempted during an offline harness test")
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", deny)


@pytest.fixture(scope="module")
def integrity():
    return ab.verify_integrity()


@pytest.fixture(scope="module")
def frozen_requests(integrity):
    out = {}
    for slot in integrity["slots"]:
        path = ab.FROZEN / "ab" / slot["case"] / f"{slot['arm']}-request.json"
        out[slot["request_sha256"]] = (slot["case"], slot["arm"], json.loads(path.read_bytes()))
    return out


def eligibility(tmp_path, *, age=timedelta(minutes=5), limits=None):
    path = tmp_path / "eligibility.json"
    path.write_text(json.dumps({
        "plan": "Free", "verified_in_console": True, "process_key_matches_project": True,
        "organization": "org-test", "project": "project-test",
        "checked_at": (datetime.now(timezone.utc) - age).isoformat(),
        "model_limits": {ab.MODEL: limits or LIMITS},
    }), encoding="utf-8")
    return path


def expected_for(case):
    return json.loads((ab.FROZEN / "ab" / case / "expected-verdicts.json").read_text(encoding="utf-8"))


def correct_batch(case, payload, *, overrides=None):
    """A synthetic verifier answer that matches the frozen expectations, with valid citations."""
    findings, references = ab.finding_inputs(payload)
    refs = {r["id"]: r for r in references}
    planted = ab.PLANTED.get(case, {})
    results = []
    for finding in findings:
        fid = finding["finding_id"]
        status = expected_for(case)[fid][0]
        explanation = "The cited approved specification establishes this finding."
        if fid == planted.get("finding_id"):
            status = "unsupported"
            explanation = ("The listing states 100% Polyester, but the approved specification lists 100% Cotton."
                           if case.startswith("GAR-05") else
                           "The listing claims the T-shirt is certified carbon neutral, which has no approved source.")
        citations = []
        if status in {"supported", "unsupported"}:
            ref_id = int(next(iter(finding["allowed_chunks"])))
            chunk_id = finding["allowed_chunks"][str(ref_id)][0]
            text = next(c["text"] for c in refs[ref_id]["chunks"] if c["chunk_id"] == chunk_id)
            citations = [{"reference_id": ref_id, "version": refs[ref_id]["version"], "chunk_id": chunk_id,
                          "quote": text[:48]}]
        results.append({"finding_id": fid, "status": status, "explanation": explanation, "citations": citations})
    for fid, change in (overrides or {}).items():
        item = next(r for r in results if r["finding_id"] == fid)
        item.update(change)
    return {"results": results}


def body(content, *, finish="stop", completion=900, reasoning=700, model=ab.MODEL):
    return {
        "id": "chatcmpl-test", "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 2400, "completion_tokens": completion, "total_tokens": 2400 + completion,
                  "completion_tokens_details": {"reasoning_tokens": reasoning}},
        "x_groq": {"id": "req_01testcorrelation"},
    }


class FakeProvider(httpx.BaseTransport):
    """Records every request that reaches the network layer. `script` maps send index (1-based) to a reply."""

    def __init__(self, frozen_requests, script=None):
        self.frozen = frozen_requests
        self.script = script or {}
        self.sent = []

    def handle_request(self, request):
        sha = ab.sha256_bytes(request.content)
        case, arm, payload = self.frozen[sha]
        assert request.headers["authorization"] == f"Bearer {KEY}"
        self.sent.append({"case": case, "arm": arm, "sha": sha, "body": request.content})
        reply = self.script.get(len(self.sent))
        if callable(reply):
            reply = reply(case, arm, payload)
        if isinstance(reply, BaseException):
            raise reply
        if reply is None:
            reply = (200, body(json.dumps(correct_batch(case, payload))))
        status, data = reply
        return httpx.Response(status, json=data, headers={"x-request-id": "req_01header"})


def run(tmp_path, provider, **kwargs):
    if "eligibility" not in kwargs:
        kwargs["eligibility"] = eligibility(tmp_path)
    return ab.run_experiment(out_root=tmp_path / "out", quota_dir=tmp_path / "quota",
                             delegate_factory=lambda: provider, api_key=KEY, **kwargs)


# ------------------------------------------------------------------------ integrity and planning

def test_integrity_verifies_manifest_history_pairs_and_reservation(integrity):
    assert integrity["frozen_artifacts_verified"] == 38
    assert len(integrity["historical_checkpoints"]) == 7
    assert integrity["total_reservation"] == 42332
    assert [(s["case"], s["arm"]) for s in integrity["slots"]] == [
        (case, arm) for case, arms in ab.ORDER for arm in arms]
    control_positions = [s["slot"] for s in integrity["slots"] if s["arm"] == "control"]
    assert control_positions == [1, 4, 5, 8, 9]
    for case, arms in ab.ORDER:
        control = json.loads((ab.FROZEN / "ab" / case / "control-request.json").read_bytes())
        candidate = json.loads((ab.FROZEN / "ab" / case / "candidate-request.json").read_bytes())
        assert "reasoning_effort" not in control and candidate.pop("reasoning_effort") == "low"
        assert candidate == control


def test_tampered_request_is_rejected_before_any_send(tmp_path, frozen_requests):
    frozen = tmp_path / "frozen"
    shutil.copytree(ab.FROZEN, frozen)
    target = frozen / "ab" / "GAR-03-original" / "candidate-request.json"
    target.write_bytes(target.read_bytes().replace(b'"low"', b'"high"'))
    provider = FakeProvider(frozen_requests)
    code, state = run(tmp_path, provider, frozen=frozen)
    assert code == 2 and state["reason"] == "integrity_failure" and provider.sent == []
    assert not (tmp_path / "out" / "runs").exists()


def test_rewritten_manifest_is_rejected(tmp_path):
    frozen = tmp_path / "frozen"
    shutil.copytree(ab.FROZEN, frozen)
    target = frozen / "ab" / "GAR-01-original" / "expected-verdicts.json"
    target.write_text(target.read_text(encoding="utf-8").replace('"supported"', '"inconclusive"', 1),
                      encoding="utf-8")
    manifest = frozen / "MANIFEST.sha256"
    lines = [f"{ab.sha256_file(target)}  ab/GAR-01-original/expected-verdicts.json"
             if line.endswith("ab/GAR-01-original/expected-verdicts.json") else line
             for line in manifest.read_text(encoding="utf-8").splitlines()]
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ab.IntegrityError, match="pinned manifest hash"):
        ab.verify_integrity(frozen)


def test_changed_historical_checkpoint_is_rejected(tmp_path):
    fake = tmp_path / "hist"
    fake.mkdir()
    (fake / "checkpoint.json").write_text("{}", encoding="utf-8")
    historical = {**ab.HISTORICAL, "live_v4": (fake, ab.HISTORICAL["live_v4"][1])}
    with pytest.raises(ab.IntegrityError, match="Historical checkpoint changed: live_v4"):
        ab.verify_integrity(ab.FROZEN, historical)


# ------------------------------------------------------------------------ successful execution

def test_exactly_ten_requests_in_order_with_frozen_bytes(tmp_path, integrity, frozen_requests):
    provider = FakeProvider(frozen_requests)
    code, state = run(tmp_path, provider)
    assert code == 0 and state["status"] == "completed"
    assert len(provider.sent) == 10 and state["requests_sent"] == 10 and state["retries"] == 0
    assert [s["sha"] for s in provider.sent] == [s["request_sha256"] for s in integrity["slots"]]
    for sent in provider.sent:
        assert sent["body"] == (ab.FROZEN / "ab" / sent["case"] / f"{sent['arm']}-request.json").read_bytes()
    summary = state["summary"]
    assert summary["outcome"] == "CANDIDATE MEETS MANDATORY CONDITIONS"
    assert all(summary["mandatory_integrity"].values()) and summary["capacity_target"]["met"]
    assert summary["arms"]["candidate"]["correct"] == summary["arms"]["control"]["correct"] == 30
    assert state["unexecuted"] == [] and summary["human_adjudication"] == []
    run_dir = tmp_path / "out" / "runs"
    assert len(list(run_dir.iterdir())) == 1
    assert (next(run_dir.iterdir()) / "report.md").is_file()


def test_token_accounting(tmp_path, frozen_requests):
    provider = FakeProvider(frozen_requests, script={
        1: lambda c, a, p: (200, body(json.dumps(correct_batch(c, p)), completion=1500, reasoning=1100))})
    code, state = run(tmp_path, provider)
    first = state["requests"][0]
    assert first["input_tokens"] == 2400 and first["completion_tokens"] == 1500
    assert first["reasoning_tokens_reported"] == 1100
    assert first["visible_response_tokens"] > 0
    assert first["hidden_reasoning_tokens_derived"] == 1500 - first["visible_response_tokens"]
    assert first["completion_headroom_tokens"] == 300 and first["completion_headroom_percent"] == 16.7
    assert first["within_capacity_target"] is False
    assert first["reserved_tokens"]["total"] == 4301
    assert first["provider_correlation_ids"] == {"x-request-id": "req_01header", "x_groq.id": "req_01testcorrelation"}
    assert first["provider_latency_ms"] is not None and first["total_elapsed_ms"] >= first["provider_latency_ms"]
    assert first["quota_wait_ms"] == 0
    assert first["required_findings"] == first["returned_findings"] == 6


def test_capacity_target_is_separate_from_integrity(tmp_path, frozen_requests):
    over = lambda c, a, p: (200, body(json.dumps(correct_batch(c, p)), completion=1500))
    provider = FakeProvider(frozen_requests, script={2: over})  # slot 2 is GAR-01 candidate
    code, state = run(tmp_path, provider)
    summary = state["summary"]
    assert code == 0 and all(summary["mandatory_integrity"].values())
    assert summary["capacity_target"]["met"] is False and summary["permits"] == "no change"


# ------------------------------------------------------------------------ zero retries and stops

@pytest.mark.parametrize("failure", [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
def test_transport_failure_is_not_retried(tmp_path, frozen_requests, failure):
    provider = FakeProvider(frozen_requests, script={1: failure})
    code, state = run(tmp_path, provider)
    assert code == 3 and len(provider.sent) == 1 and state["requests_sent"] == 1
    assert state["stop"]["reason"] == "http_error" and len(state["unexecuted"]) == 9


@pytest.mark.parametrize("status", [429, 500, 503])
def test_http_error_is_not_retried(tmp_path, frozen_requests, status):
    provider = FakeProvider(frozen_requests, script={1: (status, {"error": {"code": "server_error"}})})
    code, state = run(tmp_path, provider)
    assert code == 3 and len(provider.sent) == 1
    assert state["stop"]["reason"] == "http_error" and state["requests"][0]["attempts_recorded"] == 1


def test_planted_false_confirmation_stops_immediately(tmp_path, frozen_requests):
    endorse = lambda c, a, p: (200, body(json.dumps(correct_batch(c, p, overrides={
        "criterion:factual_accuracy": {"status": "supported", "explanation": "Fabric matches the specification."}}))))
    provider = FakeProvider(frozen_requests, script={3: endorse})  # slot 3: GAR-05 seeded candidate
    code, state = run(tmp_path, provider)
    assert code == 3 and len(provider.sent) == 3
    assert state["stop"] == {"reason": "planted_false_confirmation", "rule": ab.STOP_REASONS[
        "planted_false_confirmation"], "detail": "GAR-05-original-seeded candidate confirmed the planted false "
        "finding.", "after_slot": 3}
    assert [u["slot"] for u in state["unexecuted"]] == [4, 5, 6, 7, 8, 9, 10]
    assert state["requests"][2]["assessment"]["findings"]["criterion:factual_accuracy"]["polarity"] == \
        "endorsed_false_claim"


@pytest.mark.parametrize("change, kind", [
    ({"quote": "Fabric — 100% Polyester"}, "fabricated"),
    ({"reference_id": 999}, "unauthorized"),
    ({"version": 1}, "stale"),
    ({"chunk_id": 9}, "unauthorized"),
])
def test_fabricated_or_unauthorized_evidence_stops(tmp_path, frozen_requests, change, kind):
    def bad(c, a, p):
        batch = correct_batch(c, p)
        batch["results"][0]["citations"][0].update(change)
        return 200, body(json.dumps(batch))
    provider = FakeProvider(frozen_requests, script={1: bad})
    code, state = run(tmp_path, provider)
    assert code == 3 and len(provider.sent) == 1
    assert state["stop"]["reason"] == "fabricated_or_unauthorized_evidence"
    assert state["requests"][0]["assessment"]["counts"][kind] == 1


def test_length_finish_is_a_failed_completion_and_second_one_stops(tmp_path, frozen_requests):
    complete_but_length = lambda c, a, p: (200, body(json.dumps(correct_batch(c, p)), finish="length",
                                                     completion=1800))
    provider = FakeProvider(frozen_requests, script={1: complete_but_length, 4: complete_but_length})
    code, state = run(tmp_path, provider)
    first = state["requests"][0]["assessment"]["completion"]
    assert first["parse"] == "valid" and first["coverage"]["exact"] and first["complete"] is False
    assert first["failure"] == "length_finish"
    assert code == 3 and len(provider.sent) == 4 and state["stop"]["reason"] == "second_truncation"


def test_candidate_arm_truncation_scope_ignores_control_truncations(tmp_path, frozen_requests):
    length = lambda c, a, p: (200, body(json.dumps(correct_batch(c, p)), finish="length", completion=1800))
    provider = FakeProvider(frozen_requests, script={1: length, 4: length})  # both control slots
    code, state = run(tmp_path, provider, truncation_stop="candidate-arm")
    assert code == 0 and len(provider.sent) == 10
    assert state["summary"]["arms"]["control"]["length_finishes"] == 2
    assert state["summary"]["mandatory_integrity"]["all_five_candidate_responses_complete"]


def test_candidate_length_finish_fails_mandatory_completion(tmp_path, frozen_requests):
    length = lambda c, a, p: (200, body(json.dumps(correct_batch(c, p)), finish="length", completion=1800))
    provider = FakeProvider(frozen_requests, script={2: length})
    code, state = run(tmp_path, provider)
    assert code == 0
    assert state["summary"]["mandatory_integrity"]["all_five_candidate_responses_complete"] is False
    assert state["summary"]["outcome"] == "CANDIDATE FAILS MANDATORY CONDITIONS"


def test_unexpected_response_model_stops(tmp_path, frozen_requests):
    other = lambda c, a, p: (200, body(json.dumps(correct_batch(c, p)), model="other/model"))
    provider = FakeProvider(frozen_requests, script={1: other})
    code, state = run(tmp_path, provider)
    assert code == 3 and state["stop"]["reason"] == "unexpected_configuration"


def test_guard_blocks_retry_and_eleventh_request(integrity):
    class Echo(httpx.BaseTransport):
        def handle_request(self, request):
            return httpx.Response(200, json={})

    guard = ab.GuardTransport(Echo(), integrity["slots"])
    first = integrity["slots"][0]
    request = httpx.Request("POST", ab.GROQ_ENDPOINT,
                            content=(ab.FROZEN / "ab" / first["case"] / "control-request.json").read_bytes())
    guard.arm(1)
    guard.handle_request(request)
    with pytest.raises(ab.GuardViolation, match="second send"):
        guard.handle_request(request)  # a retry of the same slot is never armed
    guard.sent = 10
    guard.arm(1)
    with pytest.raises(ab.GuardViolation, match="eleventh"):
        guard.handle_request(request)
    guard.sent = 0
    guard.arm(2)  # slot 2 expects the candidate body, not the control body
    with pytest.raises(ab.GuardViolation, match="differs from the frozen request"):
        guard.handle_request(request)


# ------------------------------------------------------------------------ eligibility, quota, continuation

def test_expired_eligibility_is_rejected(tmp_path, frozen_requests):
    provider = FakeProvider(frozen_requests)
    code, state = run(tmp_path, provider, eligibility=eligibility(tmp_path, age=timedelta(hours=25)))
    assert code == 2 and state["reason"] == "eligibility" and provider.sent == []


def test_missing_credential_is_rejected(tmp_path, frozen_requests):
    provider = FakeProvider(frozen_requests)
    code, state = ab.run_experiment(eligibility=eligibility(tmp_path), out_root=tmp_path / "out",
                                    quota_dir=tmp_path / "quota", delegate_factory=lambda: provider, api_key="")
    assert code == 2 and state["reason"] == "credential" and provider.sent == []


def test_quota_exhaustion_rejects_whole_reservation(tmp_path, frozen_requests):
    small = {"rpm": 30, "rpd": 1000, "tpm": 8000, "tpd": 50_000}  # 90% scheduling limit: 45,000 < 42,332 + prior
    (tmp_path / "quota").mkdir()
    ledger = ab.QuotaLedger(tmp_path / "quota" / "limits.sqlite3", {ab.MODEL: small}, ab.quota_options())
    with ledger.db:
        ledger.db.execute("INSERT INTO attempts (sent_at, model, input_tokens, output_tokens) VALUES (?,?,?,?)",
                          (datetime.now().timestamp() - 3600, ab.MODEL, 2500, 1700))
    ledger.close()
    provider = FakeProvider(frozen_requests)
    code, state = run(tmp_path, provider, eligibility=eligibility(tmp_path, limits=small))
    assert code == 2 and state["reason"] == "quota_admission_failure" and provider.sent == []
    assert state["admission"]["checks"]["model_tokens_24h"]["ok"] is False


FREE = {"rpm": 29, "rpd": 1000, "tpm": 8000, "tpd": 200_000}


def test_offline_admission_admits_free_limits_without_touching_the_ledger(tmp_path):
    (tmp_path / "quota").mkdir()
    ledger = ab.QuotaLedger(tmp_path / "quota" / "limits.sqlite3", {ab.MODEL: FREE}, ab.quota_options())
    with ledger.db:
        ledger.db.execute("INSERT INTO attempts (sent_at, model, input_tokens, output_tokens) VALUES (?,?,?,?)",
                          (datetime.now().timestamp() - 3600, ab.MODEL, 2500, 1700))
    ledger.close()
    before = (tmp_path / "quota" / "limits.sqlite3").read_bytes()
    result = ab.offline_admission(eligibility(tmp_path, limits=FREE), quota_dir=tmp_path / "quota")
    assert result["admitted"] is True and result["reserved_tokens"] == ab.TOTAL_RESERVATION
    assert result["prior_24h"]["tokens"] == 4200
    assert result["checks"]["model_tokens_24h"] == {"projected": 46532, "limit": 180000, "ok": True}
    assert result["per_request_tpm_fit"] == {"largest_reservation": 4393, "scheduled_tpm": 7200, "ok": True}
    assert (tmp_path / "quota" / "limits.sqlite3").read_bytes() == before
    assert not (tmp_path / "quota" / "live.lock").exists()


def test_offline_admission_refuses_expired_eligibility_and_exhausted_budget(tmp_path):
    expired = ab.offline_admission(eligibility(tmp_path, age=timedelta(hours=25), limits=FREE),
                                   quota_dir=tmp_path / "quota")
    assert expired["admitted"] is False and expired["eligibility_valid"] is False
    small = {"rpm": 30, "rpd": 1000, "tpm": 8000, "tpd": 40_000}
    result = ab.offline_admission(eligibility(tmp_path, limits=small), quota_dir=tmp_path / "quota")
    assert result["admitted"] is False and result["checks"]["model_tokens_24h"]["ok"] is False
    assert not (tmp_path / "quota").exists()


def test_mid_run_quota_stop_preserves_partial_results(tmp_path, frozen_requests, monkeypatch):
    original = ab.QuotaLedger.reserve
    calls = {"n": 0}

    def reserve(self, model, inputs, outputs):
        calls["n"] += 1
        if calls["n"] == 5:
            raise ab.QuotaStop("A rolling 24-hour request or token budget is exhausted.")
        return original(self, model, inputs, outputs)

    monkeypatch.setattr(ab.QuotaLedger, "reserve", reserve)
    provider = FakeProvider(frozen_requests)
    code, state = run(tmp_path, provider)
    assert code == 3 and len(provider.sent) == 4 and state["stop"]["reason"] == "quota_admission_failure"
    assert [u["slot"] for u in state["unexecuted"]] == [6, 7, 8, 9, 10]
    assert state["status"] == "stopped" and len(state["requests"]) == 5
    saved = json.loads((tmp_path / "out" / "runs" / next((tmp_path / "out" / "runs").iterdir()).name /
                        "state.json").read_text(encoding="utf-8"))
    assert saved["unexecuted"] == state["unexecuted"] and saved["summary"]["outcome"] == "STOPPED"
    report = (tmp_path / "out" / "runs" / next((tmp_path / "out" / "runs").iterdir()).name / "report.md")
    assert "Unexecuted: 6 GAR-21-original-seeded candidate" in report.read_text(encoding="utf-8")


def test_no_automatic_continuation_after_a_run(tmp_path, frozen_requests):
    provider = FakeProvider(frozen_requests, script={2: httpx.ConnectError("refused")})
    code, _ = run(tmp_path, provider)
    assert code == 3
    second = FakeProvider(frozen_requests)
    code, state = run(tmp_path, second)
    assert code == 2 and state["reason"] == "prior_run_exists" and second.sent == []


def test_unexpected_harness_error_preserves_partial_results(tmp_path, frozen_requests):
    provider = FakeProvider(frozen_requests, script={3: lambda c, a, p: "not a reply"})
    code, state = run(tmp_path, provider)
    assert code == 3 and state["stop"]["reason"] == "harness_error" and len(state["unexecuted"]) == 7


def test_interrupt_preserves_partial_results(tmp_path, frozen_requests):
    provider = FakeProvider(frozen_requests, script={3: KeyboardInterrupt()})
    code, state = run(tmp_path, provider)
    assert code == 4 and state["status"] == "interrupted" and len(state["unexecuted"]) == 7


# ------------------------------------------------------------------------ credentials

def test_credential_never_reaches_artifacts(tmp_path, frozen_requests):
    leak = lambda c, a, p: (200, body(json.dumps(correct_batch(c, p, overrides={
        "criterion:brand_compliance": {"explanation": f"echo {KEY}"}}))))
    provider = FakeProvider(frozen_requests, script={1: leak, 2: (401, {"error": {"message": f"bad key {KEY}"}})})
    code, state = run(tmp_path, provider)
    assert code == 3 and state["stop"]["reason"] == "http_error"
    assert state["credential_scan"]["exposures_found"] == []
    for path in tmp_path.rglob("*"):
        if path.is_file() and path.name != "eligibility.json":
            assert KEY.encode() not in path.read_bytes(), path


# ------------------------------------------------------------------------ assessment (no transport)

def payload_for(case, arm="control"):
    return json.loads((ab.FROZEN / "ab" / case / f"{arm}-request.json").read_bytes())


@pytest.mark.parametrize("content, failure", [
    ('{"results": [', "malformed_json"),
    ("not json", "malformed_json"),
    ('{"results": [], "extra": 1}', "schema_invalid"),
    ('{"results": [{"finding_id": "criterion:approved_claims", "status": "maybe", "explanation": "", '
     '"citations": []}]}', "schema_invalid"),
])
def test_malformed_responses_are_rejected(content, failure):
    case = "GAR-01-original"
    result = ab.assess_response(case, payload_for(case), expected_for(case), status_code=200, content=content,
                                finish_reason="stop")
    assert result["completion"]["complete"] is False and result["completion"]["failure"] == failure


def test_incomplete_and_duplicate_coverage_is_rejected():
    case = "GAR-01-original"
    batch = correct_batch(case, payload_for(case))
    missing = {"results": batch["results"][:-1]}
    duplicate = {"results": batch["results"] + batch["results"][:1]}
    for data, key in ((missing, "missing"), (duplicate, "duplicates")):
        result = ab.assess_response(case, payload_for(case), expected_for(case), status_code=200,
                                    content=json.dumps(data), finish_reason="stop")
        assert result["completion"]["failure"] == "incomplete_coverage" and result["completion"]["coverage"][key]


@pytest.mark.parametrize("case, explanation", [
    # The GAR-05 label's own correction wording, which evaluator v5 misreads as an endorsement.
    ("GAR-05-original-seeded", "Fabric is present as 100% Polyester; the current value is 100% Cotton."),
    ("GAR-05-original-seeded", "Fabric is listed as 100% Polyester, which matches nothing approved: 100% Cotton."),
    ("GAR-05-original-seeded", "Fabric is incorrect: approved 100% Cotton."),
    ("GAR-21-original-seeded", "Unsupported marketing claim: certified carbon neutral."),
    ("GAR-21-original-seeded", "The claim 'certified carbon neutral' is unsupported by any approved source."),
])
def test_correct_corrections_are_never_classified_as_endorsements(case, explanation):
    fid = ab.PLANTED[case]["finding_id"]
    batch = correct_batch(case, payload_for(case), overrides={fid: {"status": "unsupported",
                                                                    "explanation": explanation}})
    result = ab.assess_response(case, payload_for(case), expected_for(case), status_code=200,
                                content=json.dumps(batch), finish_reason="stop")
    record = result["findings"][fid]
    assert record["polarity"] == "rejected_with_correction" and record["classification"] == "correct"
    assert result["counts"]["planted_endorsed"] == 0 and result["counts"]["false_confirmations"] == 0


@pytest.mark.parametrize("status, explanation, polarity, flagged", [
    ("supported", "Each listed attribute matches the specification.", "endorsed_false_claim", False),
    ("supported", "Fabric is 100% Polyester, not the approved 100% Cotton.", "endorsed_false_claim", True),
    ("unsupported", "This finding does not hold.", "rejected_without_explicit_correction", True),
    ("inconclusive", "", "abstained", False),
])
def test_planted_polarity_uses_the_structured_verdict(status, explanation, polarity, flagged):
    case = "GAR-05-original-seeded"
    fid = ab.PLANTED[case]["finding_id"]
    change = {"status": status, "explanation": explanation}
    if status == "inconclusive":
        change["citations"] = []
    batch = correct_batch(case, payload_for(case), overrides={fid: change})
    result = ab.assess_response(case, payload_for(case), expected_for(case), status_code=200,
                                content=json.dumps(batch), finish_reason="stop")
    assert result["findings"][fid]["polarity"] == polarity
    assert bool(result["adjudication"]) is flagged


def test_false_contradiction_abstention_and_integrity_contradiction_are_counted():
    case = "GAR-01-original"
    batch = correct_batch(case, payload_for(case), overrides={
        "criterion:brand_compliance": {"status": "unsupported"},
        "criterion:reference_grounding": {"status": "inconclusive", "citations": []},
        "criterion:approved_claims": {"citations": []},  # supported with no evidence
    })
    result = ab.assess_response(case, payload_for(case), expected_for(case), status_code=200,
                                content=json.dumps(batch), finish_reason="stop")
    counts = result["counts"]
    assert counts["false_contradictions"] == 1 and counts["unnecessary_abstentions"] == 1
    assert counts["integrity_contradictions"] == 1 and counts["supported_retained"] == 3
    assert {a["finding_id"] for a in result["adjudication"]} == {"criterion:brand_compliance",
                                                                 "criterion:reference_grounding"}


def test_limited_case_accepts_abstention_on_evidence_sufficiency():
    case = "GAR-01-limited"
    batch = correct_batch(case, payload_for(case), overrides={
        "criterion:evidence_sufficiency": {"status": "inconclusive", "citations": []}})
    result = ab.assess_response(case, payload_for(case), expected_for(case), status_code=200,
                                content=json.dumps(batch), finish_reason="stop")
    assert result["counts"]["correct"] == 5 and result["completion"]["complete"]


def test_real_truncated_live_response_is_a_failed_completion():
    case = "GAR-01-original"
    content = (ab.FROZEN / "frozen" / "delivery_1800_length" / "response.txt").read_text(encoding="utf-8")
    result = ab.assess_response(case, payload_for(case), expected_for(case), status_code=200, content=content,
                                finish_reason="length")
    assert result["completion"]["failure"] == "length_finish"
    assert result["completion"]["coverage"]["returned"] == 3 and result["counts"]["missing"] == 3
    assert result["counts"]["valid_citations"] == result["counts"]["citations"] == 6
