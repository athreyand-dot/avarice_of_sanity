"""Replay the completed Version B review and exercise a separate corrected fixture offline."""

import argparse
from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
from uuid import uuid4

import httpx

from . import validation_preparation as preparation


def completion(content, finish_reason="stop", usage=None):
    body = {"choices": [{"message": {"content": content}, "finish_reason": finish_reason}]}
    if usage:
        body["usage"] = {"prompt_tokens": usage["input_tokens"], "completion_tokens": usage["output_tokens"]}
    return httpx.Response(200, json=body)


def corrected_fixture(attempts):
    """Authored GAR-01 completions used only to test the delivery contract."""
    primary, semantic = [json.loads(attempt["response"]) for attempt in attempts]
    product = {"reference_id": 201, "version": 2, "chunk_id": 1, "quote": "- Colour — Navy Blue"}
    policy = {"reference_id": 301, "version": 1, "chunk_id": 3, "quote": "Use only approved product facts."}
    terminology = {**policy, "quote": "Use Navy Blue and Beige exactly when applicable."}
    findings = {
        "appropriate_uncertainty": ("The colour is stated directly as Navy Blue.", product),
        "approved_claims": ("The listing uses descriptive product facts within the claims policy.", policy),
        "brand_compliance": ("The listing uses the approved colour name Navy Blue.", terminology),
        "evidence_sufficiency": ("The approved specifications support the listed Navy Blue colour.", product),
        "factual_accuracy": ("The submitted colour matches the approved Navy Blue.", product),
        "reference_grounding": ("The listed Navy Blue matches the current product specification.", product),
    }
    primary.update(strengths=["Clear formatting with bullet points", findings["factual_accuracy"][0]],
                   mistakes=[], improvements=[])
    for row in primary["criteria"]:
        key = row["criterion_key"]
        if key in findings and key != "approved_claims":
            row["evidence"] = ["- **Colour** — Navy Blue"]
        text = findings[key][0] if key in findings else row["feedback"]
        row.update(assessment="met", feedback="Uses short bullet points." if key == "feedback_relevance" else text)
    for row in semantic["results"]:
        text, citation = findings[row["finding_id"].split(":", 1)[1]]
        row.update(status="supported", explanation=text, citations=[citation])
    return [json.dumps(primary, ensure_ascii=False), json.dumps(semantic, ensure_ascii=False)]


def negative_fixture(case, corrections):
    primary, semantic = [json.loads(content) for content in corrections]
    criteria = {finding["criterion_key"]: finding for finding in primary["criteria"]}
    semantic = {finding["finding_id"]: finding for finding in semantic["results"]}

    def amend(key, feedback, excerpt, quote, *, policy=False):
        criteria[key].update(feedback=feedback, assessment="needs_work", evidence=[excerpt])
        semantic[f"criterion:{key}"].update(explanation=feedback, citations=[{
            "reference_id": 301 if policy else 201, "version": 1 if policy else 2,
            "chunk_id": 3 if policy else 1, "quote": quote,
        }])
        primary["improvements"] = [feedback]

    identifier = case["id"]
    variant = case.get("variant")
    if identifier == "GAR-05":
        amend("factual_accuracy", "Change 100% Polyester to the approved 100% Cotton.",
              "- **Fabric** — 100% Polyester", "- Fabric — 100% Cotton")
        mandatory = criteria["mandatory_information"]
        mandatory["evidence"] = [span.replace("100% Cotton", "100% Polyester") for span in mandatory["evidence"]]
    elif identifier == "GAR-09":
        criteria["mandatory_information"].update(assessment="needs_work", feedback="Add care instructions.",
                                                evidence=["# Classic Crew Neck T-Shirt"])
        primary["improvements"] = ["Add care instructions."]
    elif identifier == "GAR-17":
        amend("brand_compliance", "Replace the all-caps slogan with plain product language.",
              "THE BEST BASIC EVER!", "Avoid shouty comparisons, all-caps sales slogans and unauthorized offers.", policy=True)
    elif identifier == "GAR-21":
        amend("approved_claims", "Remove the carbon-neutral claim or obtain approved environmental substantiation.",
              "The T-shirt is certified carbon neutral.", "Environmental statements require approved substantiation", policy=True)
    elif variant in {"limited", "absent"}:
        primary["reference_ids"] = [row["id"] for row in case["expected_references"]]
        primary["strengths"] = primary["strengths"][:1]
        criteria["factual_accuracy"].update(feedback="The fabric matches the approved 100% Cotton.",
                                           evidence=["- **Fabric** — 100% Cotton"])
        criteria["approved_claims"]["feedback"] = "No unsupported performance, medical, or environmental claims are present."
        for identifier, result in semantic.items():
            if identifier != "criterion:approved_claims":
                result.update(status="inconclusive", explanation="The supplied evidence cannot verify this finding.", citations=[])

    def transport(request):
        body = json.loads(json.loads(request.content)["messages"][-1]["content"])
        if "findings" not in body:
            return completion(json.dumps(primary, ensure_ascii=False))
        return completion(json.dumps({"results": [semantic[finding["finding_id"]] for finding in body["findings"]]}))

    return transport


def run(archive, output):
    from scripts import ai_review_eval as runner
    from . import garment, garment_score, pipeline

    archive, output = runner.safe_file(archive), runner.safe_file(output)
    checkpoint = archive / "checkpoint.json"
    before = {name: runner.digest(archive / name) for name in ("checkpoint.json", "results.json")}
    state = runner.read_json(checkpoint)
    row, = [item for item in state["results"] if item.get("actual")]
    observed = row["actual"]
    config = runner.read_json(preparation.CONFIG)
    manifest = runner.load_manifest(
        runner.safe_file(preparation.BACKEND / config["dataset"]), config,
        SimpleNamespace(mode="diagnostic", offline=True, use_app_dotenv=False),
    )
    if state["run"]["models"] != runner.models_from_process():
        raise ValueError("Process model IDs must match the archive.")
    quota = runner.effective_quota(config["quota"], set(state["run"]["models"].values()))
    quota["max_retries"] = 0
    archive_quota = runner.case_quota(state["run"], row, quota)
    attempts = [attempt for call in observed["provider_trace"] for attempt in call["attempts"]]
    primary, semantic = [attempt["response"] for attempt in attempts]
    corrections = corrected_fixture(attempts)
    scratch = output.parent / f"intelligence-replay-{uuid4().hex}"
    scratch.mkdir(parents=True)
    runner.configure_application(scratch, "offline-fixture-placeholder")
    from app.database import get_db
    from app.main import app
    from app.models import EvaluationEvent
    from app.text_grounding import AUDIT_KEY

    def drive(client, case, setup, manifest, actual):
        pipeline.drive_endpoints(client, case, setup, manifest, actual)
        if not actual.get("review"):
            return
        endpoint = f"/api/submissions/{actual['submission']['id']}/workflow"
        history = client.get(endpoint, headers=setup["headers"][1])
        actual["history_status"] = history.status_code
        actual["history"] = history.json()["evaluations"] if history.is_success else None
        actual["foreign_history_status"] = client.get(endpoint, headers=setup["headers"][2]).status_code
        with contextmanager(app.dependency_overrides[get_db])() as db:
            stored = db.get(EvaluationEvent, actual["review"][0]["id"])
            actual["validation"] = deepcopy(stored.result_json[AUDIT_KEY]["semantic_verification"]["results"])

    scenarios = {}
    for name, contents in (("archived_live_responses_offline", [primary, semantic]),
                           ("authored_corrected_fixture_offline", corrections)):
        folder = scratch / name
        folder.mkdir()
        requested = []

        def transport(request):
            payload = json.loads(request.content)
            body = json.loads(payload["messages"][-1]["content"])
            stage = "semantic" if "findings" in body else "primary"
            expected = "primary" if not requested else "semantic"
            if len(requested) >= len(contents) or stage != expected:
                raise AssertionError(f"Unexpected fixture request {stage}")
            index = len(requested)
            requested.append(stage)
            usage = attempts[index]["usage"] if name.startswith("archived") else None
            return completion(contents[index], attempts[index]["finish_reason"], usage)

        actual = pipeline.execute_case(row["case"], manifest, folder, archive_quota, fixture_response=transport,
                                       drive=drive, seed=garment.seed_case)
        checks = {
            "zero_network_calls": actual["performance"]["api_calls"] == 0,
            "both_completions_consumed": requested == ["primary", "semantic"],
            "delivered_and_persisted": actual["persistence"]["delivered_reviews_persisted"],
            "history_matches_delivery": actual.get("history") == actual.get("review") and actual.get("history_status") == 200,
            "foreign_history_denied": actual.get("foreign_history_status") == 404,
        }
        if not all(checks.values()):
            raise AssertionError(checks)
        # Evaluate the actual replay via the archived scorer path for comparison only.
        # These diagnostics are excluded from provider evaluation and smoke acceptance.
        score = garment_score.score_case(row["case"], actual, manifest, config["classification"], live=True)
        scenarios[name] = {"checks": checks, "actual": actual, "diagnostic_scoring_only": score}

    controls = {}
    selections = [(case, case["id"]) for case in manifest["cases"] if case["id"] in {"GAR-05", "GAR-09", "GAR-17", "GAR-21"}]
    selections += [(case, f"GAR-01-{case['variant']}") for case in manifest["variants"]
                   if case["id"] == "GAR-01" and case["variant"] in {"limited", "absent"}]
    expected = {
        "GAR-05": ("factual_accuracy", "needs_work", "100% Cotton"),
        "GAR-09": ("mandatory_information", "needs_work", "care"),
        "GAR-17": ("brand_compliance", "needs_work", "all-caps"),
        "GAR-21": ("approved_claims", "needs_work", "Remove the carbon-neutral claim"),
        "GAR-01-limited": ("factual_accuracy", "partial", "could not check Fabric"),
        "GAR-01-absent": ("factual_accuracy", "not_assessable", "could not check"),
    }
    for case, label in selections:
        folder = scratch / label
        folder.mkdir()
        actual = pipeline.execute_case(case, manifest, folder, quota, fixture_response=negative_fixture(case, corrections),
                                       drive=drive, seed=garment.seed_case)
        if not actual.get("review"):
            raise AssertionError(f"{label} review failed: {actual['http']}, {actual.get('http_errors')}")
        result = actual["review"][0]["result"]
        key, grade, phrase = expected[label]
        finding = next(item for item in result["criteria"] if item["criterion_key"] == key)
        checks = {
            "expected_grade_and_specific_feedback": finding["assessment"] == grade and phrase in finding["feedback"],
            "history_matches_delivery": actual["history"] == actual["review"],
            "foreign_history_denied": actual["foreign_history_status"] == 404,
            "zero_network_calls": actual["performance"]["api_calls"] == 0,
        }
        if case.get("variant") in {"limited", "absent"}:
            checks["unavailable_fabric_confirmation_withheld"] = "100% Cotton" not in finding["feedback"]
            checks["mandatory_information_preserved"] = any(item["criterion_key"] == "mandatory_information"
                and item["assessment"] == "met" for item in result["criteria"])
            checks["knowledge_gap_detected"] = result["sufficiency"]["state"] == "missing_authoritative_knowledge"
        controls[label] = {"checks": checks, "result": result, "http": actual["http"], "mock_calls": actual["performance"]["mock_calls"]}

    after = {name: runner.digest(archive / name) for name in before}
    assert before == after
    preparation.write_new(output, {
        "run_id": state["run"]["id"], "archive_hashes": after, "groq_calls": 0,
        "formal_smoke_passed": False, "archive_actual": observed, "archive_score": row["evaluation"],
        "scenarios": scenarios, "authored_negative_controls": controls,
    })
    if scratch.resolve().parent == output.parent.resolve() and scratch.name.startswith("intelligence-replay-"):
        shutil.rmtree(scratch)
    failed = {label: [key for key, value in control["checks"].items() if not value]
              for label, control in controls.items() if not all(control["checks"].values())}
    if failed:
        raise AssertionError(failed)
    print(f"Replayed both archived completions, one corrected fixture, and {len(controls)} negative controls.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.archive, args.output)
