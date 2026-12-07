"""Store immutable responsibility snapshots on evaluations."""

import sqlalchemy as sa
from alembic import op


revision = "0013_evaluation_responsibility_snapshots"
down_revision = "0012_professional_responsibilities"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "evaluation_events",
        sa.Column("responsibility_snapshot", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("evaluation_events", "responsibility_snapshot")
