"""Add versioned tenant and global professional responsibilities."""

from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op


revision = "0012_professional_responsibilities"
down_revision = "0011_professional_role_registry"
branch_labels = None
depends_on = None


def _responsibility_id(scope: str, role_id: str, tenant_id: int | None) -> str:
    return str(uuid5(NAMESPACE_URL, f"kalai:legacy-responsibility:{scope}:{tenant_id}:{role_id}"))


def _insert_legacy_responsibility(
    connection,
    *,
    responsibility_id: str,
    role_id: str,
    tenant_id: int | None,
    description: str,
    source_template_id: str | None = None,
) -> None:
    if not description.strip() and source_template_id is None:
        return
    connection.execute(
        sa.text(
            "INSERT INTO professional_responsibilities "
            "(id, professional_role_id, tenant_id, source_template_responsibility_id, created_at) "
            "VALUES (:id, :role_id, :tenant_id, :source_template_id, CURRENT_TIMESTAMP)"
        ),
        {
            "id": responsibility_id,
            "role_id": role_id,
            "tenant_id": tenant_id,
            "source_template_id": source_template_id,
        },
    )
    insert_version = sa.text(
        "INSERT INTO professional_responsibility_versions "
        "(responsibility_id, version, title, description, classification, priority, "
        "requirement_level, expected_outcomes, applicable_conditions, is_active, is_current, created_at) "
        "VALUES (:responsibility_id, 1, 'Legacy role guidance', :description, "
        "'legacy_guidance', 50, 'advisory', :outcomes, :conditions, :is_active, TRUE, CURRENT_TIMESTAMP)"
    ).bindparams(
        sa.bindparam("outcomes", type_=sa.JSON()),
        sa.bindparam("conditions", type_=sa.JSON()),
    )
    connection.execute(
        insert_version,
        {
            "responsibility_id": responsibility_id,
            "description": description,
            "outcomes": [],
            "conditions": [],
            "is_active": bool(description.strip()),
        },
    )


def upgrade() -> None:
    op.create_table(
        "professional_responsibilities",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("professional_role_id", sa.String(length=36), sa.ForeignKey("professional_roles.id"), nullable=False),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=True),
        sa.Column(
            "source_template_responsibility_id",
            sa.String(length=36),
            sa.ForeignKey("professional_responsibilities.id"),
            nullable=True,
        ),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index(
        "ix_professional_responsibilities_owner_role",
        "professional_responsibilities",
        ["tenant_id", "professional_role_id"],
    )
    op.create_index(
        "uq_professional_responsibilities_tenant_template",
        "professional_responsibilities",
        ["tenant_id", "source_template_responsibility_id"],
        unique=True,
        sqlite_where=sa.text("source_template_responsibility_id IS NOT NULL"),
        postgresql_where=sa.text("source_template_responsibility_id IS NOT NULL"),
    )
    op.create_table(
        "professional_responsibility_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "responsibility_id",
            sa.String(length=36),
            sa.ForeignKey("professional_responsibilities.id"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("classification", sa.String(length=80), nullable=False, server_default="general"),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("requirement_level", sa.String(length=20), nullable=False, server_default="advisory"),
        sa.Column("expected_outcomes", sa.JSON(), nullable=False),
        sa.Column("applicable_conditions", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("responsibility_id", "version", name="uq_professional_responsibility_version"),
        sa.CheckConstraint("priority >= 0 AND priority <= 100", name="ck_responsibility_priority"),
        sa.CheckConstraint(
            "requirement_level IN ('mandatory', 'advisory')",
            name="ck_responsibility_requirement_level",
        ),
    )
    op.create_index(
        "uq_professional_responsibility_current_version",
        "professional_responsibility_versions",
        ["responsibility_id"],
        unique=True,
        sqlite_where=sa.text("is_current = 1"),
        postgresql_where=sa.text("is_current"),
    )
    op.create_table(
        "professional_responsibility_references",
        sa.Column(
            "version_id",
            sa.Integer(),
            sa.ForeignKey("professional_responsibility_versions.id"),
            primary_key=True,
        ),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("reference_id", sa.Integer(), primary_key=True),
        sa.Column("reference_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reference_id"],
            ["reference_documents.tenant_id", "reference_documents.id"],
            name="fk_responsibility_reference_tenant_document",
        ),
    )

    connection = op.get_bind()
    global_roles = connection.execute(
        sa.text(
            "SELECT id, responsibilities FROM professional_roles "
            "WHERE scope = 'global'"
        )
    ).mappings().all()
    global_template_ids: dict[str, str] = {}
    for role in global_roles:
        legacy_text = role["responsibilities"] or ""
        if legacy_text.strip():
            template_id = _responsibility_id("global", role["id"], None)
            global_template_ids[role["id"]] = template_id
            _insert_legacy_responsibility(
                connection,
                responsibility_id=template_id,
                role_id=role["id"],
                tenant_id=None,
                description=legacy_text,
            )

    tenant_configs = connection.execute(
        sa.text(
            "SELECT tenant_id, professional_role_id, responsibilities "
            "FROM tenant_professional_role_configs"
        )
    ).mappings().all()
    for config in tenant_configs:
        role_id = config["professional_role_id"]
        legacy_text = config["responsibilities"] or ""
        template_id = global_template_ids.get(role_id)
        if not legacy_text.strip() and template_id is None:
            continue
        local_id = _responsibility_id("tenant", role_id, config["tenant_id"])
        _insert_legacy_responsibility(
            connection,
            responsibility_id=local_id,
            role_id=role_id,
            tenant_id=config["tenant_id"],
            description=legacy_text,
            source_template_id=template_id,
        )

    tenant_roles = connection.execute(
        sa.text(
            "SELECT id, tenant_id, responsibilities FROM professional_roles "
            "WHERE scope = 'tenant'"
        )
    ).mappings().all()
    for role in tenant_roles:
        legacy_text = role["responsibilities"] or ""
        if legacy_text.strip():
            local_id = _responsibility_id("tenant-role", role["id"], role["tenant_id"])
            _insert_legacy_responsibility(
                connection,
                responsibility_id=local_id,
                role_id=role["id"],
                tenant_id=role["tenant_id"],
                description=legacy_text,
            )


def downgrade() -> None:
    connection = op.get_bind()
    responsibility_count = connection.execute(
        sa.text("SELECT COUNT(*) FROM professional_responsibilities")
    ).scalar_one()
    if responsibility_count:
        raise RuntimeError(
            "Cannot downgrade while professional responsibilities exist; export or reconcile them first."
        )
    op.drop_table("professional_responsibility_references")
    op.drop_index(
        "uq_professional_responsibility_current_version",
        table_name="professional_responsibility_versions",
    )
    op.drop_table("professional_responsibility_versions")
    op.drop_index(
        "uq_professional_responsibilities_tenant_template",
        table_name="professional_responsibilities",
    )
    op.drop_index(
        "ix_professional_responsibilities_owner_role",
        table_name="professional_responsibilities",
    )
    op.drop_table("professional_responsibilities")
