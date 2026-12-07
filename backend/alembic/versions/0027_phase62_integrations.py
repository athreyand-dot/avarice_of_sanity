"""Add tenant-scoped external applications, credentials, and employee mappings."""

import sqlalchemy as sa
from alembic import op

revision = "0027_phase62_integrations"
down_revision = "0026_phase5a6_department_handoffs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "external_applications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("name_key", sa.String(360), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("disabled_at", sa.DateTime(timezone=True)),
        sa.Column("authorization_revision", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("id", "tenant_id", name="uq_external_app_id_tenant"),
        sa.UniqueConstraint("tenant_id", "name_key", name="uq_external_app_tenant_name"),
    )
    op.create_table(
        "external_application_credentials",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("application_id", sa.String(36), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("secret_digest", sa.String(64), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_external_credential_application_tenant",
        ),
    )
    op.create_index(
        "ix_external_credentials_application_tenant", "external_application_credentials",
        ["application_id", "tenant_id"],
    )
    op.create_table(
        "external_identity_mappings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("application_id", sa.String(36), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_external_mapping_application_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "tenant_id"], ["memberships.user_id", "memberships.tenant_id"],
            name="fk_external_mapping_membership", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("application_id", "subject", name="uq_external_mapping_application_subject"),
    )
    op.create_index("ix_external_mappings_user_tenant", "external_identity_mappings", ["user_id", "tenant_id"])


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT COUNT(*) FROM integrity_recovery_runs")).scalar_one():
        raise RuntimeError("Cannot downgrade recovery preservation schema after a recovery run.")
    if bind.execute(sa.text("SELECT COUNT(*) FROM external_applications")).scalar_one():
        raise RuntimeError("Cannot downgrade while external application registrations exist.")
    op.drop_table("external_identity_mappings")
    op.drop_table("external_application_credentials")
    op.drop_table("external_applications")
