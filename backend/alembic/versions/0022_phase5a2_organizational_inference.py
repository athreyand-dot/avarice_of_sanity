"""Add tenant-scoped immutable organizational inference revisions."""

import sqlalchemy as sa
from alembic import op


revision = "0022_phase5a2_organizational_inference"
down_revision = "0021_phase56_incremental_company_expansion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organizational_inferences",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=True),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("canonical_entity_key", sa.String(255), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("interpretation_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("origin", sa.String(40), nullable=False),
        sa.Column("verification_state", sa.String(30), nullable=False, server_default="unverified"),
        sa.Column("currentness", sa.String(30), nullable=False, server_default="current"),
        sa.Column("operational_authority", sa.String(50), nullable=False, server_default="contextual_understanding_only"),
        sa.Column("applicability", sa.String(255), nullable=False, server_default="tenant"),
        sa.Column("source_fingerprint", sa.String(64), nullable=False),
        sa.Column("inference_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("supersedes_inference_id", sa.String(36), sa.ForeignKey("organizational_inferences.id"), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "origin IN ('structured_record', 'document_claim', 'confirmed_organizational_context', 'ai_derived_inference')",
            name="ck_organizational_inference_origin",
        ),
        sa.CheckConstraint(
            "verification_state IN ('unverified', 'supported', 'confirmed', 'ambiguous', 'conflicting', 'rejected')",
            name="ck_organizational_inference_verification",
        ),
        sa.CheckConstraint(
            "currentness IN ('current', 'stale', 'superseded', 'unavailable')",
            name="ck_organizational_inference_currentness",
        ),
        sa.CheckConstraint(
            "operational_authority IN ('contextual_understanding_only', 'authorized_existing_configuration')",
            name="ck_organizational_inference_authority",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "canonical_entity_key",
            "entity_type",
            "inference_revision",
            name="uq_organizational_inference_revision",
        ),
    )
    op.create_index("ix_organizational_inferences_tenant_type", "organizational_inferences", ["tenant_id", "entity_type"])
    op.create_index("ix_organizational_inferences_tenant_current", "organizational_inferences", ["tenant_id", "currentness"])

    op.create_table(
        "organizational_observations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=True),
        sa.Column("source_type", sa.String(50), nullable=False),
        sa.Column("stable_source_id", sa.String(255), nullable=False),
        sa.Column("source_version", sa.String(255), nullable=True),
        sa.Column("source_locator", sa.Text(), nullable=False, server_default=""),
        sa.Column("observed_value_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("extraction_method", sa.String(50), nullable=False),
        sa.Column("origin", sa.String(40), nullable=False),
        sa.Column("verification_state", sa.String(30), nullable=False),
        sa.Column("currentness", sa.String(30), nullable=False, server_default="current"),
        sa.Column("source_fingerprint", sa.String(64), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "tenant_id",
            "source_type",
            "stable_source_id",
            "source_version",
            "source_fingerprint",
            name="uq_organizational_observation_source",
        ),
    )
    op.create_index("ix_organizational_observations_tenant_source", "organizational_observations", ["tenant_id", "source_type"])

    op.create_table(
        "organizational_inference_sources",
        sa.Column("inference_id", sa.String(36), sa.ForeignKey("organizational_inferences.id"), primary_key=True),
        sa.Column("observation_id", sa.String(36), sa.ForeignKey("organizational_observations.id"), primary_key=True),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('supporting', 'contradictory')", name="ck_organizational_inference_source_role"),
    )
    op.create_index("ix_organizational_inference_sources_observation", "organizational_inference_sources", ["observation_id"])

    op.create_table(
        "organizational_conflicts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=True),
        sa.Column("inference_id", sa.String(36), sa.ForeignKey("organizational_inferences.id"), nullable=False),
        sa.Column("conflict_type", sa.String(50), nullable=False),
        sa.Column("incompatible_source_ids", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("unresolved", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("resolution_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_organizational_conflicts_tenant_inference", "organizational_conflicts", ["tenant_id", "inference_id"])
    op.create_index("ix_organizational_conflicts_tenant_unresolved", "organizational_conflicts", ["tenant_id", "unresolved"])


def downgrade() -> None:
    op.drop_index("ix_organizational_conflicts_tenant_unresolved", table_name="organizational_conflicts")
    op.drop_index("ix_organizational_conflicts_tenant_inference", table_name="organizational_conflicts")
    op.drop_table("organizational_conflicts")
    op.drop_index("ix_organizational_inference_sources_observation", table_name="organizational_inference_sources")
    op.drop_table("organizational_inference_sources")
    op.drop_index("ix_organizational_observations_tenant_source", table_name="organizational_observations")
    op.drop_table("organizational_observations")
    op.drop_index("ix_organizational_inferences_tenant_current", table_name="organizational_inferences")
    op.drop_index("ix_organizational_inferences_tenant_type", table_name="organizational_inferences")
    op.drop_table("organizational_inferences")
