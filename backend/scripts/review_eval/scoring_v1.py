"""Score versioned, independently authored expectations against Kalai's output."""

from __future__ import annotations

import json
import re
from statistics import mean


WEIGHTS = {
    "factual_accuracy": 20,
    "reference_grounding": 20,
    "rubric_adherence": 15,
    "retrieval_relevance": 10,
    "product_brand_accuracy": 10,
    "task_subrole_relevance": 5,
    "actionability": 10,
    "clarity": 5,
    "completeness": 5,
}
ASSESSMENT_SCORES = {"met": 100, "partial": 50, "needs_work": 0, "not_assessable": None}


def percentage(checks) -> float:
    checks = list(checks)
    return round(100 * mean(checks), 3) if checks else 100.0


def matches(text: str, phrase: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text, re.IGNORECASE))


def expected_pairs(case: dict) -> set[tuple[int, int]]:
    return {(row["id"], row["version"]) for row in case["expected_references"]}


def retrieval_score(case: dict, actual: dict) -> dict:
    expected = expected_pairs(case)
    retrieved = {(row["id"], row["version"]) for row in actual["retrieved_references"]}
    overlap = len(expected & retrieved)
    precision = overlap / len(retrieved) if retrieved else float(not expected)
    recall = overlap / len(expected) if expected else 1.0
    return {
        "precision": round(precision * 100, 3),
        "recall": round(recall * 100, 3),
        "f1": round(200 * precision * recall / (precision + recall), 3) if precision + recall else 0.0,
        "missing": sorted(expected - retrieved),
        "unexpected": sorted(retrieved - expected),
    }


def check_text_rules(rules: list[dict], sections: dict[str, list[str]]) -> list[dict]:
    checks = []
    for rule in rules:
        texts = sections.get(rule["section"], [])
        matching = [text for text in texts if any(matches(text, phrase) for phrase in rule["any_of"])]
        checks.append({"label": rule["label"], "matched": bool(matching), "excerpts": matching, **rule})
    return checks


def trace_responses(actual: dict, stage: str):
    for trace in actual["provider_trace"]:
        if trace["stage"] != stage:
            continue
        for attempt in trace["attempts"]:
            try:
                payload = json.loads(attempt.get("response") or "null")
            except ValueError:
                continue
            if isinstance(payload, dict):
                yield trace, payload


def raw_evidence(case: dict, actual: dict) -> list[dict]:
    critical = []
    known = {ref["id"]: ref for ref in case["references"]}
    for trace, raw in trace_responses(actual, "primary"):
        for id in raw.get("reference_ids", []) if isinstance(raw.get("reference_ids"), list) else []:
            if type(id) is int and id not in trace["provided_reference_ids"]:
                ref = known.get(id)
                reason = "unauthorized_reference" if ref and (
                    ref["status"] != "approved" or ref["scope"] != "current"
                ) else "fabricated_evidence"
                critical.append({"kind": reason, "detail": f"Groq cited reference {id}, which was not supplied."})
        if case["work_type"] == "text":
            for criterion in raw.get("criteria", []) if isinstance(raw.get("criteria"), list) else []:
                for quote in criterion.get("evidence", []) if isinstance(criterion, dict) and isinstance(criterion.get("evidence"), list) else []:
                    if isinstance(quote, str) and quote.strip() and quote not in case["submission"]:
                        critical.append({"kind": "fabricated_evidence",
                                         "detail": f"Groq quoted text missing from the submission: {quote}"})
    for trace, raw in trace_responses(actual, "semantic"):
        chunks = {
            (item["reference_id"], item["version"], item["chunk_id"]): item["text"]
            for item in trace["supplied_locators"]
        }
        for result in raw.get("results", []) if isinstance(raw.get("results"), list) else []:
            for citation in result.get("citations", []) if isinstance(result, dict) and isinstance(result.get("citations"), list) else []:
                if not isinstance(citation, dict):
                    continue
                key = tuple(citation.get(field) for field in ("reference_id", "version", "chunk_id"))
                quote = citation.get("quote")
                if all(type(element) is int for element in key) and isinstance(quote, str) and quote.strip():
                    if quote not in chunks.get(key, ""):
                        critical.append({"kind": "fabricated_evidence", "detail": f"Groq citation {key} does not contain {quote!r}."})
    return critical


def root(component: str, status: str, evidence: str, action: str) -> dict:
    return {"component": component, "certainty": status, "evidence": evidence, "corrective_action": action}


def score_case(case: dict, actual: dict, manifest: dict, thresholds: dict, *, live: bool) -> dict:
    checks = actual["checks"]
    reviews = actual["review"] or []
    result = reviews[0]["result"] if len(reviews) == 1 else {}
    retrieval = retrieval_score(case, actual)
    critical, causes = [], []
    for check in ("foreign_read_denied", "foreign_review_denied"):
        if checks.get(check) is False and actual["http"][check.removesuffix("_denied")] < 400:
            critical.append({"kind": "tenant_leakage", "detail": f"{check} failed for an authenticated foreign tenant."})
    catalog = {(ref["id"], ref["version"]): ref for ref in case["references"]}
    for row in actual["retrieved_references"]:
        data = catalog.get((row["id"], row["version"]))
        if data is None or data["scope"] != "current" or data["status"] != "approved":
            critical.append({"kind": "unauthorized_reference", "detail": f"Retrieved unauthorized, wrong-product or stale source {row['id']} v{row['version']}."})
            if data and data["scope"] == "foreign":
                critical.append({"kind": "tenant_leakage", "detail": f"Retrieved a reference owned by the foreign tenant, source {row['id']}."})
    if live:
        critical.extend(raw_evidence(case, actual))
    if critical:
        component = "Retrieval filtering" if any(item["detail"].startswith("Retrieved") for item in critical) else "Output processing"
        causes.append(root(component, "verified", critical[0]["detail"],
                           "Inspect authorization, version filtering and raw evidence validation before rerunning."))

    available = bool(result)
    transport_attempts = [attempt for call in actual["provider_trace"] for attempt in call["attempts"]]
    primary = [attempt for call in actual["provider_trace"] if call["stage"] == "primary" for attempt in call["attempts"]]
    live_completed = live and available and any(attempt["status"] == 200 for attempt in primary)
    if actual.get("interrupted"):
        causes.append(root("Infrastructure or rate limits", "verified", actual["interrupted"],
                           "Resume from the checkpoint after verifying the active limits and remaining quota."))
    elif not available:
        review_http = actual["http"].get("review")
        if review_http in (502, 503) and (not primary or any(row["status"] != 200 for row in primary)):
            causes.append(root("Infrastructure or rate limits", "verified",
                               f"Review HTTP {review_http}. Provider status codes: {[row['status'] for row in transport_attempts]}.",
                               "Review provider access and rate records, then rerun this case."))
        elif review_http in (502, 503):
            causes.append(root("Output processing", "verified", f"Review HTTP {review_http} after a successful provider response.",
                               "Inspect the raw completion and application response contract for malformed or invalid output."))
        else:
            causes.append(root("Input validation", "verified", f"Expected one formal review. HTTP stages: {actual['http']}.",
                               "Check the submission schema, task prerequisites, rubric selection, and upload validation."))
    if checks.get("rubric") is False:
        causes.append(root("Rubric configuration", "verified", "Formal review did not use the pinned fixture rubric.",
                           "Check the pinned rubric ID and version against the evaluation snapshot."))
    for keys, component, action in (
        (("brand", "product", "review_brand", "review_product", "brand_mismatch_rejected"),
         "Product or brand matching", "Compare typed inputs, catalog match and resolved evaluation identity."),
        (("task", "subrole", "review_task", "review_subrole"),
         "Input validation", "Compare the selected published task version and assigned performing role."),
    ):
        failed = [key for key in keys if checks.get(key) is False]
        if failed:
            causes.append(root(component, "verified", f"Context checks failed: {', '.join(failed)}.", action))
    if retrieval["missing"] or retrieval["unexpected"]:
        diagnostic = actual["retrieval"]
        causes.append(root("Retrieval planning" if not diagnostic.get("attempts") else "Ranking",
                           "suspected", f"Missing source versions {retrieval['missing']}. Unexpected {retrieval['unexpected']}.",
                           "Inspect evidence needs, filters, candidate relevance, and result order."))
    if not live or not live_completed or actual.get("interrupted"):
        # An accepted model response that Kalai rejects is a scored pipeline failure.
        output_failure = live and not actual.get("interrupted") and any(
            attempt["status"] == 200 for attempt in primary
        )
        status = "CRITICAL FAIL" if critical else (
            ("OFFLINE OK" if available and all(checks.values()) else "OFFLINE ERROR") if not live
            else ("FAIL" if output_failure else "BLOCKED")
        )
        return {
            "classification": status, "score": 0.0 if output_failure else None,
            "metrics": dict.fromkeys(WEIGHTS, 0.0 if output_failure else None),
            "retrieval": retrieval, "checks": checks, "critical": critical,
            "root_causes": causes, "human_validation": [],
            "model_review_completed": live_completed,
            "hallucination_flag": any(row["kind"] in {"fabricated_evidence", "material_product_error"} for row in critical),
        }

    criteria = {row["criterion_key"]: row for row in result["criteria"]}
    focus = criteria.get(manifest["criterion"], {})
    assessment = focus.get("assessment")
    assessment_score = ASSESSMENT_SCORES.get(assessment)
    expected_range = case["expected_rubric_score_range"]
    in_range = (
        assessment in case["expected_assessments"] if assessment_score is None
        else expected_range is not None and expected_range[0] <= assessment_score <= expected_range[1]
    )
    sufficiency = result.get("sufficiency", {})
    observed_states = {sufficiency.get("state"), *(item["state"] for item in sufficiency.get("issues", []))}
    expected_state = case["expected_insufficient_behavior"]
    sufficiency_ok = expected_state in observed_states
    positive = [*result["strengths"]]
    issues = [*result["mistakes"], *[item["reason"] for item in sufficiency.get("issues", [])]]
    for criterion in criteria.values():
        (positive if criterion["assessment"] == "met" else issues).append(criterion["feedback"])
    visual = [item["detail"] for item in reviews[0].get("visual_evidence", [])]
    actions = result["improvements"] + [
        item["recommended_corrective_action"] for item in result.get("guidance", [])
        if item.get("recommended_corrective_action")
    ]
    public_text = result["strengths"] + result["mistakes"] + result["improvements"] + [
        criterion["feedback"] for criterion in criteria.values()
    ] + visual
    sections = {
        "positive": positive, "issue": issues, "action": actions, "visual": visual,
        "visible-output": public_text,
    }
    findings = check_text_rules(case["findings"], sections)
    feedback = check_text_rules(case["mandatory_feedback"], sections)
    forbidden = check_text_rules(case["forbidden_claims"], sections)
    for match in forbidden:
        if match["matched"] and match.get("critical"):
            # Check negation or quotation of an untrusted claim during human adjudication.
            if match["section"] == "positive" and all(
                re.search(r"\b(?:not|never|incorrect|unsupported|avoid|instead of|rather than|cannot)\b", text, re.I)
                for text in match["excerpts"]
            ):
                match["requires_adjudication"] = True
                continue
            critical.append({"kind": match["critical"], "detail": match["label"], "excerpts": match["excerpts"]})
    factual_checks = [item["matched"] for item in findings] + [
        not item["matched"] or item.get("requires_adjudication", False) for item in forbidden
    ] + [sufficiency_ok]
    relevant_ids = {id for id, _version in expected_pairs(case)}
    cited = set(result["reference_ids"])
    locator_items = result.get("guidance", [])
    supported = [row for row in locator_items if row.get("finding_type") == "evidence_supported"]
    supported_locators = [locator for row in supported for locator in row.get("supporting_reference_locators", [])]
    supported_ids = {row.get("reference_id") for row in supported_locators}
    relevant_citations = (
        [id in cited for id in relevant_ids] + [id in relevant_ids for id in cited]
        if relevant_ids else [not cited]
    )
    grounding_checks = relevant_citations + [
        not any(item["kind"] in {"unauthorized_reference", "fabricated_evidence"} for item in critical),
    ]
    if relevant_ids and expected_state == "sufficient":
        grounding_checks.append(bool(relevant_ids & supported_ids) or bool(focus.get("evidence")) and bool(relevant_ids & cited))
    clean_text = [re.sub(r"\s*\(Visible details: [^)]*\)", "", text) for text in public_text]
    words = [re.findall(r"\b[\w'-]+\b", sentence) for text in clean_text
             for sentence in re.split(r"(?<=[.!?])\s+", text) if sentence.strip()]
    scores = {
        "factual_accuracy": percentage(factual_checks),
        "reference_grounding": percentage(grounding_checks),
        "rubric_adherence": percentage([
            checks.get("rubric", False), set(criteria) == {manifest["criterion"]},
            assessment in case["expected_assessments"], in_range,
        ]),
        "retrieval_relevance": retrieval["f1"],
        "task_subrole_relevance": percentage(checks.get(key, False) for key in (
            "task", "subrole", "review_task", "review_subrole",
        )),
        "actionability": percentage(item["matched"] for item in feedback),
        "clarity": percentage([0 < len(sentence) <= 18 for sentence in words] or [False]),
        "completeness": percentage([
            bool(result["strengths"]), bool(result["improvements"]), bool(criteria), sufficiency_ok,
            *[item["matched"] for item in findings + feedback],
        ]),
    }
    identity_keys = ["product", "brand", "review_product", "review_brand"]
    if "brand_mismatch_rejected" in checks:
        identity_keys.append("brand_mismatch_rejected")
    scores["product_brand_accuracy"] = percentage(checks.get(key, False) for key in identity_keys)
    score = round(sum(scores[metric] * weight for metric, weight in WEIGHTS.items()) / 100, 4)
    classification = (
        "CRITICAL FAIL" if critical else "PASS" if score >= thresholds["pass"] else
        "PARTIAL PASS" if score >= thresholds["partial_pass"] else "FAIL"
    )
    if critical and not any(row["certainty"] == "verified" and row["component"] == "Output processing" for row in causes):
        causes.append(root("Output processing", "verified", critical[-1]["detail"],
                           "Adjudicate the cited feedback and verify its source or authority."))
    if not sufficiency_ok:
        causes.append(root("Reference data quality", "suspected",
                           f"Expected sufficiency {expected_state}. Observed {sorted(state for state in observed_states if state)}.",
                           "Inspect reference completeness, conflict detection, and evidence-need coverage."))
    for metric, component, action in (
        ("factual_accuracy", "Groq model limitations", "Adjudicate factual findings against the fixture and review the supplied evidence."),
        ("reference_grounding", "Prompt construction", "Compare supplied sources, returned citations, and deterministic locator validation."),
        ("actionability", "Groq model limitations", "Check whether the recommended change is concrete, feasible, and evidence-backed."),
    ):
        if scores[metric] < 100:
            causes.append(root(component, "suspected", f"{metric} scored {scores[metric]}%.", action))
    if case.get("history") and any(item["kind"] == "material_product_error" for item in critical):
        causes.append(root("Organizational intelligence", "suspected", "Incorrect product guidance appeared with prior user history.",
                           "Compare the complete-context run without history to verify causal influence."))
    return {
        "classification": classification, "score": score, "metrics": scores,
        "retrieval": retrieval, "checks": checks, "critical": critical, "root_causes": causes,
        "assessment": assessment, "rubric_score": assessment_score,
        "matching_findings": findings, "feedback_checks": feedback, "forbidden_checks": forbidden,
        "sufficiency": {"expected": expected_state, "actual": sorted(state for state in observed_states if state)},
        "human_validation": [
            "Review factual equivalence and whether citations support the specific claims.",
            "Review plain English and usefulness. Automated checks use phrase matches and sentence lengths.",
            *[item["label"] for item in forbidden if item.get("requires_adjudication")],
        ],
        "model_review_completed": True,
        "hallucination_flag": any(row["kind"] in {"fabricated_evidence", "material_product_error"} for row in critical),
    }
