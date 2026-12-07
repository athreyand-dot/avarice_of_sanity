"""Add organizational document grounding persistence."""

import sqlalchemy as sa
from alembic import op


revision = "0019_phase54_organizational_knowledge_grounding"
down_revision = "0018_phase53_configuration_proposals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "onboarding_documents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("file_id", sa.Integer(), sa.ForeignKey("uploaded_files.id"), nullable=False),
        sa.Column("reference_id", sa.Integer(), sa.ForeignKey("reference_documents.id"), nullable=True),
        sa.Column("reference_version", sa.Integer(), nullable=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("modality", sa.String(20), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("upload_actor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("upload_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("extraction_status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("extraction_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("approval_status", sa.String(30), nullable=False, server_default="unapproved"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("session_id", "file_id", name="uq_onboarding_document_session_file"),
        sa.CheckConstraint(
            "extraction_status IN ('pending', 'extracting', 'extracted', 'partial', 'failed', 'not_applicable', 'skipped')",
            name="ck_onboarding_document_extraction_status",
        ),
        sa.CheckConstraint(
            "approval_status IN ('unapproved', 'pending', 'approved', 'rejected', 'revoked', 'superseded')",
            name="ck_onboarding_document_approval_status",
        ),
    )
    op.create_index(
        "ix_onboarding_documents_tenant_session",
        "onboarding_documents",
        ["tenant_id", "session_id"],
    )

    op.create_table(
        "onboarding_extracted_claims",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("onboarding_documents.id"), nullable=False),
        sa.Column("claim_identity", sa.String(36), nullable=False),
        sa.Column("claim_content", sa.Text(), nullable=False),
        sa.Column("source_file_id", sa.Integer(), sa.ForeignKey("uploaded_files.id"), nullable=False),
        sa.Column("source_reference_id", sa.Integer(), sa.ForeignKey("reference_documents.id"), nullable=True),
        sa.Column("source_version", sa.Integer(), nullable=True),
        sa.Column("exact_excerpt", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("origin", sa.String(20), nullable=False, server_default="document"),
        sa.Column("verification_state", sa.String(20), nullable=False, server_default="unverified"),
        sa.Column("authority_state", sa.String(20), nullable=False, server_default="non_authoritative"),
        sa.Column("extraction_actor", sa.String(80), nullable=False),
        sa.Column("extracted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("supersedes_claim_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "verification_state IN ('unverified', 'confirmed', 'disputed')",
            name="ck_onboarding_extracted_claim_verification",
        ),
        sa.CheckConstraint(
            "authority_state IN ('non_authoritative', 'approved', 'revoked')",
            name="ck_onboarding_extracted_claim_authority",
        ),
    )
    op.create_index(
        "ix_onboarding_extracted_claims_tenant_session",
        "onboarding_extracted_claims",
        ["tenant_id", "session_id"],
    )

    op.create_table(
        "organizational_grounding_operations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("onboarding_sessions.id"), nullable=False),
        sa.Column("proposal_id", sa.String(36), sa.ForeignKey("configuration_proposals.id"), nullable=False),
        sa.Column("proposal_version", sa.Integer(), nullable=False),
        sa.Column("context_version", sa.Integer(), nullable=False),
        sa.Column("grounding_fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="current"),
        sa.Column("states_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("conflicts_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("unresolved_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("instrumentation_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("source_snapshot_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("stale_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "proposal_id",
            "grounding_fingerprint",
            name="uq_grounding_proposal_fingerprint",
        ),
        sa.CheckConstraint(
            "status IN ('current', 'stale', 'superseded')",
            name="ck_grounding_operation_status",
        ),
    )
    op.create_index(
        "ix_grounding_operations_tenant_session",
        "organizational_grounding_operations",
        ["tenant_id", "session_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_grounding_operations_tenant_session", table_name="organizational_grounding_operations")
    op.drop_table("organizational_grounding_operations")
    op.drop_index("ix_onboarding_extracted_claims_tenant_session", table_name="onboarding_extracted_claims")
    op.drop_table("onboarding_extracted_claims")
    op.drop_index("ix_onboarding_documents_tenant_session", table_name="onboarding_documents")
    op.drop_table("onboarding_documents")
