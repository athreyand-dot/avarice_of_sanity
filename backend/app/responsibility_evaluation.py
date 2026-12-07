from __future__ import annotations

from typing import Any


def build_provider_responsibilities(
    responsibilities: list[dict[str, Any]],
    references: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    retrieved_pairs = {
        (int(reference["id"]), int(reference["version"]))
        for reference in references
    }
    provider_responsibilities: list[dict[str, Any]] = []
    missing_evidence: list[str] = []
    for responsibility in responsibilities:
        supplied_references: list[dict[str, Any]] = []
        reference_issues: list[str] = []
        responsibility_references = responsibility["supporting_references"]
        if responsibility["requirement_level"] == "mandatory" and not responsibility_references:
            missing_evidence.append(
                f"Mandatory responsibility '{responsibility['title']}' has no supporting reference association."
            )
        for reference in responsibility_references:
            pair = (int(reference["reference_id"]), int(reference["version"]))
            if reference["status"] != "available":
                issue = f"Reference {pair[0]} v{pair[1]} is {reference['status']}."
                reference_issues.append(issue)
                missing_evidence.append(
                    f"{issue} It supports responsibility '{responsibility['title']}'."
                )
                continue
            if pair not in retrieved_pairs:
                issue = f"Approved reference {pair[0]} v{pair[1]} was not retrieved."
                reference_issues.append(issue)
                missing_evidence.append(
                    f"{issue} It supports responsibility '{responsibility['title']}'."
                )
                continue
            supplied_references.append({
                "reference_id": pair[0],
                "version": pair[1],
                "title": reference["title"],
            })
        provider_responsibilities.append({
            "responsibility_id": responsibility["id"],
            "responsibility_version": responsibility["version"],
            "title": responsibility["title"],
            "description": responsibility["description"],
            "classification": responsibility["classification"],
            "priority": responsibility["priority"],
            "requirement_level": responsibility["requirement_level"],
            "expected_outcomes": responsibility["expected_outcomes"],
            "applicable_conditions": responsibility["applicable_conditions"],
            "supporting_references": supplied_references,
            "reference_issues": reference_issues,
        })
    return provider_responsibilities, missing_evidence


def validate_responsibility_assessments(
    assessments: list[Any],
    responsibilities: list[dict[str, Any]],
    *,
    evidence_source: str,
    source_text: str | None = None,
    visible_detail_ids: set[str] | None = None,
) -> None:
    expected = {
        str(item["responsibility_id"]): item
        for item in responsibilities
    }
    actual_ids = [str(item.responsibility_id) for item in assessments]
    if len(actual_ids) != len(set(actual_ids)) or set(actual_ids) != set(expected):
        raise ValueError("Responsibility assessments do not match the supplied evaluation context")

    for assessment in assessments:
        responsibility = expected[assessment.responsibility_id]
        if assessment.responsibility_version != responsibility["responsibility_version"]:
            raise ValueError("Responsibility assessment cites an unsupplied version")
        allowed_references = {
            (int(reference["reference_id"]), int(reference["version"]))
            for reference in responsibility["supporting_references"]
        }
        citation_pairs = [
            (item.reference_id, item.version)
            for item in assessment.supporting_references
        ]
        if len(citation_pairs) != len(set(citation_pairs)) or not set(citation_pairs).issubset(allowed_references):
            raise ValueError("Responsibility assessment cites an unsupplied reference")
        for evidence in assessment.evidence:
            if evidence.source_type != evidence_source:
                raise ValueError("Responsibility assessment uses the wrong evidence source")
            if evidence_source == "submission_text":
                if source_text is None or not evidence.quote or evidence.quote not in source_text:
                    raise ValueError("Responsibility assessment cites unsupported submission text")
            elif visible_detail_ids is None or evidence.visual_detail_id not in visible_detail_ids:
                raise ValueError("Responsibility assessment cites an unknown visible detail")
