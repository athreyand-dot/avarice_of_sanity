"""Replay saved live provider responses through the current application and rescore them, with zero Groq calls.

The archived run stays authoritative for what was delivered live. This tool answers a different question: what
the current delivery code produces from exactly the same two saved model responses. It drives the same HTTP
endpoints as the runner with a mock transport, reads History back, and scores the replayed review with the
run's evaluator. The output is labeled as an offline replay and never as a live result.
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

BACKEND = Path(__file__).resolve().parents[2]
CONFIG = BACKEND / "evaluation" / "garment_validation_v1" / "manifests" / "runner-config.json"
FIELDS = ("Category", "Colour", "Fabric", "Fabric weight", "Neckline", "Sleeve type", "Fit", "Closure",
          "Pocket", "Care", "Country of origin")


def _review(actual: dict) -> dict:
    reviews = actual.get("review") or []
    review = reviews[0] if isinstance(reviews, list) and reviews else reviews or {}
    return review.get("result") or {}


def _summary(actual: dict, evaluation: dict) -> dict:
    result = _review(actual)
    text = json.dumps(result, ensure_ascii=False)
    diagnostics = evaluation.get("garment_diagnostics", {})
    return {
        "classification": evaluation.get("classification"), "score": evaluation.get("score"),
        "metrics": evaluation.get("metrics"), "verification_metrics": evaluation.get("verification_metrics"),
        "sufficiency": evaluation.get("sufficiency"),
        "delivered_sufficiency": (result.get("sufficiency") or {}).get("state"),
        "knowledge_coverage": (result.get("sufficiency") or {}).get("knowledge_coverage"),
        "raw_rubric": diagnostics.get("raw_rubric"), "delivered_rubric": diagnostics.get("delivered_rubric"),
        "delivered_fact_decisions": diagnostics.get("delivered_fact_decisions"),
        "criteria": [{key: item[key] for key in ("criterion_key", "assessment", "feedback", "evidence")}
                     for item in result.get("criteria", [])],
        "strengths": result.get("strengths", []), "mistakes": result.get("mistakes", []),
        "improvements": result.get("improvements", []),
        "grounding": {key: {name: row.get(name) for name in ("semantic_support_state", "locator_validation_state",
                                                              "claim_support", "supporting_reference_locators")}
                      for key, row in (evaluation.get("grounding") or {}).get("findings", {}).items()},
        "text_grounding": (actual.get("text_grounding") or {}).get("finding_decisions"),
        "field_mentions": {field: field.casefold() in text.casefold() for field in FIELDS},
        "persistence": actual.get("persistence"),
    }


def replay(run_dir: Path, output: Path) -> int:
    import httpx

    from scripts import ai_review_eval as runner
    from scripts.review_eval import garment, garment_score, pipeline, scoring_v5
    from scripts.review_eval.validation_preparation import _call_signature, _without_volatile

    run_dir = runner.safe_file(run_dir)
    output = runner.safe_file(output)
    if output.exists():
        raise SystemExit("Choose a new output file.")
    state = runner.read_json(run_dir / "checkpoint.json")
    if state["run"]["models"] != runner.models_from_process():
        raise SystemExit(f"Process models must match the checkpoint: {state['run']['models']}.")
    config = runner.read_json(CONFIG)
    dataset = runner.safe_file(BACKEND / config["dataset"])
    manifest = runner.load_manifest(dataset, config, SimpleNamespace(mode="diagnostic", offline=True, use_app_dotenv=False))
    quota = runner.effective_quota(config["quota"], set(state["run"]["models"].values()))
    checkpoint_before = runner.digest(run_dir / "checkpoint.json")
    scratch = output.parent / f"delivery-replay-scratch-{uuid4().hex}"
    scratch.mkdir(parents=True)
    runner.configure_application(scratch, "offline-delivery-replay")
    cases = []
    try:
        for index, row in enumerate(state["results"]):
            live = row.get("actual")
            if not live:
                continue
            recorded = [attempt for call in live.get("provider_trace", []) for attempt in call["attempts"]]
            queue = list(recorded)

            def fixture(request, queue=queue):
                if not queue:
                    raise httpx.ConnectError("The saved trace has no further response.")
                attempt = queue.pop(0)
                if attempt.get("status") is None:
                    raise httpx.ConnectError("Replayed transport error.")
                if attempt["status"] == 200 and isinstance(attempt.get("response"), str):
                    body = {"choices": [{"message": {"content": attempt["response"]},
                                         "finish_reason": attempt.get("finish_reason")}]}
                    if attempt.get("usage"):
                        body["usage"] = {"prompt_tokens": attempt["usage"]["input_tokens"],
                                         "completion_tokens": attempt["usage"]["output_tokens"]}
                    return httpx.Response(200, json=body)
                return httpx.Response(attempt["status"], json={"error": {"message": "Replayed provider error."}})

            def drive(client, case, setup, manifest, actual):
                pipeline.drive_endpoints(client, case, setup, manifest, actual)
                if not actual.get("review"):
                    return
                history = client.get(f"/api/submissions/{actual['submission']['id']}/workflow",
                                     headers=setup["headers"][1])
                actual["history_status"] = history.status_code
                actual["history"] = history.json().get("evaluations") if history.is_success else None

            folder = scratch / f"case-{index}"
            folder.mkdir()
            replayed = pipeline.execute_case(row["case"], manifest, folder, runner.case_quota(state["run"], row, quota),
                                             fixture_response=fixture, drive=drive, seed=garment.seed_case)
            evaluation = garment_score.score_case(row["case"], replayed, manifest, config["classification"],
                                                  live=True, evaluator=scoring_v5)
            reviews = replayed.get("review") or []
            checks = {
                "zero_network_calls": replayed["performance"]["api_calls"] == 0,
                "all_saved_responses_consumed": not queue,
                "requests_match_live_requests": [_call_signature(call) for call in live.get("provider_trace", [])]
                == [_call_signature(call) for call in replayed.get("provider_trace", [])],
                "history_readable": replayed.get("history_status") == 200 if reviews else None,
                "history_matches_delivered_review": replayed.get("history") == reviews if reviews else None,
                "delivered_review_unchanged_from_live": _without_volatile(live.get("review") or [])
                == _without_volatile(reviews),
            }
            cases.append({
                "configuration": f"{row['case']['id']}/{row['case'].get('variant', 'original')} trial {row['trial']}",
                "evaluator_version": evaluation.get("evaluator_version"),
                "checks": checks,
                "live_archived": _summary(live, row["evaluation"]),
                "offline_replay": _summary(replayed, evaluation),
            })
            print(f"{cases[-1]['configuration']}: live {row['evaluation'].get('score')} "
                  f"{row['evaluation'].get('classification')} -> replay {evaluation.get('score')} "
                  f"{evaluation.get('classification')}", flush=True)
    finally:
        if scratch.resolve().parent == output.parent.resolve() and scratch.name.startswith("delivery-replay-scratch-"):
            shutil.rmtree(scratch, ignore_errors=True)
    checkpoint_after = runner.digest(run_dir / "checkpoint.json")
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(), "groq_calls": 0,
        "label": "OFFLINE REPLAY of saved live responses through the current code. Not a live result.",
        "run_dir": str(run_dir), "run_id": state["run"]["id"],
        "checkpoint_sha256_before": checkpoint_before, "checkpoint_sha256_after": checkpoint_after,
        "method": __doc__.strip(),
        "limitation": "History is rebuilt in a disposable database from the saved responses; it is not the live "
                      "database, which the runner deleted.",
        "cases": cases,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if checkpoint_before == checkpoint_after and all(
        value is not False for case in cases for key, value in case["checks"].items()
        if key != "delivered_review_unchanged_from_live"
    ) else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    return replay(args.run_dir, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
