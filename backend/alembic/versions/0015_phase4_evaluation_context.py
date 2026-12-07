"""Add additive Phase 4 evaluation snapshots."""

import sqlalchemy as sa
from alembic import op


revision = "0015_phase4_evaluation_context"
down_revision = "0014_dynamic_task_definitions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("evaluation_events") as batch_op:
        batch_op.add_column(sa.Column("evaluation_context_snapshot", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("sufficiency_snapshot", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("instrumentation_snapshot", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("evaluation_events") as batch_op:
        batch_op.drop_column("instrumentation_snapshot")
        batch_op.drop_column("sufficiency_snapshot")
        batch_op.drop_column("evaluation_context_snapshot")
