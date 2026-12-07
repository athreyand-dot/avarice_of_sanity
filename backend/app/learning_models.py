"""Persistence for explicit feedback and controlled, tenant-scoped learning."""

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, JSON, String, UniqueConstraint, event

from app.database import Base
from app.models import utc_now


class LearningPolicy(Base):
    __tablename__ = "learning_policies"

    tenant_id = Column(Integer, ForeignKey("tenants.id"), primary_key=True)
    revision = Column(Integer, nullable=False)
    enabled = Column(Boolean, nullable=False, default=False)
    notice_version = Column(String(40), nullable=False)
    retention_days = Column(Integer, nullable=False)
    minimum_cases = Column(Integer, nullable=False)
    minimum_holdout = Column(Integer, nullable=False)


class FeedbackEvent(Base):
    __tablename__ = "feedback_events"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    submission_id = Column(Integer, ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False)
    revision_id = Column(Integer, ForeignKey("submission_revisions.id", ondelete="CASCADE"), nullable=True)
    evaluation_id = Column(Integer, ForeignKey("evaluation_events.id"), nullable=True)
    manager_review_id = Column(Integer, ForeignKey("evaluation_manager_reviews.id"), nullable=True)
    kind = Column(String(32), nullable=False)
    scope_key = Column(String(64), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    provenance = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_feedback_tenant_id"),
        UniqueConstraint("tenant_id", "fingerprint", name="uq_feedback_fingerprint"),
        Index("ix_feedback_tenant_scope_created", "tenant_id", "scope_key", "created_at", "id"),
    )


class FeedbackValidation(Base):
    __tablename__ = "feedback_validations"

    tenant_id = Column(Integer, primary_key=True)
    feedback_id = Column(String(36), primary_key=True)
    validator_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    state = Column(String(24), nullable=False)
    reason = Column(String(64), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "feedback_id"], ["feedback_events.tenant_id", "feedback_events.id"], ondelete="CASCADE"),
    )


class LearningCandidate(Base):
    __tablename__ = "learning_candidates"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    creator_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    scope_key = Column(String(64), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    target = Column(JSON, nullable=False)
    state = Column(String(24), nullable=False)
    reason = Column(String(80), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    expires_at = Column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_learning_candidate_tenant_id"),
        UniqueConstraint("tenant_id", "fingerprint", name="uq_learning_candidate_fingerprint"),
        Index("ix_learning_candidate_tenant_scope", "tenant_id", "scope_key", "created_at"),
    )


class LearningCandidateSource(Base):
    __tablename__ = "learning_candidate_sources"

    tenant_id = Column(Integer, primary_key=True)
    candidate_id = Column(String(36), primary_key=True)
    feedback_id = Column(String(36), primary_key=True)

    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "candidate_id"], ["learning_candidates.tenant_id", "learning_candidates.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["tenant_id", "feedback_id"], ["feedback_events.tenant_id", "feedback_events.id"], ondelete="CASCADE"),
        Index("ix_learning_source_tenant_feedback", "tenant_id", "feedback_id"),
    )


class LearningShadowRun(Base):
    __tablename__ = "learning_shadow_runs"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, nullable=False)
    candidate_id = Column(String(36), nullable=False)
    operator_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    baseline = Column(String(40), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    metrics = Column(JSON, nullable=False)
    passed = Column(Boolean, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "candidate_id"], ["learning_candidates.tenant_id", "learning_candidates.id"], ondelete="CASCADE"),
        UniqueConstraint("tenant_id", "id", name="uq_learning_shadow_tenant_id"),
        UniqueConstraint("tenant_id", "fingerprint", name="uq_learning_shadow_fingerprint"),
    )


class LearningShadowSource(Base):
    __tablename__ = "learning_shadow_sources"

    tenant_id = Column(Integer, primary_key=True)
    run_id = Column(String(36), primary_key=True)
    feedback_id = Column(String(36), primary_key=True)

    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "run_id"], ["learning_shadow_runs.tenant_id", "learning_shadow_runs.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["tenant_id", "feedback_id"], ["feedback_events.tenant_id", "feedback_events.id"], ondelete="CASCADE"),
        Index("ix_learning_shadow_source_feedback", "tenant_id", "feedback_id"),
    )


class LearningVersion(Base):
    __tablename__ = "learning_versions"

    id = Column(String(36), primary_key=True)
    tenant_id = Column(Integer, nullable=False)
    candidate_id = Column(String(36), nullable=False)
    run_id = Column(String(36), nullable=False)
    approver_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    scope_key = Column(String(64), nullable=False)
    state = Column(String(24), nullable=False)
    revision = Column(Integer, nullable=False)
    checksum = Column(String(64), nullable=False)
    rollout_percent = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "candidate_id"], ["learning_candidates.tenant_id", "learning_candidates.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["tenant_id", "run_id"], ["learning_shadow_runs.tenant_id", "learning_shadow_runs.id"], ondelete="CASCADE"),
        UniqueConstraint("tenant_id", "run_id", name="uq_learning_version_run"),
        Index("ix_learning_version_tenant_scope", "tenant_id", "scope_key", "state"),
        Index("uq_learning_active_scope", "tenant_id", "scope_key", unique=True,
              sqlite_where=state == "active", postgresql_where=state == "active"),
    )


@event.listens_for(FeedbackEvent, "before_update")
def prevent_feedback_mutation(_mapper, _connection, _target):
    raise ValueError("Feedback events are immutable. Delete the event and submit a correction.")
