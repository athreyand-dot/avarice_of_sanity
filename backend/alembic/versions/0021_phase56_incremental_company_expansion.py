"""Add Phase 5.6 incremental company expansion history and impact records."""

import sqlalchemy as sa
from alembic import op


revision = "0021_phase56_incremental_company_expansion"
down_revision = "0020_phase55_administrator_review_publication"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "expansion_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("onboarding_session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("organizational_context_version", sa.Integer(), nullable=False),
        sa.Column("expansion_objective", sa.Text(), nullable=False, server_default=""),
        sa.Column("requested_change", sa.Text(), nullable=False),
        sa.Column("affected_areas_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("supporting_documents_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(30), nullable=False, server_default="draft"),
        sa.Column("inventory_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("impact_analysis_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("history_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("proposal_id", sa.String(36), sa.ForeignKey("configuration_proposals.id"), nullable=True),
        sa.Column("initiating_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('draft', 'clarifying', 'review', 'published', 'blocked', 'archived')",
            name="ck_expansion_session_status",
        ),
    )
    op.create_index("ix_expansion_sessions_tenant_status", "expansion_sessions", ["tenant_id", "status"])
    op.create_index("ix_expansion_sessions_tenant_updated", "expansion_sessions", ["tenant_id", "updated_at"])


def downgrade() -> None:
    op.drop_index("ix_expansion_sessions_tenant_updated", table_name="expansion_sessions")
    op.drop_index("ix_expansion_sessions_tenant_status", table_name="expansion_sessions")
    op.drop_table("expansion_sessions")
