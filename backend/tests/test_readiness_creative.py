"""Offline creative-image and historical projection controls with pinned ground truth."""

import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from scripts.review_eval import pipeline
from scripts.review_eval.final_readiness import _employee_endpoints, _workspace_scratch


BACKEND = Path(__file__).resolve().parents[1]
HERO = BACKEND.parent / "kalai-frontend" / "src" / "assets" / "hero.png"
HERO_SHA256 = "881ffbcaafc212e49addad08846a5b82761355fa20624253af3477ba33262c5c"
SIZE = "The image is 343 x 361 pixels."
IMPRESSION = "The palette feels cohesive."
ADVICE = "Try putting a little more space between the two stacked panels."
UNSUPPORTED = "There is a QR code in the lower right."
FALSE = "The image is 403 x 361 pixels."


@pytest.mark.parametrize("dependency", ["valid_size", "false_size", "unsupported_identity", "subjective_rubric"])
def test_creative_fixture_useful_facts_and_rubric_dependencies(monkeypatch, dependency):
    from app.config import settings
    from app.database import get_db
    from app.intelligence import OperationMode, _record_findings
    from app.main import app
    from app.models import EvaluationEvent

    data = HERO.read_bytes()
    assert sha256(data).hexdigest() == HERO_SHA256
    with Image.open(HERO) as image:
        assert image.size == (343, 361)
        assert image.mode == "P" and "transparency" in image.info

    monkeypatch.setattr(settings, "GROQ_API_KEY", "offline-creative-readiness")
    monkeypatch.setattr(pipeline, "render_image", lambda _spec: data)

    dimensions = {"id": "d1", "region": "whole_image", "detail": SIZE, "claims": [
        {"id": "measured", "category": "measurable", "property": "dimensions", "value": {"width": 343, "height": 361}},
    ]}
    aesthetic = {"id": "d2", "region": "whole_image", "detail": IMPRESSION, "claims": [
        {"id": "impression", "category": "subjective", "property": "design_impression",
         "value": {"impression": "cohesive"}},
    ]}
    false_size = {"id": "d3", "region": "whole_image", "detail": FALSE, "claims": [
        {"id": "false_size", "category": "measurable", "property": "dimensions", "value": {"width": 403, "height": 361}},
    ]}
    unidentified = {"id": "d4", "region": "bottom_right", "detail": UNSUPPORTED, "claims": [
        {"id": "identity", "category": "semantic", "property": "visual_identity", "value": {"description": UNSUPPORTED}},
    ]}

    def linked(text, evidence, claim):
        return {"text": text, "evidence_ids": [evidence], "claim_ids": [claim]}

    criterion_detail, criterion_claim = {
        "valid_size": (dimensions, "measured"), "false_size": (false_size, "false_size"),
        "unsupported_identity": (unidentified, "identity"), "subjective_rubric": (aesthetic, "impression"),
    }[dependency]
    objective = {"subjective_rubric": "Assess whether the palette feels cohesive.",
                 "unsupported_identity": "Check whether the artwork contains a QR code."}.get(dependency, SIZE)
    response = {
        "visible_details": [dimensions, aesthetic, false_size, unidentified],
        "strengths": [linked(SIZE, "d1", "measured"), linked(IMPRESSION, "d2", "impression"),
                      linked(UNSUPPORTED, "d1", "measured")],
        "mistakes": [linked(FALSE, "d3", "false_size")],
        "improvements": [linked("Move the QR code to the center.", "d1", "measured"),
                         linked(ADVICE, "d2", "impression")],
        "criteria": [{"criterion_key": "review_focus", "assessment": "met",
                      "feedback": criterion_detail["detail"], "evidence_ids": [criterion_detail["id"]],
                      "claim_ids": [criterion_claim]}],
        "reference_ids": [],
    }
    case = {
        "id": "CREATIVE-HERO", "tenant": "creative-readiness", "product": "Repository Herocard",
        "brand": "Readiness Fixtures", "task": "creative-artwork", "task_type": "creative_review",
        "subrole": "Visual Reviewer", "work_type": "image", "submission": None, "image": {"fixture": "repository hero"},
        "objective": objective, "deliverable": "a repository illustration", "matching": "explicit",
        "references": [], "cross_tenant_read_check": True, "category": "creative",
    }

    def mock(request):
        assert "findings" not in json.loads(json.loads(request.content)["messages"][-1]["content"][0]["text"])
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(response)},
                                                     "finish_reason": "stop"}]})

    drive = _employee_endpoints(pipeline.drive_endpoints)

    def inspect_surfaces(client, case, setup, manifest, actual):
        drive(client, case, setup, manifest, actual)
        if dependency != "valid_size":
            return
        ident = actual["review"][0]["id"]
        with contextmanager(app.dependency_overrides[get_db])() as db:
            event = db.get(EvaluationEvent, ident)
            safe_result, safe_context = event.result_json, event.evaluation_context_snapshot
            stored = json.loads(json.dumps(safe_result))
            stored["_visual_grounding_audit"]["method_version"] = "raster-grounding-v1"
            stored["visual_evidence"].append({"id": "old", "region": "bottom_right", "detail": UNSUPPORTED})
            for key in ("strengths", "mistakes", "improvements"):
                stored[key] = [UNSUPPORTED]
            stored["criteria"][0].update(feedback=UNSUPPORTED, evidence=[UNSUPPORTED])
            stored["guidance"] = [{"finding": UNSUPPORTED}]
            old_context = {
                **safe_context, "semantic_verification_snapshot": {"results": {"old": {"explanation": UNSUPPORTED}}},
                "evidence_validation_results": {"findings": [{"finding": UNSUPPORTED}]},
            }
            old_values = {column.name: getattr(event, column.name) for column in EvaluationEvent.__table__.columns
                          if column.name not in {"id", "result_json", "evaluation_context_snapshot", "created_at"}}
            historical = EvaluationEvent(
                **old_values, result_json=stored, evaluation_context_snapshot=old_context,
                created_at=event.created_at - timedelta(seconds=1),
            )
            db.add(historical)
            db.commit()
            owner, foreign = setup["headers"][1], setup["headers"][2]
            path = f"/api/submissions/{actual['submission']['id']}/workflow"
            workflow = client.get(path, headers=owner)
            assert workflow.status_code == 200
            projected = next(item for item in workflow.json()["evaluations"] if item["id"] == historical.id)
            assert not projected["visual_evidence"]
            assert projected["result"]["criteria"][0]["assessment"] == "not_assessable"
            assert UNSUPPORTED not in workflow.text
            assert client.get(path, headers=foreign).status_code in (403, 404)
            now = datetime.now(timezone.utc)
            for report_path in (f"/api/reports/daily?date={now:%Y-%m-%d}", f"/api/reports/monthly?month={now:%Y-%m}"):
                report = client.get(report_path, headers=owner)
                assert report.status_code == 200 and UNSUPPORTED not in report.text
            output = SimpleNamespace(operation=SimpleNamespace(mode=OperationMode.REQUESTED_REVIEW),
                                     sufficiency=[], upstream=[], evidence=[], metrics={})
            _record_findings(output, [historical])
            assert UNSUPPORTED not in json.dumps(output.findings)
            db.refresh(historical)
            assert historical.result_json == stored
            assert historical.result_json["criteria"][0]["assessment"] == "met"

    monkeypatch.setattr(pipeline, "drive_endpoints", inspect_surfaces)
    manifest = {"criterion": "review_focus", "rubric_version": "creative-readiness-v1"}
    quota = {"tokenizer_files": {}, "input_bytes_per_token": 3, "vision_input_reservation": 2048,
             "prompt_token_overhead": 128, "max_retries": 0}
    with _workspace_scratch(BACKEND / "storage") as scratch:
        actual = pipeline.execute_case(case, manifest, scratch, quota, fixture_response=mock)

    assert actual["performance"]["api_calls"] == 0
    assert actual["performance"]["mock_calls"] == 1
    assert actual["persistence"]["delivered_reviews_persisted"]
    review = actual["review"][0]
    assert review["evaluation_context_snapshot"]["primary_artifact"]["sha256"] == HERO_SHA256
    assert {item["validation_status"] for item in review["visual_evidence"]} == {"supported", "qualitative"}
    assert all(text in json.dumps(review["result"]) for text in ("343", IMPRESSION))
    assert ADVICE not in json.dumps(review["result"])
    result = review["result"]["criteria"][0]
    if dependency == "valid_size":
        assert result["assessment"] == "met" and len(result["evidence"]) == 1
    else:
        assert result["assessment"] == "not_assessable" and result["evidence"] == []
    assert not review["result"]["mistakes"]
    for surface in (review, *actual["employee_surfaces"].values()):
        assert not any(marker in json.dumps(surface) for marker in (
            UNSUPPORTED, "Move the QR code", FALSE, "_visual_grounding_audit",
        ))
    assert all(actual["employee_surfaces"][key]["status"] == 200 for key in ("workflow", "daily", "monthly"))
    assert actual["checks"]["foreign_read_denied"] and actual["checks"]["foreign_review_denied"]
    assert actual["employee_surfaces"]["foreign_workflow"]["status"] in (403, 404)
