"""Add exact host feedback attribution."""

from alembic import op
import sqlalchemy as sa


revision = "0033_phase8_host_feedback"
down_revision = "0032_phase8_learning"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "host_feedback_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("credential_id", sa.String(length=36), nullable=False),
        sa.Column("mapping_id", sa.String(length=36), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=False),
        sa.Column("receipt_id", sa.String(length=36), nullable=False),
        sa.Column("work_id", sa.String(length=100), nullable=False),
        sa.Column("work_revision", sa.String(length=100), nullable=False),
        sa.Column("operation_id", sa.String(length=100), nullable=False),
        sa.Column("task_definition_id", sa.String(length=36), nullable=True),
        sa.Column("task_version_id", sa.Integer(), nullable=True),
        sa.Column("role_id", sa.String(length=36), nullable=True),
        sa.Column("guidance_event_id", sa.String(length=100), nullable=False),
        sa.Column("finding_id", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("provenance", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["receipt_id"], ["external_work_receipts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["application_id", "tenant_id"],
            ["external_applications.id", "external_applications.tenant_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "fingerprint", name="uq_host_feedback_fingerprint"),
    )
    op.create_index("ix_host_feedback_tenant_created", "host_feedback_events", ["tenant_id", "created_at", "id"], unique=False)
    if op.get_bind().dialect.name == "sqlite":
        op.execute(
            "CREATE TRIGGER host_feedback_events_no_update BEFORE UPDATE ON host_feedback_events "
            "BEGIN SELECT RAISE(ABORT, 'host feedback events are immutable'); END"
        )
    elif op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE FUNCTION reject_host_feedback_update() RETURNS trigger AS $$ "
            "BEGIN RAISE EXCEPTION 'host feedback events are immutable'; END; $$ LANGUAGE plpgsql"
        )
        op.execute(
            "CREATE TRIGGER host_feedback_events_no_update BEFORE UPDATE ON host_feedback_events "
            "FOR EACH ROW EXECUTE FUNCTION reject_host_feedback_update()"
        )


def downgrade() -> None:
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT COUNT(*) FROM integrity_recovery_runs")).scalar_one():
        raise RuntimeError("Cannot downgrade recovery preservation schema after a recovery run.")
    if connection.execute(sa.text("SELECT COUNT(*) FROM host_feedback_events")).scalar_one():
        raise RuntimeError("Cannot downgrade after host feedback history exists.")
    if connection.dialect.name == "postgresql":
        op.execute("DROP TRIGGER host_feedback_events_no_update ON host_feedback_events")
        op.execute("DROP FUNCTION reject_host_feedback_update()")
    elif connection.dialect.name == "sqlite":
        op.execute("DROP TRIGGER host_feedback_events_no_update")
    op.drop_index("ix_host_feedback_tenant_created", table_name="host_feedback_events")
    op.drop_table("host_feedback_events")
