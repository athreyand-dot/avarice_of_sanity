"""Replay an archived smoke batch and preflight its plan through local mock HTTP."""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import socket
from pathlib import Path
from statistics import mean
from unittest.mock import patch
from uuid import uuid4

import httpx

from scripts import ai_review_eval as runner
from . import pipeline, scoring_v3
from .quota import estimate_payload
from .reporting import save_json


def request_messages(request: httpx.Request) -> tuple[dict, dict]:
    payload = json.loads(request.content)
    user_content = payload["messages"][-1]["content"]
    if isinstance(user_content, list):
        user_content = next(item["text"] for item in user_content if item["type"] == "text")
    return payload, json.loads(user_content)


def archived_attempts(actual: dict) -> dict:
    return {call["stage"]: call["attempts"][-1] for call in actual["provider_trace"] if call["attempts"]}


def mock_reply(attempt: dict, content: str | None = None) -> httpx.Response:
    usage = attempt["usage"]
    return httpx.Response(attempt["status"], json={
        "choices": [{"message": {"content": attempt["response"] if content is None else content},
                     "finish_reason": attempt["finish_reason"]}],
        "usage": {"prompt_tokens": usage["input_tokens"], "completion_tokens": usage["output_tokens"]},
    })


def reconstructed_previous_prompt(payload: dict, stage: str) -> str:
    from app.ai_provider import _REVIEW_ACTION_RULE

    prompt = payload["messages"][0]["content"]
    if stage == "semantic":
        return prompt.replace("Use only locators allowed for the finding.", "Use only supplied reference locators.").replace(
            "For a mismatch, compare the exact submitted values with the approved values, including qualifiers. ", "",
        )
    if isinstance(payload["messages"][-1]["content"], list):
        return prompt.replace(
            "Provide at least one strength. " + _REVIEW_ACTION_RULE,
            "Always provide at least one strength and one specific, actionable improvement. ",
        ).replace("18 words or fewer. Cite only", "18 words or fewer. The criteria Cite only")
    return prompt.replace(_REVIEW_ACTION_RULE, "")


def fit(reservation: dict, limits: dict) -> str:
    inputs, outputs = reservation["input_tokens"], reservation["output_tokens"]
    required = {"tpm": inputs + outputs, "tpd": inputs + outputs, "itpm": inputs, "otpm": outputs}
    if any(required[key] > limit for key, limit in limits.items() if key in required):
        return "oversized"
    if any(required[key] > 0.9 * limit for key, limit in limits.items() if key in required):
        return "near_limit"
    return "fits"


def run(archive_path: Path, output: Path, scratch: Path) -> None:
    archive = runner.read_json(archive_path / "results.json")
    prior_sizes = runner.read_json(archive_path / "prompt-token-preflight.json")
    limits = archive["run"]["quota_policy"]["verified_model_limits"]
    config = runner.read_json(runner.DEFAULT_CONFIG)
    manifest = runner.read_json(runner.BACKEND / config["dataset"])
    manifest["assertions"] = runner.read_json(runner.ASSERTIONS)
    thresholds = config["classification"]
    models = archive["run"]["models"]
    os.environ.update(GROQ_MODEL=models["text"], GROQ_VISION_MODEL=models["image"], TRANSFORMERS_OFFLINE="1")
    runner.configure_application(scratch, "offline-verification-fixture")
    quota = runner.effective_quota(config["quota"], set(models.values()), 10)
    original_connect = socket.socket.connect

    def deny_network(*args, **kwargs):
        raise AssertionError("External network is disabled in offline verification.")

    def local_connect(sock, address):
        # Windows asyncio uses a loopback socket pair for TestClient.
        if isinstance(address, tuple) and ipaddress.ip_address(address[0]).is_loopback:
            return original_connect(sock, address)
        return deny_network()

    baseline = {(row["case"], row["trial"], row["variant"]): row["corrected"]
                for row in prior_sizes["historical_primary_reservations_with_unchanged_primary_prompts"]}
    prior_smoke = [row for row in archive["results"] if row.get("actual")]
    supported_attempt = next(archived_attempts(row["actual"])["semantic"] for row in prior_smoke
                             if row["evaluation"]["verification_metrics"]["claim_support"] == 100)
    rows, diagnostics = [], []

    def execute(row: dict, *, manual=False) -> tuple[dict, dict]:
        size = {}
        saved = archived_attempts(row["actual"]) if row.get("actual") else {}
        saved_trace = {call["stage"]: call for call in (row.get("actual") or {}).get("provider_trace", [])}

        def fixture(request):
            payload, supplied = request_messages(request)
            stage = "semantic" if "findings" in supplied else "primary"
            counts = estimate_payload(payload, quota)
            tokenizer = quota["tokenizer_files"][payload["model"]]
            from .quota import load_tokenizer
            tokenizer = load_tokenizer(tokenizer)
            prompt_tokens = len(tokenizer.encode(payload["messages"][0]["content"], add_special_tokens=False).ids)
            prior_prompt = reconstructed_previous_prompt(payload, stage)
            prior_prompt_tokens = len(tokenizer.encode(prior_prompt, add_special_tokens=False).ids)
            size[stage] = {"model": payload["model"], "input_tokens": counts[0], "output_tokens": counts[1],
                           "total_tokens": sum(counts[:2]), "system_prompt_tokens": prompt_tokens,
                           "previous_system_prompt_tokens": prior_prompt_tokens,
                           "system_prompt_token_delta": prompt_tokens - prior_prompt_tokens,
                           "counting_method": counts[2], "framing": counts[3]}
            if stage in saved_trace:
                size[stage]["previous_system_prompt_hash_matches_archive"] = (
                    hashlib.sha256(prior_prompt.encode()).hexdigest() == saved_trace[stage]["system_prompt_sha256"]
                )
            if stage == "semantic":
                prior_findings = [{**{key: value for key, value in item.items() if key != "allowed_chunks"},
                                   "submission_evidence": [span[:300] for span in item["submission_evidence"][:2]]}
                                  for item in supplied["findings"]]
                prior_refs = [{**item, "chunks": [{**chunk, "text": chunk["text"][:700]}
                                                   for chunk in item["chunks"][:2]]}
                              for item in supplied["references"]]
                prior_user = json.dumps({"findings": prior_findings, "references": prior_refs}, ensure_ascii=True)
                size[stage]["evidence_handoff_token_delta"] = (
                    len(tokenizer.encode(payload["messages"][-1]["content"], add_special_tokens=False).ids) -
                    len(tokenizer.encode(prior_user, add_special_tokens=False).ids)
                )
            size[stage]["fit"] = fit(size[stage], limits[payload["model"]])
            if stage == "semantic" and saved:
                if manual:
                    content = json.loads(supported_attempt["response"])
                    for item in content["results"]:
                        item["explanation"] = (
                            "The exact submitted values conflict with the approved values in the cited specification."
                            if row["case"]["category"] == "incorrect" else
                            "Both exact submitted features match the approved specification."
                        )
                    return mock_reply(supported_attempt, json.dumps(content))
                if stage in saved:
                    return mock_reply(saved[stage])
                # Replay may now reach verification when the archive ended after
                # primary parsing. A synthetic inconclusive reply preserves that gap.
                return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({
                    "results": [{"finding_id": item["finding_id"], "status": "inconclusive",
                                 "explanation": "No archived semantic completion.", "citations": []}
                                for item in supplied["findings"]]
                })}, "finish_reason": "stop"}]})
            return mock_reply(saved[stage]) if stage in saved else pipeline.offline_response(request)

        folder = scratch / uuid4().hex
        folder.mkdir()
        return pipeline.execute_case(row["case"], manifest, folder, quota, fixture_response=fixture), size

    with patch.object(socket.socket, "connect", local_connect), patch.object(httpx.HTTPTransport, "handle_request", deny_network):
        for row in archive["results"]:
            ident = row["case"]["id"]
            variant = row["case"].get("variant", "original")
            actual, sizes = execute(row)
            old = baseline[(ident, row["trial"], variant)]
            old_primary = old["total_reservation"]
            if row.get("actual"):
                old_call = next(call for call in row["actual"]["provider_trace"] if call["stage"] == "primary")
                old_primary = old_call["input_token_reservation"] + old_call["output_token_reservation"]
            rows.append({"case": ident, "trial": row["trial"], "variant": variant, "smoke": row["smoke"],
                         "sizes": sizes, "previous_primary_reservation": old_primary,
                         "primary_reservation_delta": sizes["primary"]["total_tokens"] - old_primary,
                         "semantic_evidence": ("offline scenario" if "semantic" in sizes else
                                               "no request occurred in this offline scenario")})
            if not row.get("actual"):
                continue
            archived_score = scoring_v3.score_case(row["case"], row["actual"], manifest, thresholds, live=True)
            scored = scoring_v3.score_case(row["case"], actual, manifest, thresholds, live=True)
            comparisons = {
                "case": ident, "A_archived_live": row["evaluation"],
                "B_archived_response_rescored": archived_score,
                "D_local_mock_route": {"http": actual["http"], "offline_calls": actual["performance"]["mock_calls"],
                                       "persistence": actual.get("persistence"),
                                       "snapshot": (actual["review"] or [{}])[0].get("evaluation_context_snapshot", {}).get("semantic_verification_snapshot"),
                                       "diagnostic_score": scored},
            }
            if row["case"]["category"] in {"incorrect", "tenant-isolation"}:
                diagnostic, measured = execute(row, manual=True)
                comparisons["C_manually_supplied_semantic_diagnostic"] = {
                    "http": diagnostic["http"], "sizes": measured, "offline_calls": diagnostic["performance"]["mock_calls"],
                    "diagnostic_score": scoring_v3.score_case(row["case"], diagnostic, manifest, thresholds, live=True),
                }
            diagnostics.append(comparisons)

    save_json(output / "offline-replay.json", {
        "method": "A archived live. B evaluator-only. C manually supplied local fixture. D mock HTTP application route.",
        "new_groq_calls": 0, "baseline": archive["run"]["id"], "results": diagnostics,
    })
    save_json(output / "quota-preflight.json", {
        "new_groq_calls": 0, "limit_provenance": archive["run"]["id"], "verified_model_limits_at_archive": limits,
        "method": "Exact primary shapes through fixture routes. Optional semantic sizes are scenarios; future completion evidence is unknown.",
        "max_semantic_request_characters": 24000, "rows": rows,
    })
    print(f"{len(rows)} primary scenarios, {sum('semantic' in item['sizes'] for item in rows)} semantic scenarios, "
          f"{len(diagnostics)} smoke replays. Mean primary reservation delta "
          f"{mean(item['primary_reservation_delta'] for item in rows):.1f} tokens.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    archive, output, scratch = (runner.safe_file(path) for path in (args.archive, args.output, args.scratch))
    if not scratch.is_dir() or any(scratch.iterdir()):
        parser.error("Use a new empty scratch directory.")
    output.mkdir(exist_ok=True)
    if any((output / name).exists() for name in ("offline-replay.json", "quota-preflight.json")):
        parser.error("Use an output directory without earlier replay reports.")
    run(archive, output, scratch)


if __name__ == "__main__":
    main()
