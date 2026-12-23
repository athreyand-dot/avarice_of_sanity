from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator, model_validator


class TokenData(BaseModel):
    sub: str
    exp: datetime
    iat: datetime


class UserCreate(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=80)
    password: str = Field(min_length=8)
    invitation_token: str | None = Field(default=None, min_length=32, max_length=256)


class CompanyProvisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_name: str = Field(min_length=1, max_length=120)
    tenant_slug: str = Field(min_length=2, max_length=80)
    founder_username: str = Field(min_length=3, max_length=80)
    founder_email: EmailStr
    founder_password: str = Field(min_length=16)


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    username: str
    tenant_id: int
    role: str = "user"
    subroles: list[str] = Field(default_factory=lambda: ["unassigned"])
    has_tenant_membership: bool = True
    is_active: bool
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class AuthToken(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class TenantCreate(BaseModel):
    name: str
    slug: str


class SubmissionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    work_type: Literal["text", "image"] = "text"
    work_types: list[Literal["text", "image", "video"]] | None = Field(default=None, min_length=1, max_length=3)
    content_text: str | None = None
    file_id: int | None = None
    attachment_file_ids: list[int] = Field(default_factory=list, max_length=10)
    manager_role: str | None = Field(default=None, min_length=1, max_length=40)
    product_id: int | None = Field(default=None, gt=0)
    role_context: dict[str, str] | None = None
    task_definition_id: str | None = Field(default=None, min_length=1, max_length=36)
    task_version_id: int | None = Field(default=None, gt=0)
    performing_role_id: str | None = Field(default=None, min_length=1, max_length=36)
    task_inputs: dict[str, Any] | None = Field(default=None, max_length=50)
    save_as_draft: bool = False
    reference_versions: dict[int, int] = Field(default_factory=dict, max_length=30)

    @model_validator(mode="after")
    def validate_submission_options(self) -> "SubmissionCreate":
        if self.work_types is not None and (
            len(set(self.work_types)) != len(self.work_types)
            or self.work_type not in self.work_types
            or not any(work_type in {"text", "image"} for work_type in self.work_types)
        ):
            raise ValueError("Work types must be unique and include the review type (Text or Image)")
        if len(set(self.attachment_file_ids)) != len(self.attachment_file_ids):
            raise ValueError("Attachment file IDs must be unique")
        task_fields = (
            self.task_definition_id,
            self.task_version_id,
            self.performing_role_id,
            self.task_inputs,
        )
        if self.task_definition_id is None and any(value is not None for value in task_fields[1:]):
            raise ValueError("Task version, performing role, and inputs require a task definition")
        if self.task_definition_id is not None and (
            self.task_version_id is None or self.performing_role_id is None
        ):
            raise ValueError("Task submissions require a task version and performing role")
        if self.role_context is not None and (
            len(self.role_context) > 30
            or any(not key.strip() or len(key) > 80 or len(value) > 5000 for key, value in self.role_context.items())
        ):
            raise ValueError("Role context contains invalid or oversized fields")
        return self


class SubmissionResponse(BaseModel):
    id: int
    tenant_id: int
    user_id: int
    title: str
    work_type: str
    status: str
    content_text: str | None
    file_id: int | None
    task_definition_id: str | None = None
    task_version_id: int | None = None
    performing_role_id: str | None = None
    task_inputs_json: dict[str, Any] | None = None
    task_validation: dict[str, Any] | None = None
    metadata_json: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class UploadedFileResponse(BaseModel):
    id: int
    tenant_id: int
    user_id: int
    original_name: str
    stored_name: str
    content_type: str
    checksum: str
    size_bytes: int
    storage_backend: str
    is_valid: bool
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class AuditLogResponse(BaseModel):
    id: int
    tenant_id: int | None
    actor_user_id: int | None
    actor_role: str
    action: str
    resource_type: str
    resource_id: str | None
    outcome: str
    details_json: dict[str, Any] | None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class TenantResponse(BaseModel):
    id: int
    name: str
    slug: str
    role: str | None = None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class InvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    role: Literal["user", "admin"] = "user"
    subroles: list[str] = Field(default_factory=lambda: ["unassigned"], max_length=30)
    expires_in_hours: int = Field(default=72, ge=1, le=168)


class InvitationResponse(BaseModel):
    id: str
    tenant_id: int
    email: EmailStr
    role: str
    subroles: list[str]
    expires_at: datetime
    created_at: datetime
    redeemed_at: datetime | None = None
    revoked_at: datetime | None = None
    invitation_token: str | None = None


class OnboardingContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company_identity: str | None = Field(default=None, max_length=120)
    business_description: str | None = Field(default=None, max_length=4000)
    intended_use: str | None = Field(default=None, max_length=4000)
    industry: str | None = Field(default=None, max_length=200)
    products_or_services: list[str] = Field(default_factory=list, max_length=100)
    departments: list[str] = Field(default_factory=list, max_length=100)
    team_structure: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    existing_professional_functions: list[str] = Field(default_factory=list, max_length=100)
    common_work_types: list[str] = Field(default_factory=list, max_length=100)
    expected_deliverables: list[str] = Field(default_factory=list, max_length=100)
    approval_structure: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    available_knowledge_sources: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    existing_software_applications: list[str] = Field(default_factory=list, max_length=100)


class OnboardingSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scope: Literal["initial_company", "department", "professional_role", "task"] = "initial_company"


class ExpansionSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expansion_objective: str = Field(min_length=1, max_length=2000)
    requested_change: str = Field(min_length=1, max_length=8000)
    affected_areas: list[str] = Field(default_factory=list, max_length=100)
    supporting_documents: list[dict[str, Any]] = Field(default_factory=list, max_length=100)


class OnboardingContextUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    context: OnboardingContext
    change_summary: str = Field(default="", max_length=500)


class OnboardingClaimCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_identity: str = Field(min_length=1, max_length=36)
    claim_content: str = Field(min_length=1, max_length=5000)
    origin: Literal["user", "document", "ai"]
    verification_state: Literal["unverified", "confirmed", "disputed"] = "unverified"
    authority_state: Literal["non_authoritative", "approved", "revoked"] = "non_authoritative"
    source_identifier: str | None = Field(default=None, max_length=255)
    source_version: int | None = Field(default=None, ge=1)
    source_excerpt: str | None = Field(default=None, max_length=5000)
    supersedes_claim_id: str | None = Field(default=None, max_length=36)


class ClarificationAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    context_version: int = Field(gt=0)
    response_value: Any
    status: Literal["answered", "disputed"] = "answered"
    justification: str | None = Field(default=None, max_length=2000)


class ClarificationDefer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    context_version: int = Field(gt=0)
    justification: str = Field(min_length=1, max_length=2000)


class ClarificationNotApplicable(BaseModel):
    model_config = ConfigDict(extra="forbid")
    context_version: int = Field(gt=0)
    justification: str = Field(min_length=1, max_length=2000)


class ClarificationGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    context_version: int | None = Field(default=None, gt=0)


class ClarificationConflictResolution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    context_version: int = Field(gt=0)
    resolved_claim_id: str = Field(min_length=1, max_length=36)
    resolution_claim_content: str = Field(min_length=1, max_length=5000)
    justification: str = Field(min_length=1, max_length=2000)


class ConfigurationProposalGenerate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    context_version: int | None = Field(default=None, gt=0)


class OnboardingDocumentAssociation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: int = Field(gt=0)
    reference_id: int | None = Field(default=None, gt=0)
    reference_version: int | None = Field(default=None, ge=1)


class KnowledgeGroundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    context_version: int | None = Field(default=None, gt=0)


class OnboardingAiCostPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal[
        "clarification_analyze",
        "clarification_generate",
        "org_inferences",
        "org_relationships",
        "proposal_generate",
        "proposal_ground",
    ]
    context_version: int | None = Field(default=None, gt=0)
    proposal_id: str | None = Field(default=None, min_length=1, max_length=36)


class ProposalEntityReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["accepted", "rejected", "requires_clarification", "blocked"]
    comments: str = Field(default="", max_length=5000)
    proposal_version: int | None = Field(default=None, gt=0)


class ProposalEntityEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revised_content: dict[str, Any]
    comments: str = Field(default="", max_length=5000)
    proposal_version: int | None = Field(default=None, gt=0)


class PublicationPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selected_group: list[str] = Field(default_factory=list)
    proposal_version: int | None = Field(default=None, gt=0)


class DiscoveryPublicationPin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    observation_id: UUID
    source_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")


class PublicationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_key: str = Field(min_length=1, max_length=200)
    selected_group: list[str] = Field(min_length=1)
    proposal_version: int | None = Field(default=None, gt=0)
    discovery_pin: DiscoveryPublicationPin | None = None

class UserSubroleResponse(BaseModel):
    id: int
    username: str
    email: EmailStr
    role: str
    subroles: list[str]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TaskInputOption(StrictInput):
    value: str = Field(min_length=1, max_length=120)
    label: str = Field(min_length=1, max_length=160)


class TaskInputField(StrictInput):
    key: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    label: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=1000)
    type: Literal[
        "short_text",
        "long_text",
        "number",
        "boolean",
        "date",
        "single_select",
        "multi_select",
        "brand",
        "product",
        "file",
    ]
    required: bool = False
    multiple: bool = False
    min_length: int | None = Field(default=None, ge=0, le=5000)
    max_length: int | None = Field(default=None, ge=1, le=10000)
    minimum: float | None = None
    maximum: float | None = None
    options: list[TaskInputOption] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_field_configuration(self) -> "TaskInputField":
        if self.type in {"single_select", "multi_select"}:
            if not self.options or len({item.value for item in self.options}) != len(self.options):
                raise ValueError("Selection fields require unique options")
        elif self.options:
            raise ValueError("Options are only valid for selection fields")
        if self.type not in {"short_text", "long_text"} and (
            self.min_length is not None or self.max_length is not None
        ):
            raise ValueError("Text length bounds are only valid for text fields")
        if self.min_length is not None and self.max_length is not None and self.min_length > self.max_length:
            raise ValueError("Minimum text length cannot exceed maximum text length")
        if self.type != "number" and (self.minimum is not None or self.maximum is not None):
            raise ValueError("Numeric bounds are only valid for number fields")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("Minimum number cannot exceed maximum number")
        if self.multiple and self.type not in {"file"}:
            raise ValueError("Multiple values are only supported for file fields")
        return self


class TaskDraftUpdate(StrictInput):
    task_inputs: dict[str, Any] = Field(default_factory=dict, max_length=50)
    file_id: int | None = Field(default=None, gt=0)


class TaskDraftResponse(BaseModel):
    submission_id: int
    task_definition_id: str
    task_version_id: int
    task_name: str
    task_version: int
    input_schema: list[TaskInputField]
    review_work_types: list[Literal["text", "image"]]
    task_inputs: dict[str, Any]
    validation: dict[str, Any]


class TaskPrerequisite(StrictInput):
    kind: Literal[
        "required_field",
        "allowed_values",
        "entity_association",
        "reference_available",
        "supporting_artifact",
    ]
    field_key: str | None = Field(default=None, min_length=1, max_length=64)
    allowed_values: list[str] = Field(default_factory=list, max_length=100)
    reference_id: int | None = Field(default=None, gt=0)
    reason: str = Field(default="", max_length=500)
    next_action: str = Field(default="Complete the required task input.", max_length=300)

    @model_validator(mode="after")
    def validate_prerequisite_shape(self) -> "TaskPrerequisite":
        if self.kind in {"required_field", "allowed_values", "entity_association", "supporting_artifact"} and not self.field_key:
            raise ValueError("This prerequisite requires a field key")
        if self.kind == "allowed_values" and not self.allowed_values:
            raise ValueError("Allowed-values prerequisites require at least one value")
        if self.kind == "reference_available" and self.reference_id is None:
            raise ValueError("Reference prerequisites require a reference ID")
        if self.kind != "allowed_values" and self.allowed_values:
            raise ValueError("Allowed values are only valid for allowed-values prerequisites")
        if self.kind != "reference_available" and self.reference_id is not None:
            raise ValueError("Reference ID is only valid for reference prerequisites")
        return self


class TaskResponsibilityAssociation(StrictInput):
    professional_role_id: str = Field(min_length=1, max_length=36)
    responsibility_version_id: int | None = Field(default=None, gt=0)
    template_responsibility_version_id: int | None = Field(default=None, gt=0)


class TaskReferenceAssociation(StrictInput):
    reference_id: int = Field(gt=0)
    reference_version: int = Field(ge=1)
    is_required: bool = False


class TaskRubricAssociation(StrictInput):
    professional_role_id: str = Field(min_length=1, max_length=36)
    work_type: Literal["text", "image"]
    selection_mode: Literal["active", "pinned"] = "active"
    rubric_version_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_rubric_selection(self) -> "TaskRubricAssociation":
        if (self.selection_mode == "pinned") != (self.rubric_version_id is not None):
            raise ValueError("Pinned selection requires a rubric version; active selection must not specify one")
        return self


class TaskDefinitionCreate(StrictInput):
    scope: Literal["tenant", "global"] = "tenant"
    key: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9_-]*$")


class TaskDefinitionVersionCreate(StrictInput):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    input_schema: list[TaskInputField] = Field(default_factory=list, max_length=50)
    review_work_types: list[Literal["text", "image"]] = Field(default_factory=lambda: ["text"], min_length=1, max_length=2)
    professional_role_ids: list[str] = Field(min_length=1, max_length=30)
    responsibilities: list[TaskResponsibilityAssociation] = Field(default_factory=list, max_length=100)
    prerequisites: list[TaskPrerequisite] = Field(default_factory=list, max_length=50)
    references: list[TaskReferenceAssociation] = Field(default_factory=list, max_length=50)
    rubrics: list[TaskRubricAssociation] = Field(default_factory=list, max_length=60)
    expected_deliverables: list[str] = Field(default_factory=list, max_length=20)
    completion_expectations: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_unique_associations(self) -> "TaskDefinitionVersionCreate":
        if len({item.key for item in self.input_schema}) != len(self.input_schema):
            raise ValueError("Task input keys must be unique")
        if len(set(self.professional_role_ids)) != len(self.professional_role_ids):
            raise ValueError("Professional role IDs must be unique")
        if len(set(self.review_work_types)) != len(self.review_work_types):
            raise ValueError("Review work types must be unique")
        rubric_keys = [(item.professional_role_id, item.work_type) for item in self.rubrics]
        if len(set(rubric_keys)) != len(rubric_keys):
            raise ValueError("Only one rubric selection is allowed per role and review type")
        for rubric in self.rubrics:
            if rubric.professional_role_id not in self.professional_role_ids:
                raise ValueError("Rubric role must be an eligible task role")
        for responsibility in self.responsibilities:
            if responsibility.professional_role_id not in self.professional_role_ids:
                raise ValueError("Responsibility role must be an eligible task role")
            if (
                responsibility.responsibility_version_id is None
                and responsibility.template_responsibility_version_id is None
            ):
                raise ValueError("Responsibility associations require a responsibility version")
        if any(len(item) > 400 for item in self.expected_deliverables + self.completion_expectations):
            raise ValueError("Deliverable and completion descriptions cannot exceed 400 characters")
        return self


class TaskSubmissionValidationRequest(StrictInput):
    task_version_id: int | None = Field(default=None, gt=0)
    professional_role_id: str = Field(min_length=1, max_length=36)
    work_type: Literal["text", "image"]
    input_values: dict[str, Any] = Field(default_factory=dict, max_length=50)
    primary_file_id: int | None = Field(default=None, gt=0)


class TaskOperationContextRequest(StrictInput):
    task_version_id: int | None = Field(default=None, gt=0)
    professional_role_id: str = Field(min_length=1, max_length=36)
    operation: Literal["read", "retrieve", "evaluate"]


class ProductCreate(StrictInput):
    name: str = Field(min_length=1, max_length=200)
    brand: str = Field(min_length=1, max_length=120)
    attributes: dict[str, str] = Field(default_factory=dict, max_length=30)


class ProductResponse(BaseModel):
    id: int
    tenant_id: int
    name: str
    brand: str
    attributes: dict[str, str] = Field(default_factory=dict)
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class UserSubrolesUpdate(StrictInput):
    subroles: list[str] = Field(min_length=1, max_length=100)


class ProfessionalRoleCreate(StrictInput):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    responsibilities: str = Field(default="", max_length=8000)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Role name cannot be blank")
        return normalized


class ProfessionalRoleUpdate(StrictInput):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    responsibilities: str | None = Field(default=None, max_length=8000)
    is_enabled: bool | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Role name cannot be blank")
        return normalized


class ProfessionalRoleResponse(BaseModel):
    id: str
    key: str
    name: str
    label: str
    description: str
    responsibilities: str
    scope: Literal["global", "tenant"]
    is_active: bool
    is_enabled: bool
    evaluator_type: str


class ResponsibilityReferenceInput(StrictInput):
    reference_id: int = Field(gt=0)
    version: int = Field(gt=0)


class ResponsibilityReferenceResponse(BaseModel):
    reference_id: int
    title: str
    version: int


class ProfessionalResponsibilityInput(StrictInput):
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=5000)
    classification: str = Field(default="general", min_length=1, max_length=80)
    priority: int = Field(default=50, ge=0, le=100)
    requirement_level: Literal["mandatory", "advisory"] = "advisory"
    expected_outcomes: list[str] = Field(default_factory=list, max_length=20)
    applicable_conditions: list[str] = Field(default_factory=list, max_length=20)
    supporting_references: list[ResponsibilityReferenceInput] = Field(default_factory=list, max_length=30)
    is_active: bool = True

    @field_validator("title", "classification")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field cannot be blank")
        return normalized

    @field_validator("expected_outcomes", "applicable_conditions")
    @classmethod
    def normalize_text_list(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if any(not value or len(value) > 500 for value in normalized):
            raise ValueError("List values must be between 1 and 500 characters")
        if len(set(normalized)) != len(normalized):
            raise ValueError("List values must be unique")
        return normalized

    @field_validator("supporting_references")
    @classmethod
    def require_unique_references(
        cls,
        values: list[ResponsibilityReferenceInput],
    ) -> list[ResponsibilityReferenceInput]:
        reference_ids = [item.reference_id for item in values]
        if len(set(reference_ids)) != len(reference_ids):
            raise ValueError("Supporting references must be unique")
        return values


class ProfessionalResponsibilityResponse(BaseModel):
    id: str
    professional_role_id: str
    tenant_id: int | None
    source_template_responsibility_id: str | None
    version: int
    title: str
    description: str
    classification: str
    priority: int
    requirement_level: Literal["mandatory", "advisory"]
    expected_outcomes: list[str]
    applicable_conditions: list[str]
    supporting_references: list[ResponsibilityReferenceResponse]
    is_active: bool
    created_at: datetime


class ProfessionalResponsibilityVersionResponse(BaseModel):
    version: int
    title: str
    description: str
    classification: str
    priority: int
    requirement_level: Literal["mandatory", "advisory"]
    expected_outcomes: list[str]
    applicable_conditions: list[str]
    supporting_references: list[ResponsibilityReferenceResponse]
    is_active: bool
    created_at: datetime


class UserRoleUpdate(StrictInput):
    role: Literal["user", "admin", "mekanic"]


class MekanicReviewRequest(StrictInput):
    subrole: str = Field(min_length=1, max_length=40)


class CriterionEvidenceRequirement(StrictInput):
    source: Literal["reference_field", "reference_section", "artifact", "visual", "qualitative", "hidden"]
    label: str = Field(min_length=1, max_length=100, pattern=r"^[^\r\n]+$")
    category: str | None = Field(default=None, min_length=1, max_length=40)
    submission_label: str | None = Field(default=None, min_length=1, max_length=100, pattern=r"^[^\r\n]+$")
    submission_format: Literal["heading"] | None = None
    section: str | None = Field(default=None, min_length=1, max_length=100, pattern=r"^[^\r\n]+$")
    comparison: Literal["exact"] | None = None

    @model_validator(mode="after")
    def validate_source(self) -> "CriterionEvidenceRequirement":
        if self.source.startswith("reference_") != bool(self.category):
            raise ValueError("A reference requirement needs a reference category.")
        if self.submission_label and self.source not in {"reference_field", "artifact"}:
            raise ValueError("A submitted field applies only to a reference field or artifact requirement.")
        if self.section and self.source != "reference_field":
            raise ValueError("Only reference fields may specify a containing section.")
        if self.comparison and (self.source != "reference_field" or not self.submission_label):
            raise ValueError("An exact comparison needs a reference field and submitted field.")
        if self.submission_format and (self.source != "artifact" or self.submission_label):
            raise ValueError("A submitted heading is an artifact requirement.")
        return self


def criterion_evidence_anchors(requirements: list[CriterionEvidenceRequirement]) -> dict:
    return {"evidence_requirements": [item.model_dump(exclude_none=True) for item in requirements]} if requirements else {}


class RubricCriterionInput(StrictInput):
    key: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=100)
    guidance: str = Field(min_length=1, max_length=500)
    evidence_requirements: list[CriterionEvidenceRequirement] = Field(default_factory=list, max_length=24)


class RubricVersionCreate(StrictInput):
    version: str = Field(min_length=1, max_length=50)
    work_type: Literal["text", "image"] = "text"
    subrole: str = "all"
    criteria: list[RubricCriterionInput] = Field(min_length=1, max_length=12)


class RubricCriterionResponse(BaseModel):
    key: str
    name: str
    guidance: str
    evidence_requirements: list[CriterionEvidenceRequirement] = Field(default_factory=list, max_length=24)


class RubricVersionResponse(BaseModel):
    id: int
    tenant_id: int
    version: str
    work_type: Literal["text", "image"] = "text"
    subrole: str = "all"
    is_active: bool
    criteria: list[RubricCriterionResponse]
    created_at: datetime


class CopywritingRubricCriterionResponse(BaseModel):
    key: str
    name: str
    guidance: str
    weight: int
    scoring_anchors: dict[int, str]


class CopywritingRubricVersionResponse(BaseModel):
    id: int
    tenant_id: int
    version: str
    subrole: str
    evaluation_type: Literal["copywriting"] = "copywriting"
    passing_threshold: int
    mandatory_gates: dict[str, Any]
    is_active: bool
    criteria: list[CopywritingRubricCriterionResponse]
    created_at: datetime


class CopywritingRubricCriterionInput(StrictInput):
    key: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=100)
    guidance: str = Field(min_length=1, max_length=500)
    weight: int = Field(ge=0, le=100)
    scoring_anchors: dict[int, str] = Field(min_length=6, max_length=6)


class ReferenceDocumentCreate(StrictInput):
    slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    title: str = Field(min_length=1, max_length=200)
    markdown_content: str = Field(min_length=1, max_length=20000)
    subrole: str = "copywriter"
    category: str = Field(default="brand_guidelines", min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    brand: str | None = Field(default=None, max_length=120)
    task_type: Literal["meta_ad", "social_caption", "video_script", "product_description"] | None = None
    approval_status: Literal["pending", "approved", "rejected"] = "pending"
    product_ids: list[int] = Field(default_factory=list, max_length=50)
    department_id: int | None = Field(default=None, gt=0)


class ReferenceUploadMetadata(StrictInput):
    slug: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    title: str = Field(min_length=1, max_length=200)
    subrole: str = "copywriter"
    category: str = Field(default="brand_guidelines", min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    brand: str | None = Field(default=None, max_length=120)
    task_type: Literal["meta_ad", "social_caption", "video_script", "product_description"] | None = None
    product_ids: list[int] = Field(default_factory=list, max_length=50)
    department_id: int | None = Field(default=None, gt=0)


class ReferenceDocumentUpdate(StrictInput):
    title: str = Field(min_length=1, max_length=200)
    markdown_content: str = Field(min_length=1, max_length=20000)
    subrole: str | None = None
    category: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    brand: str | None = Field(default=None, max_length=120)
    task_type: Literal["meta_ad", "social_caption", "video_script", "product_description"] | None = None
    approval_status: Literal["pending", "approved", "rejected"] | None = None
    product_ids: list[int] | None = Field(default=None, max_length=50)
    department_id: int | None = Field(default=None, gt=0)


class DepartmentCreate(StrictInput):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    parent_department_id: int | None = Field(default=None, gt=0)


class DepartmentMembershipCreate(StrictInput):
    user_id: int = Field(gt=0)


class DepartmentResourceGrantCreate(StrictInput):
    department_id: int = Field(gt=0)
    operations: list[Literal["read", "retrieve", "evaluate"]] = Field(
        default_factory=lambda: ["read"],
        min_length=1,
        max_length=3,
    )
    allowed_roles: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("operations")
    @classmethod
    def unique_operations(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("Operations must be unique")
        return value

    @field_validator("allowed_roles")
    @classmethod
    def unique_allowed_roles(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("Allowed roles must be unique")
        if any(not role or len(role) > 80 for role in value):
            raise ValueError("Allowed roles must be non-empty identifiers of at most 80 characters")
        return value


class DepartmentResponse(BaseModel):
    id: int
    tenant_id: int
    slug: str
    name: str
    description: str
    parent_department_id: int | None
    is_active: bool
    revision: int
    created_at: datetime
    updated_at: datetime


class DepartmentMembershipResponse(BaseModel):
    user_id: int
    department_id: int
    is_active: bool
    revision: int
    created_at: datetime
    updated_at: datetime


class DepartmentResourceGrantResponse(BaseModel):
    id: int
    tenant_id: int
    department_id: int
    reference_id: int
    operations: list[str]
    allowed_roles: list[str]
    is_active: bool
    revision: int
    created_at: datetime
    revoked_at: datetime | None


class DepartmentHandoffGenerate(StrictInput):
    reference_id: int = Field(gt=0)
    event_type: str = Field(default="deliverable_update", min_length=1, max_length=80)
    affected_operations: list[Literal["read", "retrieve", "evaluate"]] = Field(
        default_factory=lambda: ["read"],
        min_length=1,
        max_length=3,
    )
    origin_event_id: str | None = Field(default=None, max_length=64)
    verification_state: Literal["supported", "confirmed", "ambiguous", "conflicting", "unverified", "stale", "revoked"] = "supported"
    currentness: Literal["current", "stale", "superseded", "unavailable"] = "current"
    missing_information: list[str] = Field(default_factory=list, max_length=20)


class DepartmentHandoffResponse(BaseModel):
    id: str
    tenant_id: int
    event_id: str
    event_type: str
    source_department_id: int
    destination_department_id: int
    originating_resource_type: str
    originating_resource_id: str
    source_version: str
    affected_operations: list[str]
    evidence_provenance: dict
    verification_state: str
    currentness: str
    action_required: bool
    clarification_required: bool
    clarification: dict
    status: str
    created_at: datetime
    updated_at: datetime
    superseded_at: datetime | None


class HandoffNotificationResponse(BaseModel):
    id: str
    tenant_id: int
    handoff_id: str
    event_id: str
    notification_status: str
    read_at: datetime | None
    acknowledged_at: datetime | None
    delivery_revision: int
    handoff: DepartmentHandoffResponse
    created_at: datetime
    updated_at: datetime


class ReferenceDocumentResponse(BaseModel):
    id: int
    tenant_id: int
    department_id: int | None = None
    slug: str
    title: str
    markdown_content: str
    subrole: str = "all"
    category: str = "brand_guidelines"
    brand: str | None = None
    task_type: str | None = None
    product_ids: list[int] = Field(default_factory=list)
    approval_status: str = "pending"
    version: int
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


CopywritingTaskType = Literal["meta_ad", "social_caption", "video_script", "product_description"]


class CopywritingSubmissionCreate(StrictInput):
    title: str = Field(min_length=1, max_length=200)
    brand: str = Field(min_length=1, max_length=120)
    product_id: int | None = Field(default=None, gt=0)
    subrole: str = Field(default="copywriter", min_length=1, max_length=40)
    task_type: CopywritingTaskType
    platform: str = Field(min_length=1, max_length=120)
    target_audience: str = Field(min_length=1, max_length=500)
    task_objective: str = Field(min_length=1, max_length=1000)
    creative_brief: str = Field(min_length=1, max_length=5000)
    content_text: str | None = Field(default=None, min_length=1, max_length=40000)
    file_id: int | None = None
    reference_versions: dict[int, int] = Field(default_factory=dict, max_length=30)

    @model_validator(mode="after")
    def require_one_submission_source(self) -> "CopywritingSubmissionCreate":
        if (self.content_text is None) == (self.file_id is None):
            raise ValueError("Provide either content_text or an uploaded Markdown file")
        return self


class CopywritingEvidence(StrictInput):
    source_type: Literal["submission", "creative_brief"] = "submission"
    submission_quote: str = Field(min_length=1, max_length=500)
    reference_id: int | None = None
    reference_quote: str | None = Field(default=None, max_length=800)

    @model_validator(mode="after")
    def pair_reference_citation(self) -> "CopywritingEvidence":
        if (self.reference_id is None) != (self.reference_quote is None):
            raise ValueError("Reference id and quote must be provided together")
        return self


class CopywritingCriterionAssessment(StrictInput):
    criterion_key: str = Field(min_length=2, max_length=64)
    score: int = Field(ge=0, le=5)
    reasoning: str = Field(min_length=1, max_length=500)
    evidence: list[CopywritingEvidence] = Field(min_length=1, max_length=8)
    suggestions: list[str] = Field(min_length=1, max_length=4)


class CopywritingClaimAssessment(StrictInput):
    submission_quote: str = Field(min_length=1, max_length=500)
    status: Literal["supported", "unsupported", "conflicting"]
    critical: bool
    reasoning: str = Field(min_length=1, max_length=500)
    evidence: list[CopywritingEvidence] = Field(max_length=8)
    suggested_correction: str | None = Field(default=None, max_length=500)


class ResponsibilityReferenceCitation(StrictInput):
    reference_id: int = Field(gt=0)
    version: int = Field(ge=1)


class ResponsibilityEvidence(StrictInput):
    source_type: Literal["submission_text", "visible_detail"]
    quote: str | None = Field(default=None, max_length=500)
    visual_detail_id: str | None = Field(default=None, min_length=1, max_length=32)

    @model_validator(mode="after")
    def require_matching_evidence_source(self) -> "ResponsibilityEvidence":
        if self.source_type == "submission_text":
            if not self.quote or self.visual_detail_id is not None:
                raise ValueError("Text evidence requires a quote and cannot cite a visual detail")
        elif self.quote is not None or self.visual_detail_id is None:
            raise ValueError("Visual evidence requires a visual detail ID and cannot cite a quote")
        return self


class ResponsibilityAssessment(StrictInput):
    responsibility_id: str = Field(min_length=1, max_length=36)
    responsibility_version: int = Field(ge=1)
    state: Literal[
        "satisfied",
        "partially_satisfied",
        "not_satisfied",
        "not_applicable",
        "insufficient_evidence",
        "conflict_detected",
    ]
    reasoning_summary: str = Field(min_length=1, max_length=1000)
    evidence: list[ResponsibilityEvidence] = Field(default_factory=list, max_length=12)
    supporting_references: list[ResponsibilityReferenceCitation] = Field(default_factory=list, max_length=30)
    missing_information: list[str] = Field(default_factory=list, max_length=10)
    actionable_guidance: list[str] = Field(default_factory=list, max_length=10)


class CopywritingReviewDraft(StrictInput):
    criteria: list[CopywritingCriterionAssessment] = Field(min_length=1, max_length=12)
    claims: list[CopywritingClaimAssessment] = Field(max_length=30)
    responsibility_assessments: list[ResponsibilityAssessment] = Field(default_factory=list)


class CopywritingCriterionResult(BaseModel):
    criterion_key: str
    name: str
    weight: int
    score: int
    weighted_points: float
    reasoning: str
    evidence: list[CopywritingEvidence]
    suggestions: list[str]


class CopywritingClaimResult(BaseModel):
    submission_quote: str
    status: Literal["supported", "unsupported", "conflicting"]
    critical: bool
    reasoning: str
    evidence: list[CopywritingEvidence]
    suggested_correction: str | None = None


class CopywritingRubricCreate(StrictInput):
    version: str = Field(min_length=1, max_length=50)
    subrole: str = Field(default="copywriter", min_length=1, max_length=40)
    passing_threshold: int = Field(default=80, ge=0, le=100)
    mandatory_gates: dict[str, Any] = Field(
        default_factory=lambda: {
            "factual_product_accuracy": 4,
            "brief_adherence": 3,
            "critical_unsupported_claims": "block",
        }
    )
    criteria: list[CopywritingRubricCriterionInput] = Field(min_length=1, max_length=12)


class CopywritingPilotConfigUpdate(StrictInput):
    employee_name: str = Field(min_length=1, max_length=120)
    employee_user_id: int | None = None
    subrole: str = Field(min_length=1, max_length=40)
    assigned_manager_subrole: str = Field(min_length=1, max_length=40)
    brand: str | None = Field(default=None, max_length=120)
    initial_task_type: CopywritingTaskType
    sample_size: int = Field(ge=1, le=100)
    reviewer_user_id: int | None = None


class CopywritingPilotConfigResponse(BaseModel):
    id: int
    tenant_id: int
    employee_name: str
    employee_user_id: int | None
    subrole: str
    assigned_manager_subrole: str
    brand: str | None
    initial_task_type: CopywritingTaskType
    sample_size: int
    reviewer_user_id: int | None
    version: int
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


class CopywritingEvaluationResponse(BaseModel):
    evaluation_id: int
    submission_id: int
    revision_id: int | None = None
    overall_score: float | None
    status: Literal["pass", "needs_revision", "insufficient_evidence"]
    passing_threshold: int
    result: dict[str, Any]
    rubric_version: str
    provider: str
    model: str
    submission_timestamp: datetime
    evaluation_timestamp: datetime
    manager_review: dict[str, Any]
    responsibility_snapshot: dict[str, Any] | None = None


class CopywritingWorkflowResponse(BaseModel):
    submission: SubmissionResponse
    context: dict[str, Any]
    evaluations: list[CopywritingEvaluationResponse]


class CopywritingScoreOverride(StrictInput):
    criterion_key: str = Field(min_length=2, max_length=64)
    score: int = Field(ge=0, le=5)
    justification: str = Field(min_length=1, max_length=1000)


class CopywritingFeedbackCorrection(StrictInput):
    criterion_key: str = Field(min_length=2, max_length=64)
    corrected_feedback: str = Field(min_length=1, max_length=1000)


class CopywritingManagerReviewCreate(StrictInput):
    accept_ai_evaluation: bool
    score_overrides: list[CopywritingScoreOverride] = Field(default_factory=list, max_length=12)
    feedback_corrections: list[CopywritingFeedbackCorrection] = Field(default_factory=list, max_length=12)
    review_comments: str = Field(default="", max_length=2000)
    final_approval_status: Literal["approved", "needs_revision", "rejected"]

    @model_validator(mode="after")
    def unique_review_criteria(self) -> "CopywritingManagerReviewCreate":
        override_keys = [item.criterion_key for item in self.score_overrides]
        correction_keys = [item.criterion_key for item in self.feedback_corrections]
        if len(override_keys) != len(set(override_keys)):
            raise ValueError("Score overrides must be unique by criterion")
        if len(correction_keys) != len(set(correction_keys)):
            raise ValueError("Feedback corrections must be unique by criterion")
        return self


class EvaluationCriterionFeedback(StrictInput):
    criterion_key: str = Field(min_length=2, max_length=64)
    assessment: Literal["met", "partial", "needs_work", "not_assessable"]
    feedback: str = Field(min_length=1, max_length=500)
    evidence: list[Annotated[str, StringConstraints(strip_whitespace=False)]] = Field(max_length=12)


class RetrievedReferenceMetadata(BaseModel):
    source_id: int
    version: int
    category: str
    relevance_score: float
    search_type: Literal["vector", "keyword"]


def _validate_review_improvements(mistakes: list, improvements: list, criteria: list, responsibilities: list) -> None:
    if improvements:
        return
    if mistakes or any(item.assessment in {"partial", "needs_work"} for item in criteria):
        raise ValueError("Reviews with deficiencies require at least one corrective improvement")
    if any(item.state in {"partially_satisfied", "not_satisfied"}
           and not any(action.strip() for action in item.actionable_guidance) for item in responsibilities):
        raise ValueError("Responsibility deficiencies require corrective guidance")


class EvaluationDraft(StrictInput):
    strengths: list[str] = Field(min_length=1, max_length=5)
    mistakes: list[str] = Field(max_length=5)
    improvements: list[Annotated[str, Field(min_length=1)]] = Field(max_length=5)
    criteria: list[EvaluationCriterionFeedback] = Field(min_length=1, max_length=12)
    reference_ids: list[int] = Field(max_length=10)
    retrieved_references: list[RetrievedReferenceMetadata] = Field(default_factory=list, max_length=20)
    missing_evidence: list[str] = Field(default_factory=list, max_length=20)
    responsibility_assessments: list[ResponsibilityAssessment] = Field(default_factory=list)
    responsibility_missing_evidence: list[str] = Field(default_factory=list)
    retrieval_diagnostics: dict[str, Any] = Field(default_factory=dict)
    guidance: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    context_contract_version: str | None = None
    sufficiency: dict[str, Any] = Field(default_factory=dict)
    instrumentation: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_actions_for_deficiencies(self) -> "EvaluationDraft":
        _validate_review_improvements(self.mistakes, self.improvements, self.criteria, self.responsibility_assessments)
        return self


class VisualEvidence(StrictInput):
    id: str = Field(min_length=1, max_length=32)
    region: Literal[
        "top_left",
        "top_center",
        "top_right",
        "middle_left",
        "center",
        "middle_right",
        "bottom_left",
        "bottom_center",
        "bottom_right",
        "whole_image",
    ]
    detail: str = Field(min_length=1, max_length=240)


class DeliveredEvaluationDraft(EvaluationDraft):
    """The application may withhold unsafe provider findings."""

    strengths: list[str] = Field(max_length=5)
    visual_grounding_containment: bool = Field(default=False, exclude=True)
    text_grounding_containment: bool = Field(default=False, exclude=True)

    @model_validator(mode="after")
    def require_actions_for_deficiencies(self) -> "DeliveredEvaluationDraft":
        if not (self.visual_grounding_containment or self.text_grounding_containment):
            if not self.strengths:
                raise ValueError("Reviews require a strength")
            super().require_actions_for_deficiencies()
        return self


class DeliveredVisualEvidence(VisualEvidence):
    validation_status: Literal["supported", "indeterminate", "qualitative"] | None = None


class ImageClaimEvidence(VisualEvidence):
    # Decode optional extensions independently so one malformed claim can be
    # withheld without rejecting otherwise valid observations in the response.
    claims: Any = None


class ImageFeedback(StrictInput):
    text: str = Field(min_length=1, max_length=500)
    evidence_ids: list[str] = Field(min_length=1, max_length=12)
    claim_ids: Any = None


class ImageCriterionFeedback(StrictInput):
    criterion_key: str = Field(min_length=2, max_length=64)
    assessment: Literal["met", "partial", "needs_work", "not_assessable"]
    feedback: str = Field(min_length=1, max_length=500)
    evidence_ids: list[str] = Field(max_length=12)
    claim_ids: Any = None


class ImageEvaluationDraft(StrictInput):
    visible_details: list[ImageClaimEvidence] = Field(min_length=1, max_length=12)
    strengths: list[ImageFeedback] = Field(min_length=1, max_length=5)
    mistakes: list[ImageFeedback] = Field(max_length=5)
    improvements: list[ImageFeedback] = Field(max_length=5)
    criteria: list[ImageCriterionFeedback] = Field(min_length=1, max_length=12)
    reference_ids: list[int] = Field(default_factory=list, max_length=10)
    responsibility_assessments: list[ResponsibilityAssessment] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_actions_for_deficiencies(self) -> "ImageEvaluationDraft":
        _validate_review_improvements(self.mistakes, self.improvements, self.criteria, self.responsibility_assessments)
        return self


class RevisionCreate(StrictInput):
    content_text: str | None = Field(default=None, min_length=1, max_length=40000)
    file_id: int | None = None

    @model_validator(mode="after")
    def require_one_revision_source(self) -> "RevisionCreate":
        if (self.content_text is None) == (self.file_id is None):
            raise ValueError("Provide either content_text or file_id")
        return self


class RevisionResponse(BaseModel):
    id: int
    submission_id: int
    revision_number: int
    status: str
    content_text: str | None
    file_id: int | None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class EvaluationEventResponse(BaseModel):
    id: int
    submission_id: int
    revision_id: int | None
    subrole: str = "all"
    professional_role_name: str | None = None
    professional_role_responsibilities: str | None = None
    responsibility_snapshot: dict[str, Any] | None = None
    task_snapshot: dict[str, Any] | None = None
    task_input_snapshot: dict[str, Any] | None = None
    reference_snapshot: dict[str, Any] | None = None
    evaluation_context_snapshot: dict[str, Any] | None = None
    sufficiency_snapshot: dict[str, Any] | None = None
    instrumentation_snapshot: dict[str, Any] | None = None
    rubric_version: str
    provider: str
    model: str
    result: DeliveredEvaluationDraft
    visual_evidence: list[DeliveredVisualEvidence] = Field(default_factory=list)
    patterns: list[str]
    created_at: datetime


class FinalizeRequest(StrictInput):
    revision_id: int | None = None


class WorkflowResponse(BaseModel):
    submission: SubmissionResponse
    subroles: list[str] = Field(default_factory=lambda: ["unassigned"])
    review_unavailable_reason: str | None = None
    revisions: list[RevisionResponse]
    evaluations: list[EvaluationEventResponse]
    copywriting_evaluations: list[CopywritingEvaluationResponse] = Field(default_factory=list)
    patterns: list[str]


class DailyReportFinding(BaseModel):
    text: str
    count: int


class DailyReportRepeatedIssue(BaseModel):
    criterion_key: str
    criterion_name: str
    rubric_version_id: int
    affected_submissions: int
    work_type: Literal["text", "image"]


class DailyReportTrend(BaseModel):
    compared_reviews: int
    improved: int
    unchanged: int
    declined: int


class DailyReportModality(BaseModel):
    submissions: int
    completed_reviews: int
    revisions: int
    strengths: list[DailyReportFinding]
    mistakes: list[DailyReportFinding]
    improvements: list[DailyReportFinding]
    repeated_issues: list[DailyReportRepeatedIssue]
    improvement_trend: DailyReportTrend


class DailyReportResponse(BaseModel):
    date: date
    tenant_id: int
    scope: Literal["user", "tenant"]
    subrole: str | None = None
    total_submissions: int
    completed_reviews: int
    total_revisions: int
    text: DailyReportModality
    image: DailyReportModality


class MonthlyReportResponse(BaseModel):
    month: str
    tenant_id: int
    scope: Literal["user", "tenant"]
    subrole: str | None = None
    total_submissions: int
    completed_reviews: int
    total_revisions: int
    text: DailyReportModality
    image: DailyReportModality
