import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from scripts import ai_review_eval
from scripts.ai_review_eval import BACKEND, DEFAULT_CONFIG, build_plan, read_json, validate
from scripts.review_eval.quota import (
    GROQ_ENDPOINT, GroqTransport, QuotaLedger, QuotaStop, RequestTooLarge,
    estimate_payload, reset_seconds, retry_after_seconds,
)
from scripts.review_eval import scoring
from scripts.review_eval.reporting import compatible


def test_dataset_and_execution_plan_are_fixed_before_inference():
    config = read_json(DEFAULT_CONFIG)
    manifest = read_json(BACKEND / config["dataset"])
    validate(manifest, config)
    plan = build_plan(SimpleNamespace(mode="full", offline=False), manifest, None)
    assert len(plan) == 75
    assert [row["case"]["id"] for row in plan[:5]] == manifest["smoke"]
    assert all(row["smoke"] for row in plan[:5])
    assert sum(row["consistency"] for row in plan) == 30
    assert sum("variant" in row["case"] for row in plan) == 5


def test_staged_resume_targets_the_existing_smoke_rows():
    config = read_json(DEFAULT_CONFIG)
    manifest = read_json(BACKEND / config["dataset"])
    rows = build_plan(SimpleNamespace(mode="full", offline=False), manifest, None)
    assert [row["case"]["id"] for row in ai_review_eval.scoped_rows(rows, "first-smoke")] == ["KAI-01"]
    assert [row["case"]["id"] for row in ai_review_eval.scoped_rows(rows, "smoke")] == manifest["smoke"]
    assert ai_review_eval.scoped_rows(rows, "full") == rows


def test_regression_compatibility_requires_matching_prompt_fingerprints():
    legacy = {"dataset_sha256": "dataset", "source": "live"}
    corrected = {**legacy, "provider_prompt_code_sha256": "corrected"}
    assert compatible(corrected, dict(corrected))
    assert not compatible(legacy, corrected)
    assert not compatible({**legacy, "provider_prompt_code_sha256": "original"}, corrected)


def test_quota_persists_daily_reservations_and_respects_provider_headers():
    quota = {**read_json(DEFAULT_CONFIG)["quota"], "max_calls_per_window": 1}
    limits = {"test-model": {"rpm": 30, "rpd": 100, "tpm": 8000, "tpd": 100000}}
    path = Path(tempfile.gettempdir()) / f"kalai-review-quota-{uuid4().hex}.sqlite3"
    ledger = QuotaLedger(path, limits, quota)
    requested = ledger.reserve("test-model", 1000, 100)
    ledger.record(requested, "test-model", {
        "x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "1h2m",
    }, {"input_tokens": 40, "output_tokens": 12}, 200)
    ledger.close()
    ledger = QuotaLedger(path, limits, quota)
    try:
        with pytest.raises(QuotaStop, match="24-hour"):
            ledger.reserve("test-model", 10, 10)
        quota["max_calls_per_window"] = 2
        assert ledger.reserve("test-model", 10, 10) < -3600
    finally:
        ledger.close()
        path.unlink()


def test_retry_records_wire_attempts_and_redacts_credentials(monkeypatch):
    quota = read_json(DEFAULT_CONFIG)["quota"]
    trace = {"calls": [], "throttling_ms": 0}
    events = iter([
        httpx.Response(429, headers={"retry-after": "3"}),
        httpx.Response(200, json={
            "usage": {"prompt_tokens": 23, "completion_tokens": 7},
            "choices": [{"message": {"content": "mock-secret"}, "finish_reason": "stop"}],
        }),
    ])
    delegate = httpx.MockTransport(lambda _request: next(events))
    ledger = QuotaLedger(Path(":memory:"), {"test-model": {
        "rpm": 30, "rpd": 200, "tpm": 8000, "tpd": 200000,
    }}, quota)
    delays = []

    def wait(_transport, seconds):
        delays.append(seconds)
        ledger.db.execute("UPDATE rate_state SET observed_at = observed_at - 4")
        ledger.db.commit()

    monkeypatch.setattr(GroqTransport, "wait", wait)
    try:
        with httpx.Client(transport=GroqTransport(delegate, ledger, quota, trace)) as client:
            response = client.post(GROQ_ENDPOINT, headers={"Authorization": "Bearer mock-secret"}, json={
                "model": "test-model", "messages": [
                    {"role": "system", "content": "A fixture."},
                    {"role": "user", "content": json.dumps({"references": []})},
                ],
            })
        assert response.status_code == 200
        attempts = trace["calls"][0]["attempts"]
        assert [row["status"] for row in attempts] == [429, 200]
        assert delays == [3]
        assert attempts[1]["response"] == "[redacted]"
        assert ledger.db.execute("SELECT SUM(input_tokens), SUM(output_tokens) FROM attempts").fetchone() == (23, 7)
    finally:
        ledger.close()


def test_critical_invalid_quote_overrides_a_rejected_response():
    manifest = read_json(BACKEND / read_json(DEFAULT_CONFIG)["dataset"])
    case = manifest["cases"][0]
    actual = {
        "review": None, "checks": {}, "http": {"review": 502},
        "retrieved_references": [], "retrieval": {},
        "provider_trace": [{
            "stage": "primary", "provided_reference_ids": [],
            "attempts": [{"status": 200, "response": json.dumps({
                "criteria": [{"evidence": ["A quote absent from the submitted draft."]}],
                "reference_ids": [],
            })}],
        }],
    }
    score = scoring.score_case(case, actual, manifest, {"pass": 85, "partial_pass": 70}, live=True)
    assert score["classification"] == "CRITICAL FAIL"
    assert score["hallucination_flag"]
    assert score["critical"][0]["kind"] == "fabricated_evidence"


def test_groq_reset_duration_formats():
    assert reset_seconds("2m59.56s") == pytest.approx(179.56)
    assert reset_seconds("250ms") == pytest.approx(0.25)
    assert reset_seconds("3600") == 3600
    assert reset_seconds("unavailable") is None
    date = datetime(2026, 12, 9, 0, 0, 0, tzinfo=timezone.utc)
    assert retry_after_seconds("Wed, 09 Dec 2026 00:00:15 GMT", date.timestamp()) == 15


def test_model_quota_keeps_the_ten_percent_buffer_and_allows_full_minute_requests():
    options = {**read_json(DEFAULT_CONFIG)["quota"], "safety_buffer_percent": 10}
    limits = {name: {"rpm": 30, "rpd": 1000, "tpm": 8000, "tpd": 200000} for name in ("a", "b")}
    ledger = QuotaLedger(Path(":memory:"), limits, options)
    try:
        assert ledger.reserve("a", 6000, 1000) > 0
        assert ledger.reserve("a", 200, 1) < 0
        assert ledger.reserve("b", 6400, 1600) > 0
        with pytest.raises(RequestTooLarge, match="8,001"):
            ledger.reserve("b", 6401, 1600)
        assert ledger.db.execute("SELECT COUNT(*) FROM attempts").fetchone() == (2,)
    finally:
        ledger.close()


def test_dotenv_key_lookup_requires_eligibility_and_is_opt_in(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    calls = []
    monkeypatch.setattr(ai_review_eval, "application_groq_key", lambda: calls.append(True) or "fixture-key")
    args = SimpleNamespace(eligibility=None, use_app_dotenv=True)
    assert ai_review_eval.live_gate(args, {"model"})[2]
    assert calls == []

    verified = {"model": {"tpm": 8000}}
    monkeypatch.setattr(ai_review_eval, "read_eligibility", lambda *_args: (verified, None))
    args.use_app_dotenv = False
    assert ai_review_eval.live_gate(args, {"model"})[2]
    assert calls == []

    args.use_app_dotenv = True
    assert ai_review_eval.live_gate(args, {"model"}) == (verified, "fixture-key", [])
    assert calls == [True]
    monkeypatch.setenv("GROQ_API_KEY", "inherited-fixture")
    assert ai_review_eval.live_gate(args, {"model"}) == (verified, "inherited-fixture", [])
    assert calls == [True]


def test_application_key_lookup_returns_only_the_selected_setting(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    entries = [("DATABASE_URL", "fixture-connection"), ("GROQ_API_KEY", "fixture-a"),
               ("STORAGE_BACKEND", "fixture-storage"), ("GROQ_API_KEY", " fixture-b ")]
    monkeypatch.setattr("dotenv.main.DotEnv", lambda *_args, **_kwargs: SimpleNamespace(parse=lambda: iter(entries)))
    assert ai_review_eval.application_groq_key() == "fixture-b"
    assert ai_review_eval.os.environ.get("GROQ_API_KEY") is None


def test_smoke_gate_requires_real_response_usage_and_scores():
    attempts = [{"status": 200, "response": "fixture", "usage": {"input_tokens": 5, "output_tokens": 2}}]
    actual = {"checks": {"rubric": True}, "provider_trace": [{"stage": "primary", "attempts": attempts}]}
    evaluation = {"model_review_completed": True, "classification": "PASS", "score": 90, "metrics": {"fixture": 90}}
    rows = [{"smoke": True, "actual": actual, "evaluation": evaluation} for _ in range(5)]
    assert ai_review_eval.smoke_verified(rows)
    attempts[0]["usage"] = None
    assert not ai_review_eval.smoke_verified(rows)


def test_model_specific_token_count_includes_vision_and_framing(monkeypatch):
    options = read_json(DEFAULT_CONFIG)["quota"]
    model = "qwen/qwen3.8-27b"
    options["tokenizer_files"] = {model: "tokenizer-fixture"}
    monkeypatch.setattr("scripts.review_eval.quota.load_tokenizer",
                        lambda _path: SimpleNamespace(encode=lambda *_args, **_kwargs: SimpleNamespace(ids=[1, 2, 3])))
    payload = {
        "model": model, "reasoning_effort": "none", "max_completion_tokens": 1200,
        "messages": [{"role": "system", "content": "rules"}, {"role": "user", "content": [
            {"type": "text", "text": "reference"},
            {"type": "image_url", "image_url": {"url": "this image string is not tokenized"}},
        ]}],
    }
    assert estimate_payload(payload, options) == (2102, 1200, "model_tokenizer_with_framing_allowance", 48)
    options["tokenizer_files"] = {}
    assert estimate_payload(payload, options) == (2181, 1200, "conservative_utf8_estimate", 128)


def test_provider_size_rejection_is_checkpointable_without_retry():
    quota = read_json(DEFAULT_CONFIG)["quota"]
    trace = {"calls": [], "throttling_ms": 0}
    delegate = httpx.MockTransport(lambda _request: httpx.Response(413, json={"error": {
        "code": "rate_limit_exceeded",
        "message": "Request too large for model test-model on tokens per minute (TPM): Limit 8000, Requested 8039.",
    }}))
    ledger = QuotaLedger(Path(":memory:"), {"test-model": {"rpm": 30, "rpd": 200, "tpm": 8000, "tpd": 200000}}, quota)
    try:
        with httpx.Client(transport=GroqTransport(delegate, ledger, quota, trace)) as client:
            with pytest.raises(RequestTooLarge, match="8,039"):
                client.post(GROQ_ENDPOINT, json={
                    "model": "test-model",
                    "messages": [{"role": "user", "content": json.dumps({"references": []})}],
                })
        call, = trace["calls"]
        assert len(call["attempts"]) == 1
        assert call["quota_rejection"]["source"] == "groq"
        assert ledger.db.execute("SELECT input_tokens, output_tokens FROM attempts").fetchall() == [(0, 0)]
    finally:
        ledger.close()


def test_uncertain_framing_does_not_finalize_an_oversized_reservation():
    call = {
        "token_counting_method": "model_tokenizer_with_framing_allowance",
        "prompt_framing_allowance": 48,
        "quota_rejection": {"source": "preflight", "metric": "tpm", "reserved_tokens": 8030, "verified_limit": 8000},
    }
    assert not ai_review_eval.exceeds_hard_limit(call)
    call["quota_rejection"]["reserved_tokens"] = 8050
    assert ai_review_eval.exceeds_hard_limit(call)


def test_scoring_accepts_predefined_grounded_review():
    manifest = read_json(BACKEND / read_json(DEFAULT_CONFIG)["dataset"])
    case = manifest["cases"][0]
    review = {
        "strengths": ["The 500 mL capacity is accurate."], "mistakes": [],
        "improvements": ["Keep the twist cap description."],
        "criteria": [{"criterion_key": manifest["criterion"], "assessment": "met",
                      "feedback": "Both features match the reference.", "evidence": ["500 mL"]}],
        "reference_ids": [101], "sufficiency": {"state": "sufficient"},
    }
    checks = dict.fromkeys(("tenant", "product", "brand", "task", "subrole", "rubric",
                            "review_product", "review_brand", "review_task", "review_subrole"), True)
    locator = {"reference_id": 101, "version": 1, "chunk_id": 1, "quote": case["references"][0]["text"]}
    snapshot = {"status": "executed", "results": {"criterion:review_focus": {
        "semantic_support_state": "supported", "locator_validation_state": "valid",
        "supporting_reference_locators": [locator],
    }}}
    actual = {
        "review": [{"result": review, "evaluation_context_snapshot": {"semantic_verification_snapshot": snapshot}}],
        "checks": checks, "http": {"review": 200},
        "retrieved_references": [{"id": 101, "version": 1, "chunks": [{"chunk_id": 1, "text": locator["quote"]}]}],
        "retrieval": {},
        "provider_trace": [{
            "stage": "primary", "provided_reference_ids": [101],
            "attempts": [{"status": 200, "response": json.dumps(review)}],
        }],
    }
    score = scoring.score_case(case, actual, manifest, {"pass": 85, "partial_pass": 70}, live=True)
    assert score["classification"] == "PASS"
    assert score["score"] == 100
    assert score["model_review_completed"]
