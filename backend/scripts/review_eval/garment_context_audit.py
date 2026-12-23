"""Capture synthetic formal-review requests and replay their offline transport fixtures."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import shutil
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx

from scripts import ai_review_eval as runner


@contextmanager
def disposable_directory(parent: Path):
    directory = parent / f"context-audit-{uuid4().hex}"
    directory.mkdir()
    try:
        yield directory
    finally:
        if directory.resolve().parent == parent.resolve():
            shutil.rmtree(directory)


def capture(output: Path, suite: str) -> None:
    from . import garment, garment_score, pipeline, scoring_v4

    config_path = runner.BACKEND / (
        "evaluation/garment_validation_v1/manifests/runner-config.json"
        if suite != "previous" else "evaluation/ai_review_config.json"
    )
    config = runner.read_json(config_path)
    is_garment = suite != "previous"
    args = SimpleNamespace(mode="full" if is_garment else "smoke", offline=True, use_app_dotenv=False)
    runner_output = runner.safe_file(output)
    if runner_output.exists():
        raise ValueError("Capture output must be a new file.")
    runner_output.parent.mkdir(parents=True, exist_ok=True)
    with disposable_directory(runner_output.parent) as scratch:
        runner.configure_application(scratch, "offline-fixture-token")
        # Match the historical reservation artifacts without reading application dotenv.
        os.environ.update(GROQ_MODEL="openai/gpt-oss-120b", GROQ_VISION_MODEL="qwen/qwen3.8-27b",
                          SEMANTIC_EVIDENCE_VERIFICATION_ENABLED="true")
        manifest = runner.load_manifest(runner.BACKEND / config["dataset"], config, args)
        plan = runner.build_plan(args, manifest, None)
        if suite == "visual-probe":
            plan = [row for row in plan if row["case"]["work_type"] == "image"]
        if suite == "knowledge-probe":
            controlled = {row["case"]["id"] for row in plan if row["case"].get("variant") == "limited"}
            plan = [row for row in plan if row["case"]["id"] in controlled and row["trial"] == 1
                    and row["case"].get("variant", "original") in {"original", "limited", "absent"}]
        if not is_garment:
            from .reporting import result_key

            context_args = SimpleNamespace(mode="context", offline=True)
            plan_by_key = {result_key(row): row for row in plan}
            for row in runner.build_plan(context_args, manifest, None):
                case = row["case"]
                if case.get("variant") in {None, "no-history", "history"}:
                    plan_by_key[result_key(row)] = row
            plan = list(plan_by_key.values())
        models = runner.models_from_process()
        quota = runner.effective_quota(config["quota"], set(models.values()))
        if len(quota["tokenizer_files"]) != len(set(models.values())):
            raise ValueError("Install both of the original model tokenizer JSON files before capturing.")

        results = []
        for index, row in enumerate(plan):
            requests = []

            def fixture(request):
                payload = json.loads(request.content)
                for message in payload["messages"]:
                    if isinstance(message["content"], list):
                        for item in message["content"]:
                            if item["type"] == "image_url":
                                data = item["image_url"].pop("url").split(",", 1)[1]
                                item["image_url"]["sha256"] = hashlib.sha256(base64.b64decode(data)).hexdigest()
                response = (
                    visual_verifier_probe(json.loads(payload["messages"][-1]["content"][0]["text"]), case)
                    if suite == "visual-probe" and isinstance(payload["messages"][-1]["content"], list)
                    else knowledge_delivery_probe(json.loads(payload["messages"][-1]["content"]), request)
                    if suite == "knowledge-probe"
                    else pipeline.offline_response(request)
                )
                requests.append({"payload": payload, "fixture": json.loads(response.json()["choices"][0]["message"]["content"])})
                return response

            def drive(client, case, setup, manifest, actual):
                pipeline.drive_endpoints(client, case, setup, manifest, actual)
                if not actual.get("review"):
                    return
                submission_id = actual["submission"]["id"]
                history = client.get(f"/api/submissions/{submission_id}/workflow", headers=setup["headers"][1])
                actual["http"]["history"] = history.status_code
                actual["checks"]["history_matches_review"] = (
                    history.is_success and history.json().get("evaluations") == actual["review"]
                )

            case = row["case"]
            case_path = scratch / str(index)
            case_path.mkdir()
            actual = pipeline.execute_case(case, manifest, case_path, quota, fixture_response=fixture, drive=drive,
                                           seed=garment.seed_case if is_garment else pipeline.seed_case)
            scorer = garment_score.score_case if is_garment else scoring_v4.score_case
            score = scorer(case, actual, manifest, config["classification"], live=False)
            results.append({"case": case["id"], "trial": row["trial"], "variant": case.get("variant", "original"),
                            "requests": requests, "actual": actual, "score": score})
        runner.save_json(runner_output, {"suite": suite, "models": models, "quota": quota, "results": results})


def visual_verifier_probe(context: dict, case: dict) -> httpx.Response:
    """Supply one measurable image observation plus a reference-sensitive finding."""
    width, height = (case["image"][key] for key in ("width", "height"))
    detail = f"The image measures {width} x {height} pixels."
    finding = {"text": detail, "evidence_ids": ["size"], "claim_ids": ["dimensions"]}
    response = {
        "visible_details": [{"id": "size", "region": "whole_image", "detail": detail, "claims": [
            {"id": "dimensions", "category": "measurable", "property": "dimensions", "value": {"width": width, "height": height}},
        ]}],
        "strengths": [finding], "mistakes": [],
        "improvements": [] if (width, height) == (480, 480) else [{**finding, "text": "Add an image that measures 480 x 480 pixels."}],
        "reference_ids": [ref["id"] for ref in context["references"]],
        "criteria": [
            {"criterion_key": row["key"], "assessment": "met" if (width, height) == (480, 480) else "needs_work",
             "feedback": detail,
             "evidence_ids": finding["evidence_ids"], "claim_ids": finding["claim_ids"]}
            if row["key"] in {"canvas_dimensions", "reference_grounding"} else {
                "criterion_key": row["key"], "assessment": "not_assessable",
                "feedback": "This image cannot verify this criterion.", "evidence_ids": [],
            } for row in context["criteria"]
        ],
    }
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(response)}, "finish_reason": "stop"}]})


def knowledge_delivery_probe(context: dict, request: httpx.Request) -> httpx.Response:
    """Replay explicit rubric credit, including an attempted unsupported fabric endorsement."""
    from .pipeline import offline_response

    response = offline_response(request).json()
    message = response["choices"][0]["message"]
    body = json.loads(message["content"])
    if "findings" not in context:
        fields = {
            key: next(line for line in context["submission_text"].splitlines() if line.startswith(f"- **{key}**"))
            for key in ("Colour", "Fabric", "Care")
        }
        for criterion in body["criteria"]:
            key = criterion["criterion_key"]
            if key == "factual_accuracy":
                criterion.update(assessment="met", feedback="The fabric matches the approved specification.",
                                 evidence=[fields["Fabric"]])
            elif key == "brand_compliance":
                criterion.update(assessment="met", feedback="The text uses short and direct descriptions.",
                                 evidence=[fields["Colour"]])
            elif key == "mandatory_information":
                criterion.update(assessment="met", feedback="The listing includes colour, fabric and care.",
                                 evidence=list(fields.values()))
    else:
        by_id = {item["finding_id"]: item for item in context["findings"]}
        requested = {
            "criterion:factual_accuracy": ["- Fabric "],
            "criterion:brand_compliance": ["Use short sentences"],
            "criterion:mandatory_information": ["Every catalog listing needs garment name"],
        }
        for result in body["results"]:
            finding = by_id[result["finding_id"]]
            markers = requested.get(finding["finding_id"])
            if not markers:
                continue
            for ref in context["references"]:
                if ref["id"] not in finding["reference_ids"]:
                    continue
                allowed_chunks = finding.get("allowed_chunks", {}).get(str(ref["id"]))
                for chunk in ref["chunks"]:
                    if allowed_chunks is not None and chunk["chunk_id"] not in allowed_chunks:
                        continue
                    excerpt = next((line for line in chunk["text"].splitlines()
                                    if any(marker in line for marker in markers)), None)
                    if excerpt:
                        result.update(status="supported", citations=[{
                            "reference_id": ref["id"], "version": ref["version"],
                            "chunk_id": chunk["chunk_id"], "quote": excerpt,
                        }])
                        break
                else:
                    continue
                break
            else:
                result.update(status="inconclusive", citations=[])
    message["content"] = json.dumps(body)
    return httpx.Response(200, json=response)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("garment", "previous", "visual-probe", "knowledge-probe"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    capture(args.output, args.suite)
