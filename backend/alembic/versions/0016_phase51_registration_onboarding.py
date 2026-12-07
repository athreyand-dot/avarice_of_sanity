"""Add secure registration, invitations and resumable onboarding context."""

import sqlalchemy as sa
from alembic import op


revision = "0016_phase51_registration_onboarding"
down_revision = "0015_phase4_evaluation_context"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tenant_invitations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=30), nullable=False, server_default="user"),
        sa.Column("subroles", sa.JSON(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("redeemed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("redeemed_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('user', 'admin')", name="ck_tenant_invitation_role"),
    )
    op.create_index("ix_tenant_invitations_tenant_email", "tenant_invitations", ["tenant_id", "email"])
    op.create_index("ix_tenant_invitations_expiry", "tenant_invitations", ["expires_at"])
    op.create_index(
        "ix_tenant_invitations_active",
        "tenant_invitations",
        ["tenant_id", "revoked_at", "redeemed_at"],
    )

    op.create_table(
        "onboarding_sessions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("scope", sa.String(length=30), nullable=False, server_default="initial_company"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="draft"),
        sa.Column("context_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("context_json", sa.JSON(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.CheckConstraint(
            "scope IN ('initial_company', 'department', 'professional_role', 'task')",
            name="ck_onboarding_scope",
        ),
        sa.CheckConstraint("status IN ('draft', 'archived')", name="ck_onboarding_status"),
    )
    op.create_index("ix_onboarding_sessions_tenant_status", "onboarding_sessions", ["tenant_id", "status"])
    op.create_index("ix_onboarding_sessions_tenant_updated", "onboarding_sessions", ["tenant_id", "updated_at"])

    op.create_table(
        "onboarding_context_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.String(length=36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("context_json", sa.JSON(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("change_summary", sa.String(length=500), nullable=False, server_default=""),
        sa.UniqueConstraint("session_id", "version", name="uq_onboarding_context_session_version"),
    )
    op.create_index(
        "ix_onboarding_context_versions_tenant_session",
        "onboarding_context_versions",
        ["tenant_id", "session_id"],
    )

    op.create_table(
        "onboarding_claims",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("claim_identity", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("claim_content", sa.Text(), nullable=False),
        sa.Column("origin", sa.String(length=20), nullable=False),
        sa.Column("verification_state", sa.String(length=20), nullable=False, server_default="unverified"),
        sa.Column("authority_state", sa.String(length=20), nullable=False, server_default="non_authoritative"),
        sa.Column("source_identifier", sa.String(length=255), nullable=True),
        sa.Column("source_version", sa.Integer(), nullable=True),
        sa.Column("source_excerpt", sa.Text(), nullable=True),
        sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("supersedes_claim_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["supersedes_claim_id"],
            ["onboarding_claims.id"],
            name="fk_onboarding_claim_supersedes",
        ),
        sa.CheckConstraint("origin IN ('user', 'document', 'ai')", name="ck_onboarding_claim_origin"),
        sa.CheckConstraint(
            "verification_state IN ('unverified', 'confirmed', 'disputed')",
            name="ck_onboarding_claim_verification",
        ),
        sa.CheckConstraint(
            "authority_state IN ('non_authoritative', 'approved', 'revoked')",
            name="ck_onboarding_claim_authority",
        ),
    )
    op.create_index("ix_onboarding_claims_tenant_session", "onboarding_claims", ["tenant_id", "session_id"])
    op.create_index("ix_onboarding_claims_identity", "onboarding_claims", ["claim_identity"])


def downgrade() -> None:
    op.drop_index("ix_onboarding_claims_identity", table_name="onboarding_claims")
    op.drop_index("ix_onboarding_claims_tenant_session", table_name="onboarding_claims")
    op.drop_table("onboarding_claims")
    op.drop_index("ix_onboarding_context_versions_tenant_session", table_name="onboarding_context_versions")
    op.drop_table("onboarding_context_versions")
    op.drop_index("ix_onboarding_sessions_tenant_updated", table_name="onboarding_sessions")
    op.drop_index("ix_onboarding_sessions_tenant_status", table_name="onboarding_sessions")
    op.drop_table("onboarding_sessions")
    op.drop_index("ix_tenant_invitations_active", table_name="tenant_invitations")
    op.drop_index("ix_tenant_invitations_expiry", table_name="tenant_invitations")
    op.drop_index("ix_tenant_invitations_tenant_email", table_name="tenant_invitations")
    op.drop_table("tenant_invitations")
