"""Add immutable, tenant-scoped task definitions and submission snapshots."""

import sqlalchemy as sa
from alembic import op


revision = "0014_dynamic_task_definitions"
down_revision = "0013_evaluation_responsibility_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "task_definitions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=True),
        sa.Column("scope", sa.String(length=20), nullable=False),
        sa.Column(
            "source_template_id",
            sa.String(length=36),
            sa.ForeignKey("task_definitions.id"),
            nullable=True,
        ),
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "(scope = 'global' AND tenant_id IS NULL) OR "
            "(scope = 'tenant' AND tenant_id IS NOT NULL)",
            name="ck_task_definition_scope_tenant",
        ),
    )
    op.create_index("ix_task_definitions_tenant_active", "task_definitions", ["tenant_id", "is_active"])
    op.create_index(
        "uq_task_definitions_global_key",
        "task_definitions",
        ["key"],
        unique=True,
        sqlite_where=sa.text("scope = 'global'"),
        postgresql_where=sa.text("scope = 'global'"),
    )
    op.create_index(
        "uq_task_definitions_tenant_key",
        "task_definitions",
        ["tenant_id", "key"],
        unique=True,
        sqlite_where=sa.text("scope = 'tenant'"),
        postgresql_where=sa.text("scope = 'tenant'"),
    )
    op.create_table(
        "task_definition_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "task_definition_id",
            sa.String(length=36),
            sa.ForeignKey("task_definitions.id"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("input_schema_json", sa.JSON(), nullable=False),
        sa.Column(
            "review_work_types_json",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[\"text\"]'"),
        ),
        sa.Column("prerequisites_json", sa.JSON(), nullable=False),
        sa.Column("expected_deliverables_json", sa.JSON(), nullable=False),
        sa.Column("completion_expectations_json", sa.JSON(), nullable=False),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("task_definition_id", "version", name="uq_task_definition_version"),
    )
    op.create_index(
        "uq_task_definition_current_version",
        "task_definition_versions",
        ["task_definition_id"],
        unique=True,
        sqlite_where=sa.text("is_current = 1"),
        postgresql_where=sa.text("is_current"),
    )
    op.create_table(
        "task_version_roles",
        sa.Column(
            "task_version_id",
            sa.Integer(),
            sa.ForeignKey("task_definition_versions.id"),
            primary_key=True,
        ),
        sa.Column(
            "professional_role_id",
            sa.String(length=36),
            sa.ForeignKey("professional_roles.id"),
            primary_key=True,
        ),
    )
    op.create_table(
        "task_version_responsibilities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "task_version_id",
            sa.Integer(),
            sa.ForeignKey("task_definition_versions.id"),
            nullable=False,
        ),
        sa.Column(
            "professional_role_id",
            sa.String(length=36),
            sa.ForeignKey("professional_roles.id"),
            nullable=False,
        ),
        sa.Column(
            "responsibility_version_id",
            sa.Integer(),
            sa.ForeignKey("professional_responsibility_versions.id"),
            nullable=True,
        ),
        sa.Column(
            "template_responsibility_version_id",
            sa.Integer(),
            sa.ForeignKey("professional_responsibility_versions.id"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "responsibility_version_id IS NOT NULL OR "
            "template_responsibility_version_id IS NOT NULL",
            name="ck_task_version_responsibility_has_source",
        ),
        sa.UniqueConstraint(
            "task_version_id",
            "professional_role_id",
            "responsibility_version_id",
            name="uq_task_version_responsibility",
        ),
    )
    op.create_table(
        "task_version_references",
        sa.Column(
            "task_version_id",
            sa.Integer(),
            sa.ForeignKey("task_definition_versions.id"),
            primary_key=True,
        ),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("reference_id", sa.Integer(), primary_key=True),
        sa.Column("reference_version", sa.Integer(), nullable=False),
        sa.Column("is_required", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reference_id"],
            ["reference_documents.tenant_id", "reference_documents.id"],
            name="fk_task_reference_tenant_document",
        ),
        sa.CheckConstraint("reference_version >= 1", name="ck_task_reference_version"),
    )
    op.create_table(
        "task_version_rubrics",
        sa.Column(
            "task_version_id",
            sa.Integer(),
            sa.ForeignKey("task_definition_versions.id"),
            primary_key=True,
        ),
        sa.Column(
            "professional_role_id",
            sa.String(length=36),
            sa.ForeignKey("professional_roles.id"),
            primary_key=True,
        ),
        sa.Column("work_type", sa.String(length=20), primary_key=True),
        sa.Column("selection_mode", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("rubric_version_id", sa.Integer(), sa.ForeignKey("rubric_versions.id"), nullable=True),
        sa.CheckConstraint("work_type IN ('text', 'image')", name="ck_task_rubric_work_type"),
        sa.CheckConstraint(
            "(selection_mode = 'active' AND rubric_version_id IS NULL) OR "
            "(selection_mode = 'pinned' AND rubric_version_id IS NOT NULL)",
            name="ck_task_rubric_selection",
        ),
    )
    with op.batch_alter_table("submissions") as batch_op:
        batch_op.add_column(sa.Column("task_definition_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("task_version_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("performing_role_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("task_inputs_json", sa.JSON(), nullable=True))
        batch_op.create_foreign_key(
            "fk_submissions_task_definition",
            "task_definitions",
            ["task_definition_id"],
            ["id"],
        )
        batch_op.create_foreign_key(
            "fk_submissions_task_version",
            "task_definition_versions",
            ["task_version_id"],
            ["id"],
        )
        batch_op.create_foreign_key(
            "fk_submissions_performing_role",
            "professional_roles",
            ["performing_role_id"],
            ["id"],
        )
    with op.batch_alter_table("evaluation_events") as batch_op:
        batch_op.add_column(sa.Column("task_snapshot", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("task_input_snapshot", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("reference_snapshot", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("evaluation_events") as batch_op:
        batch_op.drop_column("reference_snapshot")
        batch_op.drop_column("task_input_snapshot")
        batch_op.drop_column("task_snapshot")
    with op.batch_alter_table("submissions") as batch_op:
        batch_op.drop_constraint("fk_submissions_performing_role", type_="foreignkey")
        batch_op.drop_constraint("fk_submissions_task_version", type_="foreignkey")
        batch_op.drop_constraint("fk_submissions_task_definition", type_="foreignkey")
        batch_op.drop_column("task_inputs_json")
        batch_op.drop_column("performing_role_id")
        batch_op.drop_column("task_version_id")
        batch_op.drop_column("task_definition_id")
    op.drop_table("task_version_rubrics")
    op.drop_table("task_version_references")
    op.drop_table("task_version_responsibilities")
    op.drop_table("task_version_roles")
    op.drop_index("uq_task_definition_current_version", table_name="task_definition_versions")
    op.drop_table("task_definition_versions")
    op.drop_index("uq_task_definitions_tenant_key", table_name="task_definitions")
    op.drop_index("uq_task_definitions_global_key", table_name="task_definitions")
    op.drop_index("ix_task_definitions_tenant_active", table_name="task_definitions")
    op.drop_table("task_definitions")
