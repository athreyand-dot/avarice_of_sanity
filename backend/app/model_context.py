"""Serialization for structured context embedded in formal review messages."""

import json
from typing import Any


SERIALIZATION_VERSION = "compact-json-v1"


def serialize_model_context(context: dict) -> str:
    return json.dumps(context, ensure_ascii=True, separators=(",", ":"))


def _source_requirements(context: dict) -> dict[tuple[str, str], str]:
    """Reconstruct generated descriptions when their original structured fields are present."""
    rubric = context.get("rubric", {}).get("criteria", [])
    requirements = {
        ("task_description", "description"): f"{context.get('task_name', '')}: {context.get('task_description', '')}",
        ("primary_submission", "primary-image-review"): (
            "Evaluate the visible primary image against the supplied criteria. "
            + " ".join(str(item.get(key) or "") for item in rubric for key in ("name", "guidance") if item.get(key))
        ),
    }
    for item in rubric:
        requirements[("rubric_criterion", item["key"])] = f"{item.get('name', '')} {item.get('guidance', '')}"
    for source, field in (("expected_deliverable", "expected_deliverables"), ("completion_expectation", "completion_expectations")):
        requirements.update({(source, str(index)): text for index, text in enumerate(context.get(field, []))})
    inputs = context.get("typed_inputs", {})
    fields = {field["key"]: field for field in context.get("task_schema", [])}
    for key, field in fields.items():
        label = field.get("label") or key
        details = " ".join(str(field[name]).strip() for name in ("description", "type") if field.get(name))
        value = json.dumps(inputs[key], ensure_ascii=True, default=str) if key in inputs else "not supplied"
        requirements[("input_field", key)] = f"{label} ({key}) {details}; typed input value: {value}"
    for key, value in inputs.items():
        encoded = json.dumps(value, ensure_ascii=True, default=str)
        label = fields.get(key, {}).get("label") or key
        requirements[("typed_input", key)] = (
            f"{label} supplied value: {encoded}" if key in fields else f"Task input {key}: {encoded}"
        )
    return {source: " ".join(text.split()) for source, text in requirements.items()}


def _compact_evidence_coverage(context: dict, references: list[dict]) -> list[dict]:
    """Join the retrieval plan and coverage by ID, keeping decision inputs and locators."""
    needs = {need["id"]: need for need in context.get("evidence_needs", [])}
    coverage = {row["need_id"]: row for row in context.get("evidence_need_coverage", [])}
    chunks = {
        (reference["id"], reference["version"], chunk["chunk_id"])
        for reference in references if "version" in reference
        for chunk in reference.get("chunks", [])
    }
    source_requirements = _source_requirements(context)
    rows = []
    for need_id in dict.fromkeys([*needs, *coverage]):
        need, result = needs.get(need_id, {}), coverage.get(need_id, {})
        row: dict[str, Any] = {"need_id": need_id}
        for key in ("source_type", "source_key"):
            if key in need:
                row[key] = need[key]
        requirement = need.get("requirement") or result.get("requirement")
        source_requirement = source_requirements.get((need.get("source_type"), need.get("source_key")))
        if requirement and requirement != source_requirement:
            row["requirement"] = requirement
        if result.get("requirement") and result["requirement"] != requirement:
            row["coverage_requirement"] = result["requirement"]
        components = result.get("knowledge_components", [])
        pin_gap = result.get("coverage_status") in {"conflicting_requirements", "stale_reference", "unavailable_reference"}
        if components and not pin_gap:
            row["coverage_status"] = result["knowledge_status"]
        elif "coverage_status" in result:
            row["coverage_status"] = result["coverage_status"]
        if not components and result.get("knowledge_status"):
            row["knowledge_status"] = result["knowledge_status"]
        if result.get("knowledge_gap") and not pin_gap:
            row["knowledge_gap"] = result["knowledge_gap"]
        for key in ("responsibility_ids", "rubric_criterion_ids", "reference_constraints"):
            values = list(need.get(key, []))
            values.extend(value for value in result.get(key, []) if value not in values)
            if values:
                row[key] = values
        if result.get("authoritative_required", need.get("authoritative_required")):
            row["authoritative_required"] = True
        if need.get("submission_information_required") or result.get("submission_information_required"):
            row["submission_information_provided"] = result.get(
                "submission_information_provided", need.get("submission_information_provided", False),
            )
        if result.get("missing_evidence") and (not components or pin_gap):
            row["missing_evidence"] = result["missing_evidence"]
        if components and not pin_gap:
            ids = dict.fromkeys(
                item["chunk_id"] for component in components for item in component.get("evidence", [])
                if (item["reference_id"], item["version"], item["chunk_id"]) in chunks
            )
            if ids:
                row["retrieved_chunk_ids"] = list(ids)
            rows.append(row)
            continue
        for locator in result.get("retrieved_references", []):
            ids = locator.get("chunk_ids", [])
            if (ids and locator.get("status") == "available" and not locator.get("required")
                    and not locator.get("excerpts") and all(
                        (locator["reference_id"], locator["version"], chunk_id) in chunks for chunk_id in ids
                    )):
                row.setdefault("retrieved_chunk_ids", []).extend(ids)
            else:
                row.setdefault("retrieved_references", []).append(locator)
        rows.append(row)
    return rows


def project_primary_review(
    role_context: dict, criteria: list[dict], references: list[dict], *, submission_text: str | None = None,
) -> tuple[dict, list[dict]]:
    """Project the formal review audit context onto the primary model request."""
    context = role_context.get("evaluation_context")
    if not isinstance(context, dict) or "contract_version" not in context:
        return role_context, references

    supplied = [
        {key: reference[key] for key in ("id", "version", "category", "title", "chunks")}
        if reference.get("chunks") and all(
            key in reference for key in ("id", "version", "category", "title")
        ) else reference
        for reference in references
    ]
    projection = dict(context)
    # These fields record instrumentation and application bookkeeping in the persisted audit.
    for key in (
        "context_budget", "evidence_need_query_limit", "evidence_need_queries_used", "evidence_need_query_calls",
        "evidence_validation_results", "semantic_verification_snapshot", "model", "evidence_needs",
    ):
        projection.pop(key, None)
    projection["evidence_need_coverage"] = _compact_evidence_coverage(context, supplied)
    rubric = context.get("rubric", {})
    rubric_criteria = [
        {key: value for key, value in item.items() if key != "evidence_requirements"}
        for item in rubric.get("criteria", [])
    ]
    if rubric_criteria == criteria:
        projection["rubric"] = {key: value for key, value in rubric.items() if key != "criteria"}
    elif rubric_criteria:
        projection["rubric"] = {**rubric, "criteria": rubric_criteria}
    covered_ids = {
        row["need_id"] for row in projection["evidence_need_coverage"]
        if row.get("knowledge_status") or row.get("knowledge_gap")
    }
    if covered_ids:
        compact_sufficiency = dict(projection.get("sufficiency", {}))
        compact_sufficiency["issues"] = [
            item for item in compact_sufficiency.get("issues", [])
            if not item.get("evidence_need_ids") or not set(item["evidence_need_ids"]) <= covered_ids
        ]
        for key in ("next_actions", "knowledge_coverage"):
            compact_sufficiency.pop(key, None)
        projection["sufficiency"] = {key: value for key, value in compact_sufficiency.items() if value}
    elif not projection.get("sufficiency", {}).get("knowledge_coverage") and "sufficiency" in projection:
        projection["sufficiency"] = {
            key: value for key, value in projection["sufficiency"].items() if key != "knowledge_coverage"
        }
    artifact = context.get("primary_artifact")
    if isinstance(artifact, dict) and artifact.get("content") == submission_text:
        projection["primary_artifact"] = {key: value for key, value in artifact.items() if key != "content"}
    typed_inputs = context.get("typed_inputs", {})
    projection["brand_context"] = {
        key: value for key, value in context.get("brand_context", {}).items()
        if key not in typed_inputs or typed_inputs[key] != value
    }
    supplied_by_pair = {(item.get("id"), item.get("version")): item for item in supplied}
    projection["retrieved_evidence"] = [
        locator for locator in context.get("retrieved_evidence", [])
        if not _locator_in_references(locator, supplied_by_pair)
    ]
    role_projection = {**role_context, "evaluation_context": {k: v for k, v in projection.items() if v not in (None, "", [], {})}}
    for key, source in (
        ("name", "performing_role_name"), ("responsibilities", "performing_role_responsibilities"),
        ("structured_responsibilities", "responsibilities"),
    ):
        if key in role_projection and role_projection[key] == context.get(source):
            del role_projection[key]
    return role_projection, supplied


def _locator_in_references(locator: dict, supplied: dict) -> bool:
    reference = supplied.get((locator["reference_id"], locator["version"]), {})
    return (
        bool(reference) and locator.get("status") == "available" and not locator.get("required") and not locator.get("excerpts")
        and locator.get("title") == reference.get("title") and locator.get("category") == reference.get("category")
        and locator.get("chunk_ids") == [chunk["chunk_id"] for chunk in reference.get("chunks", [])]
    )
