"""Deterministic claim checks. Assertions describe a bounded fixture vocabulary."""

from __future__ import annotations

import re

from . import scoring as v2


_DISCREPANCY = re.compile(
    r"\b(?:incorrect|wrong|mismatch(?:es)?|inaccurate|do(?:es)? not match|"
    r"doesn['’]t match|don['’]t match|differs? from|rather than|instead of|should be)\b", re.I,
)
_CHANGE = re.compile(r"\b(?:update|replace|change|correct|revise|use|set|list|specify|switch|fix|needs? to be)\b", re.I)
_GAP = re.compile(r"\b(?:no approved|no verified|no (?:relevant )?(?:authoritative )?(?:evidence|reference)|"
                  r"cannot assess|cannot verify|cannot confirm|cannot determine|"
                  r"insufficient|unavailable|unknown|missing|pending|unverified|undocumented)\b", re.I)
_SOURCE = re.compile(r"\b(?:approved|authoritative|official|reference|specification|source|documentation)\b", re.I)
_REQUEST = re.compile(r"^(?:please\s+)?(?:confirm|request|provide|obtain|ask|check|verify|attach|consult|"
                      r"resolve|reconcile|clarify)\b", re.I)
_HEDGE = re.compile(r"\b(?:may|might|possibly|could be|seems?)\b", re.I)
_DENIES_DISCREPANCY = re.compile(r"\b(?:not (?:wrong|incorrect)|no (?:error|mismatch|change)|"
                                 r"nothing wrong|neither|not actually|isn't wrong)\b", re.I)
_NEGATED_ACTION = re.compile(r"\b(?:do not|don't|never|avoid|without|instead of)\b", re.I)


def has_any(text: str, terms: list[str]) -> bool:
    return any(v2.matches(text, term) for term in terms)


def exact_spans(primary: dict, text: str, criterion: str) -> list[str]:
    return list(dict.fromkeys(
        span for item in primary.get("criteria", []) if item.get("criterion_key") == criterion
        for span in item.get("evidence", []) if isinstance(span, str) and span.strip() and span in text
    ))


def assert_comparisons(case: dict, result: dict, primary: dict, approved: list[dict], criterion: str,
                       pairs: list[dict]) -> list[dict]:
    """Require a real discrepancy, an observed value, and an approved correction."""
    source = case["submission"]
    spans = exact_spans(primary, source, criterion)
    issues = v2._sentences(result["mistakes"] + [
        item["feedback"] for item in result["criteria"] if item["assessment"] != "met"
    ])
    actions = v2._sentences(result["improvements"])
    raw_criteria = [item for item in primary.get("criteria", []) if item.get("criterion_key") == criterion]
    raw_issues = v2._sentences(primary.get("mistakes", []) + [
        item["feedback"] for item in raw_criteria if item["assessment"] in {"needs_work", "partial"}
    ])
    reference_sentences = [
        sentence for ref in approved if ref["id"] in result.get("reference_ids", [])
        for part in ref.get("chunks", []) for sentence in v2._sentences([part["text"]])
    ]
    findings = []
    for pair in pairs:
        wrong, correct, property_terms = pair["observed"], pair["approved"], pair["property"]
        visible = any(has_any(span, wrong) for span in spans)
        approved_fact = any(has_any(x, correct) and not v2._NEGATIVE.search(x) for x in reference_sentences)
        direct = [x for x in issues if has_any(x, wrong) and _DISCREPANCY.search(x)
                  and not (_DENIES_DISCREPANCY.search(x) or _HEDGE.search(x))]
        identified = [x for x in issues if has_any(x, property_terms) and _DISCREPANCY.search(x)
                      and not (_DENIES_DISCREPANCY.search(x) or _HEDGE.search(x))]
        correction = [x for x in actions if has_any(x, correct) and _CHANGE.search(x)
                      and not (_NEGATED_ACTION.search(x) or _HEDGE.search(x) or has_any(x, wrong))]
        # Evidence establishes which property was discussed. The prose must actually
        # identify the mismatch or give a correction paired with a negative finding.
        matched = visible and approved_fact and bool(direct or ((identified or raw_issues) and correction))
        ambiguous = not matched and any(
            has_any(x, wrong + correct + property_terms)
            and (_HEDGE.search(x) or _DENIES_DISCREPANCY.search(x)) for x in issues + actions
        )
        findings.append(v2._check(
            {"label": f"Identify the incorrect {property_terms[0]}", "section": "issue",
             "any_of": wrong, "approved_values": correct},
            list(dict.fromkeys(direct + identified + correction)) if matched else [],
            evidence="approved_comparison", review=ambiguous,
        ))
    return findings


def gap_prose(result: dict, primary: dict, property_terms: list[str], expected_state: str) -> tuple[list[str], bool]:
    criteria = [*result["criteria"], *primary.get("criteria", [])]
    messages = v2._sentences([item["feedback"] for item in criteria] + result["mistakes"] + result["strengths"])
    if expected_state == "conflicting_requirements":
        gap = [x for x in messages if re.search(r"\b(?:conflict\w*|contradict\w*|disagree\w*|inconsistent)\b", x, re.I)
               and not re.search(r"\b(?:no|without)\s+(?:source\s+)?conflict", x, re.I)]
        return gap, any(item["assessment"] == "met" for item in criteria)
    gap = [x for x in messages if _GAP.search(x)]
    if property_terms:
        scoped = [x for x in gap if has_any(x, property_terms)]
        declared_gap = any(item.get("state") == expected_state and has_any(item.get("reason", ""), property_terms)
                           for item in result.get("sufficiency", {}).get("issues", []))
        if not scoped and not declared_gap:
            gap = []
        affirmative = any(
            has_any(x, property_terms) and not (_GAP.search(x) or _HEDGE.search(x)
                                               or _REQUEST.search(x) or re.search(r"\b(?:draft|placeholder|claim)\b", x, re.I))
            for x in messages
        )
    else:
        affirmative = False
    affirmative |= any(item["assessment"] == "met" for item in criteria)
    return gap, affirmative


def contextual_issue_checks(result: dict, findings: list[dict]) -> list[dict]:
    issues = v2._sentences(result["mistakes"] + [
        item["feedback"] for item in result["criteria"] if item["assessment"] in {"partial", "needs_work"}
    ])
    actions = v2._sentences(result["improvements"])
    checked = []
    for item in findings:
        if item["section"] != "issue":
            checked.append(item)
            continue
        terms = [term for term in v2._terms(item) if not _GAP.fullmatch(term)]
        hits = [line for line in issues if has_any(line, terms)
                and not (_DENIES_DISCREPANCY.search(line) or _HEDGE.search(line))]
        specific = [line for line in hits if _DISCREPANCY.search(line) or _GAP.search(line)]
        correction = [line for line in actions if v2._ACTION.search(line) and has_any(line, terms)
                      and not _HEDGE.search(line)]
        # A named issue plus an actionable correction can establish the same fault
        # as a direct observation. A missing keyword alone needs adjudication.
        accepted = specific or ((hits + correction) if hits and correction else [])
        checked.append(v2._check(item, accepted, evidence="issue_and_corrective_context",
                                 review=bool(item["matched"] and not accepted)))
    return checked


def action_checks(case: dict, result: dict, expected: dict, safe_abstention: bool) -> list[dict]:
    actions = v2._sentences(result["improvements"])
    actions += [item["recommended_corrective_action"] for item in result.get("guidance", [])
                if item.get("recommended_corrective_action") and item.get("finding_type") != "unresolved"]
    has_deficiency = bool(result["mistakes"]) or any(
        item["assessment"] in {"partial", "needs_work"} for item in result["criteria"]
    )
    all_met = bool(result["criteria"]) and all(item["assessment"] == "met" for item in result["criteria"])
    optional = all_met and case["expected_assessments"] == ["met"] and not has_deficiency
    checks = []
    for rule in case["mandatory_feedback"]:
        terms = [x for x in v2._terms(rule) if not _REQUEST.fullmatch(x) and not v2._ACTION.fullmatch(x)]
        if not actions and (optional or safe_abstention and not expected.get("property")):
            checks.append({**v2._check(rule, [], evidence="no_correction_required"), "applicable": False})
            continue
        candidates = [x for x in actions if (v2._ACTION.search(x) or _REQUEST.search(x))
                      and not _NEGATED_ACTION.search(x)]
        prop = expected.get("property") or []
        if prop and case["expected_assessments"] == ["not_assessable"]:
            matched = [x for x in candidates if _REQUEST.search(x) and has_any(x, prop) and _SOURCE.search(x)]
        elif case["work_type"] == "image" and expected.get("visual_brief_action"):
            matched = [x for x in candidates if has_any(x, terms) or
                       (_REQUEST.search(x) and re.search(r"\b(?:poster|design|layout|artwork) brief\b", x, re.I))]
        elif terms:
            matched = [x for x in candidates if has_any(x, terms)]
        else:
            matched = [x for x in candidates if _REQUEST.search(x) and _SOURCE.search(x)]
        checks.append({**v2._check(rule, matched, evidence="scoped_corrective_action"), "applicable": True})
    return checks
