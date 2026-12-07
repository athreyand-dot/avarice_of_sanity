"""Add a database-backed professional-role registry without rewriting legacy values."""

import json

import sqlalchemy as sa
from alembic import op

revision = "0011_professional_role_registry"
down_revision = "0010_product_identity"
branch_labels = None
depends_on = None

BUILTINS = (
    ("copywriter", "Copywriter", "copywriting"),
    ("influencer_reachout", "Influencer Reachout", "general"),
    ("media_buying", "Media Buying", "general"),
    ("creative_generation", "Creative Generation", "general"),
    ("creative_strategy", "Creative Strategy", "general"),
    ("ad_analyst", "Ad Analyst", "general"),
)
SPECIAL_VALUES = {"all", "unassigned"}


def _record_issue(connection, source_table, source_id, tenant_id, value, reason):
    connection.execute(
        sa.text(
            "INSERT INTO professional_role_migration_issues "
            "(source_table, source_id, tenant_id, legacy_value, reason, created_at) "
            "VALUES (:table, :source_id, :tenant_id, :value, :reason, CURRENT_TIMESTAMP)"
        ),
        {
            "table": source_table,
            "source_id": str(source_id),
            "tenant_id": tenant_id,
            "value": json.dumps(value, ensure_ascii=True, sort_keys=True, default=str),
            "reason": reason,
        },
    )


def _reconcile_legacy_values(connection):
    known = {item[0] for item in BUILTINS} | SPECIAL_VALUES

    memberships = connection.execute(
        sa.text("SELECT id, tenant_id, subroles FROM memberships")
    ).mappings()
    for row in memberships:
        values = row["subroles"]
        if isinstance(values, str):
            try:
                values = json.loads(values)
            except (TypeError, ValueError):
                _record_issue(connection, "memberships", row["id"], row["tenant_id"], values, "malformed_json")
                continue
        if not isinstance(values, list):
            _record_issue(connection, "memberships", row["id"], row["tenant_id"], values, "expected_role_list")
            continue
        for value in values:
            if not isinstance(value, str) or not value:
                _record_issue(connection, "memberships", row["id"], row["tenant_id"], value, "malformed_role_value")
            elif value not in known:
                _record_issue(connection, "memberships", row["id"], row["tenant_id"], value, "unknown_legacy_role")

    for table in ("rubric_versions", "reference_documents", "evaluation_events", "behavioral_memories"):
        rows = connection.execute(
            sa.text(f"SELECT id, tenant_id, subrole FROM {table}")
        ).mappings()
        for row in rows:
            value = row["subrole"]
            if not isinstance(value, str) or not value:
                _record_issue(connection, table, row["id"], row["tenant_id"], value, "malformed_role_value")
            elif value not in known:
                _record_issue(connection, table, row["id"], row["tenant_id"], value, "unknown_legacy_role")

    rows = connection.execute(
        sa.text(
            "SELECT id, tenant_id, subrole, assigned_manager_subrole "
            "FROM copywriting_pilot_configs"
        )
    ).mappings()
    for row in rows:
        for column in ("subrole", "assigned_manager_subrole"):
            value = row[column]
            if not isinstance(value, str) or not value:
                _record_issue(connection, "copywriting_pilot_configs", row["id"], row["tenant_id"], value, "malformed_role_value")
            elif value not in known:
                _record_issue(connection, "copywriting_pilot_configs", row["id"], row["tenant_id"], value, "unknown_legacy_role")


def upgrade() -> None:
    op.create_table(
        "professional_roles",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("responsibilities", sa.Text(), nullable=False, server_default=""),
        sa.Column("scope", sa.String(length=20), nullable=False),
        sa.Column("evaluator_type", sa.String(length=30), nullable=False, server_default="general"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("scope IN ('global', 'tenant')", name="ck_professional_role_scope"),
        sa.CheckConstraint(
            "(scope = 'global' AND tenant_id IS NULL) OR (scope = 'tenant' AND tenant_id IS NOT NULL)",
            name="ck_professional_role_scope_tenant",
        ),
    )
    op.create_index("ix_professional_roles_tenant_active", "professional_roles", ["tenant_id", "is_active"])
    op.create_index(
        "uq_professional_roles_global_name",
        "professional_roles",
        ["name"],
        unique=True,
        sqlite_where=sa.text("scope = 'global'"),
        postgresql_where=sa.text("scope = 'global'"),
    )
    op.create_index(
        "uq_professional_roles_tenant_name",
        "professional_roles",
        ["tenant_id", "name"],
        unique=True,
        sqlite_where=sa.text("scope = 'tenant'"),
        postgresql_where=sa.text("scope = 'tenant'"),
    )
    op.create_table(
        "tenant_professional_role_configs",
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("professional_role_id", sa.String(length=36), sa.ForeignKey("professional_roles.id"), primary_key=True),
        sa.Column("responsibilities", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "professional_role_migration_issues",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_table", sa.String(length=80), nullable=False),
        sa.Column("source_id", sa.String(length=120), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=True),
        sa.Column("legacy_value", sa.Text(), nullable=False),
        sa.Column("reason", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.add_column(
        "evaluation_events",
        sa.Column("professional_role_name", sa.String(length=120), nullable=True),
    )
    op.add_column(
        "evaluation_events",
        sa.Column("professional_role_responsibilities", sa.Text(), nullable=True),
    )
    connection = op.get_bind()
    for role_id, name, evaluator_type in BUILTINS:
        connection.execute(
            sa.text(
                "INSERT INTO professional_roles "
                "(id, tenant_id, name, description, responsibilities, scope, evaluator_type, is_active, created_at, updated_at) "
                "VALUES (:id, NULL, :name, '', '', 'global', :evaluator, TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"id": role_id, "name": name, "evaluator": evaluator_type},
        )
    tenant_ids = connection.execute(sa.text("SELECT id FROM tenants")).scalars()
    for tenant_id in tenant_ids:
        for role_id, _name, _evaluator_type in BUILTINS:
            connection.execute(
                sa.text(
                    "INSERT INTO tenant_professional_role_configs "
                    "(tenant_id, professional_role_id, responsibilities, is_enabled, updated_at) "
                    "VALUES (:tenant_id, :role_id, '', TRUE, CURRENT_TIMESTAMP)"
                ),
                {"tenant_id": tenant_id, "role_id": role_id},
            )
    dialect = connection.dialect.name
    if dialect == "sqlite":
        connection.execute(sa.text("DROP TRIGGER IF EXISTS evaluation_events_no_update"))
    elif dialect == "postgresql":
        connection.execute(sa.text("DROP TRIGGER IF EXISTS evaluation_events_no_update ON evaluation_events"))
    connection.execute(
        sa.text(
            "UPDATE evaluation_events "
            "SET professional_role_name = COALESCE("
            "(SELECT name FROM professional_roles WHERE professional_roles.id = evaluation_events.subrole), "
            "evaluation_events.subrole) "
            "WHERE subrole NOT IN ('all', 'unassigned')"
        )
    )
    if dialect == "sqlite":
        connection.execute(
            sa.text(
                "CREATE TRIGGER evaluation_events_no_update "
                "BEFORE UPDATE ON evaluation_events "
                "BEGIN SELECT RAISE(ABORT, 'evaluation events are immutable'); END"
            )
        )
    elif dialect == "postgresql":
        connection.execute(
            sa.text(
                "CREATE TRIGGER evaluation_events_no_update "
                "BEFORE UPDATE OR DELETE ON evaluation_events "
                "FOR EACH ROW EXECUTE FUNCTION prevent_evaluation_event_mutation()"
            )
        )
    _reconcile_legacy_values(connection)


def downgrade() -> None:
    connection = op.get_bind()
    custom_roles = connection.execute(
        sa.text("SELECT COUNT(*) FROM professional_roles WHERE id NOT IN ('copywriter', 'influencer_reachout', 'media_buying', 'creative_generation', 'creative_strategy', 'ad_analyst')")
    ).scalar_one()
    if custom_roles:
        raise RuntimeError("Cannot downgrade while custom professional roles exist; export or reconcile them first.")
    op.drop_column("evaluation_events", "professional_role_responsibilities")
    op.drop_column("evaluation_events", "professional_role_name")
    op.drop_table("professional_role_migration_issues")
    op.drop_table("tenant_professional_role_configs")
    op.drop_index("uq_professional_roles_tenant_name", table_name="professional_roles")
    op.drop_index("uq_professional_roles_global_name", table_name="professional_roles")
    op.drop_index("ix_professional_roles_tenant_active", table_name="professional_roles")
    op.drop_table("professional_roles")
