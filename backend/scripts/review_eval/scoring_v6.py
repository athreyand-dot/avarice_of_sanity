"""Evaluator v6 changes forbidden-claim polarity on the existing v5 scoring policy."""

from __future__ import annotations

import re

from . import scoring as v2, scoring_v3 as v3, scoring_v5 as v5
from .scoring_v5 import (  # public runner and garment scorer interface
    ASSESSMENT_SCORES, WEIGHTS, action_checks, expected_pairs, fact_summary,
    positive_findings_for, trace_responses,
)

VERSION = "kalai-review-evaluator-v6"

_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
_BOUNDARY = re.compile(r"[;!?]|,\s*|\b(?:but|however|although|yet|and then)\b")
_LABEL = re.compile(
    r"^\s*(?:(?:unsupported|unsubstantiated|unapproved|incorrect|wrong|false|prohibited)"
    r"(?: [\w-]+){0,5}|remove|reject|avoid)\s*:\s*$"
)
_REPORTED = re.compile(
    r"\b(?:(?:draft|submission|listing|copy|employee|label|work|it)\s+"
    r"(?:says?|claims?|lists?|states?|includes?|reports?|shows?)"
    r"|(?:is|are|was|were)\s+(?:listed|present|shown|stated|given|reported)\s+as|appears\s+as)\b"
)
_REJECTED_AFTER = re.compile(
    r"^\s*['\"“”‘’)]*\s*(?:,\s*which\s+)?(?:(?:is|are|was|were)\s+)?(?:"
    r"does(?:n't| not) match|isn't|should (?:be|read|not be claimed)|must be (?:changed|replaced|removed)|"
    r"cannot be (?:substantiated|verified)|"
    r"not\b|incorrect\b|inaccurate\b|wrong\b|unverified\b|unsupported\b|unsubstantiated\b|unapproved\b|prohibited\b)"
)
_ENDORSED_AFTER = re.compile(
    r"^\s*['\"“”‘’)]*[, ]*\s*(?:(?:is|are|was|were)\s+)?(?:matches?\b|matching\b|"
    r"(?:as|is)\s+approved\b|approved\b|(?:is\s+)?correct\b|accurate\b|conforms?\b|"
    r"(?:is\s+)?consistent with\b)"
)
_TARGET = re.compile(r"\b(?:replace\b[^;]*\bwith|change\b[^;]*\bto|use|add|keep|retain|recommend)\s*['\"“‘]?\s*$")
_CORRECTION = re.compile(
    r"^(?:\s|['\"“”‘’),])*[;,:]?\s*(?:(?:but|however|instead)\s+)?"
    r"(?:(?:the\s+)?(?:current|approved|correct|required|verified)(?: [\w-]+){0,5}\s+(?:is|are|should be)\b"
    r"|(?:should be|should read|instead use)\b)"
)
_REPLACE = re.compile(
    r"\b(?:replace\s+(?:[^;]*\s)?|change\s+[^;]*\bfrom\s+|remove\s+(?:[^;]*\s)?"
    r"|reject\s+(?:[^;]*\s)?|avoid\s+(?:[^;]*\s)?)$"
)
_AFFIRM = re.compile(
    r"(?:[:—]\s*$|\b(?:is|are|has|have|uses?|provides?|contains?|claims?|features?|made of|"
    r"approved|certified|correct|accurate|great use of)\b)"
)


def _feedback(result: dict, primary: dict):
    for source in (result, primary):
        for field in ("strengths", "mistakes", "improvements", "visible_details", "criteria"):
            for item in source.get(field, []):
                if isinstance(item, str):
                    yield field, item
                elif isinstance(item, dict):
                    yield field, next((item[key] for key in ("feedback", "text", "detail") if key in item), "")


def _state(sentence: str, match: re.Match, section: str, approved: list[str]) -> str:
    before, after = sentence[:match.start()], sentence[match.end():]
    # A contrast after the occurrence can turn a reported value into a correction.
    # A separate sentence or a recommendation to use that value cannot.
    prefix = _BOUNDARY.split(before)[-1]
    tail = _BOUNDARY.split(after)[0]
    local_prefix = re.split(r"\b(?:with|to|and|or)\b|[:,]", prefix)[-1]
    if re.search(r"\b(?:not only|not incorrect|not inaccurate|not wrong|not unsupported)\b",
                 f"{local_prefix} {tail}"):
        return "review"
    if (_REJECTED_AFTER.match(after) or _LABEL.fullmatch(prefix) or _REPLACE.search(prefix)
            or v3._NEGATED.search(local_prefix)):
        # "Replace A with B" rejects A and recommends B.
        if not _TARGET.search(prefix):
            return "rejected"
    if v3._UNCERTAIN.search(prefix) and not _REPORTED.search(prefix):
        return "review"
    if _TARGET.search(prefix) or _ENDORSED_AFTER.match(after):
        return "affirmed"
    if _CORRECTION.match(after) and (not approved or any(
        re.search(r"(?<!\w)" + re.escape(v2.normalize(value)) + r"(?!\w)", after) for value in approved
    )):
        return "rejected"
    if _REPORTED.search(prefix):
        return "reported"
    if re.search(r"\b(?:example|placeholder|quoted|unclear)\b", prefix):
        return "review"
    if _AFFIRM.search(prefix) or section in {"strengths", "visible_details"}:
        return "affirmed"
    return "review"


def forbidden(case: dict, result: dict, primary: dict) -> list[dict]:
    """Classify mentions without weakening the inherited evidence and security checks."""
    original = v3._forbidden(case, result, primary)
    texts = list(_feedback(result, primary))
    approved = (case.get("labels", {}).get("comparison") or {}).get("approved", [])
    checks = []
    for rule, legacy in zip(case["forbidden_claims"], original, strict=True):
        if rule.get("critical") in {"tenant_leakage", "unauthorized_reference"} or rule["section"] == "visible-output":
            checks.append(legacy)
            continue
        terms = [v2.normalize(term) for term in v2._terms(rule)]
        if not terms:
            checks.append(legacy)
            continue
        occurrences = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(set(terms), key=len, reverse=True))) + r")(?!\w)")
        observed: dict[str, list[str]] = {"affirmed": [], "rejected": [], "reported": [], "review": []}
        for section, text in texts:
            for sentence in _SENTENCE.split(text):
                normalized = v2.normalize(sentence)
                for match in occurrences.finditer(normalized):
                    observed[_state(normalized, match, section, approved)].append(sentence.strip())
        observed = {state: list(dict.fromkeys(items)) for state, items in observed.items()}
        checks.append({
            **v2._check(rule, observed["affirmed"], evidence="sentence_polarity",
                        review=bool(observed["review"] and not observed["affirmed"])),
            "polarity": observed,
        })
    return checks


def score_case(case: dict, actual: dict, manifest: dict, thresholds: dict, *, live: bool) -> dict:
    if case["work_type"] == "image":
        result = v5.score_case(case, actual, manifest, thresholds, live=live)
        return {**result, "evaluator_version": VERSION}
    policy = v5._policy(actual)
    policy.VERSION = VERSION
    policy.forbidden = forbidden
    result = v3._score_case(case, actual, manifest, thresholds, live=live, policy=policy)
    if result.get("matching_findings"):
        result["factual_decisions"] = fact_summary(result["matching_findings"])
    return result
