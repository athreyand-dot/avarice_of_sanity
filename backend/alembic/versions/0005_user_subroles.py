"""Add user work subroles and scoped guidance."""

import sqlalchemy as sa
from alembic import op

revision = "0005_user_subroles"
down_revision = "0004_phase6_optimization"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "memberships",
        sa.Column(
            "subroles",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("""'["unassigned"]'"""),
        ),
    )
    op.add_column(
        "rubric_versions",
        sa.Column("subrole", sa.String(length=40), nullable=False, server_default="all"),
    )
    with op.batch_alter_table("rubric_versions") as batch_op:
        batch_op.drop_constraint("uq_rubric_tenant_version_type", type_="unique")
        batch_op.create_unique_constraint(
            "uq_rubric_tenant_version_type_subrole",
            ["tenant_id", "version", "work_type", "subrole"],
        )
    op.drop_index("uq_rubric_active_tenant_type", table_name="rubric_versions")
    op.create_index(
        "uq_rubric_active_tenant_type_subrole",
        "rubric_versions",
        ["tenant_id", "work_type", "subrole"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
        postgresql_where=sa.text("is_active IS TRUE"),
    )
    op.add_column(
        "reference_documents",
        sa.Column("subrole", sa.String(length=40), nullable=False, server_default="all"),
    )
    op.add_column(
        "evaluation_events",
        sa.Column("subrole", sa.String(length=40), nullable=False, server_default="all"),
    )
    op.add_column(
        "behavioral_memories",
        sa.Column("subrole", sa.String(length=40), nullable=False, server_default="all"),
    )
    with op.batch_alter_table("behavioral_memories") as batch_op:
        batch_op.drop_constraint("uq_behavioral_memory_tenant_user", type_="unique")
        batch_op.create_unique_constraint(
            "uq_behavioral_memory_tenant_user_subrole",
            ["tenant_id", "user_id", "subrole"],
        )


def downgrade() -> None:
    with op.batch_alter_table("behavioral_memories") as batch_op:
        batch_op.drop_constraint("uq_behavioral_memory_tenant_user_subrole", type_="unique")
        batch_op.create_unique_constraint(
            "uq_behavioral_memory_tenant_user",
            ["tenant_id", "user_id"],
        )
    op.drop_column("behavioral_memories", "subrole")
    op.drop_column("evaluation_events", "subrole")
    op.drop_column("reference_documents", "subrole")
    op.drop_index("uq_rubric_active_tenant_type_subrole", table_name="rubric_versions")
    op.create_index(
        "uq_rubric_active_tenant_type",
        "rubric_versions",
        ["tenant_id", "work_type"],
        unique=True,
        sqlite_where=sa.text("is_active = 1"),
        postgresql_where=sa.text("is_active IS TRUE"),
    )
    with op.batch_alter_table("rubric_versions") as batch_op:
        batch_op.drop_constraint("uq_rubric_tenant_version_type_subrole", type_="unique")
        batch_op.create_unique_constraint(
            "uq_rubric_tenant_version_type",
            ["tenant_id", "version", "work_type"],
        )
        batch_op.drop_column("subrole")
    op.drop_column("memberships", "subroles")
