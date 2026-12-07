"""Add tenant-scoped departmental handoffs and notifications."""

import sqlalchemy as sa
from alembic import op


revision = "0026_phase5a6_department_handoffs"
down_revision = "0025_phase5a5_department_authorization"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "department_handoffs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("source_department_id", sa.Integer(), nullable=False),
        sa.Column("destination_department_id", sa.Integer(), nullable=False),
        sa.Column("originating_resource_type", sa.String(length=80), nullable=False),
        sa.Column("originating_resource_id", sa.String(length=120), nullable=False),
        sa.Column("source_version", sa.String(length=255), nullable=False),
        sa.Column("affected_operations_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("evidence_provenance_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("verification_state", sa.String(length=30), nullable=False, server_default="supported"),
        sa.Column("currentness", sa.String(length=30), nullable=False, server_default="current"),
        sa.Column("action_required", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("clarification_required", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("clarification_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="active"),
        sa.Column("superseded_by_handoff_id", sa.String(length=36), sa.ForeignKey("department_handoffs.id"), nullable=True),
        sa.Column("created_by_user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "verification_state IN ('supported','confirmed','ambiguous','conflicting','unverified','stale','revoked')",
            name="ck_department_handoff_verification",
        ),
        sa.CheckConstraint(
            "currentness IN ('current','stale','superseded','unavailable')",
            name="ck_department_handoff_currentness",
        ),
        sa.CheckConstraint(
            "status IN ('active','requires_clarification','superseded','stale','revoked')",
            name="ck_department_handoff_status",
        ),
        sa.UniqueConstraint(
            "tenant_id", "event_id", "destination_department_id",
            name="uq_department_handoff_event_destination",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_department_id"],
            ["departments.tenant_id", "departments.id"],
            name="fk_department_handoff_source_department",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "destination_department_id"],
            ["departments.tenant_id", "departments.id"],
            name="fk_department_handoff_destination_department",
        ),
    )
    op.create_index(
        "ix_department_handoffs_tenant_status",
        "department_handoffs",
        ["tenant_id", "status"],
    )
    op.create_index(
        "ix_department_handoffs_resource",
        "department_handoffs",
        ["tenant_id", "originating_resource_type", "originating_resource_id"],
    )

    op.create_table(
        "handoff_notifications",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("handoff_id", sa.String(length=36), sa.ForeignKey("department_handoffs.id"), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("recipient_user_id", sa.Integer(), nullable=False),
        sa.Column("notification_status", sa.String(length=30), nullable=False, server_default="pending"),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivery_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "notification_status IN ('pending','delivered','read','acknowledged','superseded','revoked','stale')",
            name="ck_handoff_notification_status",
        ),
        sa.UniqueConstraint(
            "tenant_id", "event_id", "recipient_user_id",
            name="uq_handoff_notification_event_recipient",
        ),
        sa.ForeignKeyConstraint(
            ["recipient_user_id", "tenant_id"],
            ["memberships.user_id", "memberships.tenant_id"],
            name="fk_handoff_notification_tenant_recipient",
        ),
    )
    op.create_index(
        "ix_handoff_notifications_recipient_status",
        "handoff_notifications",
        ["tenant_id", "recipient_user_id", "notification_status"],
    )
    op.create_index(
        "ix_handoff_notifications_handoff",
        "handoff_notifications",
        ["handoff_id"],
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
    op.drop_index("ix_handoff_notifications_handoff", table_name="handoff_notifications")
    op.drop_index("ix_handoff_notifications_recipient_status", table_name="handoff_notifications")
    op.drop_table("handoff_notifications")
    op.drop_index("ix_department_handoffs_resource", table_name="department_handoffs")
    op.drop_index("ix_department_handoffs_tenant_status", table_name="department_handoffs")
    op.drop_table("department_handoffs")
