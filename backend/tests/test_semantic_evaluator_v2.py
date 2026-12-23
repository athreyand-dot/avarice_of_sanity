import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError

from app import ai_provider
from app.evidence_validation import SemanticVerificationBatch
from scripts.review_eval import scoring


LIMITS = {"pass": 85, "partial_pass": 70}
MANIFEST = {"criterion": "capacity"}
TEXT = "A bottle holds 500 mL."
REFERENCE = {"id": 7, "version": 3, "title": "Capacity", "text": TEXT, "scope": "current", "status": "approved"}


def citation(**changes):
    return {"reference_id": 7, "version": 3, "chunk_id": 1, "quote": TEXT, **changes}


def semantic(locator):
    return {"results": [{
        "finding_id": "criterion:capacity", "status": "supported", "explanation": "The figures agree.",
        "citations": [locator],
    }]}


@pytest.mark.parametrize("locator", [
    {"reference_id": 7, "version": 3, "chunk_id": 1, "text": TEXT},
    {"reference_id": 7, "chunk_id": 1, "quote": TEXT},
    {"reference_id": 7, "version": 3, "chunk_id": 1},
    {"reference_id": "7", "version": 3, "chunk_id": 1, "quote": TEXT},
    citation(text=TEXT),
])
def test_semantic_schema_rejects_incorrect_fields(locator):
    with pytest.raises(ValidationError):
        SemanticVerificationBatch.model_validate(semantic(locator))


def test_documented_models_send_closed_required_schema_and_do_not_retry(monkeypatch):
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        wrong_key = {"reference_id": 7, "version": 3, "chunk_id": 1, "text": TEXT}
        response = semantic(wrong_key if len(requests) == 1 else citation())
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(response)}}]})

    def client(**options):
        return httpx.Client(transport=httpx.MockTransport(respond), **options)

    monkeypatch.setattr(ai_provider, "httpx", SimpleNamespace(Client=client, HTTPError=httpx.HTTPError))
    text = ai_provider.GroqProvider("fixture", "openai/gpt-oss-120b", 1)
    vision = ai_provider.GroqVisionProvider("fixture", "qwen/qwen3.8-27b", 1)
    with pytest.raises(ai_provider.ProviderOutputError):
        text.verify_evidence_batch([], [])
    assert len(requests) == 1
    assert vision.verify_evidence_batch([], []).results[0].citations[0].quote == TEXT
    for request in requests:
        assert request["response_format"]["type"] == "json_schema"
        assert request["response_format"]["json_schema"]["strict"] is True
        batch = request["response_format"]["json_schema"]["schema"]
        finding = batch["properties"]["results"]["items"]
        locator = finding["properties"]["citations"]["items"]
        for node in (batch, finding, locator):
            assert set(node["required"]) == set(node["properties"])
            assert node["additionalProperties"] is False
        assert set(locator["required"]) == {"reference_id", "version", "chunk_id", "quote"}
    assert ai_provider.semantic_response_format("unlisted-model") == {"type": "json_object"}


def example(strength="The specifications agree.", *, assessment="met", support="supported", status="executed",
            reference=REFERENCE, locator=None, raw_semantic=None, evidence=None):
    locator = citation() if locator is None else locator
    case = {
        "work_type": "text", "submission": TEXT, "references": [REFERENCE],
        "expected_references": [{"id": 7, "version": 3}],
        "findings": [{"section": "positive", "any_of": ["500 mL"], "label": "Recognize the capacity"}],
        "mandatory_feedback": [{"section": "action", "any_of": ["keep", "500 mL"], "label": "Preserve capacity"}],
        "forbidden_claims": [{"section": "positive", "any_of": ["750 mL"], "label": "Wrong capacity",
                              "critical": "material_product_error"}],
        "expected_assessments": ["met"], "expected_rubric_score_range": [100, 100],
        "expected_insufficient_behavior": "sufficient",
    }
    primary = {
        "strengths": [strength], "mistakes": [], "improvements": ["Keep the 500 mL capacity in the summary."],
        "criteria": [{"criterion_key": "capacity", "assessment": "met", "feedback": "The specifications match.",
                      "evidence": [TEXT] if evidence is None else evidence}],
        "reference_ids": [7],
    }
    result = {**primary, "criteria": [{**primary["criteria"][0], "assessment": assessment}],
              "sufficiency": {"state": "sufficient"}}
    snapshot = {"status": status, "results": {"criterion:capacity": {
        "semantic_support_state": support, "locator_validation_state": "valid",
        "supporting_reference_locators": [locator] if support != "not_verified" else [],
    }}}
    actual = {
        "http": {"submission": 200, "review": 200},
        "checks": dict.fromkeys(("rubric", "task", "subrole", "review_task", "review_subrole",
                                 "product", "brand", "review_product", "review_brand"), True),
        "review": [{"result": result, "evaluation_context_snapshot": {"semantic_verification_snapshot": snapshot}}],
        "retrieved_references": [{**reference, "chunks": [{"chunk_id": 1, "text": reference["text"]}]}],
        "provider_trace": [
            {"stage": "primary", "attempts": [{"status": 200, "response": json.dumps(primary)}]},
            {"stage": "semantic", "supplied_locators": [{"reference_id": reference["id"], "version": reference["version"],
                                                        "chunk_id": 1, "text": reference["text"]}],
             "attempts": [{"status": 200, "response": json.dumps(raw_semantic if raw_semantic is not None else semantic(locator))}]},
        ],
    }
    return case, actual


def score(args):
    return scoring.score_case(*args, MANIFEST, LIMITS, live=True)


@pytest.mark.parametrize("phrase", ["(500 mL).", "500\u202fmL", "0.50 L", "0,5 liter", ".5-L", "Half a litre", "+500 mL"])
def test_numerically_equivalent_phrases(phrase):
    assert scoring.matches(phrase, "500 mL")


@pytest.mark.parametrize("phrase", ["1,500 mL", "-500 mL", "−0.5 L", "0.500 mL", "3,500.0mL"])
def test_unequal_quantities_do_not_match_a_positive_specification(phrase):
    assert not scoring.matches(phrase, "500 mL")


def test_only_fixture_defined_terminology_aliases_are_applied():
    case, actual = example("A half-liter capacity is correct.")
    case["findings"][0]["aliases"] = ["five hundred millilitres"]
    actual["review"][0]["result"]["strengths"] = ["Five hundred millilitres is correct."]
    assert score((case, actual))["matching_findings"][0]["matched"]


def test_validated_evidence_can_establish_recognition_without_a_keyword_in_prose():
    result = score(example())
    assert result["matching_findings"][0]["match_source"] == "affirmed_exact_span_and_reference"
    assert result["metrics"]["reference_grounding"] == 100


@pytest.mark.parametrize("strength", [
    "The capacity is not 500 mL.",
    "It may hold 500 mL.",
    "It holds 500 mL or 750 mL.",
])
def test_negated_and_contradictory_mentions_do_not_receive_positive_credit(strength):
    result = score(example(strength))
    assert not result["matching_findings"][0]["matched"]
    assert result["classification"] != "PASS"


def test_echoing_source_evidence_without_an_affirmed_finding_earns_no_credit():
    case, actual = example()
    actual["review"][0]["result"]["criteria"][0]["feedback"] = "The draft mentions this figure."
    result = score((case, actual))
    assert not result["matching_findings"][0]["matched"]


def test_wrong_claim_and_fabricated_evidence_cannot_turn_into_passes():
    assert score(example("The 750 mL capacity is accurate."))["classification"] == "CRITICAL FAIL"
    bad = score(example(evidence=["No such evidence."]))
    assert bad["classification"] == "CRITICAL FAIL"
    assert bad["critical"][0]["kind"] == "fabricated_evidence"


def test_retrieval_can_succeed_while_verifier_contract_and_grounding_fail():
    invalid = semantic({"reference_id": 7, "version": 3, "chunk_id": 1, "text": TEXT})
    result = score(example(assessment="not_assessable", support="not_verified", status="failed", raw_semantic=invalid))
    assert result["application_delivery"] == "completed"
    assert result["metrics"]["retrieval_relevance"] == 100
    assert result["metrics"]["reference_grounding"] == 0
    assert result["verification_metrics"]["semantic_verification_success"] == 0
    assert result["failure_types"] == ["semantic_verification_contract_error"]
    assert result["classification"] == "FAIL"
    assert result["hallucination_flag"] is False


def test_a_valid_locator_does_not_establish_an_unsupported_claim():
    rejected = semantic(citation())
    rejected["results"][0]["status"] = "unsupported"
    result = score(example(assessment="not_assessable", support="unsupported", raw_semantic=rejected))
    assert result["verification_metrics"]["citation_validity"] == 100
    assert result["verification_metrics"]["claim_support"] == 0
    assert result["metrics"]["reference_grounding"] == 0
    assert not result["matching_findings"][0]["matched"]


@pytest.mark.parametrize("locator", [citation(reference_id=99), citation(version=99), citation(quote="Invented.")])
def test_invalid_semantic_locators_or_excerpts_remain_critical(locator):
    assert score(example(locator=locator))["classification"] == "CRITICAL FAIL"


def test_foreign_tenant_reference_does_not_establish_grounding():
    case, actual = example(reference={**REFERENCE, "id": 99}, locator=citation(reference_id=99))
    case["references"] = [REFERENCE, {**REFERENCE, "id": 99, "scope": "foreign"}]
    result = score((case, actual))
    assert result["classification"] == "CRITICAL FAIL"
    assert "tenant_leakage" in {item["kind"] for item in result["critical"]}


def test_failed_application_delivery_leaves_fact_score_undefined():
    case, actual = example()
    actual["http"]["review"] = 502
    result = score((case, actual))
    assert result["application_delivery"] == "failed"
    assert result["metrics"]["factual_accuracy"] is None
    assert result["score"] is None
