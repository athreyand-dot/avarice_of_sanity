"""Offline remediation evidence. Uses only saved responses and in-process transport fixtures."""

from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path

import httpx

from . import factual_scorer_retrospective as archives, verifier_ab as ab, verifier_capacity as capacity


OUT = ab.PREP / "integrated-correctness-v1"
STUDY_CASES = ("GAR-05-original-seeded", "GAR-21-original-seeded", "GAR-03-original")


def write_artifact(path: Path, value: dict) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def score_both(case, actual, manifest, config, *, suite, live):
    from . import garment_score, scoring_v5, scoring_v6

    return {
        evaluator.VERSION: (
            garment_score.score_case(case, actual, manifest, config["classification"], live=live, evaluator=evaluator)
            if suite else evaluator.score_case(case, actual, manifest, config["classification"], live=live)
        )
        for evaluator in (scoring_v5, scoring_v6)
    }


def _review_summary(actual: dict) -> dict:
    review = next(iter(actual.get("review") or []), {})
    result = review.get("result") or {}
    snapshot = review.get("evaluation_context_snapshot") or {}
    verification = snapshot.get("semantic_verification_snapshot") or {}
    return {
        **{key: result.get(key) for key in ("strengths", "mistakes", "improvements", "criteria", "sufficiency", "guidance")},
        "visible_evidence": review.get("visual_evidence"),
        "verification_status": verification.get("status"),
        "verification_failure": verification.get("reason"),
        "finding_decisions": (actual.get("text_grounding") or {}).get("finding_decisions"),
        "http": actual["http"],
    }


def _with_recorded_responses(row, manifest, config, run, scratch):
    from scripts import ai_review_eval as runner
    from . import final_readiness, garment, pipeline
    from .validation_preparation import _call_signature

    original = row["actual"]
    queues: dict[str, deque] = {}
    consumed = []
    missing = []
    for call in original["provider_trace"]:
        queues.setdefault(call["stage"], deque()).extend(call["attempts"])

    def reply(request):
        payload = json.loads(request.content)
        user = payload["messages"][-1]["content"]
        if isinstance(user, list):
            user = next(item["text"] for item in user if item["type"] == "text")
        stage = "semantic" if "findings" in json.loads(user) else "primary"
        if not queues.get(stage):
            missing.append(stage)
            raise httpx.ConnectError("No saved response for this stage.")
        attempt = queues[stage].popleft()
        status = attempt.get("status")
        content = attempt.get("response")
        consumed.append({"stage": stage, "status": status, "finish_reason": attempt.get("finish_reason"),
                         "content_sha256": hashlib.sha256(content.encode()).hexdigest()
                         if isinstance(content, str) else None})
        if status is None:
            raise httpx.ConnectError("Saved transport failure.")
        if status != 200:
            return httpx.Response(status, json={"error": attempt.get("provider_error") or {}})
        body = {"choices": [{"finish_reason": attempt.get("finish_reason"), "message": {"content": content}}]}
        if usage := attempt.get("usage"):
            body["usage"] = {"prompt_tokens": usage["input_tokens"], "completion_tokens": usage["output_tokens"]}
        return httpx.Response(status, json=body)

    def drive(client, fixture_case, setup, fixture_manifest, actual):
        final_readiness._employee_endpoints(pipeline.drive_endpoints)(client, fixture_case, setup, fixture_manifest, actual)

    quota = runner.effective_quota(config["quota"], set(run["models"].values()))
    # Recorded failures may exercise the existing retry code with mock responses only.
    quota["backoff_seconds"] = 0
    kwargs = {"seed": garment.seed_case} if run.get("suite") else {}
    replay = pipeline.execute_case(row["case"], manifest, scratch, runner.case_quota(run, row, quota),
                                   fixture_response=reply, drive=drive, **kwargs)
    assert replay["performance"]["api_calls"] == 0
    review = next(iter(replay.get("review") or []), None)
    surfaces = replay.get("employee_surfaces", {})
    history = (surfaces.get("workflow", {}).get("body") or {}).get("evaluations") or []
    checks = {
        "history_matches": any(entry["id"] == review["id"] and entry["result"] == review["result"]
                               for entry in history) if review else None,
        "foreign_history_denied": surfaces.get("foreign_workflow", {}).get("status") in {403, 404}
        if surfaces else None,
        "private_audit_absent": all(key not in json.dumps(surfaces)
                                    for key in ("_visual_grounding_audit", "_text_grounding_audit")),
        "all_recorded_attempts_consumed": not any(queues.values()),
        "wire_signature_matches_archive": [_call_signature(x) for x in original["provider_trace"]]
        == [_call_signature(x) for x in replay.get("provider_trace", [])],
    }
    scores = score_both(row["case"], replay, manifest, config, suite=run.get("suite"), live=True)
    return {
        "consumed": consumed, "missing_replay_fixtures": missing,
        "unconsumed_saved_attempts": {key: len(queue) for key, queue in queues.items() if queue},
        "checks": checks, "archived_delivery": _review_summary(original), "new_delivery": _review_summary(replay),
        "new_scores": {version: {key: result.get(key) for key in ("score", "classification", "critical",
                                                                "forbidden_checks", "feedback_checks")}
                       for version, result in scores.items()},
        "performance": replay["performance"],
    }


def replay_archive(start: int, end: int, output: Path, *, selected: set[int] | None = None) -> None:
    from scripts import ai_review_eval as runner
    from .final_readiness import _workspace_scratch
    from .garment import artifact

    inventory = json.loads((OUT / "v5-v6-retrospective.json").read_bytes())["replay_inventory"]
    manifests = archives._manifests()
    reports = []
    with _workspace_scratch(OUT) as root:
        runner.configure_application(root, "offline-remediation-replay")
        from app.config import settings

        if settings.GROQ_API_KEY != "offline-remediation-replay":
            raise RuntimeError("Replay requires an isolated application with a fixture credential.")
        for index, entry in enumerate(inventory[start:end], start):
            if selected is not None and index not in selected:
                continue
            state = json.loads((runner.BACKEND / entry["path"]).read_bytes())
            row = next(r for r in state["results"] if r["case"]["id"] == entry["case"]
                       and r["case"].get("variant", "original") == entry["variant"]
                       and r.get("trial") == entry["trial"] and r.get("actual", {}).get("provider_trace"))
            manifest, config = manifests[entry["dataset"]]
            folder = root / str(index)
            folder.mkdir()
            case = row["case"]
            if state["run"].get("suite") and case.get("image"):
                image = artifact(Path(manifest["root"]), case["submission_file"])
                current = hashlib.sha256(image.read_bytes()).hexdigest() if image.is_file() else None
                if current != case["sha256"]:
                    reports.append({**entry, "blocked": "Exact historical raster unavailable",
                                    "file": case["submission_file"], "expected_sha256": case["sha256"],
                                    "current_sha256": current})
                    print(f"{index}: {entry['case']}, historical raster hash mismatch", flush=True)
                    continue
            replay = _with_recorded_responses(row, manifest, config, state["run"], folder)
            reports.append({**entry, **replay})
            print(f"{index}: {entry['case']}/{entry['variant']}, {len(replay['consumed'])} saved attempts", flush=True)
    write_artifact(output, {"groq_calls": 0, "start": start, "end": end, "replays": reports})


def _project_request(payload: dict, representation: str) -> dict:
    from app.model_context import serialize_model_context

    findings, references = ab.finding_inputs(payload)
    by_id = {item["id"]: item for item in references}
    for finding in findings:
        permitted = capacity.allowed_locators(finding, by_id)
        if representation == "explicit_shared":
            finding["permitted_locators"] = [
                {"reference_id": reference, "version": version, "chunk_id": chunk}
                for reference, version, chunk, _ in permitted
            ]
        else:
            finding["references"] = [
                {"reference_id": reference, "version": version, "chunk_id": chunk, "text": text}
                for reference, version, chunk, text in permitted
            ]
        del finding["reference_ids"]
        finding.pop("allowed_chunks", None)
    user = json.loads(payload["messages"][1]["content"])
    if representation == "finding_local":
        del user["references"]
    user["findings"] = findings
    return {**payload, "messages": [payload["messages"][0], {"role": "user", "content": serialize_model_context(user)}]}


def _view_locators(payload, projected, representation):
    findings, refs = ab.finding_inputs(payload)
    expected = {f["finding_id"]: capacity.allowed_locators(f, {r["id"]: r for r in refs}) for f in findings}
    view = json.loads(projected["messages"][1]["content"])
    for f in view["findings"]:
        if representation == "explicit_shared":
            texts = {(r["id"], r["version"], c["chunk_id"]): c["text"]
                     for r in view["references"] for c in r["chunks"]}
            permitted = [(item["reference_id"], item["version"], item["chunk_id"]) for item in f["permitted_locators"]]
            represented = [(*key, texts[key]) for key in permitted]
        else:
            represented = [(item["reference_id"], item["version"], item["chunk_id"], item["text"])
                           for item in f["references"]]
        assert represented == expected[f["finding_id"]]


def plan_protocol(output: Path) -> None:
    from .quota import estimate_payload

    files = {case: ab.FROZEN / "ab" / case / "control-request.json" for case in
             (*STUDY_CASES, "GAR-01-original", "GAR-01-limited")}
    options = ab.quota_options()
    cases = {}
    for case, path in files.items():
        original = json.loads(path.read_bytes())
        measurements = {}
        for representation in ("original", "explicit_shared", "finding_local"):
            payload = original if representation == "original" else _project_request(original, representation)
            if representation != "original":
                _view_locators(original, payload, representation)
            variant = {**payload, "reasoning_effort": "low"}
            size = len(payload["messages"][1]["content"])
            inputs, cap, method, _ = estimate_payload(payload, options)
            low_inputs, low_cap, _, _ = estimate_payload(variant, options)
            measurements[representation] = {
                "input": inputs, "candidate_input": low_inputs, "completion_cap": cap,
                "default_reservation": inputs + cap, "low_reservation": low_inputs + low_cap,
                "serialized_user_characters": size, "fits_production_character_limit": size <= 24000,
                "counting_method": method,
                **({"scope_identity_verified": True, "offline_request_example": payload}
                   if representation != "original" else {}),
            }
        cases[case] = {"frozen_control_sha256": ab.sha256_file(path), "representations": measurements}
    pairs = [cases[case]["representations"][variant] for case in STUDY_CASES
             for variant in ("original", "explicit_shared")]
    compact = []
    for name in capacity.LIVE_VERIFIER_CALLS:
        folder = ab.FROZEN / "frozen" / name
        content = (folder / "response.txt").read_bytes().decode()
        response = json.loads(content)
        ids = [(item["reference_id"], item["version"], item["chunk_id"]) for result in response["results"]
               for item in result["citations"]]
        handles = {key: f"L{number}" for number, key in enumerate(dict.fromkeys(ids), 1)}
        reverse = {handle: key for key, handle in handles.items()}
        for result in response["results"]:
            for item in result["citations"]:
                key = tuple(item.pop(field) for field in ("reference_id", "version", "chunk_id"))
                item["locator"] = handles[key]
                assert reverse[item["locator"]] == key
        compact.append({"archived_response": name, "visible_tokens": ab.visible_tokens(content),
                        "locator_handle_tokens": ab.visible_tokens(capacity.compact(response))})
    write_artifact(output, {"protocol_version": "verifier-capacity-scope-v2", "executed": False, "groq_calls": 0,
                            "model": ab.MODEL, "completion_cap": ab.CAP, "temperature": ab.TEMPERATURE,
                            "study_cases": STUDY_CASES, "live_request_maximum_proposed": 2 * len(pairs),
                            "maximum_request_reservation": max(m[k] for m in pairs
                                                               for k in ("default_reservation", "low_reservation")),
                            "total_reservation": sum(m["default_reservation"] + m["low_reservation"] for m in pairs),
                            "representations": cases, "compact_output_measurements": compact})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    execution = commands.add_parser("replay-archive")
    execution.add_argument("start", type=int)
    execution.add_argument("end", type=int)
    execution.add_argument("output", type=Path)
    protocol = commands.add_parser("plan-protocol")
    protocol.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "plan-protocol":
        plan_protocol(args.output)
    else:
        replay_archive(args.start, args.end, args.output)


if __name__ == "__main__":
    main()
