"""Add configurable copywriting evaluation and manager review data."""

import sqlalchemy as sa
from alembic import op

revision = "0006_copywriting_evaluation_pilot"
down_revision = "0005_user_subroles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("rubric_versions") as batch_op:
        batch_op.add_column(
            sa.Column("evaluation_type", sa.String(length=30), nullable=False, server_default="general")
        )
        batch_op.add_column(
            sa.Column("passing_threshold", sa.Integer(), nullable=False, server_default="80")
        )
        batch_op.add_column(
            sa.Column("mandatory_gates", sa.JSON(), nullable=False, server_default=sa.text("'{}'"))
        )
        batch_op.drop_constraint("uq_rubric_tenant_version_type_subrole", type_="unique")
        batch_op.create_unique_constraint(
            "uq_rubric_tenant_version_type_subrole_kind",
            ["tenant_id", "version", "work_type", "subrole", "evaluation_type"],
        )
    op.drop_index("uq_rubric_active_tenant_type_subrole", table_name="rubric_versions")
    op.create_index(
        "uq_rubric_active_tenant_type_subrole",
        "rubric_versions",
        ["tenant_id", "work_type", "subrole", "evaluation_type"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
        postgresql_where=sa.text("is_active IS TRUE"),
    )
    with op.batch_alter_table("rubric_criteria") as batch_op:
        batch_op.add_column(
            sa.Column("weight", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column("scoring_anchors", sa.JSON(), nullable=False, server_default=sa.text("'{}'"))
        )

    with op.batch_alter_table("reference_documents") as batch_op:
        batch_op.add_column(
            sa.Column("category", sa.String(length=40), nullable=False, server_default="brand_guidelines")
        )
        batch_op.add_column(sa.Column("brand", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("task_type", sa.String(length=40), nullable=True))
        batch_op.add_column(
            sa.Column("approval_status", sa.String(length=20), nullable=False, server_default="pending")
        )
        batch_op.add_column(
            sa.Column("version_history_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'"))
        )

    op.create_table(
        "copywriting_pilot_configs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False, unique=True),
        sa.Column("employee_name", sa.String(length=120), nullable=False, server_default="Karthika"),
        sa.Column("employee_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("subrole", sa.String(length=40), nullable=False, server_default="copywriter"),
        sa.Column("brand", sa.String(length=120), nullable=True),
        sa.Column("initial_task_type", sa.String(length=40), nullable=False, server_default="meta_ad"),
        sa.Column("sample_size", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("reviewer_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_copywriting_pilot_configs_id", "copywriting_pilot_configs", ["id"])

    op.create_table(
        "evaluation_manager_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column(
            "evaluation_event_id",
            sa.Integer(),
            sa.ForeignKey("evaluation_events.id"),
            nullable=False,
        ),
        sa.Column("reviewer_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("review_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_evaluation_manager_reviews_id", "evaluation_manager_reviews", ["id"])
    op.create_index(
        "ix_manager_reviews_tenant_evaluation_created",
        "evaluation_manager_reviews",
        ["tenant_id", "evaluation_event_id", "created_at"],
    )
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute(
            "CREATE TRIGGER evaluation_manager_reviews_no_update "
            "BEFORE UPDATE ON evaluation_manager_reviews "
            "BEGIN SELECT RAISE(ABORT, 'manager reviews are immutable'); END"
        )
        op.execute(
            "CREATE TRIGGER evaluation_manager_reviews_no_delete "
            "BEFORE DELETE ON evaluation_manager_reviews "
            "BEGIN SELECT RAISE(ABORT, 'manager reviews are immutable'); END"
        )
    elif dialect == "postgresql":
        op.execute(
            "CREATE FUNCTION prevent_evaluation_manager_review_mutation() RETURNS trigger AS $$ "
            "BEGIN RAISE EXCEPTION 'manager reviews are immutable'; END; $$ LANGUAGE plpgsql"
        )
        op.execute(
            "CREATE TRIGGER evaluation_manager_reviews_no_update "
            "BEFORE UPDATE OR DELETE ON evaluation_manager_reviews "
            "FOR EACH ROW EXECUTE FUNCTION prevent_evaluation_manager_review_mutation()"
        )


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS evaluation_manager_reviews_no_update")
        op.execute("DROP TRIGGER IF EXISTS evaluation_manager_reviews_no_delete")
    elif dialect == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS evaluation_manager_reviews_no_update ON evaluation_manager_reviews")
        op.execute("DROP FUNCTION IF EXISTS prevent_evaluation_manager_review_mutation()")
    op.drop_index("ix_manager_reviews_tenant_evaluation_created", table_name="evaluation_manager_reviews")
    op.drop_index("ix_evaluation_manager_reviews_id", table_name="evaluation_manager_reviews")
    op.drop_table("evaluation_manager_reviews")
    op.drop_index("ix_copywriting_pilot_configs_id", table_name="copywriting_pilot_configs")
    op.drop_table("copywriting_pilot_configs")
    with op.batch_alter_table("reference_documents") as batch_op:
        batch_op.drop_column("version_history_json")
        batch_op.drop_column("approval_status")
        batch_op.drop_column("task_type")
        batch_op.drop_column("brand")
        batch_op.drop_column("category")
    with op.batch_alter_table("rubric_criteria") as batch_op:
        batch_op.drop_column("scoring_anchors")
        batch_op.drop_column("weight")
    op.drop_index("uq_rubric_active_tenant_type_subrole", table_name="rubric_versions")
    op.create_index(
        "uq_rubric_active_tenant_type_subrole",
        "rubric_versions",
        ["tenant_id", "work_type", "subrole"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
        postgresql_where=sa.text("is_active IS TRUE"),
    )
    with op.batch_alter_table("rubric_versions") as batch_op:
        batch_op.drop_constraint("uq_rubric_tenant_version_type_subrole_kind", type_="unique")
        batch_op.create_unique_constraint(
            "uq_rubric_tenant_version_type_subrole",
            ["tenant_id", "version", "work_type", "subrole"],
        )
        batch_op.drop_column("mandatory_gates")
        batch_op.drop_column("passing_threshold")
        batch_op.drop_column("evaluation_type")
