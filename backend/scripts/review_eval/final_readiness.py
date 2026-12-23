"""Prepare wire requests and replay saved completions with the network disabled."""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import shutil
import socket
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx

from scripts import ai_review_eval as runner

from . import pipeline, scoring_v4
from .acceptance import assess_smoke_gate, smoke_case_checks
from .offline_verification import fit, request_messages
from .quota import estimate_payload, read_eligibility
from .reporting import result_key, save_json


@contextmanager
def _workspace_scratch(parent: Path):
    parent = parent.resolve()
    scratch = parent / f"readiness-scratch-{uuid4().hex}"
    scratch.mkdir()
    try:
        yield scratch
    finally:
        if scratch.resolve().parent == parent and scratch.name.startswith("readiness-scratch-"):
            shutil.rmtree(scratch)


def _successful_completions(actual: dict) -> dict:
    return {
        call["stage"]: attempt
        for call in actual.get("provider_trace", [])
        for attempt in call.get("attempts", [])
        if attempt["status"] == 200 and isinstance(attempt.get("response"), str)
    }


def _reservation(payload, quota, limits):
    from app.model_context import serialize_model_context

    inputs, outputs, method, framing = estimate_payload(payload, quota)
    model = payload["model"]
    content = payload["messages"][-1]["content"]
    if isinstance(content, list):
        content = next(part["text"] for part in content if part["type"] == "text")
    assert content == serialize_model_context(json.loads(content))
    return {
        "model": model, "input_tokens": inputs, "output_tokens": outputs,
        "total_tokens": inputs + outputs, "fit": fit({"input_tokens": inputs, "output_tokens": outputs}, limits[model]),
        "tpm_headroom": limits[model]["tpm"] - inputs - outputs,
        "token_counting_method": method, "framing_tokens": framing,
        "system_prompt_sha256": hashlib.sha256(payload["messages"][0]["content"].encode()).hexdigest(),
        "context_sha256": hashlib.sha256(content.encode()).hexdigest(),
        "context_characters": len(content), "compact_round_trip": True,
    }


def _semantic_size(model, snapshot, quota, limits, current_refs):
    from app import ai_provider

    captured = {}

    def receive(request):
        payload, context = request_messages(request)
        assert context == snapshot
        captured.update(_reservation(payload, quota, limits))
        raise ai_provider.ProviderError("Offline semantic wire capture completed")

    references = {item["id"]: item for item in current_refs}
    for reference in snapshot["references"]:
        available = references.get(reference["id"])
        if not available or available["version"] != reference["version"]:
            return {"status": "historical_scope_differs_from_current_retrieval"}
        chunks = {(chunk["chunk_id"], chunk["text"]) for chunk in available["chunks"]}
        if any((item["chunk_id"], item["text"]) not in chunks for item in reference["chunks"]):
            return {"status": "historical_chunk_differs_from_current_retrieval"}
    with patch.object(ai_provider, "httpx", SimpleNamespace(
        Client=lambda **kwargs: httpx.Client(transport=httpx.MockTransport(receive), **kwargs),
        HTTPError=httpx.HTTPError,
    )):
        try:
            ai_provider._request_semantic_verification(
                api_key="offline-wire-capture", model=model, timeout_seconds=5,
                findings=snapshot["findings"], references=snapshot["references"],
            )
        except ai_provider.SemanticContextLimit:
            return {"status": "provider_context_guard"}
        except ai_provider.ProviderError:
            if not captured:
                raise
    return {"status": "measured_archived_offline_scenario", **captured}


def _capture_plan(rows, prior_outputs, manifest, scratch, quota, limits, models):
    from app.ai_provider import ProviderError

    for row in rows:
        primary = {}

        def capture(request):
            payload, context = request_messages(request)
            assert "findings" not in context
            primary.update(_reservation(payload, quota, limits))
            role = context["professional_role_context"]
            budget = (role.get("evaluation_context") or {}).get("context_budget", {})
            primary.update(
                rubric_criteria=[item["key"] for item in context["criteria"]],
                supplied_reference_ids=[item["id"] for item in context["references"]],
                context_budget=budget,
                exact_submission=(
                    context.get("submission_text") == row["case"]["submission"]
                    if row["case"]["work_type"] == "text" else None
                ),
            )
            raise ProviderError("Offline primary wire capture completed")

        folder = scratch / uuid4().hex
        folder.mkdir()
        actual = pipeline.execute_case(row["case"], manifest, folder, quota, fixture_response=capture)
        assert primary and actual["performance"]["api_calls"] == 0
        assert not actual["persistence"]["stored_evaluations"] and not actual.get("review")
        assert primary["exact_submission"] is not False
        prior = prior_outputs[result_key(row)]
        reviews = (prior.get("actual") or {}).get("review") or []
        snapshot = (reviews[0].get("evaluation_context_snapshot") or {}).get("semantic_verification_snapshot") if reviews else None
        stored_context = (prior.get("actual") or {}).get("text_grounding", {}).get("semantic_input")
        historical_input = (snapshot or {}).get("input") or {}
        if stored_context is None and "references" in historical_input:
            stored_context = historical_input
        if stored_context:
            semantic = _semantic_size(
                models[row["case"]["work_type"]], stored_context, quota, limits, actual["retrieved_references"],
            )
        else:
            semantic = {"status": "no_request_in_archived_offline_scenario", "snapshot_status": (snapshot or {}).get("status"),
                        "snapshot_reason": (snapshot or {}).get("reason"),
                        "currently_retrieved_reference_count": len(actual["retrieved_references"])}
        yield {
            "case": row["case"]["id"], "trial": row["trial"], "variant": row["case"].get("variant", "original"),
            "category": row["case"]["category"], "modality": row["case"]["work_type"], "smoke": row["smoke"],
            "primary": primary, "semantic": semantic, "preparation_checks": actual["checks"],
            "reviews_executed": 0,
        }


def _employee_endpoints(drive):
    def collect(client, case, setup, manifest, actual):
        drive(client, case, setup, manifest, actual)
        if not actual.get("submission"):
            return
        ident = actual["submission"]["id"]
        owner, other = setup["headers"][1], setup["headers"][2]
        today = datetime.now(timezone.utc).date()
        routes = {
            "workflow": (f"/api/submissions/{ident}/workflow", owner),
            "foreign_workflow": (f"/api/submissions/{ident}/workflow", other),
            "daily": (f"/api/reports/daily?date={today.isoformat()}", owner),
            "monthly": (f"/api/reports/monthly?month={today:%Y-%m}", owner),
        }
        views = {}
        for key, (url, headers) in routes.items():
            response = client.get(url, headers=headers)
            views[key] = {"status": response.status_code, "body": response.json() if response.is_success else None}
        actual["employee_surfaces"] = views
    return collect


def replay_saved(row, manifest, scratch, quota):
    from app.ai_provider import ProviderError

    attempts = _successful_completions(row["actual"])
    missing = []

    def completed(request):
        _, context = request_messages(request)
        stage = "semantic" if "findings" in context else "primary"
        if stage not in attempts:
            missing.append(stage)
            raise ProviderError("No completion for this stage in the saved response")
        attempt = attempts[stage]
        payload = {"choices": [{"message": {"content": attempt["response"]},
                                "finish_reason": attempt["finish_reason"]}]}
        if attempt.get("usage"):
            payload["usage"] = {"prompt_tokens": attempt["usage"]["input_tokens"],
                                "completion_tokens": attempt["usage"]["output_tokens"]}
        return httpx.Response(attempt["status"], json=payload)

    folder = scratch / uuid4().hex
    folder.mkdir()
    with patch.object(pipeline, "drive_endpoints", _employee_endpoints(pipeline.drive_endpoints)):
        actual = pipeline.execute_case(row["case"], manifest, folder, quota, fixture_response=completed)
    assert actual["performance"]["api_calls"] == 0
    views = actual.get("employee_surfaces", {})
    review = next(iter(actual.get("review") or []), None)
    if review:
        workflow = views["workflow"]["body"]
        readback = next(entry for entry in workflow["evaluations"] if entry["id"] == review["id"])
        actual["checks"]["workflow_matches_review"] = (
            readback["result"] == review["result"] and readback["visual_evidence"] == review["visual_evidence"]
        )
        employee_payload = json.dumps([review, views])
        actual["checks"]["private_audit_absent"] = all(
            key not in employee_payload for key in ("_visual_grounding_audit", "_text_grounding_audit")
        )
        actual["checks"]["report_routes_complete"] = all(views[key]["status"] == 200 for key in ("daily", "monthly"))
    if views:
        actual["checks"]["foreign_workflow_denied"] = views["foreign_workflow"]["status"] in {403, 404}
    return actual, missing


def run(args):
    config = runner.read_json(runner.DEFAULT_CONFIG)
    manifest = runner.read_json(runner.BACKEND / config["dataset"])
    manifest["assertions"] = runner.read_json(runner.ASSERTIONS)
    plan = runner.read_json(args.plan)
    source = runner.read_json(args.semantic_scenarios)
    rows, models = plan["results"], plan["run"]["models"]
    limits = plan["run"]["quota_policy"]["verified_model_limits"]
    assert len(rows) == 75 and set(models.values()) == limits.keys()
    attested, attestation_status = read_eligibility(args.eligibility, set(models.values()))
    assert not attested or attested == limits
    quota = runner.effective_quota(config["quota"], set(models.values()), 10)
    archives = sorted(args.archive_root.glob("*/results.json"))
    paths = {args.plan, args.semantic_scenarios, *archives}
    checksums = {str(path): runner.digest(path) for path in paths}
    prior_outputs = {result_key(row): row for row in source["results"]}
    assert {result_key(row) for row in rows} == prior_outputs.keys()
    assert all(prior_outputs[result_key(row)]["case"] == row["case"] for row in rows)

    original_connect = socket.socket.connect

    def deny_network(*args, **kwargs):
        raise AssertionError("Outbound network is disabled during readiness checks.")

    def connect(sock, address):
        if isinstance(address, tuple) and ipaddress.ip_address(address[0]).is_loopback:
            return original_connect(sock, address)
        return deny_network()

    os.environ.update(GROQ_MODEL=models["text"], GROQ_VISION_MODEL=models["image"],
                      SEMANTIC_EVIDENCE_VERIFICATION_ENABLED="true", TRANSFORMERS_OFFLINE="1")
    with _workspace_scratch(args.output) as scratch:
        runner.configure_application(scratch, "offline-readiness")
        with patch.object(socket.socket, "connect", connect), patch.object(
            httpx.HTTPTransport, "handle_request", deny_network,
        ):
            preflight = list(_capture_plan(rows, prior_outputs, manifest, scratch, quota, limits, models))
            save_json(args.output / "preflight.json", {
                "groq_calls": 0, "review_executions": 0, "verified_limits": limits,
                "limit_provenance": plan["run"]["id"], "local_attestation_accepted": bool(attested),
                "attestation_status": attestation_status, "aggregate_options": {
                    key: quota[key] for key in ("max_calls_per_window", "max_tokens_per_window", "safety_buffer_percent")
                },
                "baseline_semantic_scenario_run": source["run"]["id"], "rows": preflight,
            })
            print(f"Captured {len(preflight)} primary envelopes; no primary completions supplied.", flush=True)
            replays = []
            for path in archives:
                saved = runner.read_json(path)
                for row in saved["results"]:
                    if not row["smoke"] or "primary" not in _successful_completions(row.get("actual") or {}):
                        continue
                    actual, missing = replay_saved(row, manifest, scratch, quota)
                    originating_live = bool(row["actual"]["performance"]["api_calls"])
                    evaluation = scoring_v4.score_case(row["case"], actual, manifest, config["classification"],
                                                       live=originating_live)
                    replays.append({
                        "archive": saved["run"]["id"], "case": row["case"], "smoke": row["smoke"],
                        "source": "live_archive" if originating_live else "mock_archive", "actual": actual,
                        "missing_completion_stages": missing, "evaluation": evaluation,
                        "strict_checks": smoke_case_checks(evaluation, actual) if originating_live else None,
                        "archived_application_http": row["actual"]["http"],
                    })
    assert all(runner.digest(Path(path)) == checksum for path, checksum in checksums.items())
    latest = [row for row in replays if row["archive"] == plan["run"]["id"]]
    save_json(args.output / "smoke-replay.json", {
        "groq_calls": 0, "archive_sha256": checksums, "source_counts": Counter(row["source"] for row in replays),
        "replays": replays, "unchanged_strict_gate": assess_smoke_gate(latest, config["targets"]["overall_score"]),
    })
    print(f"Replayed {len(replays)} archived smoke responses. Zero Groq calls.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--semantic-scenarios", type=Path, required=True)
    parser.add_argument("--archive-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--eligibility", type=Path)
    arguments = parser.parse_args()
    for key, value in vars(arguments).items():
        if value is not None:
            setattr(arguments, key, runner.safe_file(value))
    arguments.output.mkdir(exist_ok=True)
    if any(arguments.output.iterdir()):
        parser.error("Use an empty output directory.")
    run(arguments)
