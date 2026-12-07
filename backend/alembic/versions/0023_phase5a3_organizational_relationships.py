"""Add tenant-scoped candidate organizational relationship persistence."""

import sqlalchemy as sa
from alembic import op


revision = "0023_phase5a3_organizational_relationships"
down_revision = "0022_phase5a2_organizational_inference"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organizational_relationships",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=True),
        sa.Column("source_entity_id", sa.String(255), nullable=False),
        sa.Column("source_entity_type", sa.String(50), nullable=False),
        sa.Column("target_entity_id", sa.String(255), nullable=False),
        sa.Column("target_entity_type", sa.String(50), nullable=False),
        sa.Column("relationship_type", sa.String(60), nullable=False),
        sa.Column("direction", sa.String(20), nullable=False),
        sa.Column("supporting_observation_ids", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("contradictory_observation_ids", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("source_fingerprint", sa.String(64), nullable=False),
        sa.Column("evidence_versions_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("origin", sa.String(40), nullable=False),
        sa.Column("verification_state", sa.String(30), nullable=False, server_default="unverified"),
        sa.Column("currentness", sa.String(30), nullable=False, server_default="current"),
        sa.Column("applicability", sa.String(255), nullable=False, server_default="tenant"),
        sa.Column("materiality", sa.String(30), nullable=False, server_default="contextual"),
        sa.Column("rationale", sa.Text(), nullable=False, server_default=""),
        sa.Column("alternative_interpretations", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("missing_evidence", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("inference_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("supersedes_relationship_id", sa.String(36), sa.ForeignKey("organizational_relationships.id"), nullable=True),
        sa.Column("activation_state", sa.String(30), nullable=False, server_default="candidate"),
        sa.Column("operational_authority", sa.String(50), nullable=False, server_default="contextual_understanding_only"),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "origin IN ('structured_record', 'document_claim', 'confirmed_organizational_context', 'ai_derived_inference')",
            name="ck_organizational_relationship_origin",
        ),
        sa.CheckConstraint(
            "verification_state IN ('supported', 'partially_supported', 'unresolved', 'ambiguous', "
            "'conflicting', 'stale', 'unavailable', 'rejected')",
            name="ck_organizational_relationship_verification",
        ),
        sa.CheckConstraint(
            "currentness IN ('current', 'stale', 'superseded', 'unavailable')",
            name="ck_organizational_relationship_currentness",
        ),
        sa.CheckConstraint(
            "activation_state IN ('candidate', 'rejected', 'archived')",
            name="ck_organizational_relationship_activation",
        ),
        sa.CheckConstraint(
            "operational_authority IN ('contextual_understanding_only', 'authorized_existing_configuration')",
            name="ck_organizational_relationship_authority",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "source_entity_id",
            "target_entity_id",
            "relationship_type",
            "direction",
            "inference_revision",
            name="uq_organizational_relationship_revision",
        ),
    )
    op.create_index(
        "ix_organizational_relationships_tenant_type",
        "organizational_relationships",
        ["tenant_id", "relationship_type"],
    )
    op.create_index(
        "ix_organizational_relationships_tenant_current",
        "organizational_relationships",
        ["tenant_id", "currentness"],
    )


def downgrade() -> None:
    op.drop_index("ix_organizational_relationships_tenant_current", table_name="organizational_relationships")
    op.drop_index("ix_organizational_relationships_tenant_type", table_name="organizational_relationships")
    op.drop_table("organizational_relationships")
