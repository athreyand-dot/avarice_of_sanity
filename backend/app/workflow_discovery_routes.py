from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app import workflow_discovery as discovery
from app.database import get_db
from app.deps import get_accessible_tenant_id, get_current_user
from app.models import User
from app.workflow_clarification import ClarificationAnswer, ClarificationReview
from app.workflow_context import WorkflowClaim, inspect_context, manage_clarification, verify_claim
from app.workflow_patterns import assess_pattern, list_patterns

router = APIRouter(prefix="/api/organizational/discovery", tags=["Workflow evidence discovery"])
Database = Annotated[Session, Depends(get_db)]
PageSize = Annotated[int, Query(ge=1, le=discovery.MAX_PAGE)]


def discovery_caller(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    tenant_id: Annotated[int, Depends(get_accessible_tenant_id)],
) -> discovery.DiscoveryCaller:
    return discovery.DiscoveryCaller(user.id, request.state.auth_session_jti, tenant_id)


Caller = Annotated[discovery.DiscoveryCaller, Depends(discovery_caller)]


@router.get("/policy")
def read_policy(db: Database, caller: Caller):
    return discovery.get_policy(db, caller)


@router.put("/policy")
def update_policy(payload: discovery.DiscoveryPolicyInput, db: Database, caller: Caller):
    return discovery.set_policy(db, caller, payload)


@router.get("/employee-notice")
def read_employee_notice(db: Database, caller: Caller):
    return discovery.employee_notice(db, caller)


@router.post("/run")
def run_discovery(payload: discovery.DiscoveryRunInput, db: Database, caller: Caller):
    return discovery.run_discovery(db, caller, payload)


@router.get("/status")
def read_status(db: Database, caller: Caller):
    return discovery.discovery_status(db, caller)


@router.get("/observations")
def read_observations(db: Database, caller: Caller, limit: PageSize = 25, after: UUID | None = None):
    return discovery.list_observations(db, caller, limit, after)


@router.post("/purge-work")
def purge_work(db: Database, caller: Caller, limit: PageSize = 25, after: UUID | None = None):
    return discovery.purge_work_observations(db, caller, limit, after)


@router.post("/patterns/{observation_id}")
def assess_work_pattern(observation_id: UUID, db: Database, caller: Caller):
    return assess_pattern(db, caller, observation_id)


@router.get("/patterns")
def inspect_work_patterns(db: Database, caller: Caller, after: UUID | None = None):
    return list_patterns(db, caller, after)


@router.get("/context/{observation_id}")
def inspect_work_context(observation_id: UUID, db: Database, caller: Caller):
    return inspect_context(db, caller, observation_id)


@router.post("/context/{observation_id}/clarifications")
def open_work_clarification(observation_id: UUID, db: Database, caller: Caller):
    return manage_clarification(db, caller, observation_id)


@router.put("/context/{observation_id}/clarifications/{question_id}/answer")
def answer_work_clarification(
    observation_id: UUID, question_id: UUID, payload: ClarificationAnswer, db: Database, caller: Caller,
):
    return manage_clarification(db, caller, observation_id, question_id=question_id, payload=payload)


@router.post("/context/{observation_id}/clarifications/{question_id}/review")
def review_work_clarification(
    observation_id: UUID, question_id: UUID, payload: ClarificationReview, db: Database, caller: Caller,
):
    return manage_clarification(db, caller, observation_id, question_id=question_id, payload=payload)


@router.post("/context/{observation_id}/verify")
def verify_work_context_claim(observation_id: UUID, claim: WorkflowClaim, db: Database, caller: Caller):
    return verify_claim(db, caller, observation_id, claim)


@router.post("/context/{observation_id}/advisory")
def inspect_work_advisory(observation_id: UUID, db: Database, caller: Caller):
    return inspect_context(db, caller, observation_id, mode="advisory")
