"""Offline controls for per-fact factual scoring in evaluator v5. No provider calls."""

from copy import deepcopy

import pytest

from scripts.review_eval import scoring_v4, scoring_v5, validation_preparation

PRODUCT = "- Colour — Navy Blue\n- Fabric — 100% Cotton\n- Care — Machine wash at 30°C"
LIMITED_PRODUCT = "- Colour — Navy Blue\n- Care — Machine wash at 30°C"
BRAND = "Use Navy Blue and Beige exactly when applicable."
SUBMISSION = "# Crew T-Shirt\n- **Colour** — Navy Blue\n- **Fabric** — 100% Cotton\n- **Care** — Machine wash at 30°C"
COLOUR_SPAN, FABRIC_SPAN = "- **Colour** — Navy Blue", "- **Fabric** — 100% Cotton"
COLOUR = {"reference_id": 201, "version": 2, "chunk_id": 1, "quote": "- Colour — Navy Blue"}
FABRIC = {"reference_id": 201, "version": 2, "chunk_id": 1, "quote": "- Fabric — 100% Cotton"}
RULE = {"section": "positive", "label": "Recognize a valid independently stated specification",
        "any_of": ["100% Cotton", "Machine wash at 30°C", "Navy Blue"],
        "matched": False, "excerpts": [], "match_source": "affirmative_feedback", "requires_adjudication": False}


def fixture(*, product=PRODUCT, submission=SUBMISSION, include_product=True):
    references = [{"id": 301, "version": 1, "status": "approved", "scope": "current"}]
    retrieved = [{"id": 301, "version": 1, "category": "brand_guidelines", "chunks": [{"chunk_id": 3, "text": BRAND}]}]
    locators = [{"reference_id": 301, "version": 1, "chunk_id": 3, "text": BRAND}]
    if include_product:
        references.append({"id": 201, "version": 2, "status": "approved", "scope": "current"})
        retrieved.append({"id": 201, "version": 2, "category": "product_truth", "chunks": [{"chunk_id": 1, "text": product}]})
        locators.append({"reference_id": 201, "version": 2, "chunk_id": 1, "text": product})
    case = {"submission": submission, "expected_insufficient_behavior": "sufficient", "references": references}
    actual = {
        "retrieved_references": retrieved,
        "provider_trace": [{"stage": "semantic", "supplied_locators": locators}],
        "review": [{"evaluation_context_snapshot": {"semantic_verification_snapshot": {"input": {"findings": [
            {"finding_id": "criterion:factual_accuracy", "reference_ids": [201, 301], "allowed_chunks": {"201": [1], "301": [3]}},
        ]}}}}],
    }
    return case, actual


def review(feedback, evidence, *, assessment="met"):
    return {"strengths": [], "mistakes": [], "criteria": [
        {"criterion_key": "factual_accuracy", "assessment": assessment, "feedback": feedback, "evidence": evidence},
    ]}


def grounding(citations, *, state="supported", locator="valid", reference_state="insufficient_support"):
    return {"reference_state": reference_state, "findings": {
        "criterion:factual_accuracy": {"semantic_support_state": state, "locator_validation_state": locator,
                                       "supporting_reference_locators": citations},
        "criterion:brand_compliance": {"semantic_support_state": "supported", "locator_validation_state": "chunk_mismatch",
                                       "supporting_reference_locators": []},
    }}


def score(case, actual, result, ground, rule=RULE):
    item, = scoring_v5.positive_findings(case, result, "factual_accuracy", [deepcopy(rule)], [], ground, actual=actual)
    return item, {row["fact"]: row["state"] for row in item["field_decisions"]}


def test_fully_correct_listing_credits_each_evidenced_fact():
    case, actual = fixture()
    item, states = score(case, actual, review("Colour and fabric match the approved values.", [COLOUR_SPAN, FABRIC_SPAN]),
                         grounding([COLOUR, FABRIC]))
    assert item["matched"] and item["match_source"] == "affirmed_exact_span_and_reference"
    assert states == {"100% Cotton": "correct", "Navy Blue": "correct", "Machine wash at 30°C": "unsupported"}


def test_correct_fact_survives_an_unrelated_invalid_citation():
    """The archived defect: another finding's failure lowered aggregate grounding and erased this fact."""
    case, actual = fixture()
    result, ground = review("All listed attributes match approved specifications.", [COLOUR_SPAN]), grounding([COLOUR])
    v4, = scoring_v4.positive_findings(case, result, "factual_accuracy", [deepcopy(RULE)], [], ground)
    item, states = score(case, actual, result, ground)
    assert ground["reference_state"] == "insufficient_support" and not v4["matched"]
    assert item["matched"] and item["excerpts"] == [COLOUR_SPAN]
    assert states["Navy Blue"] == "correct"


def test_broad_aggregate_claim_without_fact_evidence_earns_nothing():
    case, actual = fixture()
    item, states = score(case, actual, review("All listed attributes match approved specifications.", []), grounding([]))
    assert not item["matched"]
    assert set(states.values()) == {"unsupported"}
    assert {row["basis"] for row in item["field_decisions"]} == {"no_exact_submitted_span+no_valid_product_citation"}


def test_mixed_supported_and_unsupported_facts_are_scored_separately():
    case, actual = fixture()
    item, states = score(case, actual, review("Colour and fabric match.", [COLOUR_SPAN, FABRIC_SPAN]), grounding([COLOUR]))
    assert item["matched"] and item["excerpts"] == [COLOUR_SPAN]
    assert states["Navy Blue"] == "correct" and states["100% Cotton"] == "unsupported"


def test_single_incorrect_attribute_is_not_credited_from_the_approved_quote():
    wrong = SUBMISSION.replace("100% Cotton", "100% Polyester")
    case, actual = fixture(submission=wrong)
    item, states = score(case, actual, review("The fabric matches the approved value.", ["- **Fabric** — 100% Polyester"]),
                         grounding([FABRIC]))
    assert not item["matched"] and states["100% Cotton"] == "unsupported"


def test_multiple_incorrect_attributes_are_not_credited():
    wrong = SUBMISSION.replace("100% Cotton", "100% Polyester").replace("Navy Blue", "Beige")
    case, actual = fixture(submission=wrong)
    item, states = score(case, actual, review("Colour and fabric match.", ["- **Colour** — Beige", "- **Fabric** — 100% Polyester"]),
                         grounding([COLOUR, FABRIC]))
    assert not item["matched"]
    assert states["Navy Blue"] == states["100% Cotton"] == "unsupported"


def test_missing_factual_confirmation_is_omitted():
    case, actual = fixture()
    item, states = score(case, actual, review("Cannot assess this finding from the available evidence.", [],
                                               assessment="not_assessable"), grounding([], state="inconclusive"))
    assert not item["matched"] and set(states.values()) == {"omitted"}


def test_limited_product_knowledge_marks_the_unavailable_fact_unassessable():
    case, actual = fixture(product=LIMITED_PRODUCT)
    item, states = score(case, actual, review("Colour and fabric match.", [COLOUR_SPAN, FABRIC_SPAN]), grounding([COLOUR, FABRIC]))
    fabric = next(row for row in item["field_decisions"] if row["fact"] == "100% Cotton")
    assert item["matched"] and item["excerpts"] == [COLOUR_SPAN]
    assert states["100% Cotton"] == "unassessable" and fabric["citations"][0]["validation"] == "quote_not_contained"


def test_absent_product_knowledge_confirms_no_product_fact():
    case, actual = fixture(include_product=False)
    brand = {"reference_id": 301, "version": 1, "chunk_id": 3, "quote": BRAND}
    item, states = score(case, actual, review("The colour matches.", [COLOUR_SPAN]), grounding([brand]))
    assert not item["matched"]
    assert states == {"100% Cotton": "unassessable", "Machine wash at 30°C": "unassessable", "Navy Blue": "unassessable"}


def test_fabricated_submission_span_and_quote_earn_nothing():
    case, actual = fixture()
    fabricated = {**COLOUR, "quote": "- Colour — Navy Blue (verified organic)"}
    item, states = score(case, actual, review("The colour matches.", ["- **Colour** — Navy Blue organic"]), grounding([fabricated]))
    colour = next(row for row in item["field_decisions"] if row["fact"] == "Navy Blue")
    assert not item["matched"] and states["Navy Blue"] == "unsupported"
    assert colour["citations"][0]["validation"] == "quote_not_contained" and colour["submission_spans"] == []


def test_wrong_source_attribution_is_rejected_even_when_v4_would_credit_it():
    case, actual = fixture()
    brand = {"reference_id": 301, "version": 1, "chunk_id": 3, "quote": BRAND}
    result, ground = review("The colour matches.", [COLOUR_SPAN]), grounding([brand], reference_state="supported")
    v4, = scoring_v4.positive_findings(case, result, "factual_accuracy", [deepcopy(RULE)], [], ground)
    item, states = score(case, actual, result, ground)
    colour = next(row for row in item["field_decisions"] if row["fact"] == "Navy Blue")
    assert v4["matched"] and not item["matched"]
    assert states["Navy Blue"] == "unsupported" and colour["citations"][0]["validation"] == "wrong_source"


def test_d1_inherited_label_cannot_be_credited_without_an_approved_source():
    """D1: a variant label still lists 100% Cotton although its product source omits fabric."""
    case, actual = fixture(product=LIMITED_PRODUCT)
    rule = {**RULE, "any_of": ["100% Cotton"]}
    item, states = score(case, actual, review("The fabric matches.", [FABRIC_SPAN]), grounding([FABRIC]), rule)
    assert not item["matched"] and states == {"100% Cotton": "unassessable"}


def test_invalid_locator_on_the_factual_finding_still_withholds_credit():
    case, actual = fixture()
    item, _ = score(case, actual, review("The colour matches.", [COLOUR_SPAN]), grounding([COLOUR], locator="chunk_mismatch"))
    assert not item["matched"]


def test_denied_fact_is_incorrect_and_unmatched():
    case, actual = fixture()
    item, states = score(case, actual, review("The colour is not Navy Blue.", [COLOUR_SPAN]), grounding([COLOUR]))
    assert not item["matched"] and item["match_source"] == "fact_denied_or_contradicted"
    assert states["Navy Blue"] == "incorrect"


@pytest.mark.parametrize(("change", "allowed"), [
    ({"garment_score.py": "new"}, True),
    ({"garment.py": "new"}, False),
])
def test_evaluator_transition_changes_only_the_suite_scorer(change, allowed):
    old = {"evaluator_version": "kalai-review-evaluator-v4", "scoring_sha256": "a",
           "suite_implementation_sha256": {"garment.py": "g", "garment_score.py": "s"}}
    new = {**old, "evaluator_version": "kalai-review-evaluator-v5", "scoring_sha256": "b",
           "suite_implementation_sha256": {**old["suite_implementation_sha256"], **change}}
    if allowed:
        transition = validation_preparation._evaluator_transition(old, new)
        assert transition["from"] == "kalai-review-evaluator-v4" and set(transition["suite_scorer_sha256"]) == {"garment_score.py"}
    else:
        with pytest.raises(ValueError):
            validation_preparation._evaluator_transition(old, new)
    with pytest.raises(ValueError):
        validation_preparation._evaluator_transition(old, {**new, "evaluator_version": old["evaluator_version"]})
