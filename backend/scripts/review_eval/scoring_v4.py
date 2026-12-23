"""Versioned, evidence-scoped reviews for factual and corrective feedback."""

from __future__ import annotations

import re
import sys
from types import SimpleNamespace

from . import claims, containment, scoring as v2, scoring_v3 as v3
from .scoring_v1 import ASSESSMENT_SCORES, WEIGHTS, expected_pairs, trace_responses
from .visual_v4 import audit_visual

VERSION = "kalai-review-evaluator-v4"

_CLAUSE_BOUNDARY = re.compile(r";|(?<=[.!?])\s+|,?\s+\b(?:but|however|yet|although)\b\s+|\n+", re.I)
_NO_DISCREPANCY = re.compile(
    r"\b(?:no|without)\s+(?:(?:material|factual|apparent)\s+)?"
    r"(?:discrepanc(?:y|ies)|mismatches|mismatch|errors?)\b", re.I,
)
_DISAGREEMENT = re.compile(
    r"\b(?:does|do|did)\s+not\s+match\b|\b(?:mismatches?|contradicts?|incorrect|wrong|"
    r"inaccurate|unverified|unsupported|not confirmed|could not verify)\b", re.I,
)
_SPECIFIC_DENIAL = re.compile(
    r"\b(?:not|never|no|cannot|can't|neither|nor|isn't|aren't|doesn't)\b", re.I,
)
_ACTION = re.compile(
    r"^\s*(?:please\s+)?(?P<verb>add|include|insert|attach|supply|provide|request|obtain|ask|"
    r"check|verify|confirm|consult|cite|replace|correct|change|update|use|keep|retain|leave|"
    r"preserve|remove|revise|rewrite|shorten|expand|specify|state|show|describe|clarify|"
    r"resolve|reconcile|move|adjust|increase|reduce|ensure|measure|fix|set|list|switch)\b(?P<body>.*)", re.I,
)
_SOURCE_ACTIONS = {
    "add", "include", "insert", "attach", "supply", "provide", "request", "obtain", "ask", "check",
    "verify", "confirm", "consult", "cite", "resolve", "reconcile", "clarify",
}
_REPLACEMENTS = {"correct", "replace", "change", "update", "set", "switch"}
_PRESERVATION = {"keep", "retain", "leave", "preserve"}
_GAP_AUTHORITY = re.compile(r"\b(?:approved|authoritative|official|current|product specification)\b", re.I)
_NEGATED_ACTION = re.compile(r"\b(?:do not|don't|never|avoid|instead of|rather than)\b", re.I)
_VAGUE = re.compile(r"^(?:this|it|that|details?|something|things?|anything|as needed|where necessary|more)[.!\s]*$", re.I)
_UNCERTAIN_ACTION = re.compile(
    r"\b(?:may|might|maybe|perhaps|could try|if appropriate|if possible|consider)\b", re.I,
)


def score_case(case: dict, actual: dict, manifest: dict, thresholds: dict, *, live: bool) -> dict:
    score = v3._score_case(case, actual, manifest, thresholds, live=live, policy=sys.modules[__name__])
    grounding = actual.get("visual_grounding")
    if not (live and grounding and score.get("model_review_completed") and case.get("image")):
        return score

    review = actual["review"][0]
    primary = next((raw for _, raw in trace_responses(actual, "primary")), {})
    evidence = {row["id"]: row["detail"] for row in primary.get("visible_details", [])}
    raw_result = {
        **review["result"],
        **{field: [row["text"] for row in primary[field]] for field in ("strengths", "mistakes", "improvements")},
        "criteria": [
            {**row, "evidence": [evidence[item] for item in row["evidence_ids"]]}
            for row in primary["criteria"]
        ],
    }
    raw_actual = {**actual, "review": [{**review, "result": raw_result, "visual_evidence": primary["visible_details"]}]}
    raw = v3._score_case(case, raw_actual, manifest, thresholds, live=True, policy=sys.modules[__name__])
    delivered_policy = SimpleNamespace(
        VERSION=VERSION, positive_findings=positive_findings, action_checks=action_checks,
        audit_visual=lambda fixture, output, _primary: audit_visual(fixture, output, {}),
    )
    delivered = v3._score_case(case, actual, manifest, thresholds, live=True, policy=delivered_policy)
    contradicted_ids = [item for item, state in grounding["observations"].items() if state == "contradicted"]
    delivery = containment.assess(case, primary, review, grounding)
    score["visual_grounding"] = {
        "raw_model_factual_accuracy": raw["metrics"]["factual_accuracy"],
        "raw_model_visual_audit": raw["visual_audit"],
        "delivered_factual_accuracy": delivered["metrics"]["factual_accuracy"],
        "delivered_visual_audit": delivered["visual_audit"],
        "app_validation": grounding,
        "contradicted_ids": contradicted_ids,
        "contradicted_ids_absent_from_delivered_evidence": delivery.get("containment_verified", False),
        "containment": delivery,
        "application_delivery": score["application_delivery"],
    }
    if (contradicted_ids or any(row["contradiction_in_finding"] for row in grounding["withheld_findings"])
        or raw["visual_audit"]["state"] == "contradicted"):
        if not score["critical"]:
            score["evidence_integrity"] = "contradicted"
        return v3._finish(score, set(score["failure_types"]) | {"visual_factual_error"})
    return score


def positive_findings(case: dict, result: dict, key: str, findings: list[dict], forbidden: list[dict],
                      grounding: dict) -> list[dict]:
    """Require a supported criterion to recover a fact missed by prose matching."""
    if not any(item["section"] == "positive" for item in findings):
        return findings
    focus = next((item for item in result["criteria"] if item["criterion_key"] == key), {})
    feedback = focus.get("feedback", "")
    prose = [*result["strengths"], feedback, *result["mistakes"]]
    clauses = [part for text in prose for part in _CLAUSE_BOUNDARY.split(text) if part.strip()]
    neutral = [(part, _NO_DISCREPANCY.sub("", part)) for part in clauses]
    focus_clauses = [part.strip() for part in _CLAUSE_BOUNDARY.split(feedback) if part.strip()]
    assessed = focus.get("assessment") == "met"
    compatible = case["expected_insufficient_behavior"] != "conflicting_requirements" and not any(
        item["matched"] or item["requires_adjudication"] for item in forbidden if item["section"] == "positive"
    )
    verification = grounding["findings"].get(f"criterion:{key}", {})
    verified = (grounding["reference_state"] == "supported"
                and verification.get("semantic_support_state") == "supported"
                and verification.get("locator_validation_state") == "valid")
    source = case.get("submission") or ""
    scoped = []
    for item in findings:
        if item["section"] != "positive":
            scoped.append(item)
            continue
        terms = v2._terms(item)
        denied = [original for original, part in neutral if claims.has_any(part, terms)
                  and (_DISAGREEMENT.search(part) or _SPECIFIC_DENIAL.search(part))]
        if denied:
            scoped.append(v2._check(item, [], evidence="fact_denied_or_contradicted",
                                    review=item["matched"] and assessed))
            continue
        if item["matched"] or not (compatible and assessed and verified):
            scoped.append(item)
            continue
        focus_prose = _NO_DISCREPANCY.sub("", feedback)
        confirms = any((_NO_DISCREPANCY.search(part) or v2._AFFIRMS.search(part))
                       and not v2._NEGATIVE.search(_NO_DISCREPANCY.sub("", part)) for part in focus_clauses)
        if not confirms or _DISAGREEMENT.search(focus_prose):
            scoped.append(item)
            continue
        excerpts = [span for span in focus.get("evidence", []) if span and span in source
                    and claims.has_any(span, terms) and not v2._NEGATIVE.search(span)]
        citations = [row["quote"] for row in verification.get("supporting_reference_locators", [])
                     if claims.has_any(row["quote"], terms) and not v2._NEGATIVE.search(row["quote"])]
        scoped.append(v2._check(item, excerpts if citations else [],
                                evidence="affirmed_exact_span_and_reference"))
    return scoped


def action_checks(case: dict, result: dict, expected: dict, safe_abstention: bool) -> list[dict]:
    """Match an intended operation to its relevant object or replacement value."""
    feedback = list(result["improvements"]) + [
        item["recommended_corrective_action"] for item in result.get("guidance", [])
        if item.get("recommended_corrective_action") and item.get("finding_type") != "unresolved"
    ]
    actions = v2._sentences(feedback)
    all_met = bool(result["criteria"]) and all(item["assessment"] == "met" for item in result["criteria"])
    optional = all_met and case["expected_assessments"] == ["met"] and not result["mistakes"]
    property_terms = expected.get("property", [])
    source_needed = bool(property_terms) and case["expected_assessments"] == ["not_assessable"]
    comparisons = expected.get("comparisons", [])

    checks = []
    for rule in case["mandatory_feedback"]:
        applicable = bool(actions) or not (optional or safe_abstention and not property_terms)
        terms = [term for term in v2._terms(rule) if _ACTION.fullmatch(term) is None
                 or _ACTION.fullmatch(term)["body"].strip()]
        matched, ambiguous = [], []
        for action in actions:
            parsed = _ACTION.match(action)
            if parsed and (_NEGATED_ACTION.search(action) or not parsed["body"].strip()
                           or _VAGUE.fullmatch(parsed["body"].strip())):
                continue
            verb = parsed["verb"].casefold() if parsed else ""
            body = parsed["body"].strip() if parsed else action
            relevant = (claims.has_any(body, property_terms) if source_needed else claims.has_any(body, terms))
            brief_request = (case["work_type"] == "image" and expected.get("visual_brief_action")
                             and re.search(r"\b(?:poster|design|layout|artwork) brief\b", body, re.I))
            if not parsed or _UNCERTAIN_ACTION.search(action):
                if relevant or brief_request:
                    ambiguous.append(action)
                continue
            if source_needed:
                valid = (verb in _SOURCE_ACTIONS and relevant and claims._SOURCE.search(body)
                         and _GAP_AUTHORITY.search(body))
            elif brief_request:
                valid = verb in _SOURCE_ACTIONS
            elif comparisons:
                target_parts = re.split(r"\b(?:to|with|into)\s+", body, flags=re.I) if verb in _REPLACEMENTS else [body]
                target = " ".join(target_parts[1:]) if len(target_parts) > 1 else body
                values = [pair for pair in comparisons if any(
                    claims.has_any(term, pair["approved"]) for term in terms
                )]
                valid = verb in _REPLACEMENTS | {"use", "specify", "state", "list"} and any(
                    claims.has_any(target, pair["approved"])
                    and not claims.has_any(target, pair["observed"])
                    and not _DISAGREEMENT.search(target) for pair in values
                )
            elif terms:
                valid = relevant and (not optional or verb in _PRESERVATION)
            else:
                # A generic request is insufficient. Name the evidence or alternatives to resolve.
                valid = verb in _SOURCE_ACTIONS and bool(re.search(
                    r"\b(?:approved|authoritative|official|conflicting|conflict|current|"
                    r"requirements?|specifications?|references?|source)\b", body, re.I))
            if valid:
                matched.append(action)
            elif source_needed and relevant and claims._SOURCE.search(body) and verb in _SOURCE_ACTIONS:
                ambiguous.append(action)
            elif (source_needed and verb in _SOURCE_ACTIONS and claims._SOURCE.search(body)
                  and re.search(r"\b(?:this|that|the) (?:claim|property|requirement)\b", body, re.I)):
                ambiguous.append(action)
        check = v2._check(rule, matched, evidence="instruction_with_scoped_object" if applicable
                          else "no_correction_required", review=bool(ambiguous and not matched))
        checks.append({**check, "applicable": applicable, "ambiguous_instructions": ambiguous})
    return checks
