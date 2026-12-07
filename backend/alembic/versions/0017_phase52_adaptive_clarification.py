"""Add tenant-scoped adaptive clarification contracts."""

import sqlalchemy as sa
from alembic import op


revision = "0017_phase52_adaptive_clarification"
down_revision = "0016_phase51_registration_onboarding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "clarification_requirements",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("context_version", sa.Integer(), nullable=False),
        sa.Column("stable_identifier", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("affected_work", sa.String(500), nullable=False, server_default=""),
        sa.Column("expected_type", sa.String(40), nullable=False),
        sa.Column("classification", sa.String(20), nullable=False, server_default="advisory"),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("missing_information", sa.JSON(), nullable=False),
        sa.Column("conflicting_claim_ids", sa.JSON(), nullable=False),
        sa.Column("resolution_state", sa.String(30), nullable=False, server_default="open"),
        sa.Column("superseded_by_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["superseded_by_id"], ["clarification_requirements.id"]),
        sa.UniqueConstraint(
            "session_id",
            "stable_identifier",
            "context_version",
            name="uq_clarification_requirement_session_key_version",
        ),
        sa.CheckConstraint("classification IN ('blocking', 'advisory')", name="ck_clarification_classification"),
        sa.CheckConstraint(
            "resolution_state IN ('open', 'answered', 'deferred', 'not_applicable', 'resolved', 'disputed', 'superseded')",
            name="ck_clarification_resolution_state",
        ),
    )
    op.create_index(
        "ix_clarification_requirements_tenant_session",
        "clarification_requirements",
        ["tenant_id", "session_id"],
    )
    op.create_index(
        "ix_clarification_requirements_state",
        "clarification_requirements",
        ["tenant_id", "resolution_state"],
    )

    op.create_table(
        "clarification_questions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column(
            "requirement_id",
            sa.String(36),
            sa.ForeignKey("clarification_requirements.id"),
            nullable=False,
        ),
        sa.Column("context_version", sa.Integer(), nullable=False),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("affected_work", sa.String(500), nullable=False, server_default=""),
        sa.Column("classification", sa.String(20), nullable=False, server_default="advisory"),
        sa.Column("response_type", sa.String(30), nullable=False),
        sa.Column("response_options", sa.JSON(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("provenance_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="open"),
        sa.Column("superseded_by_id", sa.String(36), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["superseded_by_id"], ["clarification_questions.id"]),
        sa.CheckConstraint(
            "classification IN ('blocking', 'advisory')",
            name="ck_clarification_question_classification",
        ),
        sa.CheckConstraint(
            "response_type IN ('short_text', 'long_text', 'boolean', 'number', 'date', 'single_select', 'multiple_select', 'authorized_entity')",
            name="ck_clarification_response_type",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'answered', 'deferred', 'not_applicable', 'disputed', 'resolved', 'superseded')",
            name="ck_clarification_question_status",
        ),
    )
    op.create_index(
        "ix_clarification_questions_tenant_session",
        "clarification_questions",
        ["tenant_id", "session_id"],
    )
    op.create_index(
        "ix_clarification_questions_status",
        "clarification_questions",
        ["tenant_id", "status"],
    )

    op.create_table(
        "clarification_answer_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column(
            "question_id",
            sa.String(36),
            sa.ForeignKey("clarification_questions.id"),
            nullable=False,
        ),
        sa.Column(
            "requirement_id",
            sa.String(36),
            sa.ForeignKey("clarification_requirements.id"),
            nullable=False,
        ),
        sa.Column("context_version", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("response_value", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("justification", sa.Text(), nullable=True),
        sa.Column("claim_id", sa.String(36), sa.ForeignKey("onboarding_claims.id"), nullable=True),
        sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "question_id",
            "revision",
            name="uq_clarification_answer_question_revision",
        ),
    )
    op.create_index(
        "ix_clarification_answer_tenant_session",
        "clarification_answer_revisions",
        ["tenant_id", "session_id"],
    )

    op.create_table(
        "clarification_rounds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("context_version", sa.Integer(), nullable=False),
        sa.Column("context_fingerprint", sa.String(64), nullable=False),
        sa.Column("requirement_fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="running"),
        sa.Column("termination_reason", sa.String(100), nullable=True),
        sa.Column("provider_available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("provider_call_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("stage_duration_ms", sa.JSON(), nullable=False),
        sa.Column("generated_question_ids", sa.JSON(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("session_id", "round_number", name="uq_clarification_round_session_number"),
        sa.CheckConstraint(
            "status IN ('running', 'completed', 'failed', 'terminated')",
            name="ck_clarification_round_status",
        ),
    )
    op.create_index(
        "ix_clarification_rounds_tenant_session",
        "clarification_rounds",
        ["tenant_id", "session_id"],
    )

    op.create_table(
        "clarification_sufficiency",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("context_version", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(40), nullable=False),
        sa.Column("issues_json", sa.JSON(), nullable=False),
        sa.Column("termination_reason", sa.String(100), nullable=True),
        sa.Column("context_fingerprint", sa.String(64), nullable=False),
        sa.Column("requirement_fingerprint", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "session_id",
            "context_version",
            name="uq_clarification_sufficiency_session_version",
        ),
        sa.CheckConstraint(
            "state IN ('sufficient', 'missing_baseline_context', 'missing_operational_information', 'missing_authoritative_knowledge', 'ambiguous', 'conflicting', 'unresolved', 'deferred')",
            name="ck_clarification_sufficiency_state",
        ),
    )
    op.create_index(
        "ix_clarification_sufficiency_tenant_session",
        "clarification_sufficiency",
        ["tenant_id", "session_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_clarification_sufficiency_tenant_session", table_name="clarification_sufficiency")
    op.drop_table("clarification_sufficiency")
    op.drop_index("ix_clarification_rounds_tenant_session", table_name="clarification_rounds")
    op.drop_table("clarification_rounds")
    op.drop_index("ix_clarification_answer_tenant_session", table_name="clarification_answer_revisions")
    op.drop_table("clarification_answer_revisions")
    op.drop_index("ix_clarification_questions_status", table_name="clarification_questions")
    op.drop_index("ix_clarification_questions_tenant_session", table_name="clarification_questions")
    op.drop_table("clarification_questions")
    op.drop_index("ix_clarification_requirements_state", table_name="clarification_requirements")
    op.drop_index("ix_clarification_requirements_tenant_session", table_name="clarification_requirements")
    op.drop_table("clarification_requirements")
