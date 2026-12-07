"""Store local reference embeddings for vector retrieval."""

import sqlalchemy as sa
from alembic import op

revision = "0008_reference_embeddings"
down_revision = "0007_independent_manager_subrole"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("reference_documents") as batch_op:
        batch_op.add_column(sa.Column("embedding_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("reference_documents") as batch_op:
        batch_op.drop_column("embedding_json")
