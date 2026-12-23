from __future__ import annotations

import hashlib
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas import TaskInputField


CONTEXT_CONTRACT_VERSION = "phase4-evaluation-context-v2"
MAX_SUPPORTING_CONTENT_CHARS = 40000
MAX_DYNAMIC_TASK_CONTEXT_CHARS = 2000


class ArtifactLocator(BaseModel):
    artifact_id: int | None = None
    submission_id: int | None = None
    revision_id: int | None = None
    role: Literal["primary", "supporting"]
    modality: Literal["text", "image", "document", "unknown"] = "unknown"
    content_type: str
    sha256: str
    filename: str | None = None
    content: str | None = None
    content_length_chars: int | None = None
    content_length_bytes: int | None = None
    evaluated_content_status: Literal["evaluated", "truncated", "not_evaluated", "unavailable"] = "not_evaluated"
    content_truncation_reason: str | None = None
    content_truncated: bool = False
    visual_content_evaluated: bool = False


class ReferenceLocator(BaseModel):
    reference_id: int
    version: int
    required: bool = False
    title: str | None = None
    category: str | None = None
    chunk_ids: list[int] = Field(default_factory=list)
    excerpts: list[str] = Field(default_factory=list, max_length=20)
    status: Literal["available", "stale", "unavailable", "unapproved", "context_mismatch"]


class EvidenceNeedReference(BaseModel):
    reference_id: int
    version: int
    status: Literal["available", "stale", "unavailable", "unapproved", "context_mismatch"]


class EvidenceNeed(BaseModel):
    id: str
    source_type: Literal[
        "task_description",
        "input_field",
        "typed_input",
        "expected_deliverable",
        "completion_expectation",
        "responsibility",
        "rubric_criterion",
        "primary_submission",
        "supporting_markdown",
        "supporting_image",
    ]
    source_key: str
    requirement: str
    retrieval_query: str = ""
    authoritative_required: bool = False
    submission_information_required: bool = False
    submission_information_provided: bool = False
    responsibility_ids: list[str] = Field(default_factory=list)
    rubric_criterion_ids: list[str] = Field(default_factory=list)
    reference_constraints: list[EvidenceNeedReference] = Field(default_factory=list)


class EvidenceNeedCoverage(BaseModel):
    need_id: str
    requirement: str
    authoritative_required: bool = False
    submission_information_required: bool = False
    submission_information_provided: bool = False
    retrieval_queries: list[str] = Field(default_factory=list)
    reference_constraints: list[EvidenceNeedReference] = Field(default_factory=list)
    retrieved_references: list[ReferenceLocator] = Field(default_factory=list)
    coverage_status: Literal[
        "retrieved",
        "not_retrieved",
        "missing_authoritative_knowledge",
        "missing_submission_information",
        "ambiguous",
        "conflicting_requirements",
        "stale_reference",
        "unavailable_reference",
        "not_supplied_context_budget",
        "not_attempted_budget",
        "not_required",
    ] = "not_retrieved"
    missing_evidence: str | None = None
    knowledge_status: Literal[
        "available", "partial", "missing", "conflicting", "unresolved", "not_required",
        "not_assessable", "missing_submission_information",
    ] | None = None
    knowledge_gap: str | None = None
    knowledge_components: list[dict[str, Any]] = Field(default_factory=list)
    retry_reason: str | None = None
    retry_outcome: str | None = None
    responsibility_ids: list[str] = Field(default_factory=list)
    rubric_criterion_ids: list[str] = Field(default_factory=list)


class SufficiencyIssue(BaseModel):
    state: Literal[
        "missing_submission_information",
        "missing_authoritative_knowledge",
        "ambiguous",
        "conflicting_requirements",
        "stale_reference",
        "unavailable_reference",
    ]
    reason: str
    next_action: str
    evidence_need_ids: list[str] = Field(default_factory=list)
    responsibility_ids: list[str] = Field(default_factory=list)
    rubric_criterion_ids: list[str] = Field(default_factory=list)


class SufficiencyResult(BaseModel):
    state: Literal[
        "sufficient",
        "missing_submission_information",
        "missing_authoritative_knowledge",
        "ambiguous",
        "conflicting_requirements",
        "stale_reference",
        "unavailable_reference",
    ] = "sufficient"
    knowledge_coverage: Literal["complete", "partial", "insufficient", "conflicting", "unresolved"] | None = None
    deterministic_checks: list[str] = Field(default_factory=list)
    inference_dependent_checks: list[str] = Field(default_factory=list)
    next_actions: list[str] = Field(default_factory=list)
    issues: list[SufficiencyIssue] = Field(default_factory=list)


class EvaluationContext(BaseModel):
    contract_version: str = CONTEXT_CONTRACT_VERSION
    tenant_id: int
    submission_owner_id: int
    performing_role_id: str | None = None
    performing_role_name: str | None = None
    performing_role_responsibilities: str = ""
    task_definition_id: str | None = None
    task_version_id: int | None = None
    task_version: int | None = None
    task_name: str = ""
    task_description: str = ""
    task_schema: list[TaskInputField] = Field(default_factory=list)
    typed_inputs: dict[str, Any] = Field(default_factory=dict)
    expected_deliverables: list[str] = Field(default_factory=list)
    completion_expectations: list[str] = Field(default_factory=list)
    responsibilities: list[dict[str, Any]] = Field(default_factory=list)
    rubric: dict[str, Any] = Field(default_factory=dict)
    brand_context: dict[str, Any] = Field(default_factory=dict)
    primary_artifact: ArtifactLocator | None = None
    supporting_artifacts: list[ArtifactLocator] = Field(default_factory=list)
    reference_associations: list[ReferenceLocator] = Field(default_factory=list)
    upstream_context: list[dict[str, Any]] = Field(default_factory=list)
    retrieved_evidence: list[ReferenceLocator] = Field(default_factory=list)
    evidence_needs: list[EvidenceNeed] = Field(default_factory=list)
    evidence_need_coverage: list[EvidenceNeedCoverage] = Field(default_factory=list)
    evidence_need_query_limit: int = 12
    evidence_need_queries_used: int = 0
    evidence_need_query_calls: int = 0
    context_budget: dict[str, Any] = Field(default_factory=dict)
    evidence_validation_results: dict[str, Any] = Field(default_factory=dict)
    semantic_verification_snapshot: dict[str, Any] = Field(default_factory=dict)
    sufficiency: SufficiencyResult = Field(default_factory=SufficiencyResult)
    model: dict[str, Any] = Field(default_factory=dict)

    def to_retrieval_context(self) -> dict[str, Any]:
        task_schema = [field.model_dump(mode="json") for field in self.task_schema]
        task_references = [
            {
                **reference.model_dump(mode="json"),
                "available": reference.status == "available",
            }
            for reference in self.reference_associations
        ]
        return {
            **self.brand_context,
            "context_budget": self.context_budget,
            "dynamic_task_context": {
                "task_id": self.task_definition_id,
                "task_version_id": self.task_version_id,
                "version": self.task_version,
                "name": self.task_name,
                "description": self.task_description,
                "input_schema": task_schema,
                "inputs": self.typed_inputs,
                "expected_deliverables": self.expected_deliverables,
                "completion_expectations": self.completion_expectations,
                "references": task_references,
                "supporting_artifacts": [
                    artifact.model_dump(mode="json")
                    for artifact in self.supporting_artifacts
                ],
                "primary_artifact": (
                    self.primary_artifact.model_dump(mode="json")
                    if self.primary_artifact is not None else None
                ),
                "responsibilities": self.responsibilities,
                "rubric": self.rubric,
            },
        }

    def with_supporting_content_budget(
        self,
        budget: int,
        *,
        primary_text_chars: int = 0,
    ) -> "EvaluationContext":
        remaining = max(0, budget)
        bounded: list[ArtifactLocator] = []
        for artifact in self.supporting_artifacts:
            content = artifact.content
            if content is None:
                bounded.append(artifact)
                continue
            supplied = content[:remaining]
            remaining -= len(supplied)
            bounded.append(artifact.model_copy(update={
                "content": supplied,
                "evaluated_content_status": (
                    "truncated"
                    if artifact.content_truncated or len(supplied) < len(content)
                    else "evaluated"
                ),
                "content_truncation_reason": (
                    artifact.content_truncation_reason
                    or ("provider_supporting_content_budget" if len(supplied) < len(content) else None)
                ),
                "content_truncated": artifact.content_truncated or len(supplied) < len(content),
            }))
        supplied_chars = sum(len(item.content or "") for item in bounded)
        return self.model_copy(update={
            "supporting_artifacts": bounded,
            "context_budget": {
                "provider_primary_text_max_chars": 40000,
                "provider_primary_text_chars": primary_text_chars,
                "provider_supporting_content_budget_chars": max(0, budget),
                "provider_supporting_content_chars": supplied_chars,
                "provider_supporting_content_truncated": any(
                    item.content_truncated for item in bounded
                ),
                "retrieval_task_context_max_chars": MAX_DYNAMIC_TASK_CONTEXT_CHARS,
            },
        })


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def resolve_evaluation_context(
    *,
    tenant_id: int,
    submission_owner_id: int,
    performing_role_id: str | None = None,
    performing_role_name: str | None = None,
    task: dict[str, Any] | None = None,
    task_schema: list[dict[str, Any]] | None = None,
    typed_inputs: dict[str, Any] | None = None,
    responsibilities: list[dict[str, Any]] | None = None,
    rubric: dict[str, Any] | None = None,
    brand_context: dict[str, Any] | None = None,
    primary_artifact: dict[str, Any] | None = None,
    supporting_artifacts: list[dict[str, Any]] | None = None,
    reference_associations: list[dict[str, Any]] | None = None,
    retrieved_evidence: list[dict[str, Any]] | None = None,
    evidence_need_coverage: list[dict[str, Any]] | None = None,
    sufficiency: dict[str, Any] | None = None,
    model: dict[str, Any] | None = None,
) -> EvaluationContext:
    task = task or {}

    def artifact(value: dict[str, Any] | None, role: str) -> ArtifactLocator | None:
        if not value:
            return None
        content = value.get("content")
        digest = value.get("sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            digest = sha256_bytes(content if isinstance(content, bytes) else str(content or "").encode("utf-8"))
        modality = value.get("modality")
        if modality not in {"text", "image", "document", "unknown"}:
            content_type = value.get("content_type")
            modality = (
                "image" if isinstance(content_type, str) and content_type.startswith("image/")
                else "text" if (
                    isinstance(content, str)
                    or content_type in {"text/plain", "text/markdown"}
                )
                else "document"
            )
        return ArtifactLocator(
            artifact_id=int(value.get("artifact_id", value.get("id")))
            if value.get("artifact_id", value.get("id")) is not None else None,
            submission_id=int(value["submission_id"]) if value.get("submission_id") is not None else None,
            revision_id=int(value["revision_id"]) if value.get("revision_id") is not None else None,
            role=role,
            modality=modality,
            content_type=str(value.get("content_type") or "application/octet-stream"),
            sha256=digest,
            filename=value.get("filename"),
            content=value.get("content") if isinstance(value.get("content"), str) else None,
            content_length_chars=(
                int(value["content_length_chars"])
                if isinstance(value.get("content_length_chars"), int)
                and value["content_length_chars"] >= 0
                else len(value["content"])
                if isinstance(value.get("content"), str)
                else None
            ),
            content_length_bytes=(
                int(value["size_bytes"])
                if isinstance(value.get("size_bytes"), int)
                and value["size_bytes"] >= 0
                else None
            ),
            evaluated_content_status=(
                value["evaluated_content_status"]
                if value.get("evaluated_content_status") in {
                    "evaluated", "truncated", "not_evaluated", "unavailable"
                } else
                "unavailable" if value.get("content_unavailable") else
                "truncated" if bool(value.get("content_truncated", False)) else
                "evaluated" if isinstance(value.get("content"), str) else
                "not_evaluated"
            ),
            content_truncation_reason=(
                str(value.get("content_truncation_reason"))
                if isinstance(value.get("content_truncation_reason"), str)
                else "supporting_content_limit"
                if bool(value.get("content_truncated", False))
                else None
            ),
            content_truncated=bool(value.get("content_truncated", False)),
            visual_content_evaluated=bool(value.get("visual_content_evaluated", False)),
        )

    references: list[ReferenceLocator] = []
    for item in reference_associations or []:
        try:
            reference_id = int(item["reference_id"])
            version = int(item["version"])
        except (KeyError, TypeError, ValueError):
            continue
        references.append(ReferenceLocator(
            reference_id=reference_id,
            version=version,
            required=bool(item.get("required", False)),
            title=item.get("title") if isinstance(item.get("title"), str) else None,
            category=item.get("category") if isinstance(item.get("category"), str) else None,
            chunk_ids=[int(chunk) for chunk in item.get("chunk_ids", []) if isinstance(chunk, int)],
            excerpts=[str(excerpt) for excerpt in item.get("excerpts", []) if isinstance(excerpt, str)],
            status=item.get("status", "available"),
        ))

    fields = [
        item if isinstance(item, TaskInputField) else TaskInputField.model_validate(item)
        for item in (task_schema or [])
    ]
    supporting: list[ArtifactLocator] = []
    remaining_content = MAX_SUPPORTING_CONTENT_CHARS
    for value in supporting_artifacts or []:
        content = value.get("content")
        truncated = bool(value.get("content_truncated", False))
        if isinstance(content, str):
            bounded_content = content[:remaining_content]
            truncated = truncated or len(bounded_content) < len(content)
            remaining_content -= len(bounded_content)
            value = {
                **value,
                "content": bounded_content,
                "content_truncated": truncated,
                "content_truncation_reason": (
                    "supporting_content_limit" if truncated else None
                ),
            }
        item = artifact(value, "supporting")
        if item is not None:
            supporting.append(item)

    return EvaluationContext(
        tenant_id=tenant_id,
        submission_owner_id=submission_owner_id,
        performing_role_id=performing_role_id,
        performing_role_name=performing_role_name,
        performing_role_responsibilities=str(task.get("performing_role_responsibilities") or ""),
        task_definition_id=task.get("task_definition_id"),
        task_version_id=task.get("task_version_id"),
        task_version=task.get("version"),
        task_name=str(task.get("name") or ""),
        task_description=str(task.get("description") or ""),
        task_schema=fields,
        typed_inputs=typed_inputs or {},
        expected_deliverables=[
            str(item) for item in task.get("expected_deliverables", []) if isinstance(item, str)
        ],
        completion_expectations=[
            str(item) for item in task.get("completion_expectations", []) if isinstance(item, str)
        ],
        responsibilities=responsibilities or [],
        rubric=rubric or {},
        brand_context=brand_context or {},
        primary_artifact=artifact(primary_artifact, "primary"),
        supporting_artifacts=supporting,
        reference_associations=references,
        retrieved_evidence=retrieved_evidence or [],
        evidence_need_coverage=evidence_need_coverage or [],
        sufficiency=SufficiencyResult.model_validate(sufficiency or {}),
        model=model or {},
    )
