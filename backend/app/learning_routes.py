"""Authenticated, selected-tenant feedback and learning controls."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy.orm import Session

from app import feedback, learning
from app.adaptive_retrieval import build_retrieval_plan, retrieve_adaptively
from app.database import get_db
from app.deps import get_accessible_tenant_id, get_current_user
from app.learning_models import FeedbackEvent, LearningCandidate, LearningShadowRun, LearningVersion
from app.models import HostFeedbackEvent, TaskDefinition, User

router = APIRouter(prefix="/api/learning", tags=["Controlled learning"])
Database = Annotated[Session, Depends(get_db)]
PageSize = Annotated[int, Query(ge=1, le=50)]


def selected_actor(
    user: Annotated[User, Depends(get_current_user)],
    tenant_id: Annotated[int, Depends(get_accessible_tenant_id)],
) -> feedback.LearningActor:
    return feedback.LearningActor(user, tenant_id)


Actor = Annotated[feedback.LearningActor, Depends(selected_actor)]


@router.get("/policy")
def read_policy(db: Database, actor: Actor):
    feedback.require_admin(db, actor)
    policy, _ = feedback.policies(db, actor.tenant_id)
    return feedback.policy_view(policy)


@router.put("/policy")
def change_policy(payload: feedback.PolicyInput, db: Database, actor: Actor):
    return feedback.configure_policy(db, actor, payload)


@router.get("/notice")
def read_notice(db: Database, actor: Actor):
    policy, settings = feedback.policies(db, actor.tenant_id)
    enrolled = bool(
        policy and policy.enabled and settings.get("enabled") and settings.get("submitted_work_enabled")
        and settings.get("notice_delivered") and actor.user.id in settings.get("employee_ids", [])
        and feedback.member(db, actor.tenant_id, actor.user.id)
    )
    return {"enrolled": enrolled, "retention_days": policy.retention_days if enrolled else None,
            "notice_version": policy.notice_version if enrolled else None}


@router.post("/feedback")
def submit_feedback(payload: feedback.FeedbackInput, db: Database, actor: Actor):
    return feedback.record_feedback(db, actor, payload)


def admin_page(db, actor, model, after, limit):
    feedback.require_admin(db, actor)
    policy, settings = feedback.active_policy(db, actor.tenant_id)
    query = db.query(model).filter_by(tenant_id=actor.tenant_id)
    if after is not None:
        query = query.filter(model.id > str(after))
    rows = query.order_by(model.id).limit(limit + 1).all()
    return rows[:limit], rows[limit - 1].id if len(rows) > limit else None, policy, settings


@router.get("/feedback")
def read_feedback_page(db: Database, actor: Actor, limit: PageSize = 25, after: UUID | None = None):
    rows, cursor, policy, settings = admin_page(db, actor, FeedbackEvent, after, limit)
    return {"items": [
        learning.event_view(row, learning.validation_for(db, row)) for row in rows
        if learning.can_inspect(db, actor, row) and feedback.current_event(db, row, policy, settings)
    ], "next": cursor}


@router.get("/feedback/{feedback_id}")
def read_feedback(feedback_id: UUID, db: Database, actor: Actor):
    feedback.require_admin(db, actor)
    policy, settings = feedback.active_policy(db, actor.tenant_id)
    row = learning.get_scoped(db, FeedbackEvent, actor.tenant_id, str(feedback_id))
    if not learning.can_inspect(db, actor, row) or not feedback.current_event(db, row, policy, settings):
        raise HTTPException(404, "Feedback unavailable")
    return learning.event_view(row, learning.validation_for(db, row))


@router.delete("/feedback/{feedback_id}", status_code=204)
def remove_feedback(feedback_id: UUID, db: Database, actor: Actor):
    feedback.policies(db, actor.tenant_id, lock=True)
    row = learning.get_scoped(db, FeedbackEvent, actor.tenant_id, str(feedback_id))
    membership = feedback.member(db, actor.tenant_id, actor.user.id)
    if not membership or (
        row.actor_id != actor.user.id and not (
            feedback.is_admin(db, actor.tenant_id, actor.user.id) and learning.can_inspect(db, actor, row)
        )
    ):
        raise HTTPException(404, "Feedback unavailable")
    learning.erase_feedback(db, row)
    feedback.audit(db, actor, "feedback_deleted", {"count": 1})
    db.commit()


@router.post("/feedback/{feedback_id}/validate")
def review_feedback(feedback_id: UUID, payload: learning.ValidationInput, db: Database, actor: Actor):
    return learning.validate_feedback(db, actor, str(feedback_id), payload)


@router.post("/candidates")
def propose_candidate(payload: learning.CandidateInput, db: Database, actor: Actor):
    return learning.create_candidate(db, actor, payload)


@router.post("/patterns/{feedback_id}")
def assess_corrections(feedback_id: UUID, db: Database, actor: Actor):
    return learning.correction_patterns(db, actor, str(feedback_id))


@router.get("/candidates")
def read_candidates(db: Database, actor: Actor, limit: PageSize = 25, after: UUID | None = None):
    rows, cursor, policy, settings = admin_page(db, actor, LearningCandidate, after, limit)
    return {"items": [
        learning.candidate_view(db, actor, row, policy, settings) for row in rows
        if (sources := learning.source_rows(db, row)) and all(learning.can_inspect(db, actor, item) for item in sources)
    ], "next": cursor}


@router.post("/candidates/{candidate_id}/submit-shadow")
def shadow_candidate(candidate_id: UUID, payload: learning.ShadowInput, db: Database, actor: Actor):
    return learning.evaluate_shadow(db, actor, str(candidate_id), payload)


@router.post("/candidates/{candidate_id}/approve")
def decide_candidate(candidate_id: UUID, payload: learning.Decision, db: Database, actor: Actor):
    return learning.decide_candidate(db, actor, str(candidate_id), payload)


@router.get("/versions")
def read_versions(db: Database, actor: Actor, limit: PageSize = 25, after: UUID | None = None):
    rows, cursor, policy, settings = admin_page(db, actor, LearningVersion, after, limit)
    items = []
    for row in rows:
        candidate = learning.get_scoped(db, LearningCandidate, actor.tenant_id, row.candidate_id)
        run = learning.get_scoped(db, LearningShadowRun, actor.tenant_id, row.run_id)
        sources = learning.source_rows(db, candidate) + learning.heldout_rows(db, run)
        if sources and all(learning.can_inspect(db, actor, item) for item in sources):
            current = learning.current_version(db, row, policy, settings)
            items.append({**learning.version_view(row), "source_current": current, "shadow": learning.run_view(run)})
    return {"items": items, "next": cursor}


@router.post("/versions/{version_id}/{action}")
def change_version(
    version_id: UUID, action: Literal["activate", "suspend", "rollback"],
    payload: learning.Transition, db: Database, actor: Actor,
):
    return learning.transition_version(db, actor, str(version_id), action, payload)


@router.post("/purge")
def purge_feedback(db: Database, actor: Actor, limit: PageSize = 25, after: UUID | None = None):
    return learning.purge(db, actor, limit, str(after) if after is not None else None)


@router.post("/monitor")
def monitor_versions(db: Database, actor: Actor, limit: PageSize = 25, after: UUID | None = None):
    return learning.monitor(db, actor, limit, str(after) if after is not None else None)


@router.get("/host-feedback")
def read_host_feedback(db: Database, actor: Actor, limit: PageSize = 25, after: UUID | None = None):
    from datetime import timedelta
    from app.models import utc_now

    feedback.require_admin(db, actor)
    policy, settings = feedback.policies(db, actor.tenant_id)
    if (
        not policy or not policy.enabled or not settings.get("enabled")
        or not settings.get("submitted_work_enabled") or not settings.get("notice_delivered")
    ):
        return {"items": [], "next": None}
    cutoff = utc_now() - timedelta(days=policy.retention_days)
    enrolled = set(settings.get("employee_ids", []))
    admin_depts = set(feedback.departments(db, actor.tenant_id, actor.user.id))
    query = db.query(HostFeedbackEvent).filter(
        HostFeedbackEvent.tenant_id == actor.tenant_id,
        HostFeedbackEvent.created_at > cutoff,
    )
    if after is not None:
        query = query.filter(HostFeedbackEvent.id > str(after))
    rows = query.order_by(HostFeedbackEvent.id).limit(limit + 1).all()
    items = []
    for row in rows[:limit]:
        if row.actor_id not in enrolled:
            continue
        owner_depts = feedback.departments(db, actor.tenant_id, row.actor_id)
        if len(owner_depts) > 1 or (owner_depts and owner_depts[0] not in admin_depts):
            continue
        items.append({
            "id": row.id, "kind": row.kind, "work_id": row.work_id, "work_revision": row.work_revision,
            "operation_id": row.operation_id, "guidance_event_id": row.guidance_event_id,
            "finding_id": row.finding_id, "task_definition_id": row.task_definition_id,
            "task_version_id": row.task_version_id, "role_id": row.role_id,
            "application_id": row.application_id, "mapping_id": row.mapping_id,
            "created_at": row.created_at, "provenance": row.provenance,
        })
    return {"items": items, "next": rows[limit - 1].id if len(rows) > limit else None}


class ReferenceSearch(feedback.StrictInput):
    submission_id: int = Field(gt=0)
    revision_id: int | None = Field(default=None, gt=0)
    evaluation_id: int | None = Field(default=None, gt=0)
    query: str = Field(min_length=1, max_length=1000)


@router.post("/reference-guidance")
def retrieve_guidance_references(payload: ReferenceSearch, db: Database, actor: Actor):
    policy, settings = feedback.active_policy(db, actor.tenant_id)
    proof = feedback.resolve_feedback(
        db, actor.tenant_id, actor.user, policy, settings,
        feedback.FeedbackInput(kind="employee_correction", **payload.model_dump(exclude={"query"})),
    )
    if proof is None:
        raise HTTPException(404, "Current authorized work evidence is unavailable")
    scope = proof["scope"]
    preferred = learning.preferred_reference(db, actor, scope)
    query_policy = learning.active_scoped_policy(db, actor, scope, "retrieval_query_template")
    task_key = db.query(TaskDefinition.key).filter_by(id=scope["task_id"], tenant_id=actor.tenant_id).scalar()
    plan_context = {"brand": scope["brand"], "task_type": task_key}
    if query_policy is not None:
        plan_context["task_objective"] = f"query_template:{query_policy[0]['query_fingerprint'][:16]}"
    plan = build_retrieval_plan(
        tenant_id=actor.tenant_id, subrole=scope["role_id"], requesting_user_id=actor.user.id,
        submission_text=payload.query, context=plan_context,
        product_id=scope["product_id"],
        work_type=scope["modality"],
    )
    found = retrieve_adaptively(db, plan=plan, preferred_reference_id=preferred[0][0] if preferred else None)
    if preferred or query_policy:
        feedback.clear_session_cache(db)
        if preferred and learning.preferred_reference(db, actor, scope) != preferred:
            raise HTTPException(409, "Learning source changed during retrieval")
        if query_policy and learning.active_scoped_policy(db, actor, scope, "retrieval_query_template") != query_policy:
            raise HTTPException(409, "Learning source changed during retrieval")
    result = [
        {"reference_id": match["document"].id, "version": match["document"].version,
         "chunk_id": match["chunk"].id, "category": match["document"].category}
        for match in found.matches
    ]
    db.commit()
    return {
        "references": result,
        "query_template_applied": query_policy[0]["query_fingerprint"] if query_policy else None,
        "provider_invocations": 0,
    }
