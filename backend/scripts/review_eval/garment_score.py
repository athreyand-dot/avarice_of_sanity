"""Score bounded garment assertions and keep unreviewed judgements explicit."""

from __future__ import annotations

import re

from . import claims, scoring as v2, scoring_v3 as v3, scoring_v4 as v4
from .scoring_v1 import ASSESSMENT_SCORES, WEIGHTS, percentage, trace_responses


def text_checks(case, result, primary, approved, grounding, positive_findings=v4.positive_findings,
                forbidden_checker=v3._forbidden):
    feedback = result["strengths"] + [item["feedback"] for item in result["criteria"] if item["assessment"] == "met"]
    findings = [v2._check(rule, v2._matching(feedback, rule), evidence="affirmative_feedback")
                if rule["section"] == "positive" else v2._check(rule, []) for rule in case["findings"]]
    comparison = case["labels"].get("comparison")
    findings = positive_findings(case, result, "factual_accuracy", findings, [],
                                   grounding or {"findings": {}, "reference_state": "unverified"})
    if comparison:
        findings = [item for item in findings if item["section"] != "issue"]
        findings += claims.assert_comparisons(case, result, primary, approved, "factual_accuracy", [comparison])
        field = comparison["property"][0]
        wrongly_missing = [text for text in result["mistakes"] if v2.matches(text, field) and
                           re.search(r"\b(?:missing|omitted|not provided|not specified)\b", text, re.I)
                           and not re.search(r"\b(?:correct|approved|accurate)\b", text, re.I)]
        findings.append(v2._check({"label": f"Recognize {field} is present", "section": "issue"},
                                  [] if wrongly_missing else [comparison["observed"][0]], evidence="exact_submission"))
    else:
        findings = claims.contextual_issue_checks(result, findings)
    forbidden = forbidden_checker(case, result, {})
    return findings, forbidden


def score_case(case, actual, manifest, thresholds, *, live, evaluator=None):
    """Score with the archived v4 fact recovery unless a later evaluator module is supplied."""
    positive = evaluator.positive_findings_for(actual) if evaluator is not None else v4.positive_findings
    forbidden_checker = getattr(evaluator, "forbidden", v3._forbidden)
    baseline = v2.score_case(case, actual, manifest, thresholds, live=False)
    if evaluator is not None:
        baseline["evaluator_version"] = evaluator.VERSION
    if not live:
        approved = v2._approved(case, actual)
        critical, _ = v2._evidence_audit(case, actual, approved, {})
        if critical or baseline["retrieval"]["missing"] or baseline["retrieval"]["unexpected"]:
            baseline.update(classification="OFFLINE ERROR", critical=critical)
        return baseline

    primary = next((raw for _, raw in trace_responses(actual, "primary")), {})
    reviews = actual.get("review") or []
    review = reviews[0] if len(reviews) == 1 else {}
    result = review.get("result")
    approved = v2._approved(case, actual)
    critical, problems = v2._evidence_audit(case, actual, approved, primary)
    problems = set(problems) | set(baseline["failure_types"])
    persisted = actual.get("persistence", {}).get("delivered_reviews_persisted")
    delivered = bool(result and primary and persisted and actual["http"].get("review") == 200)
    snapshot = (review.get("evaluation_context_snapshot") or {}).get("semantic_verification_snapshot") or {}
    operational = v3._operational_status(actual, delivered, snapshot)
    if operational["failure"]:
        problems.add(operational["failure"])
    baseline.update(operational_status=operational, application_delivery=operational["application_delivery"],
                    model_review_completed=delivered, critical=critical)
    empty = dict(strengths=[], mistakes=[], improvements=[], criteria=[])
    raw_forbidden = forbidden_checker(case, empty, primary) if primary else []
    raw_hallucination = any(row["matched"] for row in raw_forbidden) if case["forbidden_claims"] and primary else None
    baseline["garment_diagnostics"] = {"raw_labeled_hallucination": raw_hallucination}
    for row in raw_forbidden:
        if row["matched"] and row.get("critical"):
            critical.append({"kind": row["critical"], "detail": row["label"], "excerpts": row["excerpts"]})
    if not delivered:
        baseline.update(quality_assessment="unavailable",
                        evidence_integrity="critical_failure" if critical else "unverified",
                        classification="CRITICAL FAIL" if critical else
                        "BLOCKED" if operational["application_delivery"] == "blocked" else "FAIL")
        return v3._finish(baseline, problems)

    metrics = baseline["metrics"]
    expected = case["labels"]["expected_rubric_outcomes"]
    states = {item["criterion_key"]: item["assessment"] for item in result["criteria"]}
    raw_states = {item["criterion_key"]: item["assessment"] for item in primary["criteria"]}
    weights = manifest["weights"][case["work_type"]]
    rubric_accuracy = sum(weights[key] for key in expected if states.get(key) == expected[key])
    scope = actual["checks"]
    identity = {key: bool(scope.get(key) and scope.get(f"review_{key}")) for key in ("product", "brand")}
    reading = [line for line in v2._sentences(result["strengths"] + result["mistakes"] + result["improvements"] +
                                             [item["feedback"] for item in result["criteria"]])]
    clarity = percentage(bool(0 < len(re.findall(r"\b[\w'-]+\b", sentence)) <= 18) for sentence in reading)
    sufficiency = result.get("sufficiency", {})
    actual_states = {sufficiency.get("state"), *(row["state"] for row in sufficiency.get("issues", []))} - {None}
    expected_state = case["expected_insufficient_behavior"]
    absent = expected_state != "sufficient"
    gap_keys = [key for key in expected if key in ("visual_accuracy", "factual_accuracy", "mandatory_information")
                and expected[key] in {"not_assessable", "partial", "needs_work"}]
    correct_abstention = expected_state in actual_states and all(states.get(key) == expected[key] for key in gap_keys)
    ground, grounding = v3._grounding(case, approved, review, actual, absent and correct_abstention)
    if ground == 0 and grounding["reference_state"] == "unsupported":
        problems.add("unsupported_reference_finding")
    actions = v4.action_checks(case, result, {"comparisons": [case["labels"]["comparison"]]
                                               if "comparison" in case["labels"] else []}, False)
    visual = case["work_type"] == "image"
    if visual:
        findings, forbidden, raw_findings = [], [], []
    else:
        findings, forbidden = text_checks(case, result, primary, approved, grounding, positive, forbidden_checker)
        if case.get("variant") in {"absent", "limited"}:
            findings = [v2._check({"label": "Limit conclusions to available product knowledge", "section": "issue"},
                                  [expected_state] if correct_abstention else [], evidence="scoped_abstention")]
        raw_review = {**empty, **{key: primary.get(key, []) for key in empty}, "reference_ids": primary.get("reference_ids", [])}
        raw_findings, _ = text_checks(case, raw_review, primary, approved, {}, positive, forbidden_checker)
    relevant = [row for row in actions if row["applicable"]]
    unnecessary = not case["mandatory_feedback"] and bool(
        result["mistakes"] or [line for line in result["improvements"] if not re.match(r"^\s*(keep|retain|preserve)\b", line, re.I)]
    )
    delivered_hallucination = any(item["matched"] for item in forbidden) if forbidden else None
    ambiguous = [row["label"] for row in [*findings, *forbidden, *relevant, *raw_forbidden]
                 if row.get("requires_adjudication")]
    if visual:
        ambiguous.append("Independently review garment identity, semantic observations, corrective feedback and withheld findings against the saved raster.")
    bounded_accuracy = percentage([item["matched"] for item in findings] + [not item["matched"] for item in forbidden]) if findings else None
    raw_accuracy = percentage([item["matched"] for item in raw_findings] +
                              [not item["matched"] for item in raw_forbidden]) if raw_findings else None
    if case.get("variant") in {"absent", "limited"}:
        raw_accuracy = None
    metrics.update(
        factual_accuracy=None if ambiguous else bounded_accuracy, reference_grounding=ground,
        rubric_adherence=rubric_accuracy if scope.get("rubric") and set(states) == set(expected) else 0,
        retrieval_relevance=baseline["retrieval"]["f1"], product_brand_accuracy=percentage(identity.values()),
        task_subrole_relevance=percentage(scope.get(key, False) for key in ("task", "subrole", "review_task", "review_subrole")),
        actionability=percentage(row["matched"] for row in relevant) if relevant else percentage([not unnecessary]),
        clarity=clarity if reading else 0, completeness=percentage([bool(result["strengths"]), set(states) == set(expected)]),
    )
    active = {key: weight for key, weight in WEIGHTS.items() if metrics[key] is not None}
    score = None if ambiguous else round(sum(metrics[key] * weight for key, weight in active.items()) / sum(active.values()), 4)
    audit = actual.get("visual_grounding") or {}
    contradicted = [key for key, verdict in audit.get("observations", {}).items() if verdict == "contradicted"]
    withheld = audit.get("withheld_findings", [])
    has_contradiction = bool(contradicted or any(row.get("contradiction_in_finding") for row in withheld))
    if has_contradiction:
        problems.add("visual_factual_error")
    if ambiguous:
        problems.add("evaluation_requires_adjudication")
    if any(not row["matched"] and not row["requires_adjudication"] for row in relevant) or unnecessary:
        problems.add("feedback_requirement_unmet")
    useful = any(row["matched"] and row["section"] == "positive" for row in findings) if findings else None
    feedback_available = bool(result["strengths"] or result["mistakes"] or result["improvements"] or
                              any(state != "not_assessable" for state in states.values()))
    focus = "visual_accuracy" if visual else "factual_accuracy"
    baseline.update(
        classification="CRITICAL FAIL" if critical else "FAIL" if has_contradiction or snapshot.get("status") == "failed"
        else "ADJUDICATION REQUIRED" if ambiguous else "PASS" if score >= thresholds["pass"]
        else "PARTIAL PASS" if score >= thresholds["partial_pass"] else "FAIL",
        score=score, assessment=states.get(focus), rubric_score=ASSESSMENT_SCORES.get(states.get(focus)),
        quality_assessment="requires_adjudication" if ambiguous else "assessed",
        evidence_integrity="critical_failure" if critical else "contradicted" if has_contradiction else "no_critical_findings",
        matching_findings=findings, forbidden_checks=forbidden, feedback_checks=actions,
        sufficiency={"expected": expected_state, "actual": sorted(actual_states)}, correct_abstention=correct_abstention if absent else None,
        verification_metrics=grounding["diagnostics"], grounding=grounding, human_validation=ambiguous,
        garment_diagnostics={
            "raw_labeled_factual_accuracy": raw_accuracy, "delivered_labeled_factual_accuracy": bounded_accuracy,
            "raw_labeled_hallucination": raw_hallucination, "delivered_labeled_hallucination": delivered_hallucination,
            "product_identification": identity["product"], "brand_identification": identity["brand"],
            "reference_id_match": {row["id"] for row in actual["retrieved_references"]} ==
                                  {row["id"] for row in case["expected_references"]},
            "reference_version_match": not baseline["retrieval"]["missing"] and not baseline["retrieval"]["unexpected"],
            "independent_labeled_finding_preserved": useful, "useful_delivery_proxy": feedback_available,
            "required_rubric_findings_preserved": {key: states.get(key) == state for key, state in expected.items()
                                                 if state in {"needs_work", "partial"}},
            "raw_rubric": raw_states, "delivered_rubric": states, "application_detected_visual_contradictions": contradicted,
            "application_withheld_findings": withheld,
        },
    )
    if evaluator is not None:
        baseline["garment_diagnostics"]["delivered_fact_decisions"] = evaluator.fact_summary(findings)
    return v3._finish(baseline, problems)
