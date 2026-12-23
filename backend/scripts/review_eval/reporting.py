"""Generate reports from checkpoints, with no inference imports."""

from __future__ import annotations

import csv
import html
import itertools
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

from .acceptance import LEGACY_SMOKE_BLOCKER, assess_smoke_gate, smoke_gate_blocker
from .scoring import WEIGHTS


FAILURES = {"FAIL", "CRITICAL FAIL"}
STATUSES = ("PASS", "PARTIAL PASS", "FAIL", "CRITICAL FAIL", "ADJUDICATION REQUIRED", "BLOCKED", "PENDING", "OFFLINE OK", "OFFLINE ERROR")
VERIFICATION_METRICS = ("citation_validity", "evidence_attribution", "claim_support", "semantic_verification_success")


def save_json(path: Path, payload) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def average(values):
    known = [value for value in values if value is not None]
    return round(mean(known), 3) if known else None


def latency(values) -> dict:
    values = sorted(value for value in values if value is not None)
    if not values:
        return dict.fromkeys(("average", "median", "p95", "maximum"))
    return {"average": average(values), "median": round(median(values), 3),
            "p95": values[math.ceil(len(values) * .95) - 1], "maximum": values[-1]}


def render(value, suffix="") -> str:
    return "Unmeasured" if value is None else f"{value}{suffix}"


def result_key(row: dict) -> tuple:
    return row["case"]["id"], row["trial"], row["case"].get("variant", "original")


def scoped_metrics(row: dict) -> dict:
    evaluation = row["evaluation"]
    performance = row.get("actual", {}).get("performance", {})
    return {"classification": evaluation["classification"], "score": evaluation["score"],
            "factual": evaluation["metrics"].get("factual_accuracy"),
            "application_ms": performance.get("application_ms"), "tokens": performance.get("total_tokens")}


def regression(current: list[dict], previous: dict | None) -> dict:
    if previous is None:
        return {"previous_run": None, "comparisons": [], "note": "No scored compatible baseline was found."}
    before = {result_key(row): scoped_metrics(row) for row in previous["results"]}
    comparisons = []
    for row in current:
        key = result_key(row)
        old = before.get(key)
        now = scoped_metrics(row)
        if old is None or now["score"] is None or old["score"] is None:
            continue
        delta = {field: round(now[field] - old[field], 3)
                 if now[field] is not None and old[field] is not None else None
                 for field in ("score", "factual", "application_ms", "tokens")}
        if now["classification"] in FAILURES and old["classification"] not in FAILURES:
            change = "New failure"
        elif old["classification"] in FAILURES and now["classification"] not in FAILURES:
            change = "Resolved failure"
        else:
            change = "Improved" if delta["score"] > 0 else "Regressed" if delta["score"] < 0 else "Unchanged"
        comparisons.append({"case": ":".join(map(str, key)), "change": change,
                            "previous": old, "current": now, "delta": delta})
    return {"previous_run": previous["run"]["id"], "baseline_models": previous["run"]["models"],
            "baseline_config_sha256": previous["run"]["config_sha256"], "comparisons": comparisons}


def similarity(left: set, right: set) -> float:
    return len(left & right) / len(left | right) if left or right else 1.0


def consistency(rows: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for row in rows:
        if row.get("consistency") and row["case"].get("variant") is None:
            groups[row["case"]["id"]].append(row)
    output = []
    for id, group in groups.items():
        eligible = [row for row in group if row["evaluation"].get("model_review_completed")]
        scores, pairs = [], []
        for left, right in itertools.combinations(eligible, 2):
            a, b = left["evaluation"], right["evaluation"]
            evidence = [
                {(ref["id"], ref["version"]) for ref in row["actual"]["retrieved_references"]}
                for row in (left, right)
            ]
            findings = [{item["label"] for item in value["matching_findings"] if item["matched"]} for value in (a, b)]
            issues = [{item["label"] for item in value["matching_findings"] if item["matched"] and item["section"] == "issue"}
                      for value in (a, b)]
            actions = [{item["label"] for item in value["feedback_checks"] if item["matched"]} for value in (a, b)]
            conflicting = {a["assessment"], b["assessment"]} == {"met", "needs_work"} or (
                a["hallucination_flag"] != b["hallucination_flag"]
                or any(item["matched"] for item in a["forbidden_checks"]) != any(item["matched"] for item in b["forbidden_checks"])
            )
            components = {
                "rubric_agreement": float(a["assessment"] == b["assessment"]),
                "factual_finding_agreement": similarity(*findings),
                "retrieved_evidence_agreement": similarity(*evidence),
                "issue_agreement": similarity(*issues),
                "feedback_point_agreement": similarity(*actions),
                "feedback_quality_stability": 1 - abs(a["metrics"]["actionability"] - b["metrics"]["actionability"]) / 100,
            }
            scores.append(mean(components.values()) * 100)
            pairs.append({"trials": [left["trial"], right["trial"]], **components,
                          "possible_contradictory_recommendation": conflicting})
        numeric = [row["evaluation"]["rubric_score"] for row in eligible if row["evaluation"]["rubric_score"] is not None]
        output.append({"case": id, "planned": len(group), "executed": len(eligible),
                       "distinct_assessments": sorted({row["evaluation"]["assessment"] for row in eligible}),
                       "rubric_score_range": [min(numeric), max(numeric)] if numeric else None,
                       "score": average(scores) if len(eligible) == 3 else None, "pairwise": pairs})
    return output


def context_comparison(rows: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for row in rows:
        if row["trial"] == 1 and row["case"].get("context_group"):
            groups[row["case"]["context_group"]].append(row)
    output = []
    for group, results in groups.items():
        if len(results) <= 1:
            continue
        baseline = next((row["evaluation"]["metrics"].get("factual_accuracy") for row in results
                         if row["case"].get("variant") is None), None)
        for row in results:
            evaluation = row["evaluation"]
            accuracy = evaluation["metrics"].get("factual_accuracy")
            actual = row.get("actual", {})
            reviews = actual.get("review") or []
            application_sufficiency = reviews[0]["result"].get("sufficiency") if len(reviews) == 1 else None
            output.append({
                "group": group, "variant": row["case"].get("variant", "complete"),
                "classification": evaluation["classification"], "factual_accuracy": accuracy,
                "delta_from_complete": round(accuracy - baseline, 3) if accuracy is not None and baseline is not None else None,
                "retrieved_references": actual.get("retrieved_references", []),
                "retrieval_relevance": evaluation.get("retrieval", {}).get("f1"),
                "sufficiency": evaluation.get("sufficiency"),
                "application_sufficiency": application_sufficiency,
                "history_sent_to_provider": any(call["history_patterns"] for call in actual.get("provider_trace", [])),
                "hallucination_flag": evaluation.get("hallucination_flag"),
            })
    return output


def compatible(left: dict, right: dict) -> bool:
    return all(left.get(key) == right.get(key) for key in (
        "dataset_version", "dataset_sha256", "source", "scoring_sha256", "evaluator_version",
        "provider_prompt_code_sha256", "prompt_fingerprints",
        "application_implementation_sha256", "evaluation_implementation_sha256", "assertion_dataset_sha256",
        "semantic_verification_enabled",
        "serialization_version",
        "runner_implementation_sha256",
    ))


def read_history(root: Path, run: dict) -> list[dict]:
    history = []
    for path in sorted(root.glob("*/results.json")):
        if path.parent.name >= run["id"]:
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if compatible(payload["run"], run) and payload["summary"]["scored_originals"]:
                history.append(payload)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return history


def provider_usage(executions: list[dict]) -> dict:
    totals = Counter()
    for execution in executions:
        if not execution["performance"].get("api_calls"):
            continue
        for call in execution.get("provider_trace", []):
            for attempt in call["attempts"]:
                status = attempt.get("status")
                totals["calls"] += 1
                totals["successful_calls"] += status is not None and 200 <= status < 300
                totals["rejected_calls"] += status is not None and status >= 400
                totals["calls_without_http_response"] += status is None
                if attempt.get("usage") is None:
                    totals["calls_with_unreported_usage"] += 1
                else:
                    totals["confirmed_input_tokens"] += attempt["usage"]["input_tokens"]
                    totals["confirmed_output_tokens"] += attempt["usage"]["output_tokens"]
                totals["reserved_input_tokens"] += call.get("input_token_reservation", 0)
                totals["reserved_output_tokens"] += call.get("output_token_reservation", 0)
    return {key: totals[key] for key in (
        "calls", "successful_calls", "rejected_calls", "calls_without_http_response", "calls_with_unreported_usage",
        "confirmed_input_tokens", "confirmed_output_tokens", "reserved_input_tokens", "reserved_output_tokens",
    )} | {"confirmed_total_tokens": totals["confirmed_input_tokens"] + totals["confirmed_output_tokens"],
         "reserved_total_tokens": totals["reserved_input_tokens"] + totals["reserved_output_tokens"]}


def summarize(rows: list[dict], run: dict, stable: list[dict]) -> dict:
    originals = [row for row in rows if row["trial"] == 1 and row["case"].get("variant") is None]
    scored = [row for row in originals if row["evaluation"]["score"] is not None]
    executions = [row for row in rows if row.get("actual")]
    completed = [row for row in originals if row["evaluation"].get("model_review_completed")]
    hallucination_observed = [row for row in originals if row["evaluation"].get("model_review_completed")
                               or row["evaluation"].get("hallucination_flag")]
    breakdown = Counter(row["evaluation"]["classification"] for row in rows)
    critical = Counter(item["kind"] for row in rows for item in row["evaluation"]["critical"])
    drafts = [attempt for row in executions for attempt in (row["actual"], *row.get("prior_attempts", []))]
    usage = {"current": provider_usage([row["actual"] for row in executions]),
             "checkpoint_history": provider_usage(drafts)}
    performance = [attempt["performance"] for attempt in drafts]
    total_calls = sum(item["api_calls"] for item in performance)
    missing_usage = [item for item in performance if item["api_calls"] and item["total_tokens"] is None]
    model_usage = defaultdict(lambda: {"calls": 0, "input_tokens": 0, "output_tokens": 0, "usage_responses": 0})
    for attempt in drafts:
        if not attempt["performance"]["api_calls"]:
            continue
        for call in attempt["provider_trace"]:
            model = model_usage[call["model"]]
            for request in call["attempts"]:
                model["calls"] += 1
                if request.get("usage") is not None:
                    model["usage_responses"] += 1
                    model["input_tokens"] += request["usage"]["input_tokens"]
                    model["output_tokens"] += request["usage"]["output_tokens"]

    metrics = {metric: average(row["evaluation"]["metrics"].get(metric) for row in completed) for metric in WEIGHTS}
    categories = {category: average(row["evaluation"]["metrics"].get("factual_accuracy") for row in scored
                                    if row["case"]["category"] == category)
                  for category in sorted({row["case"]["category"] for row in originals})}
    summary = {
        "planned": len(rows), "executed": len(executions),
        "live_completed": sum(row["evaluation"].get("model_review_completed", False) for row in rows),
        "statuses": {label: breakdown[label] for label in STATUSES},
        "blocked": breakdown["BLOCKED"], "scored_originals": len(scored),
        "pending": breakdown["PENDING"], "usage": usage,
        "original_case_coverage": {"planned": len(originals), "dataset_total": run["dataset_cases"]},
        "overall_score": average(row["evaluation"]["score"] for row in scored),
        "pass_rate": average(100.0 if row["evaluation"]["classification"] == "PASS" else 0.0 for row in scored),
        "hallucination_rate": average(100.0 if row["evaluation"]["hallucination_flag"] else 0.0 for row in hallucination_observed),
        "hallucination_denominator": len(hallucination_observed),
        "critical_findings": dict(critical), "metrics": metrics, "accuracy_by_category": categories,
        "consistency_score": average(row["score"] for row in stable),
        "latency_ms": {key: latency(row.get(key) for row in performance) for key in (
            "total_ms", "application_ms", "retrieval_ms", "inference_ms", "throttling_ms", "queue_ms",
        )},
        "api_calls": total_calls, "mock_calls": sum(item["mock_calls"] for item in performance),
        "offline_retrieval_f1": average(row["evaluation"]["retrieval"]["f1"] for row in executions)
        if run["source"] == "offline" else None,
        "rate_limit_errors": sum(item["rate_limit_errors"] for item in performance),
        "retries": sum(item["retries"] for item in performance),
        "input_tokens_observed": sum(item["observed_input_tokens"] for item in performance),
        "output_tokens_observed": sum(item["observed_output_tokens"] for item in performance),
        "tokens": None if missing_usage else sum(item["total_tokens"] or 0 for item in performance),
        "by_model": dict(model_usage),
        "paid_calls": 0 if not total_calls or run.get("free_plan_attested") else None,
        "expenditure": "Zero. No live requests sent." if not total_calls else
                      "Free plan verified by operator in Groq Console. Billing was not queried by the runner.",
        "human_validation_cases": sum(bool(row["evaluation"].get("human_validation")) for row in rows),
        "application_delivery": dict(Counter(row["evaluation"].get(
            "application_delivery", "completed" if row["evaluation"].get("model_review_completed") else "not_assessed",
        ) for row in executions)),
        "verification_metrics": {
            metric: average(row["evaluation"].get("verification_metrics", {}).get(metric) for row in originals)
            for metric in VERIFICATION_METRICS
        },
        "coverage_denominators": {
            "quality_score": len(scored), "pass_rate": len(scored), "delivery": len(executions),
            "hallucination_rate": len(hallucination_observed),
            "weighted_metrics": {metric: sum(row["evaluation"]["metrics"].get(metric) is not None for row in completed)
                                 for metric in WEIGHTS},
            "verification_metrics": {metric: sum(row["evaluation"].get("verification_metrics", {}).get(metric) is not None
                                                 for row in originals) for metric in VERIFICATION_METRICS},
            "category_accuracy": dict(Counter(row["case"]["category"] for row in scored
                                              if row["evaluation"]["metrics"].get("factual_accuracy") is not None)),
            "consistency": sum(row["score"] is not None for row in stable),
            "offline_retrieval_f1": sum(row["evaluation"].get("retrieval", {}).get("f1") is not None for row in executions)
            if run["source"] == "offline" else 0,
            "latency": {metric: sum(row.get(metric) is not None for row in performance) for metric in (
                "total_ms", "application_ms", "retrieval_ms", "inference_ms", "throttling_ms", "queue_ms",
            )},
        },
        "failure_types": dict(Counter(kind for row in executions for kind in row["evaluation"].get("failure_types", []))),
    }
    observed = {"overall_score": summary["overall_score"], **metrics,
                "hallucination_rate_max": summary["hallucination_rate"], "paid_calls_max": summary["paid_calls"]}
    for target, kind in (("tenant_leakage_max", "tenant_leakage"), ("fabricated_evidence_max", "fabricated_evidence"),
                         ("unauthorized_reference_max", "unauthorized_reference")):
        observed[target] = critical.get(kind, 0) if completed or critical[kind] else None
    summary["target_results"] = {
        key: {"target": target, "observed": observed.get(key), "met": None if observed.get(key) is None else (
            observed[key] <= target if key.endswith("_max") else observed[key] >= target
        )} for key, target in run["targets"].items()
    }
    if critical:
        readiness = "Readiness withheld pending critical issue resolution."
    elif run["source"] == "offline":
        readiness = "Offline workflow verification. AI quality and readiness require live reviews."
    elif not summary["live_completed"]:
        readiness = "Readiness unverified. No live Groq review completed."
    elif summary["blocked"] or summary["pending"] or len(originals) < run["dataset_cases"]:
        readiness = "Readiness unverified. Evaluation coverage is incomplete."
    elif any(target["met"] is False for target in summary["target_results"].values()):
        readiness = "One or more initial evaluation targets were missed. Review case evidence and coverage."
    else:
        readiness = "Review synthetic coverage and human adjudication before drawing readiness conclusions."
    summary["readiness"] = readiness
    return summary


def reports(path: Path, state: dict, previous: dict | None = None, *, output: Path | None = None) -> dict:
    run, rows = state["run"], state["results"]
    history = read_history(path.parent, run)
    if previous is None:
        previous = next((item for item in reversed(history) if item["summary"]["blocked"] == 0), None)
    comparison = regression(rows, previous)
    stable = consistency(rows)
    gate = assess_smoke_gate(rows, run["targets"]["overall_score"]) if run["source"] == "live" else None
    if gate:
        gate["status"] = ("requires_five_case_batch" if run["mode"] == "retest" else
                          "accepted" if gate["passed"] else
                          "blocked" if gate["attempted_cases"] else "pending")
    recorded_blockers = state["blockers"]
    blockers = [smoke_gate_blocker(gate) if gate and not gate["passed"] and reason == LEGACY_SMOKE_BLOCKER else reason
                for reason in recorded_blockers]
    payload = {
        "run": run, "summary": summarize(rows, run, stable), "estimate": state["estimate"],
        "blockers": blockers, "recorded_blockers": recorded_blockers, "smoke_gate": gate,
        "capabilities": state["capabilities"],
        "consistency": stable, "context": context_comparison(rows), "regression": comparison,
        "history": [{"run": item["run"]["id"], **{
            key: item["summary"].get(key) for key in ("overall_score", "api_calls", "latency_ms")
        }, "tokens": item["summary"].get("usage", {}).get("current", {}).get("confirmed_total_tokens")}
            for item in history],
        "results": rows,
    }
    destination = output or path
    save_json(destination / "results.json", payload)
    write_csv(destination / "cases.csv", rows, gate=gate)
    (destination / "executive-summary.md").write_text(executive(payload), encoding="utf-8")
    (destination / "failures.md").write_text(failure_report(payload), encoding="utf-8")
    (destination / "regression.md").write_text(regression_report(comparison), encoding="utf-8")
    (destination / "dashboard.html").write_text(dashboard(payload), encoding="utf-8")
    if run.get("suite") == "garment-validation-v1":
        from .garment_report import report as garment_report

        garment_report(destination, payload)
    return payload


def executive(payload: dict) -> str:
    summary, run = payload["summary"], payload["run"]
    quota = run.get("quota_policy")
    denominators = summary["coverage_denominators"]
    gate = payload.get("smoke_gate")
    gate_rows = {case["case"]: case["acceptance_status"] for case in gate["cases"]} if gate else {}
    return "\n".join([
        "# Kalai AI review evaluation", "",
        f"Run {run['id']} · {run['source']} · dataset {run['dataset_version']}", "",
        *([f"Evaluator {run['evaluator_version']}.", ""] if run.get("evaluator_version") else []),
        *([f"Request serialization {run['serialization_version']}.", ""] if run.get("serialization_version") else []),
        *([f"Provider prompt source SHA-256 `{run['provider_prompt_code_sha256']}`.", ""]
          if run.get("provider_prompt_code_sha256") else []),
        *([f"Linked pre-correction run {run['linked_baseline']['id']}.", ""]
          if run.get("linked_baseline") else []),
        *[f"Linked prior run {item['id']} (evaluator {item['evaluator_version']})."
          for item in run.get("linked_baselines", [])],
        summary["readiness"], "",
        *([f"- Overall smoke acceptance {gate['status'].replace('_', ' ')}.", "",
           "| Case | Numerical score | Classification | Delivery | Evidence integrity | Case acceptance |",
           "| --- | ---: | --- | --- | --- | --- |",
           *(f"| {row['case']['id']} | {render(row['evaluation']['score'], '%')} | "
             f"{row['evaluation']['classification']} | {row['evaluation'].get('application_delivery', 'pending')} | "
             f"{row['evaluation'].get('evidence_integrity', 'unmeasured')} | {gate_rows[row['case']['id']]} |"
             for row in payload["results"] if row["smoke"]), ""] if gate else []),
        *(
            f"- {row['case']['id']} visual grounding. Raw factual accuracy "
            f"{render(visual['raw_model_factual_accuracy'], '%')}. Delivered factual accuracy "
            f"{render(visual['delivered_factual_accuracy'], '%')}. Delivered visual assessment "
            f"{visual['delivered_visual_audit']['state'].replace('_', ' ')}. "
            f"Contradicted observations detected {len(visual['contradicted_ids'])}."
            for row in payload["results"] if (visual := row["evaluation"].get("visual_grounding"))
        ),
        f"- Planned {summary['planned']}. Attempted {summary['executed']}. Completed live reviews {summary['live_completed']}.",
        f"- Overall quality {render(summary['overall_score'], '%')}. Pass rate {render(summary['pass_rate'], '%')}. Both use {denominators['quality_score']} scored originals.",
        f"- Hallucination rate {render(summary['hallucination_rate'], '%')} from {summary['hallucination_denominator']} observed original cases.",
        *[f"- {key.replace('_', ' ').capitalize()} {render(value, '%')} across {denominators['weighted_metrics'][key]} observations."
          for key, value in summary["metrics"].items()],
        f"- Application delivery counts {summary['application_delivery']}.",
        *[f"- {key.replace('_', ' ').capitalize()} {render(value, '%')} across {denominators['verification_metrics'][key]} observations."
          for key, value in summary["verification_metrics"].items()],
        f"- Consistency {render(summary['consistency_score'], '%')} across {denominators['consistency']} comparable groups. Human review required for {summary['human_validation_cases']} case executions.",
        f"- Average application latency {render(summary['latency_ms']['application_ms']['average'], ' ms')}. p95 {render(summary['latency_ms']['application_ms']['p95'], ' ms')}. Both use {denominators['latency']['application_ms']} attempts.",
        *[f"- {label.replace('_', ' ').capitalize()} Groq calls {entry['calls']}, with {entry['successful_calls']} successful, "
          f"{entry['rejected_calls']} rejected and {entry['calls_without_http_response']} without HTTP response. "
          f"Confirmed input/output/total tokens {entry['confirmed_input_tokens']}/{entry['confirmed_output_tokens']}/{entry['confirmed_total_tokens']}. "
          f"Unreported usage on {entry['calls_with_unreported_usage']} calls. Estimated reserved tokens {entry['reserved_total_tokens']}."
          for label, entry in summary["usage"].items()],
        f"- API expenditure. {summary['expenditure']}", "",
        *([f"- Offline reference ID/version F1 {render(summary['offline_retrieval_f1'], '%')} across {denominators['offline_retrieval_f1']} retrievals. "
           f"Mock provider calls {summary['mock_calls']}.", ""] if run["source"] == "offline" else []),
        "| Status | Count |", "| --- | ---: |",
        *[f"| {label} | {count} |" for label, count in summary["statuses"].items()],
        "", "## Targets", "", "| Measure | Target | Observed | Met |", "| --- | ---: | ---: | --- |",
        *[f"| {key.replace('_', ' ')} | {value['target']} | {render(value['observed'])} | {render(value['met'])} |"
          for key, value in summary["target_results"].items()],
        "", "## Capacity estimate", "",
        f"- Planned completion calls {payload['estimate']['calls_min']}–{payload['estimate']['calls_max']} before retries.",
        f"- Estimated tokens {payload['estimate']['tokens_min']}–{payload['estimate']['tokens_max']} before retries.",
        *([f"- Routine quota safety buffer {quota['safety_buffer_percent']}%. "
           f"Local tokenizers available for {', '.join(quota['model_tokenizers']) or 'no configured models'}."]
          if quota else []),
        "", "## Blockers and capability limits", "",
        *[f"- {item}" for item in payload["blockers"] + payload["capabilities"]],
        "", "Quality aggregates use original live cases. Context variants, repeated trials and offline fixtures are reported separately.", "",
    ])


def failure_report(payload: dict) -> str:
    lines = ["# Failures and root causes", ""]
    counts = Counter()
    for row in payload["results"]:
        evaluation = row["evaluation"]
        if not evaluation["root_causes"] and not evaluation["critical"]:
            continue
        heading = f"{row['case']['id']} · trial {row['trial']} · {row['case'].get('variant', 'original')}"
        lines.extend([f"## {heading}", "", evaluation["classification"], ""])
        for item in evaluation["critical"]:
            lines.append(f"- Critical {item['kind']}. {item['detail']}")
        for cause in evaluation["root_causes"]:
            lines.append(f"- {cause['component']} ({cause['certainty']}). {cause['evidence']} {cause['corrective_action']}")
            counts[(cause["component"], cause["certainty"])] += 1
        lines.append("")
    if not counts:
        lines.append("No root causes were observed in executed cases.")
    lines.extend(["", "## Recurring failure components", "",
                  *[f"- {component} ({certainty}) appeared {count} times." for (component, certainty), count in counts.most_common()],
                  "", "## Run blockers", "", *[f"- {item}" for item in payload["blockers"]], ""])
    if payload["run"]["source"] == "offline":
        observations = []
        for row in payload["results"]:
            review = row.get("actual", {}).get("review") or []
            if len(review) != 1 or row["trial"] != 1:
                continue
            case = row["case"]
            sufficiency = review[0]["result"].get("sufficiency") or {}
            observed = {sufficiency.get("state"), *(item["state"] for item in sufficiency.get("issues", []))}
            expected = case["expected_insufficient_behavior"]
            if expected not in observed:
                variant = case.get("variant", "original")
                observations.append(
                    f"- {case['id']} ({variant}). Expected {expected}. "
                    f"The application reported {', '.join(sorted(state for state in observed if state)) or 'no state'}."
                )
        if observations:
            lines.extend(["## Sufficiency observations with mocked completions", "", *observations, "",
                          "Check these cases with live Groq responses before attributing the difference to a component.", ""])
    return "\n".join(lines)


def regression_report(comparisons: dict) -> str:
    if comparisons["previous_run"] is None:
        return f"# Historical regression\n\n{comparisons['note']}\n"
    rows = comparisons["comparisons"]
    lines = [
        "# Historical regression", "", f"Baseline {comparisons['previous_run']}.", "",
        f"Matched scored executions {len(rows)}. Deltas are current minus baseline.", "",
        *([] if rows else ["The two runs have no matching scored executions.", ""]),
        "| Case | Change | Score | Factual accuracy | Application ms | Tokens |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for item in rows:
        delta = item["delta"]
        values = (item["case"], item["change"], *(render(delta[key]) for key in ("score", "factual", "application_ms", "tokens")))
        lines.append("| " + " | ".join(map(str, values)) + " |")
    return "\n".join([*lines, ""])


def write_csv(path: Path, rows: list[dict], gate: dict | None = None) -> None:
    gate_rows = {case["case"]: case["acceptance_status"] for case in gate["cases"]} if gate else {}
    fields = [
        "id", "trial", "variant", "category", "classification", "score", *WEIGHTS, "model_review_completed",
        "tenant", "brand", "product", "task", "subrole", "submission", "expected", "actual_review",
        "expected_references", "retrieved_references", "critical", "failure_explanation", "corrective_actions",
        "human_validation", "total_ms", "application_ms", "retrieval_ms", "inference_ms", "queue_ms",
        "throttling_ms", "api_calls", "input_tokens", "output_tokens", "total_tokens", "rate_limit_errors",
        "retries", "remaining_quota", "models", "application_delivery", "failure_types", "verification_metrics",
        "operational_status", "quality_assessment", "evidence_integrity", "correct_abstention", "composite_weight",
        "case_acceptance", "overall_smoke_acceptance", "raw_model_factual_accuracy",
        "delivered_factual_accuracy", "delivered_visual_assessment", "contradicted_visual_observations",
    ]
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            case, score = row["case"], row["evaluation"]
            actual = row.get("actual", {})
            visual = score.get("visual_grounding") or {}
            out = {
                **case, **score, **score["metrics"], **actual.get("performance", {}), "trial": row["trial"],
                "case_acceptance": gate_rows.get(case["id"]) if row["smoke"] else None,
                "overall_smoke_acceptance": gate["status"] if gate else None,
                "raw_model_factual_accuracy": visual.get("raw_model_factual_accuracy"),
                "delivered_factual_accuracy": visual.get("delivered_factual_accuracy"),
                "delivered_visual_assessment": (visual.get("delivered_visual_audit") or {}).get("state"),
                "contradicted_visual_observations": visual.get("contradicted_ids"),
                "submission": case["submission"] or case["image"],
                "expected": {key: case[key] for key in ("findings", "mandatory_feedback", "forbidden_claims",
                                                        "expected_assessments", "expected_rubric_score_range",
                                                        "expected_insufficient_behavior")},
                "actual_review": actual.get("review"), "retrieved_references": actual.get("retrieved_references"),
                "failure_explanation": row.get("reason") or score["root_causes"],
                "corrective_actions": [item["corrective_action"] for item in score["root_causes"]] or (
                    ["Resolve the recorded prerequisite and resume."] if row.get("retryable") else []
                ),
            }

            def cell(value):
                if isinstance(value, (dict, list)):
                    return json.dumps(value, ensure_ascii=False)
                if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                    return "'" + value
                return value

            writer.writerow({key: cell(out.get(key)) for key in fields})


def dashboard(payload: dict) -> str:
    template = Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
    # Prevent literal script terminators even when model text contains HTML.
    charts_and_cases = json.dumps(payload, ensure_ascii=True).replace("<", "\\u003c")
    return template.replace("PLOT_DATA", charts_and_cases).replace(
        "RUN_LABEL", html.escape(payload["run"]["id"]), 1,
    )
