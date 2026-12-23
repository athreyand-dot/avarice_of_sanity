"""Offline evaluator revision for explicit material-value endorsements in including clauses."""

from __future__ import annotations

import re

from . import scoring, scoring_v3, scoring_v5, scoring_v6
from .scoring_v6 import (
    ASSESSMENT_SCORES, WEIGHTS, action_checks, expected_pairs, fact_summary,
    positive_findings_for, trace_responses,
)

VERSION = "kalai-review-evaluator-v7"

_ASSERTION_BOUNDARY = re.compile(r"[;!?]|\b(?:but|however|yet|whereas)\b")
_QUOTE = re.compile(r'''(?<!\w)(?:"[^"\n]+"|'[^'\n]+'|“[^”\n]+”|‘[^’\n]+’|`[^`\n]+`)(?!\w)''')
_INCLUSION = re.compile(r"\s*including\s+(?:(?:the|a|an|listed|submitted|stated)\s+){0,3}[\"'“‘`]?\s*")
_FIELD_TAIL = re.compile(
    r"[\s\"'”’`]*(?:(?:fabric|material|fibre|fiber|colour|color|shade|fit|weight|size|width|length|"
    r"finish|composition|measurement|dimension|quantity|feature|component|value|attribute|detail|"
    r"blend|content|type|specification)\s*){0,2}"
)
_CONTEXT_REVIEW = re.compile(
    r"\b(?:if|whether|suppose|assuming|provided that|unless|would|could|should|may|might|"
    r"perhaps|possibly|appears?|seems?|not only|not incorrect|not wrong)\b"
)
_REPORTED_CLAUSE = re.compile(
    r"\b(?:says?|claims?|states?|reported|reports?|wrote|writes?|quotes?|quoted|cites?|reads?|asks?)\b"
)
_CONDITION = re.compile(r"^(?:\s|,)*(?:only\s+)?(?:if|unless|provided that|assuming)\b")
_NEGATIVE_INSTRUCTION = re.compile(r"\b(?:do not|don't|never|must not|should not)\b")
_SPECIFICATION = (r"\s+(?:the\s+)?(?:(?:approved|authorized|authoritative|current|required|official)\s+){1,2}"
                  r"(?:product\s+)?(?:specifications?|references?|values?|requirements?|standards?)\b")
_MATCH = r"(?:match(?:es)?|conforms? to|(?:is|are) consistent with)"
_AGREEMENT = re.compile(rf"^\s*(?:{_MATCH}{_SPECIFICATION}|(?:is|are) (?:correct|approved|accurate)\b)")
_DISAGREEMENT = re.compile(
    rf"^\s*(?:(?:do(?:es)? not|doesn't|don't|cannot|can't) (?:match|conform to){_SPECIFICATION}|"
    rf"(?:is|are) (?:not consistent with{_SPECIFICATION}|incorrect\b|wrong\b|inaccurate\b|"
    r"not (?:correct|approved|accurate)\b))"
)
_ATTRIBUTED_VALUE = re.compile(
    r"^\s*(?:the\s+)?(?:current\s+)?(?:approved|authorized|correct|specified|verified)\s+"
    r"(?:[\w-]+\s+){1,4}(?:is|are|was|were)\s*$"
)
_QUALIFIED_VALUE = re.compile(r"^[\s,]*(?:or|if|unless|depending on)\b")


def _including_state(sentence, match):
    before, after = sentence[:match.start()], sentence[match.end():]
    subject, opening, insertion = before.rpartition(",")
    field_tail, closing, predicate = after.partition(",")
    if not (opening and closing and _INCLUSION.fullmatch(insertion) and _FIELD_TAIL.fullmatch(field_tail)):
        return None
    subject = _ASSERTION_BOUNDARY.split(subject)[-1].strip()
    predicate = _ASSERTION_BOUNDARY.split(predicate)[0].strip()
    if not subject or not predicate:
        return "review"
    for quote in _QUOTE.finditer(sentence):
        if quote.start() < len(before) - len(insertion) and quote.end() > match.end() + len(field_tail):
            return "reported" if _REPORTED_CLAUSE.search(sentence[:quote.start()]) else "review"
    if _CONTEXT_REVIEW.search(subject) or sentence.rstrip().endswith("?"):
        return "review"
    if _REPORTED_CLAUSE.search(subject) or scoring_v6._REPORTED.search(subject):
        return "reported"
    if _DISAGREEMENT.match(predicate):
        return "rejected"
    agreement = _AGREEMENT.match(predicate)
    if agreement and not _CONDITION.match(predicate[agreement.end():]):
        return "affirmed"
    return "review"


def _state(sentence, term, section, approved):
    scoped = _including_state(sentence, term)
    if scoped is not None:
        return scoped
    for quote in _QUOTE.finditer(sentence):
        if quote.start() < term.start() and term.end() < quote.end():
            prefix = _ASSERTION_BOUNDARY.split(sentence[:quote.start()])[-1]
            target = scoring_v6._TARGET.search(prefix)
            if _REPORTED_CLAUSE.search(prefix):
                return "reported"
            if (scoring_v6._REJECTED_AFTER.match(sentence[quote.end():])
                    or _DISAGREEMENT.match(sentence[quote.end():]) or _NEGATIVE_INSTRUCTION.search(prefix)
                    or (not target and (scoring_v6._REPLACE.search(prefix) or scoring_v3._NEGATED.search(prefix)))):
                return "rejected"
            if _CONTEXT_REVIEW.search(prefix):
                return "review"
            if _ATTRIBUTED_VALUE.search(prefix) or target or _AGREEMENT.match(sentence[quote.end():]):
                return "affirmed"
            return "review"
    prefix = _ASSERTION_BOUNDARY.split(sentence[:term.start()])[-1]
    if _ATTRIBUTED_VALUE.fullmatch(prefix):
        if sentence.rstrip().endswith("?") or _QUALIFIED_VALUE.match(sentence[term.end():]):
            return "review"
        return "affirmed"
    return scoring_v6._state(sentence, term, section, approved)


def forbidden(case: dict, result: dict, primary: dict) -> list[dict]:
    """Keep earlier policy for every rule outside material product-value polarity."""
    checks = scoring_v6.forbidden(case, result, primary)
    if case.get("work_type") == "image":
        return checks
    approved = (case.get("labels", {}).get("comparison") or {}).get("approved", [])
    relevant = [(index, rule) for index, rule in enumerate(case["forbidden_claims"])
                if rule.get("critical") == "material_product_error" and rule["section"] != "visible-output"]
    if not relevant:
        return checks
    texts = list(scoring_v6._feedback(result, primary))
    for index, rule in relevant:
        terms = sorted({scoring.normalize(text) for text in scoring._terms(rule)} - {""}, key=len, reverse=True)
        if not terms:
            continue
        occurrences = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, terms)) + r")(?!\w)")
        observed = {state: [] for state in ("affirmed", "rejected", "reported", "review")}
        for section, text in texts:
            for sentence in scoring_v6._SENTENCE.split(text):
                normalized = scoring.normalize(sentence)
                for term in occurrences.finditer(normalized):
                    observed[_state(normalized, term, section, approved)].append(sentence.strip())
        observed = {state: list(dict.fromkeys(items)) for state, items in observed.items()}
        if observed != checks[index].get("polarity"):
            checks[index] = {
                **scoring._check(rule, observed["affirmed"], evidence="sentence_polarity_v7",
                                 review=bool(observed["review"] and not observed["affirmed"])),
                "polarity": observed,
            }
    return checks


def score_case(case: dict, actual: dict, manifest: dict, thresholds: dict, *, live: bool) -> dict:
    if case["work_type"] == "image":
        return {**scoring_v6.score_case(case, actual, manifest, thresholds, live=live), "evaluator_version": VERSION}
    policy = scoring_v5._policy(actual)
    policy.VERSION = VERSION
    policy.forbidden = forbidden
    result = scoring_v3._score_case(case, actual, manifest, thresholds, live=live, policy=policy)
    if result.get("matching_findings"):
        result["factual_decisions"] = fact_summary(result["matching_findings"])
    return result
