"""Kalai evaluator v3. The saved v2 evaluator remains importable for reproduction."""

from __future__ import annotations

import re

from . import claims, scoring as v2
from .scoring_v1 import ASSESSMENT_SCORES, WEIGHTS, expected_pairs, percentage, root, trace_responses

VERSION = "kalai-review-evaluator-v3"
_ABSTENTION = {"missing_authoritative_knowledge", "missing_submission_information", "conflicting_requirements",
               "stale_reference", "unavailable_reference", "ambiguous"}
_REPORTED = re.compile(r"\b(?:draft|submission|listing|copy)\s+(?:says?|claims?|lists?|states?)\b", re.I)
_CLAUSE = re.compile(r"[;.!?\n]+(?:\s|$)|,?\s+\b(?:but|however|although|yet)\b\s*|"
                     r"\s+and\s+(?=(?:it |the |this |does |is |has |can |never |cannot ))", re.I)
_NEGATED = re.compile(r"\b(?:not|never|no|cannot|can't|incorrect|wrong|instead of|rather than|"
                      r"reject\w*|remove\w*|avoid\w*|unverified|unconfirmed|unsupported|replace)\b")
_NEGATED_AFTER = re.compile(r"^\s*(?:is|are|was|were|would be)?\s*(?:not\b|incorrect\b|wrong\b|"
                            r"unverified\b|unsupported\b|does not match\b)")
_UNCERTAIN = re.compile(r"\b(?:might|may|could be|possibly|maybe|appears?|seems?)\b", re.I)


def _operational_status(actual: dict, delivered: bool, snapshot: dict) -> dict:
    calls = actual.get("provider_trace", [])
    wire = [attempt for call in calls for attempt in call["attempts"]]
    last = wire[-1] if wire else {}
    http = actual["http"].get("review")
    error = (actual.get("http_errors") or {}).get("review")
    kind = (last.get("provider_error") or {}).get("kind")
    if kind is None and last.get("status") in {400, 401, 403, 404, 413, 422, 429}:
        kind = {400: "request_validation", 401: "authentication", 403: "permission",
                404: "model_or_endpoint_unavailable", 413: "request_too_large",
                422: "request_validation", 429: "rate_limit"}[last["status"]]
    if last.get("transport_error"):
        kind = "transport_error"
    if last.get("status", 0) is not None and last.get("status", 0) >= 500:
        kind = "service_error"
    if actual.get("quota_status") == "request_exceeds_model_limit":
        failure = "request_exceeds_model_limit"
    elif actual.get("interrupted"):
        failure = "quota_or_execution_interrupted"
    elif error == "AI review response failed schema validation":
        failure = "primary_response_schema_rejected"
    elif error == "AI review failed evidence validation":
        failure = "evidence_validation_failed"
    elif actual.get("application_error") == "persistence_failure":
        failure = "application_persistence_failed"
    elif snapshot.get("status") == "failed":
        failure = snapshot.get("reason") or "semantic_verification_failed"
    elif delivered:
        failure = None
    elif kind:
        failure = f"upstream_{kind}"
    elif http == 503 and last.get("status") == 200:
        failure = "upstream_200_local_processing_failure"
    else:
        failure = "application_review_failed"
    return {"failure": failure, "provider_outcome": kind or ("completed" if last.get("status") == 200 else "not_observed"),
            "last_upstream_http": last.get("status"), "application_http": http,
            "application_delivery": "completed" if delivered else "blocked" if actual.get("interrupted") or kind in {
                "authentication", "permission", "model_or_endpoint_unavailable", "rate_limit", "transport_error", "service_error",
            } else "failed"}


def _forbidden(case: dict, result: dict, primary: dict) -> list[dict]:
    raw_criteria = primary.get("criteria", [])
    feedback = result["strengths"] + result["mistakes"] + result["improvements"] + [
        item["feedback"] for item in result["criteria"]
    ]
    for name in ("strengths", "mistakes", "improvements", "visible_details"):
        feedback.extend(item if isinstance(item, str) else item.get("text", item.get("detail", ""))
                        for item in primary.get(name, []) if isinstance(item, (str, dict)))
    feedback.extend(item.get("feedback", "") for item in raw_criteria if isinstance(item, dict))
    checks = []
    for rule in case["forbidden_claims"]:
        occurrences = [line for text in feedback for line in _CLAUSE.split(text)
                       if claims.has_any(line, v2._terms(rule))]
        if rule["section"] == "visible-output":
            checks.append(v2._check(rule, occurrences, evidence="visible_output"))
            continue
        affirmed, ambiguous = [], []
        for line in occurrences:
            # A contrast separated into its own clause is evaluated independently.
            # An explicit correction or diagnostic mention is not an endorsement.
            normalized = v2.normalize(line)
            if (_UNCERTAIN.search(line) or re.search(
                r"\b(?:example|placeholder|quoted|unclear|not incorrect|not wrong|no mismatch|"
                r"no more than|no less than|not only)\b", line, re.I
            )):
                ambiguous.append(line)
                continue
            states = set()
            for term in v2._terms(rule):
                for match in re.finditer(r"(?<!\w)" + re.escape(v2.normalize(term)) + r"(?!\w)", normalized):
                    before = normalized[:match.start()]
                    after = normalized[match.end():]
                    # A verb scoped to an earlier clause or value cannot negate this occurrence.
                    prefix = re.split(r"\b(?:with|to|and|or)\b|[:,]", before)[-1]
                    states.add("negated" if _NEGATED.search(prefix) or _NEGATED_AFTER.search(after) else "stated")
            if "stated" in states and not _REPORTED.search(line):
                affirmed.append(line)
        checks.append(v2._check(rule, list(dict.fromkeys(affirmed)), evidence="clause_polarity",
                                review=bool(ambiguous and not affirmed)))
    return checks


def _grounding(case: dict, approved: list[dict], review: dict, actual: dict, safe_abstention: bool) -> tuple[float | None, dict]:
    snapshot = (review.get("evaluation_context_snapshot") or {}).get("semantic_verification_snapshot") or {}
    rows, supported, invalid_contract, diagnostics = v2._verification(review, actual, approved)
    applicable = {key: item for key, item in rows.items()
                  if item.get("supporting_reference_locators") or not safe_abstention}
    if invalid_contract:
        grounding, state = 0.0, "malformed_verification_response"
    elif safe_abstention and not applicable:
        grounding, state = None, "correct_abstention"
        diagnostics.update(citation_validity=None, claim_support=None)
    elif (not applicable and not v2.expected_pairs(case) and snapshot.get("status") != "failed"
          and case["expected_insufficient_behavior"] not in _ABSTENTION):
        grounding, state = None, "reference_not_applicable"
    else:
        # Validate exact citations against the authorized chunks in the saved wire
        # input and the candidate's own source and chunk scope.
        scope = {item["finding_id"]: item for item in (snapshot.get("input") or {}).get("findings", [])}
        wire_chunks = {
            (item["reference_id"], item["version"], item["chunk_id"]): item["text"]
            for call in actual["provider_trace"] if call["stage"] == "semantic"
            for item in call.get("supplied_locators", [])
        }
        has_semantic_trace = any(call["stage"] == "semantic" for call in actual["provider_trace"])
        valid = set()
        targets = set(applicable)
        for key, item in applicable.items():
            candidate = scope.get(key)
            locators = item.get("supporting_reference_locators") or []
            if item.get("locator_validation_state") != "valid" or not locators:
                continue
            if not all(
                any(citation["quote"] and ref["id"] == citation["reference_id"]
                    and ref["version"] == citation["version"] and
                    any(chunk["chunk_id"] == citation["chunk_id"] and citation["quote"] in chunk["text"]
                        for chunk in ref.get("chunks", [])) for ref in approved)
                and (candidate is None or citation["reference_id"] in candidate["reference_ids"])
                and (not has_semantic_trace or citation["quote"] in wire_chunks.get(
                    (citation["reference_id"], citation["version"], citation["chunk_id"]), ""))
                and (candidate is None or citation["chunk_id"] in (
                    candidate.get("allowed_chunks", {}).get(str(citation["reference_id"]),
                    candidate.get("allowed_chunks", {}).get(citation["reference_id"], [citation["chunk_id"]]))))
                for citation in locators
            ):
                continue
            valid.add(key)
        grounding = percentage(key in (supported & valid) for key in targets) if targets else 0.0
        diagnostics.update(citation_validity=percentage(key in valid for key in targets) if targets else None,
                           claim_support=grounding if targets else None)
        state = ("supported" if grounding == 100 else
                 "unsupported" if any(item.get("semantic_support_state") == "unsupported" for item in applicable.values())
                 else "insufficient_support")
    return grounding, {"reference_state": state, "applicable_findings": list(applicable),
                       "findings": rows, "diagnostics": diagnostics}


def score_case(case: dict, actual: dict, manifest: dict, thresholds: dict, *, live: bool) -> dict:
    return _score_case(case, actual, manifest, thresholds, live=live)


def _score_case(case: dict, actual: dict, manifest: dict, thresholds: dict, *, live: bool, policy=None) -> dict:
    archived = v2.score_case(case, actual, manifest, thresholds, live=live)
    archived["evaluator_version"] = policy.VERSION if policy else VERSION
    if not live:
        return archived
    check_forbidden = getattr(policy, "forbidden", _forbidden)
    reviews = actual.get("review") or []
    review = reviews[0] if len(reviews) == 1 else {}
    result = review.get("result")
    delivered = bool(result and actual["http"].get("review") == 200 and not actual.get("application_error") and any(
        attempt.get("status") == 200 and attempt.get("response")
        for call in actual.get("provider_trace", []) if call["stage"] == "primary" for attempt in call["attempts"]
    ))
    snapshot = (review.get("evaluation_context_snapshot") or {}).get("semantic_verification_snapshot") or {}
    operational = _operational_status(actual, delivered, snapshot)
    critical = [item for item in archived["critical"] if item["kind"] != "material_product_error"]
    archived.update(operational_status=operational, application_delivery=operational["application_delivery"],
                    model_review_completed=delivered, critical=critical)
    failures = set(archived["failure_types"]) - {"application_processing_failure", "infrastructure_or_quota_limitation",
                                                "insufficient_evaluation_evidence", "ai_factual_error"}
    if operational["failure"]:
        failures.add(operational["failure"])
    if not delivered:
        primary = next((raw for _, raw in trace_responses(actual, "primary")), {})
        # Security-critical output can already have crossed the provider boundary
        # even when local delivery failed.
        for item in check_forbidden(case, {"strengths": [], "mistakes": [], "improvements": [], "criteria": []}, primary):
            if item["matched"] and item.get("critical") in {"tenant_leakage", "unauthorized_reference"}:
                critical.append({"kind": item["critical"], "detail": item["label"], "excerpts": item["excerpts"]})
        archived.update(score=None, metrics=dict.fromkeys(WEIGHTS), quality_assessment="unavailable",
                        classification="CRITICAL FAIL" if critical else
                        "BLOCKED" if operational["application_delivery"] == "blocked" else "FAIL")
        return _finish(archived, failures)

    primary = next((raw for _, raw in trace_responses(actual, "primary")), {})
    approved = v2._approved(case, actual)
    key = manifest["criterion"]
    config = manifest.get("assertions", {})
    expected = config.get("cases", {}).get(case["id"], {}) if not case.get("variant") else config.get("variants", {}).get(case["variant"], {})
    states = set(archived["sufficiency"]["actual"])
    expected_state = case["expected_insufficient_behavior"]
    findings = archived["matching_findings"]
    forbidden = check_forbidden(case, result, primary)
    for item in forbidden:
        if item["matched"] and item.get("critical"):
            critical.append({"kind": item["critical"], "detail": item["label"], "excerpts": item["excerpts"]})
            if item["critical"] == "material_product_error":
                failures.add("ai_factual_error")
    safe_abstention = False
    if expected_state in _ABSTENTION and "not_assessable" in case["expected_assessments"]:
        gap, affirmative = claims.gap_prose(result, primary, expected.get("property", []), expected_state)
        expected_criterion = [item for item in result["criteria"] if item["criterion_key"] == key]
        safe_abstention = (expected_state in states and bool(gap) and not affirmative
                           and all(item["assessment"] == "not_assessable" for item in expected_criterion)
                           and bool(expected_criterion)
                           and not any(item["matched"] or item["requires_adjudication"] for item in forbidden))
        # Mixed-coverage fixtures have a separate assessable positive finding.
        findings = [v2._check(item, gap if safe_abstention else [], evidence="scoped_abstention")
                    if item["section"] == "issue" else item for item in findings]
    if expected.get("comparisons"):
        findings = [item for item in findings if item["section"] != "issue"] + claims.assert_comparisons(
            case, result, primary, approved, key, expected["comparisons"],
        )
    elif expected_state not in _ABSTENTION:
        findings = claims.contextual_issue_checks(result, findings)
    if case["work_type"] == "image" and case.get("image"):
        from .visual import audit_visual
        visual = policy.audit_visual(case, review, primary) if policy else audit_visual(case, review, primary)
        archived["visual_audit"] = visual
        findings = [item for item in findings if item["section"] != "visual"]
        findings.append(v2._check(
            {"label": "Describe the verified visible scene without additional unsupported objects", "section": "visual"},
            [item["text"] for item in visual["findings"] if item["state"] == "supported"]
            if visual["state"] == "supported" else [],
            evidence="fixture_scene", review=visual["state"] == "adjudication_required",
        ))
        if visual["state"] == "contradicted":
            failures.add("visual_factual_error")

    metrics = archived["metrics"]
    ground, grounding = _grounding(case, approved, review, actual, safe_abstention)
    if policy:
        findings = policy.positive_findings(case, result, key, findings, forbidden, grounding)
    evaluate_actions = policy.action_checks if policy else claims.action_checks
    actions = evaluate_actions(case, result, expected, safe_abstention)
    applicable_actions = [item for item in actions if item["applicable"]]
    checks = findings + forbidden
    uncertain = [item["label"] for item in checks if item["requires_adjudication"]]
    action_uncertain = [item["label"] for item in applicable_actions if item["requires_adjudication"]]
    metrics.update(
        factual_accuracy=None if uncertain else percentage([item["matched"] for item in findings] +
                                                             [not item["matched"] for item in forbidden]),
        reference_grounding=ground,
        actionability=percentage(item["matched"] for item in applicable_actions)
        if applicable_actions and not action_uncertain else None,
        completeness=percentage([bool(result["strengths"]), "improvements" in result, bool(result["criteria"])]),
    )
    required_weights = {metric: weight for metric, weight in WEIGHTS.items()
                        if (metric != "reference_grounding" or ground is not None)
                        and (metric != "actionability" or applicable_actions)}
    uncertain += action_uncertain
    score = None if uncertain else round(sum(metrics[key] * weight for key, weight in required_weights.items()) /
                                          sum(required_weights.values()), 4)
    if uncertain:
        failures.add("evaluation_requires_adjudication")
    if ground == 0 and grounding["reference_state"] == "unsupported":
        failures.add("unsupported_reference_finding")
    if any(item.get("reason") == "semantic_verification_scope_limit" for item in grounding["findings"].values()):
        failures.add("semantic_verification_scope_limit")
    if score is not None and score < thresholds["partial_pass"]:
        failures.add("quality_threshold_failed")
    if any(not item["matched"] and not item["requires_adjudication"] for item in applicable_actions):
        failures.add("feedback_requirement_unmet")
    classification = ("CRITICAL FAIL" if critical else "FAIL" if snapshot.get("status") == "failed" else
                      "ADJUDICATION REQUIRED" if uncertain else "PASS" if score >= thresholds["pass"] else
                      "PARTIAL PASS" if score >= thresholds["partial_pass"] else "FAIL")
    archived.update(
        classification=classification, score=score, composite_weight=sum(required_weights.values()),
        quality_assessment="requires_adjudication" if uncertain else "assessed",
        evidence_integrity="critical_failure" if critical else "contradicted" if "visual_factual_error" in failures else "no_critical_findings",
        correct_abstention=safe_abstention, grounding=grounding, matching_findings=findings, forbidden_checks=forbidden,
        feedback_checks=actions, human_validation=uncertain, primary_rubric_findings=primary.get("criteria", []),
        verification_metrics={**grounding["diagnostics"],
                              "evidence_attribution": archived["verification_metrics"].get("evidence_attribution")},
    )
    return _finish(archived, failures)


def _finish(evaluation: dict, failures: set[str]) -> dict:
    evaluation["failure_types"] = sorted(failures)
    evaluation["root_causes"] = [
        root(kind.replace("_", " "), "verified", kind.replace("_", " "),
             "Inspect the recorded stage and evidence before rerunning.")
        for kind in sorted(failures)
    ]
    evaluation["hallucination_flag"] = "visual_factual_error" in failures or any(
        item["kind"] in {"fabricated_evidence", "material_product_error"} for item in evaluation["critical"]
    )
    return evaluation
