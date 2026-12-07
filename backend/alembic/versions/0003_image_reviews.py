"""Support image revisions and modality-specific rubrics."""

import sqlalchemy as sa
from alembic import op

revision = "0003_image_reviews"
down_revision = "0002_phase2_ai_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("submission_revisions") as batch_op:
        batch_op.add_column(
            sa.Column("file_id", sa.Integer(), nullable=True),
        )
        batch_op.create_foreign_key(
            "fk_submission_revisions_file_id_uploaded_files",
            "uploaded_files",
            ["file_id"],
            ["id"],
        )
    op.add_column(
        "rubric_versions",
        sa.Column("work_type", sa.String(length=20), nullable=False, server_default="text"),
    )
    with op.batch_alter_table("rubric_versions") as batch_op:
        batch_op.drop_constraint("uq_rubric_tenant_version", type_="unique")
        batch_op.create_unique_constraint(
            "uq_rubric_tenant_version_type",
            ["tenant_id", "version", "work_type"],
        )
    op.drop_index("uq_rubric_active_tenant", table_name="rubric_versions")
    op.create_index(
        "uq_rubric_active_tenant_type",
        "rubric_versions",
        ["tenant_id", "work_type"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
        postgresql_where=sa.text("is_active IS TRUE"),
    )


def downgrade() -> None:
    op.drop_index("uq_rubric_active_tenant_type", table_name="rubric_versions")
    op.create_index(
        "uq_rubric_active_tenant",
        "rubric_versions",
        ["tenant_id"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
        postgresql_where=sa.text("is_active IS TRUE"),
    )
    with op.batch_alter_table("rubric_versions") as batch_op:
        batch_op.drop_constraint("uq_rubric_tenant_version_type", type_="unique")
        batch_op.create_unique_constraint("uq_rubric_tenant_version", ["tenant_id", "version"])
        batch_op.drop_column("work_type")
    op.drop_column("submission_revisions", "file_id")
