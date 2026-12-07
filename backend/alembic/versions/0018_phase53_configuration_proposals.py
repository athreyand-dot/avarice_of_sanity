"""Add DRAFT configuration proposal persistence."""

import sqlalchemy as sa
from alembic import op


revision = "0018_phase53_configuration_proposals"
down_revision = "0017_phase52_adaptive_clarification"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "configuration_proposals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("base_context_version", sa.Integer(), nullable=False),
        sa.Column("proposal_version", sa.Integer(), nullable=False),
        sa.Column("generation_fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="draft"),
        sa.Column("entities_json", sa.JSON(), nullable=False),
        sa.Column("dependencies_json", sa.JSON(), nullable=False),
        sa.Column("provenance_json", sa.JSON(), nullable=False),
        sa.Column("sufficiency_json", sa.JSON(), nullable=False),
        sa.Column("diagnostics_json", sa.JSON(), nullable=False),
        sa.Column("provider", sa.String(40), nullable=True),
        sa.Column("model", sa.String(100), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "supersedes_proposal_id",
            sa.String(36),
            sa.ForeignKey("configuration_proposals.id"),
            nullable=True,
        ),
        sa.Column("stale_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "session_id",
            "proposal_version",
            name="uq_configuration_proposal_session_version",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'stale', 'superseded', 'archived')",
            name="ck_configuration_proposal_status",
        ),
    )
    op.create_index(
        "ix_configuration_proposals_tenant_session",
        "configuration_proposals",
        ["tenant_id", "session_id"],
    )
    op.create_index(
        "ix_configuration_proposals_status",
        "configuration_proposals",
        ["tenant_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_configuration_proposals_status", table_name="configuration_proposals")
    op.drop_index("ix_configuration_proposals_tenant_session", table_name="configuration_proposals")
    op.drop_table("configuration_proposals")
