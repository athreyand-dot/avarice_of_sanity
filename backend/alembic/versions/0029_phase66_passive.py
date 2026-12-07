"""Add scoped passive guidance coordination and admission budgets."""

from alembic import op
import sqlalchemy as sa

revision = "0029_phase66_passive"
down_revision = "0028_phase63_ingestion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "passive_guidance_states",
        sa.Column("stream_key", sa.String(64), primary_key=True),
        sa.Column("application_id", sa.String(36), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.Integer(), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_passive_state_application", ondelete="CASCADE",
        ),
    )
    op.create_index("ix_passive_state_expiry", "passive_guidance_states", ["application_id", "expires_at"])
    op.create_table(
        "passive_guidance_budgets",
        sa.Column("application_id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("window", sa.Integer(), nullable=False),
        sa.Column("claimed", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["application_id", "tenant_id"], ["external_applications.id", "external_applications.tenant_id"],
            name="fk_passive_budget_application", ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT COUNT(*) FROM integrity_recovery_runs")).scalar_one():
        raise RuntimeError("Cannot downgrade recovery preservation schema after a recovery run.")
    if any(op.get_bind().execute(sa.text(f"SELECT COUNT(*) FROM {table}")).scalar_one()
           for table in ("passive_guidance_states", "passive_guidance_budgets")):
        raise RuntimeError("Cannot discard passive guidance coordination records.")
    op.drop_table("passive_guidance_budgets")
    op.drop_index("ix_passive_state_expiry", table_name="passive_guidance_states")
    op.drop_table("passive_guidance_states")
