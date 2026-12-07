"""Index report and retrieval paths; cache recurring issue counts."""

import json

import sqlalchemy as sa
from alembic import op

revision = "0004_phase6_optimization"
down_revision = "0003_image_reviews"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_submissions_tenant_created",
        "submissions",
        ["tenant_id", "created_at"],
    )
    op.create_index(
        "ix_submissions_tenant_user_created",
        "submissions",
        ["tenant_id", "user_id", "created_at"],
    )
    op.create_index(
        "ix_submission_revisions_submission_created",
        "submission_revisions",
        ["submission_id", "created_at"],
    )
    op.create_index(
        "ix_uploaded_files_tenant_user",
        "uploaded_files",
        ["tenant_id", "user_id"],
    )
    op.create_index(
        "ix_audit_logs_tenant_created",
        "audit_logs",
        ["tenant_id", "created_at"],
    )
    op.create_index(
        "ix_evaluation_events_tenant_created",
        "evaluation_events",
        ["tenant_id", "created_at"],
    )
    op.create_index(
        "ix_evaluation_events_tenant_submission_created",
        "evaluation_events",
        ["tenant_id", "submission_id", "created_at"],
    )
    op.add_column(
        "behavioral_memories",
        sa.Column(
            "issue_counts_json",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )

    connection = op.get_bind()
    memories = sa.table(
        "behavioral_memories",
        sa.column("id", sa.Integer()),
        sa.column("tenant_id", sa.Integer()),
        sa.column("user_id", sa.Integer()),
        sa.column("issue_counts_json", sa.JSON()),
    )
    events = sa.table(
        "evaluation_events",
        sa.column("tenant_id", sa.Integer()),
        sa.column("user_id", sa.Integer()),
        sa.column("result_json", sa.JSON()),
    )
    issue_counts: dict[tuple[int, int], dict[str, int]] = {}
    for row in connection.execute(
        sa.select(events.c.tenant_id, events.c.user_id, events.c.result_json)
    ):
        result = row.result_json
        if isinstance(result, str):
            result = json.loads(result)
        if not isinstance(result, dict) or not isinstance(result.get("criteria"), list):
            raise ValueError("Existing evaluation event contains invalid criteria JSON")
        counts = issue_counts.setdefault((row.tenant_id, row.user_id), {})
        for finding in result["criteria"]:
            if not isinstance(finding, dict):
                raise ValueError("Existing evaluation event contains an invalid criterion")
            key = finding.get("criterion_key")
            if finding.get("assessment") in {"partial", "needs_work"} and isinstance(key, str):
                counts[key] = counts.get(key, 0) + 1

    for memory in connection.execute(
        sa.select(memories.c.id, memories.c.tenant_id, memories.c.user_id)
    ):
        connection.execute(
            memories.update()
            .where(memories.c.id == memory.id)
            .values(issue_counts_json=issue_counts.get((memory.tenant_id, memory.user_id), {}))
        )


def downgrade() -> None:
    with op.batch_alter_table("behavioral_memories") as batch_op:
        batch_op.drop_column("issue_counts_json")
    op.drop_index("ix_evaluation_events_tenant_submission_created", table_name="evaluation_events")
    op.drop_index("ix_evaluation_events_tenant_created", table_name="evaluation_events")
    op.drop_index("ix_audit_logs_tenant_created", table_name="audit_logs")
    op.drop_index("ix_uploaded_files_tenant_user", table_name="uploaded_files")
    op.drop_index("ix_submission_revisions_submission_created", table_name="submission_revisions")
    op.drop_index("ix_submissions_tenant_user_created", table_name="submissions")
    op.drop_index("ix_submissions_tenant_created", table_name="submissions")
