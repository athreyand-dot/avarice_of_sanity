"""Add tenant-scoped departments and explicit reference grants."""

import sqlalchemy as sa
from alembic import op


revision = "0025_phase5a5_department_authorization"
down_revision = "0024_integrity_recovery_preservation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "departments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("parent_department_id", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "id", name="uq_departments_tenant_id"),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_departments_tenant_slug"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "parent_department_id"],
            ["departments.tenant_id", "departments.id"],
            name="fk_department_parent",
        ),
    )
    op.create_index(
        "ix_departments_tenant_active",
        "departments",
        ["tenant_id", "is_active"],
    )
    op.create_table(
        "department_memberships",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("revoked_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "tenant_id", "user_id", "department_id",
            name="uq_department_membership_identity",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "tenant_id"],
            ["memberships.user_id", "memberships.tenant_id"],
            name="fk_department_membership_tenant_user",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name="fk_department_membership_tenant_department",
        ),
    )
    op.create_index(
        "ix_department_memberships_user_active",
        "department_memberships",
        ["tenant_id", "user_id", "is_active"],
    )
    op.create_index(
        "ix_department_memberships_department_active",
        "department_memberships",
        ["tenant_id", "department_id", "is_active"],
    )
    op.create_table(
        "department_resource_grants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=False),
        sa.Column("reference_id", sa.Integer(), nullable=False),
        sa.Column("operations_json", sa.JSON(), nullable=False, server_default='["read"]'),
        sa.Column("allowed_roles_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("revoked_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            name="fk_department_resource_grant_tenant_department",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reference_id"],
            ["reference_documents.tenant_id", "reference_documents.id"],
            ondelete="CASCADE",
            name="fk_department_resource_grant_reference",
        ),
    )
    op.create_index(
        "ix_department_resource_grants_resource_active",
        "department_resource_grants",
        ["tenant_id", "reference_id", "is_active"],
    )
    op.create_index(
        "ix_department_resource_grants_department_active",
        "department_resource_grants",
        ["tenant_id", "department_id", "is_active"],
    )
    op.add_column(
        "reference_documents",
        sa.Column("department_id", sa.Integer(), nullable=True),
    )
    op.add_column(
        "reference_documents",
        sa.Column("permission_revision", sa.Integer(), nullable=False, server_default="1"),
    )


def downgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table("integrity_recovery_runs"):
        run_count = bind.execute(
            sa.text("SELECT COUNT(*) FROM integrity_recovery_runs")
        ).scalar_one()
        if run_count:
            raise RuntimeError(
                "Cannot downgrade recovery preservation schema after a recovery run; "
                "restore a pre-recovery backup instead."
            )

    op.drop_column("reference_documents", "permission_revision")
    op.drop_column("reference_documents", "department_id")
    op.drop_index(
        "ix_department_resource_grants_department_active",
        table_name="department_resource_grants",
    )
    op.drop_index(
        "ix_department_resource_grants_resource_active",
        table_name="department_resource_grants",
    )
    op.drop_table("department_resource_grants")
    op.drop_index(
        "ix_department_memberships_department_active",
        table_name="department_memberships",
    )
    op.drop_index(
        "ix_department_memberships_user_active",
        table_name="department_memberships",
    )
    op.drop_table("department_memberships")
    op.drop_index("ix_departments_tenant_active", table_name="departments")
    op.drop_table("departments")
