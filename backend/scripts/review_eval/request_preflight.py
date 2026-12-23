"""Measure versioned formal-review payloads and replay saved smoke completions offline."""

from __future__ import annotations

import argparse
import base64
import hashlib
import ipaddress
import json
import os
import socket
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx

from app.model_context import SERIALIZATION_VERSION
from scripts import ai_review_eval as runner
from . import pipeline, scoring_v4
from .acceptance import assess_smoke_gate
from .offline_verification import archived_attempts, fit, mock_reply, request_messages
from .quota import estimate_payload
from .reporting import result_key, save_json


def measure_payload(payload: dict, supplied: dict, quota: dict, limits: dict, visual_rule: str) -> dict:
    """Reconstruct the pre-change bytes using the exact decoded new context."""
    content = payload["messages"][-1]["content"]
    visual = isinstance(content, list)
    legacy_content = json.dumps(supplied, ensure_ascii=True)
    current_content = (next(part["text"] for part in content if part["type"] == "text") if visual else content)
    if json.loads(legacy_content) != json.loads(current_content):
        raise AssertionError("Compact serialization changed a context value.")
    system = payload["messages"][0]
    previous_system = system["content"].replace(visual_rule, "", 1) if visual else system["content"]
    previous_user = (
        [{**part, "text": legacy_content} if part["type"] == "text" else part for part in content]
        if visual else legacy_content
    )
    previous_payload = {
        **payload, "messages": [{**system, "content": previous_system},
                                 {**payload["messages"][-1], "content": previous_user}],
    }
    compact_only = {**payload, "messages": [previous_payload["messages"][0], payload["messages"][-1]]}

    def size(message_payload: dict) -> dict:
        inputs, ceiling, method, framing = estimate_payload(message_payload, quota)
        result = {"input_tokens": inputs, "completion_ceiling": ceiling, "reservation": inputs + ceiling}
        return {**result, "fit": fit({**result, "output_tokens": ceiling}, limits[payload["model"]]),
                "counting_method": method, "framing": framing}

    return {
        "model": payload["model"], "before": size(previous_payload), "compact_only": size(compact_only),
        "after": size(payload), "decoded_context_equivalent": True,
        "before_system_prompt_sha256": hashlib.sha256(previous_system.encode()).hexdigest(),
        "after_system_prompt_sha256": hashlib.sha256(system["content"].encode()).hexdigest(),
    }


def run(archive_path: Path, output: Path, scratch: Path) -> None:
    archive = runner.read_json(archive_path / "results.json")
    baseline = {(row["case"], row["trial"], row["variant"]): row
                for row in runner.read_json(archive_path / "quota-preflight.json")["rows"]}
    config = runner.read_json(runner.DEFAULT_CONFIG)
    manifest = runner.read_json(runner.BACKEND / config["dataset"])
    manifest["assertions"] = runner.read_json(runner.ASSERTIONS)
    models = archive["run"]["models"]
    limits = archive["run"]["quota_policy"]["verified_model_limits"]
    os.environ.update(GROQ_MODEL=models["text"], GROQ_VISION_MODEL=models["image"], TRANSFORMERS_OFFLINE="1",
                      SEMANTIC_EVIDENCE_VERIFICATION_ENABLED="true")
    runner.configure_application(scratch, "offline-preflight-fixture")
    from app.ai_provider import _VISUAL_EVIDENCE_RULE

    quota = runner.effective_quota(config["quota"], set(models.values()))
    connect = socket.socket.connect

    def deny_network(*args, **kwargs):
        raise AssertionError("External network disabled for offline verification.")

    def local_connect(sock, address):
        # Windows asyncio uses a loopback socketpair to drive the in-process client.
        if isinstance(address, tuple) and ipaddress.ip_address(address[0]).is_loopback:
            return connect(sock, address)
        return deny_network()

    rows, replays, diagnostic_rows = [], [], []
    with patch.object(socket.socket, "connect", local_connect), patch.object(httpx.HTTPTransport, "handle_request", deny_network):
        for row in archive["results"]:
            case = row["case"]
            key = result_key(row)
            saved = row.get("actual") or {}
            attempts = archived_attempts(saved) if saved else {}
            trace = {call["stage"]: call for call in saved.get("provider_trace", [])}
            sizes = {}
            image_hashes = {}

            def fixture(request):
                payload, supplied = request_messages(request)
                stage = "semantic" if "findings" in supplied else "primary"
                previous = trace.get(stage)
                sizes[stage] = measure_payload(payload, supplied, quota, limits, _VISUAL_EVIDENCE_RULE)
                prior = baseline[key]["sizes"].get(stage)
                if previous:
                    sizes[stage]["archived_live_reservation"] = previous["input_token_reservation"] + previous["output_token_reservation"]
                    sizes[stage]["before_prompt_matches_archived"] = (
                        sizes[stage]["before_system_prompt_sha256"] == previous["system_prompt_sha256"]
                    )
                if prior:
                    sizes[stage]["previous_dry_reservation"] = prior["total_tokens"]
                content = payload["messages"][-1]["content"]
                if isinstance(content, list):
                    encoded = next(part["image_url"]["url"] for part in content if part["type"] == "image_url")
                    mime, b64 = encoded.split(",", 1)
                    data = base64.b64decode(b64, validate=True)
                    image_hashes.update(wire_sha256=hashlib.sha256(data).hexdigest(), encoded_mime=mime,
                                        bytes=len(data))
                if stage in attempts:
                    return mock_reply(attempts[stage])
                return pipeline.offline_response(request)

            case_dir = scratch / uuid4().hex
            case_dir.mkdir()
            actual = pipeline.execute_case(case, manifest, case_dir, quota, fixture_response=fixture)
            assert actual["performance"]["api_calls"] == 0
            rows.append({"case": key[0], "trial": key[1], "variant": key[2], "smoke": row["smoke"], "stages": sizes})
            if not saved:
                continue
            rescored = scoring_v4.score_case(case, saved, manifest, config["classification"], live=True)
            replayed = scoring_v4.score_case(case, actual, manifest, config["classification"], live=True)
            diagnostic_rows.append({**row, "actual": actual, "evaluation": replayed})
            if image_hashes and saved.get("review"):
                snapshot = saved["review"][0].get("evaluation_context_snapshot") or {}
                prior_image = (snapshot.get("primary_artifact") or {}).get("sha256")
                image_hashes["archived_artifact_sha256"] = prior_image
                image_hashes["matches_archived_artifact"] = image_hashes.get("wire_sha256") == prior_image
            replays.append({
                "case": key[0], "original_live_evaluation": row["evaluation"], "saved_response_v4_re_evaluation": rescored,
                "mock_application_http": actual["http"], "mock_application_persistence": actual.get("persistence"),
                "mock_application_diagnostic": replayed, "image_transport": image_hashes,
            })

    save_json(output / "quota-preflight.json", {
        "new_groq_calls": 0, "serialization_version": SERIALIZATION_VERSION, "archive_run": archive["run"]["id"],
        "limits_from_archive": limits, "rows": rows,
        "method": "Paired offline wire requests. Future semantic inputs depend on the actual primary completion.",
    })
    save_json(output / "offline-replay.json", {
        "new_groq_calls": 0, "archive_run": archive["run"]["id"], "evaluator_version": scoring_v4.VERSION,
        "method": "Saved completions were supplied verbatim by a mock HTTP client. Scores are diagnostics.",
        "cases": replays, "smoke_gate": assess_smoke_gate(diagnostic_rows, config["targets"]["overall_score"]),
    })
    print(f"{len(rows)} primary scenarios, {sum('semantic' in x['stages'] for x in rows)} semantic scenarios, "
          f"{len(replays)} archived responses replayed through the application. Zero Groq calls.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    archive, output, scratch = (runner.safe_file(path) for path in (args.archive, args.output, args.scratch))
    if not scratch.is_dir() or any(scratch.iterdir()):
        parser.error("Use an empty scratch directory.")
    if output.exists():
        parser.error("Use a new output directory.")
    output.mkdir()
    run(archive, output, scratch)
