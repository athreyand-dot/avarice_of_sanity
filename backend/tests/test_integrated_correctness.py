import json

import httpx
import pytest

from app import text_grounding
from app.ai_provider import GroqProvider, GroqVisionProvider, ProviderOutputError
from app.criterion_coverage import product_field_issues
from app.evidence_validation import SemanticCitation, validate_semantic_citation
from scripts.review_eval import scoring_v3, scoring_v6, verifier_ab
from tests.test_criterion_coverage import assess, reference, rule
from tests.test_phase4_evidence_verification import REFERENCES, apply_verification, verification_result


@pytest.mark.parametrize("provider_type", [GroqProvider, GroqVisionProvider])
@pytest.mark.parametrize("finish, complete", [("stop", True), ("length", True), ("length", False)])
def test_semantic_completion_boundary(monkeypatch, provider_type, finish, complete):
    content = json.dumps(verification_result("supported")) if complete else '{"results":'
    requests = []
    client = httpx.Client

    def reply(request):
        requests.append(request)
        return httpx.Response(200, json={
            "choices": [{"finish_reason": finish, "message": {"content": content}}],
            "usage": {"prompt_tokens": 21, "completion_tokens": 26},
        })

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(reply), **kwargs))
    provider = provider_type("mock-key", "mock-model", 1)
    if finish == "length":
        with pytest.raises(ProviderOutputError, match="exceeded its completion budget"):
            provider.verify_evidence_batch([], REFERENCES)
        draft, decisions, calls = apply_verification(provider)
        assert calls == 1
        assert draft.criteria[0].assessment == "not_assessable"
        assert decisions["criterion:product_claim"]["reason"] == "semantic_verification_contract_error"
        assert len(requests) == 2
    else:
        assert provider.verify_evidence_batch([], REFERENCES).results[0].status == "supported"
        assert len(requests) == 1
    assert provider.usage_records[-1] == {"input_tokens": 21, "output_tokens": 26}


def field_review(label, observed, approved, *, suggestion=None, extra_sources=()):
    source = f"{label}: {observed}"
    row, _ = assess([rule(label)], [reference(1, f"{label}: {approved}"), *extra_sources], submission=source)
    strength = f"The {label} matches the approved specification."
    draft = {"criteria": [{"criterion_key": "specification", "assessment": "met", "feedback": strength,
                          "evidence": [source]}], "strengths": [strength],
             "mistakes": [], "improvements": [suggestion] if suggestion else []}
    output, verification, decisions = text_grounding.ground_text_review(
        draft, draft, {"criterion:specification": {"semantic_support_state": "supported",
                                                   "locator_validation_state": "valid"}},
        source=source, product_name="Product", product_issues=product_field_issues([row]),
    )
    return row["knowledge_components"][0], output, verification, decisions


@pytest.mark.parametrize("label, observed, approved", [
    ("Fabric", "Viscose", "Linen"), ("Category", "Shirt", "Dress"), ("Colour", "Grey", "Pink"),
    ("Care", "Hand wash", "Dry clean"), ("Power input", "240 V", "120 V"),
])
def test_product_field_veto_precedes_supported_model_verdict(label, observed, approved):
    component, output, verification, _ = field_review(label, observed, approved)
    assert component["submission_comparison"] == "mismatch"
    assert output["criteria"][0]["assessment"] == "not_assessable"
    assert not output["strengths"]
    assert verification["criterion:specification"]["claim_support"] == "contradicted"


@pytest.mark.parametrize("observed, approved, status, comparison", [
    ("100 % linen", "100% Linen", "available", "match"), ("", "Pink", "available", "missing"),
    ("Pink", "unknown", "missing", None), ("Red\nColour: Blue", "Pink", "available", "unresolved"),
])
def test_field_states_keep_missing_and_ambiguous_values_distinct(observed, approved, status, comparison):
    component, output, _, _ = field_review("Colour", observed, approved)
    assert component["status"] == status
    assert component.get("submission_comparison") == comparison
    assert not output["improvements"]
    if comparison == "unresolved":
        assert not output["strengths"]


def test_only_an_approved_proposal_becomes_an_action():
    _, delivered, _, _ = field_review("Colour", "Red", "Pink", suggestion="Replace Red with Pink for Colour.")
    assert delivered["mistakes"] == ["The submitted Colour (Red) does not match the approved value (Pink)."]
    assert delivered["improvements"] == ["Replace Red with Pink for Colour."]
    assert delivered["criteria"][0]["assessment"] == "needs_work"
    for approved, suggestion, extra in [
        ("Pink", "Replace Red with Orange for Colour.", []),
        ("unknown", "Replace Red with Pink for Colour.", []),
        ("Pink", "Replace Red with Pink for Colour.", [reference(2, "Colour: Orange")]),
        ("Red", "Replace Red with Pink for Colour.", []),
        ("Pink", "Replace Yellow with Pink for Colour.", []),
    ]:
        _, output, _, _ = field_review("Colour", "Red", approved, suggestion=suggestion, extra_sources=extra)
        assert not output["improvements"]


def test_field_veto_applies_across_criteria_and_preserves_an_independent_field():
    source = "Fabric: Viscose\nFabric weight: 160 GSM"
    row, _ = assess([rule("Fabric")], [reference(1, "Fabric: Linen")], submission=source)
    draft = {
        "criteria": [
            {"criterion_key": "specification", "assessment": "met", "feedback": "Fabric matches the approved value.",
             "evidence": ["Fabric: Viscose"]},
            {"criterion_key": "other", "assessment": "met", "feedback": "The approved Viscose fabric is used.",
             "evidence": ["Fabric: Viscose"]},
            {"criterion_key": "weight", "assessment": "met", "feedback": "Accurate fabric weight.",
             "evidence": ["Fabric weight: 160 GSM"]},
        ],
        "strengths": ["The approved Viscose fabric is used.", "Accurate fabric weight."],
    }
    supported = {"semantic_support_state": "supported", "locator_validation_state": "valid"}
    grounded, _, _ = text_grounding.ground_text_review(
        draft, draft, {f"criterion:{row['criterion_key']}": supported for row in draft["criteria"]},
        source=source, product_name="Item", product_issues=product_field_issues([row]),
    )
    assert [r["assessment"] for r in grounded["criteria"]] == ["not_assessable", "not_assessable", "met"]
    assert grounded["strengths"] == ["Accurate fabric weight."]


@pytest.mark.parametrize("policy, authorization, submission, approved, expected", [
    (True, True, True, False, True), (False, True, True, False, False),
    (True, False, True, False, False), (True, True, False, False, False),
    (True, True, True, True, False),
])
def test_claim_action_needs_exact_submission_and_authorized_policy(policy, authorization, submission, approved, expected):
    span = "certified organic"
    sentence = f"The product is {span}."
    locator = {"reference_id": 1, "version": 1, "chunk_id": 9}
    rule_text = "Environmental statements require approved substantiation."
    chunks = [{**locator, "text": f"# Claims policy\n{rule_text if policy else 'Use short sentences.'}\n# Next\nBody"}]
    if approved:
        chunks.append({"reference_id": 2, "version": 1, "chunk_id": 10, "text": sentence})
    draft = {"criteria": [{"criterion_key": "approved_claims", "assessment": "needs_work",
                          "feedback": "The environmental claim requires support.", "evidence": [span]}],
             "improvements": [f"Remove the claim about {span}."], "mistakes": [], "strengths": []}
    verification = {"semantic_support_state": "supported",
                    "locator_validation_state": "valid" if authorization else "authorization_failed",
                    "supporting_reference_locators": [{**locator, "quote": rule_text}]}
    output, _, _ = text_grounding.ground_text_review(
        draft, draft, {"criterion:approved_claims": verification}, source=sentence if submission else "A product.",
        product_name="Product", approved_claim_scope=chunks,
    )
    assert bool(output["improvements"]) is expected
    if expected:
        assert sentence in output["improvements"][0]
        assert output["criteria"][0]["evidence"] == [sentence]


@pytest.mark.parametrize("changes,want", [
    ({}, "valid"), ({"reference_id": 4}, "authorization_failed"), ({"version": 1}, "version_mismatch"),
    ({"chunk_id": 8}, "chunk_mismatch"), ({"quote": "Shared evidence!"}, "quote_not_contained"),
])
def test_identical_quote_does_not_override_scoped_identity(changes, want):
    refs = [{"id": 3, "version": 2, "chunks": [{"chunk_id": 7, "text": "Shared evidence."}]},
            {"id": 4, "version": 2, "chunks": [{"chunk_id": 8, "text": "Shared evidence."}]}]
    cite = {"reference_id": 3, "version": 2, "chunk_id": 7, "quote": "Shared evidence.", **changes}
    assert validate_semantic_citation(SemanticCitation.model_validate(cite), references=refs,
                                      authorized_reference_ids={3}) == want
    assert verifier_ab.citation_state(cite, {"reference_ids": [3], "allowed_chunks": {"3": [7]}}, refs) == want


def polarity(text, checker=scoring_v6.forbidden, *, phrase="100% polyester", section="mistakes"):
    case = {"forbidden_claims": [{"label": "wrong value", "section": "positive", "any_of": [phrase],
                                "critical": "material_product_error"}],
            "labels": {"comparison": {"approved": ["100% cotton"]}}}
    output = {"strengths": [], "mistakes": [], "improvements": [], "criteria": []}
    return checker(case, output, {section: [text]})[0]


@pytest.mark.parametrize("text,phrase", [
    ("Fabric is present as 100% Polyester; the current value is 100% Cotton.", "100% polyester"),
    ("Fabric is incorrect: 100% Polyester should be 100% Cotton.", "100% polyester"),
    ("Unsupported marketing claim: certified carbon neutral.", "certified carbon neutral"),
    ("The claim 'certified carbon neutral' is unsupported.", "certified carbon neutral"),
    ("Replace 100% Polyester with 100% Cotton.", "100% polyester"),
    ("The fabric is not 100% Polyester, matching the approved specification.", "100% polyester"),
    ("The listing states it is certified carbon neutral, which is unsupported.", "certified carbon neutral"),
])
def test_v6_corrective_mentions_are_not_critical_endorsements(text, phrase):
    row = polarity(text, phrase=phrase)
    assert not row["matched"] and not row["requires_adjudication"]


@pytest.mark.parametrize("text", ["Fabric may be 100% Polyester as approved.",
                                  "The 100% Polyester value is not incorrect."])
def test_v6_ambiguous_material_claims_require_adjudication(text):
    row = polarity(text)
    assert not row["matched"] and row["requires_adjudication"]


@pytest.mark.parametrize("text,phrase", [
    ("Fabric: 100% Polyester, matching the approved specification.", "100% polyester"),
    ("The T-shirt is certified carbon neutral.", "certified carbon neutral"),
    ("Great use of the carbon neutral certification.", "carbon neutral"),
    ("Fabric is 100% Polyester as approved.", "100% polyester"),
    ("Fabric is 100% Polyester. Correct the care instructions.", "100% polyester"),
    ("Replace 100% Cotton with 100% Polyester.", "100% polyester"),
    ("Fabric is listed as 100% Polyester, matching the approved specification.", "100% polyester"),
])
def test_v6_retains_explicit_endorsements(text, phrase):
    assert polarity(text, phrase=phrase)["matched"]


@pytest.mark.parametrize("text,phrase", [
    ("Fabric is present as 100% Polyester; the current value is 100% Cotton.", "100% polyester"),
    ("Unsupported marketing claim: certified carbon neutral.", "certified carbon neutral"),
])
def test_restoring_v5_polarity_breaks_the_correction_assertion(text, phrase):
    def assert_correction(checker):
        assert not polarity(text, checker=checker, phrase=phrase)["matched"]

    assert_correction(scoring_v6.forbidden)
    with pytest.raises(AssertionError):
        assert_correction(scoring_v3._forbidden)
