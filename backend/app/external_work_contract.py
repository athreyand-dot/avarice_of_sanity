"""Version 1 server-owned external work schemas, independent of application startup."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.evidence_validation import SemanticSupportState
from app.intelligence_contracts import ReadinessState

INGESTION_PATH = "/api/integrations/v1/work"
GUIDANCE_PATH = "/api/integrations/v1/guidance"
PASSIVE_PATH = "/api/integrations/v1/work-events"
HOST_FEEDBACK_PATH = "/api/integrations/v1/host-feedback"
MAX_ENVELOPE_BYTES = 256 * 1024
MAX_GUIDANCE_BYTES = MAX_ENVELOPE_BYTES + 4096
_IDENTIFIER_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:@-]{0,99}$"
WorkIdentifier = Annotated[str, StringConstraints(pattern=_IDENTIFIER_PATTERN)]
ContextText = Annotated[str, StringConstraints(max_length=2048)]
ContextInteger = Annotated[int, Field(ge=-(2**53 - 1), le=2**53 - 1)]
ContextNumber = Annotated[float, Field(ge=-(2**53 - 1), le=2**53 - 1)]
ContextValue = ContextText | ContextInteger | ContextNumber | bool | None
ContextList = Annotated[list[ContextValue], Field(max_length=16)]
AttributeName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_.-]{0,79}$")]
_RESERVED = {
    "tenant", "tenant_id", "role", "role_id", "user_id", "employee_id", "professional_role",
    "professional_role_id", "performing_role_id", "permission", "permissions", "approval",
    "approved", "approval_status", "mode", "provider", "evaluation", "evaluation_result",
}


class WorkEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    version: Literal["1"]
    work_id: WorkIdentifier
    work_revision: WorkIdentifier
    operation_id: WorkIdentifier
    modality: Literal["text", "image"]
    content_text: str | None = Field(default=None, max_length=40000)
    artifact_id: int | None = Field(default=None, gt=0, le=2147483647)
    task_definition_id: UUID | None = None
    attributes: dict[AttributeName, ContextValue | ContextList] = Field(default_factory=dict, max_length=48)
    source_at: AwareDatetime | None = None
    correlation_id: WorkIdentifier | None = None
    idempotency_key: WorkIdentifier | None = None

    @model_validator(mode="after")
    def validate_content(self) -> "WorkEnvelope":
        if self.content_text is not None and (self.artifact_id is not None or self.modality != "text"):
            raise ValueError("Select one source appropriate for the work modality")
        if any(key.casefold().replace("-", "_") in _RESERVED for key in self.attributes):
            raise ValueError("Identity and authority are server-resolved")
        return self


class ReferenceVersion(BaseModel):
    reference_id: int
    version: int


class WorkIssue(BaseModel):
    state: ReadinessState
    field: str | None = None
    action: str


class WorkReceiptResult(BaseModel):
    ingestion_id: str
    work_id: str
    work_revision: str
    operation_id: str
    correlation_id: str | None
    validation: Literal["validated"] = "validated"
    readiness: ReadinessState
    task_resolution: Literal["explicit", "mapped", "missing", "ambiguous"]
    task_definition_id: str | None = None
    task_version_id: int | None = None
    issues: list[WorkIssue] = Field(default_factory=list)
    evidence: list[ReferenceVersion] = Field(default_factory=list)
    upstream: list[ReferenceVersion] = Field(default_factory=list)
    idempotency: Literal["created", "reused"]


class GuidanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: Literal["1"]
    guidance_id: WorkIdentifier
    ingestion_id: UUID
    mode: Literal["readiness", "advisory"]
    assistance: Literal["deterministic", "ai"] = "deterministic"
    observed_context: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None
    work: WorkEnvelope

    @model_validator(mode="after")
    def check_mode(self) -> "GuidanceRequest":
        if self.mode == "readiness" and self.assistance != "deterministic":
            raise ValueError("Readiness is deterministic")
        return self


class GuidanceEvidence(ReferenceVersion):
    chunk_id: int


class GuidanceFinding(BaseModel):
    category: Literal[
        "configured_prerequisite", "evidence_supported", "unsupported_claim",
        "uncertain", "conflicting_evidence", "suggested_improvement",
    ]
    field: str | None = None
    requirement: str | None = None
    explanation: str
    recommendation: str
    semantic_support: SemanticSupportState = "not_applicable"
    evidence: list[GuidanceEvidence] = Field(default_factory=list)


class GuidanceResult(BaseModel):
    version: Literal["1"] = "1"
    guidance_id: str
    ingestion_id: str
    work_id: str
    work_revision: str
    operation_id: str
    correlation_id: str | None
    mode: Literal["readiness", "advisory"]
    assistance: Literal["deterministic", "ai"]
    readiness: ReadinessState
    context_sufficient: bool
    task_resolution: Literal["explicit", "mapped", "missing", "ambiguous"]
    task_definition_id: str | None = None
    task_version_id: int | None = None
    context_revision: str
    context_changed_since_ingestion: bool
    previous_context: Literal["unknown", "current", "stale"]
    issues: list[WorkIssue] = Field(default_factory=list)
    findings: list[GuidanceFinding] = Field(default_factory=list)
    clarification: list[WorkIssue] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    completion_expectations: list[str] = Field(default_factory=list)
    evidence: list[ReferenceVersion] = Field(default_factory=list)
    upstream: list[ReferenceVersion] = Field(default_factory=list)
    provider_status: Literal["not_requested", "blocked", "completed", "unavailable", "invalid_result"]
    provider_calls: int
    persistence: Literal["none"] = "none"


FindingKey = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class PassiveEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: Literal["1"]
    event_id: WorkIdentifier
    sequence: int = Field(ge=1, le=2**53 - 1)
    kind: Literal["saved", "checkpoint", "dismiss"]
    assistance: Literal["deterministic", "ai"] = "deterministic"
    occurred_at: AwareDatetime | None = None
    ingestion_id: UUID
    work: WorkEnvelope
    dismiss: list[FindingKey] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def check_action(self) -> "PassiveEvent":
        if self.assistance == "ai" and self.kind != "checkpoint":
            raise ValueError("AI requires a checkpoint")
        if bool(self.dismiss) != (self.kind == "dismiss"):
            raise ValueError("Dismiss events require finding identifiers")
        return self


class PassiveFinding(BaseModel):
    finding_id: FindingKey
    state: Literal["new", "applicable", "dismissed", "resolved", "superseded"]
    guidance: GuidanceFinding | None = None


class HostFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: Literal["1"]
    guidance_event_id: WorkIdentifier
    sequence: int = Field(ge=1, le=2**53 - 1)
    ingestion_id: UUID
    work_id: WorkIdentifier
    work_revision: WorkIdentifier
    operation_id: WorkIdentifier
    finding_id: FindingKey
    kind: Literal["guidance_accepted", "guidance_rejected", "guidance_dismissed"]
    occurred_at: AwareDatetime | None = None


class HostFeedbackResult(BaseModel):
    version: Literal["1"] = "1"
    feedback_id: str
    reused: bool
    kind: Literal["guidance_accepted", "guidance_rejected", "guidance_dismissed"]
    provider_calls: int = 0


class PassiveResult(BaseModel):
    version: Literal["1"] = "1"
    event_id: str
    sequence: int
    ingestion_id: str
    work_id: str
    work_revision: str
    operation_id: str
    correlation_id: str | None
    status: Literal["processed", "suppressed", "deferred", "stale"]
    reason: Literal[
        "none", "duplicate", "unchanged", "out_of_order", "obsolete_revision", "expired",
        "ai_disabled", "prerequisite", "debounce", "cooldown", "in_progress", "budget_exhausted",
        "provider_failure", "context_changed",
    ] = "none"
    readiness: ReadinessState
    material_change: bool
    ai_eligible: bool = False
    provider_calls: int = 0
    provider_status: Literal["not_requested", "blocked", "completed", "unavailable", "invalid_result"] = "not_requested"
    delivery: Literal["silent", "suggestion", "attention", "clarification"] = "silent"
    retry: Literal["none", "new_checkpoint"] = "none"
    findings: list[PassiveFinding] = Field(default_factory=list)
    issues: list[WorkIssue] = Field(default_factory=list)
    clarification: list[WorkIssue] = Field(default_factory=list)
    context_revision: str | None = None

