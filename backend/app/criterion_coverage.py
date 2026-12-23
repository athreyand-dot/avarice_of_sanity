"""Check versioned rubric evidence requirements against already authorized review context."""

import re

from app.adaptive_retrieval import _evidence_need_id


def rubric_criterion_snapshot(criterion) -> dict:
    row = {"key": criterion.criterion_key, "name": criterion.name, "guidance": criterion.guidance}
    requirements = (getattr(criterion, "scoring_anchors", None) or {}).get("evidence_requirements")
    if requirements:
        row["evidence_requirements"] = requirements
    return row


def _normalize(value: str) -> str:
    return " ".join(value.split()).casefold()


def normalize_field_value(value: str) -> str:
    return re.sub(r"(?<=\d)\s+(?=[%°])|(?<=°)\s+(?=[cf]\b)", "", _normalize(value))


_AMBIGUOUS_FIELD = re.compile(r"\?|\b(?:or|either|maybe|possibly)\b", re.I)


def _usable(value: str) -> bool:
    normalized = _normalize(value.strip("*`[] .-–—"))
    return normalized not in {
        "", "unknown", "tbd", "pending", "not available", "not provided", "to be confirmed", "n/a",
    } and not normalized.startswith(("see ", "refer to ", "ask ", "contact ", "check ", "pending "))


def _fields(label: str, text: str) -> list[tuple[str, str]]:
    pattern = re.compile(
        rf"^\s*(?:[-*+]\s+)?(?:\*\*|__|`)?{re.escape(label)}(?:\*\*|__|`)?"
        r"[ \t]*(?::|[–—]|-(?=[ \t]))[ \t]*(?P<value>[^\r\n]*)$",
        re.IGNORECASE,
    )
    return [(line, match["value"].strip()) for line in text.splitlines()
            if (match := pattern.fullmatch(line)) and _usable(match["value"])]


def _sections(label: str, text: str, *, at_end: bool) -> list[tuple[str, str]]:
    headings = list(re.finditer(r"^#{1,6}[ \t]+([^\r\n]+)\r?$", text, re.MULTILINE))
    sections = []
    for index, heading in enumerate(headings):
        if _normalize(heading[1].rstrip(" #")) != _normalize(label):
            continue
        if index + 1 == len(headings) and not at_end:
            continue
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        body = text[heading.end():end].strip()
        if _usable(body):
            sections.append((text[heading.start():end].rstrip(), body))
    return sections


def _supplied_source_text(document, chunk) -> tuple[str, bool]:
    # The index prepends the title and can split a line. Check boundaries against the
    # approved version, and use only text that was actually selected for this review.
    prefix = f"{document.title}\n\n"
    if not chunk.chunk_text.startswith(prefix):
        return "", False
    passage = chunk.chunk_text[len(prefix):]
    source = document.markdown_content
    offset = source.find(passage)
    if offset == -1 or source.find(passage, offset + 1) != -1:
        return "", False
    end = offset + len(passage)
    if source[source.rfind("\n", 0, offset) + 1:offset].strip():
        passage = passage.partition("\n")[2]
    line_end = source.find("\n", end)
    if source[end:line_end if line_end != -1 else len(source)].strip():
        passage = passage.rpartition("\n")[0]
    return passage, not source[end:].strip()


def _check(requirement: dict, matches: list[dict], constraints: set, submission: str, work_type: str) -> dict:
    source, label = requirement["source"], requirement["label"]
    submission_label = requirement.get("submission_label")
    fields = _fields(submission_label, submission) if submission_label and work_type == "text" else []
    if requirement.get("submission_format") == "heading" and work_type == "text":
        line = next((text for text in submission.splitlines() if text.strip()), "")
        if (heading := re.fullmatch(r"#[ \t]+(.+)", line)) and _usable(heading[1]):
            fields = [(line, heading[1])]
    result = {**requirement, "status": "available"}
    if fields:
        result["submission_excerpts"] = [line for line, _ in fields]
    if source.startswith("reference_"):
        evidence = []
        for match in matches:
            document, chunk = match["document"], match["chunk"]
            if document.category != requirement["category"] or (
                constraints and (document.id, document.version) not in constraints
            ):
                continue
            passage, at_end = _supplied_source_text(document, chunk)
            if section := requirement.get("section"):
                excerpts = [field for excerpt, _ in _sections(section, passage, at_end=at_end)
                            for field in _fields(label, excerpt)]
            elif source == "reference_field":
                excerpts = _fields(label, passage)
            else:
                excerpts = _sections(label, passage, at_end=at_end)
            evidence.extend(
                {"reference_id": document.id, "version": document.version, "chunk_id": chunk.id,
                 "excerpt": excerpt, "value": value}
                for excerpt, value in excerpts
            )
        normalize = normalize_field_value if source == "reference_field" else _normalize
        values = {normalize(item["value"]) for item in evidence}
        if not evidence:
            result["status"] = "missing"
        elif len(values) > 1:
            result["status"] = "conflicting" if source == "reference_field" else "unresolved"
        elif source == "reference_field" and any(_AMBIGUOUS_FIELD.search(value) for value in values):
            result["status"] = "unresolved"
        else:
            submitted_values = {normalize(value) for _, value in fields}
            if submission_label and work_type == "text":
                result["submission_comparison"] = (
                    "missing" if not fields else "unresolved" if source == "reference_field"
                    and any(_AMBIGUOUS_FIELD.search(value) for value in submitted_values)
                    else "match" if submitted_values == values
                    else "incorrect" if requirement.get("comparison") == "exact" and len(submitted_values) == 1
                    else "mismatch" if source == "reference_field" and requirement["category"] == "product_truth"
                    and len(submitted_values) == 1
                    else "unresolved"
                )
                if result["submission_comparison"] in {"mismatch", "incorrect"}:
                    result["submitted_value"] = fields[0][1]
        result["evidence"] = evidence
    elif (
        source == "hidden" or (source == "visual" and work_type != "image")
        or (source == "artifact" and (submission_label or requirement.get("submission_format")) and work_type != "text")
    ):
        result["status"] = "not_assessable"
    elif source == "artifact" and (submission_label or requirement.get("submission_format")):
        result["status"] = "available" if fields else "missing_submission_information"
    elif source in {"artifact", "qualitative", "visual"}:
        result["status"] = "not_required"
    return result


def _summary(components: list[dict]) -> tuple[str, str | None]:
    statuses = {item["status"] for item in components}
    gaps = []
    for state, template in (
        ("conflicting", "Approved sources disagree about {labels}. Ask your team to confirm the current value."),
        ("missing", "I could not check {labels}. Ask your team for the approved information."),
        ("unresolved", "I could not confirm {labels}. Ask your team which approved rule applies."),
        ("not_assessable", "I could not check {labels} from this submission. Provide evidence that shows it."),
        ("missing_submission_information", "Add {labels} to your work."),
    ):
        if state in statuses:
            labels = ", ".join(dict.fromkeys(item["label"] for item in components if item["status"] == state))
            gaps.append((state, template.format(labels=labels)))
    if gaps:
        state = gaps[0][0]
        summary = "partial" if state == "missing" and "available" in statuses else state
        return summary, " ".join(message for _, message in gaps)
    return ("available" if "available" in statuses else "not_required"), None


def assess_criterion_coverage(diagnostics: dict, criteria, matches: list[dict], *, submission: str, work_type: str) -> None:
    needs = {row["id"]: row for row in diagnostics["evidence_needs"]}
    rows = {row["rubric_criterion_ids"][0]: row for row in diagnostics["evidence_need_coverage"]
            if needs.get(row["need_id"], {}).get("source_type") == "rubric_criterion" and row["rubric_criterion_ids"]}
    for criterion in criteria:
        snapshot = rubric_criterion_snapshot(criterion)
        key = snapshot["key"]
        requirements = snapshot.get("evidence_requirements", [])
        row = rows.get(key)
        if not requirements:
            if row and row["authoritative_required"] and row["coverage_status"] == "retrieved":
                row["knowledge_status"] = "unresolved"
            continue
        if row is None:
            row = {"need_id": _evidence_need_id(None, "rubric_criterion", key), "requirement": snapshot["name"],
                   "rubric_criterion_ids": [key], "coverage_status": "not_required", "reference_constraints": []}
            diagnostics["evidence_need_coverage"].append(row)
        constraints = {(item["reference_id"], item["version"]) for item in row["reference_constraints"]
                       if item["status"] == "available"}
        components = [_check(requirement, matches, constraints, submission, work_type) for requirement in requirements]
        state, gap = _summary(components)
        row.update(knowledge_status=state, knowledge_gap=gap, knowledge_components=components)
        if row["coverage_status"] in {"conflicting_requirements", "stale_reference", "unavailable_reference"}:
            continue
        row["authoritative_required"] = any(item["source"].startswith("reference_") for item in components)


def verified_fields(row: dict) -> list[dict]:
    return [item for item in row.get("knowledge_components", [])
            if item.get("submission_comparison") in {"match", "incorrect"}]


def product_field_issues(rows: list[dict]) -> dict[str, list[dict]]:
    return {
        key: issues
        for row in rows if row.get("coverage_status") not in {
            "conflicting_requirements", "stale_reference", "unavailable_reference",
        }
        if (issues := [item for item in row.get("knowledge_components", [])
                       if item["source"] == "reference_field" and item.get("category") == "product_truth"
                       and item.get("submission_comparison") in {"mismatch", "incorrect", "unresolved"}])
        for key in row.get("rubric_criterion_ids", [])
    }


_FIELD_LINE = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:\*\*|__|`)?(?P<label>[A-Za-z][^*_`:\r\n–—]{0,59}?)(?:\*\*|__|`)?"
    r"[ \t]*(?::|[–—])[ \t]*(?P<value>[^\r\n]*?)\s*$"
)


def _field_line(text: str) -> tuple[str, str] | None:
    match = _FIELD_LINE.fullmatch(text.strip())
    if not match or not _usable(match["value"]):
        return None
    return match["label"].strip(), match["value"].strip()


def verified_model_facts(evidence: list[str], verification: dict, *, covered_labels: set[str]) -> tuple[list[dict], list[dict]]:
    """Pair each exact submitted field line with a verifier citation stating the same field.

    Only a verifier result that is semantically supported with valid locators qualifies. A fact is kept when the
    submitted line and an already validated reference quote name the same field with the same value. Fields the
    configured comparison already covers are not repeated, broad prose is never expanded into field facts, and a
    differing cited value is reported as a conflict instead of being merged.
    """
    if verification.get("semantic_support_state") != "supported" or verification.get("locator_validation_state") != "valid":
        return [], []
    cited = {}
    for locator in verification.get("supporting_reference_locators", []) or []:
        parsed = _field_line(str(locator.get("quote") or ""))
        if parsed:
            cited.setdefault(_normalize(parsed[0]), {})[normalize_field_value(parsed[1])] = (parsed[1], locator)
    facts, conflicts = [], []
    for span in dict.fromkeys(evidence):
        parsed = _field_line(span)
        if not parsed or _normalize(parsed[0]) in covered_labels or len(cited.get(_normalize(parsed[0]), {})) != 1:
            continue
        label, value = parsed
        cited_value, locator = next(iter(cited[_normalize(label)].values()))
        if normalize_field_value(cited_value) != normalize_field_value(value):
            conflicts.append({"label": label, "submitted": value, "cited": cited_value})
            continue
        facts.append({
            "label": label, "value": value, "submission_span": span,
            "locator": {key: locator[key] for key in ("reference_id", "version", "chunk_id", "quote")},
            "provenance": "primary_evidence_with_semantic_verifier_citation",
        })
    return facts, conflicts


def _field_feedback(component: dict) -> str:
    value = component["evidence"][0]["value"]
    suffix = f" ({value})" if len(value) <= 100 else ""
    if component["submission_comparison"] == "incorrect":
        return f"Change the submitted {component['label']} to the approved value{suffix}."
    return f"The submitted {component['label']} matches the approved value{suffix}."


def blocked_criteria(rows: list[dict]) -> dict[str, dict]:
    return {
        key: row
        for row in rows if row.get("knowledge_components")
        and row.get("knowledge_status") not in {"available", "not_required"}
        and row.get("coverage_status") not in {"conflicting_requirements", "stale_reference", "unavailable_reference"}
        for key in row.get("rubric_criterion_ids", [])
    }


def locally_assessed_criteria(rows: list[dict]) -> dict[str, dict]:
    return {
        key: row for row in rows
        if (components := row.get("knowledge_components"))
        and row["knowledge_status"] in {"available", "missing_submission_information"}
        and all(item["source"] == "artifact" and (item.get("submission_label") or item.get("submission_format"))
                for item in components)
        for key in row.get("rubric_criterion_ids", [])
    }


def matched_reference_criteria(rows: list[dict]) -> dict[str, dict]:
    """Find rubrics whose complete configured scope is covered by exact field matches."""
    return {
        key: row
        for row in rows if row.get("knowledge_status") == "available"
        and row.get("coverage_status") not in {"conflicting_requirements", "stale_reference", "unavailable_reference"}
        and (components := row.get("knowledge_components"))
        and all(item["source"] == "reference_field" and item.get("submission_comparison") == "match"
                for item in components)
        for key in row.get("rubric_criterion_ids", [])
    }


def deliver_criterion_coverage(review: dict, rows: list[dict], *, verified_matches: dict[str, dict] | None = None,
                               verified_facts: dict[str, list[dict]] | None = None) -> dict:
    """Apply local credit and abstention decisions to live and archived reviews.

    For a criterion met by configured field comparison, independently verified model facts about other fields are
    appended after the configured comparisons rather than discarded.
    """
    by_criterion = blocked_criteria(rows)
    local_checks = locally_assessed_criteria(rows)
    by_criterion.update(local_checks)
    by_criterion.update(verified_matches or {})
    for row in rows:
        if row.get("knowledge_status") == "available" and any(
            item["submission_comparison"] == "incorrect" for item in verified_fields(row)
        ):
            by_criterion.update(dict.fromkeys(row.get("rubric_criterion_ids", []), row))
    if not by_criterion:
        return review
    findings = []
    for finding in review.get("criteria", []):
        row = by_criterion.get(finding["criterion_key"])
        if row:
            if finding["criterion_key"] in local_checks:
                components = row["knowledge_components"]
                present = [item for item in components if item["status"] == "available"]
                labels = ", ".join(item["label"] for item in present)
                feedback = row["knowledge_gap"] or f"Your work includes {labels}."
                if len(feedback) > 500:
                    feedback = "See the review notes for the required information."
                findings.append({
                    **finding, "assessment": "needs_work" if row["knowledge_gap"] else "met",
                    "feedback": feedback,
                    "evidence": list(dict.fromkeys(
                        quote for item in present for quote in item["submission_excerpts"]
                    ))[:12],
                })
                continue
            supported = verified_fields(row)
            gap = row["knowledge_gap"] or ""
            if len(gap) > 350:
                gap = "Some information is missing or unclear. See the review notes for the details."
            if finding["criterion_key"] in (verified_matches or {}):
                assessment = "met"
            elif row["knowledge_status"] in {"missing_submission_information", "available"}:
                assessment = "needs_work"
            elif supported and row["knowledge_status"] == "partial":
                assessment = "partial"
            else:
                assessment = "not_assessable"
            feedback = gap
            for component in reversed(supported):
                sentence = _field_feedback(component)
                if len(sentence) + len(feedback) < 500:
                    feedback = f"{sentence} {feedback}".strip()
            evidence = [quote for item in supported for quote in item["submission_excerpts"]]
            if finding["criterion_key"] in (verified_matches or {}):
                for fact in (verified_facts or {}).get(finding["criterion_key"], []):
                    value = fact["value"]
                    sentence = f"The submitted {fact['label']} matches the approved value{f' ({value})' if len(value) <= 100 else ''}."
                    if len(sentence) + len(feedback) < 500:
                        feedback = f"{feedback} {sentence}".strip()
                        evidence.append(fact["submission_span"])
            finding = {
                **finding, "assessment": assessment,
                "feedback": feedback,
                "evidence": list(dict.fromkeys(evidence))[:12],
            }
        findings.append(finding)
    return {**review, "criteria": findings}
