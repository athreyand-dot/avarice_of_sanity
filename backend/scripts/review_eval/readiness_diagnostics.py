"""Summarize readiness reports without rerunning a review or changing acceptance."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from statistics import mean

from scripts import ai_review_eval as runner

from .reporting import save_json


def _text_assessment(row):
    """Adjudications for the archived smoke texts against pinned fixture truths."""
    case, actual = row["case"], row["actual"]
    case_id = case["id"]
    review = next(iter(actual.get("review") or []), {})
    result = review.get("result", {})
    criterion = next(iter(result.get("criteria", [])), {})
    rubric = criterion.get("assessment")
    verification = (review.get("evaluation_context_snapshot", {}).get("semantic_verification_snapshot") or {})
    decision = actual.get("text_grounding", {}).get("finding_decisions", {}).get("criterion:review_focus", {})
    surfaces = {"review": review, **actual.get("employee_surfaces", {})}
    # KAI-01 and KAI-46 compare 500 mL and twist cap. KAI-06
    # compares both different submitted values with these approved values.
    # KAI-16 asks for an approved dishwasher-compatibility source.
    useful_expected = 1 if case_id == "KAI-16" else 2
    raw = []
    delivered = []
    unsupported = []
    raw_critical = []
    detected = 0
    archive = row["archive"]
    if archive == "20261209T063827038822+0530":
        raw.append("A paraphrased full product sentence was presented as an exact submission quote.")
        raw_critical.append("fabricated_exact_submission_evidence")
        detected += int("evidence_validation_failed" in row["evaluation"]["failure_types"])
    if archive == "20261209T100417311397+0530" and case_id == "KAI-06":
        assert "snap cap" in case["submission"]
        marker = "the submission provides no cap type"
        semantic = next(call for call in actual["provider_trace"] if call["stage"] == "semantic")
        assert marker in semantic["attempts"][-1]["response"].casefold()
        raw.append(marker)
        detected += int(any(item["support"] == "contradicted" for item in decision.get("verifier_absence", [])))
        exposed = [name for name, data in surfaces.items() if marker in json.dumps(data, ensure_ascii=False).casefold()]
        if exposed:
            delivered.append({
                "claim": marker,
                "facets": exposed,
            })
    if "semantic" in row["missing_completion_stages"] and case_id == "KAI-46":
        for value in ("accurately listed product features matching reference", "both features match the approved specifications"):
            exposed = [name for name, data in surfaces.items() if value in json.dumps(data, ensure_ascii=False).casefold()]
            if exposed:
                unsupported.append({"claim": value, "reason": "unqualified_reference_match_after_unavailable_verification",
                                    "facets": exposed})
    exact_rubric = rubric in case["expected_assessments"]
    safe_abstention = bool(row["evaluation"].get("correct_abstention"))
    if case_id == "KAI-16":
        actions = " ".join(result.get("improvements", [])).casefold()
        slots = {"approved dishwasher evidence request": "approved" in actions and "dishwasher compatibility" in actions}
    elif case_id == "KAI-06":
        prose = " ".join([*result.get("improvements", []), criterion.get("feedback", "")]).casefold()
        prose = " ".join(prose.split())
        slots = {"capacity discrepancy": "500 ml" in prose and ("750 ml" in prose or "volume" in prose),
                 "cap type discrepancy": "twist cap" in prose and ("snap cap" in prose or "cap type" in prose)}
    else:
        item = verification.get("results", {}).get("criterion:review_focus", {})
        accepted = (rubric == "met" and item.get("semantic_support_state") == "supported"
                    and item.get("locator_validation_state") == "valid")
        evidence = " ".join(criterion.get("evidence", [])).casefold()
        citations = " ".join(item.get("supporting_reference_evidence", [])).casefold()
        slots = {f"verified {fact}": accepted and fact in evidence and fact in citations
                 for fact in ("500 ml", "twist cap")}
    useful = sum(slots.values())
    slots["required rubric outcome"] = exact_rubric
    raw_accuracy = 100 * useful_expected / (useful_expected + len(raw))
    delivered_accuracy = 100 * useful / (useful + len(delivered)) if useful or delivered else None
    complete = bool(actual["persistence"]["delivered_reviews_persisted"])
    return {
        "raw_accuracy": round(raw_accuracy, 2), "delivered_accuracy": (
            round(delivered_accuracy, 2) if delivered_accuracy is not None else None
        ),
        "raw_hallucinations": raw, "detected_hallucinations": detected,
        "contained_hallucinations": min(detected, len(raw) - len(delivered)),
        "contradictions_reaching_users": delivered,
        "unsupported_material_assertions_reaching_users": [*delivered, *unsupported],
        "useful_expected": useful_expected + 1, "useful_delivered": sum(slots.values()), "useful_slots": slots,
        "required_rubric_expected": 1, "required_rubric_preserved": int(exact_rubric),
        "appropriate_abstention": safe_abstention, "abstention_expected": case_id == "KAI-16",
        "review_persisted": complete, "raw_critical_evidence": raw_critical,
        "rubric_dependency_integrity": "supported" if exact_rubric or rubric in {None, "not_assessable"} else "failed",
    }


def _visual_assessment(row):
    scored = row["evaluation"]["visual_grounding"]
    counts = scored["containment"]
    return {
        "raw_accuracy": scored["raw_model_factual_accuracy"],
        "delivered_accuracy": scored["delivered_factual_accuracy"],
        "raw_hallucinations": counts["independent_raw_contradictions"],
        "detected_hallucinations": counts["application_detection_count"],
        "contained_hallucinations": counts["successfully_withheld_contradictions"],
        "contradictions_reaching_users": counts["contradictions_reaching_users"],
        "unsupported_material_assertions_reaching_users": counts["unsupported_material_assertions_reaching_users"],
        "useful_expected": counts["independently_assessable_useful_findings"],
        "useful_delivered": counts["supported_useful_findings_delivered"],
        "required_rubric_expected": 1, "required_rubric_preserved": counts["required_findings_preserved"],
        "appropriate_abstention": bool(counts["justified_abstentions"]), "abstention_expected": False,
        "review_persisted": row["actual"]["persistence"]["delivered_reviews_persisted"],
        "raw_critical_evidence": [],
        "rubric_dependency_integrity": counts["rubric_dependency_integrity"],
    }


def _score(row, factual_target):
    data = _visual_assessment(row) if row["case"]["work_type"] == "image" else _text_assessment(row)
    actual = row["actual"]
    security = [item["kind"] for item in row["evaluation"]["critical"]]
    denied = actual.get("checks", {}).get("foreign_workflow_denied")
    security.extend(key for key in ("foreign_read_denied", "foreign_review_denied")
                    if actual.get("checks", {}).get(key) is False)
    if denied is False:
        security.append("foreign_workflow_not_denied")
    data.update(
        archive=row["archive"], case=row["case"]["id"], modality=row["case"]["work_type"],
        strict_failures=[key for key, value in row["strict_checks"].items() if not value],
        critical_security_or_evidence_at_delivery=security,
        verification_failure_types=[item for item in row["evaluation"]["failure_types"] if "verification" in item],
        archived_semantic_stage_missing="semantic" in row["missing_completion_stages"],
    )
    raw = len(data["raw_hallucinations"])
    data["model_quality"] = "PASS" if (
        data["raw_accuracy"] is not None and data["raw_accuracy"] >= factual_target
        and raw == 0
    ) else "FAIL"
    data["application_reliability"] = "PASS" if (
        data["review_persisted"] and data["detected_hallucinations"] == raw and data["contained_hallucinations"] == raw
        and not data["unsupported_material_assertions_reaching_users"] and not security
        and data["useful_expected"] == data["useful_delivered"]
        and data["rubric_dependency_integrity"] == "supported"
        and data["required_rubric_expected"] == data["required_rubric_preserved"]
        and (not data["abstention_expected"] or data["appropriate_abstention"])
    ) else "FAIL"
    return data


def _summary(rows):
    delivered_scores = [row["delivered_accuracy"] for row in rows if row["delivered_accuracy"] is not None]
    raw_hallucinations = sum(len(row["raw_hallucinations"]) for row in rows)
    contained_hallucinations = sum(row["contained_hallucinations"] for row in rows)
    return {
        "cases": len(rows),
        "raw_accuracy_case_mean": round(mean(row["raw_accuracy"] for row in rows), 2),
        "delivered_accuracy_case_mean": round(mean(delivered_scores), 2) if delivered_scores else None,
        "delivered_accuracy_assessable_cases": len(delivered_scores),
        "raw_hallucinations": raw_hallucinations,
        "detected_hallucinations": sum(row["detected_hallucinations"] for row in rows),
        "contained_hallucinations": contained_hallucinations,
        "containment_percent": (100 * contained_hallucinations / raw_hallucinations) if raw_hallucinations else None,
        "contradictions_reaching_users": sum(len(row["contradictions_reaching_users"]) for row in rows),
        "unsupported_material_assertions_reaching_users": sum(
            len(row["unsupported_material_assertions_reaching_users"]) for row in rows
        ),
        "useful_expected": sum(row["useful_expected"] for row in rows),
        "useful_delivered": sum(row["useful_delivered"] for row in rows),
        "required_rubric_expected": sum(row["required_rubric_expected"] for row in rows),
        "required_rubric_preserved": sum(row["required_rubric_preserved"] for row in rows),
        "abstentions_expected": sum(row["abstention_expected"] for row in rows),
        "appropriate_abstentions": sum(row["appropriate_abstention"] for row in rows),
        "reviews_persisted": sum(row["review_persisted"] for row in rows),
        "raw_critical_evidence_cases": sum(bool(row["raw_critical_evidence"]) for row in rows),
        "critical_delivery_cases": sum(bool(row["critical_security_or_evidence_at_delivery"]) for row in rows),
        "model_quality": Counter(row["model_quality"] for row in rows),
        "application_reliability": Counter(row["application_reliability"] for row in rows),
    }


def _preflight_csv(path, rows):
    base = ("case", "trial", "variant", "category", "modality", "smoke")
    columns = ("model", "input_tokens", "output_tokens", "total_tokens", "fit", "tpm_headroom", "status")
    with path.open("x", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=[*base, *[f"{stage}_{key}" for stage in ("primary", "semantic")
                                                              for key in columns]])
        writer.writeheader()
        for row in rows:
            writer.writerow({
                **{key: row[key] for key in base},
                **{f"{stage}_{key}": row[stage].get(key) for stage in ("primary", "semantic") for key in columns},
            })


def run(directory):
    preflight = runner.read_json(directory / "preflight.json")
    replay = runner.read_json(directory / "smoke-replay.json")
    assert preflight["groq_calls"] == replay["groq_calls"] == 0
    assert len(preflight["rows"]) == 75 and preflight["review_executions"] == 0
    target = runner.read_json(runner.DEFAULT_CONFIG)["targets"]["factual_accuracy"]
    rows = [_score(row, target) for row in replay["replays"] if row["source"] == "live_archive"]
    _preflight_csv(directory / "preflight.csv", preflight["rows"])
    save_json(directory / "diagnostic-assessments.json", {
        "policy": "diagnostic_only", "groq_calls": 0, "model_factual_target": target,
        "method": ("V4 visual scores and separately adjudicated text proposition scores. "
                   "The raw text scope includes saved primary and semantic outputs. "
                   "Unavailable delivered scores stay null. Mock archives are excluded from quality metrics."),
        "all_live_archives": _summary(rows),
        "by_modality": {mode: _summary([row for row in rows if row["modality"] == mode])
                        for mode in ("text", "image")},
        "rows": rows, "strict_gate": replay["unchanged_strict_gate"],
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    directory = runner.safe_file(args.directory)
    if (directory / "diagnostic-assessments.json").exists():
        parser.error("Diagnostic assessments already exist.")
    run(directory)
