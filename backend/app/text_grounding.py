"""Bound general text review delivery to the evidence for each finding."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from app.criterion_coverage import _sections, normalize_field_value
from app.evidence_validation import is_support_sensitive, reference_support


AUDIT_KEY = "_text_grounding_audit"
METHOD_VERSION = "text-evidence-v1"
WITHHELD = "Cannot assess this finding from the available evidence."
FINDING_FIELDS = ("strengths", "mistakes", "improvements")

_PROPERTY_NAMES = {
    "capacity": "volume", "volume": "volume", "cap": "closure", "cap type": "closure",
    "closure": "closure", "closure type": "closure", "lid type": "closure",
}
_LABEL = re.compile(r"(?:^|[\n.;])\s*(?:[-*] )?([a-z][a-z /-]{1,45}):\s*([^\n.;]+)", re.I)
_VOLUME = re.compile(r"\b(\d+(?:\.\d+)?)\s*(ml|millilit(?:er|re)s?|l|lit(?:er|re)s?)\b", re.I)
_CLOSURE = re.compile(
    r"\b(?:twist(?:[- ]off|[- ]on)?|screw(?:[- ]on)?|snap(?:[- ]on)?|flip[- ]top|push[- ]pull|"
    r"press[- ]fit|crown|threaded|hinged|bayonet|sports?)[- ](?:cap|lid|closure)\b", re.I,
)
_NEGATED = re.compile(r"\b(?:no|not|without|never|neither|none|doesn['’]t|isn['’]t|cannot)\b", re.I)
_AMBIGUOUS = re.compile(r"\?|\b(?:or|either|perhaps|maybe|possible|possibly|pending|tbd|unknown|optional|"
                        r"approx(?:imately)?|around|up to|at least|instead of|for example)\b", re.I)
_MISSING_VALUE = re.compile(r"(?:none(?: supplied| specified| provided)?|not (?:supplied|specified|provided)|omitted)", re.I)
_ABSENCE = re.compile(
    r"\b(?:no\s+(?P<no>[^,.;!?]{2,90})|(?:missing|omits?|lacks?|without)\s+(?P<missing>[^,.;!?]{2,90})|"
    r"(?:does not|doesn't|did not|didn't|fails? to)\s+(?:provide|state|specify|list|include|mention)\s+"
    r"(?P<verb>[^,.;!?]{2,90})|(?P<passive>[\w -]{2,60}?)\s+(?:is|was|were|are)\s+"
    r"(?:missing|not (?:provided|specified|stated|included|listed|mentioned)))\b", re.I,
)
_NON_ABSENCE = re.compile(r"^(?:discrepanc(?:y|ies)|mismatch(?:es)?|errors?|issues?|changes?|concerns?)\b", re.I)
_QUALIFIED = re.compile(r"^(?:verified|approved|authoritative|supporting|current)\b", re.I)
# A negative quality statement ("no unnecessary uncertainty", "no unsupported claims") describes the work or the
# review, not a product field. It is classified from the whole clause, because a list such as "material, medical,
# or environmental claims" ends in the noun that gives it its meaning.
_QUALITY_QUALIFIER = (r"(?:unnecessary|unneeded|needless|unsupported|unsubstantiated|unverified|unapproved|"
                      r"unauthori[sz]ed|prohibited|misleading|excessive|forced|irrelevant|vague|speculative)")
_LIST_WORD = r"(?!(?:so|the|is|are|was|were|be|but|because|which|that|as|to|in|on|for|with|by|of|it|this)\b)[a-z][\w-]*"
_QUALITY_NOUNS = {
    "claims": r"claims?|promises?",
    "uncertainty": r"uncertainty|uncertain (?:language|wording|statements?)|qualifiers?|hedg(?:e|es|ing)|speculation",
    "corrections": r"corrections?|edits?|revisions?|fixes",
    "attribution": r"attributions?",
}
_QUALITY = re.compile(
    rf"^(?:(?:the|a|an|any)\s+)?(?:{_QUALITY_QUALIFIER}\s+)?"
    rf"(?:{_LIST_WORD}(?:\s*,\s*(?:(?:or|and)\s+)?|\s+(?:or|and)\s+|\s+)){{0,5}}?"
    rf"(?:{'|'.join(f'(?P<{kind}>{nouns})' for kind, nouns in _QUALITY_NOUNS.items())})\b", re.I,
)
# Deterministic signals that keep a quality statement unresolved for the verifier and for delivery.
_HEDGE = re.compile(
    r"\?|\b(?:maybe|perhaps|possibl[ey]|probabl[ey]|likely|might|may be|could be|approx(?:imately)?|roughly|"
    r"unclear|unknown|uncertain|unsure|not sure|tbd|to be confirmed|estimated?)\b", re.I,
)
_CLAIM_LANGUAGE = re.compile(
    r"\b(?:certifi\w*|organic|eco[- ]?friendly|sustainab\w*|carbon[- ]neutral|net[- ]zero|recycl\w*|"
    r"biodegradab\w*|compostable|hypoallergenic|anti[- ]?bacterial|antimicrobial|uv protection|upf|spf|"
    r"waterproof|water[- ]resistant|breathable|moisture[- ]wicking|wrinkle[- ]free|stain[- ]resistant|"
    r"guarantee\w*|warrant\w*|clinically|dermatolog\w*|medical|therapeutic|heals?|cures?|relie(?:f|ves?)|"
    r"best|award[- ]winning|discount\w*|sale|free shipping|limited time|lifetime)\b|#1|\d+\s*% off", re.I,
)
_ATTRIBUTION = re.compile(
    r"\b(?:according to|source:|cited|certified by|approved by|endorsed by|recommended by|tested by|"
    r"as seen in)\b|\[\d+\]|https?://", re.I,
)
_FIELD_LABEL = re.compile(r"^[ \t]*(?:[-*+][ \t]+)?(?:\*\*|__|`)?([a-z][a-z /-]{1,45}?)(?:\*\*|__|`)?[ \t]*(?::|[–—])",
                          re.I | re.M)
_MATERIAL = re.compile(
    r"\b(?:accurat\w*|correctly|incorrect\w*|mismatch\w*|discrepanc\w*|specs?|standards?|"
    r"compatib\w*|aligns? with|matches? (?:the|all|reference|specification)|matching|meets? (?:the|all|applicable)|"
    r"certifi\w*|confirmed|verified|substantiat\w*|guarantee\w*|requires?|forbidden|prohibited)\b", re.I,
)
_GENERIC_MATCH = re.compile(
    r"(?:(?:the )?submission )?(?:(?:accurately|correctly) (?:lists?|listed) (?:the )?"
    r"(?:product name and )?(?:product )?features?(?: matching (?:the )?(?:approved )?"
    r"(?:reference|specs?|specifications?))?|accurate feature listing|(?:both |the )?(?:listed )?(?:product )?"
    r"features? match (?:the )?(?:approved )?(?:references?|specs?|specifications?)(?:; no discrepancy found)?)",
    re.I,
)
_SIMPLE_MISMATCH = re.compile(
    r"(?:the )?(?:listed |stated )?(?P<properties>[a-z ]+?) (?:does?|do) not match "
    r"(?:the )?(?:approved )?(?:specs?|specifications?|references?)", re.I,
)
_DISCREPANCY_INTENT = re.compile(r"\b(?:not match|incorrect|mismatch|requires?|differ\w*|correct|replace)\b", re.I)
_EVIDENCE_REQUEST = re.compile(
    r"(?:provide|attach|add|cite|confirm or attach)\s+(?:an? |the )?(?:approved|authoritative|current) "
    r"(?:source|reference|specification)\b(?:\s+(?:addressing|confirming|for|on)\s+"
    r"(?P<property>[\w-]+(?: (?!before\b|that\b|is\b|was\b|has\b|and\b)[\w-]+){0,3}))?", re.I,
)
_PRODUCT_NAME = re.compile(r"(?:(?:identified|includes?|lists?) (?:the )?product name|product name (?:is )?provided)")
_PRODUCT_CONFORMANCE = re.compile(r"\b(?:product specifications?|product specs|listed attributes|features)\b", re.I)
_FIELD_ENDORSEMENT = re.compile(r"\b(?:approved|conforms?|complies|consistent with)\b", re.I)
_FIELD_CORRECTION = re.compile(r"\b(?:mismatch\w*|incorrect|wrong|differs? from|replace|instead of)\b", re.I)
_EDITORIAL = re.compile(
    r"(?:easy to (?:read|scan|follow)|(?:the )?(?:clear|concise|readable|well[- ]structured) [\w -]+|"
    r"(?:add|use|try) (?:a |an )?(?:brief |short |concise |more )?(?:descriptive |introductory )?"
    r"(?:language|sentence|intro(?:duction)?|heading|paragraph|summary)(?: [\w -]+)?)", re.I,
)
_ALIAS = re.compile(r"\s*\(?(?:also (?:called|known as)|aka)\s+", re.I)
_CITATION = r"(?:citations?|footnotes?|bibliograph(?:y|ies)|(?:reference|source) (?:lists?|ids?|links?)|works cited)"
_CITED_OBJECT = r"(?:sources?|references?|specifications?|guidelines?)"
_CITATION_DIRECTIVE = re.compile(
    rf"\b(?:(?:include|add|insert|list|supply|provide|require)\s+(?:[\w-]+\s+){{0,4}}{_CITATION}"
    rf"|cite\s+(?:[\w-]+\s+){{0,5}}{_CITED_OBJECT}"
    rf"|(?:must|shall)\s+(?:cite|reference)\s+(?:[\w-]+\s+){{0,5}}{_CITED_OBJECT}"
    rf"|{_CITATION}\s+(?:is |are )?(?:required|mandatory|needed|necessary))\b", re.I,
)
# "Reference" also means "mention", so only a missing source or reference reads as a citation absence.
_CITATION_ABSENCE = re.compile(
    rf"\b(?:(?:no|missing|lacks?|omits?|without)\s+(?:[\w-]+\s+){{0,4}}{_CITATION}"
    rf"|{_CITATION}\s+(?:is|are|was|were)\s+(?:missing|not (?:included|provided|listed))"
    rf"|(?:does not|doesn't|did not|fails? to)\s+cite\s+(?:[\w-]+\s+){{0,5}}{_CITED_OBJECT}"
    r"|(?:does not|doesn't|did not|fails? to)\s+reference\s+(?:[\w-]+\s+){0,5}(?:sources?|references?)"
    rf"|{_CITED_OBJECT}\s+(?:is|are|was|were)\s+(?:not cited|uncited))\b", re.I,
)
# A stated lack of need is neither a citation demand nor a claim that the submission omits something.
_NO_CITATION_NEED = (
    r"no need|not needed|not necessary|unnecessary|"
    rf"no\s+(?:[\w-]+\s+){{0,4}}{_CITATION}\s+(?:is |are )?(?:needed|necessary|required|expected)"
)
# Permission, prohibition or a stated lack of need. A bare "may" is not permission ("a claim that may be disputed").
_OPTIONAL_CITATIONS = re.compile(
    r"\b(?:optional|if useful|if desired|where relevant|not required|do not|never|"
    r"may (?:optionally )?(?:include|add|insert|list|supply|provide|cite|use|omit|skip)|"
    rf"{_NO_CITATION_NEED})\b", re.I,
)
# Only citation-specific statements are exempt from absence checks. "No unnecessary uncertainty" stays a claim to
# verify; it is checked as a quality statement (see _QUALITY), never as a missing product field.
_NO_CITATION_NEED_STATEMENT = re.compile(
    rf"\b(?:no\s+(?:[\w-]+\s+){{0,4}}{_CITATION}\s+(?:is |are )?(?:needed|necessary|required|expected)"
    rf"|{_CITATION}\s+(?:is |are )?(?:not needed|not necessary|unnecessary|not required)"
    rf"|no need (?:for|to) (?:[\w-]+\s+){{0,4}}(?:{_CITATION}|cite))\b", re.I,
)
_REVIEW_CITATIONS = re.compile(r"\b(?:kalai|evaluator|reviewer|in (?:the )?(?:review|feedback)|internally)\b", re.I)
INAPPLICABLE_CITATIONS = "employee_citations_not_required"


def employee_citation_requirement(task_requirements: list[str]) -> str | None:
    """Only a clear deliverable instruction can make employee citations mandatory."""
    for requirement in task_requirements:
        for clause in re.split(r"[.;\n]", requirement):
            if not (_OPTIONAL_CITATIONS.search(clause) or _REVIEW_CITATIONS.search(clause)) and (
                _CITATION_DIRECTIVE.search(clause) or re.fullmatch(rf"(?:an? )?{_CITATION}", clause.strip(), re.I)
            ):
                return clause.strip()
    return None


def employee_citation_demand(text: str) -> bool:
    return any(not _OPTIONAL_CITATIONS.search(clause) and (
        _CITATION_DIRECTIVE.search(clause) or _CITATION_ABSENCE.search(clause)
    ) for clause in re.split(r"[.;\n]", text))


def _normal(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).rstrip(".! ")


def _property(text: str) -> str:
    name = _normal(text)
    return _PROPERTY_NAMES.get(name, name)


def _material(text: str) -> bool:
    return bool(is_support_sensitive(text) or _MATERIAL.search(text) or _VOLUME.search(text) or _CLOSURE.search(text))


def public_verification_input(value: dict | None) -> dict | None:
    """Retain candidate locator scope for verification audits without returning model assertions."""
    if not value:
        return None
    return {"findings": [
        {key: item[key] for key in ("finding_id", "reference_ids", "allowed_chunks", "source_evidence_valid") if key in item}
        for item in value.get("findings", [])
    ]}


@dataclass(frozen=True)
class Fact:
    value: Decimal | str
    excerpt: str
    equivalents: frozenset[str] = frozenset()


def _facts(text: str, key: str) -> tuple[str, Fact | None]:
    """Recognize explicit values. Open prose without a match cannot establish absence."""
    labels = [match[2].strip() for match in _LABEL.finditer(text) if _property(match[1]) == key]
    if labels and all(_MISSING_VALUE.fullmatch(value) for value in labels):
        # Check the surrounding primary text for competing statements before treating it as missing.
        state, _ = _facts(_LABEL.sub(lambda match: "" if _property(match[1]) == key else match[0], text), key)
        # Only a single record containing the explicit missing marker can
        # establish absence. Other prose can carry an unrecognized value.
        remainder = _LABEL.sub(lambda match: "" if _property(match[1]) == key else match[0], text)
        return ("missing" if state == "unassessable" and not remainder.strip(" .;\n\t") else "ambiguous"), None
    scopes = re.split(r"\.(?=\s|$)|[;\n]", text)
    pattern = {"volume": _VOLUME, "closure": _CLOSURE}.get(key)
    if labels and pattern is None:
        scopes = labels
    facts = {}
    uncertain = False
    for scope in scopes:
        hits = list(pattern.finditer(scope)) if pattern else []
        matches = [match[0] for match in hits] if pattern else [scope.strip()] if labels else []
        if not matches:
            continue
        if _NEGATED.search(scope) or _AMBIGUOUS.search(scope):
            uncertain = True
            continue
        alias = (key == "closure" and len(hits) == 2 and _ALIAS.fullmatch(scope[hits[0].end():hits[1].start()]))
        for excerpt in matches[:1] if alias else matches:
            if key == "volume":
                measure = _VOLUME.fullmatch(excerpt)
                canonical = Decimal(measure[1]) * (1000 if measure[2].casefold().startswith("l") else 1)
            else:
                canonical = re.sub(r"[- ]+", " ", _normal(excerpt))
            equivalents = frozenset({re.sub(r"[- ]+", " ", _normal(matches[1]))}) if alias else frozenset()
            existing = facts.get(canonical)
            if existing:
                equivalents |= existing.equivalents
            facts[canonical] = Fact(canonical, excerpt, equivalents)
    if key == "closure" and len(labels) == 1 and not facts and re.fullmatch(r"[A-Za-z]+(?:[- ][A-Za-z]+){0,4}", labels[0]):
        if not (_NEGATED.search(labels[0]) or _AMBIGUOUS.search(labels[0])):
            return "present", Fact(re.sub(r"[- ]+", " ", _normal(labels[0])), labels[0])
    if uncertain or len(facts) > 1 or labels and not facts:
        return "ambiguous", None
    if facts:
        return "present", next(iter(facts.values()))
    return "unassessable", None


def _quality_kind(clause: str) -> str | None:
    match = _QUALITY.match(clause.strip())
    return next((kind for kind in _QUALITY_NOUNS if match and match[kind]), None)


def _quality_verdict(kind: str, source: str, review_corrections: int | None) -> tuple[str, str | None]:
    """Check what can be checked deterministically. The verifier still decides the rest of the claim."""
    if kind == "corrections":
        # Without corrections there is nothing unnecessary to correct; with any, necessity needs judgment.
        return ("supported", None) if review_corrections == 0 else ("indeterminate", None)
    signal = {"uncertainty": _HEDGE, "claims": _CLAIM_LANGUAGE, "attribution": _ATTRIBUTION}[kind].search(source)
    return ("indeterminate", signal[0]) if signal else ("not_contradicted", None)


def absence_verdicts(text: str, source: str, *, citation_requirement: str | None = None,
                     review_corrections: int | None = None) -> list[dict]:
    """Classify each absence statement before checking it against the submission.

    A recognized product property keeps the field check. A negative quality statement gets a bounded check of its
    own and cannot be read as a missing field. Anything else stays unresolved, exactly as before.
    """
    verdicts = []
    citation_absences = list(_CITATION_ABSENCE.finditer(text)) if citation_requirement else []
    citation_absences += _NO_CITATION_NEED_STATEMENT.finditer(text)
    labels = {_property(match[1]) for match in _FIELD_LABEL.finditer(source)}
    for match in _ABSENCE.finditer(text):
        if any(match.start() < citation.end() and citation.start() < match.end() for citation in citation_absences):
            # Citation placement is task-specific. The generic field parser cannot prove its absence.
            continue
        group = next(name for name, value in match.groupdict().items() if value is not None)
        subject = match[group].strip()
        if _NON_ABSENCE.match(subject) or _QUALIFIED.match(subject):
            continue
        name = re.sub(r"^(?:the |a |an |any )|\s+(?:at all|in (?:the )?submission|was provided|is provided)$", "", subject, flags=re.I)
        key = _property(name)
        recognized = key in _PROPERTY_NAMES.values() or key in labels
        clause = re.split(r"[.;!?\n]", text[match.start(group):], maxsplit=1)[0]
        kind = None if recognized else _quality_kind(clause)
        if kind:
            support, signal = _quality_verdict(kind, source, review_corrections)
            verdicts.append({"property": key, "kind": f"quality:{kind}", "submission_state": "not_a_product_field",
                             "evidence": signal, "support": support})
            continue
        state, fact = _facts(source, key)
        verdicts.append({"property": key, "kind": "product_property" if recognized else "unresolved",
                         "submission_state": state, "evidence": fact.excerpt if fact else None,
                         "support": {"present": "contradicted", "missing": "supported"}.get(state, "indeterminate")})
    return verdicts


def _blocking(verdicts: list[dict]) -> list[dict]:
    """A quality statement with no contrary signal leaves the decision to the verifier."""
    return [item for item in verdicts if item["support"] != "not_contradicted"]


def _comparisons(evidence: str, citations: list[str], properties: set[str]) -> dict[str, tuple[Fact, Fact]]:
    """Compare exact submission evidence with exact, already validated reference quotes."""
    pairs = {}
    for key in sorted(properties):
        state, actual = _facts(evidence, key)
        expected_states = [_facts(quote, key) for quote in citations]
        expected = {fact.value: fact for status, fact in expected_states if status == "present"}
        if state == "present" and len(expected) == 1 and all(status != "ambiguous" for status, _ in expected_states):
            pairs[key] = (actual, next(iter(expected.values())))
    return pairs


def _differences(pairs: dict[str, tuple[Fact, Fact]]) -> list[tuple[Fact, Fact]]:
    return [(actual, approved) for actual, approved in pairs.values()
            if actual.value != approved.value and actual.value not in approved.equivalents]


def _correction(differences: list[tuple[Fact, Fact]]) -> str:
    return " ".join(f"Replace {actual.excerpt} with {approved.excerpt}." for actual, approved in differences)


def _source_strength(feedback: str, evidence: list[str]) -> str | None:
    if not _GENERIC_MATCH.fullmatch(_normal(feedback)):
        return None
    facts = [fact.excerpt for key in ("volume", "closure")
             if (fact := _facts("\n".join(evidence), key)[1])]
    if facts:
        return f"The submission lists {' and '.join(facts)}."
    return None


def _proven_discrepancies(row: dict, result: dict, verdicts: list[dict], source: str) -> list[tuple[Fact, Fact]]:
    """Resolve a bounded discrepancy that the verifier rejected on a false premise."""
    match = _SIMPLE_MISMATCH.fullmatch(_normal(row["feedback"]))
    if row["assessment"] != "needs_work" or not match or result.get("semantic_support_state") != "unsupported":
        return []
    keys = {_property(part) for part in match["properties"].split(" and ")}
    contradicted = {item["property"] for item in verdicts if item["support"] == "contradicted"}
    if not keys <= {"volume", "closure"} or not (keys & contradicted):
        return []
    if result.get("locator_validation_state") != "valid":
        return []
    evidence = "\n".join(row["evidence"])
    pairs = _comparisons(evidence, result["supporting_reference_evidence"], keys)
    # A quote cannot settle the comparison if surrounding primary text is ambiguous.
    if keys != pairs.keys() or any(_facts(source, key)[1] != pair[0] for key, pair in pairs.items()):
        return []
    differences = _differences(pairs)
    if len(differences) != len(keys):
        return []
    return differences


def _contains_value(text: str, value: str) -> bool:
    return bool(value and re.search(rf"(?<!\w){re.escape(normalize_field_value(value))}(?!\w)",
                                    normalize_field_value(text)))


def _factual_endorsements(
    text: str, issues: dict[str, list[dict]], conflicts: dict[str, list[dict]], source_labels: set[str],
) -> set[str]:
    affected = set()

    def mentions_field(sentence: str, label: str) -> bool:
        normalized = normalize_field_value(sentence)
        name = normalize_field_value(label)
        for other in source_labels:
            if other != name and _contains_value(other, name):
                normalized = re.sub(rf"(?<!\w){re.escape(other)}(?!\w)", " ", normalized)
        return _contains_value(normalized, name)

    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        if (not (_CORRECTNESS.search(sentence) or _FIELD_ENDORSEMENT.search(sentence))
                or _NEGATED.search(sentence) or _FIELD_CORRECTION.search(sentence)):
            continue
        for key, components in issues.items():
            if any(
                _contains_value(sentence, item.get("submitted_value", "")) or
                mentions_field(sentence, item.get("submission_label") or item["label"])
                for item in components
            ):
                affected.add(key)
        for key, items in conflicts.items():
            if any(_contains_value(sentence, item["submitted"]) or mentions_field(sentence, item["label"])
                   for item in items):
                affected.add(key)
    return affected


def _field_action(component: dict, suggestions: list[str]) -> tuple[str, str] | None:
    if component.get("submission_comparison") not in {"mismatch", "incorrect"}:
        return None
    label, submitted = component["label"], component["submitted_value"]
    approved = component["evidence"][0]["value"]
    if max(len(submitted), len(approved)) > 100:
        return None
    if component["submission_comparison"] == "mismatch":
        old, new = map(lambda value: re.escape(normalize_field_value(value)), (submitted, approved))
        names = "|".join(re.escape(normalize_field_value(name))
                         for name in {label, component.get("submission_label") or label})
        action = re.compile(
            rf"(?:replace {old} with {new}(?: for (?:the )?(?:{names}))?"
            rf"|(?:change|update|correct) (?:the )?(?:submitted )?(?:{names})"
            rf"(?: from {old})? to (?:the approved value \()?{new}\)?)"
        )
        if not any(action.fullmatch(normalize_field_value(text).rstrip(".").strip()) for text in suggestions):
            return None
    return (f"The submitted {label} ({submitted}) does not match the approved value ({approved}).",
            f"Replace {submitted} with {approved} for {label}.")


_ENVIRONMENTAL_CLAIM = re.compile(
    r"\b(?:organic|eco[- ]friendly|sustainab\w*|carbon[- ]neutral|net[- ]zero|recycl\w*|"
    r"biodegradab\w*|compostable|environmental benefit)\b", re.I,
)
_ENVIRONMENTAL_RESTRICTION = re.compile(
    r"\b(?:do not claim[^.!?\n]*\benvironmental benefits?[^.!?\n]*\bwithout an approved source"
    r"|environmental statements require approved substantiation)\b", re.I,
)


def _claim_removal(original: dict, raw: dict, source: str, scopes: list[dict],
                   suggestions: list[str]) -> tuple[str, str, str] | None:
    # A claim and its proposed removal must refer to the same verbatim submission span.
    if original["assessment"] not in {"needs_work", "partial"} or raw.get("locator_validation_state") != "valid":
        return None
    locators = {}
    for item in raw.get("supporting_reference_locators", []):
        key = item["reference_id"], item["version"], item["chunk_id"]
        locators.setdefault(key, []).append(item["quote"])
    policy = [body for chunk in scopes
              for heading in ("Unsupported claims", "Claims policy")
              for _, body in _sections(heading, chunk["text"], at_end=False)
              if any(quote in body for quote in locators.get(
                  (chunk["reference_id"], chunk["version"], chunk["chunk_id"]), ()
              ))]
    if not any(_ENVIRONMENTAL_RESTRICTION.search(body) for body in policy):
        return None
    for span in original["evidence"]:
        claims = list(_ENVIRONMENTAL_CLAIM.finditer(span))
        if len(claims) != 1:
            continue
        claim = claims[0]
        qualifier = re.search(r"\bcertified\s+$", span[:claim.start()], re.I)
        claim_text = span[qualifier.start() if qualifier else claim.start():claim.end()]
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", source):
            sentence = sentence.strip()
            if (span not in sentence or len(sentence) > 240 or _NEGATED.search(sentence) or _HEDGE.search(sentence)
                    or len(_ENVIRONMENTAL_CLAIM.findall(sentence)) != 1
                    or not any(re.match(r"^\s*remove\s+(?:the\s+)?claim\b", text, re.I)
                               and _contains_value(text, claim_text)
                               for text in suggestions)):
                continue
            # An explicit mention in any authorized source may be a claim-specific approval,
            # exception or dispute. Leave those cases for adjudication.
            if any(_contains_value(chunk["text"], claim_text) for chunk in scopes):
                continue
            return (f"The listing includes an environmental claim that requires approved support: “{sentence}”",
                    f"Remove the claim “{sentence}” unless you have an approved source for it.", sentence)
    return None


def ground_text_review(
    primary: dict, reviewed: dict, results: dict, *, source: str = "", historical: bool = False,
    criterion_descriptors: dict | None = None, blocked_criteria: set[str] | None = None,
    product_name: str = "", specification_scope: dict[str, list[str]] | None = None,
    citation_requirement: str | None = None,
    product_issues: dict[str, list[dict]] | None = None,
    cited_field_conflicts: dict[str, list[dict]] | None = None,
    approved_claim_scope: list[dict] | None = None,
) -> tuple[dict, dict, dict]:
    """Apply one delivery decision to each criterion, responsibility and prose item."""
    delivery, verification = dict(reviewed), {}
    decisions = {}
    originals = {item["criterion_key"]: item for item in primary.get("criteria", [])}
    supported = set()
    verified_match = False
    corrections = []
    deterministic_mistakes = []
    issues = product_issues or {}
    conflicts = cited_field_conflicts or {}
    contradicted_keys = set(conflicts) | {
        key for key, components in issues.items()
        if any(item["submission_comparison"] in {"mismatch", "incorrect"} for item in components)
    }
    source_labels = {normalize_field_value(label) for label in _FIELD_LABEL.findall(source)}
    suggestions = primary.get("improvements", [])
    documented_discrepancies = []
    verified_preservation = []
    review_corrections = len(primary.get("mistakes", []) or []) + len(primary.get("improvements", []) or [])

    def decision(identifier, state, dependencies=(), **details):
        decisions[identifier] = {"support": state, "dependencies": list(dependencies), **details}

    def assess(identifier, text, *, descriptor="", raw=None):
        raw = results.get(identifier, {}) if raw is None else raw
        citation_demand = employee_citation_demand(text)
        if raw.get("reason") == INAPPLICABLE_CITATIONS or (not citation_requirement and citation_demand):
            decision(identifier, "indeterminate", basis=INAPPLICABLE_CITATIONS,
                     submission_absence=[], verifier_absence=[])
            return "indeterminate"
        options = {"citation_requirement": citation_requirement, "review_corrections": review_corrections}
        finding_absences = absence_verdicts(text, source, **options)
        verifier_absences = absence_verdicts(raw.get("explanation", ""), source, **options)
        verdicts = [*finding_absences, *verifier_absences]
        state = reference_support(raw) if raw or citation_demand or _material(descriptor or text) else "supported"
        if any(item["support"] == "contradicted" for item in verdicts):
            state = "contradicted"
        elif any(item["support"] != "supported" for item in _blocking(verdicts)):
            if state == "supported" or not raw:
                state = "indeterminate"
        elif not raw and any(item["kind"] in {"quality:claims", "quality:attribution"} for item in verdicts):
            # The absence of an unsupported claim or attribution is a judgment the verifier has to make.
            state = "indeterminate"
        decision(identifier, state, submission_absence=finding_absences, verifier_absence=verifier_absences)
        return state

    def public_verification(identifier, state, *, local_feedback=None):
        raw = results.get(identifier, {})
        locator = raw.get("locator_validation_state", "not_provided")
        if decisions[identifier].get("basis") == INAPPLICABLE_CITATIONS:
            verification[identifier] = {
                "semantic_support_state": "unsupported", "locator_validation_state": locator,
                "claim_support": "indeterminate", "reason": INAPPLICABLE_CITATIONS,
                "explanation": "The selected task does not require citations in the submitted work.",
                "supporting_reference_evidence": [], "supporting_reference_locators": [],
            }
            return
        resolved = state == "supported" or local_feedback is not None
        contextual_citation = (state == "indeterminate" and raw.get("semantic_support_state") == "unsupported"
                               and locator == "valid")
        if resolved and raw:
            explanation = local_feedback or "The finding is supported by the validated evidence."
        elif state == "contradicted":
            explanation = "The evidence contradicts a material assertion used in this finding."
        elif state == "verification_unavailable":
            explanation = "Evidence verification was unavailable or did not return a valid result."
        else:
            explanation = "The available evidence does not support a definitive finding."
        verification[identifier] = {
            "semantic_support_state": (raw.get("semantic_support_state", "not_applicable") if resolved or contextual_citation
                                       else "unsupported" if state == "contradicted" else "inconclusive"
                                       if state == "indeterminate" else "not_verified"),
            "locator_validation_state": locator, "claim_support": "supported" if resolved else state,
            "explanation": explanation,
            "supporting_reference_evidence": raw.get("supporting_reference_evidence", []) if resolved or contextual_citation else [],
            "supporting_reference_locators": raw.get("supporting_reference_locators", []) if resolved or contextual_citation else [],
            **({"reason": raw["reason"]} if raw.get("reason") else {}),
        }

    delivery["criteria"] = []
    for row in reviewed.get("criteria", []):
        key = row["criterion_key"]
        original = originals[key]
        identifier = f"criterion:{key}"
        raw = results.get(identifier, {})
        descriptor = (criterion_descriptors or {}).get(key, "")
        state = assess(identifier, original["feedback"], descriptor=f"{descriptor} {original['feedback']}")
        if key in issues or key in conflicts:
            actions = [action for component in issues.get(key, [])
                       if (action := _field_action(component, suggestions))]
            corrected = bool(actions)
            if corrected:
                deterministic_mistakes.extend(mistake for mistake, _ in actions)
                corrections.extend(action for _, action in actions)
            state = "contradicted" if key in contradicted_keys else "indeterminate"
            decisions[identifier].update(support=state, basis="approved_product_field_comparison",
                                         delivered_support="supported" if corrected else state)
            feedback = " ".join(action for _, action in actions)
            if not feedback or len(feedback) > 500:
                feedback = "Check the submitted values against the approved product specifications."
            delivery["criteria"].append({**row, "assessment": "needs_work" if corrected else "not_assessable",
                                         "feedback": feedback, "evidence": list(dict.fromkeys(
                                             span for item in issues.get(key, []) for span in
                                             item.get("submission_excerpts", [])))[:12]})
            public_verification(identifier, state)
            continue
        if (issues or conflicts) and (affected := _factual_endorsements(
            original["feedback"], issues, conflicts, source_labels
        )):
            state = "contradicted" if affected & contradicted_keys else "indeterminate"
            decisions[identifier].update(support=state, basis="approved_product_field_comparison",
                                         dependencies=sorted(f"criterion:{name}" for name in affected))
            delivery["criteria"].append({**row, "assessment": "not_assessable", "feedback": WITHHELD, "evidence": []})
            public_verification(identifier, state)
            continue
        if key == "approved_claims" and (removal := _claim_removal(
            original, raw, source, approved_claim_scope or [], suggestions
        )):
            mistake, action, span = removal
            deterministic_mistakes.append(mistake)
            corrections.append(action)
            if state == "supported":
                public_verification(identifier, state)
            else:
                public_verification(identifier, "indeterminate")
            decisions[identifier].update(delivered_support="supported", basis="authorized_claim_policy")
            delivery["criteria"].append({**row, "assessment": "needs_work", "feedback": action, "evidence": [span]})
            continue
        is_match = bool(_GENERIC_MATCH.fullmatch(_normal(original["feedback"])))
        pairs = _comparisons("\n".join(original["evidence"]), raw.get("supporting_reference_evidence", []),
                             {"volume", "closure"}) if reference_support(raw) == "supported" else {}
        if is_match and _differences(pairs):
            state = "contradicted"
            decisions[identifier].update(support=state, basis="validated_specification_comparison")
        if state == "supported" and key in (blocked_criteria or set()):
            state = "indeterminate"
            decisions[identifier].update(support=state, basis="context_coverage")
        if (state == "supported" and citation_requirement and original["assessment"] in {"partial", "needs_work"}
                and _CITATION_ABSENCE.search(original["feedback"])):
            corrections.append("Add the citations required by the task.")
        feedback = None
        if (not historical and state == "contradicted" and key not in (blocked_criteria or set())
            and not _blocking(decisions[identifier]["submission_absence"])):
            scope = (specification_scope or {}).get(identifier, [])
            discrepancies = _proven_discrepancies(original, raw, decisions[identifier]["verifier_absence"], source)
            if discrepancies and scope:
                for name in ("volume", "closure"):
                    cited = _facts("\n".join(raw["supporting_reference_evidence"]), name)[1]
                    scope_state, expected = _facts("\n".join(scope), name)
                    if cited and (scope_state != "present" or _differences({name: (cited, expected)})):
                        discrepancies = []
                        break
            if discrepancies:
                feedback = _correction(discrepancies)
                documented_discrepancies.extend(discrepancies)
        if feedback:
            row = {**original, "feedback": feedback}
            decisions[identifier].update(delivered_support="supported", basis="validated_specification_comparison")
            corrections.append(feedback)
        elif state != "supported":
            row = {**row, "assessment": "not_assessable", "feedback": WITHHELD, "evidence": []}
        elif row["assessment"] != "not_assessable":
            if raw:
                supported.add(_normal(row["feedback"]))
                verified_match |= is_match and row["assessment"] == "met"
            if is_match and row["assessment"] == "met" and pairs:
                verified_values = [actual.excerpt for actual, _ in pairs.values()]
                verified_preservation.append(f"Retain {' and '.join(verified_values)} in the listing.")
            if row["assessment"] in {"needs_work", "partial"} and reference_support(raw) == "supported":
                feedback_text = _normal(row["feedback"])
                differences = [(actual, approved) for actual, approved in _differences(pairs)
                               if _normal(actual.excerpt) in feedback_text and _DISCREPANCY_INTENT.search(feedback_text)]
                if differences:
                    corrections.append(_correction(differences))
                    documented_discrepancies.extend(differences)
        if raw or state != "supported":
            public_verification(identifier, state, local_feedback=feedback)
        delivery["criteria"].append(row)

    delivery["responsibility_assessments"] = []
    for row in reviewed.get("responsibility_assessments", []):
        identifier = f"responsibility:{row['responsibility_id']}"
        text = " ".join([row["reasoning_summary"], *row.get("missing_information", []), *row.get("actionable_guidance", [])])
        state = assess(identifier, text)
        if state != "supported":
            row = {**row, "state": "insufficient_evidence", "reasoning_summary": WITHHELD, "evidence": [],
                   "supporting_references": [], "missing_information": [], "actionable_guidance": []}
        if identifier in results or state != "supported":
            public_verification(identifier, state)
        delivery["responsibility_assessments"].append(row)

    match_dependencies = [f"criterion:{row['criterion_key']}" for row in originals.values()
                          if _GENERIC_MATCH.fullmatch(_normal(row["feedback"]))]
    for field in FINDING_FIELDS:
        kept = []
        for index, text in enumerate(primary.get(field, [])):
            identifier = f"{field}:{index}"
            normalized = _normal(text)
            product_assertion = bool(product_name and not _EDITORIAL.fullmatch(normalized))
            state = assess(identifier, text, descriptor=f"product {text}" if product_assertion else text)
            if field == "strengths" and (issues or conflicts):
                implicated = _factual_endorsements(text, issues, conflicts, source_labels)
                if implicated or (_CORRECTNESS.search(text) and _PRODUCT_CONFORMANCE.search(text)):
                    state = "contradicted" if (implicated or set(issues)) & contradicted_keys else "indeterminate"
                    decision(identifier, state, sorted(f"criterion:{key}" for key in implicated),
                             basis="approved_product_field_comparison")
                    continue
            if decisions[identifier].get("basis") == INAPPLICABLE_CITATIONS:
                continue
            if _blocking(decisions[identifier]["submission_absence"]) and state != "supported":
                continue
            if state == "supported":
                kept.append(text)
            elif (field == "strengths" and product_name and _PRODUCT_NAME.fullmatch(normalized)
                  and re.fullmatch(re.escape(_normal(product_name)), _normal(re.split(r"[.;\n]", source, maxsplit=1)[0]))):
                kept.append(text)
                decision(identifier, "supported", ["primary:product_name"])
            elif normalized in supported:
                kept.append(text)
                decision(identifier, "supported", [key for key, row in originals.items()
                                                   if _normal(row["feedback"]) == normalized])
            elif field == "strengths" and _GENERIC_MATCH.fullmatch(normalized):
                dependencies = [decisions[key]["support"] for key in match_dependencies]
                if verified_match and len(dependencies) == 1 and dependencies[0] == "supported":
                    kept.append(text)
                    decision(identifier, "supported", match_dependencies)
                elif not historical:
                    literal = None
                    if len(match_dependencies) == 1:
                        row = originals[match_dependencies[0].split(":", 1)[1]]
                        literal = _source_strength(row["feedback"], row["evidence"])
                    if literal and all(_facts(source, key)[0] != "ambiguous" for key in ("volume", "closure")):
                        kept.append(literal)
                        decision(identifier, dependencies[0] if len(dependencies) == 1 else "indeterminate",
                                 match_dependencies, replacement=literal)
            elif field == "improvements" and (request := _EVIDENCE_REQUEST.match(text)):
                property_name = request["property"]
                guidance = (f"Provide a current approved source addressing {property_name}." if property_name
                            else "Provide a current approved source for this assessment.")
                kept.append(guidance)
                decision(identifier, "indeterminate", replacement=guidance)
        delivery[field] = list(dict.fromkeys(kept))[:5]

    if corrections:
        delivery["improvements"] = list(dict.fromkeys([*corrections, *delivery["improvements"]]))[:5]
        delivery["mistakes"] = list(dict.fromkeys([
            *deterministic_mistakes, *delivery["mistakes"],
            *(f"{actual.excerpt} is incorrect for this listing." for actual, _ in documented_discrepancies),
        ]))[:5]
    elif verified_preservation:
        delivery["improvements"] = list(dict.fromkeys([*delivery["improvements"], *verified_preservation]))[:5]
    # Guidance is assembled from projected findings and application diagnostics.
    delivery["guidance"] = []
    return delivery, verification, decisions


_CORRECTNESS = re.compile(r"\b(?:correct(?:ly)?|accurate(?:ly)?|match(?:es|ing)?|right|valid)\b", re.I)
_PRESENCE = re.compile(r"\b(?:listed|lists?|included|includes?|present|provided|provides?|given|stated|states?|shown)\b",
                       re.I)
_GROUP = re.compile(r"\b(?:all\s+)?(?:mandatory|required)\s+(?:fields?|information|details?|elements?)\b", re.I)
_FILLER = frozenset("""a an the and or of to in on for with per its it is are was were be been all each every this
these those your work submission listing copy product follows follow uses use includes include has have shows show
keeps keep lists list provides provide states state gives give""".split())


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9%]+", unicodedata.normalize("NFKC", text).casefold())


def _same_stem(left: str, right: str) -> bool:
    shorter, longer = sorted((left, right), key=len)
    return left == right or (len(shorter) >= 4 and longer.startswith(shorter))


def preserve_verified_strengths(
    primary: dict, kept: list[str], decisions: dict, *, supported_criteria: dict[str, dict], coverage_rows: list[dict],
) -> list[str]:
    """Restore a withheld strength only when every proposition in it is already established in this delivery.

    Sources are the delivered criteria that passed delivery with semantic, configured-field or local-artifact
    support, and the field comparisons behind them. A strength needs all of its parts covered: a correctness
    claim about a field needs a matching configured comparison or a verified finding naming that field; a
    presence claim needs a complete local check; any other wording must be contained in one supported finding.
    Contradicted, negated and partially supported strengths stay withheld. No new inference is requested.
    """
    rows = [row for row in coverage_rows
            if any(key in supported_criteria for key in row.get("rubric_criterion_ids", []))]
    fields: dict[str, list[tuple[dict, str]]] = {}
    for row in rows:
        criterion = next(key for key in row["rubric_criterion_ids"] if key in supported_criteria)
        for component in row.get("knowledge_components", []):
            for label in {component.get("label"), component.get("submission_label")} - {None}:
                fields.setdefault(_normal(label), []).append((component, criterion))
    presence_rows = [
        row for row in rows if row.get("knowledge_components") and not row.get("knowledge_gap")
        and row.get("knowledge_status") == "available"
        and all(item["source"] == "artifact" and item["status"] == "available"
                and (item.get("submission_label") or item.get("submission_format"))
                for item in row["knowledge_components"])
    ]
    verified_text = {key: _words(f"{value.get('name', '')} {value['feedback']}")
                     for key, value in supported_criteria.items() if value.get("basis") == "semantic_verification"}
    result = list(kept)
    seen = [set(_words(text)) - _FILLER for text in result]
    for index, text in enumerate(primary.get("strengths", []) or []):
        identifier = f"strengths:{index}"
        record = decisions.get(identifier, {})
        if text in kept or record.get("support") in {"supported", "contradicted"} or record.get("replacement") \
                or record.get("basis") in {INAPPLICABLE_CITATIONS, "approved_product_field_comparison"} \
                or _blocking(record.get("submission_absence", [])):
            continue
        normalized = _normal(text)
        dependencies, outcome = set(), None
        if _NEGATED.search(text):
            outcome = "negated"
        remainder = normalized
        correctness = bool(_CORRECTNESS.search(text))
        for label in sorted(fields, key=len, reverse=True):
            if outcome or not re.search(rf"\b{re.escape(label)}\b", remainder):
                continue
            remainder = re.sub(rf"\b{re.escape(label)}\b", " ", remainder)
            sources = fields[label]
            if any(component.get("submission_comparison") == "incorrect" for component, _ in sources):
                outcome = "contradicted"
                break
            matched = [criterion for component, criterion in sources if component.get("submission_comparison") == "match"]
            present = [criterion for component, criterion in sources
                       if component["source"] == "artifact" and component["status"] == "available"]
            named = [key for key, words in verified_text.items()
                     if all(any(_same_stem(part, word) for word in words) for part in label.split())]
            if matched:
                dependencies.update(matched)
            elif not correctness and present:
                dependencies.update(present)
            elif named:
                dependencies.update(named)
            else:
                outcome = "partially_supported"
        if not outcome and (group := _GROUP.search(remainder)):
            remainder = remainder[:group.start()] + " " + remainder[group.end():]
            complete = [key for row in presence_rows for key in row["rubric_criterion_ids"] if key in supported_criteria]
            if _PRESENCE.search(text) and complete:
                dependencies.update(complete)
            else:
                outcome = "partially_supported"
        rest = [word for word in _words(_CORRECTNESS.sub(" ", _PRESENCE.sub(" ", remainder))) if word not in _FILLER]
        if not outcome and rest:
            container = next((key for key, words in verified_text.items()
                              if all(any(_same_stem(part, word) for word in words) for part in rest)), None)
            if container:
                dependencies.add(container)
            else:
                outcome = "partially_supported"
        if not outcome and not dependencies:
            outcome = "partially_supported"
        content = set(_words(text)) - _FILLER
        if not outcome and any(content <= other for other in seen):
            outcome = "duplicate"
        if outcome:
            decisions.setdefault(identifier, {"support": "indeterminate", "dependencies": []})["preservation"] = outcome
            continue
        result.append(text)
        seen.append(content)
        decisions.setdefault(identifier, {}).update(
            support="supported", dependencies=sorted(f"criterion:{key}" for key in dependencies),
            basis="verified_proposition_support", preservation="restored",
        )
    return list(dict.fromkeys(result))[:5]
