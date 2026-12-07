"""Store versioned, chunked reference embeddings."""

import sqlalchemy as sa
from alembic import op

revision = "0009_versioned_reference_chunks"
down_revision = "0008_reference_embeddings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reference_chunks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column(
            "reference_id",
            sa.Integer(),
            sa.ForeignKey("reference_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("document_version", sa.Integer(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
        sa.Column("embedding_version", sa.String(length=80), nullable=True),
        sa.Column("embedding_dimensions", sa.Integer(), nullable=True),
        sa.Column("embedding_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "reference_id",
            "document_version",
            "chunk_index",
            name="uq_reference_chunk_version_index",
        ),
    )
    op.create_index("ix_reference_chunks_id", "reference_chunks", ["id"])
    op.create_index(
        "ix_reference_chunks_tenant_reference_version",
        "reference_chunks",
        ["tenant_id", "reference_id", "document_version"],
    )
    op.create_index(
        "ix_reference_chunks_model_dimensions",
        "reference_chunks",
        ["embedding_model", "embedding_version", "embedding_dimensions"],
    )
    with op.batch_alter_table("reference_documents") as batch_op:
        batch_op.drop_column("embedding_json")


def downgrade() -> None:
    with op.batch_alter_table("reference_documents") as batch_op:
        batch_op.add_column(sa.Column("embedding_json", sa.JSON(), nullable=True))
    op.drop_index("ix_reference_chunks_model_dimensions", table_name="reference_chunks")
    op.drop_index("ix_reference_chunks_tenant_reference_version", table_name="reference_chunks")
    op.drop_index("ix_reference_chunks_id", table_name="reference_chunks")
    op.drop_table("reference_chunks")
