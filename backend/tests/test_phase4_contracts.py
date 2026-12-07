import json

from app.evaluation_context import CONTEXT_CONTRACT_VERSION, resolve_evaluation_context
from app.evidence_validation import build_guidance_items, validate_submission_quotes


def test_evaluation_context_contract_is_versioned_and_bounded():
    context = resolve_evaluation_context(
        tenant_id=7,
        submission_owner_id=11,
        performing_role_id="role-1",
        typed_inputs={"arbitrary_key": "arbitrary value"},
        task={"task_definition_id": "task-1", "task_version_id": 3, "version": 2},
        primary_artifact={
            "artifact_id": 5,
            "content": b"primary",
            "content_type": "text/plain",
        },
    )
    assert context.contract_version == CONTEXT_CONTRACT_VERSION
    assert context.typed_inputs["arbitrary_key"] == "arbitrary value"
    assert context.primary_artifact.sha256


def test_deterministic_quote_validation_rejects_fabrication():
    state, invalid = validate_submission_quotes(["invented claim"], source_text="real submission")
    assert state == "quote_not_contained"
    assert invalid == ["invented claim"]


def test_guidance_preserves_unresolved_missing_evidence():
    items = build_guidance_items(
        draft={"criteria": [], "responsibility_assessments": []},
        missing_evidence=["Authoritative reference unavailable"],
    )
    assert items
    assert items[0]["finding_type"] == "unresolved"
    assert items[0]["missing_information"] == ["Authoritative reference unavailable"]
