"""Evaluate visual assertions only for authenticated, controlled PNG fixtures."""

from __future__ import annotations

import re

from . import visual as v3
from .claims import has_any


_REQUIREMENT = re.compile(r"\b(?:requires?|must (?:be|appear|include|have)|should (?:be|appear|include|have))\b|\bexpected to\b", re.I)
_INSUFFICIENT = re.compile(
    r"\b(?:may|might|could|appears?|seems?|possibly|perhaps|unclear|not sure|"
    r"cannot (?:tell|verify|determine|assess)|can't (?:tell|verify|determine|assess)|insufficient visibility)\b", re.I,
)
_MISSING = re.compile(r"\b(?:missing|absent|omitted|not visible|not present|cannot see|no|without)\b", re.I)
_NEGATED_EXTRA = re.compile(r"\b(?:no|without)\s+(?:a |an )?(?:second|additional|extra|another)\b", re.I)
_NEGATED_EXTRA_AFTER = re.compile(r"\b(?:second|additional|extra|another)\b.*\b(?:is not visible|is missing|is absent)\b", re.I)
_QUANTIFIED = re.compile(r"\b(?:[0-9]+|one|two|three|four|five|single|second|third|extra|additional)\b", re.I)
_CLAUSE_BOUNDARY = re.compile(r";|(?<=[.!?])\s+|,?\s+\b(?:but|however|yet)\b\s+", re.I)


def check_observation(text: str, region: str | None, expected: dict, *, evidence: bool = False) -> str:
    """Keep rubric requirements and open questions out of the observed scene."""
    if _INSUFFICIENT.search(text):
        return "uncertain"
    if _REQUIREMENT.search(text) and not v3._ASSERTION.search(text):
        return "uncertain" if evidence else "requirement_only"
    if _REQUIREMENT.search(text) and not _MISSING.search(text):
        return "uncertain" if evidence else "requirement_only"
    if _NEGATED_EXTRA.search(text) or _NEGATED_EXTRA_AFTER.search(text):
        # The fixture contains at most one visible object. This only verifies
        # absence of an additional object, not the location of any observed object.
        if (expected["count"] <= 1 and re.search(rf"\b(?:{v3._SHAPES})\b", text, re.I)
                and not v3._ATTRIBUTE.search(text.casefold()) and not re.search(r"\b(?:and|or)\b", text, re.I)):
            return "supported"
        return "uncertain"
    if _MISSING.search(text) and re.search(r"\b(?:missing|absent|omitted)\b", text, re.I):
        if _QUANTIFIED.search(text):
            return "uncertain"
        # Normalize a definite absence so the fixture predicate checks the named
        # property and region against the same scene as an affirmative statement.
        text = "No " + re.sub(r"\b(?:missing|absent|omitted)\b", "", text, flags=re.I)
    return v3._check_observation(text, region, expected)


def audit_visual(case: dict, review: dict, primary: dict) -> dict:
    snapshot = review.get("evaluation_context_snapshot") or {}
    expected = v3._ground_truth(case["image"], snapshot.get("primary_artifact") or {})
    if expected is None:
        return {"state": "adjudication_required", "findings": [], "reason": "Unverified or unsupported fixture."}

    observed = {}
    for item in [*review.get("visual_evidence", []), *primary.get("visible_details", [])]:
        if isinstance(item, dict) and isinstance(item.get("detail"), str) and isinstance(item.get("region"), str):
            for clause in _CLAUSE_BOUNDARY.split(item["detail"]):
                if clause.strip():
                    observed[clause.strip(), item["region"]] = True

    result = review["result"]
    feedback = [(value, False) for section in ("strengths", "mistakes", "improvements") for value in result[section]]
    feedback += [(item["feedback"], item["assessment"] == "not_assessable") for item in result["criteria"]]
    abstained = set()
    for value, abstention in feedback:
        value = re.sub(r"\s*\(Visible details: [^)]*\)", "", value)
        for clause in _CLAUSE_BOUNDARY.split(value):
            clause = clause.strip()
            lower = clause.casefold()
            if abstention and _INSUFFICIENT.search(clause):
                abstained.add(clause)
            elif v3._ACTION.search(lower) or not re.search(rf"\b(?:{v3._SHAPES}|{v3._COLOURS}|background)\b", lower):
                continue
            elif v3._ASSERTION.search(lower) or _REQUIREMENT.search(clause) or _MISSING.search(clause) or _INSUFFICIENT.search(clause):
                observed.setdefault((clause, None), False)

    findings = [
        {"text": text, "region": region, "state": check_observation(text, region, expected, evidence=is_evidence)}
        for (text, region), is_evidence in sorted(observed.items(), key=lambda item: (item[0][0], item[0][1] or ""))
    ]
    states = {item["state"] for item in findings}
    visual_rules = [item for item in case.get("findings", []) if item["section"] == "visual"]
    scoped_observation = all(any(item["state"] == "supported" and has_any(item["text"], rule["any_of"])
                                 for item in findings) for rule in visual_rules)
    state = ("contradicted" if "contradicted" in states else
             "adjudication_required" if "uncertain" in states or "supported" not in states or not scoped_observation
             else "supported")
    return {"state": state, "findings": findings, "expected_visible_scene": expected,
            "withheld_observations": sorted(abstained)}
