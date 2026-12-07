"""Add controlled feedback and learning."""

from alembic import op
import sqlalchemy as sa

revision = "0032_phase8_learning"
down_revision = "0031_phase7_clarification"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('learning_policies',
    sa.Column('tenant_id', sa.Integer(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('notice_version', sa.String(length=40), nullable=False),
    sa.Column('retention_days', sa.Integer(), nullable=False),
    sa.Column('minimum_cases', sa.Integer(), nullable=False),
    sa.Column('minimum_holdout', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('tenant_id')
    )
    op.create_table('learning_candidates',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.Integer(), nullable=False),
    sa.Column('creator_id', sa.Integer(), nullable=False),
    sa.Column('scope_key', sa.String(length=64), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('target', sa.JSON(), nullable=False),
    sa.Column('state', sa.String(length=24), nullable=False),
    sa.Column('reason', sa.String(length=80), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['creator_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'fingerprint', name='uq_learning_candidate_fingerprint'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_learning_candidate_tenant_id')
    )
    op.create_index('ix_learning_candidate_tenant_scope', 'learning_candidates', ['tenant_id', 'scope_key', 'created_at'], unique=False)
    op.create_table('learning_shadow_runs',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.Integer(), nullable=False),
    sa.Column('candidate_id', sa.String(length=36), nullable=False),
    sa.Column('operator_id', sa.Integer(), nullable=False),
    sa.Column('baseline', sa.String(length=40), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('metrics', sa.JSON(), nullable=False),
    sa.Column('passed', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['operator_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['tenant_id', 'candidate_id'], ['learning_candidates.tenant_id', 'learning_candidates.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'fingerprint', name='uq_learning_shadow_fingerprint'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_learning_shadow_tenant_id')
    )
    op.create_table('learning_versions',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.Integer(), nullable=False),
    sa.Column('candidate_id', sa.String(length=36), nullable=False),
    sa.Column('run_id', sa.String(length=36), nullable=False),
    sa.Column('approver_id', sa.Integer(), nullable=False),
    sa.Column('scope_key', sa.String(length=64), nullable=False),
    sa.Column('state', sa.String(length=24), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('checksum', sa.String(length=64), nullable=False),
    sa.Column('rollout_percent', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['approver_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['tenant_id', 'candidate_id'], ['learning_candidates.tenant_id', 'learning_candidates.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id', 'run_id'], ['learning_shadow_runs.tenant_id', 'learning_shadow_runs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'run_id', name='uq_learning_version_run')
    )
    op.create_index('ix_learning_version_tenant_scope', 'learning_versions', ['tenant_id', 'scope_key', 'state'], unique=False)
    op.create_index("uq_learning_active_scope", "learning_versions", ["tenant_id", "scope_key"], unique=True,
                    sqlite_where=sa.text("state = 'active'"), postgresql_where=sa.text("state = 'active'"))
    op.create_table('feedback_events',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('tenant_id', sa.Integer(), nullable=False),
    sa.Column('actor_id', sa.Integer(), nullable=False),
    sa.Column('submission_id', sa.Integer(), nullable=False),
    sa.Column('revision_id', sa.Integer(), nullable=True),
    sa.Column('evaluation_id', sa.Integer(), nullable=True),
    sa.Column('manager_review_id', sa.Integer(), nullable=True),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('scope_key', sa.String(length=64), nullable=False),
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('provenance', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['evaluation_id'], ['evaluation_events.id'], ),
    sa.ForeignKeyConstraint(['manager_review_id'], ['evaluation_manager_reviews.id'], ),
    sa.ForeignKeyConstraint(['revision_id'], ['submission_revisions.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['submission_id'], ['submissions.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'fingerprint', name='uq_feedback_fingerprint'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_feedback_tenant_id')
    )
    op.create_index('ix_feedback_tenant_scope_created', 'feedback_events', ['tenant_id', 'scope_key', 'created_at', 'id'], unique=False)
    op.create_table('feedback_validations',
    sa.Column('tenant_id', sa.Integer(), nullable=False),
    sa.Column('feedback_id', sa.String(length=36), nullable=False),
    sa.Column('validator_id', sa.Integer(), nullable=False),
    sa.Column('state', sa.String(length=24), nullable=False),
    sa.Column('reason', sa.String(length=64), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'feedback_id'], ['feedback_events.tenant_id', 'feedback_events.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['validator_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('tenant_id', 'feedback_id')
    )
    op.create_table('learning_candidate_sources',
    sa.Column('tenant_id', sa.Integer(), nullable=False),
    sa.Column('candidate_id', sa.String(length=36), nullable=False),
    sa.Column('feedback_id', sa.String(length=36), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'candidate_id'], ['learning_candidates.tenant_id', 'learning_candidates.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id', 'feedback_id'], ['feedback_events.tenant_id', 'feedback_events.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('tenant_id', 'candidate_id', 'feedback_id')
    )
    op.create_index('ix_learning_source_tenant_feedback', 'learning_candidate_sources', ['tenant_id', 'feedback_id'], unique=False)
    op.create_table('learning_shadow_sources',
    sa.Column('tenant_id', sa.Integer(), nullable=False),
    sa.Column('run_id', sa.String(length=36), nullable=False),
    sa.Column('feedback_id', sa.String(length=36), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'feedback_id'], ['feedback_events.tenant_id', 'feedback_events.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id', 'run_id'], ['learning_shadow_runs.tenant_id', 'learning_shadow_runs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('tenant_id', 'run_id', 'feedback_id')
    )
    op.create_index('ix_learning_shadow_source_feedback', 'learning_shadow_sources', ['tenant_id', 'feedback_id'], unique=False)
    if op.get_bind().dialect.name == "sqlite":
        op.execute(
            "CREATE TRIGGER feedback_events_no_update BEFORE UPDATE ON feedback_events "
            "BEGIN SELECT RAISE(ABORT, 'feedback events are immutable'); END"
        )
    elif op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE FUNCTION reject_feedback_update() RETURNS trigger AS $$ "
            "BEGIN RAISE EXCEPTION 'feedback events are immutable'; END; $$ LANGUAGE plpgsql"
        )
        op.execute(
            "CREATE TRIGGER feedback_events_no_update BEFORE UPDATE ON feedback_events "
            "FOR EACH ROW EXECUTE FUNCTION reject_feedback_update()"
        )


def downgrade() -> None:
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT COUNT(*) FROM integrity_recovery_runs")).scalar_one():
        raise RuntimeError("Cannot downgrade recovery preservation schema after a recovery run.")
    for table in ("learning_policies", "feedback_events", "learning_candidates", "learning_shadow_runs", "learning_versions"):
        if connection.execute(sa.text(f"SELECT COUNT(*) FROM {table}")).scalar_one():
            raise RuntimeError("Cannot downgrade after controlled learning history exists.")
    op.drop_index('ix_learning_shadow_source_feedback', table_name='learning_shadow_sources')
    op.drop_table('learning_shadow_sources')
    op.drop_index('ix_learning_source_tenant_feedback', table_name='learning_candidate_sources')
    op.drop_table('learning_candidate_sources')
    op.drop_table('feedback_validations')
    op.drop_index('ix_feedback_tenant_scope_created', table_name='feedback_events')
    op.drop_table('feedback_events')
    if connection.dialect.name == "postgresql":
        op.execute("DROP FUNCTION reject_feedback_update()")
    op.drop_index("uq_learning_active_scope", table_name="learning_versions")
    op.drop_index('ix_learning_version_tenant_scope', table_name='learning_versions')
    op.drop_table('learning_versions')
    op.drop_table('learning_shadow_runs')
    op.drop_index('ix_learning_candidate_tenant_scope', table_name='learning_candidates')
    op.drop_table('learning_candidates')
    op.drop_table('learning_policies')
