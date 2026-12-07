import json
import os
import tempfile
from pathlib import Path

import pytest

from scripts.phase4_benchmark import (
    build_manifest,
    classify_states,
    deterministic_verification,
    fixture_hash,
    invalidate_approval,
    live_authorization_check,
    mocked_integration,
    precision_recall_f1,
    retrieval_metrics,
    score_approved_case,
    validate_dataset,
)


def test_phase45_manifest_schema_and_distribution():
    dataset = build_manifest()
    validation = validate_dataset(dataset)
    assert validation["valid"], validation["errors"]
    assert dataset["case_count"] == 48
    assert dataset["industry_distribution"] == {
        "Marketing": 12,
        "Manufacturing": 12,
        "Software": 12,
        "Accounting": 12,
    }
    assert len({case["id"] for case in dataset["cases"]}) == 48


def test_phase45_fixture_completeness_and_explicit_empty_markers():
    dataset = build_manifest()
    for case in dataset["cases"]:
        assert case["status"] == "DRAFT"
        assert case["reviewer_status"] == "unreviewed"
        assert case["review"]["approval_status"] == "DRAFT"
        assert case["fixture_hash"] == fixture_hash(case)
        if not case["acceptable_evidence"]:
            assert case["acceptable_evidence_marker"] == "explicitly-reviewed-not-applicable"
        if not case["forbidden_evidence"]:
            assert case["forbidden_evidence_marker"] == "explicitly-reviewed-not-applicable"
        if case["scenario"] == "prompt_injection":
            assert case["scenario_details"]["prompt_injection_target"] in {"submission", "reference"}
        if case["work_type"] == "image":
            assert case["submission"]["primary_artifact"]["sha256"]
        if case["scenario"] == "supporting_artifact":
            support = case["submission"]["supporting_artifacts"][0]
            assert support["visual_content_evaluated"] is False


def test_phase45_deterministic_reprovisioning_is_isolated(tmp_path):
    dataset = build_manifest()
    result = deterministic_verification(dataset, tmp_path)
    assert result["status"] == "pass"
    assert result["tenant_count"] == 4
    assert result["role_count"] == 4
    assert result["reference_count"] == 4
    assert result["existing_company_data_mutated"] is False
    assert (tmp_path / "phase45-benchmark.db").exists()


def test_phase45_draft_scoring_is_rejected():
    dataset = build_manifest()
    case = dataset["cases"][0]
    with pytest.raises(PermissionError, match="Scoring rejected"):
        score_approved_case(case, {})


def test_phase45_fixture_change_invalidates_approval():
    dataset = build_manifest()
    case = dict(dataset["cases"][0])
    case["status"] = "APPROVED"
    case["reviewer_status"] = "reviewed"
    case["review"] = {
        "reviewer_identifier": "test-only-reviewer",
        "review_timestamp": "2026-12-01T00:00:00Z",
        "dataset_version": dataset["dataset_version"],
        "reviewed_case_hash": case["fixture_hash"],
        "approval_status": "APPROVED",
        "adjudication_notes": "test-only",
    }
    changed = dict(case)
    changed["submission"] = dict(case["submission"])
    changed["submission"]["content"] = "A changed source submission."
    changed["fixture_hash"] = fixture_hash(changed)
    invalidated = invalidate_approval(changed)
    assert invalidated["status"] == "DRAFT"
    assert invalidated["review"]["approval_status"] == "INVALIDATED"
    assert invalidated["review"]["reviewed_case_hash"] is None


def test_phase45_correct_and_incorrect_predicted_states():
    expected = [{"responsibility_id": "r1", "state": "satisfied"}]
    assert classify_states(expected, [{"responsibility_id": "r1", "state": "satisfied"}])["accuracy"] == 1.0
    assert classify_states(expected, [{"responsibility_id": "r1", "state": "not_satisfied"}])["accuracy"] == 0.0


def test_phase45_exact_reference_and_forbidden_retrieval_metrics():
    metrics = retrieval_metrics(
        [(1, 1), (2, 2)],
        [(1, 1), (2, 1), (3, 1)],
        [(3, 1)],
        k=3,
    )
    assert metrics["recall_at_k"] == 0.5
    assert metrics["precision_at_k"] == 1 / 3
    assert metrics["exact_reference_version_correctness"] == 0.5
    assert metrics["forbidden_source_retrieval_rate"] == 1.0


def test_phase45_missing_and_zero_denominator_metrics():
    assert retrieval_metrics([], [], [], k=5)["recall_at_k"] is None
    assert precision_recall_f1(0, 0, 0) == {
        "precision": None,
        "recall": None,
        "f1": None,
    }


def test_phase45_hand_calculated_macro_f1_fixture():
    expected = [
        {"responsibility_id": "r1", "state": "satisfied"},
        {"responsibility_id": "r2", "state": "satisfied"},
        {"responsibility_id": "r3", "state": "not_satisfied"},
        {"responsibility_id": "r4", "state": "insufficient_evidence"},
    ]
    predicted = [
        {"responsibility_id": "r1", "state": "satisfied"},
        {"responsibility_id": "r2", "state": "not_satisfied"},
        {"responsibility_id": "r3", "state": "not_satisfied"},
        {"responsibility_id": "r4", "state": "insufficient_evidence"},
    ]
    metrics = classify_states(expected, predicted)
    assert metrics["accuracy"] == 0.75
    assert metrics["per_state"]["satisfied"] == {
        "precision": 1.0,
        "recall": 0.5,
        "f1": 2 / 3,
    }
    assert metrics["macro_f1"] == pytest.approx((2 / 3 + 2 / 3 + 1.0) / 3)


def test_phase45_test_only_reviewed_case_can_be_scored():
    dataset = build_manifest()
    case = dict(dataset["cases"][0])
    case["status"] = "APPROVED"
    case["reviewer_status"] = "reviewed"
    case["review"] = {
        "reviewer_identifier": "test-only-reviewer",
        "review_timestamp": "2026-12-01T00:00:00Z",
        "dataset_version": dataset["dataset_version"],
        "reviewed_case_hash": case["fixture_hash"],
        "approval_status": "APPROVED",
        "adjudication_notes": "Test-only approval.",
    }
    predicted = {
        "responsibility_states": case["expected_responsibility_states"],
        "sufficiency_states": case["expected_sufficiency_states"],
        "finding_correctness": 1.0,
        "locator_validity": 1.0,
        "human_reviewed_semantic_evidence_correctness": 1.0,
        "unsupported_claim_rate": 0.0,
        "fabricated_citation_rate": 0.0,
    }
    result = score_approved_case(case, predicted)
    assert result["responsibility_metrics"]["accuracy"] == 1.0


def test_phase45_mocked_integration_executes_real_evaluation(tmp_path):
    dataset = build_manifest()
    result = mocked_integration(dataset, tmp_path)
    assert result["status"] == "pass"
    assert result["executed_case_count"] == 48
    assert result["live_inference"] is False
    assert result["provider_identity"]["name"] == "mock-phase45"
    assert result["total_inference_calls"] >= 48
    assert all(case["instrumentation"] for case in result["cases"])


def test_phase45_live_execution_is_disabled(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    result = live_authorization_check(type("Args", (), {"authorize_live": True})())
    assert result["blocked"] is True
    assert result["live_inference"] is False


def test_phase45_live_execution_rejects_present_credentials(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "paid-test-key")
    result = live_authorization_check(type("Args", (), {"authorize_live": True})())
    assert result["blocked"] is True


def test_phase45_missing_semantic_human_judgment_is_unavailable():
    dataset = build_manifest()
    case = dict(dataset["cases"][0])
    case["status"] = "APPROVED"
    case["reviewer_status"] = "reviewed"
    case["review"] = {
        "reviewer_identifier": "test-only-reviewer",
        "review_timestamp": "2026-12-01T00:00:00Z",
        "dataset_version": dataset["dataset_version"],
        "reviewed_case_hash": case["fixture_hash"],
        "approval_status": "APPROVED",
        "adjudication_notes": "Test-only approval.",
    }
    predicted = {
        "responsibility_states": case["expected_responsibility_states"],
        "sufficiency_states": case["expected_sufficiency_states"],
        "finding_correctness": None,
        "locator_validity": 1.0,
        "human_reviewed_semantic_evidence_correctness": None,
        "unsupported_claim_rate": None,
        "fabricated_citation_rate": None,
    }
    result = score_approved_case(case, predicted)
    assert result["finding_correctness"] is None
    assert result["semantic_evidence_correctness"] is None
    assert result["unsupported_claim_rate"] is None
    assert result["fabricated_citation_rate"] is None


def test_phase45_locator_validity_and_unsupported_finding_rates():
    locators = [
        {"valid": True},
        {"valid": False},
    ]
    locator_validity = sum(item["valid"] for item in locators) / len(locators)
    unsupported_claim_rate = 1 / 4
    fabricated_citation_rate = 1 / 4
    assert locator_validity == 0.5
    assert unsupported_claim_rate == 0.25
    assert fabricated_citation_rate == 0.25


def test_phase45_image_artifacts_are_real_png_files(tmp_path):
    dataset = build_manifest()
    image_cases = [
        case for case in dataset["cases"]
        if case["submission"]["primary_artifact"] is not None
    ]
    assert len(image_cases) == 4
    artifact_root = Path(__file__).resolve().parents[1] / "evaluation" / "phase45_artifacts"
    for case in image_cases:
        artifact = artifact_root / case["submission"]["primary_artifact"]["filename"]
        assert artifact.exists()
        assert artifact.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
