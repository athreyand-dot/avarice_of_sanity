"""Add workflow discovery authorization and checkpoints."""

import sqlalchemy as sa
from alembic import op

revision = "0030_phase71_discovery"
down_revision = "0029_phase66_passive"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workflow_discovery_policies",
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("settings_json", sa.JSON(), nullable=False),
        sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "workflow_discovery_checkpoints",
        sa.Column(
            "tenant_id", sa.Integer(),
            sa.ForeignKey("workflow_discovery_policies.tenant_id"), primary_key=True,
        ),
        sa.Column("family", sa.String(40), primary_key=True),
        sa.Column("audience", sa.String(20), primary_key=True),
        sa.Column("policy_version", sa.Integer(), nullable=False),
        sa.Column("operation_id", sa.String(36), nullable=False),
        sa.Column("progress_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_discovery_observation_scope_id", "organizational_observations",
        ["tenant_id", "source_type", "id"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT COUNT(*) FROM integrity_recovery_runs")).scalar_one():
        raise RuntimeError("Cannot downgrade recovery preservation schema after a recovery run.")
    if bind.execute(sa.text("SELECT COUNT(*) FROM workflow_discovery_policies")).scalar_one():
        raise RuntimeError("Cannot discard workflow discovery authorization or checkpoints.")
    if bind.execute(sa.text(
        "SELECT COUNT(*) FROM organizational_observations WHERE extraction_method = 'workflow_discovery_v1'"
    )).scalar_one():
        raise RuntimeError("Cannot downgrade with workflow discovery observations.")
    op.drop_index("ix_discovery_observation_scope_id", table_name="organizational_observations")
    op.drop_table("workflow_discovery_checkpoints")
    op.drop_table("workflow_discovery_policies")
