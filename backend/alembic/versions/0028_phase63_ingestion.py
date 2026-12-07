"""Add external operation bindings and minimal work receipts."""

import sqlalchemy as sa
from alembic import op

revision = "0028_phase63_ingestion"
down_revision = "0027_phase62_integrations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "external_work_operations",
        sa.Column("application_id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("operation_id", sa.String(100), primary_key=True),
        sa.Column("task_definition_id", sa.String(36), sa.ForeignKey("task_definitions.id"), nullable=False),
        sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_external_work_operation_application",
        ),
    )
    op.create_table(
        "external_work_receipts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.String(36), nullable=False),
        sa.Column("mapping_id", sa.String(36), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("operation_id", sa.String(100), nullable=False),
        sa.Column("work_id", sa.String(100), nullable=False),
        sa.Column("work_revision", sa.String(100), nullable=False),
        sa.Column("idempotency_key", sa.String(100)),
        sa.Column("payload_fingerprint", sa.String(64), nullable=False),
        sa.Column("source_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("initial_status", sa.String(40), nullable=False),
        sa.Column("initial_context", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_external_work_receipt_application",
        ),
        sa.UniqueConstraint(
            "application_id", "tenant_id", "mapping_id", "operation_id", "work_id", "work_revision",
            name="uq_external_work_revision",
        ),
        sa.UniqueConstraint(
            "application_id", "tenant_id", "mapping_id", "operation_id", "idempotency_key",
            name="uq_external_work_retry",
        ),
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT COUNT(*) FROM integrity_recovery_runs")).scalar_one():
        raise RuntimeError("Cannot downgrade recovery preservation schema after a recovery run.")
    if any(bind.execute(sa.text(statement)).scalar_one() for statement in (
        "SELECT COUNT(*) FROM external_applications",
        "SELECT COUNT(*) FROM external_work_operations",
        "SELECT COUNT(*) FROM external_work_receipts",
    )):
        raise RuntimeError("Cannot downgrade while integration records exist.")
    op.drop_table("external_work_receipts")
    op.drop_table("external_work_operations")
