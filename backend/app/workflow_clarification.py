"""Durable work-scoped clarification backed by existing approved task references."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session, load_only

from app.access import db_role_names
from app.department_authorization import authorize_reference_document
from app.models import ReferenceDocument, RoleName, TaskVersionReference, User, WorkflowClarification, utc_now


class ClarificationAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    task_version_id: int = Field(gt=0)
    reference_id: int = Field(gt=0)
    reference_version: int = Field(gt=0)
    basis: Literal["objective", "output"]


class ClarificationReview(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    decision: Literal["approve", "reject"]


_CATEGORIES = {"objective": {"creative_brief"}, "output": {"approved_copy", "quality_standard"}}


def admin_for_review(db: Session, tenant_id: int, user_id: int | None) -> User | None:
    user = db.get(User, user_id, populate_existing=True) if user_id else None
    if user is None or not user.is_active:
        return None
    if not db_role_names(user, db, tenant_id).intersection({RoleName.ADMIN.value, RoleName.MEKANIC.value}):
        return None
    return user


def reference_proof(db: Session, tenant_id: int, actor: User, candidate: dict, answer: dict) -> dict | None:
    """Check structured reference purpose, exact task attachment and live authority."""
    if answer["task_version_id"] != candidate["task_version_id"]:
        return None
    document = db.query(ReferenceDocument).options(load_only(
        ReferenceDocument.id, ReferenceDocument.tenant_id, ReferenceDocument.department_id,
        ReferenceDocument.permission_revision, ReferenceDocument.subrole, ReferenceDocument.category,
        ReferenceDocument.version,
    )).filter_by(
        tenant_id=tenant_id, id=answer["reference_id"], version=answer["reference_version"],
        approval_status="approved",
    ).populate_existing().first()
    if document is None or document.category not in _CATEGORIES[answer["basis"]]:
        return None
    if document.subrole not in {"all", candidate["role_id"]}:
        return None
    link = db.query(TaskVersionReference).filter_by(
        tenant_id=tenant_id, task_version_id=candidate["task_version_id"],
        reference_id=document.id, reference_version=document.version,
    ).populate_existing().first()
    if link is None or not authorize_reference_document(
        db, user=actor, tenant_id=tenant_id, document=document, operation="read",
        requested_subrole=candidate["role_id"],
    ).allowed:
        return None
    return {
        "task_version_id": link.task_version_id, "reference_id": document.id, "reference_version": document.version,
        "basis": answer["basis"], "permission_revision": document.permission_revision,
    }


def invalidate_clarification(row: WorkflowClarification) -> None:
    row.status = "invalidated"
    row.answer_json = None
    row.answered_by_id = None
    row.reviewed_by_id = None
    row.updated_at = utc_now()
