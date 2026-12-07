"""Store assigned manager subrole independently from the pilot subrole."""

import sqlalchemy as sa
from alembic import op

revision = "0007_independent_manager_subrole"
down_revision = "0006_copywriting_evaluation_pilot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "copywriting_pilot_configs",
        sa.Column(
            "assigned_manager_subrole",
            sa.String(length=40),
            nullable=False,
            server_default="copywriter",
        ),
    )
    op.execute(
        "UPDATE copywriting_pilot_configs "
        "SET assigned_manager_subrole = subrole"
    )


def downgrade() -> None:
    op.drop_column("copywriting_pilot_configs", "assigned_manager_subrole")
