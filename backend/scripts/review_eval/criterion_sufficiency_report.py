"""Compare offline garment captures against the prior payloads and frozen evaluations."""

import argparse
import json
from collections import Counter
from pathlib import Path

from scripts import ai_review_eval as runner

from .garment_context_report import HISTORICAL_TPM, conditional_vision, measure, summarize, user_content


def key(row):
    return row["case"], row["trial"], row["variant"]


def delivery(row):
    return row["actual"]["review"][0]


def assessments(row):
    return {item["criterion_key"]: item["assessment"] for item in delivery(row)["result"]["criteria"]}


def context(row):
    prompt = json.loads(user_content(row["requests"][0]["payload"]))
    return prompt, prompt["professional_role_context"]["evaluation_context"]


def reservations(row, quota):
    return {
        trace["stage"]: measure(call["payload"], quota, trace, row["actual"])
        for call, trace in zip(row["requests"], row["actual"]["provider_trace"], strict=True)
    }


def compare(before, after, labels):
    baseline = {key(row): row for row in before["results"]}
    assert baseline.keys() == {key(row) for row in after["results"]}
    executions, controls = [], []
    for current in after["results"]:
        case, trial, variant = key(current)
        previous = baseline[case, trial, variant]
        actual = current["actual"]
        expected = labels[case, variant]
        prior_prompt, prior_context = context(previous)
        prompt, ctx = context(current)
        actual_coverage = actual["retrieval"]["evidence_need_coverage"]
        compact_rows = ctx["evidence_need_coverage"]
        after_measure = reservations(current, after["quota"])
        before_measure = reservations(previous, before["quota"])
        stages = []
        for stage, record in after_measure.items():
            prior = before_measure[stage]
            stages.append({
                "stage": stage, "before": prior, "after": record,
                "additional_tokens": record["total_reservation"] - prior["total_reservation"],
            })
        found = {(item["id"], item["version"]) for item in prompt["references"]}
        expected_refs = {(item["id"], item["version"]) for item in expected["expected_reference_versions"]}
        exact_chunks = {(item["id"], item["version"], chunk["chunk_id"]): chunk["text"]
                        for item in prompt["references"] for chunk in item["chunks"]}
        states = assessments(current)
        baseline_states = assessments(previous)
        snapshot = delivery(current)["sufficiency_snapshot"]
        result = {
            "case": case, "trial": trial, "variant": variant, "requests": stages,
            "http": actual["http"], "persistence": actual["persistence"], "endpoint_checks": actual["checks"],
            "groq_calls": actual["performance"]["api_calls"], "classification": current["score"]["classification"],
            "pre_review_sufficiency": ctx["sufficiency"]["state"], "final_sufficiency": snapshot["state"],
            "knowledge_coverage": snapshot["knowledge_coverage"], "expected_sufficiency": expected["expected_sufficiency"],
            "before_criteria": baseline_states, "after_criteria": states,
            "expected_criteria": expected["expected_rubric_outcomes"], "references": sorted(found),
            "checks": {
                "expected_reference_versions": found == expected_refs,
                "unchanged_exact_references": prior_prompt["references"] == prompt["references"],
                "unchanged_rubric": prior_prompt["criteria"] == prompt["criteria"],
                "unchanged_primary_artifact": ctx["primary_artifact"] == prior_context["primary_artifact"],
                "unchanged_text": prior_prompt.get("submission_text") == prompt.get("submission_text"),
                "unchanged_image": prior_prompt.get("submission_text") is not None or (
                    current["requests"][0]["payload"]["messages"][-1]["content"][1]["image_url"]
                    == previous["requests"][0]["payload"]["messages"][-1]["content"][1]["image_url"]
                ),
                "exact_component_excerpts": all(
                    item["excerpt"] in exact_chunks.get((item["reference_id"], item["version"], item["chunk_id"]), "")
                    for row in actual_coverage for component in row.get("knowledge_components", [])
                    for item in component.get("evidence", [])
                ),
                "compact_context": (
                    len(compact_rows) == len({row["need_id"] for row in compact_rows})
                    and "evidence_needs" not in ctx and "criteria" not in ctx["rubric"]
                    and all("retrieval_queries" not in row and "knowledge_components" not in row for row in compact_rows)
                    and len(exact_chunks) == sum(len(ref["chunks"]) for ref in prompt["references"])
                ),
                "labels_excluded": not any(
                    name in user_content(current["requests"][0]["payload"])
                    for name in ('"expected_rubric_outcomes"', '"expected_abstentions"', '"required_corrective_recommendations"')
                ),
            },
        }
        executions.append(result)
        if variant in {"limited", "absent"}:
            old_rows = previous["actual"]["retrieval"]["evidence_need_coverage"]
            controls.append({
                "case": case, "variant": variant, "task": ctx["task_name"], "submission": prompt["submission_text"],
                "before_sufficiency": prior_context["sufficiency"]["state"],
                "before_final_sufficiency": delivery(previous)["sufficiency_snapshot"]["state"],
                "after_sufficiency": ctx["sufficiency"]["state"], "after_final_sufficiency": snapshot["state"],
                "expected_sufficiency": expected["expected_sufficiency"],
                "before_criterion_coverage": [row for row in old_rows if row["rubric_criterion_ids"]],
                "after_criteria": [
                    {field: row[field] for field in ("rubric_criterion_ids", "knowledge_status", "knowledge_components")
                     if field in row}
                    for row in actual_coverage if row["rubric_criterion_ids"]
                ],
                "retrieved_chunks": prompt["references"],
                "delivered_factual_accuracy": next(item for item in delivery(current)["result"]["criteria"]
                                                   if item["criterion_key"] == "factual_accuracy"),
            })
    return executions, controls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("before", "after", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--vision-probe", type=Path)
    parser.add_argument("--knowledge-probe", type=Path)
    args = parser.parse_args()
    before, after = map(runner.read_json, (args.before, args.after))
    truth = runner.BACKEND / "evaluation/garment_validation_v1/ground_truth"
    labels = {(row["id"], "original"): row for row in runner.read_json(truth / "expected-outcomes.json")["outcomes"]}
    labels.update({(row["id"], row["variant"]): row
                   for row in runner.read_json(truth / "knowledge-variants.json")["variants"]})
    rows, controls = compare(before, after, labels)
    summary = summarize(rows, after["quota"])
    summary.update(
        executions=len(rows),
        groq_calls=sum(row["groq_calls"] for row in rows),
        pre_review_sufficiency_matches=sum(row["pre_review_sufficiency"] == row["expected_sufficiency"] for row in rows),
        final_sufficiency_states=dict(Counter(row["final_sufficiency"] for row in rows)),
        final_knowledge_coverage=dict(Counter(row["knowledge_coverage"] for row in rows)),
        integrity_checks={name: sum(row["checks"][name] for row in rows) for name in rows[0]["checks"]},
        historical_bands_by_stage=dict(Counter(
            f"{stage['stage']}:{stage['after']['historical_tpm_band']}" for row in rows for stage in row["requests"]
        )),
    )
    knowledge_probe = []
    if args.knowledge_probe:
        for row in runner.read_json(args.knowledge_probe)["results"]:
            knowledge_probe.append({
                "case": row["case"], "variant": row["variant"],
                "criteria": assessments(row), "final_sufficiency": delivery(row)["sufficiency_snapshot"]["state"],
                "history_matches_review": row["actual"]["checks"]["history_matches_review"],
                "groq_calls": row["actual"]["performance"]["api_calls"],
            })
    runner.save_json(runner.safe_file(args.output), {
        "current_quota_verified": False, "historical_tpm_planning_value": HISTORICAL_TPM,
        "summary": summary, "executions": rows, "withheld_knowledge_controls": controls,
        "knowledge_delivery_probe": knowledge_probe,
        "conditional_vision_scenario": conditional_vision(runner.read_json(args.vision_probe), before)
        if args.vision_probe else [],
    })


if __name__ == "__main__":
    main()
