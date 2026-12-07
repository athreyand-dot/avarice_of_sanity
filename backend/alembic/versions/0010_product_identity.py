"""Add tenant-scoped products and reference associations."""

import sqlalchemy as sa
from alembic import op

revision = "0010_product_identity"
down_revision = "0009_versioned_reference_chunks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("brand", sa.String(length=120), nullable=False),
        sa.Column("attributes_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_products_tenant_id"),
    )
    op.create_index("ix_products_id", "products", ["id"])
    op.create_index(
        "ix_products_tenant_brand_name",
        "products",
        ["tenant_id", "brand", "name"],
    )
    with op.batch_alter_table("reference_documents") as batch_op:
        batch_op.create_unique_constraint(
            "uq_reference_documents_tenant_id",
            ["tenant_id", "id"],
        )
    op.create_table(
        "reference_products",
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("reference_id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reference_id"],
            ["reference_documents.tenant_id", "reference_documents.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "tenant_id",
            "reference_id",
            "product_id",
            name="pk_reference_products",
        ),
    )
    op.create_index(
        "ix_reference_products_tenant_product",
        "reference_products",
        ["tenant_id", "product_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_reference_products_tenant_product",
        table_name="reference_products",
    )
    op.drop_table("reference_products")
    with op.batch_alter_table("reference_documents") as batch_op:
        batch_op.drop_constraint("uq_reference_documents_tenant_id", type_="unique")
    op.drop_index("ix_products_tenant_brand_name", table_name="products")
    op.drop_index("ix_products_id", table_name="products")
    op.drop_table("products")
