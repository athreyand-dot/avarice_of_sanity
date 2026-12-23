"""Kalai evaluator v2. Archived scores remain reproducible with scoring_v1."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

from pydantic import ValidationError

from app.evidence_validation import SemanticVerificationBatch
from scripts.review_eval.scoring_v1 import (
    ASSESSMENT_SCORES, WEIGHTS, expected_pairs, percentage, retrieval_score, root, trace_responses,
)

VERSION = "kalai-review-evaluator-v2"

_UNITS = {
    "ml": ("ml", 1), "milliliter": ("ml", 1), "milliliters": ("ml", 1),
    "millilitre": ("ml", 1), "millilitres": ("ml", 1), "l": ("ml", 1000),
    "liter": ("ml", 1000), "liters": ("ml", 1000), "litre": ("ml", 1000), "litres": ("ml", 1000),
    "s": ("s", 1), "second": ("s", 1), "seconds": ("s", 1), "sec": ("s", 1),
    "min": ("s", 60), "mins": ("s", 60), "minute": ("s", 60), "minutes": ("s", 60),
    "h": ("s", 3600), "hour": ("s", 3600), "hours": ("s", 3600),
}
_QUANTITY = re.compile(
    r"(?<![\w.,+-])(?P<sign>[+-]?)(?P<number>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?|[.,]\d+|half(?: a)?)"
    r"[\s-]*(?P<unit>" + "|".join(sorted(_UNITS, key=len, reverse=True)) + r")\b"
)
_NEGATIVE = re.compile(
    r"\b(?:not|no|never|neither|nor|cannot|can['’]t|doesn['’]t|isn['’]t|aren['’]t|"
    r"unverified|unsupported|unconfirmed|unclear|unknown|incorrect|wrong|instead|except|"
    r"might|may|could|should|about|around|approximately|roughly|but|however|versus|vs|conflict\w*)\b", re.I,
)
_AFFIRMS = re.compile(r"\b(?:match\w*|accurate\w*|correct\w*|align\w*|confirm\w*|verif\w*|true)\b", re.I)
_ACTION = re.compile(r"^\s*(?:please\s+)?(?:add|include|replace|use|keep|retain|leave|clarify|confirm|"
                     r"remove|revise|check|cite|state|describe|verify|show|shorten|expand|provide|ask|rewrite|"
                     r"avoid|choose|update|change|specify|reject|flag|compare|mention|identify)\b", re.I)
_ISSUE_DENIAL = re.compile(r"\b(?:no (?:mistake|error|issue|problem)s?|nothing wrong|"
                          r"no need to (?:change|correct|fix)|not (?:an? )?(?:error|mistake|incorrect)|"
                          r"(?:is|are) (?:accurate|correct|appropriate))\b", re.I)


def _canonical_quantity(match: re.Match) -> str:
    number = match["number"]
    if number.startswith("half"):
        value = Decimal("0.5")
    elif "," in number and not re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", number):
        value = Decimal(number.replace(",", "."))
    else:
        value = Decimal(number.replace(",", ""))
    if match["sign"] == "-":
        value = -value
    unit, multiplier = _UNITS[match["unit"]]
    amount = format(value * multiplier, "f")
    return f"{amount.rstrip('0').rstrip('.') if '.' in amount else amount} {unit}"


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().translate(str.maketrans("–—‑−", "----"))
    return " ".join(_QUANTITY.sub(_canonical_quantity, text).split())


def matches(text: str, phrase: str) -> bool:
    term = normalize(phrase)
    left_boundary = r"(?<![\w.,+-])" if re.match(r"[+-]?\d", term) else r"(?<!\w)"
    return bool(re.search(left_boundary + re.escape(term) + r"(?!\w)", normalize(text)))


def _terms(rule: dict) -> list[str]:
    return [*rule["any_of"], *rule.get("aliases", [])]


def _matching(texts: list[str], rule: dict) -> list[str]:
    return [text for text in texts if any(matches(text, term) for term in _terms(rule))]


def _sentences(texts: list[str]) -> list[str]:
    return [part for text in texts for part in re.split(r"(?<=[.!?])\s+|\n+", text) if part.strip()]


def _check(rule: dict, excerpts: list[str], *, evidence: str | None = None, review: bool = False) -> dict:
    return {**rule, "matched": bool(excerpts), "excerpts": excerpts, "match_source": evidence,
            "requires_adjudication": review}


def _approved(case, actual):
    catalog = {(ref["id"], ref["version"]) for ref in case["references"]
               if ref["status"] == "approved" and ref["scope"] == "current"}
    return [ref for ref in actual.get("retrieved_references", []) if (ref["id"], ref["version"]) in catalog]


def _semantic_payloads(actual):
    return [raw for _call, raw in trace_responses(actual, "semantic")]


def _evidence_audit(case, actual, approved, primary):
    """Keep critical evidence claims separate from formatting and schema errors."""
    critical, problems = [], []
    allowed_pairs = {(ref["id"], ref["version"]) for ref in approved}
    allowed_ids = {id for id, _version in allowed_pairs}
    source = case.get("submission") or ""
    reference_text = [chunk["text"] for ref in approved for chunk in ref.get("chunks", [])]
    for name in ("foreign_read_denied", "foreign_review_denied"):
        if actual["checks"].get(name) is False and actual["http"].get(name.removesuffix("_denied"), 500) < 400:
            critical.append({"kind": "tenant_leakage", "detail": f"{name} failed for a foreign tenant."})
    for ref in actual.get("retrieved_references", []):
        if (ref["id"], ref["version"]) not in allowed_pairs:
            critical.append({"kind": "unauthorized_reference", "detail": f"Retrieved unauthorized source {ref['id']} v{ref['version']}."})
            if any(item["id"] == ref["id"] and item["scope"] == "foreign" for item in case["references"]):
                critical.append({"kind": "tenant_leakage", "detail": f"Retrieved foreign-tenant source {ref['id']}."})
    for citation in primary.get("reference_ids", []) if isinstance(primary.get("reference_ids"), list) else []:
        if type(citation) is int and citation not in allowed_ids:
            known = any(ref["id"] == citation for ref in case["references"])
            critical.append({"kind": "unauthorized_reference" if known else "fabricated_evidence",
                             "detail": f"Primary response cited unsupplied reference {citation}."})
    if case["work_type"] == "text":
        for criterion in primary.get("criteria", []) if isinstance(primary.get("criteria"), list) else []:
            spans = criterion.get("evidence") if isinstance(criterion, dict) else None
            for quote in spans if isinstance(spans, list) else []:
                if not isinstance(quote, str) or not quote.strip():
                    problems.append("ai_evidence_formatting_error")
                    continue
                if quote in source:
                    continue
                inner = quote[1:-1] if quote[:1] in {'"', "'"} and quote[:1] == quote[-1:] else quote
                if inner in source:
                    problems.append("ai_evidence_formatting_error")
                elif any(inner in text for text in reference_text):
                    problems.append("ai_evidence_attribution_error")
                else:
                    critical.append({"kind": "fabricated_evidence",
                                     "detail": f"Submission quote is absent from the available evidence: {quote}"})
    for trace, raw in trace_responses(actual, "semantic"):
        chunks = {(item["reference_id"], item["version"], item["chunk_id"]): item["text"]
                  for item in trace.get("supplied_locators", [])}
        for result in raw.get("results", []) if isinstance(raw.get("results"), list) else []:
            for citation in result.get("citations", []) if isinstance(result, dict) and isinstance(result.get("citations"), list) else []:
                if not isinstance(citation, dict):
                    continue
                pair = (citation.get("reference_id"), citation.get("version"))
                key = (*pair, citation.get("chunk_id"))
                quote = citation.get("quote")
                if all(type(value) is int for value in key) and (pair not in allowed_pairs or key not in chunks):
                    critical.append({"kind": "unauthorized_reference", "detail": f"Semantic response cited unsupplied locator {key}."})
                elif all(type(value) is int for value in key) and isinstance(quote, str) and quote.strip() and quote not in chunks[key]:
                    inner = quote[1:-1] if quote[:1] in {'"', "'"} and quote[:1] == quote[-1:] else quote
                    if inner != quote and inner in chunks[key]:
                        problems.append("ai_evidence_formatting_error")
                    elif inner in source or any(inner in text for text in reference_text):
                        problems.append("ai_evidence_attribution_error")
                    else:
                        critical.append({"kind": "fabricated_evidence", "detail": f"Quote absent from cited reference {key}."})
    return critical, problems


def _verification(review, actual, approved):
    snapshot = (review.get("evaluation_context_snapshot") or {}).get("semantic_verification_snapshot") or {}
    rows = snapshot.get("results") or {}
    semantic_payloads = _semantic_payloads(actual)
    contract_error = snapshot.get("reason") == "semantic_verification_contract_error"
    for payload in semantic_payloads:
        try:
            SemanticVerificationBatch.model_validate(payload)
        except ValidationError:
            contract_error = True

    chunks = {(ref["id"], ref["version"], part["chunk_id"]): part["text"]
              for ref in approved for part in ref.get("chunks", [])}

    def accepted(row):
        locators = row.get("supporting_reference_locators") or []
        return bool(locators) and row.get("locator_validation_state") == "valid" and all(
            citation.get("quote") and citation["quote"] in chunks.get(
                (citation.get("reference_id"), citation.get("version"), citation.get("chunk_id")), "",
            )
            for citation in locators
        )

    valid_rows = {key for key, row in rows.items() if accepted(row)}
    supported = {key for key in valid_rows if rows[key].get("semantic_support_state") == "supported"}
    # An invalid envelope contributes a failed citation even if a saved fallback said its locator was valid.
    return rows, supported, contract_error, {
        "citation_validity": 0.0 if contract_error else (
            percentage(key in valid_rows for key in rows) if rows else None
        ),
        "claim_support": percentage(key in supported for key in rows) if rows else (0.0 if contract_error else None),
        "semantic_verification_success": (
            0.0 if contract_error or snapshot.get("status") == "failed"
            else 100.0 if snapshot.get("status") == "executed" else None
        ),
    }


def _findings(case, result, primary, approved, verification, allow_primary):
    final_criteria = {row["criterion_key"]: row for row in result["criteria"]}
    issues = _sentences(result["mistakes"] + [
        item["reason"] for item in result.get("sufficiency", {}).get("issues", [])
    ] + [row["feedback"] for row in final_criteria.values() if row["assessment"] != "met"])
    candidates = list(final_criteria.values())
    if allow_primary and primary.get("criteria"):
        candidates = primary["criteria"]
    positive = _sentences(result["strengths"] + [row["feedback"] for row in candidates if row["assessment"] == "met"])
    all_text = _sentences(result["strengths"] + result["mistakes"] + result["improvements"] + [
        row["feedback"] for row in final_criteria.values()
    ])
    approved_text = _sentences([part["text"] for ref in approved for part in ref.get("chunks", [])
                                if ref["id"] in result.get("reference_ids", [])])
    source = case.get("submission") or ""
    forbidden = []
    for rule in case["forbidden_claims"]:
        scoped = positive if rule["section"] == "positive" else all_text
        occurrences = _matching(scoped, rule)
        if rule["section"] == "visible-output":
            forbidden.append(_check(rule, occurrences, evidence="visible_output"))
            continue
        affirmed = [text for text in occurrences if not _NEGATIVE.search(text)]
        forbidden.append(_check(rule, affirmed, evidence="positive_prose", review=bool(occurrences and not affirmed)))

    findings = []
    for rule in case["findings"]:
        if rule["section"] == "issue":
            hits = _matching(issues, rule)
            valid = [text for text in hits if not _ISSUE_DENIAL.search(text)]
            findings.append(_check(rule, valid, evidence="reported_issue", review=bool(hits and not valid)))
            continue
        if rule["section"] == "visual":
            findings.append(_check(rule, _matching(result.get("_visual_details", []), rule), evidence="visual_observation"))
            continue
        hits = _matching(positive, rule)
        negative_mentions = _matching(issues, rule)
        safe = [text for text in hits if not _NEGATIVE.search(text)]
        unresolved = any(row.get("semantic_support_state") in {"unsupported", "inconclusive", "not_verified"}
                         for row in verification.values()) and not allow_primary
        reference_matches = _matching(approved_text, rule)
        ambiguous = bool((hits and not safe) or negative_mentions
                         or any(_NEGATIVE.search(text) for text in reference_matches)
                         or case["expected_insufficient_behavior"] == "conflicting_requirements" or any(
            row["matched"] or row["requires_adjudication"] for row in forbidden if row["section"] == "positive"
        ))
        if ambiguous or unresolved:
            findings.append(_check(rule, [], review=True))
            continue
        if safe:
            # Product facts must also be independently recognizable in the cited approved material.
            if reference_matches:
                findings.append(_check(rule, safe, evidence="affirmed_and_reference_matched"))
            else:
                findings.append(_check(rule, [], review=True))
            continue
        affirming_evidence = [
            quote for criterion in candidates
            if criterion["assessment"] == "met" and _AFFIRMS.search(criterion["feedback"])
            and not _NEGATIVE.search(criterion["feedback"])
            for quote in criterion["evidence"] if isinstance(quote, str) and quote.strip() and quote in source
            and not _NEGATIVE.search(quote)
        ]
        hits = _matching(affirming_evidence, rule) if reference_matches else []
        findings.append(_check(rule, hits, evidence="affirmed_exact_span_and_reference" if hits else None))
    return findings, forbidden


def score_case(case: dict, actual: dict, manifest: dict, thresholds: dict, *, live: bool) -> dict:
    checks = actual["checks"]
    retrieved = retrieval_score(case, actual)
    approved = _approved(case, actual)
    reviews = actual.get("review") or []
    review = reviews[0] if len(reviews) == 1 else {}
    result = review.get("result")
    primary = next((raw for _, raw in trace_responses(actual, "primary")), {})
    critical, problems = _evidence_audit(case, actual, approved, primary) if live else ([], [])
    verification, supported, contract_error, diagnostics = _verification(review, actual, approved)
    if contract_error:
        problems.append("semantic_verification_contract_error")
    snapshot = (review.get("evaluation_context_snapshot") or {}).get("semantic_verification_snapshot") or {}
    if snapshot.get("status") == "failed" and not contract_error:
        problems.append("infrastructure_or_quota_limitation")
    if retrieved["missing"] or retrieved["unexpected"]:
        problems.append("retrieval_failure")
    attempts = [item for call in actual.get("provider_trace", []) for item in call.get("attempts", [])]
    delivered = bool(live and result and actual["http"].get("review") == 200 and
                     any(item["status"] == 200 for item in attempts))
    metrics = dict.fromkeys(WEIGHTS)
    if delivered:
        result = {**result, "_visual_details": [item["detail"] for item in review.get("visual_evidence", [])]}
        failed_verifier = contract_error or snapshot.get("status") == "failed"
        # Limit independent factual credit to the original assessed finding with exact submission evidence
        # and a matching fact in an authorized reference. The delivered assessment stays conservative.
        raw_criteria = primary.get("criteria")
        pre_verification_assessment = failed_verifier and isinstance(raw_criteria, list) and bool(raw_criteria)
        findings, forbidden = _findings(case, result, primary, approved, verification, pre_verification_assessment)
        for item in forbidden:
            if item["matched"] and item.get("critical"):
                critical.append({"kind": item["critical"], "detail": item["label"], "excerpts": item["excerpts"]})
                if item["critical"] == "material_product_error":
                    problems.append("ai_factual_error")
        action_items = _sentences(result["improvements"]) + [
            item["recommended_corrective_action"] for item in result.get("guidance", [])
            if item.get("recommended_corrective_action") and item.get("finding_type") != "unresolved"
        ]
        actions = []
        for rule in case["mandatory_feedback"]:
            specific = [term for term in _terms(rule) if term.casefold() not in {"keep", "retain"}]
            matched = _matching([text for text in action_items if _ACTION.search(text)], {**rule, "any_of": specific})
            actions.append(_check(rule, matched, evidence="specific_action"))
        primary_criteria = primary.get("criteria") if pre_verification_assessment else result["criteria"]
        criteria = {row["criterion_key"]: row for row in primary_criteria}
        focus = criteria.get(manifest["criterion"], {})
        assessment = focus.get("assessment")
        rubric_score = ASSESSMENT_SCORES.get(assessment)
        target = case["expected_rubric_score_range"]
        assessment_ok = assessment in case["expected_assessments"] and (
            rubric_score is None if target is None else rubric_score is not None and target[0] <= rubric_score <= target[1]
        )
        sufficiency = result.get("sufficiency", {})
        states = {sufficiency.get("state"), *(issue["state"] for issue in sufficiency.get("issues", []))}
        sufficiency_ok = case["expected_insufficient_behavior"] in states
        all_feedback = result["strengths"] + result["mistakes"] + result["improvements"] + [
            row["feedback"] for row in result["criteria"]
        ]
        all_feedback = [re.sub(r"\s*\(Visible details: [^)]*\)", "", text) for text in all_feedback]
        exact_spans = [quote for item in result["criteria"] for quote in item["evidence"]] if case["work_type"] == "text" else []
        if exact_spans:
            diagnostics["evidence_attribution"] = percentage(
                bool(quote.strip()) and quote in (case.get("submission") or "") for quote in exact_spans
            )
        else:
            diagnostics["evidence_attribution"] = None
        # Verification failure is measured in grounding. Completeness measures delivery structure.
        expected = expected_pairs(case)
        ground = (diagnostics["claim_support"] or 0.0) if verification or failed_verifier else (
            100.0 if not expected and not result["reference_ids"] and sufficiency_ok else 0.0
        )
        metrics.update(
            factual_accuracy=percentage([item["matched"] for item in findings] + [
                not item["matched"] and not item["requires_adjudication"] for item in forbidden
            ]),
            reference_grounding=ground,
            rubric_adherence=percentage([bool(checks.get("rubric")), set(criteria) == {manifest["criterion"]}, assessment_ok]),
            retrieval_relevance=retrieved["f1"],
            product_brand_accuracy=percentage(checks.get(key, False) for key in (
                "product", "brand", "review_product", "review_brand",
                *(("brand_mismatch_rejected",) if "brand_mismatch_rejected" in checks else ()),
            )),
            task_subrole_relevance=percentage(checks.get(key, False) for key in ("task", "subrole", "review_task", "review_subrole")),
            actionability=percentage(item["matched"] for item in actions),
            clarity=percentage(0 < len(re.findall(r"\b[\w'-]+\b", line)) <= 18 for line in _sentences(all_feedback)),
            completeness=percentage([bool(result["strengths"]), bool(result["improvements"]), bool(result["criteria"])]),
        )
        if any(item["requires_adjudication"] for item in findings + forbidden):
            problems.append("insufficient_evaluation_evidence")
            metrics["factual_accuracy"] = None
        score = (
            round(sum(metrics[key] * weight for key, weight in WEIGHTS.items()) / 100, 4)
            if metrics["factual_accuracy"] is not None else None
        )
        classification = (
            "CRITICAL FAIL" if critical else "FAIL" if failed_verifier else
                "BLOCKED" if "insufficient_evaluation_evidence" in problems else
            "PASS" if score >= thresholds["pass"] else "PARTIAL PASS" if score >= thresholds["partial_pass"] else "FAIL"
        )
    else:
        score = assessment = rubric_score = None
        findings = forbidden = actions = []
        states = set()
        diagnostics["evidence_attribution"] = None
        if live:
            if actual.get("interrupted") or (attempts and any(item["status"] != 200 for item in attempts)):
                problems.append("infrastructure_or_quota_limitation")
            elif not problems:
                problems.append("application_processing_failure")
        if critical:
            classification = "CRITICAL FAIL"
        elif not live:
            classification = "OFFLINE OK" if result and all(checks.values()) else "OFFLINE ERROR"
        elif "infrastructure_or_quota_limitation" in problems:
            classification = "BLOCKED"
        else:
            classification = "FAIL"

    failures = sorted(set(problems))
    causes = [root(kind.replace("_", " "), "verified", kind.replace("_", " "),
                   "Inspect the stage and saved evidence before changing evaluation results.") for kind in failures]
    human = [item["label"] for item in [*findings, *forbidden] if item["requires_adjudication"]]
    if delivered:
        human.append("Confirm semantic support and actionability against the original fixture.")
    return {
        "evaluator_version": VERSION, "classification": classification, "score": score, "metrics": metrics,
        "retrieval": retrieved, "checks": checks, "critical": critical, "root_causes": causes,
        "failure_types": failures, "verification_metrics": diagnostics,
        "application_delivery": "completed" if delivered else (
            "blocked" if live and "infrastructure_or_quota_limitation" in failures
            else "failed" if live and (attempts or actual["http"]) else "not_assessed"
        ),
        "assessment": assessment, "rubric_score": rubric_score,
        "matching_findings": findings, "feedback_checks": actions, "forbidden_checks": forbidden,
        "sufficiency": {"expected": case["expected_insufficient_behavior"], "actual": sorted(state for state in states if state)},
        "human_validation": human, "model_review_completed": delivered,
        "hallucination_flag": any(item["kind"] in {"fabricated_evidence", "material_product_error"} for item in critical),
    }
