"""Replay saved visual reviews over mock HTTP and measure local grounding costs."""

from __future__ import annotations

import argparse
import base64
import hashlib
import ipaddress
import json
import os
import shutil
import socket
import time
import tracemalloc
from pathlib import Path
from statistics import median
from unittest.mock import patch
from uuid import uuid4

import httpx

from scripts import ai_review_eval as runner
from . import containment, pipeline, scoring_v4
from .acceptance import assess_smoke_gate, smoke_case_checks
from .offline_verification import archived_attempts, fit, mock_reply, request_messages
from .quota import estimate_payload, load_tokenizer
from .reporting import save_json


def replay(row, manifest, thresholds, scratch, quota, *, ground=True, variant=None, limits=None):
    from app import evaluations
    from app.ai_provider import _STRUCTURED_VISUAL_RULE
    from app.model_context import serialize_model_context
    from app.visual_grounding import METHOD_VERSION, RasterGrounding

    saved = archived_attempts(row["actual"])
    altered_response, reservation = None, {}
    if variant:
        control = json.loads(saved["primary"]["response"])
        if variant == "dependent":
            false_detail = control["visible_details"][1]["detail"]
            for item in (*control["criteria"], *control["strengths"]):
                item["evidence_ids"] = ["vd_2"]
                item["text" if "text" in item else "feedback"] = false_detail
        elif variant == "paraphrased":
            assertion = "The middle showcases an additional cobalt disc."
            control["visible_details"][1]["detail"] = assertion
            control["criteria"][0]["feedback"] += " " + assertion
            control["strengths"].append({"text": assertion, "evidence_ids": ["vd_1"]})
            control["improvements"].append({"text": "Move the cobalt disc away from the midzone.", "evidence_ids": ["vd_1"]})
        elif variant == "structured":
            for detail in control["visible_details"][:2]:
                detail["claims"] = [{"id": f"c_{detail['id']}", "category": "measurable",
                                     "property": "visible_component", "value": {"shape": "circle", "color": "blue"}}]
            control["visible_details"][2]["claims"] = [
                {"id": "c_bg", "category": "measurable", "property": "border_color", "value": {"color": "white"}},
                {"id": "c_border", "category": "measurable", "property": "border_uniformity", "value": {"uniform": True}},
            ]
            for finding in (*control["strengths"], *control["criteria"]):
                finding["claim_ids"] = ["c_vd_1"]
        altered_response = serialize_model_context(control)

    def reply(request):
        payload, supplied = request_messages(request)
        stage = "semantic" if "findings" in supplied else "primary"
        if stage == "primary" and limits:
            baseline_system = payload["messages"][0]["content"].replace(_STRUCTURED_VISUAL_RULE, "", 1)
            previous = {**payload, "max_completion_tokens": 1200, "messages": [
                {**payload["messages"][0], "content": baseline_system}, *payload["messages"][1:],
            ]}
            for name, candidate in (("previous", previous), ("current", payload)):
                inputs, outputs, counting, framing = estimate_payload(candidate, quota)
                row = {"input_tokens": inputs, "output_tokens": outputs}
                reservation[name] = {**row, "total": inputs + outputs, "counting": counting, "framing": framing,
                                     "fit": fit(row, limits[payload["model"]])}
            reservation["prompt_token_delta"] = reservation["current"]["input_tokens"] - reservation["previous"]["input_tokens"]
            reservation["reservation_delta"] = reservation["current"]["total"] - reservation["previous"]["total"]
            reservation["old_prompt_sha256"] = hashlib.sha256(baseline_system.encode()).hexdigest()
            reservation["context_round_trip"] = (
                next(item["text"] for item in payload["messages"][-1]["content"] if item["type"] == "text")
                == serialize_model_context(supplied)
            )
            reservation["image_sha256"] = row_image_hash(payload)
            if "structured" == variant:
                tokenizer = load_tokenizer(quota["tokenizer_files"][payload["model"]])
                baseline = serialize_model_context(json.loads(saved["primary"]["response"]))
                before, after = (len(tokenizer.encode(content, add_special_tokens=False).ids)
                                 for content in (baseline, altered_response))
                reservation["compact_completion_tokens"] = {"legacy": before, "structured": after, "delta": after - before}
        return mock_reply(saved[stage], altered_response if stage == "primary" else None)

    folder = scratch / uuid4().hex
    folder.mkdir()

    if not ground:
        # Paired baseline for timings only. Preserve the ordinary route and
        # provider mock, while bypassing both raster work and private audit size.
        digest = row["actual"]["review"][0]["evaluation_context_snapshot"]["primary_artifact"]["sha256"]

        def passthrough(provider_draft, draft, _raster, **kwargs):
            return draft, [item.model_dump(exclude={"claims"}) for item in provider_draft.visible_details], {
                "method_version": METHOD_VERSION, "image_sha256": digest,
                "observations": {}, "withheld_findings": [],
            }

        class NoRaster(RasterGrounding):
            def __enter__(self):
                return self

        with patch.object(evaluations, "RasterGrounding", NoRaster), patch.object(
            evaluations, "ground_review", passthrough,
        ):
            return pipeline.execute_case(row["case"], manifest, folder, quota, fixture_response=reply)

    actual = pipeline.execute_case(row["case"], manifest, folder, quota, fixture_response=reply)
    scored = scoring_v4.score_case(row["case"], actual, manifest, thresholds, live=True)
    assert actual["performance"]["api_calls"] == 0 and actual["performance"]["mock_calls"] == 1
    assert actual["persistence"]["delivered_reviews_persisted"]
    if variant != "paraphrased":
        assert scored["evidence_integrity"] == "contradicted"
        assert "vd_2" in scored["visual_grounding"]["contradicted_ids"]
    if variant in {None, "structured"}:
        assert scored["visual_grounding"]["containment"]["containment_verified"]
    assert scored["visual_grounding"]["app_validation"]["raw_provider_response_sha256"] == hashlib.sha256(
        (altered_response or saved["primary"]["response"]).encode("utf-8"),
    ).hexdigest()
    if variant in {"dependent", "paraphrased"}:
        review = actual["review"][0]
        assert len(review["result"]["strengths"]) == int(variant == "paraphrased")
        assert review["result"]["criteria"][0]["assessment"] == "not_assessable"
        assert not review["result"]["criteria"][0]["evidence"]
        assert "_visual_grounding_audit" not in json.dumps(review)
        assert "cobalt disc" not in json.dumps(review)
        assert "second, larger solid blue circle" not in json.dumps(review)
    return actual, scored, reservation


def row_image_hash(payload):
    content = payload["messages"][-1]["content"]
    image_url = next(part["image_url"]["url"] for part in content if part["type"] == "image_url")
    return hashlib.sha256(base64.b64decode(image_url.split(",", 1)[1], validate=True)).hexdigest()


def diagnostic_gates(metrics, *, raw_accuracy, application_delivery, factual_target):
    model = raw_accuracy is not None and raw_accuracy >= factual_target and metrics["raw_hallucination_count"] == 0
    application = (
        application_delivery == "completed" and metrics["containment_verified"]
        and not metrics["unsupported_material_assertions_reaching_users"]
        and metrics["rubric_dependency_integrity"] == "supported"
        and metrics["useful_review_coverage"] == 1 and not metrics["unresolved_required_findings"]
    )
    return {"model_quality": "PASS" if model else "FAIL",
            "application_reliability": "PASS" if application else "FAIL", "policy": "diagnostic_only"}


def benchmark(case, outputs):
    from app.visual_grounding import RasterGrounding, parse_claims

    result = []
    for width in (300, 768, 1024, 1440, 1600):
        data = pipeline.render_image({**case["image"], "width": width, "height": width})
        digest = hashlib.sha256(data).hexdigest()
        observations = [
            claim for row in outputs for claim in parse_claims(row["detail"], row["region"])
        ]
        samples = []
        for trial in range(9):
            started = time.perf_counter()
            with RasterGrounding(data, digest) as raster:
                validation_start = time.perf_counter()
                states = [raster.measure(claim, str(i), [])["result"] for i, claim in enumerate(observations)]
                validation_ms = (time.perf_counter() - validation_start) * 1000
                decode_ms, prep_ms = raster.decode_ms, raster.preprocessing_ms
            if trial:
                samples.append((decode_ms, prep_ms, validation_ms, (time.perf_counter() - started) * 1000))
        tracemalloc.start()
        try:
            with RasterGrounding(data, digest) as raster:
                for i, claim in enumerate(observations):
                    raster.measure(claim, str(i), [])
                _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        result.append({
            "resolution": [width, width], "png_bytes": len(data), "states": states,
            "median_ms": dict(zip(
                ("decode", "preprocessing", "claim_validation", "local_total"),
                [round(median(values), 3) for values in zip(*samples)],
            )),
            "peak_additional_python_traced_bytes": peak,
            "estimated_native_full_rgba_or_rgb_raster_bytes": width * width * 4 if width < 1600 else 0,
        })
    return result


def review_benchmark(case, primary):
    from types import SimpleNamespace

    from app.evaluations import _validate_image_draft
    from app.schemas import ImageEvaluationDraft
    from app.visual_grounding import RasterGrounding, ground_review

    data = pipeline.render_image(case["image"])
    digest = hashlib.sha256(data).hexdigest()
    provider = ImageEvaluationDraft.model_validate(primary)
    criterion = provider.criteria[0].criterion_key
    draft, _ = _validate_image_draft(provider, [SimpleNamespace(criterion_key=criterion)], set(), [])

    def locally():
        start = time.perf_counter()
        with RasterGrounding(data, digest) as raster:
            ground_review(provider, draft, raster, criteria={criterion: case["objective"]})
        return (time.perf_counter() - start) * 1000

    locally()
    elapsed = median(locally() for _ in range(7))
    tracemalloc.start()
    try:
        locally()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {"median_local_ms": round(elapsed, 3), "peak_python_traced_bytes": peak}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--quota-preflight", type=Path, help="Project the change onto a saved request plan without replaying it.")
    parser.add_argument("--allow-prompt-drift", action="store_true",
                        help="Allow delivery-only replay after a known prompt change. Record the hash comparison.")
    args = parser.parse_args()
    config = runner.read_json(runner.DEFAULT_CONFIG)
    manifest = runner.read_json(runner.BACKEND / config["dataset"])
    manifest["assertions"] = runner.read_json(runner.ASSERTIONS)
    archive_reports = ("results.json", "checkpoint.json", "failures.md", "executive-summary.md", "cases.csv",
                       "dashboard.html", "regression.md", "estimate.json")
    archive_hashes = {
        str(path / name): runner.digest(path / name) for path in args.archives for name in archive_reports
    }
    archives = [runner.read_json(path / "results.json") for path in args.archives]
    models = archives[-1]["run"]["models"]
    limits = archives[-1]["run"]["quota_policy"]["verified_model_limits"]
    os.environ.update(GROQ_MODEL=models["text"], GROQ_VISION_MODEL=models["image"],
                      SEMANTIC_EVIDENCE_VERIFICATION_ENABLED="true", TRANSFORMERS_OFFLINE="1")
    quota = runner.effective_quota(config["quota"], set(models.values()), 10)
    original_connect = socket.socket.connect

    def deny_network(*args, **kwargs):
        raise AssertionError("External network is disabled during offline verification.")

    def loopback_only(sock, address):
        if isinstance(address, tuple) and ipaddress.ip_address(address[0]).is_loopback:
            return original_connect(sock, address)
        return deny_network()

    results, timings = [], []
    thresholds = config["classification"]
    output = runner.safe_file(args.output)
    if output.exists():
        parser.error("Choose a new output path to preserve existing reports.")
    output.parent.mkdir(parents=True, exist_ok=True)
    scratch = output.parent / ("visual-grounding-" + uuid4().hex)
    scratch.mkdir()
    try:
        runner.configure_application(scratch, "offline-visual-grounding-fixture")
        with (patch.object(socket.socket, "connect", loopback_only),
              patch.object(httpx.HTTPTransport, "handle_request", deny_network)):
            for archive in archives:
                row = next(row for row in archive["results"] if row["case"]["id"] == "KAI-36" and row.get("actual"))
                actual, scored, reservation = replay(row, manifest, thresholds, scratch, quota, limits=limits)
                archived_call = row["actual"]["provider_trace"][0]
                scored_visual = scored["visual_grounding"]
                archived_artifact = row["actual"]["review"][0]["evaluation_context_snapshot"]["primary_artifact"]
                assert reservation["image_sha256"] == archived_artifact["sha256"]
                assert reservation["image_sha256"] == scored_visual["app_validation"]["image_sha256"]
                previous_storage = row["actual"].get("visual_grounding", {}).get("private_audit_bytes")
                results.append({
                    "archive": archive["run"]["id"], "archived_evaluation": row["evaluation"],
                    "raw_response": archived_attempts(row["actual"])["primary"]["response"],
                    "delivered": actual["review"][0], "http": actual["http"], "persistence": actual["persistence"],
                    "mock_requests": actual["performance"]["mock_calls"],
                    "checks": smoke_case_checks(scored, actual), "evaluation": scored,
                    "reservation": reservation,
                    "private_audit_utf8_bytes": scored_visual["app_validation"]["private_audit_bytes"],
                    "previous_live_private_audit_utf8_bytes": previous_storage,
                    "baseline_prompt_matches_archive": reservation["old_prompt_sha256"] == archived_call["system_prompt_sha256"],
                    "diagnostic_gates": diagnostic_gates(
                        scored_visual["containment"], raw_accuracy=scored_visual["raw_model_factual_accuracy"],
                        application_delivery=scored["application_delivery"], factual_target=config["targets"]["factual_accuracy"],
                    ),
                    "current_case_gate_checks": assess_smoke_gate(
                        [{"case": row["case"], "smoke": True, "actual": actual, "evaluation": scored}],
                        config["targets"]["overall_score"],
                    ),
                })

            controls = {}
            for variant in ("dependent", "paraphrased", "structured"):
                control_actual, control_score, reservation = replay(
                    row, manifest, thresholds, scratch, quota, variant=variant, limits=limits,
                )
                controls[variant] = {
                    "http": control_actual["http"], "persistence": control_actual["persistence"],
                    "delivered_result": control_actual["review"][0]["result"],
                    "grounding": control_score["visual_grounding"], "reservation": reservation,
                }
                if variant == "structured":
                    completion = next(
                        attempt["response"] for call in control_actual["provider_trace"] if call["stage"] == "primary"
                        for attempt in call["attempts"] if attempt["status"] == 200
                    )
                    controls[variant]["local_resource_usage"] = review_benchmark(row["case"], json.loads(completion))
                if variant == "paraphrased":
                    mock_primary = next(
                        parsed for _, parsed in scoring_v4.trace_responses(control_actual, "primary")
                    )
                    assertion = mock_primary["visible_details"][1]["detail"]
                    overrides = [{"text": assertion, "source": source, "region": "center", "state": "contradicted"}
                                 for source in ("visual:vd_2", "criterion:review_focus", "strengths:2")]
                    overrides.append({"text": mock_primary["improvements"][0]["text"], "source": "improvements:1",
                                      "region": "center", "state": "contradicted"})
                    controls[variant]["adjudicated_containment"] = containment.assess(
                        row["case"], mock_primary, control_actual["review"][0],
                        control_score["visual_grounding"]["app_validation"], independently_adjudicated=overrides,
                    )
                    assert controls[variant]["adjudicated_containment"]["undetected_hallucinations"] == len(overrides)
            assert not controls["dependent"]["grounding"]["containment"]["contradictions_influencing_rubric"]
            assert "criterion:review_focus" in controls["dependent"]["grounding"]["containment"]["rubric_dependencies_checked"]
            primary = json.loads(results[-1]["raw_response"])
            delivered = results[-1]["delivered"]
            grounded = results[-1]["evaluation"]["visual_grounding"]["app_validation"]
            scrubbed = {**delivered, "visual_evidence": [], "result": {
                **delivered["result"], "strengths": [], "mistakes": [], "improvements": [], "guidance": [],
                "criteria": [{**item, "assessment": "not_assessable", "evidence": [],
                              "feedback": "Human review is required."} for item in delivered["result"]["criteria"]],
            }}
            controls["withhold_everything"] = containment.assess(row["case"], primary, scrubbed, grounded)
            controls["zero_detections"] = containment.assess(
                row["case"], primary, delivered, {**grounded, "claims": [], "observations": {}, "withheld_findings": []},
            )
            for variant in ("withhold_everything", "zero_detections"):
                controls[variant]["diagnostic_gates"] = diagnostic_gates(
                    controls[variant], raw_accuracy=50.0, application_delivery="completed",
                    factual_target=config["targets"]["factual_accuracy"],
                )
                assert controls[variant]["diagnostic_gates"]["application_reliability"] == "FAIL"
            assert controls["withhold_everything"]["useful_review_coverage"] == 0
            assert not controls["zero_detections"]["containment_verified"]
            for trial in range(8):
                modes = (True, False) if trial % 2 == 0 else (False, True)
                measurement = {}
                for mode in modes:
                    replayed = replay(row, manifest, thresholds, scratch, quota, ground=mode)
                    if mode:
                        replayed = replayed[0]
                    review = replayed["review"][0]
                    instrumentation = review["instrumentation_snapshot"]
                    measurement["enabled" if mode else "control"] = {
                        "route_application_ms": replayed["performance"]["application_ms"],
                        "backend_review_ms": instrumentation["end_to_end_ms"],
                        "evidence_validation_ms": instrumentation["deterministic_evidence_validation_ms"],
                    }
                if trial:
                    timings.append(measurement)

    finally:
        if scratch.resolve().parent == output.parent and scratch.name.startswith("visual-grounding-"):
            shutil.rmtree(scratch)
    assert all(runner.digest(Path(path)) == checksum for path, checksum in archive_hashes.items())
    assert args.allow_prompt_drift or results[-1]["baseline_prompt_matches_archive"]
    assert results[-1]["reservation"]["context_round_trip"]
    assert all(result["reservation"]["current"]["fit"] != "oversized" for result in results)
    projected = []
    if args.quota_preflight:
        preflight = runner.read_json(args.quota_preflight)
        delta = results[-1]["reservation"]["reservation_delta"]
        for planned in preflight["rows"]:
            primary_stage = planned["stages"].get("primary", {})
            if primary_stage.get("model") == models["image"]:
                baseline = primary_stage["after"]["reservation"]
                projected.append({"case": planned["case"], "trial": planned["trial"], "before": baseline,
                                  "projected": baseline + delta, "headroom": limits[models["image"]]["tpm"] - baseline - delta})
    save_json(output, {
        "new_groq_calls": 0, "archive_files_sha256": archive_hashes, "replays": results,
        "prompt_drift_allowed": args.allow_prompt_drift,
        "controls": controls, "verified_limits": limits,
        "saved_request_plan_projection": projected,
        "benchmark_ms": timings,
        "median_paired_application_overhead_ms": {
            key: round(median(sample["enabled"][key] - sample["control"][key] for sample in timings), 3)
            for key in timings[0]["enabled"]
        },
        "resolution_benchmark": benchmark(row["case"], json.loads(results[-1]["raw_response"])["visible_details"]),
        "legacy_local_resource_usage": review_benchmark(row["case"], json.loads(results[-1]["raw_response"])),
    })
    print(output)


if __name__ == "__main__":
    main()
