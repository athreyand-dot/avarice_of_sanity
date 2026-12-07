from types import SimpleNamespace

import pytest

from app.adaptive_retrieval import (
    build_retrieval_plan,
    empty_retrieval_diagnostics,
    retrieve_adaptively,
)
from app.database import SessionLocal
from app.evaluation_context import EvidenceNeedCoverage, resolve_evaluation_context
from app.evaluations import (
    _apply_context_coverage_downgrades,
    _phase4_outputs,
    resolve_context_sufficiency,
)
from app.schemas import EvaluationCriterionFeedback, EvaluationDraft


OPERATIONS_REPORT = (
    "Reviewed 12 procurement and receiving records. Matched each purchase order to its "
    "invoice and receiving confirmation; 11 records reconciled with no discrepancy. One "
    "record, PO-2047 item 3, showed 18 units received against 20 invoiced, a two-unit "
    "variance. I verified the source documents, recorded the variance for follow-up, and "
    "retained the invoice and receiving references. All other totals and approvals matched "
    "the approved operations standard."
)


def _operations_review_plan(
    *,
    primary_text: str = "",
    inputs: dict | None = None,
    field_key: str = "operations_review_report",
    expected_deliverable: str = "Operations review report",
    reference_associations: list[dict] | None = None,
):
    task = {
        "task_definition_id": "operations-review",
        "task_version_id": 41,
        "version": 1,
        "name": "Operations Review",
        "description": (
            "Review submitted operations records against their source entries and record "
            "reconciliation results."
        ),
        "expected_deliverables": [expected_deliverable],
        "completion_expectations": [
            "State scope, reconcile outcomes, and explain any discrepancy."
        ],
    }
    task_schema = [{
        "key": field_key,
        "label": "Operations review report",
        "description": "Record checked totals and discrepancies.",
        "type": "long_text",
        "required": True,
    }]
    context = resolve_evaluation_context(
        tenant_id=13,
        submission_owner_id=7,
        performing_role_id="operations-reviewer",
        performing_role_name="Operations Reviewer",
        task=task,
        task_schema=task_schema,
        typed_inputs=inputs or {},
        reference_associations=reference_associations or [],
    )
    return build_retrieval_plan(
        tenant_id=13,
        subrole="operations-reviewer",
        submission_text=primary_text,
        primary_submission_text=primary_text,
        context=context.to_retrieval_context(),
    )


def _coverage(status: str, *, authoritative: bool = True) -> dict:
    return EvidenceNeedCoverage(
        need_id="evn_test",
        requirement="Verify the technical specification.",
        authoritative_required=authoritative,
        coverage_status=status,
        missing_evidence=(
            "Current technical evidence is unavailable."
            if status != "retrieved" else None
        ),
        rubric_criterion_ids=["technical_accuracy"],
    ).model_dump(mode="json")


def _phase4_output_sufficiency(coverage_status: str):
    draft = EvaluationDraft(
        strengths=["The work is clear."],
        mistakes=[],
        improvements=["Explain the result."],
        criteria=[
            EvaluationCriterionFeedback(
                criterion_key="technical_accuracy",
                assessment="met",
                feedback="The explanation is clear.",
                evidence=["The item is ready."],
            ),
        ],
        reference_ids=[],
    )
    rubric = SimpleNamespace(
        id=1,
        version="v1",
        criteria=[SimpleNamespace(
            criterion_key="technical_accuracy",
            name="Technical accuracy",
            guidance="Verify technical evidence.",
        )],
    )
    context_snapshot, sufficiency, _ = _phase4_outputs(
        draft,
        tenant_id=1,
        user_id=2,
        role_name="Reviewer",
        role_id="reviewer",
        retrieval_context=None,
        structured_responsibilities=[],
        rubric=rubric,
        diagnostics={
            "evidence_needs": [{
                "id": "evn_test",
                "source_type": "rubric_criterion",
                "source_key": "technical_accuracy",
                "requirement": "Verify technical accuracy.",
                "authoritative_required": True,
                "rubric_criterion_ids": ["technical_accuracy"],
            }],
            "evidence_need_coverage": [_coverage(coverage_status)],
            "sources": [],
            "missing_context": [],
        },
        provider=SimpleNamespace(name="mock", model="isolated"),
    )
    return context_snapshot["sufficiency"], sufficiency


@pytest.mark.parametrize(
    ("coverage_status", "expected_state"),
    [
        ("retrieved", "sufficient"),
        ("missing_submission_information", "missing_submission_information"),
        ("missing_authoritative_knowledge", "missing_authoritative_knowledge"),
        ("ambiguous", "ambiguous"),
        ("conflicting_requirements", "conflicting_requirements"),
        ("stale_reference", "stale_reference"),
        ("unavailable_reference", "unavailable_reference"),
    ],
)
def test_context_sufficiency_resolves_all_seven_states(
    coverage_status: str,
    expected_state: str,
):
    snapshot_sufficiency, output_sufficiency = _phase4_output_sufficiency(
        coverage_status
    )
    assert snapshot_sufficiency["state"] == expected_state
    assert output_sufficiency["state"] == expected_state
    if expected_state == "sufficient":
        assert output_sufficiency["issues"] == []
    else:
        assert output_sufficiency["issues"][0]["rubric_criterion_ids"] == [
            "technical_accuracy"
        ]


def test_context_sufficiency_retains_multiple_issues_and_associations():
    result = resolve_context_sufficiency({
        "evidence_need_coverage": [
            _coverage("stale_reference"),
            {
                **_coverage("missing_submission_information", authoritative=False),
                "need_id": "evn_submission",
                "responsibility_ids": ["responsibility-1"],
            },
        ],
    })
    assert result.state == "stale_reference"
    assert {issue.state for issue in result.issues} == {
        "stale_reference",
        "missing_submission_information",
        "missing_authoritative_knowledge",
    }
    submission_issue = next(
        issue for issue in result.issues
        if issue.state == "missing_submission_information"
    )
    assert submission_issue.evidence_need_ids == ["evn_submission"]
    assert submission_issue.responsibility_ids == ["responsibility-1"]


def test_unresolved_requirement_downgrades_assessment_and_summary_claims():
    draft = EvaluationDraft(
        strengths=["The product is compliant with the required standard."],
        mistakes=[],
        improvements=["Keep the explanation concise."],
        criteria=[
            EvaluationCriterionFeedback(
                criterion_key="technical_accuracy",
                assessment="met",
                feedback="The technical specification is accurate.",
                evidence=["The item is ready."],
            ),
        ],
        reference_ids=[],
    )
    updated = _apply_context_coverage_downgrades(
        draft,
        {
            "evidence_needs": [{
                "id": "evn_test",
                "authoritative_required": True,
                "submission_information_required": False,
                "rubric_criterion_ids": ["technical_accuracy"],
            }],
            "evidence_need_coverage": [{
                "need_id": "evn_test",
                "coverage_status": "missing_authoritative_knowledge",
                "missing_evidence": "No current technical reference was retrieved.",
            }],
        },
    )
    assert updated.criteria[0].assessment == "not_assessable"
    assert "evidence is insufficient" in updated.criteria[0].feedback
    assert updated.strengths == [
        "This conclusion remains unresolved because required evidence was unavailable."
    ]
    assert updated.improvements == ["Keep the explanation concise."]


def test_contradictory_references_keep_criterion_unresolved():
    draft = EvaluationDraft(
        strengths=["The work is clear."],
        mistakes=[],
        improvements=["Explain the result."],
        criteria=[
            EvaluationCriterionFeedback(
                criterion_key="technical_accuracy",
                assessment="met",
                feedback="Two applicable specifications conflict on the measured limit.",
                evidence=["The item is ready."],
            ),
        ],
        reference_ids=[1, 2],
    )
    coverage = {
        "need_id": "evn_test",
        "requirement": "Verify the measured limit.",
        "coverage_status": "retrieved",
        "rubric_criterion_ids": ["technical_accuracy"],
        "retrieved_references": [
            {"reference_id": 1, "version": 1, "status": "available"},
            {"reference_id": 2, "version": 1, "status": "available"},
        ],
    }
    diagnostics = {
        "evidence_need_coverage": [coverage],
        "evidence_needs": [{
            "id": "evn_test",
            "authoritative_required": True,
            "rubric_criterion_ids": ["technical_accuracy"],
        }],
    }
    assert resolve_context_sufficiency(diagnostics, draft=draft).state == (
        "conflicting_requirements"
    )
    updated = _apply_context_coverage_downgrades(draft, diagnostics)
    assert updated.criteria[0].assessment == "not_assessable"


def test_dynamic_evidence_needs_cover_arbitrary_inputs_rubric_role_and_support():
    context = {
        "dynamic_task_context": {
            "task_version_id": 41,
            "name": "Inspect an assembly",
            "description": "Review the completed assembly against approved specifications.",
            "input_schema": [{
                "key": "clearance_measurement",
                "label": "Clearance measurement",
                "description": "Record the measured tolerance in millimeters.",
                "type": "number",
                "required": True,
            }],
            "inputs": {"clearance_measurement": 2.5},
            "expected_deliverables": ["Document the measured clearance."],
            "completion_expectations": ["Compare the value to the approved tolerance."],
            "supporting_artifacts": [{
                "artifact_id": 202,
                "content_type": "text/markdown",
                "content": "Inspection note: the left panel has a narrow clearance.",
            }],
            "rubric": {
                "criteria": [{
                    "key": "tolerance_compliance",
                    "name": "Tolerance compliance",
                    "guidance": "Verify the measured tolerance against the specification.",
                }],
            },
            "references": [],
        },
    }
    responsibilities = [{
        "responsibility_id": "responsibility-assembly",
        "responsibility_version": 3,
        "requirement_level": "mandatory",
        "title": "Confirm safety compliance",
        "description": "Verify required safety standards.",
        "expected_outcomes": ["Confirm the assembly meets the applicable standard."],
        "applicable_conditions": [],
        "supporting_references": [],
    }]
    plan = build_retrieval_plan(
        tenant_id=7,
        subrole="assembly-reviewer",
        submission_text="The panel clearance is 2.5 mm.",
        primary_submission_text="The panel clearance is 2.5 mm.",
        context=context,
        responsibilities=responsibilities,
    )
    needs = {need.source_type: need for need in plan.evidence_needs}
    assert {
        "task_description",
        "input_field",
        "typed_input",
        "expected_deliverable",
        "completion_expectation",
        "responsibility",
        "rubric_criterion",
        "primary_submission",
        "supporting_markdown",
    }.issubset(needs)
    assert "clearance_measurement" in needs["input_field"].retrieval_query
    assert "2.5" in needs["typed_input"].retrieval_query
    assert "tolerance_compliance" in needs["rubric_criterion"].rubric_criterion_ids
    assert "responsibility-assembly" in needs["responsibility"].responsibility_ids
    assert "narrow clearance" in needs["supporting_markdown"].retrieval_query
    assert [need.id for need in plan.evidence_needs] == [
        need.id for need in build_retrieval_plan(
            tenant_id=7,
            subrole="assembly-reviewer",
            submission_text="The panel clearance is 2.5 mm.",
            primary_submission_text="The panel clearance is 2.5 mm.",
            context=context,
            responsibilities=responsibilities,
        ).evidence_needs
    ]


def test_operations_report_presence_is_separate_from_deliverable_quality():
    plan = _operations_review_plan(
        primary_text=OPERATIONS_REPORT,
        inputs={"operations_review_report": OPERATIONS_REPORT},
    )
    diagnostics = empty_retrieval_diagnostics(plan)
    deliverable_needs = {
        need.id
        for need in plan.evidence_needs
        if need.source_type in {"expected_deliverable", "completion_expectation"}
    }
    coverage = [
        item for item in diagnostics["evidence_need_coverage"]
        if item["need_id"] in deliverable_needs
    ]

    assert len(coverage) == 2
    assert all(item["submission_information_required"] for item in coverage)
    assert all(item["submission_information_provided"] for item in coverage)
    assert all(
        item["coverage_status"] != "missing_submission_information"
        for item in coverage
    )
    assert resolve_context_sufficiency({
        "evidence_need_coverage": coverage,
    }).state == "sufficient"
    assert "operations review report" not in OPERATIONS_REPORT.casefold()


def test_missing_required_dynamic_input_remains_missing_even_with_primary_text():
    plan = _operations_review_plan(primary_text=OPERATIONS_REPORT)
    diagnostics = empty_retrieval_diagnostics(plan)

    input_coverage = next(
        item for item in diagnostics["evidence_need_coverage"]
        if next(
            need for need in plan.evidence_needs
            if need.id == item["need_id"]
        ).source_type == "input_field"
    )
    deliverable_coverage = [
        item for item in diagnostics["evidence_need_coverage"]
        if next(
            need for need in plan.evidence_needs
            if need.id == item["need_id"]
        ).source_type in {"expected_deliverable", "completion_expectation"}
    ]

    assert input_coverage["submission_information_required"] is True
    assert input_coverage["submission_information_provided"] is False
    assert input_coverage["coverage_status"] == "missing_submission_information"
    assert all(item["submission_information_provided"] for item in deliverable_coverage)
    assert resolve_context_sufficiency(diagnostics).state == (
        "missing_submission_information"
    )


def test_arbitrary_dynamic_field_and_primary_only_content_are_detected_generically():
    plan = _operations_review_plan(
        primary_text=OPERATIONS_REPORT,
        field_key="custom_payload_907",
    )
    diagnostics = empty_retrieval_diagnostics(plan)
    needs_by_id = {need.id: need for need in plan.evidence_needs}
    input_coverage = next(
        item for item in diagnostics["evidence_need_coverage"]
        if needs_by_id[item["need_id"]].source_type == "input_field"
    )
    deliverable_coverage = [
        item for item in diagnostics["evidence_need_coverage"]
        if needs_by_id[item["need_id"]].source_type in {
            "expected_deliverable",
            "completion_expectation",
        }
    ]

    assert "custom_payload_907" in input_coverage["requirement"]
    assert input_coverage["submission_information_provided"] is False
    assert all(item["submission_information_provided"] for item in deliverable_coverage)
    assert resolve_context_sufficiency({
        "evidence_need_coverage": deliverable_coverage,
    }).state == "sufficient"

    typed_only = _operations_review_plan(
        inputs={"custom_payload_907": OPERATIONS_REPORT},
        field_key="custom_payload_907",
    )
    typed_only_needs = {
        need.id: need for need in typed_only.evidence_needs
    }
    typed_only_coverage = empty_retrieval_diagnostics(
        typed_only
    )["evidence_need_coverage"]
    assert all(
        item["submission_information_provided"]
        for item in typed_only_coverage
        if typed_only_needs[item["need_id"]].source_type in {
            "input_field",
            "expected_deliverable",
            "completion_expectation",
        }
    )


def test_present_but_incomplete_report_keeps_requirement_level_finding():
    plan = _operations_review_plan(
        primary_text="Reviewed records; one discrepancy remains unresolved.",
        inputs={"operations_review_report": "Reviewed records; one discrepancy remains unresolved."},
    )
    diagnostics = empty_retrieval_diagnostics(plan)
    for item in diagnostics["evidence_need_coverage"]:
        item["coverage_status"] = "not_retrieved"
        item["missing_evidence"] = None

    draft = EvaluationDraft(
        strengths=["The report identifies a variance."],
        mistakes=[],
        improvements=["Identify the escalation owner."],
        criteria=[{
            "criterion_key": "report_quality",
            "assessment": "partial",
            "feedback": "The escalation owner is missing.",
            "evidence": ["one discrepancy remains unresolved"],
        }],
        reference_ids=[],
        responsibility_assessments=[{
            "responsibility_id": "responsibility-operations-review",
            "responsibility_version": 1,
            "state": "insufficient_evidence",
            "reasoning_summary": "An escalation owner is not identified.",
            "evidence": [],
            "supporting_references": [],
            "missing_information": ["Escalation owner for the unresolved discrepancy"],
            "actionable_guidance": ["Identify who owns the escalation."],
        }],
    )

    result = resolve_context_sufficiency(diagnostics, draft=draft)
    assert result.state == "missing_submission_information"
    assert "Escalation owner" in result.issues[0].reason
    assert all(
        item["submission_information_provided"]
        for item in diagnostics["evidence_need_coverage"]
        if item["submission_information_required"]
    )


def test_missing_authoritative_knowledge_is_not_hidden_by_present_submission(monkeypatch):
    plan = _operations_review_plan(
        primary_text=OPERATIONS_REPORT,
        inputs={"operations_review_report": OPERATIONS_REPORT},
        expected_deliverable="Compare each record with the approved operations standard.",
        reference_associations=[{
            "reference_id": 812,
            "version": 3,
            "required": True,
            "title": "Approved Operations Standard",
            "status": "available",
        }],
    )
    monkeypatch.setattr(
        "app.adaptive_retrieval.retrieve_reference_chunks",
        lambda *_args, **_kwargs: [],
    )
    with SessionLocal() as db:
        result = retrieve_adaptively(db, plan=plan)

    need_by_id = {need.id: need for need in plan.evidence_needs}
    deliverable = next(
        item for item in result.diagnostics["evidence_need_coverage"]
        if need_by_id[item["need_id"]].source_type == "expected_deliverable"
    )
    assert deliverable["coverage_status"] == "missing_authoritative_knowledge"
    assert deliverable["submission_information_required"] is True
    assert deliverable["submission_information_provided"] is True
    assert resolve_context_sufficiency({
        "evidence_need_coverage": [deliverable],
    }).state == "missing_authoritative_knowledge"


def test_independent_deliverable_requirements_remain_separate_and_product_independent():
    plan = _operations_review_plan(
        primary_text=OPERATIONS_REPORT,
        inputs={"operations_review_report": OPERATIONS_REPORT},
    )
    diagnostics = empty_retrieval_diagnostics(plan)
    requirements = [
        item for item in diagnostics["evidence_need_coverage"]
        if item["requirement"] in {
            "Operations review report",
            "State scope, reconcile outcomes, and explain any discrepancy.",
        }
    ]

    assert len(requirements) == 2
    assert requirements[0]["need_id"] != requirements[1]["need_id"]
    assert all(item["submission_information_provided"] for item in requirements)
    assert plan.product_id is None
    assert plan.product_identity_required is False


def test_category_match_does_not_establish_requirement_coverage(monkeypatch):
    task = {
        "dynamic_task_context": {
            "task_version_id": 8,
            "name": "Technical review",
            "description": "Verify technical compliance against the applicable standard.",
            "input_schema": [],
            "inputs": {},
            "rubric": {
                "criteria": [{
                    "key": "technical_accuracy",
                    "name": "Technical accuracy",
                    "guidance": "Verify each technical claim against an authoritative specification.",
                }],
            },
            "references": [],
            "supporting_artifacts": [],
        },
    }
    plan = build_retrieval_plan(
        tenant_id=9,
        subrole="technical-reviewer",
        submission_text="The item passed.",
        context=task,
        available_categories={"custom_standard"},
    )
    document = SimpleNamespace(
        id=91,
        version=1,
        category="custom_standard",
        product_ids=[],
        title="Unrelated standard",
    )
    chunk = SimpleNamespace(id=911, chunk_index=0, chunk_text="A different process passed.")
    category_match = {
        "document": document,
        "chunk": chunk,
        "relevance_score": 0.9,
        "search_type": "keyword",
    }
    calls = []

    def retrieve(_db, **kwargs):
        calls.append(kwargs)
        return [category_match] if kwargs.get("categories") else []

    monkeypatch.setattr("app.adaptive_retrieval.retrieve_reference_chunks", retrieve)
    with SessionLocal() as db:
        result = retrieve_adaptively(db, plan=plan)
    criterion = next(
        item for item in result.diagnostics["evidence_need_coverage"]
        if "technical_accuracy" in item["rubric_criterion_ids"]
    )
    assert result.matches
    assert criterion["coverage_status"] == "missing_authoritative_knowledge"
    assert criterion["retrieved_references"] == []
    assert len([
        call for call in calls
        if not call.get("categories")
    ]) <= plan.evidence_need_query_limit + 1


def test_mandatory_responsibility_coverage_records_supplied_exact_reference(monkeypatch):
    responsibility = {
        "id": "responsibility-safety",
        "version": 4,
        "requirement_level": "mandatory",
        "title": "Confirm the safety standard",
        "description": "Verify the assembly against the current safety standard.",
        "expected_outcomes": ["Confirm the required safety test result."],
        "applicable_conditions": [],
        "supporting_references": [],
    }
    plan = build_retrieval_plan(
        tenant_id=13,
        subrole="assembly-reviewer",
        submission_text="The assembly passed its test.",
        context={
            "dynamic_task_context": {
                "task_version_id": 14,
                "name": "Assembly review",
                "description": "Review the assembly result.",
                "input_schema": [],
                "inputs": {},
                "rubric": {"criteria": []},
                "references": [],
                "supporting_artifacts": [],
            },
        },
        responsibilities=[responsibility],
    )
    document = SimpleNamespace(
        id=92,
        version=3,
        category="safety_standard",
        product_ids=[],
        title="Current safety standard",
    )
    chunk = SimpleNamespace(
        id=921,
        chunk_index=0,
        chunk_text="Assemblies must pass the specified safety test.",
    )
    match = {
        "document": document,
        "chunk": chunk,
        "relevance_score": 0.88,
        "search_type": "keyword",
    }

    def retrieve(_db, **kwargs):
        if (
            kwargs.get("categories") is None
            and "safety standard" in kwargs["query_text"].lower()
        ):
            return [match]
        return []

    monkeypatch.setattr("app.adaptive_retrieval.retrieve_reference_chunks", retrieve)
    with SessionLocal() as db:
        result = retrieve_adaptively(db, plan=plan)
    coverage = next(
        item for item in result.diagnostics["evidence_need_coverage"]
        if "responsibility-safety" in item["responsibility_ids"]
    )
    assert coverage["authoritative_required"] is True
    assert coverage["coverage_status"] == "retrieved"
    assert coverage["retrieved_references"] == [{
        "reference_id": 92,
        "version": 3,
        "required": False,
        "title": "Current safety standard",
        "category": "safety_standard",
        "chunk_ids": [921],
        "excerpts": ["Assemblies must pass the specified safety test."],
        "status": "available",
    }]


def test_stale_and_unavailable_pins_are_requirement_level_gaps(monkeypatch):
    plan = build_retrieval_plan(
        tenant_id=13,
        subrole="reviewer",
        submission_text="Check the safety requirement.",
        context={
            "dynamic_task_context": {
                "task_version_id": 12,
                "name": "Safety review",
                "description": "Verify the safety requirement.",
                "input_schema": [],
                "inputs": {},
                "expected_deliverables": [],
                "completion_expectations": [],
                "rubric": {"criteria": [{
                    "key": "safety",
                    "name": "Safety",
                    "guidance": "Verify the applicable safety requirement.",
                }]},
                "references": [
                    {
                        "reference_id": 80,
                        "version": 2,
                        "required": False,
                        "available": False,
                        "status": "stale",
                    },
                    {
                        "reference_id": 81,
                        "version": 1,
                        "required": False,
                        "available": False,
                        "status": "unavailable",
                    },
                ],
                "supporting_artifacts": [],
            },
        },
    )
    monkeypatch.setattr("app.adaptive_retrieval.retrieve_reference_chunks", lambda *_args, **_kwargs: [])
    with SessionLocal() as db:
        result = retrieve_adaptively(db, plan=plan)
    criterion = next(
        item for item in result.diagnostics["evidence_need_coverage"]
        if "safety" in item["rubric_criterion_ids"]
    )
    assert criterion["coverage_status"] == "stale_reference"
    assert {item["status"] for item in criterion["reference_constraints"]} == {
        "stale",
        "unavailable",
    }


def test_conflicting_pinned_versions_do_not_collapse_to_one_version(monkeypatch):
    plan = build_retrieval_plan(
        tenant_id=13,
        subrole="reviewer",
        submission_text="Check the safety requirement.",
        context={
            "dynamic_task_context": {
                "task_version_id": 13,
                "name": "Safety review",
                "description": "Verify the safety requirement.",
                "input_schema": [],
                "inputs": {},
                "rubric": {"criteria": [{
                    "key": "safety",
                    "name": "Safety",
                    "guidance": "Verify the applicable safety requirement.",
                }]},
                "references": [
                    {
                        "reference_id": 80,
                        "version": 1,
                        "required": False,
                        "available": True,
                        "status": "available",
                    },
                    {
                        "reference_id": 80,
                        "version": 2,
                        "required": False,
                        "available": True,
                        "status": "available",
                    },
                ],
                "supporting_artifacts": [],
            },
        },
    )
    calls = []

    def retrieve(_db, **kwargs):
        calls.append(kwargs)
        return []

    monkeypatch.setattr("app.adaptive_retrieval.retrieve_reference_chunks", retrieve)
    with SessionLocal() as db:
        result = retrieve_adaptively(db, plan=plan)
    criterion = next(
        item for item in result.diagnostics["evidence_need_coverage"]
        if "safety" in item["rubric_criterion_ids"]
    )
    assert criterion["coverage_status"] == "conflicting_requirements"
    assert {
        item["version"] for item in criterion["reference_constraints"]
    } == {1, 2}
    assert not any(
        item.get("category") == "evidence_need"
        for item in result.diagnostics["attempts"]
    )
    assert all(
        item.get("requested_versions") != {80: 1}
        for item in calls
    )
