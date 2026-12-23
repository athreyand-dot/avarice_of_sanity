import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app import ai_provider
from scripts.ai_review_eval import case_quota
from scripts.review_eval.pipeline import summarize_trace
from scripts.review_eval.quota import GroqTransport, QuotaLedger, RequestTooLarge


MODEL = "openai/gpt-oss-120b"
EXCERPT = '  The label says "Navy".\n  Check café.  '
TEXT_CRITERIA = [{"key": "detail", "name": "Detail", "guidance": "Use the supplied copy."}]


def response_draft():
    return {
        "strengths": ["The colour is clear."], "mistakes": [], "improvements": [],
        "criteria": [{"criterion_key": "detail", "assessment": "met",
                      "feedback": "The copy gives the colour.", "evidence": [EXCERPT]}],
        "reference_ids": [],
    }


def check_strict_shape(schema):
    if "anyOf" in schema:
        assert set(schema) == {"anyOf"}
        for option in schema["anyOf"]:
            check_strict_shape(option)
    elif schema["type"] == "object":
        assert schema["required"] == list(schema["properties"])
        assert schema["additionalProperties"] is False
        for field in schema["properties"].values():
            check_strict_shape(field)
    elif schema["type"] == "array":
        check_strict_shape(schema["items"])
    else:
        assert schema["type"] in {"string", "integer", "boolean", "number", "null"}
        assert set(schema) <= {"type", "enum"}


def provider_with_fixture(monkeypatch, response, model=MODEL, quota_override=None, ledger=None):
    payloads = []
    trace = {"calls": [], "throttling_ms": 0}

    def respond(request):
        payloads.append(json.loads(request.content))
        return response

    def client(**options):
        return httpx.Client(
            transport=GroqTransport(httpx.MockTransport(respond), ledger, {"max_retries": 2,
                "text_completion_cap": 1600, "prompt_token_overhead": 128, "tokenizer_files": {},
                "input_bytes_per_token": 4, "vision_input_reservation": 2048, **(quota_override or {})}, trace), **options)

    monkeypatch.setattr(ai_provider, "httpx", SimpleNamespace(Client=client, HTTPError=httpx.HTTPError))
    return ai_provider.GroqProvider("gsk_test_fixture", model, 1), payloads, trace


@pytest.mark.parametrize("responsibilities", [False, True])
def test_formal_review_strict_wire_shape_and_exact_evidence(monkeypatch, responsibilities):
    draft = response_draft()
    history = []
    if responsibilities:
        history = [{"professional_role_context": {"structured_responsibilities": [{"id": "r1", "version": 1}]}}]
        draft["responsibility_assessments"] = [{
            "responsibility_id": "r1", "responsibility_version": 1, "state": "satisfied",
            "reasoning_summary": "The label names the colour.",
            "evidence": [{"source_type": "submission_text", "quote": '"Navy"', "visual_detail_id": None}],
            "supporting_references": [], "missing_information": [], "actionable_guidance": [],
        }]
    provider, payloads, trace = provider_with_fixture(monkeypatch, httpx.Response(200, json={
        "choices": [{"message": {"content": json.dumps(draft)}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 75},
    }))
    result = provider.review(EXCERPT, TEXT_CRITERIA, [], history)
    assert result.criteria[0].evidence == [EXCERPT]
    assert result.mistakes == result.improvements == result.reference_ids == []
    payload, = payloads
    fmt = payload["response_format"]
    assert payload["max_completion_tokens"] == 1600
    assert fmt["type"] == "json_schema"
    spec = fmt["json_schema"]
    assert spec["strict"] is True
    schema = spec["schema"]
    assert set(schema["required"]) == set(draft)
    check_strict_shape(schema)
    assert "decoded value must exactly match" in payload["messages"][0]["content"]
    if responsibilities:
        assessment = schema["properties"]["responsibility_assessments"]["items"]
        evidence = assessment["properties"]["evidence"]["items"]
        assert {"type": "null"} in evidence["properties"]["visual_detail_id"]["anyOf"]
        cite = assessment["properties"]["supporting_references"]["items"]
        assert set(cite["required"]) == {"reference_id", "version"}
        assert result.responsibility_assessments[0].evidence[0].visual_detail_id is None
    assert trace["calls"][0]["response_format"]["schema_version"] == 1
    assert trace["calls"][0]["attempts"][0]["usage"] == {"input_tokens": 100, "output_tokens": 75}


@pytest.mark.parametrize("mode", ["incomplete", "malformed", "truncated", "invalid", "missing", "empty"])
def test_formal_review_rejects_bad_completion_once(monkeypatch, mode):
    draft = response_draft()
    if mode == "incomplete":
        del draft["criteria"]
    elif mode == "invalid":
        draft["reference_ids"] = ["123"]
    content = '{"strengths":' if mode == "malformed" else "" if mode == "empty" else json.dumps(draft)
    provider, payloads, trace = provider_with_fixture(monkeypatch, httpx.Response(200, json={
        "choices": [{"message": {} if mode == "missing" else {"content": content},
                     "finish_reason": "length" if mode == "truncated" else "stop"}],
    }))
    with pytest.raises(ai_provider.ProviderOutputError):
        provider.review(EXCERPT, TEXT_CRITERIA, [], [])
    assert len(payloads) == 1
    assert trace["calls"][0]["attempts"][0]["usage"] is None


@pytest.mark.parametrize("mode", ["application_only_field", "missing_responsibilities", "missing_nullable_field", "invalid_citation"])
def test_formal_review_enforces_exact_wire_fields(monkeypatch, mode):
    draft = response_draft()
    history = []
    if mode == "application_only_field":
        draft["sufficiency"] = {"state": "sufficient"}
    else:
        history = [{"professional_role_context": {"structured_responsibilities": [{"id": "r1", "version": 1}]}}]
        if mode != "missing_responsibilities":
            evidence = {"source_type": "submission_text", "quote": '"Navy"', "visual_detail_id": None}
            references = []
            if mode == "missing_nullable_field":
                del evidence["visual_detail_id"]
            else:
                references = [{"reference_id": 1}]
            draft["responsibility_assessments"] = [{
                "responsibility_id": "r1", "responsibility_version": 1, "state": "satisfied",
                "reasoning_summary": "The label names the colour.", "evidence": [evidence],
                "supporting_references": references, "missing_information": [], "actionable_guidance": [],
            }]
    provider, requests, _ = provider_with_fixture(monkeypatch, httpx.Response(200, json={
        "choices": [{"message": {"content": json.dumps(draft)}, "finish_reason": "stop"}],
    }))
    with pytest.raises(ai_provider.ProviderOutputError):
        provider.review(EXCERPT, TEXT_CRITERIA, [], history)
    assert len(requests) == 1


def test_candidate_reserves_exactly_the_cap_it_sends_and_preserves_semantic_cap(monkeypatch):
    run = {"gar01_completion_candidate": True}
    row = {"case": {"id": "GAR-01"}, "trial": 1, "smoke": True}
    opts = case_quota(run, row, {})
    assert case_quota({}, row, {}) == {}
    assert case_quota(run, {**row, "trial": 2}, {}) == {}
    assert case_quota(run, {**row, "case": {"id": "GAR-01", "variant": "limited"}}, {}) == {}
    assert case_quota(run, {**row, "case": {"id": "GAR-02"}}, {}) == {}
    reply = httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(response_draft())}}]})
    provider, requests, trace = provider_with_fixture(monkeypatch, reply, quota_override=opts)
    provider.review(EXCERPT, TEXT_CRITERIA, [], [])
    assert requests[0]["max_completion_tokens"] == trace["calls"][0]["output_token_reservation"] == 2800
    assert "reasoning_effort" not in requests[0]
    reply = httpx.Response(200, json={"choices": [{"message": {"content": '{"results":[]}'}}]})
    provider, requests, trace = provider_with_fixture(monkeypatch, reply, quota_override=opts)
    provider.verify_evidence_batch([], [])
    assert requests[0]["max_completion_tokens"] == trace["calls"][0]["output_token_reservation"] == 1800


def test_candidate_rejects_oversized_request_before_any_provider_attempt(monkeypatch):
    quota = {"formal_text_primary_completion_cap": 2800}
    ledger = QuotaLedger(Path(":memory:"), {MODEL: {"rpm": 29, "rpd": 1000, "tpm": 8000, "tpd": 200000}}, {})
    try:
        provider, requests, trace = provider_with_fixture(monkeypatch, httpx.Response(200), quota_override=quota,
                                                          ledger=ledger)
        with pytest.raises(RequestTooLarge):
            provider.review("abcd " * 4000, TEXT_CRITERIA, [], [])
        assert requests == [] and trace["calls"][0]["attempts"] == []
        assert trace["calls"][0]["quota_rejection"]["source"] == "preflight"
    finally:
        ledger.close()


@pytest.mark.parametrize(("generation", "outcome"), [
    ('{"echo":"private content"}', "json_object"),
    ('["private content"]', "json_non_object"),
    ('{"echo":"private content and gsk_test_fixture', "invalid_json"),
    (None, "not_a_string"),
    pytest.param("x" * 65537, "over_diagnostic_limit", id="over-limit"),
])
def test_provider_400_diagnostics_are_safe_and_do_not_retry(monkeypatch, generation, outcome):
    provider, payloads, trace = provider_with_fixture(monkeypatch, httpx.Response(
        400, headers={"x-request-id": "req_mock_request", "x-groq-request-id": "req_gsk_test_fixture"},
        json={"error": {"code": "json_validate_failed", "type": "invalid_request_error",
                        "message": "private content and gsk_test_fixture", "failed_generation": generation},
              "x_groq": {"id": "req_mock_body"},
              "choices": [{"message": {"content": "private content"}}]},
    ))
    with pytest.raises(ai_provider.ProviderError):
        provider.review(EXCERPT, TEXT_CRITERIA, [], [])
    assert len(payloads) == 1
    call, = trace["calls"]
    attempt, = call["attempts"]
    assert call["stage"] == "primary" and call["model"] == MODEL
    assert call["max_completion_tokens"] == 1600
    assert call["reasoning"] == {"reasoning_effort": None, "include_reasoning": None, "reasoning_format": None}
    assert attempt["status"] == 400 and attempt["usage"] is None and attempt["response"] is None
    assert attempt["provider_correlation_ids"] == {
        "x-request-id": "req_mock_request", "x_groq.id": "req_mock_body",
    }
    assert attempt["provider_error"]["code"] == "json_validate_failed"
    assert attempt["provider_error"]["failed_generation"] == {
        "present": True, "length_chars": len(generation) if isinstance(generation, str) else None, "parse": outcome,
    }
    assert "gsk_test_fixture" not in json.dumps(trace)
    assert "private content" not in json.dumps(trace)


def test_formal_output_scope_and_latency_breakdown(monkeypatch):
    provider, payloads, trace = provider_with_fixture(monkeypatch, httpx.Response(200, json={
        "choices": [{"message": {"content": json.dumps(response_draft())}}],
    }), model="fixture-other-model")
    provider.review(EXCERPT, TEXT_CRITERIA, [], [])
    assert payloads[0]["response_format"] == {"type": "json_object"}
    trace["throttling_ms"] = 30
    trace["quota_wait_ms"] = 20
    trace["calls"][0]["attempts"][0]["duration_ms"] = 40
    performance = summarize_trace(trace, 100, {}, live=True)
    assert performance["total_ms"] == 100
    assert performance["application_only_ms"] == 30
    assert performance["inference_ms"] == 40
    assert performance["quota_wait_ms"] == 20
    assert performance["retry_backoff_ms"] == 10
    assert performance["total_tokens"] is None
