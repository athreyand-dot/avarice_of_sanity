"""Add structured, observation-scoped discovery clarification."""

from alembic import op
import sqlalchemy as sa

revision = "0031_phase7_clarification"
down_revision = "0030_phase71_discovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workflow_clarifications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("observation_id", sa.String(36),
                  sa.ForeignKey("organizational_observations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scope_fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("answer_json", sa.JSON(), nullable=True),
        sa.Column("answered_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "observation_id", "scope_fingerprint", name="uq_workflow_clarification_scope"),
        sa.CheckConstraint(
            "status IN ('pending','answered','reviewed','rejected','resolved','invalidated')",
            name="ck_workflow_clarification_status",
        ),
    )
    # Prior-policy work positions cannot be resumed. Clear their identifiers during upgrade.
    op.execute(
        "DELETE FROM workflow_discovery_checkpoints WHERE family = 'submitted_work' "
        "AND policy_version <> (SELECT version FROM workflow_discovery_policies "
        "WHERE tenant_id = workflow_discovery_checkpoints.tenant_id)"
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT COUNT(*) FROM integrity_recovery_runs")).scalar_one():
        raise RuntimeError("Cannot downgrade recovery preservation schema after a recovery run.")
    if bind.execute(sa.text("SELECT COUNT(*) FROM workflow_clarifications")).scalar_one():
        raise RuntimeError("Cannot discard discovery clarification history.")
    op.drop_table("workflow_clarifications")
