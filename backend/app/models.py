from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, JSON, String, Text, UniqueConstraint, event, text
from sqlalchemy.orm import relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RoleName(str, Enum):
    USER = "user"
    ADMIN = "admin"
    MEKANIC = "mekanic"


class Tenant(Base):
    __tablename__ = "tenants"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), unique=True, nullable=False)
    slug = Column(String(80), unique=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    users = relationship("User", back_populates="tenant")
    submissions = relationship("Submission", back_populates="tenant")
    files = relationship("UploadedFile", back_populates="tenant")
    audit_logs = relationship("AuditLog", back_populates="tenant")
    memberships = relationship("Membership", back_populates="tenant")
    products = relationship("Product", back_populates="tenant", cascade="all, delete-orphan")
    rubric_versions = relationship("RubricVersion", back_populates="tenant")
    reference_documents = relationship("ReferenceDocument", back_populates="tenant")


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    name = Column(String(200), nullable=False)
    brand = Column(String(120), nullable=False)
    attributes_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_products_tenant_id"),
        Index("ix_products_tenant_brand_name", "tenant_id", "brand", "name"),
    )

    tenant = relationship("Tenant", back_populates="products")
    reference_associations = relationship(
        "ReferenceProduct",
        back_populates="product",
        cascade="all, delete-orphan",
        overlaps="product_associations,reference",
    )

    @property
    def attributes(self) -> dict[str, str]:
        return self.attributes_json or {}


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    username = Column(String(80), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    tenant = relationship("Tenant", back_populates="users")
    memberships = relationship("Membership", back_populates="user", cascade="all, delete-orphan")
    submissions = relationship("Submission", back_populates="user")
    uploaded_files = relationship("UploadedFile", back_populates="user")
    audit_logs = relationship("AuditLog", back_populates="actor_user")
    sessions = relationship("AuthSession", back_populates="user")
    behavioral_memory = relationship("BehavioralMemory", back_populates="user")


class Membership(Base):
    __tablename__ = "memberships"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    role = Column(String(30), nullable=False, default=RoleName.USER.value)
    subroles = Column(JSON, nullable=False, default=lambda: ["unassigned"])
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (UniqueConstraint("user_id", "tenant_id", name="uq_membership_user_tenant"),)

    user = relationship("User", back_populates="memberships")
    tenant = relationship("Tenant", back_populates="memberships")


class ExternalApplication(Base):
    __tablename__ = "external_applications"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    name = Column(String(120), nullable=False)
    name_key = Column(String(360), nullable=False)
    description = Column(Text, nullable=False, default="")
    scopes = Column(JSON, nullable=False, default=list)
    disabled_at = Column(DateTime(timezone=True))
    authorization_revision = Column(Integer, nullable=False, default=1)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)

    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_external_app_id_tenant"),
        UniqueConstraint("tenant_id", "name_key", name="uq_external_app_tenant_name"),
    )


class ExternalApplicationCredential(Base):
    __tablename__ = "external_application_credentials"

    id = Column(String(36), primary_key=True)
    application_id = Column(String(36), nullable=False)
    tenant_id = Column(Integer, nullable=False)
    secret_digest = Column(String(64), nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_external_credential_application_tenant",
        ),
        Index("ix_external_credentials_application_tenant", "application_id", "tenant_id"),
    )


class ExternalIdentityMapping(Base):
    __tablename__ = "external_identity_mappings"

    id = Column(String(36), primary_key=True)
    application_id = Column(String(36), nullable=False)
    tenant_id = Column(Integer, nullable=False)
    subject = Column(String(255), nullable=False)
    user_id = Column(Integer, nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    revoked_at = Column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_external_mapping_application_tenant",
        ),
        ForeignKeyConstraint(
            ["user_id", "tenant_id"], ["memberships.user_id", "memberships.tenant_id"],
            name="fk_external_mapping_membership", ondelete="CASCADE",
        ),
        UniqueConstraint("application_id", "subject", name="uq_external_mapping_application_subject"),
        Index("ix_external_mappings_user_tenant", "user_id", "tenant_id"),
    )


class ExternalWorkOperation(Base):
    __tablename__ = "external_work_operations"

    application_id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, nullable=False)
    operation_id = Column(String(100), primary_key=True)
    task_definition_id = Column(String(36), ForeignKey("task_definitions.id"), nullable=False)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)

    __table_args__ = (
        ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_external_work_operation_application",
        ),
    )


class ExternalWorkReceipt(Base):
    __tablename__ = "external_work_receipts"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, nullable=False)
    application_id = Column(String(36), nullable=False)
    mapping_id = Column(String(36), nullable=False)
    employee_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    operation_id = Column(String(100), nullable=False)
    work_id = Column(String(100), nullable=False)
    work_revision = Column(String(100), nullable=False)
    idempotency_key = Column(String(100))
    payload_fingerprint = Column(String(64), nullable=False)
    source_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    initial_status = Column(String(40), nullable=False)
    initial_context = Column(JSON, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_external_work_receipt_application",
        ),
        UniqueConstraint(
            "application_id", "tenant_id", "mapping_id", "operation_id", "work_id", "work_revision",
            name="uq_external_work_revision",
        ),
        UniqueConstraint(
            "application_id", "tenant_id", "mapping_id", "operation_id", "idempotency_key",
            name="uq_external_work_retry",
        ),
    )


class HostFeedbackEvent(Base):
    __tablename__ = "host_feedback_events"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    application_id = Column(String(36), nullable=False)
    credential_id = Column(String(36), nullable=False)
    mapping_id = Column(String(36), nullable=False)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    receipt_id = Column(String(36), ForeignKey("external_work_receipts.id", ondelete="CASCADE"), nullable=False)
    work_id = Column(String(100), nullable=False)
    work_revision = Column(String(100), nullable=False)
    operation_id = Column(String(100), nullable=False)
    task_definition_id = Column(String(36), nullable=True)
    task_version_id = Column(Integer, nullable=True)
    role_id = Column(String(36), nullable=True)
    guidance_event_id = Column(String(100), nullable=False)
    finding_id = Column(String(64), nullable=False)
    kind = Column(String(32), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    provenance = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (
        ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_host_feedback_application", ondelete="CASCADE",
        ),
        UniqueConstraint("tenant_id", "fingerprint", name="uq_host_feedback_fingerprint"),
        Index("ix_host_feedback_tenant_created", "tenant_id", "created_at", "id"),
    )


@event.listens_for(HostFeedbackEvent, "before_update")
def prevent_host_feedback_mutation(_mapper, _connection, _target):
    raise ValueError("Host feedback events are immutable.")


class PassiveGuidanceState(Base):
    __tablename__ = "passive_guidance_states"

    stream_key = Column(String(64), primary_key=True)
    application_id = Column(String(36), nullable=False)
    tenant_id = Column(Integer, nullable=False)
    expires_at = Column(Integer, nullable=False)
    state = Column(JSON, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_passive_state_application", ondelete="CASCADE",
        ),
        Index("ix_passive_state_expiry", "application_id", "expires_at"),
    )


class PassiveGuidanceBudget(Base):
    __tablename__ = "passive_guidance_budgets"

    application_id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, nullable=False)
    window = Column(Integer, nullable=False)
    claimed = Column(Integer, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_passive_budget_application", ondelete="CASCADE",
        ),
    )


class Department(Base):
    __tablename__ = "departments"

    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    slug = Column(String(100), nullable=False)
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=False, default="")
    parent_department_id = Column(Integer, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    revision = Column(Integer, nullable=False, default=1)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_departments_tenant_id"),
        UniqueConstraint("tenant_id", "slug", name="uq_departments_tenant_slug"),
        ForeignKeyConstraint(
            ["tenant_id", "parent_department_id"],
            ["departments.tenant_id", "departments.id"],
            name="fk_department_parent",
        ),
        Index("ix_departments_tenant_active", "tenant_id", "is_active"),
    )


class DepartmentMembership(Base):
    __tablename__ = "department_memberships"

    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    user_id = Column(Integer, nullable=False)
    department_id = Column(Integer, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    revision = Column(Integer, nullable=False, default=1)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    revoked_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "user_id", "department_id",
            name="uq_department_membership_identity",
        ),
        ForeignKeyConstraint(
            ["user_id", "tenant_id"],
            ["memberships.user_id", "memberships.tenant_id"],
            name="fk_department_membership_tenant_user",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name="fk_department_membership_tenant_department",
        ),
        Index("ix_department_memberships_user_active", "tenant_id", "user_id", "is_active"),
        Index("ix_department_memberships_department_active", "tenant_id", "department_id", "is_active"),
    )


class DepartmentResourceGrant(Base):
    __tablename__ = "department_resource_grants"

    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    department_id = Column(Integer, nullable=False)
    reference_id = Column(Integer, nullable=False)
    operations_json = Column(JSON, nullable=False, default=lambda: ["read"])
    allowed_roles_json = Column(JSON, nullable=False, default=list)
    is_active = Column(Boolean, nullable=False, default=True)
    revision = Column(Integer, nullable=False, default=1)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    revoked_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name="fk_department_resource_grant_tenant_department",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reference_id"],
            ["reference_documents.tenant_id", "reference_documents.id"],
            ondelete="CASCADE",
            name="fk_department_resource_grant_reference",
        ),
        Index(
            "ix_department_resource_grants_resource_active",
            "tenant_id", "reference_id", "is_active",
        ),
        Index(
            "ix_department_resource_grants_department_active",
            "tenant_id", "department_id", "is_active",
        ),
    )


class DepartmentHandoff(Base):
    __tablename__ = "department_handoffs"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    event_id = Column(String(64), nullable=False)
    event_type = Column(String(80), nullable=False)
    source_department_id = Column(Integer, nullable=False)
    destination_department_id = Column(Integer, nullable=False)
    originating_resource_type = Column(String(80), nullable=False)
    originating_resource_id = Column(String(120), nullable=False)
    source_version = Column(String(255), nullable=False)
    affected_operations_json = Column(JSON, nullable=False, default=list)
    evidence_provenance_json = Column(JSON, nullable=False, default=dict)
    verification_state = Column(String(30), nullable=False, default="supported")
    currentness = Column(String(30), nullable=False, default="current")
    action_required = Column(Boolean, nullable=False, default=False)
    clarification_required = Column(Boolean, nullable=False, default=False)
    clarification_json = Column(JSON, nullable=False, default=dict)
    status = Column(String(30), nullable=False, default="active")
    superseded_by_handoff_id = Column(String(36), ForeignKey("department_handoffs.id"), nullable=True)
    created_by_user_id = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    superseded_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "verification_state IN ('supported', 'confirmed', 'ambiguous', 'conflicting', 'unverified', 'stale', 'revoked')",
            name="ck_department_handoff_verification",
        ),
        CheckConstraint(
            "currentness IN ('current', 'stale', 'superseded', 'unavailable')",
            name="ck_department_handoff_currentness",
        ),
        CheckConstraint(
            "status IN ('active', 'requires_clarification', 'superseded', 'stale', 'revoked')",
            name="ck_department_handoff_status",
        ),
        UniqueConstraint("tenant_id", "event_id", "destination_department_id", name="uq_department_handoff_event_destination"),
        ForeignKeyConstraint(
            ["tenant_id", "source_department_id"],
            ["departments.tenant_id", "departments.id"],
            name="fk_department_handoff_source_department",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "destination_department_id"],
            ["departments.tenant_id", "departments.id"],
            name="fk_department_handoff_destination_department",
        ),
        Index("ix_department_handoffs_tenant_status", "tenant_id", "status"),
        Index("ix_department_handoffs_resource", "tenant_id", "originating_resource_type", "originating_resource_id"),
    )

    tenant = relationship("Tenant")
    superseded_by = relationship("DepartmentHandoff", remote_side="DepartmentHandoff.id")


class HandoffNotification(Base):
    __tablename__ = "handoff_notifications"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    handoff_id = Column(String(36), ForeignKey("department_handoffs.id"), nullable=False)
    event_id = Column(String(64), nullable=False)
    recipient_user_id = Column(Integer, nullable=False)
    notification_status = Column(String(30), nullable=False, default="pending")
    read_at = Column(DateTime(timezone=True), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    delivery_revision = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "notification_status IN ('pending', 'delivered', 'read', 'acknowledged', 'superseded', 'revoked', 'stale')",
            name="ck_handoff_notification_status",
        ),
        UniqueConstraint("tenant_id", "event_id", "recipient_user_id", name="uq_handoff_notification_event_recipient"),
        ForeignKeyConstraint(
            ["recipient_user_id", "tenant_id"],
            ["memberships.user_id", "memberships.tenant_id"],
            name="fk_handoff_notification_tenant_recipient",
        ),
        Index("ix_handoff_notifications_recipient_status", "tenant_id", "recipient_user_id", "notification_status"),
        Index("ix_handoff_notifications_handoff", "handoff_id"),
    )

    tenant = relationship("Tenant")
    handoff = relationship("DepartmentHandoff")
class TenantInvitation(Base):
    __tablename__ = "tenant_invitations"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    email = Column(String(255), nullable=False)
    role = Column(String(30), nullable=False, default=RoleName.USER.value)
    subroles = Column(JSON, nullable=False, default=list)
    token_hash = Column(String(64), nullable=False, unique=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    redeemed_at = Column(DateTime(timezone=True), nullable=True)
    redeemed_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    revoked_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint("role IN ('user', 'admin')", name="ck_tenant_invitation_role"),
        Index("ix_tenant_invitations_tenant_email", "tenant_id", "email"),
        Index("ix_tenant_invitations_expiry", "expires_at"),
        Index("ix_tenant_invitations_active", "tenant_id", "revoked_at", "redeemed_at"),
    )

    tenant = relationship("Tenant")
    created_by = relationship("User", foreign_keys=[created_by_user_id])
    redeemed_by = relationship("User", foreign_keys=[redeemed_by_user_id])
    revoked_by = relationship("User", foreign_keys=[revoked_by_user_id])


class ExpansionSession(Base):
    __tablename__ = "expansion_sessions"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    onboarding_session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    organizational_context_version = Column(Integer, nullable=False)
    expansion_objective = Column(Text, nullable=False, default="")
    requested_change = Column(Text, nullable=False)
    affected_areas_json = Column(JSON, nullable=False, default=list)
    supporting_documents_json = Column(JSON, nullable=False, default=list)
    status = Column(String(30), nullable=False, default="draft")
    inventory_json = Column(JSON, nullable=False, default=dict)
    impact_analysis_json = Column(JSON, nullable=False, default=list)
    history_json = Column(JSON, nullable=False, default=list)
    proposal_id = Column(String(36), ForeignKey("configuration_proposals.id"), nullable=True)
    initiating_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'clarifying', 'review', 'published', 'blocked', 'archived')",
            name="ck_expansion_session_status",
        ),
        Index("ix_expansion_sessions_tenant_status", "tenant_id", "status"),
        Index("ix_expansion_sessions_tenant_updated", "tenant_id", "updated_at"),
    )

    tenant = relationship("Tenant")
    initiating_user = relationship("User")


class OnboardingSession(Base):
    __tablename__ = "onboarding_sessions"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    scope = Column(String(30), nullable=False, default="initial_company")
    status = Column(String(30), nullable=False, default="draft")
    context_version = Column(Integer, nullable=False, default=1)
    context_json = Column(JSON, nullable=False, default=dict)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    archived_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "scope IN ('initial_company', 'department', 'professional_role', 'task')",
            name="ck_onboarding_scope",
        ),
        CheckConstraint("status IN ('draft', 'archived')", name="ck_onboarding_status"),
        Index("ix_onboarding_sessions_tenant_status", "tenant_id", "status"),
        Index("ix_onboarding_sessions_tenant_updated", "tenant_id", "updated_at"),
    )

    tenant = relationship("Tenant")
    created_by = relationship("User", foreign_keys=[created_by_user_id])
    updated_by = relationship("User", foreign_keys=[updated_by_user_id])
    archived_by = relationship("User", foreign_keys=[archived_by_user_id])


class OnboardingContextVersion(Base):
    __tablename__ = "onboarding_context_versions"

    id = Column(Integer, primary_key=True)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    version = Column(Integer, nullable=False)
    context_json = Column(JSON, nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    change_summary = Column(String(500), nullable=False, default="")

    __table_args__ = (
        UniqueConstraint("session_id", "version", name="uq_onboarding_context_session_version"),
        Index("ix_onboarding_context_versions_tenant_session", "tenant_id", "session_id"),
    )

    session = relationship("OnboardingSession")
    tenant = relationship("Tenant")
    created_by = relationship("User")


class OnboardingClaim(Base):
    __tablename__ = "onboarding_claims"

    id = Column(String(36), primary_key=True)
    claim_identity = Column(String(36), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    claim_content = Column(Text, nullable=False)
    origin = Column(String(20), nullable=False)
    verification_state = Column(String(20), nullable=False, default="unverified")
    authority_state = Column(String(20), nullable=False, default="non_authoritative")
    source_identifier = Column(String(255), nullable=True)
    source_version = Column(Integer, nullable=True)
    source_excerpt = Column(Text, nullable=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    supersedes_claim_id = Column(String(36), ForeignKey("onboarding_claims.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint("origin IN ('user', 'document', 'ai')", name="ck_onboarding_claim_origin"),
        CheckConstraint(
            "verification_state IN ('unverified', 'confirmed', 'disputed')",
            name="ck_onboarding_claim_verification",
        ),
        CheckConstraint(
            "authority_state IN ('non_authoritative', 'approved', 'revoked')",
            name="ck_onboarding_claim_authority",
        ),
        Index("ix_onboarding_claims_tenant_session", "tenant_id", "session_id"),
        Index("ix_onboarding_claims_identity", "claim_identity"),
    )


class ClarificationRequirement(Base):
    __tablename__ = "clarification_requirements"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    context_version = Column(Integer, nullable=False)
    stable_identifier = Column(String(120), nullable=False)
    description = Column(Text, nullable=False)
    reason = Column(Text, nullable=False)
    affected_work = Column(String(500), nullable=False, default="")
    expected_type = Column(String(40), nullable=False)
    classification = Column(String(20), nullable=False, default="advisory")
    evidence_json = Column(JSON, nullable=False, default=list)
    missing_information = Column(JSON, nullable=False, default=list)
    conflicting_claim_ids = Column(JSON, nullable=False, default=list)
    resolution_state = Column(String(30), nullable=False, default="open")
    superseded_by_id = Column(String(36), ForeignKey("clarification_requirements.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "session_id",
            "stable_identifier",
            "context_version",
            name="uq_clarification_requirement_session_key_version",
        ),
        CheckConstraint(
            "classification IN ('blocking', 'advisory')",
            name="ck_clarification_classification",
        ),
        CheckConstraint(
            "resolution_state IN ('open', 'answered', 'deferred', 'not_applicable', 'resolved', 'disputed', 'superseded')",
            name="ck_clarification_resolution_state",
        ),
        Index("ix_clarification_requirements_tenant_session", "tenant_id", "session_id"),
        Index("ix_clarification_requirements_state", "tenant_id", "resolution_state"),
    )


class ClarificationQuestion(Base):
    __tablename__ = "clarification_questions"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    requirement_id = Column(String(36), ForeignKey("clarification_requirements.id"), nullable=False)
    context_version = Column(Integer, nullable=False)
    round_number = Column(Integer, nullable=False)
    question_text = Column(Text, nullable=False)
    explanation = Column(Text, nullable=False)
    affected_work = Column(String(500), nullable=False, default="")
    classification = Column(String(20), nullable=False, default="advisory")
    response_type = Column(String(30), nullable=False)
    response_options = Column(JSON, nullable=False, default=list)
    evidence_json = Column(JSON, nullable=False, default=list)
    provenance_json = Column(JSON, nullable=False, default=dict)
    status = Column(String(30), nullable=False, default="open")
    superseded_by_id = Column(String(36), ForeignKey("clarification_questions.id"), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "classification IN ('blocking', 'advisory')",
            name="ck_clarification_question_classification",
        ),
        CheckConstraint(
            "response_type IN ('short_text', 'long_text', 'boolean', 'number', 'date', 'single_select', 'multiple_select', 'authorized_entity')",
            name="ck_clarification_response_type",
        ),
        CheckConstraint(
            "status IN ('open', 'answered', 'deferred', 'not_applicable', 'disputed', 'resolved', 'superseded')",
            name="ck_clarification_question_status",
        ),
        Index("ix_clarification_questions_tenant_session", "tenant_id", "session_id"),
        Index("ix_clarification_questions_status", "tenant_id", "status"),
    )


class ClarificationAnswerRevision(Base):
    __tablename__ = "clarification_answer_revisions"

    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    question_id = Column(String(36), ForeignKey("clarification_questions.id"), nullable=False)
    requirement_id = Column(String(36), ForeignKey("clarification_requirements.id"), nullable=False)
    context_version = Column(Integer, nullable=False)
    revision = Column(Integer, nullable=False)
    response_value = Column(JSON, nullable=False)
    status = Column(String(30), nullable=False)
    justification = Column(Text, nullable=True)
    claim_id = Column(String(36), ForeignKey("onboarding_claims.id"), nullable=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "question_id",
            "revision",
            name="uq_clarification_answer_question_revision",
        ),
        Index("ix_clarification_answer_tenant_session", "tenant_id", "session_id"),
    )


class ClarificationRound(Base):
    __tablename__ = "clarification_rounds"

    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    round_number = Column(Integer, nullable=False)
    context_version = Column(Integer, nullable=False)
    context_fingerprint = Column(String(64), nullable=False)
    requirement_fingerprint = Column(String(64), nullable=False)
    status = Column(String(30), nullable=False, default="running")
    termination_reason = Column(String(100), nullable=True)
    provider_available = Column(Boolean, nullable=False, default=True)
    provider_call_count = Column(Integer, nullable=False, default=0)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    stage_duration_ms = Column(JSON, nullable=False, default=dict)
    generated_question_ids = Column(JSON, nullable=False, default=list)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("session_id", "round_number", name="uq_clarification_round_session_number"),
        CheckConstraint(
            "status IN ('running', 'completed', 'failed', 'terminated')",
            name="ck_clarification_round_status",
        ),
        Index("ix_clarification_rounds_tenant_session", "tenant_id", "session_id"),
    )


class ClarificationSufficiency(Base):
    __tablename__ = "clarification_sufficiency"

    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    context_version = Column(Integer, nullable=False)
    state = Column(String(40), nullable=False)
    issues_json = Column(JSON, nullable=False, default=list)
    termination_reason = Column(String(100), nullable=True)
    context_fingerprint = Column(String(64), nullable=False)
    requirement_fingerprint = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "session_id",
            "context_version",
            name="uq_clarification_sufficiency_session_version",
        ),
        CheckConstraint(
            "state IN ('sufficient', 'missing_baseline_context', 'missing_operational_information', 'missing_authoritative_knowledge', 'ambiguous', 'conflicting', 'unresolved', 'deferred')",
            name="ck_clarification_sufficiency_state",
        ),
        Index("ix_clarification_sufficiency_tenant_session", "tenant_id", "session_id"),
    )

 
WORKFLOW_PATTERN_ENTITY_TYPE = "workflow72_recurring_work"


class OrganizationalInference(Base):
    __tablename__ = "organizational_inferences"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=True)
    entity_type = Column(String(50), nullable=False)
    canonical_entity_key = Column(String(255), nullable=False)
    display_name = Column(String(255), nullable=False)
    interpretation_json = Column(JSON, nullable=False, default=dict)
    origin = Column(String(40), nullable=False)
    verification_state = Column(String(30), nullable=False, default="unverified")
    currentness = Column(String(30), nullable=False, default="current")
    operational_authority = Column(String(50), nullable=False, default="contextual_understanding_only")
    applicability = Column(String(255), nullable=False, default="tenant")
    source_fingerprint = Column(String(64), nullable=False)
    inference_revision = Column(Integer, nullable=False, default=1)
    supersedes_inference_id = Column(String(36), ForeignKey("organizational_inferences.id"), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    superseded_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "origin IN ('structured_record', 'document_claim', 'confirmed_organizational_context', 'ai_derived_inference')",
            name="ck_organizational_inference_origin",
        ),
        CheckConstraint(
            "verification_state IN ('unverified', 'supported', 'confirmed', 'ambiguous', 'conflicting', 'rejected')",
            name="ck_organizational_inference_verification",
        ),
        CheckConstraint(
            "currentness IN ('current', 'stale', 'superseded', 'unavailable')",
            name="ck_organizational_inference_currentness",
        ),
        CheckConstraint(
            "operational_authority IN ('contextual_understanding_only', 'authorized_existing_configuration')",
            name="ck_organizational_inference_authority",
        ),
        UniqueConstraint(
            "tenant_id",
            "canonical_entity_key",
            "entity_type",
            "inference_revision",
            name="uq_organizational_inference_revision",
        ),
        Index("ix_organizational_inferences_tenant_type", "tenant_id", "entity_type"),
        Index("ix_organizational_inferences_tenant_current", "tenant_id", "currentness"),
    )

    tenant = relationship("Tenant")
    session = relationship("OnboardingSession")
    created_by = relationship("User")
    supersedes = relationship("OrganizationalInference", remote_side="OrganizationalInference.id")


class OrganizationalObservation(Base):
    __tablename__ = "organizational_observations"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=True)
    source_type = Column(String(50), nullable=False)
    stable_source_id = Column(String(255), nullable=False)
    source_version = Column(String(255), nullable=True)
    source_locator = Column(Text, nullable=False, default="")
    observed_value_json = Column(JSON, nullable=False, default=dict)
    extraction_method = Column(String(50), nullable=False)
    origin = Column(String(40), nullable=False)
    verification_state = Column(String(30), nullable=False)
    currentness = Column(String(30), nullable=False, default="current")
    source_fingerprint = Column(String(64), nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "source_type",
            "stable_source_id",
            "source_version",
            "source_fingerprint",
            name="uq_organizational_observation_source",
        ),
        Index("ix_organizational_observations_tenant_source", "tenant_id", "source_type"),
        Index("ix_discovery_observation_scope_id", "tenant_id", "source_type", "id"),
    )

    tenant = relationship("Tenant")
    session = relationship("OnboardingSession")


class OrganizationalInferenceSource(Base):
    __tablename__ = "organizational_inference_sources"

    inference_id = Column(String(36), ForeignKey("organizational_inferences.id"), primary_key=True)
    observation_id = Column(String(36), ForeignKey("organizational_observations.id"), primary_key=True)
    role = Column(String(20), nullable=False)
    rationale = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint("role IN ('supporting', 'contradictory')", name="ck_organizational_inference_source_role"),
        Index("ix_organizational_inference_sources_observation", "observation_id"),
    )

    inference = relationship("OrganizationalInference")
    observation = relationship("OrganizationalObservation")


class WorkflowDiscoveryPolicy(Base):
    __tablename__ = "workflow_discovery_policies"

    tenant_id = Column(Integer, ForeignKey("tenants.id"), primary_key=True)
    version = Column(Integer, nullable=False)
    settings_json = Column(JSON, nullable=False)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class WorkflowDiscoveryCheckpoint(Base):
    __tablename__ = "workflow_discovery_checkpoints"

    tenant_id = Column(
        Integer, ForeignKey("workflow_discovery_policies.tenant_id"), primary_key=True,
    )
    family = Column(String(40), primary_key=True)
    audience = Column(String(20), primary_key=True)
    policy_version = Column(Integer, nullable=False)
    operation_id = Column(String(36), nullable=False)
    progress_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class WorkflowClarification(Base):
    __tablename__ = "workflow_clarifications"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    observation_id = Column(String(36), ForeignKey("organizational_observations.id", ondelete="CASCADE"), nullable=False)
    scope_fingerprint = Column(String(64), nullable=False)
    status = Column(String(20), nullable=False, default="pending")
    answer_json = Column(JSON, nullable=True)
    answered_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    reviewed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (
        UniqueConstraint("tenant_id", "observation_id", "scope_fingerprint", name="uq_workflow_clarification_scope"),
        CheckConstraint(
            "status IN ('pending','answered','reviewed','rejected','resolved','invalidated')",
            name="ck_workflow_clarification_status",
        ),
    )


class OrganizationalConflict(Base):
    __tablename__ = "organizational_conflicts"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=True)
    inference_id = Column(String(36), ForeignKey("organizational_inferences.id"), nullable=False)
    conflict_type = Column(String(50), nullable=False)
    incompatible_source_ids = Column(JSON, nullable=False, default=list)
    unresolved = Column(Boolean, nullable=False, default=True)
    resolution_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_organizational_conflicts_tenant_inference", "tenant_id", "inference_id"),
        Index("ix_organizational_conflicts_tenant_unresolved", "tenant_id", "unresolved"),
    )

    tenant = relationship("Tenant")
    session = relationship("OnboardingSession")
    inference = relationship("OrganizationalInference")


class OrganizationalRelationship(Base):
    __tablename__ = "organizational_relationships"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=True)
    source_entity_id = Column(String(255), nullable=False)
    source_entity_type = Column(String(50), nullable=False)
    target_entity_id = Column(String(255), nullable=False)
    target_entity_type = Column(String(50), nullable=False)
    relationship_type = Column(String(60), nullable=False)
    direction = Column(String(20), nullable=False)
    supporting_observation_ids = Column(JSON, nullable=False, default=list)
    contradictory_observation_ids = Column(JSON, nullable=False, default=list)
    source_fingerprint = Column(String(64), nullable=False)
    evidence_versions_json = Column(JSON, nullable=False, default=dict)
    origin = Column(String(40), nullable=False)
    verification_state = Column(String(30), nullable=False, default="unverified")
    currentness = Column(String(30), nullable=False, default="current")
    applicability = Column(String(255), nullable=False, default="tenant")
    materiality = Column(String(30), nullable=False, default="contextual")
    rationale = Column(Text, nullable=False, default="")
    alternative_interpretations = Column(JSON, nullable=False, default=list)
    missing_evidence = Column(JSON, nullable=False, default=list)
    inference_revision = Column(Integer, nullable=False, default=1)
    supersedes_relationship_id = Column(String(36), ForeignKey("organizational_relationships.id"), nullable=True)
    activation_state = Column(String(30), nullable=False, default="candidate")
    operational_authority = Column(String(50), nullable=False, default="contextual_understanding_only")
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    superseded_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "origin IN ('structured_record', 'document_claim', 'confirmed_organizational_context', 'ai_derived_inference')",
            name="ck_organizational_relationship_origin",
        ),
        CheckConstraint(
            "verification_state IN ('supported', 'partially_supported', 'unresolved', 'ambiguous', "
            "'conflicting', 'stale', 'unavailable', 'rejected')",
            name="ck_organizational_relationship_verification",
        ),
        CheckConstraint(
            "currentness IN ('current', 'stale', 'superseded', 'unavailable')",
            name="ck_organizational_relationship_currentness",
        ),
        CheckConstraint(
            "activation_state IN ('candidate', 'rejected', 'archived')",
            name="ck_organizational_relationship_activation",
        ),
        CheckConstraint(
            "operational_authority IN ('contextual_understanding_only', 'authorized_existing_configuration')",
            name="ck_organizational_relationship_authority",
        ),
        UniqueConstraint(
            "tenant_id",
            "source_entity_id",
            "target_entity_id",
            "relationship_type",
            "direction",
            "inference_revision",
            name="uq_organizational_relationship_revision",
        ),
        Index("ix_organizational_relationships_tenant_type", "tenant_id", "relationship_type"),
        Index("ix_organizational_relationships_tenant_current", "tenant_id", "currentness"),
    )

    tenant = relationship("Tenant")
    session = relationship("OnboardingSession")
    created_by = relationship("User")
    supersedes = relationship("OrganizationalRelationship", remote_side="OrganizationalRelationship.id")


class ConfigurationProposal(Base):
    __tablename__ = "configuration_proposals"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    base_context_version = Column(Integer, nullable=False)
    proposal_version = Column(Integer, nullable=False)
    generation_fingerprint = Column(String(64), nullable=False)
    status = Column(String(30), nullable=False, default="draft")
    entities_json = Column(JSON, nullable=False, default=dict)
    dependencies_json = Column(JSON, nullable=False, default=list)
    provenance_json = Column(JSON, nullable=False, default=dict)
    sufficiency_json = Column(JSON, nullable=False, default=dict)
    diagnostics_json = Column(JSON, nullable=False, default=dict)
    provider = Column(String(40), nullable=True)
    model = Column(String(100), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    supersedes_proposal_id = Column(String(36), ForeignKey("configuration_proposals.id"), nullable=True)
    stale_at = Column(DateTime(timezone=True), nullable=True)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("session_id", "proposal_version", name="uq_configuration_proposal_session_version"),
        CheckConstraint(
            "status IN ('draft', 'stale', 'superseded', 'archived')",
            name="ck_configuration_proposal_status",
        ),
        Index("ix_configuration_proposals_tenant_session", "tenant_id", "session_id"),
        Index("ix_configuration_proposals_status", "tenant_id", "status"),
    )


class OnboardingDocument(Base):
    __tablename__ = "onboarding_documents"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    file_id = Column(Integer, ForeignKey("uploaded_files.id"), nullable=False)
    reference_id = Column(Integer, ForeignKey("reference_documents.id"), nullable=True)
    reference_version = Column(Integer, nullable=True)
    filename = Column(String(255), nullable=False)
    modality = Column(String(20), nullable=False)
    content_hash = Column(String(64), nullable=False)
    upload_actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    upload_timestamp = Column(DateTime(timezone=True), nullable=False)
    extraction_status = Column(String(30), nullable=False, default="pending")
    extraction_json = Column(JSON, nullable=False, default=dict)
    approval_status = Column(String(30), nullable=False, default="unapproved")
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("session_id", "file_id", name="uq_onboarding_document_session_file"),
        CheckConstraint(
            "extraction_status IN ('pending', 'extracting', 'extracted', 'partial', 'failed', 'not_applicable', 'skipped')",
            name="ck_onboarding_document_extraction_status",
        ),
        CheckConstraint(
            "approval_status IN ('unapproved', 'pending', 'approved', 'rejected', 'revoked', 'superseded')",
            name="ck_onboarding_document_approval_status",
        ),
        Index("ix_onboarding_documents_tenant_session", "tenant_id", "session_id"),
    )


class OnboardingExtractedClaim(Base):
    __tablename__ = "onboarding_extracted_claims"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    document_id = Column(String(36), ForeignKey("onboarding_documents.id"), nullable=False)
    claim_identity = Column(String(36), nullable=False)
    claim_content = Column(Text, nullable=False)
    source_file_id = Column(Integer, ForeignKey("uploaded_files.id"), nullable=False)
    source_reference_id = Column(Integer, ForeignKey("reference_documents.id"), nullable=True)
    source_version = Column(Integer, nullable=True)
    exact_excerpt = Column(Text, nullable=False)
    content_hash = Column(String(64), nullable=False)
    origin = Column(String(20), nullable=False, default="document")
    verification_state = Column(String(20), nullable=False, default="unverified")
    authority_state = Column(String(20), nullable=False, default="non_authoritative")
    extraction_actor = Column(String(80), nullable=False)
    extracted_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    supersedes_claim_id = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "verification_state IN ('unverified', 'confirmed', 'disputed')",
            name="ck_onboarding_extracted_claim_verification",
        ),
        CheckConstraint(
            "authority_state IN ('non_authoritative', 'approved', 'revoked')",
            name="ck_onboarding_extracted_claim_authority",
        ),
        Index("ix_onboarding_extracted_claims_tenant_session", "tenant_id", "session_id"),
    )


class OrganizationalGroundingOperation(Base):
    __tablename__ = "organizational_grounding_operations"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    proposal_id = Column(String(36), ForeignKey("configuration_proposals.id"), nullable=False)
    proposal_version = Column(Integer, nullable=False)
    context_version = Column(Integer, nullable=False)
    grounding_fingerprint = Column(String(64), nullable=False)
    status = Column(String(30), nullable=False, default="current")
    states_json = Column(JSON, nullable=False, default=list)
    conflicts_json = Column(JSON, nullable=False, default=list)
    unresolved_json = Column(JSON, nullable=False, default=list)
    instrumentation_json = Column(JSON, nullable=False, default=dict)
    source_snapshot_json = Column(JSON, nullable=False, default=dict)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    stale_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "proposal_id",
            "grounding_fingerprint",
            name="uq_grounding_proposal_fingerprint",
        ),
        CheckConstraint(
            "status IN ('current', 'stale', 'superseded')",
            name="ck_grounding_operation_status",
        ),
        Index("ix_grounding_operations_tenant_session", "tenant_id", "session_id"),
    )

class ProposalReviewDecision(Base):
    __tablename__ = "proposal_review_decisions"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    proposal_id = Column(String(36), ForeignKey("configuration_proposals.id"), nullable=False)
    proposal_version = Column(Integer, nullable=False)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(String(100), nullable=False)
    decision = Column(String(30), nullable=False)
    reviewer_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    comments = Column(Text, nullable=False, default="")
    previous_content_json = Column(JSON, nullable=False, default=dict)
    revised_content_json = Column(JSON, nullable=False, default=dict)
    grounding_snapshot_json = Column(JSON, nullable=False, default=dict)
    unresolved_dependencies_json = Column(JSON, nullable=False, default=list)
    content_fingerprint = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "decision IN ('pending', 'accepted', 'edited', 'rejected', 'requires_clarification', 'blocked', 'published', 'superseded')",
            name="ck_proposal_review_decision",
        ),
        Index("ix_proposal_review_tenant_proposal", "tenant_id", "proposal_id"),
        Index("ix_proposal_review_entity_version", "proposal_id", "proposal_version", "entity_type", "entity_id"),
    )


class ProposalRevision(Base):
    __tablename__ = "proposal_revisions"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    previous_proposal_id = Column(String(36), ForeignKey("configuration_proposals.id"), nullable=False)
    new_proposal_id = Column(String(36), ForeignKey("configuration_proposals.id"), nullable=False)
    previous_version = Column(Integer, nullable=False)
    new_version = Column(Integer, nullable=False)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(String(100), nullable=False)
    previous_content_json = Column(JSON, nullable=False, default=dict)
    revised_content_json = Column(JSON, nullable=False, default=dict)
    edit_fingerprint = Column(String(64), nullable=False)
    editor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    edit_comments = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        Index("ix_proposal_revisions_tenant_session", "tenant_id", "session_id"),
    )


class PublicationOperation(Base):
    __tablename__ = "publication_operations"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    session_id = Column(String(36), ForeignKey("onboarding_sessions.id"), nullable=False)
    proposal_id = Column(String(36), ForeignKey("configuration_proposals.id"), nullable=False)
    proposal_version = Column(Integer, nullable=False)
    idempotency_key = Column(String(200), nullable=False)
    idempotency_fingerprint = Column(String(64), nullable=False)
    selected_group_json = Column(JSON, nullable=False, default=list)
    grounding_snapshot_json = Column(JSON, nullable=False, default=dict)
    entity_mappings_json = Column(JSON, nullable=False, default=dict)
    exact_versions_json = Column(JSON, nullable=False, default=dict)
    status = Column(String(30), nullable=False, default="pending")
    failure_reasons_json = Column(JSON, nullable=False, default=list)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    started_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "idempotency_key",
            name="uq_publication_tenant_idempotency",
        ),
        CheckConstraint(
            "status IN ('pending', 'succeeded', 'failed')",
            name="ck_publication_operation_status",
        ),
        Index("ix_publication_operations_tenant_proposal", "tenant_id", "proposal_id"),
    )


class PublicationEntityMapping(Base):
    __tablename__ = "publication_entity_mappings"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    operation_id = Column(String(36), ForeignKey("publication_operations.id"), nullable=False)
    proposal_id = Column(String(36), ForeignKey("configuration_proposals.id"), nullable=False)
    proposal_entity_type = Column(String(40), nullable=False)
    proposal_entity_id = Column(String(100), nullable=False)
    target_entity_type = Column(String(40), nullable=False)
    target_entity_id = Column(String(36), nullable=False)
    target_version = Column(Integer, nullable=True)
    disposition = Column(String(30), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        Index("ix_publication_mappings_operation", "operation_id"),
        Index("ix_publication_mappings_tenant_entity", "tenant_id", "proposal_entity_id"),
    )


class ProfessionalRole(Base):
    __tablename__ = "professional_roles"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=True)
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=False, default="")
    responsibilities = Column(Text, nullable=False, default="")
    scope = Column(String(20), nullable=False)
    evaluator_type = Column(String(30), nullable=False, default="general")
    is_active = Column(Boolean, nullable=False, default=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint("scope IN ('global', 'tenant')", name="ck_professional_role_scope"),
        CheckConstraint(
            "(scope = 'global' AND tenant_id IS NULL) OR (scope = 'tenant' AND tenant_id IS NOT NULL)",
            name="ck_professional_role_scope_tenant",
        ),
        Index(
            "uq_professional_roles_global_name",
            "name",
            unique=True,
            sqlite_where=text("scope = 'global'"),
            postgresql_where=text("scope = 'global'"),
        ),
        Index(
            "uq_professional_roles_tenant_name",
            "tenant_id",
            "name",
            unique=True,
            sqlite_where=text("scope = 'tenant'"),
            postgresql_where=text("scope = 'tenant'"),
        ),
        Index("ix_professional_roles_tenant_active", "tenant_id", "is_active"),
    )

    tenant = relationship("Tenant")
    created_by = relationship("User")


class TenantProfessionalRoleConfig(Base):
    __tablename__ = "tenant_professional_role_configs"

    tenant_id = Column(Integer, ForeignKey("tenants.id"), primary_key=True)
    professional_role_id = Column(String(36), ForeignKey("professional_roles.id"), primary_key=True)
    responsibilities = Column(Text, nullable=False, default="")
    is_enabled = Column(Boolean, nullable=False, default=True)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    tenant = relationship("Tenant")
    professional_role = relationship("ProfessionalRole")
    updated_by = relationship("User")


class ProfessionalResponsibility(Base):
    __tablename__ = "professional_responsibilities"

    id = Column(String(36), primary_key=True)
    professional_role_id = Column(String(36), ForeignKey("professional_roles.id"), nullable=False)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=True)
    source_template_responsibility_id = Column(
        String(36),
        ForeignKey("professional_responsibilities.id"),
        nullable=True,
    )
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        Index("ix_professional_responsibilities_owner_role", "tenant_id", "professional_role_id"),
        Index(
            "uq_professional_responsibilities_tenant_template",
            "tenant_id",
            "source_template_responsibility_id",
            unique=True,
            sqlite_where=text("source_template_responsibility_id IS NOT NULL"),
            postgresql_where=text("source_template_responsibility_id IS NOT NULL"),
        ),
    )


class ProfessionalResponsibilityVersion(Base):
    __tablename__ = "professional_responsibility_versions"

    id = Column(Integer, primary_key=True)
    responsibility_id = Column(
        String(36),
        ForeignKey("professional_responsibilities.id"),
        nullable=False,
    )
    version = Column(Integer, nullable=False)
    title = Column(String(160), nullable=False)
    description = Column(Text, nullable=False, default="")
    classification = Column(String(80), nullable=False, default="general")
    priority = Column(Integer, nullable=False, default=50)
    requirement_level = Column(String(20), nullable=False, default="advisory")
    expected_outcomes = Column(JSON, nullable=False, default=list)
    applicable_conditions = Column(JSON, nullable=False, default=list)
    is_active = Column(Boolean, nullable=False, default=True)
    is_current = Column(Boolean, nullable=False, default=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "responsibility_id",
            "version",
            name="uq_professional_responsibility_version",
        ),
        CheckConstraint("priority >= 0 AND priority <= 100", name="ck_responsibility_priority"),
        CheckConstraint(
            "requirement_level IN ('mandatory', 'advisory')",
            name="ck_responsibility_requirement_level",
        ),
        Index(
            "uq_professional_responsibility_current_version",
            "responsibility_id",
            unique=True,
            sqlite_where=text("is_current = 1"),
            postgresql_where=text("is_current"),
        ),
    )


class ProfessionalResponsibilityReference(Base):
    __tablename__ = "professional_responsibility_references"

    version_id = Column(
        Integer,
        ForeignKey("professional_responsibility_versions.id"),
        primary_key=True,
    )
    tenant_id = Column(Integer, ForeignKey("tenants.id"), primary_key=True)
    reference_id = Column(Integer, primary_key=True)
    reference_version = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "reference_id"],
            ["reference_documents.tenant_id", "reference_documents.id"],
            name="fk_responsibility_reference_tenant_document",
        ),
    )


class ProfessionalRoleMigrationIssue(Base):
    __tablename__ = "professional_role_migration_issues"

    id = Column(Integer, primary_key=True)
    source_table = Column(String(80), nullable=False)
    source_id = Column(String(120), nullable=False)
    tenant_id = Column(Integer, nullable=True)
    legacy_value = Column(Text, nullable=False)
    reason = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class TaskDefinition(Base):
    __tablename__ = "task_definitions"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=True)
    scope = Column(String(20), nullable=False)
    source_template_id = Column(String(36), ForeignKey("task_definitions.id"), nullable=True)
    key = Column(String(100), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "(scope = 'global' AND tenant_id IS NULL) OR "
            "(scope = 'tenant' AND tenant_id IS NOT NULL)",
            name="ck_task_definition_scope_tenant",
        ),
        Index("ix_task_definitions_tenant_active", "tenant_id", "is_active"),
        Index(
            "uq_task_definitions_global_key",
            "key",
            unique=True,
            sqlite_where=text("scope = 'global'"),
            postgresql_where=text("scope = 'global'"),
        ),
        Index(
            "uq_task_definitions_tenant_key",
            "tenant_id",
            "key",
            unique=True,
            sqlite_where=text("scope = 'tenant'"),
            postgresql_where=text("scope = 'tenant'"),
        ),
    )


class TaskDefinitionVersion(Base):
    __tablename__ = "task_definition_versions"

    id = Column(Integer, primary_key=True)
    task_definition_id = Column(String(36), ForeignKey("task_definitions.id"), nullable=False)
    version = Column(Integer, nullable=False)
    name = Column(String(160), nullable=False)
    description = Column(Text, nullable=False, default="")
    input_schema_json = Column(JSON, nullable=False, default=list)
    review_work_types_json = Column(JSON, nullable=False, default=lambda: ["text"])
    prerequisites_json = Column(JSON, nullable=False, default=list)
    expected_deliverables_json = Column(JSON, nullable=False, default=list)
    completion_expectations_json = Column(JSON, nullable=False, default=list)
    is_published = Column(Boolean, nullable=False, default=False)
    is_current = Column(Boolean, nullable=False, default=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "task_definition_id",
            "version",
            name="uq_task_definition_version",
        ),
        Index(
            "uq_task_definition_current_version",
            "task_definition_id",
            unique=True,
            sqlite_where=text("is_current = 1"),
            postgresql_where=text("is_current"),
        ),
    )


class TaskVersionRole(Base):
    __tablename__ = "task_version_roles"

    task_version_id = Column(
        Integer,
        ForeignKey("task_definition_versions.id"),
        primary_key=True,
    )
    professional_role_id = Column(
        String(36),
        ForeignKey("professional_roles.id"),
        primary_key=True,
    )


class TaskVersionResponsibility(Base):
    __tablename__ = "task_version_responsibilities"

    id = Column(Integer, primary_key=True)
    task_version_id = Column(Integer, ForeignKey("task_definition_versions.id"), nullable=False)
    professional_role_id = Column(String(36), ForeignKey("professional_roles.id"), nullable=False)
    responsibility_version_id = Column(
        Integer,
        ForeignKey("professional_responsibility_versions.id"),
        nullable=True,
    )
    template_responsibility_version_id = Column(
        Integer,
        ForeignKey("professional_responsibility_versions.id"),
        nullable=True,
    )
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "responsibility_version_id IS NOT NULL OR "
            "template_responsibility_version_id IS NOT NULL",
            name="ck_task_version_responsibility_has_source",
        ),
        UniqueConstraint(
            "task_version_id",
            "professional_role_id",
            "responsibility_version_id",
            name="uq_task_version_responsibility",
        ),
    )


class TaskVersionReference(Base):
    __tablename__ = "task_version_references"

    task_version_id = Column(
        Integer,
        ForeignKey("task_definition_versions.id"),
        primary_key=True,
    )
    tenant_id = Column(Integer, ForeignKey("tenants.id"), primary_key=True)
    reference_id = Column(Integer, primary_key=True)
    reference_version = Column(Integer, nullable=False)
    is_required = Column(Boolean, nullable=False, default=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "reference_id"],
            ["reference_documents.tenant_id", "reference_documents.id"],
            name="fk_task_reference_tenant_document",
        ),
        CheckConstraint("reference_version >= 1", name="ck_task_reference_version"),
    )


class TaskVersionRubric(Base):
    __tablename__ = "task_version_rubrics"

    task_version_id = Column(
        Integer,
        ForeignKey("task_definition_versions.id"),
        primary_key=True,
    )
    professional_role_id = Column(
        String(36),
        ForeignKey("professional_roles.id"),
        primary_key=True,
    )
    work_type = Column(String(20), primary_key=True)
    selection_mode = Column(String(20), nullable=False, default="active")
    rubric_version_id = Column(Integer, ForeignKey("rubric_versions.id"), nullable=True)

    __table_args__ = (
        CheckConstraint("work_type IN ('text', 'image')", name="ck_task_rubric_work_type"),
        CheckConstraint(
            "(selection_mode = 'active' AND rubric_version_id IS NULL) OR "
            "(selection_mode = 'pinned' AND rubric_version_id IS NOT NULL)",
            name="ck_task_rubric_selection",
        ),
    )


class Submission(Base):
    __tablename__ = "submissions"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    title = Column(String(200), nullable=False)
    work_type = Column(String(30), nullable=False)
    status = Column(String(30), nullable=False, default="draft")
    content_text = Column(Text, nullable=True)
    file_id = Column(Integer, ForeignKey("uploaded_files.id"), nullable=True)
    task_definition_id = Column(String(36), ForeignKey("task_definitions.id"), nullable=True)
    task_version_id = Column(Integer, ForeignKey("task_definition_versions.id"), nullable=True)
    performing_role_id = Column(String(36), ForeignKey("professional_roles.id"), nullable=True)
    task_inputs_json = Column(JSON, nullable=True)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        Index("ix_submissions_tenant_created", "tenant_id", "created_at"),
        Index("ix_submissions_tenant_user_created", "tenant_id", "user_id", "created_at"),
    )

    tenant = relationship("Tenant", back_populates="submissions")
    user = relationship("User", back_populates="submissions")
    file = relationship("UploadedFile", back_populates="submissions")
    revisions = relationship("SubmissionRevision", back_populates="submission", cascade="all, delete-orphan")
    evaluation_events = relationship("EvaluationEvent", back_populates="submission")


class SubmissionRevision(Base):
    __tablename__ = "submission_revisions"

    id = Column(Integer, primary_key=True, index=True)
    submission_id = Column(Integer, ForeignKey("submissions.id"), nullable=False)
    revision_number = Column(Integer, nullable=False, default=1)
    status = Column(String(30), nullable=False, default="draft")
    content_text = Column(Text, nullable=True)
    file_id = Column(Integer, ForeignKey("uploaded_files.id"), nullable=True)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (Index("ix_submission_revisions_submission_created", "submission_id", "created_at"),)

    submission = relationship("Submission", back_populates="revisions")


class UploadedFile(Base):
    __tablename__ = "uploaded_files"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    original_name = Column(String(255), nullable=False)
    stored_name = Column(String(255), nullable=False)
    object_key = Column(String(255), nullable=False, unique=True)
    content_type = Column(String(120), nullable=False)
    checksum = Column(String(128), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    storage_backend = Column(String(30), nullable=False, default="local")
    is_valid = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (Index("ix_uploaded_files_tenant_user", "tenant_id", "user_id"),)

    tenant = relationship("Tenant", back_populates="files")
    user = relationship("User", back_populates="uploaded_files")
    submissions = relationship("Submission", back_populates="file")


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    jti = Column(String(64), nullable=False, index=True, unique=True)
    token_type = Column(String(20), default="access", nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    user = relationship("User", back_populates="sessions")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    tenant_id_snapshot = Column(Integer, nullable=True)
    actor_user_id_snapshot = Column(Integer, nullable=True)
    actor_role = Column(String(30), nullable=False, default=RoleName.USER.value)
    action = Column(String(120), nullable=False)
    resource_type = Column(String(80), nullable=False)
    resource_id = Column(String(120), nullable=True)
    outcome = Column(String(20), nullable=False, default="success")
    details_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (Index("ix_audit_logs_tenant_created", "tenant_id", "created_at"),)

    tenant = relationship("Tenant", back_populates="audit_logs")
    actor_user = relationship("User", back_populates="audit_logs")


class IntegrityRecoveryRun(Base):
    __tablename__ = "integrity_recovery_runs"

    id = Column(String(36), primary_key=True)
    verified_backup_sha256 = Column(String(64), nullable=False)
    source_fingerprint = Column(String(64), nullable=False)
    source_revision = Column(String(64), nullable=False)
    operator_identity = Column(String(255), nullable=False)
    before_violation_count = Column(Integer, nullable=False)
    after_violation_count = Column(Integer, nullable=False)
    started_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    completed_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint("before_violation_count > 0", name="ck_integrity_recovery_before_violations"),
        CheckConstraint("after_violation_count = 0", name="ck_integrity_recovery_after_violations"),
    )


class IntegrityRecoveryItem(Base):
    __tablename__ = "integrity_recovery_items"

    id = Column(Integer, primary_key=True)
    recovery_run_id = Column(
        String(36),
        ForeignKey("integrity_recovery_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_table = Column(String(80), nullable=False)
    source_row_id = Column(Integer, nullable=False)
    operation = Column(String(40), nullable=False)
    original_row_sha256 = Column(String(64), nullable=False)
    original_values_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "source_table IN ('audit_logs', 'rubric_versions')",
            name="ck_integrity_recovery_item_source_table",
        ),
        CheckConstraint(
            "operation IN ('snapshot_missing_foreign_keys', 'archive_orphaned_rubric')",
            name="ck_integrity_recovery_item_operation",
        ),
        UniqueConstraint(
            "recovery_run_id",
            "source_table",
            "source_row_id",
            name="uq_integrity_recovery_item_source",
        ),
    )


class ArchivedOrphanedRubricVersion(Base):
    __tablename__ = "archived_orphaned_rubric_versions"

    id = Column(Integer, primary_key=True)
    original_tenant_id = Column(Integer, nullable=False)
    version = Column(String(50), nullable=False)
    work_type = Column(String(20), nullable=False)
    subrole = Column(String(40), nullable=False)
    evaluation_type = Column(String(30), nullable=False)
    passing_threshold = Column(Integer, nullable=False)
    mandatory_gates = Column(JSON, nullable=False)
    original_is_active = Column(Boolean, nullable=False)
    original_created_by_user_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)
    recovery_run_id = Column(
        String(36),
        ForeignKey("integrity_recovery_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )
    original_row_sha256 = Column(String(64), nullable=False)
    archived_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    archive_reason = Column(Text, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "original_tenant_id",
            "version",
            "work_type",
            "subrole",
            "evaluation_type",
            name="uq_archived_orphaned_rubric_identity",
        ),
        Index("ix_archived_orphaned_rubric_recovery", "recovery_run_id"),
    )

    criteria = relationship(
        "ArchivedOrphanedRubricCriterion",
        back_populates="rubric_version",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ArchivedOrphanedRubricCriterion(Base):
    __tablename__ = "archived_orphaned_rubric_criteria"

    id = Column(Integer, primary_key=True)
    rubric_version_id = Column(
        Integer,
        ForeignKey("archived_orphaned_rubric_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    criterion_key = Column(String(64), nullable=False)
    name = Column(String(100), nullable=False)
    guidance = Column(String(500), nullable=False)
    weight = Column(Integer, nullable=False)
    scoring_anchors = Column(JSON, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "rubric_version_id",
            "criterion_key",
            name="uq_archived_orphaned_rubric_criterion_key",
        ),
        Index("ix_archived_orphaned_criteria_version", "rubric_version_id"),
    )

    rubric_version = relationship(
        "ArchivedOrphanedRubricVersion",
        back_populates="criteria",
    )


class RubricVersion(Base):
    __tablename__ = "rubric_versions"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    version = Column(String(50), nullable=False)
    work_type = Column(String(20), nullable=False, default="text")
    subrole = Column(String(40), nullable=False, default="all")
    evaluation_type = Column(String(30), nullable=False, default="general")
    passing_threshold = Column(Integer, nullable=False, default=80)
    mandatory_gates = Column(JSON, nullable=False, default=dict)
    is_active = Column(Boolean, nullable=False, default=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "version",
            "work_type",
            "subrole",
            "evaluation_type",
            name="uq_rubric_tenant_version_type_subrole_kind",
        ),
        Index(
            "uq_rubric_active_tenant_type_subrole",
            "tenant_id",
            "work_type",
            "subrole",
            "evaluation_type",
            unique=True,
            sqlite_where=is_active.is_(True),
            postgresql_where=is_active.is_(True),
        ),
    )

    tenant = relationship("Tenant", back_populates="rubric_versions")
    criteria = relationship("RubricCriterion", back_populates="rubric_version", cascade="all, delete-orphan")


class RubricCriterion(Base):
    __tablename__ = "rubric_criteria"

    id = Column(Integer, primary_key=True, index=True)
    rubric_version_id = Column(Integer, ForeignKey("rubric_versions.id"), nullable=False)
    criterion_key = Column(String(64), nullable=False)
    name = Column(String(100), nullable=False)
    guidance = Column(String(500), nullable=False)
    weight = Column(Integer, nullable=False, default=0)
    scoring_anchors = Column(JSON, nullable=False, default=dict)

    __table_args__ = (
        UniqueConstraint("rubric_version_id", "criterion_key", name="uq_rubric_criterion_key"),
    )

    rubric_version = relationship("RubricVersion", back_populates="criteria")


class ReferenceDocument(Base):
    __tablename__ = "reference_documents"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    department_id = Column(Integer, nullable=True)
    permission_revision = Column(Integer, nullable=False, default=1)
    slug = Column(String(100), nullable=False)
    title = Column(String(200), nullable=False)
    markdown_content = Column(Text, nullable=False)
    subrole = Column(String(40), nullable=False, default="copywriter")
    category = Column(String(40), nullable=False, default="brand_guidelines")
    brand = Column(String(120), nullable=True)
    task_type = Column(String(40), nullable=True)
    approval_status = Column(String(20), nullable=False, default="pending")
    version = Column(Integer, nullable=False, default=1)
    version_history_json = Column(JSON, nullable=False, default=list)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_reference_tenant_slug"),
        UniqueConstraint("tenant_id", "id", name="uq_reference_documents_tenant_id"),
    )

    tenant = relationship("Tenant", back_populates="reference_documents")
    product_associations = relationship(
        "ReferenceProduct",
        back_populates="reference",
        cascade="all, delete-orphan",
        overlaps="reference_associations,product",
    )
    chunks = relationship(
        "ReferenceChunk",
        back_populates="reference",
        cascade="all, delete-orphan",
        order_by="ReferenceChunk.chunk_index",
    )

    @property
    def product_ids(self) -> list[int]:
        return sorted(association.product_id for association in self.product_associations)


class ReferenceProduct(Base):
    __tablename__ = "reference_products"

    tenant_id = Column(Integer, primary_key=True)
    reference_id = Column(Integer, primary_key=True)
    product_id = Column(Integer, primary_key=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "reference_id"],
            ["reference_documents.tenant_id", "reference_documents.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            ondelete="CASCADE",
        ),
        Index("ix_reference_products_tenant_product", "tenant_id", "product_id"),
    )

    reference = relationship(
        "ReferenceDocument",
        back_populates="product_associations",
        overlaps="reference_associations,product",
    )
    product = relationship(
        "Product",
        back_populates="reference_associations",
        overlaps="product_associations,reference",
    )


class ReferenceChunk(Base):
    __tablename__ = "reference_chunks"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    reference_id = Column(Integer, ForeignKey("reference_documents.id", ondelete="CASCADE"), nullable=False)
    document_version = Column(Integer, nullable=False)
    chunk_index = Column(Integer, nullable=False)
    chunk_text = Column(Text, nullable=False)
    content_sha256 = Column(String(64), nullable=False)
    embedding_model = Column(String(120), nullable=True)
    embedding_version = Column(String(80), nullable=True)
    embedding_dimensions = Column(Integer, nullable=True)
    embedding_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "reference_id",
            "document_version",
            "chunk_index",
            name="uq_reference_chunk_version_index",
        ),
        Index(
            "ix_reference_chunks_tenant_reference_version",
            "tenant_id",
            "reference_id",
            "document_version",
        ),
        Index(
            "ix_reference_chunks_model_dimensions",
            "embedding_model",
            "embedding_version",
            "embedding_dimensions",
        ),
    )

    tenant = relationship("Tenant")
    reference = relationship("ReferenceDocument", back_populates="chunks")


class CopywritingPilotConfig(Base):
    __tablename__ = "copywriting_pilot_configs"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False, unique=True)
    employee_name = Column(String(120), nullable=False, default="Karthika")
    employee_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    subrole = Column(String(40), nullable=False, default="copywriter")
    assigned_manager_subrole = Column(String(40), nullable=False, default="copywriter")
    brand = Column(String(120), nullable=True)
    initial_task_type = Column(String(40), nullable=False, default="meta_ad")
    sample_size = Column(Integer, nullable=False, default=10)
    reviewer_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)


class EvaluationEvent(Base):
    __tablename__ = "evaluation_events"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    submission_id = Column(Integer, ForeignKey("submissions.id"), nullable=False)
    revision_id = Column(Integer, ForeignKey("submission_revisions.id"), nullable=True)
    rubric_version_id = Column(Integer, ForeignKey("rubric_versions.id"), nullable=False)
    subrole = Column(String(40), nullable=False, default="all")
    professional_role_name = Column(String(120), nullable=True)
    professional_role_responsibilities = Column(Text, nullable=True)
    responsibility_snapshot = Column(JSON, nullable=True)
    task_snapshot = Column(JSON, nullable=True)
    task_input_snapshot = Column(JSON, nullable=True)
    reference_snapshot = Column(JSON, nullable=True)
    evaluation_context_snapshot = Column(JSON, nullable=True)
    sufficiency_snapshot = Column(JSON, nullable=True)
    instrumentation_snapshot = Column(JSON, nullable=True)
    content_sha256 = Column(String(64), nullable=False)
    provider = Column(String(40), nullable=False)
    model = Column(String(100), nullable=False)
    result_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        Index("ix_evaluation_events_tenant_created", "tenant_id", "created_at"),
        Index("ix_evaluation_events_tenant_submission_created", "tenant_id", "submission_id", "created_at"),
    )

    tenant = relationship("Tenant")
    user = relationship("User")
    submission = relationship("Submission", back_populates="evaluation_events")
    revision = relationship("SubmissionRevision")
    rubric_version = relationship("RubricVersion")


class EvaluationManagerReview(Base):
    __tablename__ = "evaluation_manager_reviews"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    evaluation_event_id = Column(Integer, ForeignKey("evaluation_events.id"), nullable=False)
    reviewer_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    review_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    __table_args__ = (
        Index("ix_manager_reviews_tenant_evaluation_created", "tenant_id", "evaluation_event_id", "created_at"),
    )


class BehavioralMemory(Base):
    __tablename__ = "behavioral_memories"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    subrole = Column(String(40), nullable=False, default="all")
    evaluation_count = Column(Integer, nullable=False, default=0)
    patterns_json = Column(JSON, nullable=False, default=list)
    issue_counts_json = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "user_id",
            "subrole",
            name="uq_behavioral_memory_tenant_user_subrole",
        ),
    )

    tenant = relationship("Tenant")
    user = relationship("User", back_populates="behavioral_memory")


@event.listens_for(EvaluationEvent, "before_update")
def prevent_evaluation_event_update(_mapper, _connection, _target) -> None:
    raise ValueError("Evaluation events are immutable")


@event.listens_for(EvaluationEvent, "before_delete")
def prevent_evaluation_event_delete(_mapper, _connection, _target) -> None:
    raise ValueError("Evaluation events are immutable")


@event.listens_for(EvaluationManagerReview, "before_update")
def prevent_manager_review_update(_mapper, _connection, _target) -> None:
    raise ValueError("Manager reviews are immutable")


@event.listens_for(EvaluationManagerReview, "before_delete")
def prevent_manager_review_delete(_mapper, _connection, _target) -> None:
    raise ValueError("Manager reviews are immutable")
