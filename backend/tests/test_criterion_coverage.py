from types import SimpleNamespace

import pytest

from app.criterion_coverage import assess_criterion_coverage, deliver_criterion_coverage, matched_reference_criteria
from app.evaluations import resolve_context_sufficiency
from app.review_delivery import public_review
from app.schemas import RubricCriterionInput, criterion_evidence_anchors


def reference(identifier, text, *, category="product_truth", version=2, selected=None):
    document = SimpleNamespace(
        id=identifier, title=f"Reference {identifier}", version=version, category=category, markdown_content=text,
    )
    chunk = SimpleNamespace(id=identifier + 20, chunk_text=f"{document.title}\n\n{selected or text}")
    return {"document": document, "chunk": chunk, "relevance_score": 1}


def rule(label, source="reference_field", *, category="product_truth"):
    return {
        "source": source, "label": label,
        **({"category": category} if source.startswith("reference_") else {}),
        **({"submission_label": label} if source in {"artifact", "reference_field"} else {}),
    }


def assess(rules, references, *, submission="", work_type="text", pins=()):
    criterion = RubricCriterionInput.model_validate({
        "key": "specification", "name": "Specification", "guidance": "Check the requirements.",
        "evidence_requirements": rules,
    })
    criterion = SimpleNamespace(
        criterion_key=criterion.key, name=criterion.name, guidance=criterion.guidance,
        scoring_anchors=criterion_evidence_anchors(criterion.evidence_requirements),
    )
    need = {"id": "criterion", "source_type": "rubric_criterion"}
    row = {"need_id": "criterion", "rubric_criterion_ids": ["specification"], "requirement": criterion.name,
           "reference_constraints": list(pins), "authoritative_required": True, "coverage_status": "retrieved"}
    audit = {"evidence_needs": [need], "evidence_need_coverage": [row]}
    assess_criterion_coverage(audit, [criterion], references, submission=submission, work_type=work_type)
    outcome = resolve_context_sufficiency(audit)
    return row, outcome


@pytest.mark.parametrize(
    ("source", "state", "knowledge"),
    [
        ("- Capacity: 40 L\n- Voltage: 120 V", "sufficient", "complete"),
        ("- Capacity: 40 L\n- Voltage: TBD", "missing_authoritative_knowledge", "partial"),
        ("- Capacity notes: Carrying capacity\n- Nominal voltage range: See catalogue", "missing_authoritative_knowledge", "insufficient"),
    ],
)
def test_complete_partial_and_missing_approved_specification(source, state, knowledge):
    row, outcome = assess([rule("Capacity"), rule("Voltage")], [
        reference(1, source),
        reference(2, "- Voltage: 120 V", category="brand_guidelines"),
    ], submission="- Capacity: 40 L\n- Voltage: 120 V")
    assert (outcome.state, outcome.knowledge_coverage) == (state, knowledge)
    if knowledge == "partial":
        capacity, voltage = row["knowledge_components"]
        assert capacity["evidence"] == [
            {"reference_id": 1, "version": 2, "chunk_id": 21, "excerpt": "- Capacity: 40 L", "value": "40 L"},
        ]
        assert voltage["status"] == "missing"


def test_only_supplied_complete_source_lines_can_establish_coverage():
    row, outcome = assess([rule("Voltage")], [
        reference(1, "- Voltage: 120 V and 240 V with adapter\n- Capacity: 40 L", selected="- Voltage: 120 V"),
        reference(2, "- Voltage: 120 V", selected="Voltage: 120 V"),
    ])
    assert outcome.knowledge_coverage == "insufficient"
    assert row["knowledge_components"][0]["evidence"] == []


def test_conflicting_current_values_and_authoritative_pin():
    refs = [reference(1, "Voltage: 120 V"), reference(2, "Voltage: 240 V")]
    row, outcome = assess([rule("Voltage")], refs)
    assert (outcome.state, outcome.knowledge_coverage) == ("conflicting_requirements", "conflicting")
    assert [item["reference_id"] for item in row["knowledge_components"][0]["evidence"]] == [1, 2]
    row, outcome = assess([rule("Voltage")], refs, pins=[{"reference_id": 1, "version": 2, "status": "available"}])
    assert outcome.state == "sufficient"
    assert row["knowledge_components"][0]["evidence"][0]["reference_id"] == 1


def test_employee_mismatch_presence_and_missing_information_are_distinct():
    reference_row = reference(1, "Voltage: 120 V")
    configured = {**rule("Voltage"), "comparison": "exact"}
    row, outcome = assess([configured, rule("Voltage", "artifact")], [reference_row], submission="Voltage: 240 V")
    assert outcome.state == "sufficient"
    assert row["knowledge_components"][0]["submission_comparison"] == "incorrect"
    assert row["knowledge_components"][1]["status"] == "available"
    result = deliver_criterion_coverage({"criteria": [
        {"criterion_key": "specification", "assessment": "met", "feedback": "Correct.", "evidence": ["Voltage: 240 V"]},
    ]}, [row])
    assert result["criteria"][0] == {
        "criterion_key": "specification", "assessment": "needs_work",
        "feedback": "Change the submitted Voltage to the approved value (120 V).", "evidence": ["Voltage: 240 V"],
    }
    row, outcome = assess([configured, rule("Voltage", "artifact")], [reference_row], submission="Capacity: 40 L")
    assert outcome.state == "missing_submission_information"
    assert row["knowledge_components"][0]["status"] == "available"
    assert row["knowledge_components"][0]["submission_comparison"] == "missing"


def test_reference_field_can_be_limited_to_an_approved_section():
    row, outcome = assess([{**rule("Voltage"), "section": "Specifications"}], [
        reference(1, "## Examples\n- Voltage: 120 V\n\n## Specifications\n- Capacity: 40 L"),
    ])
    assert outcome.knowledge_coverage == "insufficient"
    assert row["knowledge_components"][0]["evidence"] == []


def test_complete_comparison_preserves_specific_fields_without_a_broad_endorsement():
    row, _ = assess([rule("Voltage"), rule("Capacity")], [reference(1, "Voltage: 120 V\nCapacity: 40 L")],
                    submission="Voltage: 120 V\nCapacity: 40 L\nWaterproof: Yes")
    review = {"criteria": [{"criterion_key": "specification", "assessment": "met",
                           "feedback": "All attributes match, including waterproofing.", "evidence": ["Waterproof: Yes"]}],
              "improvements": []}
    delivered = deliver_criterion_coverage(review, [row], verified_matches=matched_reference_criteria([row]))
    finding, = delivered["criteria"]
    assert finding["assessment"] == "met"
    assert "120 V" in finding["feedback"] and "40 L" in finding["feedback"]
    assert "waterproof" not in finding["feedback"]
    assert finding["evidence"] == ["Voltage: 120 V", "Capacity: 40 L"]
    assert delivered["improvements"] == []


def test_artifact_presence_can_receive_credit_without_approved_reference():
    requirements = [{"source": "artifact", "label": "title", "submission_format": "heading"},
                    rule("Voltage", "artifact")]
    row, outcome = assess(requirements, [], submission="# Product guide\nVoltage: 240 V")
    claim = {"criterion_key": "specification", "assessment": "not_assessable", "feedback": "Unknown.", "evidence": []}
    assert outcome.state == "sufficient"
    result = deliver_criterion_coverage({"criteria": [claim]}, [row])
    assert result["criteria"][0]["assessment"] == "met"
    assert result["criteria"][0]["evidence"] == ["# Product guide", "Voltage: 240 V"]
    row, outcome = assess(requirements, [], submission="# Product guide")
    assert outcome.state == "missing_submission_information"
    result = deliver_criterion_coverage({"criteria": [claim]}, [row])
    assert result["criteria"][0]["assessment"] == "needs_work"
    assert result["criteria"][0]["feedback"] == "Add Voltage to your work."


@pytest.mark.parametrize(("source", "status"), [("visual", "not_required"), ("hidden", "not_assessable"),
                                               ("qualitative", "not_required")])
def test_visible_subjective_and_hidden_properties_have_distinct_eligibility(source, status):
    row, _ = assess([rule("Detail", source)], [], work_type="image")
    assert row["knowledge_status"] == status


def test_claims_policy_is_available_but_does_not_supply_the_claims_documentation():
    policy = "## Claims policy\nA warranty extension requires signed documentation.\n\n## Tone\nUse plain English."
    row, outcome = assess([
        rule("Claims policy", "reference_section", category="brand_guidelines"),
        rule("Warranty extension", "reference_field", category="approved_offer"),
    ], [reference(1, policy, category="brand_guidelines"), reference(2, "## Warranty extension\nApproval pending.")])
    assert [item["status"] for item in row["knowledge_components"]] == ["available", "missing"]
    assert outcome.knowledge_coverage == "partial"


def test_mixed_evidence_gaps_keep_each_employee_explanation():
    row, _ = assess([rule("Voltage"), rule("Rear wiring", "hidden")], [])
    assert "I could not check Voltage" in row["knowledge_gap"]
    assert "I could not check Rear wiring from this submission" in row["knowledge_gap"]


def test_partial_delivery_and_history_keep_independent_credit_and_exact_spans():
    row, _ = assess([rule("Capacity"), rule("Voltage")], [reference(1, "Capacity: 40 L")],
                    submission="Capacity: 40 L\nVoltage: 120 V")
    draft = {
        "criteria": [
            {"criterion_key": "specification", "assessment": "met", "feedback": "All facts match.",
             "evidence": ["Capacity: 40 L", "Voltage: 120 V"]},
            {"criterion_key": "readability", "assessment": "met", "feedback": "Clear and concise.",
             "evidence": ["Capacity: 40 L"]},
        ],
        "strengths": [], "mistakes": [], "improvements": [],
    }
    delivered = deliver_criterion_coverage(draft, [row])
    assert delivered["criteria"][1] == draft["criteria"][1]
    factual = delivered["criteria"][0]
    assert factual["assessment"] == "partial"
    assert factual["evidence"] == ["Capacity: 40 L"]
    assert "matches the approved value (40 L)" in factual["feedback"]
    assert "could not check Voltage" in factual["feedback"]
    assert "All facts match" not in factual["feedback"]
    projected, _, _ = public_review(draft, {"evidence_need_coverage": [row]})
    assert projected["criteria"][0] == factual
    assert projected["criteria"][1] == draft["criteria"][1]


def test_legacy_retrieved_row_stays_unresolved_without_semantic_support():
    row, outcome = assess([], [reference(1, "Voltage: 120 V")])
    assert row["coverage_status"] == "retrieved"
    assert outcome.knowledge_coverage == "unresolved"
