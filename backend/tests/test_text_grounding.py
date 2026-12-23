import json
from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.review_delivery import public_review
from app.text_grounding import WITHHELD, absence_verdicts, ground_text_review


@pytest.mark.parametrize(("source", "state", "support"), [
    ("A sample. Snap cap.", "present", "contradicted"),
    ("A sample. Flip-top lid.", "present", "contradicted"),
    ("Cap type: pump dispenser", "present", "contradicted"),
    ("Cap type: none specified", "missing", "supported"),
    ("A sample. No snap cap.", "ambiguous", "indeterminate"),
    ("A sample. Snap cap or screw cap.", "ambiguous", "indeterminate"),
    ("Cap type: none specified\nSnap cap", "ambiguous", "indeterminate"),
    ("A sample description without structured specifications.", "unassessable", "indeterminate"),
])
def test_absence_requires_submission_evidence(source, state, support):
    verdict, = absence_verdicts("The submission provides no cap type, so the comparison is unsupported.", source)
    assert verdict["submission_state"] == state
    assert verdict["support"] == support


def _draft(feedback, evidence, assessment="met"):
    return {
        "strengths": ["Easy to scan.", "Product features match the approved reference."],
        "mistakes": ["The submission provides no cap type."],
        "improvements": ["Add a concise introduction.", "The product is certified safe."],
        "criteria": [{"criterion_key": "specification", "assessment": assessment, "feedback": feedback,
                      "evidence": evidence},
                     {"criterion_key": "style", "assessment": "met", "feedback": "Easy to scan.",
                      "evidence": evidence[:1]}],
        "guidance": [{"finding": "The submission provides no cap type."}],
    }


def _verification(status, quote, explanation=""):
    return {"criterion:specification": {
        "semantic_support_state": status, "locator_validation_state": "valid",
        "supporting_reference_evidence": [quote] if quote else [], "explanation": explanation,
    }}


def test_false_verifier_absence_can_recover_an_independently_proven_correction():
    source = "Sample. 1 L. Snap cap."
    primary = _draft("The listed volume and cap type do not match the approved specifications.",
                     ["1 L", "Snap cap"], "needs_work")
    raw = _verification("unsupported", "750 mL and screw cap", "The submission provides no cap type.")
    final, results, audit = ground_text_review(primary, primary, raw, source=source)
    assert final["criteria"][0]["assessment"] == "needs_work"
    assert "Replace Snap cap with screw cap." in final["improvements"][0]
    assert audit["criterion:specification"]["support"] == "contradicted"
    assert results["criterion:specification"]["claim_support"] == "supported"
    assert results["criterion:specification"]["semantic_support_state"] == "unsupported"
    assert "provides no cap type" not in json.dumps([final, results])
    assert final["criteria"][1]["assessment"] == "met"
    assert "Add a concise introduction." in final["improvements"]
    for invalid in ("authorization_failed", "version_mismatch", "quote_not_contained"):
        raw["criterion:specification"]["locator_validation_state"] = invalid
        unresolved, _, _ = ground_text_review(primary, primary, raw, source=source)
        assert unresolved["criteria"][0]["assessment"] == "not_assessable"
        assert not unresolved["criteria"][0]["evidence"]


@pytest.mark.parametrize(("status", "quote", "grade", "support"), [
    ("supported", "500 mL and screw cap (also called threaded lid)", "met", "supported"),
    ("not_verified", "500 mL and threaded lid", "not_assessable", "verification_unavailable"),
    ("supported", "500 mL and snap cap", "not_assessable", "contradicted"),
    ("unsupported", "500 mL and threaded lid", "not_assessable", "indeterminate"),
])
def test_reference_grades_and_strengths_share_evidence(status, quote, grade, support):
    evidence = ["0.5 L", "Threaded lid"]
    source = "Sample. 0.5 L. Threaded lid."
    primary = _draft("Features match approved specifications.", evidence)
    final, results, audit = ground_text_review(primary, primary, _verification(status, quote), source=source)
    assert final["criteria"][0]["assessment"] == grade
    assert results["criterion:specification"]["claim_support"] == support
    assert ("Product features match the approved reference." in final["strengths"]) == (grade == "met")
    assert "Easy to scan." in final["strengths"]
    assert "The product is certified safe." not in final["improvements"]
    if grade == "not_assessable":
        assert final["criteria"][0]["feedback"] == WITHHELD and not final["criteria"][0]["evidence"]
        assert "The submission lists 0.5 L and Threaded lid." in final["strengths"]
        assert audit["strengths:1"]["dependencies"] == ["criterion:specification"]


def test_legacy_context_and_result_are_projected_without_mutation():
    primary = _draft("Features match approved specifications.", ["0.5 L", "Threaded lid"])
    context = {"semantic_verification_snapshot": {
        "status": "failed", "input": {"findings": [{"finding": primary["criteria"][0]["feedback"]}]},
        "results": _verification("not_verified", "", "The submission provides no cap type."),
    }, "evidence_validation_results": {"findings": primary["guidance"]}}
    before = deepcopy([primary, context])
    result, visible, projected_context = public_review(primary, context)
    assert not visible
    assert result["criteria"][0]["assessment"] == "not_assessable"
    assert result["criteria"][1]["assessment"] == "met"
    assert result["strengths"] == ["Easy to scan."]
    assert projected_context["semantic_verification_snapshot"]["input"] is None
    assert "provides no cap type" not in json.dumps([result, projected_context])
    assert [primary, context] == before


def test_legacy_text_event_stays_private_on_workflow_report_and_requested_review(monkeypatch):
    from app.config import settings
    from app.database import get_db
    from app.intelligence import OperationMode, _record_findings
    from app.main import app
    from app.models import EvaluationEvent
    from scripts.review_eval import pipeline
    from scripts.review_eval.final_readiness import _workspace_scratch

    monkeypatch.setattr(settings, "GROQ_API_KEY", "offline-text-grounding-test")
    case = {"id": "TEXT-GROUNDING", "category": "incorrect", "tenant": "text-control",
            "brand": "Fixture Brand", "product": "Test Jar", "task": "listing-copy", "task_type": "product_description",
            "subrole": "Catalog Editor", "work_type": "text", "submission": "Test Jar. 1 L. Snap cap.", "image": None,
            "objective": "Compare product features against approved specifications.", "deliverable": "a listing",
            "matching": "explicit", "cross_tenant_read_check": True, "references": []}
    false_absence = "The submission provides no cap type."
    endorsement = "Product features match the approved reference."
    draft = {"strengths": ["Easy to scan.", endorsement], "mistakes": [false_absence],
             "improvements": ["Add a concise introduction."], "reference_ids": [],
             "criteria": [{"criterion_key": "review_focus", "assessment": "met", "feedback": endorsement,
                           "evidence": ["1 L", "Snap cap"]}]}

    def mock(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(draft)}, "finish_reason": "stop"}]})

    drive = pipeline.drive_endpoints

    def project_historical(client, case, setup, manifest, actual):
        drive(client, case, setup, manifest, actual)
        assert actual["http"].get("review") == 200, actual.get("http_errors")
        review = actual["review"][0]
        assert false_absence not in json.dumps(review) and endorsement not in json.dumps(review)
        assert "Easy to scan." in review["result"]["strengths"]
        assert review["result"]["criteria"][0]["assessment"] == "not_assessable"
        with contextmanager(app.dependency_overrides[get_db])() as db:
            event = db.get(EvaluationEvent, review["id"])
            stored = {**draft, "guidance": [{"finding": false_absence}]}
            context = {**event.evaluation_context_snapshot, "semantic_verification_snapshot": {
                "status": "failed", "results": {"criterion:review_focus": {
                    "semantic_support_state": "not_verified", "locator_validation_state": "not_provided",
                    "explanation": false_absence,
                }},
            }}
            previous_fields = {column.name: getattr(event, column.name) for column in EvaluationEvent.__table__.columns
                               if column.name not in {"id", "result_json", "evaluation_context_snapshot", "created_at"}}
            historical = EvaluationEvent(**previous_fields, result_json=stored, evaluation_context_snapshot=context,
                                         created_at=event.created_at - timedelta(seconds=1))
            db.add(historical)
            db.commit()
            owner, foreign = setup["headers"][1], setup["headers"][2]
            path = f"/api/submissions/{actual['submission']['id']}/workflow"
            now = datetime.now(timezone.utc)
            for route in (path, f"/api/reports/daily?date={now:%Y-%m-%d}", f"/api/reports/monthly?month={now:%Y-%m}"):
                response = client.get(route, headers=owner)
                assert response.status_code == 200
                assert false_absence not in response.text and endorsement not in response.text
                assert "Easy to scan." in response.text
                if route == path:
                    projected = next(item for item in response.json()["evaluations"] if item["id"] == historical.id)
                    assert projected["result"]["criteria"][0]["assessment"] == "not_assessable"
            assert client.get(path, headers=foreign).status_code in {403, 404}
            output = SimpleNamespace(operation=SimpleNamespace(mode=OperationMode.REQUESTED_REVIEW),
                                     sufficiency=[], upstream=[], evidence=[], metrics={})
            _record_findings(output, [historical])
            assert false_absence not in json.dumps(output.findings) and endorsement not in json.dumps(output.findings)
            assert output.findings[0]["criteria"][0]["assessment"] == "not_assessable"
            db.refresh(historical)
            assert historical.result_json == stored and historical.evaluation_context_snapshot == context

    monkeypatch.setattr(pipeline, "drive_endpoints", project_historical)
    manifest = {"criterion": "review_focus", "rubric_version": "text-grounding-1"}
    quota = {"tokenizer_files": {}, "input_bytes_per_token": 3, "vision_input_reservation": 2048,
             "prompt_token_overhead": 128, "text_completion_cap": 1800, "max_retries": 0}
    with _workspace_scratch(Path(__file__).resolve().parents[1] / "storage") as scratch:
        actual = pipeline.execute_case(case, manifest, scratch, quota, fixture_response=mock)
    assert actual["performance"]["api_calls"] == 0 and actual["persistence"]["delivered_reviews_persisted"]
