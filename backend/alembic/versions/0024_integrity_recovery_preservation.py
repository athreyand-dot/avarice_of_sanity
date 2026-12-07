"""Add immutable audit snapshots and tenant-isolated rubric recovery archives."""

import sqlalchemy as sa
from alembic import op


revision = "0024_integrity_recovery_preservation"
down_revision = "0023_phase5a3_organizational_relationships"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "audit_logs",
        sa.Column("tenant_id_snapshot", sa.Integer(), nullable=True),
    )
    op.add_column(
        "audit_logs",
        sa.Column("actor_user_id_snapshot", sa.Integer(), nullable=True),
    )
    op.create_table(
        "integrity_recovery_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("verified_backup_sha256", sa.String(length=64), nullable=False),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("source_revision", sa.String(length=64), nullable=False),
        sa.Column("operator_identity", sa.String(length=255), nullable=False),
        sa.Column("before_violation_count", sa.Integer(), nullable=False),
        sa.Column("after_violation_count", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "before_violation_count > 0",
            name="ck_integrity_recovery_before_violations",
        ),
        sa.CheckConstraint(
            "after_violation_count = 0",
            name="ck_integrity_recovery_after_violations",
        ),
    )
    op.create_table(
        "integrity_recovery_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "recovery_run_id",
            sa.String(length=36),
            sa.ForeignKey("integrity_recovery_runs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("source_table", sa.String(length=80), nullable=False),
        sa.Column("source_row_id", sa.Integer(), nullable=False),
        sa.Column("operation", sa.String(length=40), nullable=False),
        sa.Column("original_row_sha256", sa.String(length=64), nullable=False),
        sa.Column("original_values_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "source_table IN ('audit_logs', 'rubric_versions')",
            name="ck_integrity_recovery_item_source_table",
        ),
        sa.CheckConstraint(
            "operation IN ('snapshot_missing_foreign_keys', 'archive_orphaned_rubric')",
            name="ck_integrity_recovery_item_operation",
        ),
        sa.UniqueConstraint(
            "recovery_run_id",
            "source_table",
            "source_row_id",
            name="uq_integrity_recovery_item_source",
        ),
    )
    op.create_table(
        "archived_orphaned_rubric_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("original_tenant_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("work_type", sa.String(length=20), nullable=False),
        sa.Column("subrole", sa.String(length=40), nullable=False),
        sa.Column("evaluation_type", sa.String(length=30), nullable=False),
        sa.Column("passing_threshold", sa.Integer(), nullable=False),
        sa.Column("mandatory_gates", sa.JSON(), nullable=False),
        sa.Column("original_is_active", sa.Boolean(), nullable=False),
        sa.Column("original_created_by_user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "recovery_run_id",
            sa.String(length=36),
            sa.ForeignKey("integrity_recovery_runs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("original_row_sha256", sa.String(length=64), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("archive_reason", sa.Text(), nullable=False),
        sa.UniqueConstraint(
            "original_tenant_id",
            "version",
            "work_type",
            "subrole",
            "evaluation_type",
            name="uq_archived_orphaned_rubric_identity",
        ),
    )
    op.create_index(
        "ix_archived_orphaned_rubric_recovery",
        "archived_orphaned_rubric_versions",
        ["recovery_run_id"],
    )
    op.create_table(
        "archived_orphaned_rubric_criteria",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "rubric_version_id",
            sa.Integer(),
            sa.ForeignKey("archived_orphaned_rubric_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("criterion_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("guidance", sa.String(length=500), nullable=False),
        sa.Column("weight", sa.Integer(), nullable=False),
        sa.Column("scoring_anchors", sa.JSON(), nullable=False),
        sa.UniqueConstraint(
            "rubric_version_id",
            "criterion_key",
            name="uq_archived_orphaned_rubric_criterion_key",
        ),
    )
    op.create_index(
        "ix_archived_orphaned_criteria_version",
        "archived_orphaned_rubric_criteria",
        ["rubric_version_id"],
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

    op.drop_index(
        "ix_archived_orphaned_criteria_version",
        table_name="archived_orphaned_rubric_criteria",
    )
    op.drop_table("archived_orphaned_rubric_criteria")
    op.drop_index(
        "ix_archived_orphaned_rubric_recovery",
        table_name="archived_orphaned_rubric_versions",
    )
    op.drop_table("archived_orphaned_rubric_versions")
    op.drop_table("integrity_recovery_items")
    op.drop_table("integrity_recovery_runs")
    with op.batch_alter_table("audit_logs") as batch_op:
        batch_op.drop_column("actor_user_id_snapshot")
        batch_op.drop_column("tenant_id_snapshot")
