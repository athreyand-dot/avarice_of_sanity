"""Add administrator review and transactional publication persistence."""

import sqlalchemy as sa
from alembic import op


revision = "0020_phase55_administrator_review_publication"
down_revision = "0019_phase54_organizational_knowledge_grounding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "proposal_review_decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("proposal_id", sa.String(36), sa.ForeignKey("configuration_proposals.id"), nullable=False),
        sa.Column("proposal_version", sa.Integer(), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.String(100), nullable=False),
        sa.Column("decision", sa.String(30), nullable=False),
        sa.Column("reviewer_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("comments", sa.Text(), nullable=False, server_default=""),
        sa.Column("previous_content_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("revised_content_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("grounding_snapshot_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("unresolved_dependencies_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("content_fingerprint", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "decision IN ('pending', 'accepted', 'edited', 'rejected', 'requires_clarification', 'blocked', 'published', 'superseded')",
            name="ck_proposal_review_decision",
        ),
    )
    op.create_index("ix_proposal_review_tenant_proposal", "proposal_review_decisions", ["tenant_id", "proposal_id"])
    op.create_index(
        "ix_proposal_review_entity_version",
        "proposal_review_decisions",
        ["proposal_id", "proposal_version", "entity_type", "entity_id"],
    )

    op.create_table(
        "proposal_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("previous_proposal_id", sa.String(36), sa.ForeignKey("configuration_proposals.id"), nullable=False),
        sa.Column("new_proposal_id", sa.String(36), sa.ForeignKey("configuration_proposals.id"), nullable=False),
        sa.Column("previous_version", sa.Integer(), nullable=False),
        sa.Column("new_version", sa.Integer(), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.String(100), nullable=False),
        sa.Column("previous_content_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("revised_content_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("edit_fingerprint", sa.String(64), nullable=False),
        sa.Column("editor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("edit_comments", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_proposal_revisions_tenant_session", "proposal_revisions", ["tenant_id", "session_id"])

    op.create_table(
        "publication_operations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("proposal_id", sa.String(36), sa.ForeignKey("configuration_proposals.id"), nullable=False),
        sa.Column("proposal_version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=False),
        sa.Column("idempotency_fingerprint", sa.String(64), nullable=False),
        sa.Column("selected_group_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("grounding_snapshot_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("entity_mappings_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("exact_versions_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("failure_reasons_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_publication_tenant_idempotency"),
        sa.CheckConstraint("status IN ('pending', 'succeeded', 'failed')", name="ck_publication_operation_status"),
    )
    op.create_index("ix_publication_operations_tenant_proposal", "publication_operations", ["tenant_id", "proposal_id"])

    op.create_table(
        "publication_entity_mappings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("operation_id", sa.String(36), sa.ForeignKey("publication_operations.id"), nullable=False),
        sa.Column("proposal_id", sa.String(36), sa.ForeignKey("configuration_proposals.id"), nullable=False),
        sa.Column("proposal_entity_type", sa.String(40), nullable=False),
        sa.Column("proposal_entity_id", sa.String(100), nullable=False),
        sa.Column("target_entity_type", sa.String(40), nullable=False),
        sa.Column("target_entity_id", sa.String(36), nullable=False),
        sa.Column("target_version", sa.Integer(), nullable=True),
        sa.Column("disposition", sa.String(30), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_publication_mappings_operation", "publication_entity_mappings", ["operation_id"])
    op.create_index("ix_publication_mappings_tenant_entity", "publication_entity_mappings", ["tenant_id", "proposal_entity_id"])


def downgrade() -> None:
    op.drop_index("ix_publication_mappings_tenant_entity", table_name="publication_entity_mappings")
    op.drop_index("ix_publication_mappings_operation", table_name="publication_entity_mappings")
    op.drop_table("publication_entity_mappings")
    op.drop_index("ix_publication_operations_tenant_proposal", table_name="publication_operations")
    op.drop_table("publication_operations")
    op.drop_index("ix_proposal_revisions_tenant_session", table_name="proposal_revisions")
    op.drop_table("proposal_revisions")
    op.drop_index("ix_proposal_review_entity_version", table_name="proposal_review_decisions")
    op.drop_index("ix_proposal_review_tenant_proposal", table_name="proposal_review_decisions")
    op.drop_table("proposal_review_decisions")
