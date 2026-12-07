"""Add the Phase 2 evaluation, rubric, reference, and memory schema."""

import sqlalchemy as sa
from alembic import op

revision = "0002_phase2_ai_workflow"
down_revision = "0001_phase1_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rubric_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "version", name="uq_rubric_tenant_version"),
    )
    op.create_index("ix_rubric_versions_id", "rubric_versions", ["id"])
    op.create_index(
        "uq_rubric_active_tenant",
        "rubric_versions",
        ["tenant_id"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
        postgresql_where=sa.text("is_active IS TRUE"),
    )

    op.create_table(
        "rubric_criteria",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rubric_version_id", sa.Integer(), sa.ForeignKey("rubric_versions.id"), nullable=False),
        sa.Column("criterion_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("guidance", sa.String(length=500), nullable=False),
        sa.UniqueConstraint("rubric_version_id", "criterion_key", name="uq_rubric_criterion_key"),
    )
    op.create_index("ix_rubric_criteria_id", "rubric_criteria", ["id"])

    op.create_table(
        "reference_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("markdown_content", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_reference_tenant_slug"),
    )
    op.create_index("ix_reference_documents_id", "reference_documents", ["id"])

    op.create_table(
        "evaluation_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("submission_id", sa.Integer(), sa.ForeignKey("submissions.id"), nullable=False),
        sa.Column("revision_id", sa.Integer(), sa.ForeignKey("submission_revisions.id"), nullable=True),
        sa.Column("rubric_version_id", sa.Integer(), sa.ForeignKey("rubric_versions.id"), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_evaluation_events_id", "evaluation_events", ["id"])

    op.create_table(
        "behavioral_memories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("evaluation_count", sa.Integer(), nullable=False),
        sa.Column("patterns_json", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_behavioral_memory_tenant_user"),
    )
    op.create_index("ix_behavioral_memories_id", "behavioral_memories", ["id"])

    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute(
            "CREATE TRIGGER evaluation_events_no_update "
            "BEFORE UPDATE ON evaluation_events "
            "BEGIN SELECT RAISE(ABORT, 'evaluation events are immutable'); END"
        )
        op.execute(
            "CREATE TRIGGER evaluation_events_no_delete "
            "BEFORE DELETE ON evaluation_events "
            "BEGIN SELECT RAISE(ABORT, 'evaluation events are immutable'); END"
        )
    elif dialect == "postgresql":
        op.execute(
            "CREATE FUNCTION prevent_evaluation_event_mutation() RETURNS trigger AS $$ "
            "BEGIN RAISE EXCEPTION 'evaluation events are immutable'; END; $$ LANGUAGE plpgsql"
        )
        op.execute(
            "CREATE TRIGGER evaluation_events_no_update "
            "BEFORE UPDATE OR DELETE ON evaluation_events "
            "FOR EACH ROW EXECUTE FUNCTION prevent_evaluation_event_mutation()"
        )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS evaluation_events_no_update")
        op.execute("DROP TRIGGER IF EXISTS evaluation_events_no_delete")
    elif dialect == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS evaluation_events_no_update ON evaluation_events")
        op.execute("DROP FUNCTION IF EXISTS prevent_evaluation_event_mutation()")

    op.drop_index("ix_behavioral_memories_id", table_name="behavioral_memories")
    op.drop_table("behavioral_memories")
    op.drop_index("ix_evaluation_events_id", table_name="evaluation_events")
    op.drop_table("evaluation_events")
    op.drop_index("ix_reference_documents_id", table_name="reference_documents")
    op.drop_table("reference_documents")
    op.drop_index("ix_rubric_criteria_id", table_name="rubric_criteria")
    op.drop_table("rubric_criteria")
    op.drop_index("ix_rubric_versions_id", table_name="rubric_versions")
    op.drop_index("uq_rubric_active_tenant", table_name="rubric_versions")
    op.drop_table("rubric_versions")
