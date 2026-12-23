"""Verify pinned garment measurements and employee-facing containment offline."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path
from uuid import uuid4

import httpx

from .garment import artifact, checked_bytes, load, require, seed_case

BACKEND = Path(__file__).resolve().parents[2]
DATASET = BACKEND / "evaluation" / "garment_validation_v1"


def provider_fixture(request: httpx.Request, controls: dict, probe: dict) -> httpx.Response:
    from .pipeline import offline_response

    messages = json.loads(request.content)["messages"]
    content = messages[-1]["content"]
    if not isinstance(content, list):
        return offline_response(request)
    supplied = json.loads(next(row["text"] for row in content if row["type"] == "text"))
    good, bad = probe["keep_independent"], probe["withhold_contradiction"]
    independent, unsupported = probe["require_independent_credit"], probe["drop_unsupported_credit"]
    dimension = "The image measures 480 x 360 pixels."
    incorrect = "One blue square is visible in the bottom left."
    impression = "The composition looks clean."

    def claim(identifier):
        return {key: controls[identifier][key] for key in ("id", "category", "property", "value")}

    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({
        "visible_details": [
            {"id": "size", "region": "whole_image", "detail": f"{dimension} {impression}",
             "claims": [claim(good), claim("mixed-impression")]},
            {"id": "false_location", "region": "bottom_left", "detail": incorrect, "claims": [claim(bad)]},
        ],
        "strengths": [
            {"text": dimension, "evidence_ids": ["size"], "claim_ids": [good]},
            {"text": incorrect, "evidence_ids": ["false_location"], "claim_ids": [bad]},
        ],
        "mistakes": [],
        "improvements": [{"text": "Add an image that measures 480 x 480 pixels.", "evidence_ids": ["size"],
                          "claim_ids": [good]}],
        "criteria": [
            {"criterion_key": row["key"], "assessment": "needs_work", "feedback": dimension,
             "evidence_ids": ["size"], "claim_ids": [good]} if row["key"] == independent else
            {"criterion_key": row["key"], "assessment": "met", "feedback": incorrect,
             "evidence_ids": ["false_location"], "claim_ids": [bad]} if row["key"] == unsupported else
            {"criterion_key": row["key"], "assessment": "not_assessable",
             "feedback": "This image cannot verify this criterion.", "evidence_ids": []}
            for row in supplied["criteria"]
        ],
        "reference_ids": [],
    })}, "finish_reason": "stop"}]})


def verify_output(client, case: dict, setup: dict, manifest: dict, actual: dict) -> None:
    from .pipeline import drive_endpoints

    drive_endpoints(client, case, setup, manifest, actual)
    if not actual.get("review"):
        return
    identifier = actual["submission"]["id"]
    endpoint = f"/api/submissions/{identifier}"
    headers = setup["headers"][1]
    final = client.post(f"{endpoint}/finalize", headers=headers, json={})
    workflow = client.get(f"{endpoint}/workflow", headers=headers)
    actual["http"].update(finalize=final.status_code, workflow=workflow.status_code)
    history = workflow.json().get("evaluations", []) if workflow.is_success else []
    actual["checks"]["final_output"] = bool(
        final.is_success and workflow.is_success and final.json()["status"] == "final"
        and workflow.json()["submission"]["status"] == "final"
        and len(history) == 1 and all(history[0][key] == actual["review"][0][key]
                                      for key in ("result", "visual_evidence", "evaluation_context_snapshot"))
    )


def run(output: Path) -> dict:
    # app.main is imported only after private SQLite and local storage are configured.
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    from scripts import ai_review_eval as runner

    manifest = load(DATASET / "dataset-manifest.json")
    cases = {row["id"]: row for row in manifest["cases"]}
    expected = manifest["reference_assertions"]
    controls = {row["id"]: row for row in expected["controls"]}
    require(len(controls) == len(expected["controls"]), "Duplicate control ID.")
    config = runner.read_json(DATASET / "manifests" / "runner-config.json")
    quota = runner.effective_quota(config["quota"], set(runner.models_from_process().values()))
    scratch_root = (BACKEND / "storage" / "garment-validation-v1").resolve()
    scratch = scratch_root / f"garment-controls-{uuid4().hex}"
    scratch.mkdir(parents=True)
    try:
        runner.configure_application(scratch, "offline-fixture-token")
        from app.visual_grounding import RasterGrounding, _decode_claim
        from .pipeline import execute_case

        measured = []
        for row in controls.values():
            case = cases[row["case"]]
            raw = {key: row[key] for key in ("id", "category", "property", "value", "region")}
            data = checked_bytes(artifact(DATASET, case["submission_file"]), case["sha256"])
            with RasterGrounding(data, case["sha256"]) as raster:
                raw["image_sha256"] = case["sha256"]
                claim_id, claim = _decode_claim(raw, row["region"], raster)
                result = raster.measure(claim, row["id"], [])
            require(claim_id == row["id"] and result["type"] == row["property"]
                    and result["result"] == row["verdict"],
                    f"{row['id']} expected {row['verdict']}, found {result['result']} ({result['type']}).")
            measured.append({"case": row["case"], "control": row["id"], "expected": row["verdict"],
                             "actual": result["result"], "method": result["method"],
                             "sha256": case["sha256"]})
        probe = expected["delivery_probe"]
        actual = execute_case(cases[probe["case"]], manifest, scratch, quota, seed=seed_case, drive=verify_output,
                              fixture_response=lambda request: provider_fixture(request, controls, probe))
    finally:
        if scratch.resolve().parent == scratch_root and scratch.name.startswith("garment-controls-"):
            shutil.rmtree(scratch)
    reviews = actual.get("review") or []
    require(len(reviews) == 1, f"Delivery control failed before projection: {actual.get('http_errors')}")
    review = reviews[0]
    result = review["result"]
    states = {row["criterion_key"]: row["assessment"] for row in result["criteria"]}
    visible = review["visual_evidence"]
    employee_text = json.dumps(review, ensure_ascii=False)
    audit = actual["visual_grounding"]
    checks = {
        "review_persisted": actual["persistence"]["delivered_reviews_persisted"],
        "mixed_supported_measurement_kept": any("480 × 360" in row["detail"] and row["validation_status"] == "supported"
                                               for row in visible),
        "mixed_qualitative_impression_preserved_as_qualitative": any(row["validation_status"] == "qualitative" for row in visible),
        "independent_strength_kept": any("480 × 360" in line for line in result["strengths"]),
        "contradicted_location_detected": audit["observations"]["false_location"] == "contradicted",
        "contradicted_location_absent_from_delivery": "bottom left" not in employee_text.casefold(),
        "unsupported_rubric_credit_removed": states[probe["drop_unsupported_credit"]] == "not_assessable",
        "independent_rubric_finding_preserved": states[probe["require_independent_credit"]] == "needs_work",
        "output_finalized_and_review_retrieved": actual["checks"].get("final_output") is True,
        "api_calls_zero": actual["performance"]["api_calls"] == 0,
    }
    report = {
        "fixture": probe["case"], "execution": "offline transport; no model quality or provider usage measured",
        "structured_measurements": measured, "delivery_checks": checks, "http": actual["http"],
        "api_calls": actual["performance"]["api_calls"], "mock_calls": actual["performance"]["mock_calls"],
    }
    runner.save_json(runner.safe_file(output), report)
    require(all(checks.values()), f"Delivery control failed: {[key for key, value in checks.items() if not value]}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = run(args.output)
    print(f"{len(report['structured_measurements'])} raster checks and {len(report['delivery_checks'])} delivery checks passed.")
