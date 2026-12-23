"""Evaluate and explain the smoke gate from saved review results."""

from __future__ import annotations


LEGACY_SMOKE_BLOCKER = "The five-case smoke test did not meet the response, scoring, rubric and usage checks."
_BLOCKING_FINDINGS = {
    "unsupported_reference_finding",
    "semantic_verification_contract_error",
    "semantic_verification_context_limit",
    "semantic_verification_scope_limit",
}


def smoke_case_checks(evaluation: dict, actual: dict) -> dict[str, bool]:
    return {
        "review delivered": bool(evaluation.get("model_review_completed")),
        "classification PASS or PARTIAL PASS": evaluation["classification"] in {"PASS", "PARTIAL PASS"},
        "composite score available": evaluation["score"] is not None,
        "factual accuracy assessable": evaluation["metrics"].get("factual_accuracy", 100) is not None,
        "no required quality adjudication": evaluation.get("quality_assessment") != "requires_adjudication",
        "evidence integrity": evaluation.get("evidence_integrity") not in {"critical_failure", "contradicted"},
        "no critical findings": not evaluation.get("critical"),
        "no blocking verification findings": _BLOCKING_FINDINGS.isdisjoint(evaluation.get("failure_types", [])),
        "rubric check": bool(actual.get("checks", {}).get("rubric")),
        "successful primary response with usage": any(
            attempt["status"] == 200 and attempt.get("response") and attempt.get("usage") is not None
            for call in actual.get("provider_trace", []) if call["stage"] == "primary"
            for attempt in call["attempts"]
        ),
    }


def assess_smoke_gate(rows: list[dict], target: float) -> dict:
    smoke = [row for row in rows if row["smoke"]]
    cases = []
    scores = [row["evaluation"]["score"] for row in smoke if row["evaluation"]["score"] is not None]
    average = sum(scores) / len(smoke) if smoke and len(scores) == len(smoke) else None
    blockers = []
    if len(smoke) != 5:
        blockers.append(f"Expected five smoke cases, found {len(smoke)}.")
    for row in smoke:
        evaluation = row["evaluation"]
        case_id = row.get("case", {}).get("id", "Smoke case")
        checks = smoke_case_checks(evaluation, row.get("actual", {}))
        passed = all(checks.values())
        cases.append({"case": case_id, "checks": checks, "passed": passed,
                      "acceptance_status": "accepted" if passed else "blocked" if row.get("actual") else "pending"})
        for label, passed in checks.items():
            if passed:
                continue
            if label == "evidence integrity":
                integrity = evaluation["evidence_integrity"]
                reasons = evaluation.get("failure_types", [])
                detail = f" ({', '.join(reasons)})" if reasons else ""
                blockers.append(f"{case_id} evidence integrity is {integrity}{detail}.")
            else:
                blockers.append(f"{case_id} failed the {label} check.")
    if average is None:
        blockers.append("A score is required for every smoke case before the average can be verified.")
    elif average < target:
        blockers.append(f"Smoke quality {average:.4f}% is below the {target}% target.")
    return {
        "passed": not blockers,
        "cases": cases,
        "planned_cases": len(smoke),
        "attempted_cases": sum(bool(row.get("actual")) for row in smoke),
        "overall_score": average,
        "overall_target": target,
        "reasons": blockers,
    }


def smoke_gate_blocker(gate: dict) -> str:
    return "The five-case smoke gate is blocked. " + " ".join(gate["reasons"])
