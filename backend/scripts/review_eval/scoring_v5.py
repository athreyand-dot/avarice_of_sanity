"""Kalai evaluator v5: each factual assertion is judged on its own evidence.

v4 gated per-fact recovery on the whole review's aggregate grounding reaching 100%, so an unrelated
ungrounded finding could erase an independently supported fact. v5 removes only that gate. A fact
still needs a met factual criterion, its own supported verifier result with valid locators, an exact
submitted span and a citation that independently validates against an approved current product
source. Thresholds, weights, labels and the assertion denominator are unchanged. v4 stays importable
so archived scores remain reproducible.
"""

from __future__ import annotations

from types import SimpleNamespace

from . import claims, containment, scoring as v2, scoring_v3 as v3, scoring_v4 as v4
from .scoring_v1 import ASSESSMENT_SCORES, WEIGHTS, expected_pairs, trace_responses  # runner namespace
from .visual_v4 import audit_visual

VERSION = "kalai-review-evaluator-v5"
FACT_STATES = ("correct", "incorrect", "omitted", "unsupported", "unassessable")


def _product_sources(approved: list[dict]) -> list[dict]:
    """Product facts come from product truth. Uncategorized legacy sources remain eligible."""
    if any(ref.get("category") for ref in approved):
        return [ref for ref in approved if ref.get("category") == "product_truth"]
    return list(approved)


def citation_state(citation: dict, approved: list[dict], actual: dict | None, finding_id: str) -> str:
    """Validate one citation independently, using the same rules as aggregate grounding."""
    if not citation.get("quote"):
        return "empty_quote"
    approved_ref = next((ref for ref in approved if ref["id"] == citation["reference_id"]), None)
    if approved_ref is None:
        return "unauthorized_reference"
    if approved_ref["version"] != citation["version"]:
        return "version_mismatch"
    if approved_ref not in _product_sources(approved):
        return "wrong_source"
    chunk = next((item for item in approved_ref.get("chunks", []) if item["chunk_id"] == citation["chunk_id"]), None)
    if chunk is None:
        return "chunk_mismatch"
    if citation["quote"] not in chunk["text"]:
        return "quote_not_contained"
    if actual is None:
        return "valid"
    review = (actual.get("review") or [{}])[0]
    snapshot = (review.get("evaluation_context_snapshot") or {}).get("semantic_verification_snapshot") or {}
    candidate = next((item for item in (snapshot.get("input") or {}).get("findings", [])
                      if item["finding_id"] == finding_id), None)
    if candidate is not None:
        if citation["reference_id"] not in candidate["reference_ids"]:
            return "outside_candidate_scope"
        allowed = candidate.get("allowed_chunks", {})
        chunks = allowed.get(str(citation["reference_id"]), allowed.get(citation["reference_id"], [citation["chunk_id"]]))
        if citation["chunk_id"] not in chunks:
            return "outside_candidate_scope"
    semantic = [call for call in actual.get("provider_trace", []) if call["stage"] == "semantic"]
    if semantic:
        wire = {(item["reference_id"], item["version"], item["chunk_id"]): item["text"]
                for call in semantic for item in call.get("supplied_locators", [])}
        if citation["quote"] not in wire.get((citation["reference_id"], citation["version"], citation["chunk_id"]), ""):
            return "not_in_verifier_input"
    return "valid"


def _affirmed(clause: str) -> bool:
    return bool((v4._NO_DISCREPANCY.search(clause) or v2._AFFIRMS.search(clause))
                and not v2._NEGATIVE.search(v4._NO_DISCREPANCY.sub("", clause)))


def positive_findings(case: dict, result: dict, key: str, findings: list[dict], forbidden: list[dict],
                      grounding: dict, *, actual: dict | None = None) -> list[dict]:
    """Credit a missed fact only from its own finding, span and independently valid citation."""
    if not any(item["section"] == "positive" for item in findings):
        return findings
    focus = next((item for item in result["criteria"] if item["criterion_key"] == key), {})
    feedback = focus.get("feedback", "")
    prose = [*result["strengths"], feedback, *result["mistakes"]]
    clauses = [part for text in prose for part in v4._CLAUSE_BOUNDARY.split(text) if part.strip()]
    neutral = [(part, v4._NO_DISCREPANCY.sub("", part)) for part in clauses]
    focus_clauses = [part.strip() for part in v4._CLAUSE_BOUNDARY.split(feedback) if part.strip()]
    assessed = focus.get("assessment") == "met"
    compatible = case["expected_insufficient_behavior"] != "conflicting_requirements" and not any(
        item["matched"] or item["requires_adjudication"] for item in forbidden if item["section"] == "positive"
    )
    finding_id = f"criterion:{key}"
    verification = grounding.get("findings", {}).get(finding_id, {})
    # The v4 aggregate gate (grounding["reference_state"] == "supported") is intentionally absent.
    verified = (verification.get("semantic_support_state") == "supported"
                and verification.get("locator_validation_state") == "valid")
    confirms = any(_affirmed(part) for part in focus_clauses) and not v4._DISAGREEMENT.search(
        v4._NO_DISCREPANCY.sub("", feedback))
    approved = v2._approved(case, actual) if actual is not None else []
    sources = _product_sources(approved)
    source_text = "\n".join(chunk["text"] for ref in sources for chunk in ref.get("chunks", []))
    submission = case.get("submission") or ""
    citations = [(row, citation_state(row, approved, actual, finding_id))
                 for row in verification.get("supporting_reference_locators", [])] if actual is not None else []

    scoped = []
    for item in findings:
        if item["section"] != "positive":
            scoped.append(item)
            continue
        decisions = []
        credited = []
        for term in v2._terms(item):
            denied = any(claims.has_any(part, [term]) and (v4._DISAGREEMENT.search(part) or v4._SPECIFIC_DENIAL.search(part))
                         for _, part in neutral)
            spans = [span for span in focus.get("evidence", []) if span and span in submission
                     and claims.has_any(span, [term]) and not v2._NEGATIVE.search(span)]
            term_citations = [(row, state) for row, state in citations
                              if claims.has_any(row["quote"], [term]) and not v2._NEGATIVE.search(row["quote"])]
            valid_citations = [row for row, state in term_citations if state == "valid"]
            named_in_prose = any(claims.has_any(text, [term]) for text in item.get("excerpts", []))
            if actual is not None and not claims.has_any(source_text, [term]):
                state, basis = "unassessable", "no_approved_product_source_states_this_fact"
            elif denied:
                state, basis = "incorrect", "review_denies_or_contradicts_the_fact"
            elif item["matched"] and named_in_prose:
                state, basis = "correct", item.get("match_source") or "affirmative_feedback"
            elif compatible and assessed and verified and confirms and spans and valid_citations:
                state, basis = "correct", "affirmed_exact_span_and_reference"
                credited.append((term, spans, valid_citations))
            elif assessed and confirms and (spans or term_citations or verified):
                reasons = [name for name, failed in (
                    ("factual_finding_not_verified", not verified), ("no_exact_submitted_span", not spans),
                    ("no_valid_product_citation", not valid_citations), ("forbidden_or_conflict", not compatible),
                ) if failed]
                state, basis = "unsupported", "+".join(reasons) or "unsupported"
            elif assessed and confirms:
                state, basis = "unsupported", "broad_assertion_without_fact_evidence"
            else:
                state, basis = "omitted", "review_abstained" if focus.get("assessment") == "not_assessable" else "not_addressed"
            decisions.append({
                "fact": term, "state": state, "basis": basis, "submission_spans": spans,
                "citations": [{**row, "validation": status} for row, status in term_citations],
            })
        if any(row["state"] == "incorrect" for row in decisions):
            denied_terms = [row["fact"] for row in decisions if row["state"] == "incorrect"]
            checked = v2._check(item, [], evidence="fact_denied_or_contradicted", review=item["matched"] and assessed)
            checked["denied_facts"] = denied_terms
        elif item["matched"]:
            checked = dict(item)
        elif credited:
            checked = v2._check(item, [span for _, spans, _ in credited for span in spans],
                                evidence="affirmed_exact_span_and_reference")
        else:
            checked = dict(item)
        checked["field_decisions"] = decisions
        scoped.append(checked)
    return scoped


def positive_findings_for(actual: dict):
    """Bind the archived execution so citations are validated against its own sources and wire input."""
    return lambda case, result, key, findings, forbidden, grounding: positive_findings(
        case, result, key, findings, forbidden, grounding, actual=actual)


def fact_summary(findings: list[dict]) -> dict:
    rows = [row for item in findings for row in item.get("field_decisions", [])]
    return {state: sum(row["state"] == state for row in rows) for state in FACT_STATES}


def _policy(actual: dict, visual=None) -> SimpleNamespace:
    return SimpleNamespace(VERSION=VERSION, positive_findings=positive_findings_for(actual),
                           action_checks=v4.action_checks, audit_visual=visual or audit_visual)


def score_case(case: dict, actual: dict, manifest: dict, thresholds: dict, *, live: bool) -> dict:
    """v4 scoring with per-fact factual recovery. Visual containment is unchanged."""
    score = v3._score_case(case, actual, manifest, thresholds, live=live, policy=_policy(actual))
    if score.get("matching_findings"):
        score["factual_decisions"] = fact_summary(score["matching_findings"])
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
    raw = v3._score_case(case, raw_actual, manifest, thresholds, live=True, policy=_policy(raw_actual))
    delivered = v3._score_case(case, actual, manifest, thresholds, live=True, policy=_policy(
        actual, lambda fixture, output, _primary: audit_visual(fixture, output, {})))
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


action_checks = v4.action_checks
