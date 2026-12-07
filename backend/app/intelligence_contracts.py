"""Internal work, authorization, and result contracts for intelligence operations."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator


class OperationMode(StrEnum):
    ADVISORY = "advisory"
    READINESS = "readiness"
    REQUESTED_REVIEW = "requested_review"
    FORMAL_EVALUATION = "formal_evaluation"


class ReadinessState(StrEnum):
    READY = "ready"
    MISSING_PREREQUISITE = "missing_prerequisite"
    MISSING_UPSTREAM_WORK = "missing_upstream_work"
    UNAUTHORIZED_UPSTREAM_WORK = "unauthorized_upstream_work"
    CONFLICTING_INFORMATION = "conflicting_information"
    STALE_INFORMATION = "stale_information"
    CLARIFICATION_REQUIRED = "clarification_required"
    PROVIDER_UNAVAILABLE = "provider_unavailable"


class IntelligenceError(Exception):
    """A request rejected before a structured intelligence result can be returned."""

    def __init__(self, status_code: int, detail: str | dict[str, Any], *, code: str | None = None):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.code = code


class WorkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    task_definition_id: str = Field(min_length=1, max_length=100)
    task_version_id: int | None = Field(default=None, gt=0)
    role_id: str | None = Field(default=None, min_length=1, max_length=100)
    mode: Literal["advisory", "readiness", "requested_review"]
    modality: Literal["text", "image"]
    content_text: str | None = Field(default=None, max_length=40000)
    artifact_id: int | None = Field(default=None, gt=0)
    inputs: dict[str, JsonValue] = Field(default_factory=dict)
    brand: str | None = Field(default=None, min_length=1, max_length=255)
    product_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def check_artifact(self) -> "WorkRequest":
        if self.modality == "image" and self.content_text is not None:
            raise ValueError("Image work must use an uploaded artifact.")
        if self.content_text is not None and self.artifact_id is not None:
            raise ValueError("Select one primary work source.")
        return self


class FormalPersistenceContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    submission_id: int = Field(gt=0)
    revision_id: int | None = Field(default=None, gt=0)
    workflow: Literal["general", "copywriting"] = "general"
    override_role_id: str | None = Field(default=None, min_length=1, max_length=100)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def check_workflow(self) -> "FormalPersistenceContext":
        if self.workflow == "copywriting" and (self.revision_id is not None or self.override_role_id is not None):
            raise ValueError("The Copywriting workflow evaluates the original submission in its assigned role.")
        return self


@dataclass(frozen=True)
class AuthorizedOperation:
    actor_id: int
    tenant_id: int
    mode: OperationMode
    role_ids: tuple[str, ...] = ()
    task_definition_id: str | None = None
    task_version_id: int | None = None
    submission_id: int | None = None
    revision_id: int | None = None


class ReadinessIssue(BaseModel):
    state: ReadinessState
    requirement_id: str | None = None
    reason: str
    next_action: str | None = None


class IntelligenceResult(BaseModel):
    operation: AuthorizedOperation
    readiness: ReadinessState
    issues: list[ReadinessIssue] = Field(default_factory=list)
    prerequisites: list[dict[str, Any]] = Field(default_factory=list)
    organizational_context: dict[str, Any] = Field(default_factory=dict)
    constraints: dict[str, Any] = Field(default_factory=dict)
    responsibilities: list[dict[str, Any]] = Field(default_factory=list)
    upstream: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    sufficiency: list[dict[str, Any]] = Field(default_factory=list)
    clarification: list[ReadinessIssue] = Field(default_factory=list)
    uncertainty: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    findings: list[dict[str, Any]] = Field(default_factory=list)
    context_fingerprint: str | None = None
    provider_status: Literal["not_requested", "completed", "unavailable", "invalid_result"] = "not_requested"
    persistence: Literal["none", "persisted", "reused"] = "none"
    evaluation_ids: list[int] = Field(default_factory=list)
    error: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
