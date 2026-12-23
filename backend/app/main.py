from contextlib import asynccontextmanager
from datetime import date as date_type, datetime, timedelta, timezone
import base64
import hashlib
import io
import json
import logging
import time
import uuid
import warnings
import secrets
import re
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from PIL import Image, UnidentifiedImageError
from sqlalchemy import func, or_, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.audit import create_audit_log as _create_audit_log
from app.external_applications import router as external_applications_router
from app.external_ingestion import router as external_ingestion_router
from app.external_guidance import router as external_guidance_router
from app.passive_guidance import router as passive_guidance_router
from app.intelligence import (
    _active_rubric,
    _copywriting_context,
    _evaluation_reference_ids,
    _load_verified_image_file,
    _review_unavailable_reason,
    _execute_formal_review,
)
from app.intelligence_contracts import FormalPersistenceContext, IntelligenceError
from app.config import settings
from app.database import SessionLocal, get_db
from app.deps import db_role_names, get_accessible_tenant_id, get_current_user, require_mekanic, require_tenant_admin
from app.copywriting import (
    COPYWRITING_GATES,
    CopywritingEvaluationFailure,
    calculate_weighted_score,
    ensure_copywriting_rubric,
    ensure_pilot_config,
    validate_copywriting_rubric,
)
from app.evaluations import EvaluationFailure, ensure_starter_rubric
from app.criterion_coverage import rubric_criterion_snapshot
from app.schemas import criterion_evidence_anchors
from app.models import AuditLog, AuthSession, BehavioralMemory, ClarificationAnswerRevision, ClarificationQuestion, ClarificationRequirement, ClarificationRound, ClarificationSufficiency, ConfigurationProposal, CopywritingPilotConfig, Department, DepartmentHandoff, DepartmentMembership, DepartmentResourceGrant, EvaluationEvent, EvaluationManagerReview, ExpansionSession, HandoffNotification, Membership, OnboardingClaim, OnboardingContextVersion, OnboardingDocument, OnboardingExtractedClaim, OnboardingSession, OrganizationalGroundingOperation, OrganizationalConflict, OrganizationalInference, OrganizationalInferenceSource, OrganizationalObservation, OrganizationalRelationship, Product, ProfessionalResponsibility, ProfessionalResponsibilityReference, ProfessionalResponsibilityVersion, ProfessionalRole, ProfessionalRoleMigrationIssue, ProposalReviewDecision, ProposalRevision, PublicationOperation, PublicationEntityMapping, ReferenceProduct, ReferenceDocument, RoleName, RubricCriterion, RubricVersion, Submission, SubmissionRevision, TaskDefinition, TaskDefinitionVersion, TenantInvitation, TaskVersionReference, TaskVersionResponsibility, TaskVersionRole, TaskVersionRubric, Tenant, TenantProfessionalRoleConfig, UploadedFile, User
from app.reference_embeddings import index_reference_document
from app.reports import build_daily_report, build_monthly_report
from app.schemas import AuditLogResponse, AuthToken, ClarificationAnswer, ClarificationConflictResolution, ClarificationDefer, ClarificationGenerateRequest, ClarificationNotApplicable, CompanyProvisionRequest, ConfigurationProposalGenerate, CopywritingEvaluationResponse, CopywritingManagerReviewCreate, CopywritingPilotConfigResponse, CopywritingPilotConfigUpdate, CopywritingRubricCreate, CopywritingRubricCriterionResponse, CopywritingRubricVersionResponse, CopywritingSubmissionCreate, CopywritingWorkflowResponse, DailyReportResponse, DepartmentCreate, DepartmentHandoffGenerate, DepartmentHandoffResponse, DepartmentMembershipCreate, DepartmentMembershipResponse, DepartmentResourceGrantCreate, DepartmentResourceGrantResponse, DepartmentResponse, EvaluationDraft, EvaluationEventResponse, ExpansionSessionCreate, FinalizeRequest, HandoffNotificationResponse, InvitationCreate, InvitationResponse, KnowledgeGroundRequest, LoginRequest, MekanicReviewRequest, MonthlyReportResponse, OnboardingAiCostPreviewRequest, OnboardingClaimCreate, OnboardingContextUpdate, OnboardingDocumentAssociation, OnboardingSessionCreate, ProductCreate, ProductResponse, ProfessionalResponsibilityInput, ProfessionalResponsibilityResponse, ProfessionalResponsibilityVersionResponse, ProfessionalRoleCreate, ProfessionalRoleResponse, ProfessionalRoleUpdate, ProposalEntityEditRequest, ProposalEntityReviewRequest, PublicationPreviewRequest, PublicationRequest, ReferenceDocumentCreate, ReferenceDocumentResponse, ReferenceDocumentUpdate, ReferenceUploadMetadata, ResponsibilityReferenceInput, RevisionCreate, RevisionResponse, RubricCriterionResponse, RubricVersionCreate, RubricVersionResponse, SubmissionCreate, SubmissionResponse, TaskDraftResponse, TaskDraftUpdate, TenantCreate, TenantResponse, UploadedFileResponse, UserCreate, UserResponse, UserRoleUpdate, UserSubroleResponse, UserSubrolesUpdate, VisualEvidence, WorkflowResponse
from app.security import create_access_token, create_token_jti, hash_password, verify_password
from app.storage import StorageError, storage_service
from app.subroles import SHARED_SUBROLE, SUBROLE_EVALUATION_CONFIG, UNASSIGNED_SUBROLE, subrole_label
from app.professional_roles import (
    BUILTIN_PROFESSIONAL_ROLES,
    create_professional_role,
    ensure_global_professional_roles,
    ensure_tenant_professional_role_configs,
    get_professional_role,
    role_response,
    role_responsibilities,
)
from app.professional_responsibilities import (
    create_responsibility,
    create_responsibility_version,
    ensure_tenant_responsibility_template_copies,
    list_responsibilities,
    list_responsibility_versions,
    resolve_active_responsibilities,
    responsibility_response,
    upsert_legacy_role_guidance,
)
from app.clarification import (
    MAX_CLARIFICATION_ROUNDS,
    _current_organizational_context,
    _requirement_fingerprint,
    context_fingerprint,
    plan_clarification_questions,
    reconcile_requirements,
    requirement_fingerprint,
)
from app.proposal_generation import (
    build_proposal_context,
    fingerprint,
    plan_configuration_proposal,
    validate_and_normalize_proposal,
    validate_dependencies,
)
from app.task_definitions import (
    router as task_definition_router,
    validate_task_inputs,
)
from app.organizational_knowledge import (
    extract_markdown_claims,
    ground_configuration_proposal,
)
from app.organizational_evidence import build_evidence_inventory
from app.organizational_inference import infer_organizational_entities
from app.organizational_relationships import infer_organizational_relationships
from app.department_authorization import REFERENCE_OPERATIONS, authorize_reference_document
from app.department_handoffs import (
    generate_reference_handoff,
    notification_access_allowed,
    supersede_resource_handoffs,
)
from app.operation_context import assemble_task_operation_context
from app.workflow_discovery_routes import Caller as DiscoveryApiCaller, router as workflow_discovery_router
from app.learning_routes import router as learning_router
from app.workflow_context import inspect_context as inspect_discovery_context, publication_lineage
from app.models import WORKFLOW_PATTERN_ENTITY_TYPE

logger = logging.getLogger("kalai.operations")


def ensure_default_tenant_and_mekanic(db: Session) -> None:
    tenant = db.query(Tenant).filter(Tenant.slug == settings.DEFAULT_TENANT_NAME.lower().replace(" ", "-")).first()
    if tenant is None:
        tenant = Tenant(name=settings.DEFAULT_TENANT_NAME, slug=settings.DEFAULT_TENANT_NAME.lower().replace(" ", "-"))
        db.add(tenant)
        db.commit()
        db.refresh(tenant)
    ensure_global_professional_roles(db)
    for existing_tenant in db.query(Tenant).all():
        ensure_tenant_professional_role_configs(db, existing_tenant.id)
    db.commit()
    ensure_starter_rubric(db, tenant.id)
    ensure_starter_rubric(db, tenant.id, "image")

    if settings.MEKANIC_EMAIL and settings.MEKANIC_PASSWORD:
        user = db.query(User).filter(User.email == settings.MEKANIC_EMAIL.lower()).first()
        created_user = user is None
        if user is None:
            user = User(
                email=settings.MEKANIC_EMAIL.lower(),
                username=f"mekanic-{uuid.uuid4().hex[:8]}",
                password_hash=hash_password(settings.MEKANIC_PASSWORD),
                tenant_id=tenant.id,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        membership = db.query(Membership).filter(Membership.user_id == user.id, Membership.tenant_id == tenant.id).first()
        if membership is None:
            if not created_user:
                raise RuntimeError(
                    "Configured Mekanic user already exists without the required membership; "
                    "provision the role explicitly instead of promoting an existing account at startup"
                )
            db.add(Membership(user_id=user.id, tenant_id=tenant.id, role=RoleName.MEKANIC.value))
            db.commit()
        elif membership.role != RoleName.MEKANIC.value:
            raise RuntimeError(
                "Configured Mekanic user already exists without the required role; "
                "provision the role explicitly instead of promoting an existing account at startup"
            )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    with SessionLocal() as db:
        ensure_default_tenant_and_mekanic(db)
    yield

app = FastAPI(title="Kalai AI Guiding System", version="0.1.0", lifespan=lifespan)
app.include_router(task_definition_router)
app.include_router(external_applications_router)
app.include_router(external_ingestion_router)
app.include_router(external_guidance_router)
app.include_router(passive_guidance_router)
app.include_router(workflow_discovery_router)
app.include_router(learning_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(StarletteHTTPException)
def log_authorization_denial(request: Request, exc: StarletteHTTPException):
    if exc.status_code in {401, 403}:
        actor_id = getattr(request.state, "current_user_id", None)
        with SessionLocal() as db:
            actor = db.query(User).filter(User.id == actor_id).first() if actor_id else None
            membership = (
                db.query(Membership).filter(
                    Membership.user_id == actor.id,
                    Membership.tenant_id == actor.tenant_id,
                ).first()
                if actor
                else None
            )
            db.add(
                AuditLog(
                    tenant_id=actor.tenant_id if actor else None,
                    actor_user_id=actor.id if actor else None,
                    actor_role=membership.role if membership else RoleName.USER.value,
                    action="authorization_denied",
                    resource_type="api_route",
                    resource_id=getattr(request.scope.get("route"), "path", None),
                    outcome="denied",
                    details_json={
                        "method": request.method,
                        "status_code": exc.status_code,
                        "reason": "unauthenticated" if exc.status_code == 401 else "forbidden",
                    },
                )
            )
            db.commit()
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=exc.headers,
    )


def _user_response(user: User, db: Session, tenant_id: int | None = None) -> UserResponse:
    selected_tenant_id = tenant_id if tenant_id is not None else user.tenant_id
    membership = db.query(Membership).filter(
        Membership.user_id == user.id,
        Membership.tenant_id == selected_tenant_id,
    ).first()
    home_membership = db.query(Membership).filter(
        Membership.user_id == user.id,
        Membership.tenant_id == user.tenant_id,
    ).first()
    response = UserResponse.model_validate(user)
    role_membership = (
        home_membership
        if home_membership is not None and home_membership.role == RoleName.MEKANIC.value
        else membership or home_membership
    )
    return response.model_copy(update={
        "role": role_membership.role if role_membership else RoleName.USER.value,
        "subroles": membership.subroles if membership else [UNASSIGNED_SUBROLE],
        "has_tenant_membership": membership is not None,
    })


@app.post("/api/auth/register", response_model=UserResponse)
def register_user(payload: UserCreate, db: Session = Depends(get_db)):
    if payload.invitation_token:
        token_hash = hashlib.sha256(payload.invitation_token.encode("utf-8")).hexdigest()
        invitation = db.query(TenantInvitation).filter(
            TenantInvitation.token_hash == token_hash,
        ).with_for_update().first()
        if invitation is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid invitation")
        if invitation.email.lower() != payload.email.lower():
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invitation is bound to a different recipient")
        if invitation.revoked_at is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invitation has been revoked")
        if invitation.redeemed_at is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invitation has already been redeemed")
        expires_at = invitation.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invitation has expired")
        if invitation.role not in {RoleName.USER.value, RoleName.ADMIN.value}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invitation cannot grant this system role")
        existing_user = db.query(User).filter(
            (User.email == payload.email.lower()) | (User.username == payload.username.lower())
        ).first()
        if existing_user:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="User already exists")

        tenant = db.get(Tenant, invitation.tenant_id)
        if tenant is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation tenant no longer exists")
        user = User(
            email=payload.email.lower(),
            username=payload.username.lower(),
            password_hash=hash_password(payload.password),
            tenant_id=tenant.id,
        )
        db.add(user)
        db.flush()
        membership = Membership(
            user_id=user.id,
            tenant_id=tenant.id,
            role=invitation.role,
            subroles=invitation.subroles,
        )
        db.add(membership)
        invitation.redeemed_at = datetime.now(timezone.utc)
        invitation.redeemed_by_user_id = user.id
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invitation could not be redeemed")
        db.refresh(user)
        _create_audit_log(
            db,
            actor_user=user,
            tenant=tenant,
            action="invitation_redeemed",
            resource_type="tenant_invitation",
            resource_id=invitation.id,
            outcome="success",
            details={"tenant_id": tenant.id, "recipient_email": payload.email.lower(), "role": invitation.role},
        )
        return _user_response(user, db)

    # Legacy compatibility: public registration creates a regular user only.
    # It never grants Admin or Mekanic privileges and is not a new-company founder flow.
    existing_user = db.query(User).filter(
        (User.email == payload.email.lower()) | (User.username == payload.username.lower())
    ).first()
    if existing_user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="User already exists")
    tenant_slug = f"{payload.username.lower().replace(' ', '-')}-tenant"
    tenant = db.query(Tenant).filter(Tenant.slug == tenant_slug).first()
    if tenant is None:
        tenant = Tenant(name=f"{payload.username}'s Tenant", slug=tenant_slug)
        db.add(tenant)
        db.commit()
        db.refresh(tenant)
    ensure_tenant_professional_role_configs(db, tenant.id)
    ensure_starter_rubric(db, tenant.id)
    ensure_starter_rubric(db, tenant.id, "image")

    user = User(
        email=payload.email.lower(),
        username=payload.username.lower(),
        password_hash=hash_password(payload.password),
        tenant_id=tenant.id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    membership = Membership(user_id=user.id, tenant_id=tenant.id, role=RoleName.USER.value)
    db.add(membership)
    db.commit()

    _create_audit_log(db, actor_user=user, tenant=tenant, action="user_registered", resource_type="user", resource_id=str(user.id), outcome="success", details={"tenant_id": tenant.id})
    return _user_response(user, db)


@app.post("/api/auth/login", response_model=AuthToken)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        membership = (
            db.query(Membership).filter(
                Membership.user_id == user.id,
                Membership.tenant_id == user.tenant_id,
            ).first()
            if user
            else None
        )
        db.add(
            AuditLog(
                tenant_id=user.tenant_id if user else None,
                actor_user_id=user.id if user else None,
                actor_role=membership.role if membership else RoleName.USER.value,
                action="login_failed",
                resource_type="auth_session",
                outcome="failure",
                details_json={"reason": "invalid_credentials"},
            )
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    jti = create_token_jti()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    session = AuthSession(user_id=user.id, jti=jti, expires_at=expires_at)
    db.add(session)
    db.commit()
    db.refresh(session)
    token = create_access_token(str(user.id), jti=jti)

    _create_audit_log(db, actor_user=user, tenant=user.tenant, action="login", resource_type="auth_session", resource_id=str(session.id), outcome="success", details={"user_id": user.id})
    return AuthToken(access_token=token, user=_user_response(user, db))


@app.post("/api/auth/logout")
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sessions = db.query(AuthSession).filter(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).all()
    for session in sessions:
        session.revoked_at = datetime.now(timezone.utc)
    db.commit()
    _create_audit_log(db, actor_user=user, tenant=user.tenant, action="logout", resource_type="auth_session", resource_id=str(user.id), outcome="success", details={"user_id": user.id})
    return {"status": "logged_out"}


@app.get("/api/me", response_model=UserResponse)
def get_me(
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    return _user_response(user, db, tenant_id)


@app.get("/api/subroles")
def list_subroles(
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    roles = db.query(ProfessionalRole).filter(
        ProfessionalRole.is_active.is_(True),
        or_(
            ProfessionalRole.scope == "global",
            (ProfessionalRole.scope == "tenant") & (ProfessionalRole.tenant_id == tenant_id),
        ),
    ).order_by(ProfessionalRole.name.asc()).all()
    return [
        {
            **role_response(db, tenant_id=tenant_id, role=role),
            **SUBROLE_EVALUATION_CONFIG.get(role.id, {}),
        }
        for role in roles
        if role.scope != "global"
        or (
            db.get(TenantProfessionalRoleConfig, (tenant_id, role.id)) is None
            or db.get(TenantProfessionalRoleConfig, (tenant_id, role.id)).is_enabled
        )
    ]


@app.get("/api/professional-roles", response_model=list[ProfessionalRoleResponse])
def list_professional_roles(
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    roles = db.query(ProfessionalRole).filter(
        ProfessionalRole.is_active.is_(True),
        or_(
            ProfessionalRole.scope == "global",
            (ProfessionalRole.scope == "tenant") & (ProfessionalRole.tenant_id == tenant_id),
        ),
    ).order_by(ProfessionalRole.name.asc()).all()
    is_manager = _responsibility_manager(user, db, tenant_id)
    membership = db.query(Membership).filter(
        Membership.user_id == user.id,
        Membership.tenant_id == tenant_id,
    ).first()
    assigned_role_ids = set(membership.subroles or []) if membership is not None else set()
    response = []
    for role in roles:
        item = role_response(db, tenant_id=tenant_id, role=role)
        if not is_manager and (
            role.id not in assigned_role_ids
            or not item["is_enabled"]
        ):
            item["responsibilities"] = ""
        response.append(item)
    return response


def _responsibility_manager(user: User, db: Session, tenant_id: int) -> bool:
    roles = db_role_names(user, db, tenant_id) | db_role_names(user, db, user.tenant_id)
    return RoleName.ADMIN.value in roles or RoleName.MEKANIC.value in roles


def _tenant_responsibility(
    db: Session,
    *,
    tenant_id: int,
    role_id: str,
    responsibility_id: str,
) -> tuple[ProfessionalRole, ProfessionalResponsibility]:
    role = get_professional_role(db, tenant_id=tenant_id, role_id=role_id)
    responsibility = db.query(ProfessionalResponsibility).filter(
        ProfessionalResponsibility.id == responsibility_id,
        ProfessionalResponsibility.professional_role_id == role.id,
        ProfessionalResponsibility.tenant_id == tenant_id,
    ).first()
    if responsibility is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Responsibility not found")
    return role, responsibility


def _global_template_responsibility(
    db: Session,
    *,
    role_id: str,
    responsibility_id: str,
) -> tuple[ProfessionalRole, ProfessionalResponsibility]:
    role = db.get(ProfessionalRole, role_id)
    if role is None or role.scope != "global":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Global professional role not found")
    responsibility = db.query(ProfessionalResponsibility).filter(
        ProfessionalResponsibility.id == responsibility_id,
        ProfessionalResponsibility.professional_role_id == role.id,
        ProfessionalResponsibility.tenant_id.is_(None),
    ).first()
    if responsibility is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Global responsibility template not found")
    return role, responsibility


def _archive_responsibility(
    db: Session,
    *,
    role: ProfessionalRole,
    responsibility: ProfessionalResponsibility,
    actor: User,
) -> dict[str, object]:
    current = db.query(ProfessionalResponsibilityVersion).filter(
        ProfessionalResponsibilityVersion.responsibility_id == responsibility.id,
        ProfessionalResponsibilityVersion.is_current.is_(True),
    ).first()
    if current is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Responsibility has no current version")
    payload = ProfessionalResponsibilityInput(
        title=current.title,
        description=current.description,
        classification=current.classification,
        priority=current.priority,
        requirement_level=current.requirement_level,
        expected_outcomes=current.expected_outcomes or [],
        applicable_conditions=current.applicable_conditions or [],
        is_active=False,
    )
    version = create_responsibility_version(
        db,
        responsibility=responsibility,
        role=role,
        payload=payload,
        actor_id=actor.id,
    )
    return responsibility_response(db, responsibility=responsibility, version=version)


@app.get(
    "/api/professional-roles/{role_id}/responsibilities",
    response_model=list[ProfessionalResponsibilityResponse],
)
def list_tenant_professional_responsibilities(
    role_id: str,
    include_archived: bool = False,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    role = get_professional_role(db, tenant_id=tenant_id, role_id=role_id)
    is_manager = _responsibility_manager(user, db, tenant_id)
    if not is_manager:
        membership = db.query(Membership).filter(
            Membership.user_id == user.id,
            Membership.tenant_id == tenant_id,
        ).first()
        if membership is None or role_id not in (membership.subroles or []):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Professional role assignment required")
    return list_responsibilities(
        db,
        role=role,
        owner_tenant_id=tenant_id,
        include_archived=include_archived if is_manager else False,
    )


@app.post(
    "/api/professional-roles/{role_id}/responsibilities",
    response_model=ProfessionalResponsibilityResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_tenant_professional_responsibility(
    role_id: str,
    payload: ProfessionalResponsibilityInput,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    role = get_professional_role(db, tenant_id=tenant_id, role_id=role_id)
    responsibility = create_responsibility(
        db,
        role=role,
        owner_tenant_id=tenant_id,
        payload=payload,
        actor_id=actor.id,
    )
    db.commit()
    response = responsibility_response(db, responsibility=responsibility)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="professional_responsibility_created",
        resource_type="professional_responsibility",
        resource_id=responsibility.id,
        outcome="success",
        details={
            "professional_role_id": role.id,
            "title": payload.title,
            "version": 1,
        },
    )
    return response


@app.put(
    "/api/professional-roles/{role_id}/responsibilities/{responsibility_id}",
    response_model=ProfessionalResponsibilityResponse,
)
def update_tenant_professional_responsibility(
    role_id: str,
    responsibility_id: str,
    payload: ProfessionalResponsibilityInput,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    role, responsibility = _tenant_responsibility(
        db,
        tenant_id=tenant_id,
        role_id=role_id,
        responsibility_id=responsibility_id,
    )
    version = create_responsibility_version(
        db,
        responsibility=responsibility,
        role=role,
        payload=payload,
        actor_id=actor.id,
    )
    db.commit()
    response = responsibility_response(db, responsibility=responsibility, version=version)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="professional_responsibility_updated",
        resource_type="professional_responsibility",
        resource_id=responsibility.id,
        outcome="success",
        details={
            "professional_role_id": role.id,
            "title": payload.title,
            "version": version.version,
            "tenant_copies_updated": False,
        },
    )
    return response


@app.delete(
    "/api/professional-roles/{role_id}/responsibilities/{responsibility_id}",
    response_model=ProfessionalResponsibilityResponse,
)
def archive_tenant_professional_responsibility(
    role_id: str,
    responsibility_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    role, responsibility = _tenant_responsibility(
        db,
        tenant_id=tenant_id,
        role_id=role_id,
        responsibility_id=responsibility_id,
    )
    response = _archive_responsibility(
        db,
        role=role,
        responsibility=responsibility,
        actor=actor,
    )
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="professional_responsibility_archived",
        resource_type="professional_responsibility",
        resource_id=responsibility.id,
        outcome="success",
        details={
            "professional_role_id": role.id,
            "title": response["title"],
            "tenant_copies_updated": False,
        },
    )
    return response


@app.get(
    "/api/professional-roles/{role_id}/responsibilities/{responsibility_id}/versions",
    response_model=list[ProfessionalResponsibilityVersionResponse],
)
def list_tenant_professional_responsibility_versions(
    role_id: str,
    responsibility_id: str,
    _actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _role, responsibility = _tenant_responsibility(
        db,
        tenant_id=tenant_id,
        role_id=role_id,
        responsibility_id=responsibility_id,
    )
    return list_responsibility_versions(db, responsibility=responsibility)


@app.get(
    "/api/professional-role-templates/{role_id}/responsibilities",
    response_model=list[ProfessionalResponsibilityResponse],
)
def list_global_professional_responsibilities(
    role_id: str,
    include_archived: bool = False,
    _actor: User = Depends(require_mekanic),
    db: Session = Depends(get_db),
):
    role = db.get(ProfessionalRole, role_id)
    if role is None or role.scope != "global":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Global professional role not found")
    return list_responsibilities(
        db,
        role=role,
        owner_tenant_id=None,
        include_archived=include_archived,
    )


@app.post(
    "/api/professional-role-templates/{role_id}/responsibilities",
    response_model=ProfessionalResponsibilityResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_global_professional_responsibility(
    role_id: str,
    payload: ProfessionalResponsibilityInput,
    actor: User = Depends(require_mekanic),
    db: Session = Depends(get_db),
):
    role = db.get(ProfessionalRole, role_id)
    if role is None or role.scope != "global" or not role.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active global professional role not found")
    responsibility = create_responsibility(
        db,
        role=role,
        owner_tenant_id=None,
        payload=payload,
        actor_id=actor.id,
    )
    tenant_ids = [tenant.id for tenant in db.query(Tenant).all()]
    for affected_tenant_id in tenant_ids:
        ensure_tenant_responsibility_template_copies(db, affected_tenant_id, actor.id)
    db.commit()
    response = responsibility_response(db, responsibility=responsibility)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=None,
        action="global_professional_responsibility_created",
        resource_type="professional_responsibility",
        resource_id=responsibility.id,
        outcome="success",
        details={
            "professional_role_id": role.id,
            "title": payload.title,
            "version": 1,
            "affected_tenant_ids": tenant_ids,
        },
    )
    return response


@app.put(
    "/api/professional-role-templates/{role_id}/responsibilities/{responsibility_id}",
    response_model=ProfessionalResponsibilityResponse,
)
def update_global_professional_responsibility(
    role_id: str,
    responsibility_id: str,
    payload: ProfessionalResponsibilityInput,
    actor: User = Depends(require_mekanic),
    db: Session = Depends(get_db),
):
    role, responsibility = _global_template_responsibility(
        db,
        role_id=role_id,
        responsibility_id=responsibility_id,
    )
    version = create_responsibility_version(
        db,
        responsibility=responsibility,
        role=role,
        payload=payload,
        actor_id=actor.id,
    )
    db.commit()
    response = responsibility_response(db, responsibility=responsibility, version=version)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=None,
        action="global_professional_responsibility_updated",
        resource_type="professional_responsibility",
        resource_id=responsibility.id,
        outcome="success",
        details={"professional_role_id": role.id, "title": payload.title, "version": version.version},
    )
    return response


@app.delete(
    "/api/professional-role-templates/{role_id}/responsibilities/{responsibility_id}",
    response_model=ProfessionalResponsibilityResponse,
)
def archive_global_professional_responsibility(
    role_id: str,
    responsibility_id: str,
    actor: User = Depends(require_mekanic),
    db: Session = Depends(get_db),
):
    role, responsibility = _global_template_responsibility(
        db,
        role_id=role_id,
        responsibility_id=responsibility_id,
    )
    response = _archive_responsibility(
        db,
        role=role,
        responsibility=responsibility,
        actor=actor,
    )
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=None,
        action="global_professional_responsibility_archived",
        resource_type="professional_responsibility",
        resource_id=responsibility.id,
        outcome="success",
        details={"professional_role_id": role.id, "title": response["title"]},
    )
    return response


@app.get(
    "/api/professional-role-templates/{role_id}/responsibilities/{responsibility_id}/versions",
    response_model=list[ProfessionalResponsibilityVersionResponse],
)
def list_global_professional_responsibility_versions(
    role_id: str,
    responsibility_id: str,
    _actor: User = Depends(require_mekanic),
    db: Session = Depends(get_db),
):
    _role, responsibility = _global_template_responsibility(
        db,
        role_id=role_id,
        responsibility_id=responsibility_id,
    )
    return list_responsibility_versions(db, responsibility=responsibility)


@app.post("/api/professional-roles", response_model=ProfessionalRoleResponse, status_code=status.HTTP_201_CREATED)
def create_tenant_professional_role(
    payload: ProfessionalRoleCreate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    duplicate = db.query(ProfessionalRole.id).filter(
        ProfessionalRole.scope == "tenant",
        ProfessionalRole.tenant_id == tenant_id,
        func.lower(ProfessionalRole.name) == payload.name.casefold(),
    ).first()
    if duplicate is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A professional role with this name already exists")
    role = create_professional_role(
        db,
        tenant_id=tenant_id,
        name=payload.name,
        description=payload.description,
        responsibilities=payload.responsibilities,
        actor_id=actor.id,
    )
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="professional_role_created",
        resource_type="professional_role",
        resource_id=role.id,
        outcome="success",
        details={"role_name": role.name, "scope": role.scope},
    )
    return role_response(db, tenant_id=tenant_id, role=role)


@app.get("/api/professional-role-templates", response_model=list[ProfessionalRoleResponse])
def list_global_professional_role_templates(
    _actor: User = Depends(require_mekanic),
    db: Session = Depends(get_db),
):
    roles = db.query(ProfessionalRole).filter(
        ProfessionalRole.scope == "global",
    ).order_by(ProfessionalRole.name.asc()).all()
    return [role_response(db, tenant_id=0, role=role) for role in roles]


@app.post("/api/professional-role-templates", response_model=ProfessionalRoleResponse, status_code=status.HTTP_201_CREATED)
def create_global_professional_role_template(
    payload: ProfessionalRoleCreate,
    actor: User = Depends(require_mekanic),
    db: Session = Depends(get_db),
):
    duplicate = db.query(ProfessionalRole.id).filter(
        ProfessionalRole.scope == "global",
        func.lower(ProfessionalRole.name) == payload.name.casefold(),
    ).first()
    if duplicate is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A global professional role with this name already exists")
    role = create_professional_role(
        db,
        tenant_id=None,
        name=payload.name,
        description=payload.description,
        responsibilities=payload.responsibilities,
        actor_id=actor.id,
        scope="global",
    )
    for tenant in db.query(Tenant).all():
        db.add(TenantProfessionalRoleConfig(
            tenant_id=tenant.id,
            professional_role_id=role.id,
            responsibilities=role.responsibilities,
            is_enabled=True,
        ))
    db.flush()
    tenant_ids = [tenant.id for tenant in db.query(Tenant).all()]
    for affected_tenant_id in tenant_ids:
        ensure_tenant_responsibility_template_copies(db, affected_tenant_id, actor.id)
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=None,
        action="global_professional_role_created",
        resource_type="professional_role",
        resource_id=role.id,
        outcome="success",
        details={"role_name": role.name},
    )
    return role_response(db, tenant_id=actor.tenant_id, role=role)


@app.put("/api/professional-role-templates/{role_id}", response_model=ProfessionalRoleResponse)
def update_global_professional_role_template(
    role_id: str,
    payload: ProfessionalRoleUpdate,
    actor: User = Depends(require_mekanic),
    db: Session = Depends(get_db),
):
    role = db.get(ProfessionalRole, role_id)
    if role is None or role.scope != "global":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Global professional role not found")
    if payload.name is not None:
        duplicate = db.query(ProfessionalRole.id).filter(
            ProfessionalRole.scope == "global",
            func.lower(ProfessionalRole.name) == payload.name.casefold(),
            ProfessionalRole.id != role.id,
        ).first()
        if duplicate is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A global professional role with this name already exists")
        role.name = payload.name
    if payload.description is not None:
        role.description = payload.description
    if payload.responsibilities is not None:
        role.responsibilities = payload.responsibilities
        upsert_legacy_role_guidance(
            db,
            role=role,
            owner_tenant_id=None,
            description=payload.responsibilities,
            actor_id=actor.id,
        )
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=None,
        action="global_professional_role_updated",
        resource_type="professional_role",
        resource_id=role.id,
        outcome="success",
        details={"role_name": role.name},
    )
    return role_response(db, tenant_id=actor.tenant_id, role=role)


@app.delete("/api/professional-role-templates/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_global_professional_role_template(
    role_id: str,
    actor: User = Depends(require_mekanic),
    db: Session = Depends(get_db),
):
    role = db.get(ProfessionalRole, role_id)
    if role is None or role.scope != "global":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Global professional role not found")
    role.is_active = False
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=None,
        action="global_professional_role_archived",
        resource_type="professional_role",
        resource_id=role.id,
        outcome="success",
        details={"role_name": role.name},
    )


@app.put("/api/professional-roles/{role_id}", response_model=ProfessionalRoleResponse)
def update_tenant_professional_role(
    role_id: str,
    payload: ProfessionalRoleUpdate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    role = db.get(ProfessionalRole, role_id)
    if role is None or (role.scope == "tenant" and role.tenant_id != tenant_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Professional role not found")
    config = None
    if role.scope == "global":
        config = db.get(TenantProfessionalRoleConfig, (tenant_id, role.id))
        if config is None:
            config = TenantProfessionalRoleConfig(
                tenant_id=tenant_id,
                professional_role_id=role.id,
                responsibilities=role.responsibilities,
                is_enabled=True,
            )
            db.add(config)
        if payload.name is not None or payload.description is not None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Tenant configuration cannot rename or edit a global role definition",
            )
        if payload.responsibilities is not None:
            config.responsibilities = payload.responsibilities
            upsert_legacy_role_guidance(
                db,
                role=role,
                owner_tenant_id=tenant_id,
                description=payload.responsibilities,
                actor_id=actor.id,
            )
        if payload.is_enabled is not None:
            config.is_enabled = payload.is_enabled
        config.updated_by_user_id = actor.id
    else:
        if payload.is_enabled is not None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Tenant roles cannot set global availability")
        if payload.name is not None:
            duplicate = db.query(ProfessionalRole.id).filter(
                ProfessionalRole.scope == "tenant",
                ProfessionalRole.tenant_id == tenant_id,
                func.lower(ProfessionalRole.name) == payload.name.casefold(),
                ProfessionalRole.id != role.id,
            ).first()
            if duplicate is not None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A professional role with this name already exists")
            role.name = payload.name
        if payload.description is not None:
            role.description = payload.description
        if payload.responsibilities is not None:
            role.responsibilities = payload.responsibilities
            upsert_legacy_role_guidance(
                db,
                role=role,
                owner_tenant_id=tenant_id,
                description=payload.responsibilities,
                actor_id=actor.id,
            )
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="professional_role_updated",
        resource_type="professional_role",
        resource_id=role.id,
        outcome="success",
        details={"role_name": role.name, "scope": role.scope},
    )
    return role_response(db, tenant_id=tenant_id, role=role)


@app.delete("/api/professional-roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
def archive_tenant_professional_role(
    role_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    role = db.get(ProfessionalRole, role_id)
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Professional role not found")
    if role.scope == "global":
        config = db.get(TenantProfessionalRoleConfig, (tenant_id, role.id))
        if config is None:
            config = TenantProfessionalRoleConfig(
                tenant_id=tenant_id,
                professional_role_id=role.id,
                responsibilities=role.responsibilities,
                is_enabled=False,
                updated_by_user_id=actor.id,
            )
            db.add(config)
        else:
            config.is_enabled = False
            config.updated_by_user_id = actor.id
    elif role.tenant_id == tenant_id:
        role.is_active = False
    else:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Professional role not found")
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="professional_role_archived",
        resource_type="professional_role",
        resource_id=role.id,
        outcome="success",
        details={"role_name": role.name, "scope": role.scope},
    )


@app.get("/api/professional-role-migration-issues")
def list_professional_role_migration_issues(
    _actor: User = Depends(require_mekanic),
    db: Session = Depends(get_db),
):
    return [
        {
            "id": issue.id,
            "source_table": issue.source_table,
            "source_id": issue.source_id,
            "tenant_id": issue.tenant_id,
            "legacy_value": issue.legacy_value,
            "reason": issue.reason,
        }
        for issue in db.query(ProfessionalRoleMigrationIssue).order_by(
            ProfessionalRoleMigrationIssue.id.asc()
        ).all()
    ]


@app.get("/api/users", response_model=list[UserSubroleResponse])
def list_tenant_users(
    user: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    memberships = db.query(Membership).filter(
        Membership.tenant_id == tenant_id,
    ).order_by(Membership.user_id.asc()).all()
    return [
        UserSubroleResponse(
            id=membership.user.id,
            username=membership.user.username,
            email=membership.user.email,
            role=membership.role,
            subroles=membership.subroles,
        )
        for membership in memberships
    ]


@app.put("/api/users/{user_id}/subroles", response_model=UserSubroleResponse)
def update_user_subroles(
    user_id: int,
    payload: UserSubrolesUpdate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    if len(payload.subroles) != len(set(payload.subroles)):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Subroles must be unique")
    if payload.subroles == [UNASSIGNED_SUBROLE]:
        subroles = payload.subroles
    elif UNASSIGNED_SUBROLE in payload.subroles or SHARED_SUBROLE in payload.subroles:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose one or more valid subroles")
    else:
        for role_id in payload.subroles:
            get_professional_role(db, tenant_id=tenant_id, role_id=role_id)
        subroles = payload.subroles
    membership = db.query(Membership).filter(
        Membership.user_id == user_id,
        Membership.tenant_id == tenant_id,
        Membership.role == RoleName.USER.value,
    ).first()
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found in this tenant")
    membership.subroles = subroles
    db.commit()
    db.refresh(membership)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="professional_roles_assigned",
        resource_type="professional_role_assignment",
        resource_id=str(user_id),
        outcome="success",
        details={"subroles": subroles},
    )
    return UserSubroleResponse(
        id=membership.user.id,
        username=membership.user.username,
        email=membership.user.email,
        role=membership.role,
        subroles=membership.subroles,
    )


@app.put("/api/users/{user_id}/role", response_model=UserSubroleResponse)
def update_user_role(
    user_id: int,
    payload: UserRoleUpdate,
    actor: User = Depends(require_mekanic),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    db.query(Tenant.id).filter(Tenant.id == tenant_id).with_for_update().first()
    membership = db.query(Membership).filter(
        Membership.user_id == user_id,
        Membership.tenant_id == tenant_id,
    ).first()
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found in this tenant")

    previous_role = membership.role
    if previous_role == RoleName.MEKANIC.value and payload.role != RoleName.MEKANIC.value:
        mekanic_count = db.query(Membership.id).filter(
            Membership.tenant_id == tenant_id,
            Membership.role == RoleName.MEKANIC.value,
        ).count()
        if mekanic_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A tenant must retain at least one Mekanic member",
            )

    membership.role = payload.role
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="user_role_updated",
        resource_type="user",
        resource_id=str(user_id),
        outcome="success",
        details={"previous_role": previous_role, "role": payload.role},
    )
    db.refresh(membership)
    return UserSubroleResponse(
        id=membership.user.id,
        username=membership.user.username,
        email=membership.user.email,
        role=membership.role,
        subroles=membership.subroles,
    )


@app.post("/api/companies/provision", response_model=AuthToken)
def provision_company(
    payload: CompanyProvisionRequest,
    approver: User = Depends(require_mekanic),
    db: Session = Depends(get_db),
):
    normalized_slug = payload.tenant_slug.strip().lower()
    normalized_email = payload.founder_email.lower()
    normalized_username = payload.founder_username.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,78}[a-z0-9]", normalized_slug):
        raise HTTPException(status_code=422, detail="Invalid tenant slug")
    if len(payload.tenant_name.strip()) < 1 or len(payload.tenant_name.strip()) > 120:
        raise HTTPException(status_code=422, detail="Invalid tenant name")
    if len(payload.founder_password) < 16:
        raise HTTPException(status_code=422, detail="Founder password must be at least 16 characters")
    if payload.founder_password.casefold() in {normalized_username.casefold(), normalized_email.casefold()}:
        raise HTTPException(status_code=422, detail="Founder password must differ from username and email")
    if db.query(Tenant.id).filter(
        (Tenant.name == payload.tenant_name.strip()) | (Tenant.slug == normalized_slug)
    ).first():
        raise HTTPException(status_code=409, detail="Tenant identity already exists")
    if db.query(User.id).filter(
        (User.email == normalized_email) | (User.username == normalized_username)
    ).first():
        raise HTTPException(status_code=409, detail="Founder identity already exists")

    try:
        tenant = Tenant(name=payload.tenant_name.strip(), slug=normalized_slug)
        db.add(tenant)
        db.flush()
        founder = User(
            email=normalized_email,
            username=normalized_username,
            password_hash=hash_password(payload.founder_password),
            tenant_id=tenant.id,
        )
        db.add(founder)
        db.flush()
        db.add(Membership(
            user_id=founder.id,
            tenant_id=tenant.id,
            role=RoleName.ADMIN.value,
            subroles=[UNASSIGNED_SUBROLE],
        ))
        db.add(AuditLog(
            tenant_id=tenant.id,
            actor_user_id=approver.id,
            actor_role=RoleName.MEKANIC.value,
            action="company_provisioned",
            resource_type="tenant",
            resource_id=str(tenant.id),
            outcome="success",
            details_json={
                "provisioning_method": "mekanic_approved",
                "founder_user_id": founder.id,
                "founder_role": RoleName.ADMIN.value,
            },
        ))
        db.commit()
        db.refresh(tenant)
        db.refresh(founder)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=409, detail="Company provisioning failed; no tenant or Admin membership was created")

    ensure_tenant_professional_role_configs(db, tenant.id)
    ensure_starter_rubric(db, tenant.id)
    ensure_starter_rubric(db, tenant.id, "image")

    jti = create_token_jti()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    auth_session = AuthSession(user_id=founder.id, jti=jti, expires_at=expires_at)
    db.add(auth_session)
    db.commit()
    token = create_access_token(str(founder.id), jti=jti)
    return AuthToken(access_token=token, user=_user_response(founder, db))


@app.post("/api/invitations", response_model=InvitationResponse)
def create_invitation(
    payload: InvitationCreate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    if payload.role == RoleName.ADMIN.value:
        pass
    elif payload.role != RoleName.USER.value:
        raise HTTPException(status_code=422, detail="Invalid invitation role")
    if payload.subroles != [UNASSIGNED_SUBROLE]:
        for role_id in payload.subroles:
            get_professional_role(db, tenant_id=tenant_id, role_id=role_id)

    raw_token = secrets.token_urlsafe(48)
    invitation = TenantInvitation(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        email=payload.email.lower(),
        role=payload.role,
        subroles=payload.subroles,
        token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=payload.expires_in_hours),
        created_by_user_id=actor.id,
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="invitation_created",
        resource_type="tenant_invitation",
        resource_id=invitation.id,
        outcome="success",
        details={"recipient_email": invitation.email, "role": invitation.role, "expires_at": invitation.expires_at.isoformat()},
    )
    return InvitationResponse(
        id=invitation.id,
        tenant_id=invitation.tenant_id,
        email=invitation.email,
        role=invitation.role,
        subroles=invitation.subroles,
        expires_at=invitation.expires_at,
        created_at=invitation.created_at,
        redeemed_at=invitation.redeemed_at,
        revoked_at=invitation.revoked_at,
        invitation_token=raw_token,
    )


@app.post("/api/invitations/{invitation_id}/revoke")
def revoke_invitation(
    invitation_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    invitation = db.query(TenantInvitation).filter(
        TenantInvitation.id == invitation_id,
        TenantInvitation.tenant_id == tenant_id,
    ).with_for_update().first()
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation not found")
    if invitation.redeemed_at is not None:
        raise HTTPException(status_code=409, detail="Redeemed invitations cannot be revoked")
    if invitation.revoked_at is None:
        invitation.revoked_at = datetime.now(timezone.utc)
        invitation.revoked_by_user_id = actor.id
        db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="invitation_revoked",
        resource_type="tenant_invitation",
        resource_id=invitation.id,
        outcome="success",
        details={"recipient_email": invitation.email},
    )
    return {"status": "revoked", "invitation_id": invitation.id}


@app.post("/api/onboarding/sessions")
def create_onboarding_session(
    payload: OnboardingSessionCreate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = OnboardingSession(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        scope=payload.scope,
        status="draft",
        context_version=1,
        context_json={},
        created_by_user_id=actor.id,
        updated_by_user_id=actor.id,
    )
    db.add(session)
    db.flush()
    db.add(OnboardingContextVersion(
        session_id=session.id,
        tenant_id=tenant_id,
        version=1,
        context_json={},
        created_by_user_id=actor.id,
        change_summary="Initial draft",
    ))
    db.commit()
    db.refresh(session)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="onboarding_session_created",
        resource_type="onboarding_session",
        resource_id=session.id,
        outcome="success",
        details={"scope": session.scope},
    )
    return {
        "id": session.id,
        "tenant_id": session.tenant_id,
        "scope": session.scope,
        "status": session.status,
        "context_version": session.context_version,
        "context": session.context_json,
        "created_at": session.created_at,
        "updated_at": session.updated_at,
    }


def _expansion_inventory(db: Session, tenant_id: int) -> dict[str, list[dict[str, object]]]:
    roles = db.query(ProfessionalRole).filter(
        ProfessionalRole.tenant_id == tenant_id,
        ProfessionalRole.scope == "tenant",
        ProfessionalRole.is_active.is_(True),
    ).all()
    responsibilities = db.query(ProfessionalResponsibility).filter(
        ProfessionalResponsibility.tenant_id == tenant_id,
    ).all()
    responsibility_ids = {item.id for item in responsibilities}
    responsibility_versions = db.query(ProfessionalResponsibilityVersion).filter(
        ProfessionalResponsibilityVersion.responsibility_id.in_(responsibility_ids),
        ProfessionalResponsibilityVersion.is_current.is_(True),
    ).all() if responsibility_ids else []
    tasks = db.query(TaskDefinition).filter(
        TaskDefinition.tenant_id == tenant_id,
        TaskDefinition.scope == "tenant",
        TaskDefinition.is_active.is_(True),
    ).all()
    rubrics = db.query(RubricVersion).filter(
        RubricVersion.tenant_id == tenant_id,
        RubricVersion.is_active.is_(True),
    ).all()
    references = db.query(ReferenceDocument).filter(
        ReferenceDocument.tenant_id == tenant_id,
        ReferenceDocument.approval_status == "approved",
    ).all()
    unresolved = db.query(ClarificationRequirement).filter(
        ClarificationRequirement.tenant_id == tenant_id,
        ClarificationRequirement.resolution_state == "open",
    ).all()
    knowledge = db.query(OnboardingDocument).filter(
        OnboardingDocument.tenant_id == tenant_id,
    ).all()

    return {
        "organizational_context": [{"type": "organizational_context", "tenant_id": tenant_id}],
        "professional_roles": [
            {"id": item.id, "name": item.name, "description": item.description, "scope": item.scope}
            for item in roles
        ],
        "responsibilities": [
            {
                "id": item.responsibility_id,
                "version_id": item.id,
                "version": item.version,
                "title": item.title,
                "classification": item.classification,
                "requirement_level": item.requirement_level,
            }
            for item in responsibility_versions
        ],
        "tasks": [
            {"id": item.id, "key": item.key, "scope": item.scope}
            for item in tasks
        ],
        "rubrics": [
            {"id": item.id, "version": item.version, "title": item.version}
            for item in rubrics
        ],
        "approved_references": [
            {"id": item.id, "version": item.version, "title": item.title, "approval_status": item.approval_status}
            for item in references
        ],
        "organizational_knowledge": [
            {"id": item.id, "filename": item.filename, "approval_status": item.approval_status}
            for item in knowledge
        ],
        "unresolved_clarifications": [
            {
                "id": item.id,
                "stable_identifier": item.stable_identifier,
                "description": item.description,
                "affected_work": item.affected_work,
            }
            for item in unresolved
        ],
    }


def _expansion_response(expansion: ExpansionSession) -> dict[str, object]:
    return {
        "id": expansion.id,
        "tenant_id": expansion.tenant_id,
        "onboarding_session_id": expansion.onboarding_session_id,
        "organizational_context_version": expansion.organizational_context_version,
        "expansion_objective": expansion.expansion_objective,
        "requested_change": expansion.requested_change,
        "affected_areas": expansion.affected_areas_json,
        "supporting_documents": expansion.supporting_documents_json,
        "status": expansion.status,
        "inventory": expansion.inventory_json,
        "impact_analysis": expansion.impact_analysis_json,
        "history": expansion.history_json,
        "proposal_id": expansion.proposal_id,
        "initiating_user_id": expansion.initiating_user_id,
        "created_at": expansion.created_at,
        "updated_at": expansion.updated_at,
    }


@app.post("/api/expansion/sessions")
def create_expansion_session(
    payload: ExpansionSessionCreate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    latest_context = db.query(OnboardingContextVersion).filter(
        OnboardingContextVersion.tenant_id == tenant_id,
    ).order_by(OnboardingContextVersion.version.desc(), OnboardingContextVersion.created_at.desc()).first()
    context_version = 1
    context = {}
    if latest_context is not None:
        context_version = latest_context.version
        context = dict(latest_context.context_json or {})

    onboarding = OnboardingSession(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        scope="department",
        status="draft",
        context_version=context_version,
        context_json=context,
        created_by_user_id=actor.id,
        updated_by_user_id=actor.id,
    )
    db.add(onboarding)
    db.flush()
    db.add(OnboardingContextVersion(
        session_id=onboarding.id,
        tenant_id=tenant_id,
        version=context_version,
        context_json=context,
        created_by_user_id=actor.id,
        change_summary="Incremental expansion baseline",
    ))
    inventory = _expansion_inventory(db, tenant_id)
    expansion = ExpansionSession(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        onboarding_session_id=onboarding.id,
        organizational_context_version=context_version,
        expansion_objective=payload.expansion_objective,
        requested_change=payload.requested_change,
        affected_areas_json=payload.affected_areas,
        supporting_documents_json=payload.supporting_documents,
        status="draft",
        inventory_json=inventory,
        impact_analysis_json=[],
        history_json=[{
            "operation": "created",
            "actor_user_id": actor.id,
            "organization_context_version": context_version,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }],
        initiating_user_id=actor.id,
    )
    db.add(expansion)
    db.commit()
    db.refresh(expansion)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="expansion_session_created",
        resource_type="expansion_session",
        resource_id=expansion.id,
        outcome="success",
        details={"objective": expansion.expansion_objective, "context_version": context_version},
    )
    return _expansion_response(expansion)


@app.get("/api/expansion/sessions")
def list_expansion_sessions(
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    items = db.query(ExpansionSession).filter(
        ExpansionSession.tenant_id == tenant_id,
    ).order_by(ExpansionSession.updated_at.desc()).all()
    return [_expansion_response(item) for item in items]


@app.get("/api/expansion/sessions/{expansion_id}")
def get_expansion_session(
    expansion_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    expansion = db.query(ExpansionSession).filter(
        ExpansionSession.id == expansion_id,
        ExpansionSession.tenant_id == tenant_id,
    ).first()
    if expansion is None:
        raise HTTPException(status_code=404, detail="Expansion session not found")
    return _expansion_response(expansion)


@app.post("/api/expansion/sessions/{expansion_id}/impact/analyze")
def analyze_expansion_impact(
    expansion_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    expansion = db.query(ExpansionSession).filter(
        ExpansionSession.id == expansion_id,
        ExpansionSession.tenant_id == tenant_id,
    ).first()
    if expansion is None:
        raise HTTPException(status_code=404, detail="Expansion session not found")

    inventory = _expansion_inventory(db, tenant_id)
    expansion.inventory_json = inventory
    haystack = " ".join([
        expansion.requested_change,
        expansion.expansion_objective,
        " ".join(str(area) for area in expansion.affected_areas_json),
    ]).lower()
    impact = []
    entity_groups = [
        ("professional_role", "professional_roles"),
        ("responsibility", "responsibilities"),
        ("task", "tasks"),
        ("rubric", "rubrics"),
        ("reference", "approved_references"),
    ]
    for entity_type, group_name in entity_groups:
        for entity in inventory[group_name]:
            name = str(entity.get("name") or entity.get("title") or entity.get("key") or "")
            tokens = [token for token in re.findall(r"[a-z0-9]+", name.lower()) if len(token) >= 4]
            affected = bool(tokens and any(token in haystack for token in tokens))
            impacted = bool(affected or any(str(area).lower() in haystack for area in expansion.affected_areas_json))
            impact.append({
                "entity_type": entity_type,
                "entity_id": str(entity.get("id")),
                "existing_version": entity.get("version") or entity.get("version_id"),
                "disposition": "potentially_affected" if impacted else "unaffected_preserved",
                "proposed_change": "requires clarification and explicit review" if impacted else "reuse unchanged",
                "reason": "Matched requested change or affected organizational area" if impacted else "No relevant match in existing configuration",
                "provenance": {"source": "expansion_request", "context_version": expansion.organizational_context_version},
                "affected_dependencies": [],
                "knowledge_requirements": [],
                "clarification_required": impacted,
            })

    unresolved = inventory["unresolved_clarifications"]
    reused_identifiers = []
    for requirement in unresolved:
        stable = str(requirement["stable_identifier"])
        reused_identifiers.append(stable)

    impact.append({
        "entity_type": "organizational_change",
        "entity_id": str(expansion.id),
        "existing_version": expansion.organizational_context_version,
        "disposition": "proposed_create",
        "proposed_change": expansion.requested_change,
        "reason": expansion.expansion_objective,
        "provenance": {"source": "administrator", "context_version": expansion.organizational_context_version},
        "affected_dependencies": [],
        "knowledge_requirements": ["expansion:authoritative_source"],
        "clarification_required": True,
        "reused_unresolved_requirements": reused_identifiers,
    })
    expansion.impact_analysis_json = impact
    expansion.status = "clarifying"
    expansion.history_json = list(expansion.history_json or []) + [{
        "operation": "impact_analyzed",
        "actor_user_id": actor.id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "impact_count": len(impact),
    }]
    db.commit()
    db.refresh(expansion)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="expansion_impact_analyzed",
        resource_type="expansion_session",
        resource_id=expansion.id,
        outcome="success",
        details={"impact_count": len(impact)},
    )
    return _expansion_response(expansion)


@app.post("/api/expansion/sessions/{expansion_id}/proposal/{proposal_id}/bind")
def bind_expansion_proposal(
    expansion_id: str,
    proposal_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    expansion = db.query(ExpansionSession).filter(
        ExpansionSession.id == expansion_id,
        ExpansionSession.tenant_id == tenant_id,
    ).first()
    if expansion is None:
        raise HTTPException(status_code=404, detail="Expansion session not found")
    proposal = db.query(ConfigurationProposal).filter(
        ConfigurationProposal.id == proposal_id,
        ConfigurationProposal.tenant_id == tenant_id,
        ConfigurationProposal.session_id == expansion.onboarding_session_id,
    ).first()
    if proposal is None:
        raise HTTPException(status_code=404, detail="Configuration proposal not found for expansion")
    expansion.proposal_id = proposal.id
    expansion.status = "review"
    expansion.history_json = list(expansion.history_json or []) + [{
        "operation": "proposal_bound",
        "actor_user_id": actor.id,
        "proposal_id": proposal.id,
        "proposal_version": proposal.proposal_version,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }]
    db.commit()
    db.refresh(expansion)
    return _expansion_response(expansion)


def _onboarding_session_for_tenant(db: Session, tenant_id: int, session_id: str) -> OnboardingSession:
    session = db.query(OnboardingSession).filter(
        OnboardingSession.id == session_id,
        OnboardingSession.tenant_id == tenant_id,
    ).first()
    if session is None:
        raise HTTPException(status_code=404, detail="Onboarding session not found")
    return session


@app.get("/api/onboarding/sessions")
def list_onboarding_sessions(
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    sessions = db.query(OnboardingSession).filter(
        OnboardingSession.tenant_id == tenant_id,
    ).order_by(OnboardingSession.updated_at.desc()).all()
    return [
        {
            "id": item.id,
            "tenant_id": item.tenant_id,
            "scope": item.scope,
            "status": item.status,
            "context_version": item.context_version,
            "context": item.context_json,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
        }
        for item in sessions
    ]


def _department_in_tenant(
    db: Session,
    *,
    tenant_id: int,
    department_id: int,
    active_only: bool = True,
) -> Department:
    query = db.query(Department).filter(
        Department.id == department_id,
        Department.tenant_id == tenant_id,
    )
    if active_only:
        query = query.filter(Department.is_active.is_(True))
    department = query.first()
    if department is None:
        raise HTTPException(status_code=404, detail="Department not found")
    return department


def _reference_in_tenant(db: Session, *, tenant_id: int, reference_id: int) -> ReferenceDocument:
    reference = db.query(ReferenceDocument).filter(
        ReferenceDocument.id == reference_id,
        ReferenceDocument.tenant_id == tenant_id,
    ).first()
    if reference is None:
        raise HTTPException(status_code=404, detail="Reference document not found")
    return reference


def _department_response(department: Department) -> DepartmentResponse:
    return DepartmentResponse(
        id=department.id,
        tenant_id=department.tenant_id,
        slug=department.slug,
        name=department.name,
        description=department.description,
        parent_department_id=department.parent_department_id,
        is_active=department.is_active,
        revision=department.revision,
        created_at=department.created_at,
        updated_at=department.updated_at,
    )


def _department_membership_response(
    membership: DepartmentMembership,
) -> DepartmentMembershipResponse:
    return DepartmentMembershipResponse(
        user_id=membership.user_id,
        department_id=membership.department_id,
        is_active=membership.is_active,
        revision=membership.revision,
        created_at=membership.created_at,
        updated_at=membership.updated_at,
    )


def _department_grant_response(
    grant: DepartmentResourceGrant,
) -> DepartmentResourceGrantResponse:
    return DepartmentResourceGrantResponse(
        id=grant.id,
        tenant_id=grant.tenant_id,
        department_id=grant.department_id,
        reference_id=grant.reference_id,
        operations=list(grant.operations_json or []),
        allowed_roles=list(grant.allowed_roles_json or []),
        is_active=grant.is_active,
        revision=grant.revision,
        created_at=grant.created_at,
        revoked_at=grant.revoked_at,
    )


@app.get("/api/organizational/departments", response_model=list[DepartmentResponse])
def list_departments(
    tenant_id: int = Depends(get_accessible_tenant_id),
    _actor: User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    departments = db.query(Department).filter(
        Department.tenant_id == tenant_id,
    ).order_by(Department.name.asc(), Department.id.asc()).all()
    return [_department_response(item) for item in departments]


@app.post(
    "/api/organizational/departments",
    response_model=DepartmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_department(
    payload: DepartmentCreate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    slug = re.sub(r"[^a-z0-9]+", "-", payload.name.casefold()).strip("-")[:100]
    if not slug:
        raise HTTPException(status_code=422, detail="Department name must contain a letter or number")
    if db.query(Department.id).filter(
        Department.tenant_id == tenant_id,
        Department.slug == slug,
    ).first() is not None:
        raise HTTPException(status_code=409, detail="Department name already exists in this company")
    if payload.parent_department_id is not None:
        _department_in_tenant(
            db, tenant_id=tenant_id, department_id=payload.parent_department_id,
        )
    department = Department(
        tenant_id=tenant_id,
        slug=slug,
        name=payload.name,
        description=payload.description,
        parent_department_id=payload.parent_department_id,
        created_by_user_id=actor.id,
    )
    db.add(department)
    db.commit()
    db.refresh(department)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="department_created",
        resource_type="department",
        resource_id=str(department.id),
        outcome="success",
        details={"department_id": department.id, "revision": department.revision},
    )
    return _department_response(department)


@app.get(
    "/api/organizational/departments/{department_id}/members",
    response_model=list[DepartmentMembershipResponse],
)
def list_department_members(
    department_id: int,
    tenant_id: int = Depends(get_accessible_tenant_id),
    _actor: User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    _department_in_tenant(
        db, tenant_id=tenant_id, department_id=department_id, active_only=False,
    )
    members = db.query(DepartmentMembership).filter(
        DepartmentMembership.tenant_id == tenant_id,
        DepartmentMembership.department_id == department_id,
    ).order_by(DepartmentMembership.user_id.asc()).all()
    return [_department_membership_response(item) for item in members]


@app.post(
    "/api/organizational/departments/{department_id}/members",
    response_model=DepartmentMembershipResponse,
)
def add_department_member(
    department_id: int,
    payload: DepartmentMembershipCreate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    department = _department_in_tenant(
        db, tenant_id=tenant_id, department_id=department_id,
    )
    if db.query(Membership.id).filter(
        Membership.user_id == payload.user_id,
        Membership.tenant_id == tenant_id,
    ).first() is None:
        raise HTTPException(status_code=404, detail="Tenant member not found")
    member = db.query(DepartmentMembership).filter(
        DepartmentMembership.tenant_id == tenant_id,
        DepartmentMembership.user_id == payload.user_id,
        DepartmentMembership.department_id == department.id,
    ).first()
    if member is None:
        member = DepartmentMembership(
            tenant_id=tenant_id,
            user_id=payload.user_id,
            department_id=department.id,
            created_by_user_id=actor.id,
        )
        db.add(member)
    elif not member.is_active:
        member.is_active = True
        member.revision += 1
        member.revoked_at = None
        member.revoked_by_user_id = None
        member.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(member)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="department_membership_granted",
        resource_type="department_membership",
        resource_id=f"{department.id}:{member.user_id}",
        outcome="success",
        details={"department_id": department.id, "user_id": member.user_id, "revision": member.revision},
    )
    return _department_membership_response(member)


@app.delete(
    "/api/organizational/departments/{department_id}/members/{user_id}",
    response_model=DepartmentMembershipResponse,
)
def revoke_department_member(
    department_id: int,
    user_id: int,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _department_in_tenant(
        db, tenant_id=tenant_id, department_id=department_id, active_only=False,
    )
    member = db.query(DepartmentMembership).filter(
        DepartmentMembership.tenant_id == tenant_id,
        DepartmentMembership.department_id == department_id,
        DepartmentMembership.user_id == user_id,
    ).first()
    if member is None:
        raise HTTPException(status_code=404, detail="Department membership not found")
    if member.is_active:
        member.is_active = False
        member.revision += 1
        member.revoked_by_user_id = actor.id
        member.revoked_at = datetime.now(timezone.utc)
        member.updated_at = member.revoked_at
        db.commit()
        for notification in db.query(HandoffNotification).filter(
            HandoffNotification.tenant_id == tenant_id,
            HandoffNotification.recipient_user_id == user_id,
            HandoffNotification.notification_status.in_(("pending", "delivered", "read")),
        ).all():
            handoff = db.get(DepartmentHandoff, notification.handoff_id)
            if handoff is not None and handoff.destination_department_id == department_id:
                notification.notification_status = "revoked"
                notification.updated_at = member.revoked_at
                notification.delivery_revision += 1
        db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="department_membership_revoked",
        resource_type="department_membership",
        resource_id=f"{department_id}:{user_id}",
        outcome="success",
        details={"department_id": department_id, "user_id": user_id, "revision": member.revision},
    )
    return _department_membership_response(member)


@app.get(
    "/api/references/{reference_id}/department-grants",
    response_model=list[DepartmentResourceGrantResponse],
)
def list_reference_department_grants(
    reference_id: int,
    tenant_id: int = Depends(get_accessible_tenant_id),
    _actor: User = Depends(require_tenant_admin),
    db: Session = Depends(get_db),
):
    _reference_in_tenant(db, tenant_id=tenant_id, reference_id=reference_id)
    grants = db.query(DepartmentResourceGrant).filter(
        DepartmentResourceGrant.tenant_id == tenant_id,
        DepartmentResourceGrant.reference_id == reference_id,
    ).order_by(DepartmentResourceGrant.id.asc()).all()
    return [_department_grant_response(item) for item in grants]


@app.post(
    "/api/references/{reference_id}/department-grants",
    response_model=DepartmentResourceGrantResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_reference_department_grant(
    reference_id: int,
    payload: DepartmentResourceGrantCreate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    reference = _reference_in_tenant(db, tenant_id=tenant_id, reference_id=reference_id)
    department = _department_in_tenant(
        db, tenant_id=tenant_id, department_id=payload.department_id,
    )
    if reference.department_id is None:
        raise HTTPException(
            status_code=409,
            detail="Assign the reference to an owning department before sharing it",
        )
    if reference.department_id == department.id:
        raise HTTPException(
            status_code=422,
            detail="The owning department already has access; grants are for cross-department sharing",
        )
    if payload.allowed_roles:
        for role_id in payload.allowed_roles:
            get_professional_role(db, tenant_id=tenant_id, role_id=role_id)
    normalized_operations = sorted(payload.operations)
    normalized_roles = sorted(payload.allowed_roles)
    existing = db.query(DepartmentResourceGrant).filter(
        DepartmentResourceGrant.tenant_id == tenant_id,
        DepartmentResourceGrant.reference_id == reference.id,
        DepartmentResourceGrant.department_id == department.id,
        DepartmentResourceGrant.is_active.is_(True),
    ).all()
    if any(
        sorted(item.operations_json or []) == normalized_operations
        and sorted(item.allowed_roles_json or []) == normalized_roles
        for item in existing
    ):
        raise HTTPException(status_code=409, detail="An equivalent active permission already exists")
    grant = DepartmentResourceGrant(
        tenant_id=tenant_id,
        department_id=department.id,
        reference_id=reference.id,
        operations_json=normalized_operations,
        allowed_roles_json=normalized_roles,
        created_by_user_id=actor.id,
    )
    reference.permission_revision += 1
    db.add(grant)
    db.commit()
    db.refresh(grant)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="department_resource_grant_created",
        resource_type="reference_document",
        resource_id=str(reference.id),
        outcome="success",
        details={
            "department_id": department.id,
            "grant_id": grant.id,
            "operations": normalized_operations,
            "allowed_roles": normalized_roles,
            "permission_revision": reference.permission_revision,
        },
    )
    return _department_grant_response(grant)


@app.delete(
    "/api/references/{reference_id}/department-grants/{grant_id}",
    response_model=DepartmentResourceGrantResponse,
)
def revoke_reference_department_grant(
    reference_id: int,
    grant_id: int,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    reference = _reference_in_tenant(db, tenant_id=tenant_id, reference_id=reference_id)
    grant = db.query(DepartmentResourceGrant).filter(
        DepartmentResourceGrant.id == grant_id,
        DepartmentResourceGrant.tenant_id == tenant_id,
        DepartmentResourceGrant.reference_id == reference.id,
    ).first()
    if grant is None:
        raise HTTPException(status_code=404, detail="Department grant not found")
    if grant.is_active:
        grant.is_active = False
        grant.revision += 1
        grant.revoked_by_user_id = actor.id
        grant.revoked_at = datetime.now(timezone.utc)
        reference.permission_revision += 1
        db.commit()
        supersede_resource_handoffs(
            db,
            tenant_id=tenant_id,
            reference_id=reference.id,
            reason="permission_revoked",
        )
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="department_resource_grant_revoked",
        resource_type="reference_document",
        resource_id=str(reference.id),
        outcome="success",
        details={
            "department_id": grant.department_id,
            "grant_id": grant.id,
            "permission_revision": reference.permission_revision,
        },
    )
    return _department_grant_response(grant)


def _handoff_response(item: DepartmentHandoff) -> DepartmentHandoffResponse:
    return DepartmentHandoffResponse(
        id=item.id,
        tenant_id=item.tenant_id,
        event_id=item.event_id,
        event_type=item.event_type,
        source_department_id=item.source_department_id,
        destination_department_id=item.destination_department_id,
        originating_resource_type=item.originating_resource_type,
        originating_resource_id=item.originating_resource_id,
        source_version=item.source_version,
        affected_operations=list(item.affected_operations_json or []),
        evidence_provenance=dict(item.evidence_provenance_json or {}),
        verification_state=item.verification_state,
        currentness=item.currentness,
        action_required=item.action_required,
        clarification_required=item.clarification_required,
        clarification=dict(item.clarification_json or {}),
        status=item.status,
        created_at=item.created_at,
        updated_at=item.updated_at,
        superseded_at=item.superseded_at,
    )


def _notification_response(db: Session, item: HandoffNotification) -> HandoffNotificationResponse:
    handoff = db.get(DepartmentHandoff, item.handoff_id)
    if handoff is None:
        raise HTTPException(status_code=404, detail="Handoff not found")
    return HandoffNotificationResponse(
        id=item.id,
        tenant_id=item.tenant_id,
        handoff_id=item.handoff_id,
        event_id=item.event_id,
        notification_status=item.notification_status,
        read_at=item.read_at,
        acknowledged_at=item.acknowledged_at,
        delivery_revision=item.delivery_revision,
        handoff=_handoff_response(handoff),
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


@app.post(
    "/api/organizational/handoffs",
    response_model=list[DepartmentHandoffResponse],
    status_code=status.HTTP_201_CREATED,
)
def generate_department_handoff(
    payload: DepartmentHandoffGenerate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    reference = db.query(ReferenceDocument).filter(
        ReferenceDocument.id == payload.reference_id,
        ReferenceDocument.tenant_id == tenant_id,
    ).first()
    if reference is None:
        raise HTTPException(status_code=404, detail="Reference document not found")
    handoffs = generate_reference_handoff(
        db,
        tenant_id=tenant_id,
        actor=actor,
        reference=reference,
        event_type=payload.event_type,
        affected_operations=payload.affected_operations,
        origin_event_id=payload.origin_event_id,
        verification_state=payload.verification_state,
        currentness=payload.currentness,
        missing_information=payload.missing_information,
    )
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="department_handoff_generation",
        resource_type="reference_document",
        resource_id=str(reference.id),
        outcome="success",
        details={
            "handoff_count": len(handoffs),
            "event_type": payload.event_type,
            "verification_state": payload.verification_state,
            "currentness": payload.currentness,
        },
    )
    return [_handoff_response(item) for item in handoffs]


@app.get("/api/organizational/notifications", response_model=list[HandoffNotificationResponse])
def list_handoff_notifications(
    actor: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    notifications = db.query(HandoffNotification).filter(
        HandoffNotification.tenant_id == tenant_id,
        HandoffNotification.recipient_user_id == actor.id,
    ).order_by(HandoffNotification.created_at.desc(), HandoffNotification.id.desc()).all()
    return [
        _notification_response(db, item)
        for item in notifications
        if notification_access_allowed(db, tenant_id=tenant_id, recipient=actor, notification=item)
    ]


@app.post("/api/organizational/notifications/{notification_id}/acknowledge", response_model=HandoffNotificationResponse)
def acknowledge_handoff_notification(
    notification_id: str,
    actor: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    notification = db.query(HandoffNotification).filter(
        HandoffNotification.id == notification_id,
        HandoffNotification.tenant_id == tenant_id,
        HandoffNotification.recipient_user_id == actor.id,
    ).first()
    if notification is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    if not notification_access_allowed(db, tenant_id=tenant_id, recipient=actor, notification=notification):
        raise HTTPException(status_code=403, detail="Notification access revoked")
    now = datetime.now(timezone.utc)
    notification.notification_status = "acknowledged"
    notification.acknowledged_at = now
    notification.read_at = notification.read_at or now
    notification.updated_at = now
    db.commit()
    db.refresh(notification)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="handoff_notification_acknowledged",
        resource_type="handoff_notification",
        resource_id=notification.id,
        outcome="success",
        details={"handoff_id": notification.handoff_id},
    )
    return _notification_response(db, notification)


@app.get("/api/organizational/evidence-inventory")
def get_organizational_evidence_inventory(
    session_id: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    if session_id is not None:
        _onboarding_session_for_tenant(db, tenant_id, session_id)
    inventory = build_evidence_inventory(
        db,
        tenant_id=tenant_id,
        session_id=session_id,
        limit=limit,
        requesting_user_id=actor.id,
    )
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="organizational_evidence_inventory_read",
        resource_type="organizational_evidence_inventory",
        resource_id=session_id,
        outcome="success",
        details={
            "inventory_fingerprint": inventory["inventory_fingerprint"],
            "truncated": inventory["truncated"],
            "inspected_record_count": inventory["inspected_record_count"],
        },
    )
    return inventory


@app.post("/api/organizational/inferences/analyze")
def analyze_organizational_inferences(
    session_id: str | None = Query(default=None),
    context_version: int | None = Query(default=None, ge=1),
    limit: int = Query(default=200, ge=1, le=1000),
    objective: str = Query(default="Infer organizational entities from authorized evidence"),
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    if session_id is not None:
        session = _onboarding_session_for_tenant(db, tenant_id, session_id)
        if context_version is not None and session.context_version != context_version:
            raise HTTPException(status_code=409, detail="Stale context version")
    result = infer_organizational_entities(
        db,
        tenant_id=tenant_id,
        session_id=session_id,
        objective=objective,
        limit=limit,
        created_by_user_id=actor.id,
    )
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="organizational_inference_analysis",
        resource_type="organizational_inference",
        resource_id=session_id,
        outcome="success",
        details={
            "candidate_count": result["candidate_count"],
            "inference_count": len(result["inferences"]),
            "provider_call_count": result["provider"]["call_count"],
            "inventory_fingerprint": result["inventory_fingerprint"],
        },
    )
    db.commit()
    return result


@app.get("/api/organizational/inferences")
def list_organizational_inferences(
    session_id: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    if session_id is not None:
        _onboarding_session_for_tenant(db, tenant_id, session_id)
    query = db.query(OrganizationalInference).filter(
        OrganizationalInference.tenant_id == tenant_id,
        OrganizationalInference.entity_type != WORKFLOW_PATTERN_ENTITY_TYPE,
    )
    if session_id is not None:
        query = query.filter(OrganizationalInference.session_id == session_id)
    if entity_type is not None:
        query = query.filter(OrganizationalInference.entity_type == entity_type)
    inferences = query.order_by(
        OrganizationalInference.created_at.desc(),
        OrganizationalInference.id,
    ).all()
    return [
        {
            "id": item.id,
            "tenant_id": item.tenant_id,
            "session_id": item.session_id,
            "entity_type": item.entity_type,
            "canonical_entity_key": item.canonical_entity_key,
            "display_name": item.display_name,
            "interpretation": item.interpretation_json,
            "origin": item.origin,
            "verification_state": item.verification_state,
            "currentness": item.currentness,
            "operational_authority": item.operational_authority,
            "applicability": item.applicability,
            "source_fingerprint": item.source_fingerprint,
            "inference_revision": item.inference_revision,
            "supersedes_inference_id": item.supersedes_inference_id,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
            "superseded_at": item.superseded_at,
        }
        for item in inferences
    ]


@app.post("/api/organizational/relationships/analyze")
def analyze_organizational_relationships(
    session_id: str | None = Query(default=None),
    context_version: int | None = Query(default=None, ge=1),
    limit: int = Query(default=200, ge=1, le=1000),
    objective: str = Query(default="Infer organizational relationships from authorized evidence"),
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    if session_id is not None:
        session = _onboarding_session_for_tenant(db, tenant_id, session_id)
        if context_version is not None and session.context_version != context_version:
            raise HTTPException(status_code=409, detail="Stale context version")
    result = infer_organizational_relationships(
        db,
        tenant_id=tenant_id,
        session_id=session_id,
        objective=objective,
        limit=limit,
        created_by_user_id=actor.id,
    )
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="organizational_relationship_analysis",
        resource_type="organizational_relationship",
        resource_id=session_id,
        outcome="success",
        details={
            "candidate_count": result["candidate_count"],
            "relationship_count": len(result["relationships"]),
            "provider_call_count": result["provider"]["call_count"],
        },
    )
    db.commit()
    return result


@app.get("/api/organizational/relationships")
def list_organizational_relationships(
    session_id: str | None = Query(default=None),
    relationship_type: str | None = Query(default=None),
    include_history: bool = Query(default=False),
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    if session_id is not None:
        _onboarding_session_for_tenant(db, tenant_id, session_id)
    query = db.query(OrganizationalRelationship).filter(
        OrganizationalRelationship.tenant_id == tenant_id,
    )
    if session_id is not None:
        query = query.filter(OrganizationalRelationship.session_id == session_id)
    if relationship_type is not None:
        query = query.filter(OrganizationalRelationship.relationship_type == relationship_type)
    if not include_history:
        query = query.filter(OrganizationalRelationship.currentness == "current")
    relationships = query.order_by(
        OrganizationalRelationship.created_at.desc(),
        OrganizationalRelationship.id,
    ).all()
    return [
        {
            "id": item.id,
            "tenant_id": item.tenant_id,
            "session_id": item.session_id,
            "source_entity": {"id": item.source_entity_id, "type": item.source_entity_type},
            "target_entity": {"id": item.target_entity_id, "type": item.target_entity_type},
            "relationship_type": item.relationship_type,
            "direction": item.direction,
            "supporting_observation_ids": item.supporting_observation_ids,
            "contradictory_observation_ids": item.contradictory_observation_ids,
            "source_fingerprint": item.source_fingerprint,
            "evidence_versions": item.evidence_versions_json,
            "origin": item.origin,
            "verification_state": item.verification_state,
            "currentness": item.currentness,
            "applicability": item.applicability,
            "materiality": item.materiality,
            "rationale": item.rationale,
            "alternative_interpretations": item.alternative_interpretations,
            "missing_evidence": item.missing_evidence,
            "inference_revision": item.inference_revision,
            "supersedes_relationship_id": item.supersedes_relationship_id,
            "activation_state": item.activation_state,
            "operational_authority": item.operational_authority,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
            "superseded_at": item.superseded_at,
        }
        for item in relationships
    ]


@app.get("/api/organizational/relationships/{relationship_id}")
def get_organizational_relationship(
    relationship_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    relationship = db.query(OrganizationalRelationship).filter(
        OrganizationalRelationship.id == relationship_id,
        OrganizationalRelationship.tenant_id == tenant_id,
    ).first()
    if relationship is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Relationship not found")
    observations = [
        db.get(OrganizationalObservation, observation_id)
        for observation_id in relationship.supporting_observation_ids
    ]
    return {
        "relationship": {
            "id": relationship.id,
            "tenant_id": relationship.tenant_id,
            "session_id": relationship.session_id,
            "source_entity_id": relationship.source_entity_id,
            "source_entity_type": relationship.source_entity_type,
            "target_entity_id": relationship.target_entity_id,
            "target_entity_type": relationship.target_entity_type,
            "relationship_type": relationship.relationship_type,
            "direction": relationship.direction,
            "supporting_observation_ids": relationship.supporting_observation_ids,
            "contradictory_observation_ids": relationship.contradictory_observation_ids,
            "source_fingerprint": relationship.source_fingerprint,
            "evidence_versions": relationship.evidence_versions_json,
            "origin": relationship.origin,
            "verification_state": relationship.verification_state,
            "currentness": relationship.currentness,
            "applicability": relationship.applicability,
            "materiality": relationship.materiality,
            "rationale": relationship.rationale,
            "alternative_interpretations": relationship.alternative_interpretations,
            "missing_evidence": relationship.missing_evidence,
            "inference_revision": relationship.inference_revision,
            "supersedes_relationship_id": relationship.supersedes_relationship_id,
            "activation_state": relationship.activation_state,
            "operational_authority": relationship.operational_authority,
            "created_at": relationship.created_at,
            "updated_at": relationship.updated_at,
            "superseded_at": relationship.superseded_at,
        },
        "provenance": [
            {
                "observation_id": item.id,
                "source_type": item.source_type,
                "stable_source_id": item.stable_source_id,
                "source_version": item.source_version,
                "source_locator": item.source_locator,
                "source_fingerprint": item.source_fingerprint,
                "observed_value": item.observed_value_json,
                "verification_state": item.verification_state,
                "currentness": item.currentness,
            }
            for item in observations if item is not None and item.tenant_id == tenant_id
        ],
    }


@app.post("/api/organizational/relationships/{relationship_id}/review")
def review_organizational_relationship(
    relationship_id: str,
    decision: str = Query(...),
    rationale: str | None = Query(default=None),
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    relationship = db.query(OrganizationalRelationship).filter(
        OrganizationalRelationship.id == relationship_id,
        OrganizationalRelationship.tenant_id == tenant_id,
    ).first()
    if relationship is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Relationship not found")
    if decision not in {"reject", "archive"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid relationship review decision")
    relationship.activation_state = "rejected" if decision == "reject" else "archived"
    relationship.currentness = "superseded"
    relationship.superseded_at = datetime.now(timezone.utc)
    relationship.updated_at = datetime.now(timezone.utc)
    relationship.rationale = " ".join(filter(None, [relationship.rationale, rationale or ""]))
    db.commit()
    db.refresh(relationship)
    return {
        "id": relationship.id,
        "activation_state": relationship.activation_state,
        "currentness": relationship.currentness,
        "operational_authority": relationship.operational_authority,
        "superseded_at": relationship.superseded_at,
    }


@app.get("/api/onboarding/sessions/{session_id}")
def get_onboarding_session(
    session_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    claims = db.query(OnboardingClaim).filter(
        OnboardingClaim.tenant_id == tenant_id,
        OnboardingClaim.session_id == session_id,
    ).order_by(OnboardingClaim.created_at.asc()).all()
    return {
        "id": session.id,
        "tenant_id": session.tenant_id,
        "scope": session.scope,
        "status": session.status,
        "context_version": session.context_version,
        "context": session.context_json,
        "claims": [
            {
                "id": claim.id,
                "claim_identity": claim.claim_identity,
                "claim_content": claim.claim_content,
                "origin": claim.origin,
                "verification_state": claim.verification_state,
                "authority_state": claim.authority_state,
                "source_identifier": claim.source_identifier,
                "source_version": claim.source_version,
                "source_excerpt": claim.source_excerpt,
                "actor_user_id": claim.actor_user_id,
                "supersedes_claim_id": claim.supersedes_claim_id,
                "created_at": claim.created_at,
            }
            for claim in claims
        ],
        "created_at": session.created_at,
        "updated_at": session.updated_at,
    }


@app.put("/api/onboarding/sessions/{session_id}/context")
def update_onboarding_context(
    session_id: str,
    payload: OnboardingContextUpdate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if session.status == "archived":
        raise HTTPException(status_code=409, detail="Archived onboarding sessions cannot be edited")
    next_version = session.context_version + 1
    context_json = payload.context.model_dump(mode="json")
    session.context_json = context_json
    session.context_version = next_version
    session.updated_by_user_id = actor.id
    proposals = db.query(ConfigurationProposal).filter(
        ConfigurationProposal.tenant_id == tenant_id,
        ConfigurationProposal.session_id == session_id,
        ConfigurationProposal.status == "draft",
    ).all()
    for proposal in proposals:
        proposal.status = "stale"
        proposal.stale_at = datetime.now(timezone.utc)
    groundings = db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.session_id == session_id,
        OrganizationalGroundingOperation.status == "current",
    ).all()
    for grounding in groundings:
        grounding.status = "stale"
        grounding.stale_at = datetime.now(timezone.utc)
    old_requirements = db.query(ClarificationRequirement).filter(
        ClarificationRequirement.tenant_id == tenant_id,
        ClarificationRequirement.session_id == session_id,
        ClarificationRequirement.resolution_state.in_(["open", "answered", "disputed", "deferred"]),
    ).all()
    for requirement in old_requirements:
        requirement.resolution_state = "superseded"
        requirement.resolved_at = datetime.now(timezone.utc)
    old_questions = db.query(ClarificationQuestion).filter(
        ClarificationQuestion.tenant_id == tenant_id,
        ClarificationQuestion.session_id == session_id,
        ClarificationQuestion.status.in_(["open", "answered", "deferred", "not_applicable", "disputed"]),
    ).all()
    for question in old_questions:
        question.status = "superseded"
        question.resolved_at = datetime.now(timezone.utc)
    db.add(OnboardingContextVersion(
        session_id=session.id,
        tenant_id=tenant_id,
        version=next_version,
        context_json=context_json,
        created_by_user_id=actor.id,
        change_summary=payload.change_summary,
    ))
    db.commit()
    db.refresh(session)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="onboarding_context_updated",
        resource_type="onboarding_session",
        resource_id=session.id,
        outcome="success",
        details={"context_version": next_version, "change_summary": payload.change_summary},
    )
    return {
        "id": session.id,
        "tenant_id": session.tenant_id,
        "scope": session.scope,
        "status": session.status,
        "context_version": session.context_version,
        "context": session.context_json,
        "updated_at": session.updated_at,
    }


@app.post("/api/onboarding/sessions/{session_id}/ai-cost-preview")
def preview_onboarding_ai_cost(
    session_id: str,
    payload: OnboardingAiCostPreviewRequest,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if payload.context_version is not None and payload.context_version != session.context_version:
        raise HTTPException(status_code=409, detail="Stale context version")

    provider_available = bool(settings.GROQ_API_KEY)
    operation = payload.operation
    estimated_input_tokens = 0
    output_range = [0, 0]
    execution_mode = "deterministic_with_ai_fallback"
    note = ""

    if operation in {"org_inferences", "org_relationships"}:
        inventory = build_evidence_inventory(db, tenant_id=tenant_id, session_id=session_id, limit=200)
        payload_chars = len(json.dumps(inventory.get("observations", [])[:200], ensure_ascii=True, default=str)) + len(
            json.dumps(inventory.get("sources", [])[:200], ensure_ascii=True, default=str)
        )
        estimated_input_tokens = max(250, min(6000, payload_chars // 4)) if provider_available else 0
        output_range = [200, 1200] if provider_available else [0, 0]
        note = (
            "Runs deterministic evidence extraction first; invokes Groq only if deterministic coverage is incomplete."
            if provider_available
            else "GROQ_API_KEY is not configured; runs deterministic extraction only (0 provider calls)."
        )
    elif operation == "clarification_analyze":
        claims = db.query(OnboardingClaim).filter(
            OnboardingClaim.tenant_id == tenant_id,
            OnboardingClaim.session_id == session_id,
        ).count()
        ctx_chars = len(json.dumps(session.context_json or {}, ensure_ascii=True))
        estimated_input_tokens = max(200, (ctx_chars // 4) + claims * 40) if (provider_available and settings.SEMANTIC_EVIDENCE_VERIFICATION_ENABLED) else 0
        output_range = [100, 600] if estimated_input_tokens > 0 else [0, 0]
        note = (
            "Evaluates deterministic sufficiency rules first; invokes Groq semantic verification only if unresolved evidence requires it."
            if provider_available
            else "GROQ_API_KEY is not configured; runs deterministic clarification analysis only."
        )
    elif operation == "clarification_generate":
        execution_mode = "ai_primary"
        open_reqs = db.query(ClarificationRequirement).filter(
            ClarificationRequirement.tenant_id == tenant_id,
            ClarificationRequirement.session_id == session_id,
            ClarificationRequirement.resolution_state.in_(["open", "disputed"]),
        ).all()
        if not open_reqs:
            estimated_input_tokens = 0
            output_range = [0, 0]
            note = "No open or disputed requirements found; Groq will not be called."
        elif provider_available:
            req_chars = len(json.dumps([r.description for r in open_reqs], ensure_ascii=True)) + len(
                json.dumps(session.context_json or {}, ensure_ascii=True)
            )
            estimated_input_tokens = max(300, req_chars // 4)
            output_range = [250, 1500]
            note = "Invokes Groq to generate structured clarification questions for open requirements."
        else:
            note = "GROQ_API_KEY is not configured; deterministic fallback questions will be used."
    elif operation == "proposal_generate":
        execution_mode = "ai_primary"
        proposal_ctx = build_proposal_context(db, session)
        ctx_chars = len(json.dumps(proposal_ctx, ensure_ascii=True, default=str))
        estimated_input_tokens = max(600, min(14000, ctx_chars // 4)) if provider_available else 0
        output_range = [600, 3500] if provider_available else [0, 0]
        note = (
            "Invokes Groq using onboarding context, claims, clarification answers, and current organizational inferences."
            if provider_available
            else "GROQ_API_KEY is not configured; proposal generation requires an active provider."
        )
    elif operation == "proposal_ground":
        if not payload.proposal_id:
            raise HTTPException(status_code=422, detail="proposal_id is required for proposal_ground preview")
        proposal = _proposal_for_tenant(db, tenant_id=tenant_id, session_id=session_id, proposal_id=payload.proposal_id)
        req_count = len((proposal.entities_json or {}).get("knowledge_requirements", []) or [])
        estimated_input_tokens = (req_count * 350) if (provider_available and settings.SEMANTIC_EVIDENCE_VERIFICATION_ENABLED and req_count > 0) else 0
        output_range = [req_count * 80, req_count * 250] if estimated_input_tokens > 0 else [0, 0]
        note = (
            f"Retrieves approved reference chunks locally first, then invokes Groq semantic verification for up to {req_count} knowledge requirement(s)."
            if provider_available
            else "GROQ_API_KEY is not configured; runs local retrieval only."
        )

    return {
        "session_id": session_id,
        "context_version": session.context_version,
        "operation": operation,
        "execution_mode": execution_mode,
        "provider_available": provider_available,
        "provider_name": "groq",
        "model_name": settings.GROQ_MODEL,
        "estimated_input_tokens": estimated_input_tokens,
        "estimated_output_tokens_range": output_range,
        "estimated_cost": None,
        "estimated_cost_unavailable_reason": "reliable_model_pricing_unavailable",
        "requires_confirmation": provider_available and (estimated_input_tokens > 0 or execution_mode == "ai_primary"),
        "note": note,
    }


@app.post("/api/onboarding/sessions/{session_id}/claims")
def create_onboarding_claim(
    session_id: str,
    payload: OnboardingClaimCreate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if session.status == "archived":
        raise HTTPException(status_code=409, detail="Archived onboarding sessions cannot be edited")
    if payload.supersedes_claim_id:
        superseded = db.query(OnboardingClaim).filter(
            OnboardingClaim.id == payload.supersedes_claim_id,
            OnboardingClaim.session_id == session_id,
            OnboardingClaim.tenant_id == tenant_id,
        ).first()
        if superseded is None:
            raise HTTPException(status_code=404, detail="Superseded claim not found")
    claim = OnboardingClaim(
        id=str(uuid.uuid4()),
        claim_identity=payload.claim_identity,
        session_id=session.id,
        tenant_id=tenant_id,
        claim_content=payload.claim_content,
        origin=payload.origin,
        verification_state=payload.verification_state,
        authority_state=payload.authority_state,
        source_identifier=payload.source_identifier,
        source_version=payload.source_version,
        source_excerpt=payload.source_excerpt,
        actor_user_id=actor.id,
        supersedes_claim_id=payload.supersedes_claim_id,
    )
    db.add(claim)
    stale_groundings = db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.session_id == session_id,
        OrganizationalGroundingOperation.status == "current",
    ).all()
    for grounding in stale_groundings:
        grounding.status = "stale"
        grounding.stale_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(claim)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="onboarding_claim_created",
        resource_type="onboarding_claim",
        resource_id=claim.id,
        outcome="success",
        details={
            "session_id": session.id,
            "claim_identity": claim.claim_identity,
            "origin": claim.origin,
            "verification_state": claim.verification_state,
            "authority_state": claim.authority_state,
        },
    )
    return {
        "id": claim.id,
        "claim_identity": claim.claim_identity,
        "claim_content": claim.claim_content,
        "origin": claim.origin,
        "verification_state": claim.verification_state,
        "authority_state": claim.authority_state,
        "source_identifier": claim.source_identifier,
        "source_version": claim.source_version,
        "source_excerpt": claim.source_excerpt,
        "actor_user_id": claim.actor_user_id,
        "supersedes_claim_id": claim.supersedes_claim_id,
        "created_at": claim.created_at,
    }


@app.post("/api/onboarding/sessions/{session_id}/archive")
def archive_onboarding_session(
    session_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if session.status != "archived":
        session.status = "archived"
        session.archived_at = datetime.now(timezone.utc)
        session.archived_by_user_id = actor.id
        session.updated_by_user_id = actor.id
        db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="onboarding_session_archived",
        resource_type="onboarding_session",
        resource_id=session.id,
        outcome="success",
        details={"scope": session.scope},
    )
    return {
        "id": session.id,
        "tenant_id": session.tenant_id,
        "scope": session.scope,
        "status": session.status,
        "context_version": session.context_version,
        "context": session.context_json,
        "updated_at": session.updated_at,
    }


def _clarification_question_response(question: ClarificationQuestion) -> dict[str, object]:
    return {
        "id": question.id,
        "tenant_id": question.tenant_id,
        "session_id": question.session_id,
        "requirement_id": question.requirement_id,
        "context_version": question.context_version,
        "round_number": question.round_number,
        "question_text": question.question_text,
        "explanation": question.explanation,
        "affected_work": question.affected_work,
        "classification": question.classification,
        "response_type": question.response_type,
        "response_options": question.response_options,
        "evidence": question.evidence_json,
        "provenance": question.provenance_json,
        "status": question.status,
        "created_at": question.created_at,
        "resolved_at": question.resolved_at,
    }


def _clarification_sufficiency(
    db: Session,
    *,
    session: OnboardingSession,
    requirements: list[ClarificationRequirement],
    termination_reason: str | None = None,
    requesting_user_id: int | None = None,
) -> dict[str, object]:
    issues: list[dict[str, object]] = []
    states: set[str] = set()
    context = session.context_json or {}

    intended_use = context.get("intended_use")
    if not isinstance(intended_use, str) or not intended_use.strip():
        states.add("missing_baseline_context")
        issues.append({
            "state": "missing_baseline_context",
            "reason": "Missing baseline context: intended_use",
            "affected_work": "Initial organizational configuration",
            "requirement_ids": [
                item.id for item in requirements
                if item.stable_identifier == "baseline:intended_use"
            ],
        })

    open_requirements = [item for item in requirements if item.resolution_state in {"open", "answered", "disputed"}]
    for item in open_requirements:
        if item.stable_identifier.startswith("claim:") or item.stable_identifier.startswith("evidence:"):
            if item.conflicting_claim_ids:
                states.add("conflicting")
                issue_state = "conflicting"
            else:
                states.add("missing_authoritative_knowledge")
                issue_state = "missing_authoritative_knowledge"
        elif item.resolution_state == "disputed":
            states.add("ambiguous")
            issue_state = "ambiguous"
        elif item.resolution_state == "answered":
            states.add("unresolved")
            issue_state = "unresolved"
        else:
            states.add("missing_operational_information")
            issue_state = "missing_operational_information"
        if not any(issue.get("reason") == item.description for issue in issues):
            issues.append({
                "state": issue_state,
                "reason": item.description,
                "affected_work": item.affected_work,
                "requirement_ids": [item.id],
            })

    deferred = db.query(ClarificationQuestion).filter(
        ClarificationQuestion.tenant_id == session.tenant_id,
        ClarificationQuestion.session_id == session.id,
        ClarificationQuestion.status == "deferred",
    ).count()
    if deferred:
        states.add("deferred")
        issues.append({
            "state": "deferred",
            "reason": "One or more clarification questions are deferred.",
            "affected_work": "Deferred organizational configuration",
            "requirement_ids": [],
        })

    if not states:
        state = "sufficient"
    elif "missing_baseline_context" in states:
        state = "missing_baseline_context"
    elif "conflicting" in states:
        state = "conflicting"
    elif "missing_authoritative_knowledge" in states:
        state = "missing_authoritative_knowledge"
    elif "ambiguous" in states:
        state = "ambiguous"
    elif "deferred" in states:
        state = "deferred"
    elif "unresolved" in states:
        state = "unresolved"
    else:
        state = "missing_operational_information"

    return {
        "state": state,
        "issues": issues,
        "termination_reason": termination_reason,
        "context_fingerprint": context_fingerprint(session),
        "requirement_fingerprint": requirement_fingerprint(requirements),
        "instrumentation": {
            "requirements_considered": len(requirements),
            "deterministically_resolved_requirements": sum(
                1 for item in requirements
                if item.resolution_state == "resolved"
                and any(
                    isinstance(evidence, dict)
                    and evidence.get("source") in {"inventory", "clarification_answer", "retrieval"}
                    for evidence in (item.evidence_json if isinstance(item.evidence_json, list) else [])
                )
            ),
            "previous_answers_reused": sum(
                1 for item in requirements
                if item.resolution_state == "resolved"
                and any(
                    isinstance(evidence, dict)
                    and evidence.get("source") == "previous_answer"
                    for evidence in (item.evidence_json if isinstance(item.evidence_json, list) else [])
                )
            ),
            "retrieval_resolved_requirements": sum(
                1 for item in requirements
                if item.resolution_state == "resolved"
                and any(
                    isinstance(evidence, dict)
                    and evidence.get("source") == "retrieval"
                    for evidence in (item.evidence_json if isinstance(item.evidence_json, list) else [])
                )
            ),
            "existing_entity_interpretations_reused": len(
                _current_organizational_context(db, session=session)["inferences"]
            ),
            "existing_relationship_interpretations_reused": len(
                _current_organizational_context(db, session=session)["relationships"]
            ),
            "unresolved_material_requirements": sum(
                1 for item in requirements
                if item.resolution_state in {"open", "disputed", "answered"}
                and item.classification == "blocking"
            ),
            "questions_generated": sum(
                1 for question in db.query(ClarificationQuestion).filter(
                    ClarificationQuestion.tenant_id == session.tenant_id,
                    ClarificationQuestion.session_id == session.id,
                    ClarificationQuestion.status == "open",
                    ClarificationQuestion.context_version == session.context_version,
                ).all()
            ),
            "context_truncated": bool(build_evidence_inventory(
                db,
                tenant_id=session.tenant_id,
                session_id=session.id,
                requesting_user_id=requesting_user_id,
            )["truncated"]),
            "retrieval_invocations": sum(
                int(evidence.get("retrieval_invocations") or 0)
                for item in requirements
                for evidence in (item.evidence_json if isinstance(item.evidence_json, list) else [])
                if isinstance(evidence, dict)
            ),
            "retrieval_retries": sum(
                int(evidence.get("retrieval_retries") or 0)
                for item in requirements
                for evidence in (item.evidence_json if isinstance(item.evidence_json, list) else [])
                if isinstance(evidence, dict)
            ),
            "provider_calls": sum(
                int(evidence.get("provider_call_count") or 0)
                for item in requirements
                for evidence in (item.evidence_json if isinstance(item.evidence_json, list) else [])
                if isinstance(evidence, dict)
            ),
            "semantic_resolution_states": sorted({
                str(evidence.get("semantic_resolution"))
                for item in requirements
                for evidence in (item.evidence_json if isinstance(item.evidence_json, list) else [])
                if isinstance(evidence, dict)
                and evidence.get("semantic_resolution")
            }),
        },
    }


@app.post("/api/onboarding/sessions/{session_id}/clarification/analyze")
def analyze_clarification(
    session_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    requirements = reconcile_requirements(db, session=session, requesting_user_id=actor.id)
    sufficiency = _clarification_sufficiency(
        db, session=session, requirements=requirements, requesting_user_id=actor.id,
    )
    existing = db.query(ClarificationSufficiency).filter(
        ClarificationSufficiency.tenant_id == tenant_id,
        ClarificationSufficiency.session_id == session_id,
        ClarificationSufficiency.context_version == session.context_version,
    ).first()
    if existing is None:
        existing = ClarificationSufficiency(
            tenant_id=tenant_id,
            session_id=session_id,
            context_version=session.context_version,
            state=sufficiency["state"],
            issues_json=sufficiency["issues"],
            termination_reason=sufficiency["termination_reason"],
            context_fingerprint=sufficiency["context_fingerprint"],
            requirement_fingerprint=sufficiency["requirement_fingerprint"],
        )
        db.add(existing)
    else:
        existing.state = sufficiency["state"]
        existing.issues_json = sufficiency["issues"]
        existing.termination_reason = sufficiency["termination_reason"]
        existing.context_fingerprint = sufficiency["context_fingerprint"]
        existing.requirement_fingerprint = sufficiency["requirement_fingerprint"]
    db.commit()
    return {
        "session_id": session_id,
        "context_version": session.context_version,
        "requirements": [
            {
                "id": item.id,
                "stable_identifier": item.stable_identifier,
                "description": item.description,
                "reason": item.reason,
                "affected_work": item.affected_work,
                "expected_type": item.expected_type,
                "classification": item.classification,
                "resolution_state": item.resolution_state,
                "missing_information": item.missing_information,
                "conflicting_claim_ids": item.conflicting_claim_ids,
                "context_version": item.context_version,
            }
            for item in requirements
        ],
        "sufficiency": sufficiency,
    }


@app.post("/api/onboarding/sessions/{session_id}/clarification/generate")
def generate_clarification(
    session_id: str,
    payload: ClarificationGenerateRequest,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if payload.context_version is not None and payload.context_version != session.context_version:
        raise HTTPException(status_code=409, detail="Stale context version")
    if session.status == "archived":
        raise HTTPException(status_code=409, detail="Archived onboarding sessions cannot generate clarification")

    requirements = reconcile_requirements(db, session=session, requesting_user_id=actor.id)
    open_requirements = [
        item for item in requirements
        if item.resolution_state in {"open", "disputed"}
    ]
    if not open_requirements:
        sufficiency = _clarification_sufficiency(
            db, session=session, requirements=requirements, requesting_user_id=actor.id,
        )
        return {
            "session_id": session_id,
            "context_version": session.context_version,
            "round": None,
            "questions": [],
            "provider": {
                "available": False,
                "call_count": 0,
                "input_tokens": None,
                "output_tokens": None,
                "duration_ms": 0,
                "estimated_cost": None,
                "reason": "no_unresolved_requirements",
            },
            "sufficiency": sufficiency,
            "termination_reason": "no_unresolved_requirements",
        }

    completed_round_count = db.query(ClarificationRound).filter(
        ClarificationRound.tenant_id == tenant_id,
        ClarificationRound.session_id == session_id,
    ).count()
    if completed_round_count >= MAX_CLARIFICATION_ROUNDS:
        sufficiency = _clarification_sufficiency(
            db, session=session, requirements=requirements, requesting_user_id=actor.id,
        )
        return {
            "session_id": session_id,
            "context_version": session.context_version,
            "round": None,
            "questions": [],
            "sufficiency": sufficiency,
            "termination_reason": "round_limit_reached",
        }

    round_number = completed_round_count + 1
    cf = context_fingerprint(session)
    rf = requirement_fingerprint(requirements)
    previous = db.query(ClarificationRound).filter(
        ClarificationRound.tenant_id == tenant_id,
        ClarificationRound.session_id == session_id,
        ClarificationRound.context_fingerprint == cf,
        ClarificationRound.requirement_fingerprint == rf,
    ).first()
    if previous is not None:
        sufficiency = _clarification_sufficiency(
            db, session=session, requirements=requirements, requesting_user_id=actor.id,
        )
        return {
            "session_id": session_id,
            "context_version": session.context_version,
            "round": round_number,
            "questions": [
                _clarification_question_response(item)
                for item in db.query(ClarificationQuestion).filter(
                    ClarificationQuestion.tenant_id == tenant_id,
                    ClarificationQuestion.session_id == session_id,
                    ClarificationQuestion.status.in_(["open", "answered", "deferred", "not_applicable", "disputed"]),
                    ClarificationQuestion.context_version == session.context_version,
                ).all()
            ],
            "sufficiency": sufficiency,
            "termination_reason": "context_requirements_unchanged",
        }

    round_record = ClarificationRound(
        tenant_id=tenant_id,
        session_id=session_id,
        round_number=round_number,
        context_version=session.context_version,
        context_fingerprint=cf,
        requirement_fingerprint=rf,
        status="running",
        provider_available=True,
        provider_call_count=0,
        stage_duration_ms={},
        generated_question_ids=[],
        created_by_user_id=actor.id,
    )
    db.add(round_record)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Clarification generation is already in progress")

    requirement_payload = [
        {
            "requirement_identifier": item.stable_identifier,
            "description": item.description,
            "reason": item.reason,
            "affected_work": item.affected_work,
            "expected_type": item.expected_type,
            "classification": item.classification,
            "missing_information": item.missing_information,
            "conflicting_claim_ids": item.conflicting_claim_ids,
        }
        for item in open_requirements
    ]
    generated, provider = plan_clarification_questions(
        context=session.context_json or {},
        requirements=requirement_payload,
    )
    questions: list[ClarificationQuestion] = []
    generated_by_identifier = {
        item["requirement_identifier"]: item
        for item in generated
        if isinstance(item, dict) and item.get("requirement_identifier")
    }
    for requirement in open_requirements[:12]:
        proposal = generated_by_identifier.get(requirement.stable_identifier)
        if proposal is None:
            continue
        response_type = proposal.get("response_type")
        if response_type not in {
            "short_text", "long_text", "boolean", "number", "date",
            "single_select", "multiple_select", "authorized_entity",
        }:
            continue
        existing_question = db.query(ClarificationQuestion).filter(
            ClarificationQuestion.tenant_id == tenant_id,
            ClarificationQuestion.session_id == session_id,
            ClarificationQuestion.requirement_id == requirement.id,
            ClarificationQuestion.question_text == str(proposal.get("question_text") or ""),
            ClarificationQuestion.status.in_(["open", "answered", "deferred", "not_applicable", "disputed"]),
        ).first()
        if existing_question is not None:
            questions.append(existing_question)
            continue
        question = ClarificationQuestion(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            session_id=session_id,
            requirement_id=requirement.id,
            context_version=session.context_version,
            round_number=round_number,
            question_text=str(proposal.get("question_text") or requirement.description),
            explanation=str(proposal.get("explanation") or requirement.reason),
            affected_work=str(proposal.get("affected_work") or requirement.affected_work),
            classification=(
                "blocking"
                if proposal.get("classification") == "blocking"
                or requirement.classification == "blocking"
                else "advisory"
            ),
            response_type=response_type,
            response_options=proposal.get("response_options") if isinstance(proposal.get("response_options"), list) else [],
            evidence_json=proposal.get("evidence") if isinstance(proposal.get("evidence"), list) else [],
            provenance_json={
                "origin": "ai" if int(provider["provider_call_count"]) > 0 else "deterministic",
                "context_version": session.context_version,
                "requirement_id": requirement.id,
            },
            status="open",
            created_by_user_id=actor.id,
        )
        db.add(question)
        db.flush()
        questions.append(question)

    round_record.provider_available = bool(provider["provider_available"])
    round_record.provider_call_count = int(provider["provider_call_count"])
    round_record.input_tokens = provider.get("input_tokens")
    round_record.output_tokens = provider.get("output_tokens")
    round_record.stage_duration_ms = {"provider_ms": provider.get("duration_ms")}
    round_record.generated_question_ids = [item.id for item in questions]
    if not provider["provider_available"]:
        round_record.status = "failed"
        round_record.termination_reason = provider.get("reason") or "provider_failure"
    elif not questions:
        round_record.status = "terminated"
        round_record.termination_reason = "no_new_meaningful_questions"
    else:
        round_record.status = "completed"
        round_record.termination_reason = None
    round_record.completed_at = datetime.now(timezone.utc)
    db.commit()

    sufficiency = _clarification_sufficiency(
        db,
        session=session,
        requirements=requirements,
        termination_reason=round_record.termination_reason,
        requesting_user_id=actor.id,
    )
    return {
        "session_id": session_id,
        "context_version": session.context_version,
        "round": round_number,
        "questions": [_clarification_question_response(item) for item in questions],
        "provider": {
            "available": round_record.provider_available,
            "call_count": round_record.provider_call_count,
            "input_tokens": round_record.input_tokens,
            "output_tokens": round_record.output_tokens,
            "duration_ms": round_record.stage_duration_ms,
            "estimated_cost": None,
        },
        "sufficiency": sufficiency,
        "termination_reason": round_record.termination_reason,
    }


@app.get("/api/onboarding/sessions/{session_id}/clarification/questions")
def list_clarification_questions(
    session_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    questions = db.query(ClarificationQuestion).filter(
        ClarificationQuestion.tenant_id == tenant_id,
        ClarificationQuestion.session_id == session_id,
    ).order_by(ClarificationQuestion.created_at.asc()).all()
    requirements = reconcile_requirements(db, session=session, requesting_user_id=actor.id)
    sufficiency = _clarification_sufficiency(
        db, session=session, requirements=requirements, requesting_user_id=actor.id,
    )
    return {
        "session_id": session_id,
        "context_version": session.context_version,
        "requirements": [
            {
                "id": item.id,
                "stable_identifier": item.stable_identifier,
                "description": item.description,
                "reason": item.reason,
                "affected_work": item.affected_work,
                "classification": item.classification,
                "resolution_state": item.resolution_state,
                "context_version": item.context_version,
            }
            for item in requirements
        ],
        "questions": [_clarification_question_response(item) for item in questions],
        "sufficiency": sufficiency,
    }


def _question_for_tenant(db: Session, *, tenant_id: int, session_id: str, question_id: str) -> ClarificationQuestion:
    question = db.query(ClarificationQuestion).filter(
        ClarificationQuestion.tenant_id == tenant_id,
        ClarificationQuestion.session_id == session_id,
        ClarificationQuestion.id == question_id,
    ).first()
    if question is None:
        raise HTTPException(status_code=404, detail="Clarification question not found")
    return question


def _validate_clarification_response(question: ClarificationQuestion, value: object) -> None:
    if question.response_type == "boolean" and not isinstance(value, bool):
        raise HTTPException(status_code=422, detail="This question requires a boolean response")
    if question.response_type == "number" and (not isinstance(value, (int, float)) or isinstance(value, bool)):
        raise HTTPException(status_code=422, detail="This question requires a number response")
    if question.response_type in {"short_text", "long_text"} and not isinstance(value, str):
        raise HTTPException(status_code=422, detail="This question requires a text response")
    if question.response_type == "date" and not isinstance(value, str):
        raise HTTPException(status_code=422, detail="This question requires a date response")
    if question.response_type == "single_select":
        if not isinstance(value, str) or value not in question.response_options:
            raise HTTPException(status_code=422, detail="This question requires one suggested option")
    if question.response_type == "multiple_select":
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            raise HTTPException(status_code=422, detail="This question requires a list of options")
    if question.response_type == "authorized_entity" and not isinstance(value, (str, int)):
        raise HTTPException(status_code=422, detail="This question requires an authorized entity reference")


@app.post("/api/onboarding/sessions/{session_id}/clarification/questions/{question_id}/answer")
def answer_clarification_question(
    session_id: str,
    question_id: str,
    payload: ClarificationAnswer,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if payload.context_version != session.context_version:
        raise HTTPException(status_code=409, detail="Stale context version")
    question = _question_for_tenant(db, tenant_id=tenant_id, session_id=session_id, question_id=question_id)
    if question.context_version != session.context_version:
        raise HTTPException(status_code=409, detail="Question belongs to a stale context version")
    _validate_clarification_response(question, payload.response_value)

    revision_count = db.query(ClarificationAnswerRevision).filter(
        ClarificationAnswerRevision.question_id == question_id
    ).count()
    claim = OnboardingClaim(
        id=str(uuid.uuid4()),
        claim_identity=f"clarification-{question.id}",
        session_id=session_id,
        tenant_id=tenant_id,
        claim_content=json.dumps(payload.response_value, ensure_ascii=True),
        origin="user",
        verification_state="confirmed" if payload.status == "answered" else "disputed",
        authority_state="non_authoritative",
        source_identifier=f"clarification-question:{question.id}",
        source_version=payload.context_version,
        source_excerpt=question.question_text,
        actor_user_id=actor.id,
    )
    db.add(claim)
    db.flush()
    answer = ClarificationAnswerRevision(
        tenant_id=tenant_id,
        session_id=session_id,
        question_id=question.id,
        requirement_id=question.requirement_id,
        context_version=payload.context_version,
        revision=revision_count + 1,
        response_value=payload.response_value,
        status=payload.status,
        justification=payload.justification,
        claim_id=claim.id,
        actor_user_id=actor.id,
    )
    db.add(answer)
    question.status = "disputed" if payload.status == "disputed" else "answered"
    requirement = db.get(ClarificationRequirement, question.requirement_id)
    if requirement is not None:
        requirement.resolution_state = "disputed" if payload.status == "disputed" else "answered"
        if payload.status == "answered":
            evidence_inventory = build_evidence_inventory(
                db,
                tenant_id=tenant_id,
                session_id=session_id,
                requesting_user_id=actor.id,
            )
            requirement.evidence_json = [{
                "requirement_fingerprint": _requirement_fingerprint(
                    tenant_id=tenant_id,
                    requirement_identifier=requirement.stable_identifier,
                    inventory=evidence_inventory,
                    organizational_context=_current_organizational_context(db, session=session),
                    operation_context=session.context_json or {},
                ),
                "source": "clarification_answer",
                "question_id": question.id,
            }]
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="clarification_answer_recorded",
        resource_type="clarification_question",
        resource_id=question.id,
        outcome="success",
        details={
            "revision": answer.revision,
            "context_version": payload.context_version,
            "status": payload.status,
            "claim_id": claim.id,
        },
    )
    return _clarification_question_response(question)


@app.post("/api/onboarding/sessions/{session_id}/clarification/questions/{question_id}/defer")
def defer_clarification_question(
    session_id: str,
    question_id: str,
    payload: ClarificationDefer,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if payload.context_version != session.context_version:
        raise HTTPException(status_code=409, detail="Stale context version")
    question = _question_for_tenant(db, tenant_id=tenant_id, session_id=session_id, question_id=question_id)
    revision_count = db.query(ClarificationAnswerRevision).filter(
        ClarificationAnswerRevision.question_id == question_id
    ).count()
    db.add(ClarificationAnswerRevision(
        tenant_id=tenant_id,
        session_id=session_id,
        question_id=question.id,
        requirement_id=question.requirement_id,
        context_version=payload.context_version,
        revision=revision_count + 1,
        response_value=None,
        status="deferred",
        justification=payload.justification,
        actor_user_id=actor.id,
    ))
    question.status = "deferred"
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="clarification_question_deferred",
        resource_type="clarification_question",
        resource_id=question.id,
        outcome="success",
        details={"context_version": payload.context_version, "justification": payload.justification},
    )
    return _clarification_question_response(question)


@app.post("/api/onboarding/sessions/{session_id}/clarification/questions/{question_id}/not-applicable")
def not_applicable_clarification_question(
    session_id: str,
    question_id: str,
    payload: ClarificationNotApplicable,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if payload.context_version != session.context_version:
        raise HTTPException(status_code=409, detail="Stale context version")
    question = _question_for_tenant(db, tenant_id=tenant_id, session_id=session_id, question_id=question_id)
    requirement = db.get(ClarificationRequirement, question.requirement_id)
    if (
        question.classification == "blocking"
        or (requirement is not None and requirement.classification == "blocking")
    ):
        raise HTTPException(
            status_code=422,
            detail="Blocking mandatory requirements cannot be bypassed by a not-applicable decision",
        )
    revision_count = db.query(ClarificationAnswerRevision).filter(
        ClarificationAnswerRevision.question_id == question_id
    ).count()
    db.add(ClarificationAnswerRevision(
        tenant_id=tenant_id,
        session_id=session_id,
        question_id=question.id,
        requirement_id=question.requirement_id,
        context_version=payload.context_version,
        revision=revision_count + 1,
        response_value=None,
        status="not_applicable",
        justification=payload.justification,
        actor_user_id=actor.id,
    ))
    question.status = "not_applicable"
    if requirement is not None:
        requirement.resolution_state = "not_applicable"
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="clarification_question_not_applicable",
        resource_type="clarification_question",
        resource_id=question.id,
        outcome="success",
        details={"context_version": payload.context_version, "justification": payload.justification},
    )
    return _clarification_question_response(question)


@app.get("/api/onboarding/sessions/{session_id}/clarification/history")
def clarification_history(
    session_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    rounds = db.query(ClarificationRound).filter(
        ClarificationRound.tenant_id == tenant_id,
        ClarificationRound.session_id == session_id,
    ).order_by(ClarificationRound.round_number.asc()).all()
    answers = db.query(ClarificationAnswerRevision).filter(
        ClarificationAnswerRevision.tenant_id == tenant_id,
        ClarificationAnswerRevision.session_id == session_id,
    ).order_by(ClarificationAnswerRevision.created_at.asc(), ClarificationAnswerRevision.revision.asc()).all()
    return {
        "session_id": session_id,
        "context_version": session.context_version,
        "rounds": [
            {
                "round_number": item.round_number,
                "context_version": item.context_version,
                "context_fingerprint": item.context_fingerprint,
                "requirement_fingerprint": item.requirement_fingerprint,
                "status": item.status,
                "termination_reason": item.termination_reason,
                "provider_available": item.provider_available,
                "provider_call_count": item.provider_call_count,
                "input_tokens": item.input_tokens,
                "output_tokens": item.output_tokens,
                "stage_duration_ms": item.stage_duration_ms,
                "generated_question_ids": item.generated_question_ids,
                "created_at": item.created_at,
                "completed_at": item.completed_at,
            }
            for item in rounds
        ],
        "answers": [
            {
                "id": item.id,
                "question_id": item.question_id,
                "requirement_id": item.requirement_id,
                "context_version": item.context_version,
                "revision": item.revision,
                "response_value": item.response_value,
                "status": item.status,
                "justification": item.justification,
                "claim_id": item.claim_id,
                "actor_user_id": item.actor_user_id,
                "created_at": item.created_at,
            }
            for item in answers
        ],
    }


@app.post("/api/onboarding/sessions/{session_id}/clarification/conflicts/resolve")
def resolve_clarification_conflict(
    session_id: str,
    payload: ClarificationConflictResolution,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if payload.context_version != session.context_version:
        raise HTTPException(status_code=409, detail="Stale context version")
    competing = db.query(OnboardingClaim).filter(
        OnboardingClaim.tenant_id == tenant_id,
        OnboardingClaim.session_id == session_id,
        OnboardingClaim.id == payload.resolved_claim_id,
    ).first()
    if competing is None:
        raise HTTPException(status_code=404, detail="Competing claim not found")

    resolved_claim = OnboardingClaim(
        id=str(uuid.uuid4()),
        claim_identity=competing.claim_identity,
        session_id=session_id,
        tenant_id=tenant_id,
        claim_content=payload.resolution_claim_content,
        origin="user",
        verification_state="confirmed",
        authority_state="non_authoritative",
        source_identifier=f"administrator-resolution:{payload.resolved_claim_id}",
        source_version=payload.context_version,
        source_excerpt=payload.justification,
        actor_user_id=actor.id,
        supersedes_claim_id=competing.id,
    )
    db.add(resolved_claim)
    db.flush()
    stale_groundings = db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.session_id == session_id,
        OrganizationalGroundingOperation.status == "current",
    ).all()
    for grounding in stale_groundings:
        grounding.status = "stale"
        grounding.stale_at = datetime.now(timezone.utc)
    requirements = db.query(ClarificationRequirement).filter(
        ClarificationRequirement.tenant_id == tenant_id,
        ClarificationRequirement.session_id == session_id,
        ClarificationRequirement.resolution_state.in_(["open", "disputed"]),
    ).all()
    for requirement in requirements:
        if requirement.stable_identifier == "claim:disputed":
            requirement.resolution_state = "resolved"
            requirement.resolved_at = datetime.now(timezone.utc)
    disputed_questions = db.query(ClarificationQuestion).filter(
        ClarificationQuestion.tenant_id == tenant_id,
        ClarificationQuestion.session_id == session_id,
        ClarificationQuestion.status == "disputed",
    ).all()
    for question in disputed_questions:
        question.status = "resolved"
        question.resolved_at = datetime.now(timezone.utc)
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="clarification_conflict_resolved",
        resource_type="onboarding_claim",
        resource_id=resolved_claim.id,
        outcome="success",
        details={
            "supersedes_claim_id": competing.id,
            "context_version": payload.context_version,
            "justification": payload.justification,
        },
    )
    return {
        "resolved_claim_id": resolved_claim.id,
        "supersedes_claim_id": competing.id,
        "verification_state": resolved_claim.verification_state,
        "authority_state": resolved_claim.authority_state,
        "context_version": payload.context_version,
    }


@app.get("/api/onboarding/sessions/{session_id}/clarification/sufficiency")
def clarification_sufficiency(
    session_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    requirements = reconcile_requirements(db, session=session, requesting_user_id=actor.id)
    return _clarification_sufficiency(
        db, session=session, requirements=requirements, requesting_user_id=actor.id,
    )


def _proposal_response(proposal: ConfigurationProposal) -> dict[str, object]:
    return {
        "id": proposal.id,
        "tenant_id": proposal.tenant_id,
        "session_id": proposal.session_id,
        "base_context_version": proposal.base_context_version,
        "proposal_version": proposal.proposal_version,
        "generation_fingerprint": proposal.generation_fingerprint,
        "status": proposal.status,
        "entities": proposal.entities_json,
        "dependencies": proposal.dependencies_json,
        "provenance": proposal.provenance_json,
        "sufficiency": proposal.sufficiency_json,
        "diagnostics": proposal.diagnostics_json,
        "provider": proposal.provider,
        "model": proposal.model,
        "created_by_user_id": proposal.created_by_user_id,
        "supersedes_proposal_id": proposal.supersedes_proposal_id,
        "stale_at": proposal.stale_at,
        "archived_at": proposal.archived_at,
        "created_at": proposal.created_at,
        "updated_at": proposal.updated_at,
    }


@app.post("/api/onboarding/sessions/{session_id}/proposal/generate")
def generate_configuration_proposal(
    session_id: str,
    payload: ConfigurationProposalGenerate,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if payload.context_version is not None and payload.context_version != session.context_version:
        raise HTTPException(status_code=409, detail="Stale context version")
    if session.status == "archived":
        raise HTTPException(status_code=409, detail="Archived onboarding sessions cannot generate proposals")

    context = build_proposal_context(db, session)
    generation_fingerprint = fingerprint(context)
    previous = db.query(ConfigurationProposal).filter(
        ConfigurationProposal.tenant_id == tenant_id,
        ConfigurationProposal.session_id == session_id,
        ConfigurationProposal.generation_fingerprint == generation_fingerprint,
    ).order_by(ConfigurationProposal.proposal_version.desc()).first()
    if previous is not None and previous.status != "stale":
        return _proposal_response(previous)

    raw, diagnostics = plan_configuration_proposal(context)
    if raw is None:
        return {
            "status": "unavailable",
            "session_id": session_id,
            "base_context_version": session.context_version,
            "provider_available": diagnostics["provider_available"],
            "provider_call_count": diagnostics["provider_call_count"],
            "input_tokens": diagnostics["input_tokens"],
            "output_tokens": diagnostics["output_tokens"],
            "duration_ms": diagnostics["duration_ms"],
            "estimated_cost": None,
            "reason": diagnostics.get("reason"),
        }

    try:
        entities = validate_and_normalize_proposal(raw)
    except Exception:
        raise HTTPException(status_code=422, detail="Provider returned invalid configuration proposal content")
    dependencies, dependency_issues = validate_dependencies(
        entities,
        raw.get("dependencies") if isinstance(raw.get("dependencies"), list) else [],
    )

    unresolved = db.query(ClarificationRequirement).filter(
        ClarificationRequirement.tenant_id == tenant_id,
        ClarificationRequirement.session_id == session_id,
        ClarificationRequirement.resolution_state.in_(["open", "disputed", "deferred"]),
    ).all()
    conflicting_claims = db.query(OnboardingClaim).filter(
        OnboardingClaim.tenant_id == tenant_id,
        OnboardingClaim.session_id == session_id,
        OnboardingClaim.verification_state == "disputed",
    ).count()
    approved_reference_count = db.query(ReferenceDocument).filter(
        ReferenceDocument.tenant_id == tenant_id,
        ReferenceDocument.approval_status == "approved",
    ).count()
    issues: list[dict[str, object]] = []
    states: set[str] = set()
    if unresolved:
        states.add("missing_operational_information")
        issues.append({
            "state": "missing_operational_information",
            "reason": "One or more clarification requirements remain unresolved.",
            "requirement_ids": [item.id for item in unresolved],
        })
    if not approved_reference_count:
        states.add("missing_authoritative_knowledge")
        issues.append({
            "state": "missing_authoritative_knowledge",
            "reason": "No approved tenant reference knowledge is available.",
            "requirement_ids": [],
        })
    if conflicting_claims:
        states.add("conflicting")
        issues.append({
            "state": "conflicting",
            "reason": "One or more organizational claims are disputed.",
            "requirement_ids": [],
        })
    if any(item.get("missing_knowledge") for item in entities["knowledge_requirements"]):
        states.add("unresolved")
    if dependency_issues:
        states.add("invalid_configuration")
        issues.append({
            "state": "invalid_configuration",
            "reason": "Dependency validation found proposal graph issues.",
            "dependency_issues": dependency_issues,
        })

    ai_suggestions = len(entities["roles"]) + len(entities["responsibilities"]) + len(entities["tasks"]) + len(entities["rubric_criteria"])
    if ai_suggestions:
        states.add("unverified_assumptions")
    if not states:
        sufficiency_state = "sufficient_draft_context"
    else:
        sufficiency_state = "unresolved" if "unresolved" in states else sorted(states)[0]
    sufficiency = {
        "state": sufficiency_state,
        "states": sorted(states),
        "issues": issues,
        "publication_ready": False,
    }

    entity_count = (
        len(entities["roles"])
        + len(entities["responsibilities"])
        + len(entities["tasks"])
        + len(entities["knowledge_requirements"])
        + len(entities["rubric_criteria"])
    )
    if entity_count > 100:
        sufficiency["state"] = "invalid_configuration"
        sufficiency["states"].append("invalid_configuration")
        sufficiency["issues"].append({
            "state": "invalid_configuration",
            "reason": "The proposal exceeds the 100 entity publication safeguard.",
            "entity_count": entity_count,
        })

    for existing in db.query(ConfigurationProposal).filter(
        ConfigurationProposal.tenant_id == tenant_id,
        ConfigurationProposal.session_id == session_id,
        ConfigurationProposal.status == "draft",
    ).all():
        existing.status = "superseded"
    stale_groundings = db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.session_id == session_id,
        OrganizationalGroundingOperation.status == "current",
    ).all()
    for grounding in stale_groundings:
        grounding.status = "stale"
        grounding.stale_at = datetime.now(timezone.utc)

    version = db.query(ConfigurationProposal).filter(
        ConfigurationProposal.tenant_id == tenant_id,
        ConfigurationProposal.session_id == session_id,
    ).count() + 1
    proposal = ConfigurationProposal(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        session_id=session_id,
        base_context_version=session.context_version,
        proposal_version=version,
        generation_fingerprint=generation_fingerprint,
        status="draft",
        entities_json=entities,
        dependencies_json=dependencies,
        provenance_json={
            "confirmed_claim_ids": [item["id"] for item in context["confirmed_claims"]],
            "clarification_answer_question_ids": [
                item["question_id"] for item in context["clarification_answers"]
            ],
            "approved_reference_ids": [
                item["reference_id"] for item in context["approved_references"]
            ],
            "ai_suggested_entity_types": [
                "roles",
                "responsibilities",
                "tasks",
                "knowledge_requirements",
                "rubric_criteria",
            ],
        },
        sufficiency_json=sufficiency,
        diagnostics_json={
            "provider_available": diagnostics["provider_available"],
            "provider_call_count": diagnostics["provider_call_count"],
            "input_tokens": diagnostics["input_tokens"],
            "output_tokens": diagnostics["output_tokens"],
            "duration_ms": diagnostics["duration_ms"],
            "dependency_issues": dependency_issues,
            "entity_count": entity_count,
            "estimated_cost": None,
        },
        provider=diagnostics.get("provider"),
        model=diagnostics.get("model"),
        created_by_user_id=actor.id,
    )
    db.add(proposal)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Configuration proposal generation is already in progress")
    db.refresh(proposal)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="configuration_proposal_generated",
        resource_type="configuration_proposal",
        resource_id=proposal.id,
        outcome="success",
        details={
            "proposal_version": proposal.proposal_version,
            "context_version": proposal.base_context_version,
            "generation_fingerprint": proposal.generation_fingerprint,
            "provider": proposal.provider,
            "model": proposal.model,
        },
    )
    return _proposal_response(proposal)


def _proposal_for_tenant(db: Session, *, tenant_id: int, session_id: str, proposal_id: str) -> ConfigurationProposal:
    proposal = db.query(ConfigurationProposal).filter(
        ConfigurationProposal.tenant_id == tenant_id,
        ConfigurationProposal.session_id == session_id,
        ConfigurationProposal.id == proposal_id,
    ).first()
    if proposal is None:
        raise HTTPException(status_code=404, detail="Configuration proposal not found")
    return proposal


@app.get("/api/onboarding/sessions/{session_id}/proposal")
def get_current_configuration_proposal(
    session_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _onboarding_session_for_tenant(db, tenant_id, session_id)
    proposal = db.query(ConfigurationProposal).filter(
        ConfigurationProposal.tenant_id == tenant_id,
        ConfigurationProposal.session_id == session_id,
    ).order_by(ConfigurationProposal.proposal_version.desc()).first()
    if proposal is None:
        raise HTTPException(status_code=404, detail="No configuration proposal exists")
    return _proposal_response(proposal)


@app.get("/api/onboarding/sessions/{session_id}/proposal/history")
def configuration_proposal_history(
    session_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _onboarding_session_for_tenant(db, tenant_id, session_id)
    proposals = db.query(ConfigurationProposal).filter(
        ConfigurationProposal.tenant_id == tenant_id,
        ConfigurationProposal.session_id == session_id,
    ).order_by(ConfigurationProposal.proposal_version.desc()).all()
    return [_proposal_response(item) for item in proposals]


@app.post("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/archive")
def archive_configuration_proposal(
    session_id: str,
    proposal_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    proposal = _proposal_for_tenant(
        db,
        tenant_id=tenant_id,
        session_id=session_id,
        proposal_id=proposal_id,
    )
    proposal.status = "archived"
    proposal.archived_at = datetime.now(timezone.utc)
    db.commit()
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="configuration_proposal_archived",
        resource_type="configuration_proposal",
        resource_id=proposal.id,
        outcome="success",
        details={"proposal_version": proposal.proposal_version},
    )
    return _proposal_response(proposal)


def _onboarding_document_response(document: OnboardingDocument) -> dict[str, object]:
    return {
        "id": document.id,
        "tenant_id": document.tenant_id,
        "session_id": document.session_id,
        "file_id": document.file_id,
        "reference_id": document.reference_id,
        "reference_version": document.reference_version,
        "filename": document.filename,
        "modality": document.modality,
        "content_hash": document.content_hash,
        "upload_actor_user_id": document.upload_actor_user_id,
        "upload_timestamp": document.upload_timestamp,
        "extraction_status": document.extraction_status,
        "extraction": document.extraction_json,
        "approval_status": document.approval_status,
        "created_at": document.created_at,
        "updated_at": document.updated_at,
    }


@app.post("/api/onboarding/sessions/{session_id}/documents/associate")
def associate_onboarding_document(
    session_id: str,
    payload: OnboardingDocumentAssociation,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if session.status == "archived":
        raise HTTPException(status_code=409, detail="Archived onboarding sessions cannot be edited")
    uploaded = db.query(UploadedFile).filter(
        UploadedFile.id == payload.file_id,
        UploadedFile.tenant_id == tenant_id,
        UploadedFile.is_valid.is_(True),
    ).first()
    if uploaded is None:
        raise HTTPException(status_code=404, detail="Uploaded file not found")

    extension = uploaded.original_name.lower().rsplit(".", 1)[-1] if "." in uploaded.original_name else ""
    modality = "markdown" if extension == "md" else "jpeg" if extension in {"jpg", "jpeg"} else "png" if extension == "png" else "unsupported"
    if modality == "unsupported":
        raise HTTPException(status_code=415, detail="Only Markdown, JPEG and PNG documents are supported")

    reference = None
    reference_version = payload.reference_version
    if payload.reference_id is not None:
        reference = db.query(ReferenceDocument).filter(
            ReferenceDocument.id == payload.reference_id,
            ReferenceDocument.tenant_id == tenant_id,
        ).first()
        if reference is None:
            raise HTTPException(status_code=404, detail="Reference not found")
        reference_version = reference.version if reference_version is None else reference_version
        if reference_version != reference.version:
            raise HTTPException(status_code=409, detail="Reference version mismatch")

    approval_status = "unapproved"
    if reference is not None:
        approval_status = {
            "approved": "approved",
            "pending": "pending",
            "rejected": "rejected",
            "revoked": "revoked",
            "superseded": "superseded",
        }.get(reference.approval_status, "unapproved")

    existing = db.query(OnboardingDocument).filter(
        OnboardingDocument.tenant_id == tenant_id,
        OnboardingDocument.session_id == session_id,
        OnboardingDocument.file_id == uploaded.id,
    ).first()
    if existing is None:
        existing = db.query(OnboardingDocument).filter(
            OnboardingDocument.tenant_id == tenant_id,
            OnboardingDocument.session_id == session_id,
            OnboardingDocument.content_hash == uploaded.checksum,
        ).first()
    if existing is not None:
        if reference is not None:
            existing.reference_id = reference.id
            existing.reference_version = reference.version
            existing.approval_status = approval_status
            db.commit()
            db.refresh(existing)
        return _onboarding_document_response(existing)

    document = OnboardingDocument(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        session_id=session_id,
        file_id=uploaded.id,
        reference_id=reference.id if reference else None,
        reference_version=reference_version,
        filename=uploaded.original_name,
        modality=modality,
        content_hash=uploaded.checksum,
        upload_actor_user_id=actor.id,
        upload_timestamp=datetime.now(timezone.utc),
        extraction_status="not_applicable" if modality != "markdown" else "pending",
        extraction_json={
            "visual_content_evaluated": False,
            "content_hash": uploaded.checksum,
            "provider_calls": 0,
        } if modality != "markdown" else {
            "visual_content_evaluated": False,
            "content_hash": uploaded.checksum,
        },
        approval_status=approval_status,
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="onboarding_document_associated",
        resource_type="onboarding_document",
        resource_id=document.id,
        outcome="success",
        details={
            "file_id": uploaded.id,
            "reference_id": reference.id if reference else None,
            "reference_version": reference_version,
            "modality": modality,
            "content_hash": uploaded.checksum,
        },
    )
    return _onboarding_document_response(document)


@app.post("/api/onboarding/sessions/{session_id}/documents/upload")
def upload_onboarding_document(
    session_id: str,
    file: UploadFile = File(...),
    reference_id: int | None = Form(default=None),
    reference_version: int | None = Form(default=None),
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if session.status == "archived":
        raise HTTPException(status_code=409, detail="Archived onboarding sessions cannot be edited")
    content = file.file.read(settings.MAX_FILE_SIZE + 1)
    if len(content) > settings.MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="File exceeds size limit")
    filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    extension = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if extension not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Unsupported file type")
    content_type = (file.content_type or "").split(";", 1)[0].strip().lower()
    accepted = {
        "md": {"text/markdown", "text/plain"},
        "jpg": {"image/jpeg"},
        "jpeg": {"image/jpeg"},
        "png": {"image/png"},
    }
    if content_type not in accepted[extension]:
        raise HTTPException(status_code=400, detail="File content type does not match its extension")
    if extension == "md":
        try:
            markdown = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=422, detail="Markdown file must contain valid UTF-8 text") from exc
        if "\x00" in markdown:
            raise HTTPException(status_code=400, detail="Markdown file contains invalid binary data")
    else:
        expected_format = "PNG" if extension == "png" else "JPEG"
        signature = b"\x89PNG\r\n\x1a\n" if extension == "png" else b"\xff\xd8\xff"
        if not content.startswith(signature):
            raise HTTPException(status_code=400, detail="File signature does not match its extension")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(content)) as image:
                    if image.format != expected_format:
                        raise HTTPException(status_code=400, detail="File signature does not match its extension")
                    image.load()
        except HTTPException:
            raise
        except (
            UnidentifiedImageError,
            OSError,
            SyntaxError,
            ValueError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ) as exc:
            raise HTTPException(status_code=400, detail="Image file is invalid or corrupted") from exc

    checksum = hashlib.sha256(content).hexdigest()
    uploaded = db.query(UploadedFile).filter(
        UploadedFile.tenant_id == tenant_id,
        UploadedFile.checksum == checksum,
        UploadedFile.size_bytes == len(content),
        UploadedFile.content_type == content_type,
        UploadedFile.is_valid.is_(True),
    ).first()
    if uploaded is None:
        try:
            object_key, checksum, size_bytes = storage_service.save_bytes(
                tenant_id, actor.id, filename, content, content_type
            )
        except (StorageError, OSError) as exc:
            raise HTTPException(status_code=503, detail="File storage is temporarily unavailable") from exc
        uploaded = UploadedFile(
            tenant_id=tenant_id,
            user_id=actor.id,
            original_name=filename,
            stored_name=filename,
            object_key=object_key,
            content_type=content_type,
            checksum=checksum,
            size_bytes=size_bytes,
            storage_backend=storage_service.backend,
            is_valid=True,
        )
        db.add(uploaded)
        try:
            db.flush()
        except SQLAlchemyError as exc:
            db.rollback()
            raise HTTPException(status_code=503, detail="Uploaded file record could not be saved") from exc
    else:
        size_bytes = uploaded.size_bytes

    reference = None
    if reference_id is not None:
        reference = db.query(ReferenceDocument).filter(
            ReferenceDocument.id == reference_id,
            ReferenceDocument.tenant_id == tenant_id,
        ).first()
        if reference is None:
            db.rollback()
            raise HTTPException(status_code=404, detail="Reference not found")
        if reference_version is not None and reference_version != reference.version:
            db.rollback()
            raise HTTPException(status_code=409, detail="Reference version mismatch")
        reference_version = reference.version

    modality = "markdown" if extension == "md" else "jpeg" if extension in {"jpg", "jpeg"} else "png"
    existing_document = db.query(OnboardingDocument).filter(
        OnboardingDocument.tenant_id == tenant_id,
        OnboardingDocument.session_id == session_id,
        OnboardingDocument.content_hash == checksum,
    ).first()
    if existing_document is not None:
        if reference is not None:
            existing_document.reference_id = reference.id
            existing_document.reference_version = reference.version
        db.commit()
        db.refresh(existing_document)
        return _onboarding_document_response(existing_document)
    approval_status = (
        "approved" if reference is not None and reference.approval_status == "approved"
        else "pending" if reference is not None and reference.approval_status == "pending"
        else "rejected" if reference is not None and reference.approval_status == "rejected"
        else "revoked" if reference is not None and reference.approval_status == "revoked"
        else "superseded" if reference is not None and reference.approval_status == "superseded"
        else "unapproved"
    )
    document = OnboardingDocument(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        session_id=session_id,
        file_id=uploaded.id,
        reference_id=reference.id if reference else None,
        reference_version=reference_version,
        filename=filename,
        modality=modality,
        content_hash=checksum,
        upload_actor_user_id=actor.id,
        upload_timestamp=datetime.now(timezone.utc),
        extraction_status="not_applicable" if modality != "markdown" else "pending",
        extraction_json={
            "visual_content_evaluated": False,
            "content_hash": checksum,
        },
        approval_status=approval_status,
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="onboarding_document_uploaded",
        resource_type="onboarding_document",
        resource_id=document.id,
        outcome="success",
        details={"file_id": uploaded.id, "filename": filename, "content_hash": checksum, "modality": modality},
    )
    return _onboarding_document_response(document)


@app.get("/api/onboarding/sessions/{session_id}/documents")
def list_onboarding_documents(
    session_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _onboarding_session_for_tenant(db, tenant_id, session_id)
    documents = db.query(OnboardingDocument).filter(
        OnboardingDocument.tenant_id == tenant_id,
        OnboardingDocument.session_id == session_id,
    ).order_by(OnboardingDocument.created_at.asc()).all()
    return [_onboarding_document_response(document) for document in documents]


@app.post("/api/onboarding/sessions/{session_id}/documents/{document_id}/extract")
def extract_onboarding_document(
    session_id: str,
    document_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    document = db.query(OnboardingDocument).filter(
        OnboardingDocument.id == document_id,
        OnboardingDocument.tenant_id == tenant_id,
        OnboardingDocument.session_id == session_id,
    ).first()
    if document is None:
        raise HTTPException(status_code=404, detail="Onboarding document not found")
    if session.status == "archived":
        raise HTTPException(status_code=409, detail="Archived onboarding sessions cannot be edited")
    if document.modality != "markdown":
        document.extraction_status = "not_applicable"
        document.extraction_json = {
            "visual_content_evaluated": False,
            "content_hash": document.content_hash,
            "reason": "Image content is preserved but not inferred.",
            "provider_calls": 0,
        }
        db.commit()
        return _onboarding_document_response(document)

    existing_claim_count = db.query(OnboardingExtractedClaim).filter(
        OnboardingExtractedClaim.document_id == document.id,
        OnboardingExtractedClaim.tenant_id == tenant_id,
    ).count()
    if existing_claim_count and document.extraction_status in {"extracted", "partial"}:
        return _onboarding_document_response(document)

    uploaded = db.query(UploadedFile).filter(
        UploadedFile.id == document.file_id,
        UploadedFile.tenant_id == tenant_id,
    ).first()
    if uploaded is None:
        raise HTTPException(status_code=404, detail="Uploaded document not found")
    try:
        content = storage_service.read_bytes(tenant_id, uploaded.user_id, uploaded.object_key)
    except (StorageError, OSError, ValueError, FileNotFoundError) as exc:
        document.extraction_status = "failed"
        document.extraction_json = {"reason": "Document content could not be read.", "provider_calls": 0}
        db.commit()
        raise HTTPException(status_code=503, detail="Onboarding document storage is temporarily unavailable") from exc
    if not storage_service.verify_checksum(content, uploaded.checksum):
        document.extraction_status = "failed"
        document.extraction_json = {"reason": "Document content hash mismatch.", "provider_calls": 0}
        db.commit()
        raise HTTPException(status_code=409, detail="Document content hash mismatch")

    result = extract_markdown_claims(content)
    document.extraction_status = result["status"]
    document.extraction_json = result

    reference = None
    if document.reference_id is not None:
        reference = db.query(ReferenceDocument).filter(
            ReferenceDocument.id == document.reference_id,
            ReferenceDocument.tenant_id == tenant_id,
        ).first()
        if reference is not None and reference.version != document.reference_version:
            document.approval_status = "superseded"

    for claim in result["claims"]:
        authoritative = (
            reference is not None
            and reference.approval_status == "approved"
            and reference.version == document.reference_version
        )
        extracted = OnboardingExtractedClaim(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            session_id=session_id,
            document_id=document.id,
            claim_identity=claim["claim_identity"],
            claim_content=claim["claim_content"],
            source_file_id=uploaded.id,
            source_reference_id=reference.id if reference else None,
            source_version=reference.version if authoritative else document.reference_version,
            exact_excerpt=claim["exact_excerpt"],
            content_hash=document.content_hash,
            origin="document",
            verification_state="confirmed" if authoritative else "unverified",
            authority_state="approved" if authoritative else "non_authoritative",
            extraction_actor=f"deterministic:{actor.id}",
            extracted_at=datetime.now(timezone.utc),
        )
        db.add(extracted)
        db.add(OnboardingClaim(
            id=str(uuid.uuid4()),
            claim_identity=claim["claim_identity"],
            session_id=session_id,
            tenant_id=tenant_id,
            claim_content=claim["claim_content"],
            origin="document",
            verification_state="confirmed" if authoritative else "unverified",
            authority_state="approved" if authoritative else "non_authoritative",
            source_identifier=str(reference.id) if reference else str(uploaded.id),
            source_version=reference.version if reference else None,
            source_excerpt=claim["exact_excerpt"],
            actor_user_id=actor.id,
        ))

    db.commit()
    db.refresh(document)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="onboarding_document_extracted",
        resource_type="onboarding_document",
        resource_id=document.id,
        outcome="success",
        details={"status": document.extraction_status, "claim_count": len(result["claims"])},
    )
    return _onboarding_document_response(document)


@app.get("/api/onboarding/sessions/{session_id}/claims")
def list_onboarding_extracted_claims(
    session_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _onboarding_session_for_tenant(db, tenant_id, session_id)
    claims = db.query(OnboardingExtractedClaim).filter(
        OnboardingExtractedClaim.tenant_id == tenant_id,
        OnboardingExtractedClaim.session_id == session_id,
    ).order_by(OnboardingExtractedClaim.created_at.asc()).all()
    return [
        {
            "id": claim.id,
            "tenant_id": claim.tenant_id,
            "session_id": claim.session_id,
            "document_id": claim.document_id,
            "claim_identity": claim.claim_identity,
            "claim_content": claim.claim_content,
            "source_file_id": claim.source_file_id,
            "source_reference_id": claim.source_reference_id,
            "source_version": claim.source_version,
            "exact_excerpt": claim.exact_excerpt,
            "content_hash": claim.content_hash,
            "origin": claim.origin,
            "verification_state": claim.verification_state,
            "authority_state": claim.authority_state,
            "extraction_actor": claim.extraction_actor,
            "extracted_at": claim.extracted_at,
            "supersedes_claim_id": claim.supersedes_claim_id,
        }
        for claim in claims
    ]


def _grounding_response(operation: OrganizationalGroundingOperation) -> dict[str, object]:
    return {
        "id": operation.id,
        "tenant_id": operation.tenant_id,
        "session_id": operation.session_id,
        "proposal_id": operation.proposal_id,
        "proposal_version": operation.proposal_version,
        "context_version": operation.context_version,
        "grounding_fingerprint": operation.grounding_fingerprint,
        "status": operation.status,
        "states": operation.states_json,
        "conflicts": operation.conflicts_json,
        "unresolved": operation.unresolved_json,
        "instrumentation": operation.instrumentation_json,
        "source_snapshot": operation.source_snapshot_json,
        "actor_user_id": operation.actor_user_id,
        "stale_at": operation.stale_at,
        "created_at": operation.created_at,
        "updated_at": operation.updated_at,
    }


@app.post("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/ground")
def ground_configuration_proposal_knowledge(
    session_id: str,
    proposal_id: str,
    payload: KnowledgeGroundRequest,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    if payload.context_version is not None and payload.context_version != session.context_version:
        raise HTTPException(status_code=409, detail="Stale context version")
    proposal = _proposal_for_tenant(
        db,
        tenant_id=tenant_id,
        session_id=session_id,
        proposal_id=proposal_id,
    )

    approved_candidates = db.query(ReferenceDocument).filter(
        ReferenceDocument.tenant_id == tenant_id,
        ReferenceDocument.approval_status == "approved",
    ).all()
    approved = [
        item
        for item in approved_candidates
        if authorize_reference_document(
            db,
            user=actor,
            tenant_id=tenant_id,
            document=item,
            operation="retrieve",
        ).allowed
    ]
    snapshot = [
        {"reference_id": item.id, "version": item.version, "approval_status": item.approval_status}
        for item in approved
    ]
    result = ground_configuration_proposal(
        db,
        tenant_id=tenant_id,
        session_id=session_id,
        proposal=proposal,
        context_version=session.context_version,
        requesting_user_id=actor.id,
    )
    previous = db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.session_id == session_id,
        OrganizationalGroundingOperation.proposal_id == proposal_id,
        OrganizationalGroundingOperation.grounding_fingerprint == result["fingerprint"],
        OrganizationalGroundingOperation.status == "current",
    ).first()
    if previous is not None:
        return _grounding_response(previous)

    for existing in db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.session_id == session_id,
        OrganizationalGroundingOperation.proposal_id == proposal_id,
        OrganizationalGroundingOperation.status == "current",
    ).all():
        existing.status = "superseded"

    unresolved_states = {
        item["knowledge_requirement_id"]: item
        for item in result["states"]
        if item["state"] in {
            "missing_authoritative_knowledge",
            "ambiguous",
            "conflicting",
            "unverified",
            "unavailable_reference",
            "stale_reference",
            "partially_grounded",
        }
    }
    for knowledge_id, state in unresolved_states.items():
        stable_identifier = f"knowledge:{knowledge_id}"
        requirement = db.query(ClarificationRequirement).filter(
            ClarificationRequirement.tenant_id == tenant_id,
            ClarificationRequirement.session_id == session_id,
            ClarificationRequirement.stable_identifier == stable_identifier,
            ClarificationRequirement.context_version == session.context_version,
        ).first()
        if requirement is None:
            db.add(ClarificationRequirement(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                session_id=session_id,
                context_version=session.context_version,
                stable_identifier=stable_identifier,
                description=f"Which approved organizational evidence establishes {knowledge_id}?",
                reason=str(state["reason"]),
                affected_work=" ".join(str(value) for value in state["affected_entity"]),
                expected_type="authorized_entity",
                classification="blocking",
                evidence_json=state["retrieved_evidence"],
                missing_information=state["missing_information"],
                conflicting_claim_ids=[],
                resolution_state="open",
            ))
        elif requirement.resolution_state in {"resolved", "answered", "not_applicable"}:
            requirement.resolution_state = "open"
            requirement.resolved_at = None
            requirement.reason = str(state["reason"])
            requirement.evidence_json = state["retrieved_evidence"]
            requirement.missing_information = state["missing_information"]

    operation = OrganizationalGroundingOperation(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        session_id=session_id,
        proposal_id=proposal_id,
        proposal_version=proposal.proposal_version,
        context_version=session.context_version,
        grounding_fingerprint=result["fingerprint"],
        status="current",
        states_json=result["states"],
        conflicts_json=result["conflicts"],
        unresolved_json=result["unresolved"],
        instrumentation_json=result["instrumentation"],
        source_snapshot_json=result["source_snapshot"],
        actor_user_id=actor.id,
    )
    db.add(operation)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Knowledge grounding operation is already in progress")
    db.refresh(operation)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="organizational_knowledge_grounded",
        resource_type="organizational_grounding_operation",
        resource_id=operation.id,
        outcome="success",
        details={
            "proposal_id": proposal_id,
            "proposal_version": proposal.proposal_version,
            "context_version": session.context_version,
            "grounding_fingerprint": result["fingerprint"],
            "approved_reference_snapshot": snapshot,
        },
    )
    return _grounding_response(operation)


@app.post("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/re-ground")
def re_ground_configuration_proposal_knowledge(
    session_id: str,
    proposal_id: str,
    payload: KnowledgeGroundRequest,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    return ground_configuration_proposal_knowledge(
        session_id=session_id,
        proposal_id=proposal_id,
        payload=payload,
        actor=actor,
        tenant_id=tenant_id,
        db=db,
    )


@app.get("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/grounding")
def get_configuration_proposal_grounding(
    session_id: str,
    proposal_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _onboarding_session_for_tenant(db, tenant_id, session_id)
    operation = db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.session_id == session_id,
        OrganizationalGroundingOperation.proposal_id == proposal_id,
    ).order_by(OrganizationalGroundingOperation.created_at.desc()).first()
    if operation is None:
        raise HTTPException(status_code=404, detail="No knowledge grounding result exists")
    return _grounding_response(operation)


@app.get("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/grounding/history")
def configuration_proposal_grounding_history(
    session_id: str,
    proposal_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _onboarding_session_for_tenant(db, tenant_id, session_id)
    operations = db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.session_id == session_id,
        OrganizationalGroundingOperation.proposal_id == proposal_id,
    ).order_by(OrganizationalGroundingOperation.created_at.desc()).all()
    return [_grounding_response(operation) for operation in operations]


def _proposed_entity(
    proposal: ConfigurationProposal,
    entity_type: str,
    entity_id: str,
) -> tuple[str, dict[str, Any] | None]:
    type_map = {
        "role": "roles",
        "professional_role": "roles",
        "responsibility": "responsibilities",
        "professional_responsibility": "responsibilities",
        "task": "tasks",
        "task_definition": "tasks",
        "rubric": "rubric_criteria",
        "rubric_criterion": "rubric_criteria",
        "knowledge": "knowledge_requirements",
        "knowledge_requirement": "knowledge_requirements",
    }
    collection = type_map.get(entity_type, entity_type)
    for item in (proposal.entities_json or {}).get(collection, []) or []:
        if not isinstance(item, dict):
            continue
        item_id = item.get("entity_id") or item.get("id") or item.get("key")
        if str(item_id) == entity_id:
            return collection, item
    return collection, None


def _entity_fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=True, default=str).encode("utf-8")
    ).hexdigest()


def _json_safe(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=True, default=str))


def _proposal_readiness(
    db: Session,
    *,
    tenant_id: int,
    session: OnboardingSession,
    proposal: ConfigurationProposal,
    selected_group: list[str] | None = None,
) -> dict[str, Any]:
    blockers: list[dict[str, Any]] = []
    advisories: list[dict[str, Any]] = []
    entities = proposal.entities_json or {}
    if proposal.status != "draft":
        blockers.append({"code": "proposal_not_draft", "entity_id": proposal.id, "entity_type": "proposal", "reason": f"Proposal status is {proposal.status}."})
    if proposal.base_context_version != session.context_version:
        blockers.append({"code": "context_version_stale", "entity_id": proposal.id, "entity_type": "proposal", "reason": "Proposal is based on a stale organizational context version."})

    expansion = db.query(ExpansionSession).filter(
        ExpansionSession.tenant_id == tenant_id,
        ExpansionSession.onboarding_session_id == session.id,
    ).first()
    if expansion is not None:
        baseline_inventory = expansion.inventory_json or {}
        current_inventory = _expansion_inventory(db, tenant_id)
        stable_sections = [
            "professional_roles",
            "responsibilities",
            "tasks",
            "rubrics",
            "approved_references",
        ]
        baseline_stable = {key: baseline_inventory.get(key, []) for key in stable_sections}
        current_stable = {key: current_inventory.get(key, []) for key in stable_sections}
        if _entity_fingerprint(baseline_stable) != _entity_fingerprint(current_stable):
            blockers.append({
                "code": "configuration_inventory_stale",
                "entity_id": expansion.id,
                "entity_type": "expansion",
                "reason": "The existing tenant configuration changed since this expansion baseline was captured.",
            })

    grounding = db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.session_id == session.id,
        OrganizationalGroundingOperation.proposal_id == proposal.id,
        OrganizationalGroundingOperation.status == "current",
    ).order_by(OrganizationalGroundingOperation.created_at.desc()).first()
    if grounding is None:
        blockers.append({"code": "grounding_missing", "entity_id": proposal.id, "entity_type": "proposal", "reason": "No current organizational grounding exists."})
    elif grounding.proposal_version != proposal.proposal_version or grounding.context_version != session.context_version:
        blockers.append({"code": "grounding_stale", "entity_id": proposal.id, "entity_type": "proposal", "reason": "Grounding is stale for the current proposal or context version."})

    source_snapshot = (
        grounding.source_snapshot_json
        if grounding is not None
        else {}
    )
    snapshot_references = (
        source_snapshot.get("approved_references", [])
        if isinstance(source_snapshot, dict)
        else []
    )
    for snapshot in snapshot_references:
        if not isinstance(snapshot, dict):
            continue
        try:
            reference_id = int(snapshot["reference_id"])
            reference_version = int(snapshot["version"])
        except (KeyError, TypeError, ValueError):
            continue
        reference = db.query(ReferenceDocument).filter(
            ReferenceDocument.id == reference_id,
            ReferenceDocument.tenant_id == tenant_id,
        ).first()
        if (
            reference is None
            or reference.approval_status != "approved"
            or reference.version != reference_version
        ):
            blockers.append({
                "code": "reference_authority_changed",
                "entity_id": str(reference_id),
                "entity_type": "reference",
                "reason": "An exact grounding reference was revoked, superseded or changed after readiness began.",
            })

    selected = set(selected_group or [])
    selected_entity_ids: set[str] = set()
    if selected:
        selected_entity_ids.update(selected)
    else:
        for collection_name in ("roles", "responsibilities", "tasks", "rubric_criteria", "knowledge_requirements"):
            for item in entities.get(collection_name, []) or []:
                if isinstance(item, dict):
                    selected_entity_ids.add(str(item.get("entity_id") or item.get("id") or item.get("key")))

    # Dependency closure: responsibilities belong to roles, tasks belong to roles,
    # responsibilities, rubrics and knowledge requirements.
    closure = set(selected_entity_ids)
    explicitly_selected_tasks = {
        str(task.get("entity_id") or "")
        for task in entities.get("tasks", []) or []
        if str(task.get("entity_id") or "") in selected_entity_ids
    }
    explicitly_selected_task_roles = {
        str(role_id)
        for task in entities.get("tasks", []) or []
        if str(task.get("entity_id") or "") in explicitly_selected_tasks
        for role_id in task.get("eligible_role_entity_ids", []) or []
    }
    changed = True
    while changed:
        changed = False
        for task in entities.get("tasks", []) or []:
            task_id = str(task.get("entity_id") or "")
            if task_id in closure:
                for item in (
                    task.get("eligible_role_entity_ids", [])
                    + task.get("responsibility_entity_ids", [])
                    + task.get("rubric_criterion_ids", [])
                    + task.get("knowledge_requirement_ids", [])
                    + task.get("dependency_ids", [])
                ):
                    if item and str(item) not in closure:
                        closure.add(str(item))
                        changed = True
            else:
                task_role_ids = {
                    str(role_id) for role_id in task.get("eligible_role_entity_ids", []) or []
                }
                if (
                    task_role_ids.intersection(selected_entity_ids)
                    and not task_role_ids.intersection(explicitly_selected_task_roles)
                ):
                    closure.add(task_id)
                    changed = True
                    for item in (
                        task.get("eligible_role_entity_ids", [])
                        + task.get("responsibility_entity_ids", [])
                        + task.get("rubric_criterion_ids", [])
                        + task.get("knowledge_requirement_ids", [])
                        + task.get("dependency_ids", [])
                    ):
                        if item and str(item) not in closure:
                            closure.add(str(item))
                            changed = True
        for responsibility in entities.get("responsibilities", []) or []:
            entity_id = str(responsibility.get("entity_id") or "")
            role_id = str(responsibility.get("role_entity_id") or "")
            role_selected = role_id in selected_entity_ids
            if entity_id in closure or (
                role_selected and role_id not in explicitly_selected_task_roles
            ):
                if entity_id not in closure:
                    closure.add(entity_id)
                    changed = True
                if role_id and role_id not in closure:
                    closure.add(role_id)
                    changed = True

    if selected_group is not None and closure != set(selected_group):
        missing = sorted(closure - set(selected_group))
        for entity_id in missing:
            blockers.append({
                "code": "dependency_closure_missing",
                "entity_id": entity_id,
                "entity_type": "dependency",
                "reason": "The selected publication group omits a required dependency.",
            })

    for collection_name in ("roles", "responsibilities", "tasks", "rubric_criteria", "knowledge_requirements"):
        id_key = "key" if collection_name == "rubric_criteria" else "entity_id"
        for item in entities.get(collection_name, []) or []:
            if not isinstance(item, dict):
                continue
            entity_id = str(item.get(id_key) or item.get("entity_id") or item.get("id") or "")
            if selected and entity_id not in closure:
                continue
            latest = db.query(ProposalReviewDecision).filter(
                ProposalReviewDecision.tenant_id == tenant_id,
                ProposalReviewDecision.session_id == session.id,
                ProposalReviewDecision.proposal_id == proposal.id,
                ProposalReviewDecision.proposal_version == proposal.proposal_version,
                ProposalReviewDecision.entity_type.in_([
                    collection_name[:-1] if collection_name.endswith("s") else collection_name,
                    "role" if collection_name == "roles" else "",
                    "professional_role" if collection_name == "roles" else "",
                    "responsibility" if collection_name == "responsibilities" else "",
                    "task" if collection_name == "tasks" else "",
                    "rubric" if collection_name == "rubric_criteria" else "",
                    "knowledge" if collection_name == "knowledge_requirements" else "",
                ]),
                ProposalReviewDecision.entity_id == entity_id,
            ).order_by(ProposalReviewDecision.created_at.desc()).first()
            if latest is None:
                blockers.append({"code": "entity_not_reviewed", "entity_id": entity_id, "entity_type": collection_name, "reason": "The entity has no review decision for the current proposal version."})
            elif latest.decision == "rejected":
                blockers.append({"code": "entity_rejected", "entity_id": entity_id, "entity_type": collection_name, "reason": "The entity was rejected."})
            elif latest.decision in {"requires_clarification", "blocked"}:
                blockers.append({"code": "entity_blocked", "entity_id": entity_id, "entity_type": collection_name, "reason": f"The entity is {latest.decision}."})
            elif latest.decision not in {"accepted", "edited", "published"}:
                blockers.append({"code": "entity_not_accepted", "entity_id": entity_id, "entity_type": collection_name, "reason": "The entity is not accepted."})

    dependency_graph: dict[str, list[str]] = {}
    for task in entities.get("tasks", []) or []:
        if not isinstance(task, dict):
            continue
        task_id = str(task.get("entity_id") or "")
        dependency_graph[task_id] = [str(item) for item in task.get("dependency_ids", []) or []]
    for responsibility in entities.get("responsibilities", []) or []:
        if not isinstance(responsibility, dict):
            continue
        responsibility_id = str(responsibility.get("entity_id") or "")
        dependencies = responsibility.get("dependency_ids", []) or []
        dependency_graph[responsibility_id] = [str(item) for item in dependencies]

    visiting: set[str] = set()
    visited: set[str] = set()

    def has_cycle(node: str) -> bool:
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        for dependency in dependency_graph.get(node, []):
            if has_cycle(dependency):
                return True
        visiting.remove(node)
        visited.add(node)
        return False

    for node in closure:
        if has_cycle(node):
            blockers.append({
                "code": "circular_dependency",
                "entity_id": node,
                "entity_type": "dependency",
                "reason": "A circular configuration dependency is invalid.",
            })
            break

    if grounding is not None and grounding.status == "current":
        for state in grounding.states_json or []:
            affected = {str(item) for item in (state.get("affected_entity") or [])}
            knowledge_id = str(state.get("knowledge_requirement_id") or "")
            if knowledge_id:
                affected.add(knowledge_id)
            if selected_group is not None and affected.isdisjoint(closure):
                continue
            if state.get("state") not in {"authoritative", "grounded", "supported", "not_applicable"}:
                for entity_id in affected or {"proposal"}:
                    blockers.append({
                        "code": "knowledge_not_grounded",
                        "entity_id": str(entity_id),
                        "entity_type": "knowledge_requirement",
                        "reason": str(state.get("reason") or state.get("state")),
                        "grounding_state": state.get("state"),
                    })
            elif state.get("state") == "not_applicable":
                knowledge_items = {
                    str(item.get("entity_id")): item
                    for item in entities.get("knowledge_requirements", []) or []
                    if isinstance(item, dict)
                }
                if knowledge_id in knowledge_items and knowledge_items[knowledge_id].get("classification") == "required":
                    for entity_id in affected or {knowledge_id or "proposal"}:
                        blockers.append({
                            "code": "mandatory_knowledge_not_applicable",
                            "entity_id": str(entity_id),
                            "entity_type": "knowledge_requirement",
                            "reason": "Mandatory knowledge cannot be treated as not-applicable.",
                            "grounding_state": "not_applicable",
                        })

    rubric = entities.get("rubric_criteria", []) or []
    task_rubrics: dict[str, list[dict[str, Any]]] = {}
    for task in entities.get("tasks", []) or []:
        task_id = str(task.get("entity_id") or "")
        if task_id not in closure:
            continue
        task_criteria = [
            item for item in rubric
            if isinstance(item, dict)
            and str(item.get("key") or "") in set(task.get("rubric_criterion_ids") or [])
        ]
        if task_criteria:
            task_rubrics[task_id] = task_criteria
    if task_rubrics:
        for task_id, criteria in task_rubrics.items():
            weights = [int(item.get("provisional_weight", 0)) for item in criteria]
            if sum(weights) != 100:
                blockers.append({"code": "rubric_weights_invalid", "entity_id": task_id, "entity_type": "task_rubric", "reason": "Rubric weights for this task must sum to 100."})
            thresholds = [
                int(item["passing_threshold"])
                for item in criteria
                if isinstance(item.get("passing_threshold"), int)
                and 0 <= int(item["passing_threshold"]) <= 100
            ]
            if not thresholds:
                blockers.append({
                    "code": "rubric_passing_threshold_missing",
                    "entity_id": task_id,
                    "entity_type": "task_rubric",
                    "reason": "A task-compatible rubric passing threshold is missing.",
                })
            elif len(set(thresholds)) != 1:
                blockers.append({
                    "code": "rubric_passing_threshold_conflict",
                    "entity_id": task_id,
                    "entity_type": "task_rubric",
                    "reason": "The task-compatible rubric has conflicting passing thresholds.",
                })
    elif rubric:
        weights = [int(item.get("provisional_weight", 0)) for item in rubric if isinstance(item, dict)]
        if sum(weights) != 100:
            blockers.append({"code": "rubric_weights_invalid", "entity_id": "rubric", "entity_type": "rubric", "reason": "Standalone rubric weights must sum to 100."})

    return {
        "ready": not blockers,
        "proposal_id": proposal.id,
        "proposal_version": proposal.proposal_version,
        "context_version": session.context_version,
        "blocking_reasons": blockers,
        "advisory_requirements": advisories,
        "selected_group": sorted(closure),
        "grounding_status": grounding.status if grounding is not None else "missing",
        "grounding_fingerprint": grounding.grounding_fingerprint if grounding is not None else None,
    }


@app.post("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/entities/{entity_type}/{entity_id}/review")
def review_configuration_proposal_entity(
    session_id: str,
    proposal_id: str,
    entity_type: str,
    entity_id: str,
    payload: ProposalEntityReviewRequest,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    proposal = _proposal_for_tenant(db, tenant_id=tenant_id, session_id=session_id, proposal_id=proposal_id)
    if payload.proposal_version is not None and payload.proposal_version != proposal.proposal_version:
        raise HTTPException(status_code=409, detail="Stale proposal version")
    if proposal.status != "draft":
        raise HTTPException(status_code=409, detail=f"Proposal is {proposal.status}")
    if proposal.base_context_version != session.context_version:
        raise HTTPException(status_code=409, detail="Proposal context is stale")
    collection, entity = _proposed_entity(proposal, entity_type, entity_id)
    if entity is None:
        raise HTTPException(status_code=404, detail="Proposed entity not found")

    grounding = db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.proposal_id == proposal.id,
        OrganizationalGroundingOperation.status == "current",
    ).order_by(OrganizationalGroundingOperation.created_at.desc()).first()
    previous = dict(entity)
    review = ProposalReviewDecision(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        session_id=session_id,
        proposal_id=proposal.id,
        proposal_version=proposal.proposal_version,
        entity_type=entity_type,
        entity_id=entity_id,
        decision=payload.decision,
        reviewer_user_id=actor.id,
        comments=payload.comments,
        previous_content_json=previous,
        revised_content_json=previous,
        grounding_snapshot_json=_json_safe(_grounding_response(grounding)) if grounding is not None else {},
        unresolved_dependencies_json=entity.get("dependency_ids") or entity.get("required_authoritative_knowledge") or [],
        content_fingerprint=_entity_fingerprint(previous),
    )
    entity["status"] = "accepted" if payload.decision == "accepted" else payload.decision
    db.add(review)
    db.commit()
    db.refresh(review)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="configuration_proposal_entity_reviewed",
        resource_type="proposal_review_decision",
        resource_id=review.id,
        outcome="success",
        details={
            "proposal_id": proposal.id,
            "proposal_version": proposal.proposal_version,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "decision": payload.decision,
        },
    )
    return {
        "id": review.id,
        "proposal_id": proposal.id,
        "proposal_version": proposal.proposal_version,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "decision": review.decision,
        "reviewer_user_id": actor.id,
        "comments": review.comments,
        "previous_content": review.previous_content_json,
        "revised_content": review.revised_content_json,
        "grounding_snapshot": review.grounding_snapshot_json,
        "unresolved_dependencies": review.unresolved_dependencies_json,
        "content_fingerprint": review.content_fingerprint,
        "created_at": review.created_at,
    }


@app.put("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/entities/{entity_type}/{entity_id}")
def edit_configuration_proposal_entity(
    session_id: str,
    proposal_id: str,
    entity_type: str,
    entity_id: str,
    payload: ProposalEntityEditRequest,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    previous = _proposal_for_tenant(db, tenant_id=tenant_id, session_id=session_id, proposal_id=proposal_id)
    if payload.proposal_version is not None and payload.proposal_version != previous.proposal_version:
        raise HTTPException(status_code=409, detail="Stale proposal version")
    if previous.status != "draft":
        raise HTTPException(status_code=409, detail=f"Proposal is {previous.status}")
    if previous.base_context_version != session.context_version:
        raise HTTPException(status_code=409, detail="Proposal context is stale")
    collection, old_entity = _proposed_entity(previous, entity_type, entity_id)
    if old_entity is None:
        raise HTTPException(status_code=404, detail="Proposed entity not found")
    revised = dict(old_entity)
    revised.update(payload.revised_content)
    revised["status"] = "draft"
    if _entity_fingerprint(revised) == _entity_fingerprint(old_entity):
        raise HTTPException(status_code=409, detail="Edited content did not change")

    entities = json.loads(json.dumps(previous.entities_json or {}, default=str))
    found = False
    for item in entities.get(collection, []) or []:
        item_id = item.get("entity_id") or item.get("id") or item.get("key")
        if str(item_id) == entity_id:
            item.clear()
            item.update(revised)
            found = True
            break
    if not found:
        raise HTTPException(status_code=404, detail="Proposed entity not found")

    previous.status = "superseded"
    previous.stale_at = datetime.now(timezone.utc)
    previous.supersedes_proposal_id = previous.supersedes_proposal_id
    for grounding in db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.proposal_id == previous.id,
        OrganizationalGroundingOperation.status == "current",
    ).all():
        grounding.status = "superseded"
        grounding.stale_at = datetime.now(timezone.utc)
    affected_entity_ids = {entity_id}
    for task in entities.get("tasks", []) or []:
        if (
            entity_id in (task.get("eligible_role_entity_ids") or [])
            or entity_id in (task.get("responsibility_entity_ids") or [])
            or entity_id in (task.get("rubric_criterion_ids") or [])
            or entity_id in (task.get("knowledge_requirement_ids") or [])
        ):
            affected_entity_ids.add(str(task.get("entity_id") or ""))
    for responsibility in entities.get("responsibilities", []) or []:
        if (
            entity_id == str(responsibility.get("role_entity_id") or "")
            or entity_id in (responsibility.get("required_authoritative_knowledge") or [])
        ):
            affected_entity_ids.add(str(responsibility.get("entity_id") or ""))
    for review in db.query(ProposalReviewDecision).filter(
        ProposalReviewDecision.tenant_id == tenant_id,
        ProposalReviewDecision.proposal_id == previous.id,
    ).all():
        if review.entity_id in affected_entity_ids:
            review.decision = "superseded"

    new_version = previous.proposal_version + 1
    revised_proposal = ConfigurationProposal(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        session_id=session_id,
        base_context_version=session.context_version,
        proposal_version=new_version,
        generation_fingerprint=_entity_fingerprint(entities),
        status="draft",
        entities_json=entities,
        dependencies_json=previous.dependencies_json,
        provenance_json=dict(previous.provenance_json or {}),
        sufficiency_json=dict(previous.sufficiency_json or {}),
        diagnostics_json=dict(previous.diagnostics_json or {}),
        provider=previous.provider,
        model=previous.model,
        created_by_user_id=actor.id,
        supersedes_proposal_id=previous.id,
    )
    db.add(revised_proposal)
    db.flush()
    revision = ProposalRevision(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        session_id=session_id,
        previous_proposal_id=previous.id,
        new_proposal_id=revised_proposal.id,
        previous_version=previous.proposal_version,
        new_version=new_version,
        entity_type=entity_type,
        entity_id=entity_id,
        previous_content_json=dict(old_entity),
        revised_content_json=revised,
        edit_fingerprint=_entity_fingerprint(revised),
        editor_user_id=actor.id,
        edit_comments=payload.comments,
    )
    db.add(revision)
    db.add(ProposalReviewDecision(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        session_id=session_id,
        proposal_id=revised_proposal.id,
        proposal_version=new_version,
        entity_type=entity_type,
        entity_id=entity_id,
        decision="edited",
        reviewer_user_id=actor.id,
        comments=payload.comments,
        previous_content_json=dict(old_entity),
        revised_content_json=revised,
        grounding_snapshot_json={},
        unresolved_dependencies_json=revised.get("dependency_ids") or revised.get("required_authoritative_knowledge") or [],
        content_fingerprint=_entity_fingerprint(revised),
    ))
    db.commit()
    db.refresh(revised_proposal)
    _create_audit_log(
        db,
        actor_user=actor,
        tenant=db.get(Tenant, tenant_id),
        action="configuration_proposal_entity_edited",
        resource_type="proposal_revision",
        resource_id=revision.id,
        outcome="success",
        details={
            "previous_proposal_id": previous.id,
            "new_proposal_id": revised_proposal.id,
            "previous_version": previous.proposal_version,
            "new_version": new_version,
            "entity_type": entity_type,
            "entity_id": entity_id,
        },
    )
    return _proposal_response(revised_proposal)


@app.get("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/reviews")
def get_configuration_proposal_reviews(
    session_id: str,
    proposal_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _onboarding_session_for_tenant(db, tenant_id, session_id)
    _proposal_for_tenant(db, tenant_id=tenant_id, session_id=session_id, proposal_id=proposal_id)
    reviews = db.query(ProposalReviewDecision).filter(
        ProposalReviewDecision.tenant_id == tenant_id,
        ProposalReviewDecision.session_id == session_id,
        ProposalReviewDecision.proposal_id == proposal_id,
    ).order_by(ProposalReviewDecision.created_at.desc()).all()
    return [{
        "id": item.id,
        "proposal_id": item.proposal_id,
        "proposal_version": item.proposal_version,
        "entity_type": item.entity_type,
        "entity_id": item.entity_id,
        "decision": item.decision,
        "reviewer_user_id": item.reviewer_user_id,
        "comments": item.comments,
        "previous_content": item.previous_content_json,
        "revised_content": item.revised_content_json,
        "grounding_snapshot": item.grounding_snapshot_json,
        "unresolved_dependencies": item.unresolved_dependencies_json,
        "content_fingerprint": item.content_fingerprint,
        "created_at": item.created_at,
    } for item in reviews]
 

@app.get("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/revisions")
def get_configuration_proposal_revisions(
    session_id: str,
    proposal_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _onboarding_session_for_tenant(db, tenant_id, session_id)
    _proposal_for_tenant(db, tenant_id=tenant_id, session_id=session_id, proposal_id=proposal_id)
    revisions = db.query(ProposalRevision).filter(
        ProposalRevision.tenant_id == tenant_id,
        ProposalRevision.session_id == session_id,
        (ProposalRevision.previous_proposal_id == proposal_id) | (ProposalRevision.new_proposal_id == proposal_id),
    ).order_by(ProposalRevision.created_at.desc()).all()
    return [{
        "id": item.id,
        "previous_proposal_id": item.previous_proposal_id,
        "new_proposal_id": item.new_proposal_id,
        "previous_version": item.previous_version,
        "new_version": item.new_version,
        "entity_type": item.entity_type,
        "entity_id": item.entity_id,
        "previous_content": item.previous_content_json,
        "revised_content": item.revised_content_json,
        "edit_fingerprint": item.edit_fingerprint,
        "editor_user_id": item.editor_user_id,
        "edit_comments": item.edit_comments,
        "created_at": item.created_at,
    } for item in revisions]


@app.post("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/publication/preview")
def preview_configuration_publication(
    session_id: str,
    proposal_id: str,
    payload: PublicationPreviewRequest,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    proposal = _proposal_for_tenant(db, tenant_id=tenant_id, session_id=session_id, proposal_id=proposal_id)
    if payload.proposal_version is not None and payload.proposal_version != proposal.proposal_version:
        raise HTTPException(status_code=409, detail="Stale proposal version")
    return _proposal_readiness(db, tenant_id=tenant_id, session=session, proposal=proposal, selected_group=payload.selected_group)


@app.post("/api/organizational/discovery/context/{observation_id}/publication-preview/{session_id}/{proposal_id}")
def preview_discovered_task_reuse(
    observation_id: uuid.UUID,
    session_id: str,
    proposal_id: str,
    payload: PublicationPreviewRequest,
    caller: DiscoveryApiCaller,
    db: Session = Depends(get_db),
):
    context = inspect_discovery_context(db, caller, observation_id, commit=False, mode="publication")
    tenant_id = caller.tenant_id
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    proposal = _proposal_for_tenant(db, tenant_id=tenant_id, session_id=session_id, proposal_id=proposal_id)
    if payload.proposal_version is not None and payload.proposal_version != proposal.proposal_version:
        raise HTTPException(409, "Stale proposal version")
    candidate = context["candidates"][0]
    matched_entity_id = _discovery_reuse_entity(proposal, payload.selected_group, candidate)
    preview = _proposal_readiness(
        db, tenant_id=tenant_id, session=session, proposal=proposal, selected_group=payload.selected_group,
    )
    lineage = publication_lineage(db, tenant_id, session_id, proposal_id, candidate)
    db.commit()
    return {
        "preview": preview, "matched_entity_id": matched_entity_id,
        "source_fingerprint": context["fingerprint"], "publication_mappings": lineage,
        "discovery_pin": {"observation_id": str(observation_id), "source_fingerprint": context["fingerprint"]},
    }


def _discovery_reuse_entity(proposal: ConfigurationProposal, selected_group: list[str], candidate: dict) -> str:
    matched = [
        task for task in (proposal.entities_json or {}).get("tasks", [])
        if isinstance(task, dict) and task.get("entity_id") in selected_group
        and task.get("reuse_mode") == "reuse" and task.get("existing_id") == candidate["task_id"]
        and not task.get("create_new_version")
    ]
    if len(matched) != 1:
        raise HTTPException(422, "Select exactly one proposal task that explicitly reuses the observed task")
    return matched[0]["entity_id"]


def _validate_publication_pin(db, caller, proposal, payload) -> dict:
    pin = payload.discovery_pin
    try:
        context = inspect_discovery_context(db, caller, pin.observation_id, commit=False, mode="publication")
    except HTTPException as exc:
        if exc.status_code in {404, 409}:
            raise HTTPException(409, "Discovery publication evidence is stale or unavailable") from exc
        raise
    if context["fingerprint"] != pin.source_fingerprint:
        raise HTTPException(409, "Discovery publication evidence changed")
    candidate = context["candidates"][0]
    task_version = db.get(TaskDefinitionVersion, candidate["task_version_id"])
    if task_version is None:
        raise HTTPException(409, "Discovery task version is unavailable")
    return {
        "evidence_fingerprint": pin.source_fingerprint, "task_id": candidate["task_id"],
        "task_version_id": candidate["task_version_id"],
        "task_version": task_version.version,
        "proposal_entity_id": _discovery_reuse_entity(proposal, payload.selected_group, candidate),
    }


@app.post("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/readiness")
def resolve_configuration_publication_readiness(
    session_id: str,
    proposal_id: str,
    payload: PublicationPreviewRequest,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    return preview_configuration_publication(
        session_id=session_id,
        proposal_id=proposal_id,
        payload=payload,
        actor=actor,
        tenant_id=tenant_id,
        db=db,
    )


def _publication_response(operation: PublicationOperation) -> dict[str, Any]:
    return {
        "id": operation.id,
        "tenant_id": operation.tenant_id,
        "session_id": operation.session_id,
        "proposal_id": operation.proposal_id,
        "proposal_version": operation.proposal_version,
        "idempotency_key": operation.idempotency_key,
        "idempotency_fingerprint": operation.idempotency_fingerprint,
        "selected_group": operation.selected_group_json,
        "grounding_snapshot": operation.grounding_snapshot_json,
        "entity_mappings": operation.entity_mappings_json,
        "exact_versions": operation.exact_versions_json,
        "status": operation.status,
        "failure_reasons": operation.failure_reasons_json,
        "started_at": operation.started_at,
        "completed_at": operation.completed_at,
    }


@app.post("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/publish")
def publish_configuration_proposal_group(
    request: Request,
    session_id: str,
    proposal_id: str,
    payload: PublicationRequest,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    session = _onboarding_session_for_tenant(db, tenant_id, session_id)
    proposal = _proposal_for_tenant(db, tenant_id=tenant_id, session_id=session_id, proposal_id=proposal_id)
    if payload.proposal_version is not None and payload.proposal_version != proposal.proposal_version:
        raise HTTPException(status_code=409, detail="Stale proposal version")

    entities = json.loads(json.dumps(proposal.entities_json or {}, default=str))
    fingerprint_payload = {
        "tenant_id": tenant_id,
        "session_id": session_id,
        "proposal_id": proposal.id,
        "proposal_version": proposal.proposal_version,
        "selected_group": sorted(payload.selected_group),
        "approved_entities": entities,
    }
    if payload.discovery_pin is not None:
        fingerprint_payload["discovery_pin"] = payload.discovery_pin.model_dump(mode="json")
    fingerprint = _entity_fingerprint(fingerprint_payload)
    existing = db.query(PublicationOperation).filter(
        PublicationOperation.tenant_id == tenant_id,
        PublicationOperation.idempotency_key == payload.idempotency_key,
    ).first()
    discovery_provenance = None
    if payload.discovery_pin is not None:
        discovery_provenance = _validate_publication_pin(
            db, DiscoveryApiCaller(actor.id, request.state.auth_session_jti, tenant_id), proposal, payload,
        )
    reuse_failed_operation = False
    if existing is not None:
        if existing.idempotency_fingerprint != fingerprint:
            raise HTTPException(status_code=409, detail="Idempotency key reused with a different publication request")
        if existing.status == "succeeded":
            return _publication_response(existing)
        existing.status = "pending"
        existing.failure_reasons_json = []
        existing.entity_mappings_json = {}
        existing.exact_versions_json = {}
        existing.completed_at = None
        reuse_failed_operation = True
        operation = existing

    readiness = _proposal_readiness(
        db,
        tenant_id=tenant_id,
        session=session,
        proposal=proposal,
        selected_group=payload.selected_group,
    )
    grounding = db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.session_id == session_id,
        OrganizationalGroundingOperation.proposal_id == proposal.id,
        OrganizationalGroundingOperation.status == "current",
    ).order_by(OrganizationalGroundingOperation.created_at.desc()).first()
    if not readiness["ready"]:
        if reuse_failed_operation:
            operation.status = "failed"
            operation.failure_reasons_json = readiness["blocking_reasons"]
            operation.completed_at = datetime.now(timezone.utc)
        else:
            operation = PublicationOperation(
                id=str(uuid.uuid4()), tenant_id=tenant_id, session_id=session_id, proposal_id=proposal.id,
                proposal_version=proposal.proposal_version, idempotency_key=payload.idempotency_key,
                idempotency_fingerprint=fingerprint, selected_group_json=sorted(payload.selected_group),
                grounding_snapshot_json=_json_safe(_grounding_response(grounding)) if grounding is not None else {},
                entity_mappings_json={}, exact_versions_json={}, status="failed",
                failure_reasons_json=readiness["blocking_reasons"], actor_user_id=actor.id,
                completed_at=datetime.now(timezone.utc),
            )
            db.add(operation)
        db.commit()
        db.refresh(operation)
        _create_audit_log(
            db, actor_user=actor, tenant=db.get(Tenant, tenant_id),
            action="configuration_publication_failed", resource_type="publication_operation",
            resource_id=operation.id, outcome="failure",
            details={"failure_reasons": readiness["blocking_reasons"]},
        )
        raise HTTPException(status_code=409, detail={
            "code": "publication_blocked",
            "operation_id": operation.id,
            "blocking_reasons": readiness["blocking_reasons"],
        })

    if not reuse_failed_operation:
        operation = PublicationOperation(
            id=str(uuid.uuid4()), tenant_id=tenant_id, session_id=session_id, proposal_id=proposal.id,
            proposal_version=proposal.proposal_version, idempotency_key=payload.idempotency_key,
            idempotency_fingerprint=fingerprint, selected_group_json=sorted(payload.selected_group),
            grounding_snapshot_json=_json_safe(_grounding_response(grounding)) if grounding is not None else {},
            entity_mappings_json={}, exact_versions_json={}, status="pending",
            failure_reasons_json=[], actor_user_id=actor.id,
        )
        db.add(operation)
        db.flush()

    mappings: dict[str, Any] = {}
    exact_versions: dict[str, Any] = {}
    try:
        role_map: dict[str, ProfessionalRole] = {}
        responsibility_map: dict[str, ProfessionalResponsibility] = {}
        selected = set(readiness["selected_group"])

        def previously_published_mapping(entity_type: str, entity_id: str) -> PublicationEntityMapping | None:
            return db.query(PublicationEntityMapping).join(
                PublicationOperation,
                PublicationOperation.id == PublicationEntityMapping.operation_id,
            ).filter(
                PublicationEntityMapping.tenant_id == tenant_id,
                PublicationEntityMapping.proposal_id == proposal.id,
                PublicationEntityMapping.proposal_entity_type == entity_type,
                PublicationEntityMapping.proposal_entity_id == entity_id,
                PublicationOperation.status == "succeeded",
            ).order_by(PublicationOperation.completed_at.desc()).first()

        for role in entities.get("roles", []) or []:
            role_id = str(role.get("entity_id") or "")
            if role_id not in selected:
                continue
            published_role = None
            disposition = "created"
            previous = previously_published_mapping("role", role_id)
            if previous is not None:
                if previous.target_entity_type != "professional_role":
                    raise HTTPException(status_code=409, detail="Previously published role mapping is invalid")
                published_role = db.query(ProfessionalRole).filter(
                    ProfessionalRole.id == previous.target_entity_id,
                    ProfessionalRole.scope == "tenant",
                    ProfessionalRole.tenant_id == tenant_id,
                    ProfessionalRole.is_active.is_(True),
                ).first()
                if published_role is None:
                    raise HTTPException(status_code=409, detail="Previously published role is unavailable")
                disposition = "reused"
            elif role.get("match_type") == "existing_tenant_role" and role.get("existing_id"):
                published_role = db.query(ProfessionalRole).filter(
                    ProfessionalRole.id == str(role["existing_id"]),
                    ProfessionalRole.scope == "tenant",
                    ProfessionalRole.tenant_id == tenant_id,
                    ProfessionalRole.is_active.is_(True),
                ).first()
                if published_role is None:
                    raise HTTPException(status_code=409, detail="Existing role is unavailable or belongs to another tenant")
                disposition = "reused"
            elif role.get("match_type") == "global_template" and role.get("existing_id"):
                template = db.query(ProfessionalRole).filter(
                    ProfessionalRole.id == str(role["existing_id"]),
                    ProfessionalRole.scope == "global",
                    ProfessionalRole.is_active.is_(True),
                ).first()
                if template is None:
                    raise HTTPException(status_code=409, detail="Global role template is unavailable")
                published_role = create_professional_role(
                    db,
                    tenant_id=tenant_id,
                    name=template.name,
                    description=template.description,
                    responsibilities=template.responsibilities,
                    actor_id=actor.id,
                    scope="tenant",
                )
                disposition = "adopted_template"
            else:
                duplicate = db.query(ProfessionalRole).filter(
                    ProfessionalRole.scope == "tenant",
                    ProfessionalRole.tenant_id == tenant_id,
                    ProfessionalRole.name == str(role["name"]),
                    ProfessionalRole.is_active.is_(True),
                ).first()
                if duplicate is not None:
                    raise HTTPException(status_code=409, detail=f"Duplicate role display name is blocked: {role['name']}")
                published_role = create_professional_role(
                    db,
                    tenant_id=tenant_id,
                    name=str(role["name"])[:120],
                    description=str(role.get("description") or "")[:4000],
                    responsibilities=str(role.get("organizational_purpose") or "")[:4000],
                    actor_id=actor.id,
                    scope="tenant",
                )
            role_map[role_id] = published_role
            mappings[role_id] = {
                "proposal_entity_type": "role", "proposal_entity_id": role_id,
                "target_entity_type": "professional_role", "target_entity_id": published_role.id,
                "target_version": None, "disposition": disposition,
            }
            db.add(PublicationEntityMapping(
                id=str(uuid.uuid4()), tenant_id=tenant_id, operation_id=operation.id,
                proposal_id=proposal.id, proposal_entity_type="role", proposal_entity_id=role_id,
                target_entity_type="professional_role", target_entity_id=published_role.id,
                target_version=None, disposition=disposition, fingerprint=_entity_fingerprint(role),
            ))

        rubric_map: dict[tuple[str, str], RubricVersion] = {}
        rubric_items = entities.get("rubric_criteria", []) or []
        for task in entities.get("tasks", []) or []:
            task_id = str(task.get("entity_id") or "")
            if task_id not in selected:
                continue
            task_work_types = [str(item) for item in (task.get("review_work_types") or ["text"])]
            criterion_ids = set(task.get("rubric_criterion_ids") or [])
            task_criteria = [
                item for item in rubric_items
                if isinstance(item, dict) and str(item.get("key") or "") in criterion_ids
            ]
            if not task_criteria:
                continue
            weights = [int(item.get("provisional_weight", 0)) for item in task_criteria]
            if sum(weights) != 100:
                raise HTTPException(status_code=422, detail=f"Rubric weights for task {task_id} must sum to 100")
            for role_id in task.get("eligible_role_entity_ids") or []:
                published_role = role_map.get(str(role_id))
                if published_role is None:
                    continue
                for work_type in task_work_types:
                    if work_type not in {"text", "image"}:
                        raise HTTPException(status_code=422, detail=f"Unsupported rubric work type: {work_type}")
                    key = (str(published_role.id), work_type)
                    rubric = rubric_map.get(key)
                    if rubric is None:
                        existing_active = None
                        existing_active = db.query(RubricVersion).filter(
                            RubricVersion.tenant_id == tenant_id,
                            RubricVersion.work_type == work_type,
                            RubricVersion.subrole == published_role.id,
                            RubricVersion.evaluation_type == "general",
                            RubricVersion.is_active.is_(True),
                        ).first()
                        if existing_active is not None:
                            rubric = existing_active
                        else:
                            thresholds = [
                                int(item["passing_threshold"])
                                for item in task_criteria
                                if isinstance(item.get("passing_threshold"), (int, str))
                                and str(item.get("passing_threshold")).isdigit()
                                and 0 <= int(item["passing_threshold"]) <= 100
                            ]
                            if not thresholds:
                                raise HTTPException(
                                    status_code=422,
                                    detail=f"Rubric passing threshold is missing for task {task_id}",
                                )
                            if len(set(thresholds)) != 1:
                                raise HTTPException(
                                    status_code=422,
                                    detail=f"Conflicting rubric passing thresholds for task {task_id}",
                                )
                            rubric = RubricVersion(
                                tenant_id=tenant_id,
                                version=f"phase55-{proposal.proposal_version}-{fingerprint[:12]}-{published_role.id}-{work_type}",
                                work_type=work_type,
                                subrole=published_role.id,
                                evaluation_type="general",
                                passing_threshold=thresholds[0],
                                mandatory_gates=next(
                                    (
                                        dict(item["mandatory_gates"])
                                        for item in task_criteria
                                        if isinstance(item.get("mandatory_gates"), dict)
                                    ),
                                    {},
                                ),
                                is_active=True,
                                created_by_user_id=actor.id,
                            )
                            db.add(rubric)
                            db.flush()
                    rubric_map[key] = rubric
                    for criterion in task_criteria:
                        criterion_id = str(criterion.get("key") or "")
                        if not criterion_id:
                            continue
                        if existing_active is None:
                            db.add(RubricCriterion(
                                rubric_version_id=rubric.id,
                                criterion_key=criterion_id[:64],
                                name=str(criterion.get("title") or criterion_id)[:100],
                                guidance=str(criterion.get("description") or criterion.get("assessment_basis") or "")[:500],
                                weight=max(0, min(100, int(criterion.get("provisional_weight", 0)))),
                                scoring_anchors={},
                            ))
                        mappings[criterion_id] = {
                            "proposal_entity_type": "rubric",
                            "proposal_entity_id": criterion_id,
                            "target_entity_type": "rubric",
                            "target_entity_id": str(rubric.id),
                            "target_version": rubric.id,
                            "disposition": "reused" if existing_active is not None else "created",
                        }
                        db.add(PublicationEntityMapping(
                            id=str(uuid.uuid4()),
                            tenant_id=tenant_id,
                            operation_id=operation.id,
                            proposal_id=proposal.id,
                            proposal_entity_type="rubric",
                            proposal_entity_id=criterion_id,
                            target_entity_type="rubric",
                            target_entity_id=str(rubric.id),
                            target_version=rubric.id,
                            disposition="reused" if existing_active is not None else "created",
                            fingerprint=_entity_fingerprint(criterion),
                        ))
                        exact_versions[f"rubric:{criterion_id}:{published_role.id}:{work_type}:id"] = rubric.id

        for responsibility in entities.get("responsibilities", []) or []:
            responsibility_id = str(responsibility.get("entity_id") or "")
            if responsibility_id not in selected:
                continue
            published_role = role_map.get(str(responsibility.get("role_entity_id") or ""))
            if published_role is None:
                raise HTTPException(status_code=409, detail="Missing role dependency for responsibility")
            reference_links = list(responsibility.get("supporting_references") or [])
            if grounding is not None:
                for state in grounding.states_json or []:
                    affected = {str(item) for item in (state.get("affected_entity") or [])}
                    if responsibility_id not in affected and str(responsibility.get("role_entity_id") or "") not in affected:
                        continue
                    for exact in state.get("exact_reference_versions") or []:
                        try:
                            reference_id, reference_version = str(exact).split(":", 1)
                            reference_links.append({"reference_id": int(reference_id), "version": int(reference_version)})
                        except (TypeError, ValueError):
                            continue
            deduplicated_links: dict[tuple[int, int], dict[str, Any]] = {}
            for link in reference_links:
                try:
                    key = (int(link["reference_id"]), int(link["version"]))
                    deduplicated_links[key] = link
                except (KeyError, TypeError, ValueError):
                    continue
            for link in deduplicated_links.values():
                reference = db.query(ReferenceDocument).filter(
                    ReferenceDocument.id == int(link["reference_id"]),
                    ReferenceDocument.tenant_id == tenant_id,
                    ReferenceDocument.approval_status == "approved",
                    ReferenceDocument.version == int(link["version"]),
                ).first()
                if reference is None:
                    raise HTTPException(status_code=409, detail="A responsibility reference is unavailable, unapproved or stale")
            previous = previously_published_mapping("responsibility", responsibility_id)
            if previous is not None:
                if previous.target_entity_type != "professional_responsibility" or previous.target_version is None:
                    raise HTTPException(status_code=409, detail="Previously published responsibility mapping is invalid")
                published_responsibility = db.query(ProfessionalResponsibility).filter(
                    ProfessionalResponsibility.id == previous.target_entity_id,
                    ProfessionalResponsibility.tenant_id == tenant_id,
                    ProfessionalResponsibility.professional_role_id == published_role.id,
                ).first()
                version = db.query(ProfessionalResponsibilityVersion).filter(
                    ProfessionalResponsibilityVersion.responsibility_id == previous.target_entity_id,
                    ProfessionalResponsibilityVersion.version == previous.target_version,
                    ProfessionalResponsibilityVersion.is_current.is_(True),
                    ProfessionalResponsibilityVersion.is_active.is_(True),
                ).first()
                if published_responsibility is None or version is None:
                    raise HTTPException(status_code=409, detail="Previously published responsibility is unavailable")
                disposition = "reused"
            else:
                published_responsibility = create_responsibility(
                    db,
                    role=published_role,
                    owner_tenant_id=tenant_id,
                    payload=ProfessionalResponsibilityInput(
                        title=str(responsibility["title"])[:160],
                        description=str(responsibility.get("description") or "")[:5000],
                        classification=str(responsibility.get("classification") or "general")[:80],
                        priority=max(0, min(100, int(responsibility.get("priority", 50)))),
                        requirement_level=responsibility.get("requirement_level") if responsibility.get("requirement_level") in {"mandatory", "advisory"} else "advisory",
                        expected_outcomes=responsibility.get("expected_outcomes") or [],
                        applicable_conditions=responsibility.get("applicable_conditions") or [],
                        supporting_references=[
                            ResponsibilityReferenceInput(reference_id=int(link["reference_id"]), version=int(link["version"]))
                            for link in deduplicated_links.values()
                        ],
                        is_active=True,
                    ),
                    actor_id=actor.id,
                )
                version = db.query(ProfessionalResponsibilityVersion).filter(
                    ProfessionalResponsibilityVersion.responsibility_id == published_responsibility.id,
                    ProfessionalResponsibilityVersion.is_current.is_(True),
                ).first()
                if version is None:
                    raise HTTPException(status_code=409, detail="Published responsibility has no current version")
            responsibility_map[responsibility_id] = published_responsibility
            mappings[responsibility_id] = {
                "proposal_entity_type": "responsibility", "proposal_entity_id": responsibility_id,
                "target_entity_type": "professional_responsibility",
                "target_entity_id": published_responsibility.id,
                "target_version": version.version, "disposition": disposition,
            }
            db.add(PublicationEntityMapping(
                id=str(uuid.uuid4()), tenant_id=tenant_id, operation_id=operation.id,
                proposal_id=proposal.id, proposal_entity_type="responsibility",
                proposal_entity_id=responsibility_id, target_entity_type="professional_responsibility",
                target_entity_id=published_responsibility.id, target_version=version.version,
                disposition=disposition, fingerprint=_entity_fingerprint(responsibility),
            ))
            exact_versions[f"responsibility:{responsibility_id}:version"] = version.version

        for task in entities.get("tasks", []) or []:
            task_id = str(task.get("entity_id") or "")
            if task_id not in selected:
                continue
            previous = previously_published_mapping("task", task_id)
            if previous is not None:
                if previous.target_entity_type != "task_definition" or previous.target_version is None:
                    raise HTTPException(status_code=409, detail="Previously published task mapping is invalid")
                definition = db.query(TaskDefinition).filter(
                    TaskDefinition.id == previous.target_entity_id,
                    TaskDefinition.scope == "tenant",
                    TaskDefinition.tenant_id == tenant_id,
                    TaskDefinition.is_active.is_(True),
                ).first()
                version = db.query(TaskDefinitionVersion).filter(
                    TaskDefinitionVersion.task_definition_id == previous.target_entity_id,
                    TaskDefinitionVersion.version == previous.target_version,
                    TaskDefinitionVersion.is_published.is_(True),
                    TaskDefinitionVersion.is_current.is_(True),
                ).first()
                if definition is None or version is None:
                    raise HTTPException(status_code=409, detail="Previously published task is unavailable")
                mappings[task_id] = {
                    "proposal_entity_type": "task",
                    "proposal_entity_id": task_id,
                    "target_entity_type": "task_definition",
                    "target_entity_id": definition.id,
                    "target_version": version.version,
                    "disposition": "reused",
                }
                exact_versions[f"task:{task_id}:version"] = version.version
                db.add(PublicationEntityMapping(
                    id=str(uuid.uuid4()),
                    tenant_id=tenant_id,
                    operation_id=operation.id,
                    proposal_id=proposal.id,
                    proposal_entity_type="task",
                    proposal_entity_id=task_id,
                    target_entity_type="task_definition",
                    target_entity_id=definition.id,
                    target_version=version.version,
                    disposition="reused",
                    fingerprint=_entity_fingerprint(task),
                ))
                continue
            key = re.sub(r"[^a-z0-9]+", "-", str(task["name"]).lower()).strip("-")[:100] or f"task-{uuid.uuid4().hex[:8]}"
            existing_id = task.get("existing_id")
            if task.get("reuse_mode") == "reuse" and existing_id:
                definition = db.query(TaskDefinition).filter(
                    TaskDefinition.id == str(existing_id),
                    TaskDefinition.scope == "tenant",
                    TaskDefinition.tenant_id == tenant_id,
                    TaskDefinition.is_active.is_(True),
                ).first()
                if definition is None:
                    raise HTTPException(status_code=409, detail="Existing task is unavailable or belongs to another tenant")
                reuse_disposition = "reused"
                current = db.query(TaskDefinitionVersion).filter(
                    TaskDefinitionVersion.task_definition_id == definition.id,
                    TaskDefinitionVersion.is_current.is_(True),
                    TaskDefinitionVersion.is_published.is_(True),
                ).first()
                if current is None:
                    raise HTTPException(status_code=409, detail="Existing task has no published current version")
                if task.get("create_new_version") is True:
                    next_version = (db.query(func.max(TaskDefinitionVersion.version)).filter(
                        TaskDefinitionVersion.task_definition_id == definition.id,
                    ).scalar() or 0) + 1
                    db.query(TaskDefinitionVersion).filter(
                        TaskDefinitionVersion.task_definition_id == definition.id,
                        TaskDefinitionVersion.is_current.is_(True),
                    ).update({TaskDefinitionVersion.is_current: False}, synchronize_session=False)
                else:
                    next_version = current.version
                    version = current
                    db.add(PublicationEntityMapping(
                        id=str(uuid.uuid4()),
                        tenant_id=tenant_id,
                        operation_id=operation.id,
                        proposal_id=proposal.id,
                        proposal_entity_type="task",
                        proposal_entity_id=task_id,
                        target_entity_type="task_definition",
                        target_entity_id=definition.id,
                        target_version=current.version,
                        disposition="reused",
                        fingerprint=_entity_fingerprint(task),
                    ))
                    mappings[task_id] = {
                        "proposal_entity_type": "task",
                        "proposal_entity_id": task_id,
                        "target_entity_type": "task_definition",
                        "target_entity_id": definition.id,
                        "target_version": current.version,
                        "disposition": "reused",
                    }
                    exact_versions[f"task:{task_id}:version"] = current.version
                    continue
            else:
                duplicate = db.query(TaskDefinition).filter(
                    TaskDefinition.scope == "tenant",
                    TaskDefinition.tenant_id == tenant_id,
                    TaskDefinition.key == key,
                ).first()
                if duplicate is not None:
                    raise HTTPException(status_code=409, detail=f"Duplicate task key is blocked: {key}")
                definition = TaskDefinition(
                    id=str(uuid.uuid4()), tenant_id=tenant_id, scope="tenant", key=key,
                    is_active=True, created_by_user_id=actor.id,
                )
                db.add(definition)
                db.flush()
                reuse_disposition = "created"
                next_version = 1
            db.query(TaskDefinitionVersion).filter(
                TaskDefinitionVersion.task_definition_id == definition.id,
                TaskDefinitionVersion.is_current.is_(True),
            ).update({TaskDefinitionVersion.is_current: False}, synchronize_session=False)
            version = TaskDefinitionVersion(
                task_definition_id=definition.id, version=next_version,
                name=str(task["name"])[:160], description=str(task.get("description") or "")[:4000],
                input_schema_json=task.get("input_schema") or [],
                review_work_types_json=task.get("review_work_types") or ["text"],
                prerequisites_json=task.get("prerequisites") or [],
                expected_deliverables_json=task.get("expected_deliverables") or [],
                completion_expectations_json=task.get("completion_expectations") or [],
                is_published=True, is_current=True, created_by_user_id=actor.id,
            )
            db.add(version)
            db.flush()
            for role_id in task.get("eligible_role_entity_ids") or []:
                published_role = role_map.get(str(role_id))
                if published_role is not None:
                    db.add(TaskVersionRole(task_version_id=version.id, professional_role_id=published_role.id))
            task_reference_links: dict[tuple[int, int], bool] = {}
            for link in task.get("references") or task.get("required_references") or []:
                try:
                    task_reference_links[(int(link["reference_id"]), int(link["reference_version"]))] = bool(link.get("is_required", True))
                except (KeyError, TypeError, ValueError):
                    continue
            if grounding is not None:
                for state in grounding.states_json or []:
                    affected = {str(item) for item in (state.get("affected_entity") or [])}
                    if task_id not in affected:
                        continue
                    for exact in state.get("exact_reference_versions") or []:
                        try:
                            reference_id, reference_version = str(exact).split(":", 1)
                            task_reference_links[(int(reference_id), int(reference_version))] = True
                        except (TypeError, ValueError):
                            continue
            for (reference_id, reference_version), is_required in task_reference_links.items():
                reference = db.query(ReferenceDocument).filter(
                    ReferenceDocument.id == reference_id,
                    ReferenceDocument.tenant_id == tenant_id,
                    ReferenceDocument.approval_status == "approved",
                    ReferenceDocument.version == reference_version,
                ).first()
                if reference is None:
                    raise HTTPException(status_code=409, detail="A task reference is unavailable, unapproved or stale")
                db.add(TaskVersionReference(
                    task_version_id=version.id,
                    tenant_id=tenant_id,
                    reference_id=reference_id,
                    reference_version=reference_version,
                    is_required=is_required,
                ))
            for responsibility_id in task.get("responsibility_entity_ids") or []:
                published_responsibility = responsibility_map.get(str(responsibility_id))
                if published_responsibility is not None:
                    responsibility_version_id = db.query(ProfessionalResponsibilityVersion.id).filter(
                        ProfessionalResponsibilityVersion.responsibility_id == published_responsibility.id,
                        ProfessionalResponsibilityVersion.is_current.is_(True),
                    ).scalar()
                    db.add(TaskVersionResponsibility(
                        task_version_id=version.id,
                        professional_role_id=published_responsibility.professional_role_id,
                        responsibility_version_id=responsibility_version_id,
                        template_responsibility_version_id=None,
                    ))
            for role_id in task.get("eligible_role_entity_ids") or []:
                published_role = role_map.get(str(role_id))
                if published_role is None:
                    continue
                for work_type in task.get("review_work_types") or ["text"]:
                    rubric = rubric_map.get((str(published_role.id), str(work_type)))
                    if rubric is not None:
                        db.add(TaskVersionRubric(
                            task_version_id=version.id,
                            professional_role_id=published_role.id,
                            work_type=str(work_type),
                            selection_mode="pinned",
                            rubric_version_id=rubric.id,
                        ))
            mappings[task_id] = {
                "proposal_entity_type": "task", "proposal_entity_id": task_id,
                "target_entity_type": "task_definition", "target_entity_id": definition.id,
                "target_version": version.version, "disposition": "created",
            }
            db.add(PublicationEntityMapping(
                id=str(uuid.uuid4()), tenant_id=tenant_id, operation_id=operation.id,
                proposal_id=proposal.id, proposal_entity_type="task", proposal_entity_id=task_id,
                target_entity_type="task_definition", target_entity_id=definition.id,
                target_version=version.version, disposition="created", fingerprint=_entity_fingerprint(task),
            ))
            exact_versions[f"task:{task_id}:version"] = version.version

        operation.status = "succeeded"
        operation.entity_mappings_json = mappings
        if discovery_provenance is not None:
            mapping = mappings.get(discovery_provenance["proposal_entity_id"])
            if (
                mapping is None
                or mapping["target_entity_id"] != discovery_provenance["task_id"]
                or mapping["target_version"] != discovery_provenance["task_version"]
            ):
                raise HTTPException(409, "Publication mapping changed from the discovery task version")
            exact_versions["discovery_provenance"] = discovery_provenance
        operation.exact_versions_json = exact_versions
        operation.completed_at = datetime.now(timezone.utc)
        for review in db.query(ProposalReviewDecision).filter(
            ProposalReviewDecision.tenant_id == tenant_id,
            ProposalReviewDecision.proposal_id == proposal.id,
        ).all():
            if review.entity_id in selected:
                review.decision = "published"
        db.commit()
        db.refresh(operation)
    except (HTTPException, IntegrityError, SQLAlchemyError, ValueError, TypeError) as exc:
        db.rollback()
        reason = exc.detail if isinstance(exc, HTTPException) else str(exc)
        if reuse_failed_operation:
            failed = db.query(PublicationOperation).filter(
                PublicationOperation.tenant_id == tenant_id,
                PublicationOperation.idempotency_key == payload.idempotency_key,
            ).first()
            if failed is None:
                raise HTTPException(status_code=409, detail="Publication operation disappeared during rollback")
            failed.status = "failed"
            failed.failure_reasons_json = [{"code": "publication_transaction_failed", "reason": reason}]
            failed.entity_mappings_json = {}
            failed.exact_versions_json = {}
            failed.completed_at = datetime.now(timezone.utc)
        else:
            failed = PublicationOperation(
                id=str(uuid.uuid4()), tenant_id=tenant_id, session_id=session_id, proposal_id=proposal.id,
                proposal_version=proposal.proposal_version, idempotency_key=payload.idempotency_key,
                idempotency_fingerprint=fingerprint, selected_group_json=sorted(payload.selected_group),
                grounding_snapshot_json=_json_safe(_grounding_response(grounding)) if grounding is not None else {},
                entity_mappings_json={}, exact_versions_json={}, status="failed",
                failure_reasons_json=[{"code": "publication_transaction_failed", "reason": reason}],
                actor_user_id=actor.id, completed_at=datetime.now(timezone.utc),
            )
            db.add(failed)
        db.commit()
        db.refresh(failed)
        expansion = db.query(ExpansionSession).filter(
            ExpansionSession.tenant_id == tenant_id,
            ExpansionSession.onboarding_session_id == session_id,
        ).first()
        if expansion is not None:
            expansion.status = "blocked"
            expansion.history_json = list(expansion.history_json or []) + [{
                "operation": "publication_failed",
                "actor_user_id": actor.id,
                "operation_id": failed.id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "reason": reason,
            }]
            db.commit()
        _create_audit_log(
            db, actor_user=actor, tenant=db.get(Tenant, tenant_id),
            action="configuration_publication_failed", resource_type="publication_operation",
            resource_id=failed.id, outcome="failure",
            details={"failure_reasons": failed.failure_reasons_json},
        )
        raise HTTPException(status_code=409, detail={
            "code": "publication_transaction_failed",
            "operation_id": failed.id,
            "reason": reason,
        })

    _create_audit_log(
        db, actor_user=actor, tenant=db.get(Tenant, tenant_id),
        action="configuration_publication_succeeded", resource_type="publication_operation",
        resource_id=operation.id, outcome="success",
        details={
            "proposal_version": proposal.proposal_version,
            "selected_group": readiness["selected_group"],
            "entity_mappings": mappings,
            "exact_versions": exact_versions,
        },
    )
    expansion = db.query(ExpansionSession).filter(
        ExpansionSession.tenant_id == tenant_id,
        ExpansionSession.onboarding_session_id == session_id,
    ).first()
    if expansion is not None:
        expansion.status = "published"
        expansion.history_json = list(expansion.history_json or []) + [{
            "operation": "published",
            "actor_user_id": actor.id,
            "operation_id": operation.id,
            "proposal_id": proposal.id,
            "proposal_version": proposal.proposal_version,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "mappings": mappings,
        }]
        db.commit()
    return _publication_response(operation)


@app.get("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/publications")
def get_configuration_publication_history(
    session_id: str, proposal_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _onboarding_session_for_tenant(db, tenant_id, session_id)
    _proposal_for_tenant(db, tenant_id=tenant_id, session_id=session_id, proposal_id=proposal_id)
    operations = db.query(PublicationOperation).filter(
        PublicationOperation.tenant_id == tenant_id,
        PublicationOperation.session_id == session_id,
        PublicationOperation.proposal_id == proposal_id,
    ).order_by(PublicationOperation.started_at.desc()).all()
    return [_publication_response(item) for item in operations]


@app.get("/api/onboarding/sessions/{session_id}/publication-operations/{operation_id}")
def get_configuration_publication_operation(
    session_id: str, operation_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _onboarding_session_for_tenant(db, tenant_id, session_id)
    operation = db.query(PublicationOperation).filter(
        PublicationOperation.tenant_id == tenant_id,
        PublicationOperation.session_id == session_id,
        PublicationOperation.id == operation_id,
    ).first()
    if operation is None:
        raise HTTPException(status_code=404, detail="Publication operation not found")
    return _publication_response(operation)


@app.get("/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/published-mappings")
def get_configuration_published_mappings(
    session_id: str, proposal_id: str,
    actor: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _onboarding_session_for_tenant(db, tenant_id, session_id)
    _proposal_for_tenant(db, tenant_id=tenant_id, session_id=session_id, proposal_id=proposal_id)
    mappings = db.query(PublicationEntityMapping).filter(
        PublicationEntityMapping.tenant_id == tenant_id,
        PublicationEntityMapping.proposal_id == proposal_id,
    ).order_by(PublicationEntityMapping.created_at.desc()).all()
    return [{
        "id": item.id,
        "operation_id": item.operation_id,
        "proposal_entity_type": item.proposal_entity_type,
        "proposal_entity_id": item.proposal_entity_id,
        "target_entity_type": item.target_entity_type,
        "target_entity_id": item.target_entity_id,
        "target_version": item.target_version,
        "disposition": item.disposition,
        "fingerprint": item.fingerprint,
        "created_at": item.created_at,
    } for item in mappings]


@app.post("/api/tenants", response_model=TenantResponse)
def create_tenant(payload: TenantCreate, user: User = Depends(require_mekanic), db: Session = Depends(get_db)):
    existing = db.query(Tenant).filter((Tenant.name == payload.name) | (Tenant.slug == payload.slug)).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tenant already exists")
    tenant = Tenant(name=payload.name, slug=payload.slug)
    db.add(tenant)
    db.commit()
    db.refresh(tenant)
    ensure_tenant_professional_role_configs(db, tenant.id)
    db.commit()
    ensure_starter_rubric(db, tenant.id)
    ensure_starter_rubric(db, tenant.id, "image")
    _create_audit_log(db, actor_user=user, tenant=tenant, action="tenant_created", resource_type="tenant", resource_id=str(tenant.id), outcome="success", details={"name": tenant.name})
    return tenant


@app.get("/api/tenants", response_model=list[TenantResponse])
def list_tenants(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    memberships = {
        membership.tenant_id: membership.role
        for membership in db.query(Membership).filter(Membership.user_id == user.id).all()
    }
    home_role = memberships.get(user.tenant_id)
    if home_role == RoleName.MEKANIC.value:
        tenants = db.query(Tenant).order_by(Tenant.name.asc()).all()
        return [
            TenantResponse(
                id=tenant.id,
                name=tenant.name,
                slug=tenant.slug,
                role=memberships.get(tenant.id, RoleName.MEKANIC.value),
                created_at=tenant.created_at,
            )
            for tenant in tenants
        ]
    if not memberships:
        return []
    tenants = (
        db.query(Tenant)
        .filter(Tenant.id.in_(memberships))
        .order_by(Tenant.name.asc())
        .all()
    )
    return [
        TenantResponse(
            id=tenant.id,
            name=tenant.name,
            slug=tenant.slug,
            role=memberships[tenant.id],
            created_at=tenant.created_at,
        )
        for tenant in tenants
    ]


def _submission_title_product(db: Session, tenant_id: int, title: str) -> Product | None:
    normalized_title = title.strip().lower()
    if not normalized_title:
        return None
    catalog = db.query(Product.id, Product.name).filter(Product.tenant_id == tenant_id)
    matching_id = None
    for product_id, name in catalog.yield_per(200):
        if name.strip().lower() != normalized_title:
            continue
        if matching_id is not None:
            raise HTTPException(
                status_code=422,
                detail="More than one product matches the submission title. Select the intended product.",
            )
        matching_id = product_id
    if matching_id is None:
        return None
    return db.query(Product).filter(Product.id == matching_id, Product.tenant_id == tenant_id).first()


@app.post("/api/submissions", response_model=SubmissionResponse)
def create_submission(
    payload: SubmissionCreate,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    membership = db.query(Membership).filter(
        Membership.user_id == user.id,
        Membership.tenant_id == tenant_id,
    ).first()
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must be a member of the selected tenant before creating a submission",
        )
    task_definition = None
    task_version = None
    task_validation = None
    task_operation_context = None
    task_inputs: dict[str, Any] = {}
    if payload.task_definition_id is not None:
        task_definition = db.query(TaskDefinition).filter(
            TaskDefinition.id == payload.task_definition_id,
            TaskDefinition.tenant_id == tenant_id,
            TaskDefinition.scope == "tenant",
            TaskDefinition.is_active.is_(True),
        ).first()
        if task_definition is None:
            raise HTTPException(status_code=404, detail="Active tenant task definition not found")
        task_version = db.query(TaskDefinitionVersion).filter(
            TaskDefinitionVersion.id == payload.task_version_id,
            TaskDefinitionVersion.task_definition_id == task_definition.id,
            TaskDefinitionVersion.is_published.is_(True),
        ).first()
        if task_version is None:
            raise HTTPException(status_code=409, detail="Task version is unavailable or unpublished")
        if payload.performing_role_id not in (membership.subroles or []):
            raise HTTPException(status_code=403, detail="The performing professional role is not assigned to this user")
        eligible_role = db.query(TaskVersionRole).filter(
            TaskVersionRole.task_version_id == task_version.id,
            TaskVersionRole.professional_role_id == payload.performing_role_id,
        ).first()
        if eligible_role is None:
            raise HTTPException(
                status_code=403,
                detail="The performing professional role is not assigned to this task version",
            )
        get_professional_role(
            db, tenant_id=tenant_id, role_id=payload.performing_role_id,
        )
        if payload.role_context is not None or payload.product_id is not None:
            raise HTTPException(
                status_code=422,
                detail="Task-bound submissions must supply configured values through task_inputs only",
            )
        task_inputs = payload.task_inputs or {}
    if payload.manager_role is not None:
        get_professional_role(db, tenant_id=tenant_id, role_id=payload.manager_role)
    selected_product = None
    if payload.product_id is not None:
        selected_product = db.query(Product).filter(
            Product.id == payload.product_id,
            Product.tenant_id == tenant_id,
        ).first()
        if selected_product is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    elif task_version is None:
        selected_product = _submission_title_product(db, tenant_id, payload.title)
    else:
        input_fields = task_version.input_schema_json or []
        product_fields = [field["key"] for field in input_fields if field.get("type") == "product"]
        if len(product_fields) == 1 and task_inputs.get(product_fields[0]) in (None, ""):
            title_product = _submission_title_product(db, tenant_id, payload.title)
            if title_product is not None:
                task_inputs[product_fields[0]] = title_product.id
                brand_fields = [field["key"] for field in input_fields if field.get("type") == "brand"]
                if len(brand_fields) == 1 and task_inputs.get(brand_fields[0]) in (None, ""):
                    task_inputs[brand_fields[0]] = title_product.brand
    if selected_product is not None and payload.role_context:
        if payload.role_context.get("brand", "").casefold() not in {
            "",
            selected_product.brand.casefold(),
        }:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Product does not match the submission brand")
    if payload.work_type == "image" and payload.file_id is None and not (
        task_definition is not None and payload.save_as_draft
    ):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Image submissions require a JPEG or PNG upload")
    if payload.file_id is not None:
        file_obj = db.query(UploadedFile).filter(
            UploadedFile.id == payload.file_id,
            UploadedFile.tenant_id == tenant_id,
            UploadedFile.user_id == user.id,
        ).first()
        if file_obj is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="File not authorized")
        if payload.work_type == "image" and (
            not file_obj.is_valid or file_obj.content_type not in {"image/jpeg", "image/png"}
        ):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Image submissions require a valid JPEG or PNG upload")

    attachments = []
    if payload.attachment_file_ids:
        uploaded_attachments = db.query(UploadedFile).filter(
            UploadedFile.id.in_(payload.attachment_file_ids),
            UploadedFile.tenant_id == tenant_id,
            UploadedFile.user_id == user.id,
        ).all()
        attachments_by_id = {uploaded.id: uploaded for uploaded in uploaded_attachments}
        if len(attachments_by_id) != len(payload.attachment_file_ids):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Attachment file not authorized")
        for attachment_id in payload.attachment_file_ids:
            attachment = attachments_by_id[attachment_id]
            if not attachment.is_valid or attachment.content_type not in {
                "text/markdown", "text/plain", "image/jpeg", "image/png",
            }:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported attachment file")
            attachments.append({
                "id": attachment.id,
                "filename": attachment.original_name,
                "content_type": attachment.content_type,
                "size_bytes": attachment.size_bytes,
            })

    if task_version is not None and task_definition is not None:
        task_operation_context = assemble_task_operation_context(
            db,
            tenant_id=tenant_id,
            user=user,
            membership=membership,
            definition=task_definition,
            version=task_version,
            role_id=payload.performing_role_id or "",
            operation="retrieve",
        )
        _create_audit_log(
            db,
            actor_user=user,
            tenant=db.get(Tenant, tenant_id),
            action="task_operation_context_assembled",
            resource_type="task_definition",
            resource_id=task_definition.id,
            outcome="success" if task_operation_context["readiness"] == "ready" else "denied",
            details={
                "task_version_id": task_version.id,
                "operation": "retrieve",
                "professional_role_id": payload.performing_role_id,
                "readiness": task_operation_context["readiness"],
                "context_fingerprint": task_operation_context["context_fingerprint"],
            },
        )
        db.commit()
        if (
            not payload.save_as_draft
            and task_operation_context["readiness"] != "ready"
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "code": "task_context_not_ready",
                    "readiness": task_operation_context["readiness"],
                    "context_fingerprint": task_operation_context["context_fingerprint"],
                    "requirements": task_operation_context["requirements"],
                    "clarification_requirements": task_operation_context["clarification_requirements"],
                    "message": "Resolve the material task context requirements before submitting this work.",
                },
            )
        task_validation = validate_task_inputs(
            db,
            tenant_id=tenant_id,
            user_id=user.id,
            version=task_version,
            role_id=payload.performing_role_id or "",
            work_type=payload.work_type,
            values=task_inputs,
            primary_file_id=payload.file_id,
        )
        if task_validation["blocking_errors"] or (
            not task_validation["valid"] and not payload.save_as_draft
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={
                    "code": "task_prerequisites_unmet",
                    "validation": task_validation,
                    "message": "Complete the required task inputs before submission, or save this work as a draft.",
                },
            )
        task_inputs = task_validation["normalized_values"]

    metadata = {
        "source": "api",
        "work_types": payload.work_types or [payload.work_type],
        **(
            {"task_context_fingerprint": task_operation_context["context_fingerprint"]}
            if task_operation_context is not None
            else {}
        ),
        **({"product_id": selected_product.id} if selected_product else {}),
        **({"attachments": attachments} if attachments else {}),
        **({"manager_role": payload.manager_role} if payload.manager_role else {}),
    }
    configured_fields = {
        field["key"]: field
        for subrole in (membership.subroles if membership is not None and isinstance(membership.subroles, list) else [])
        for field in SUBROLE_EVALUATION_CONFIG.get(subrole, {}).get("submission_fields", [])
    }
    if payload.role_context is not None:
        unsupported_fields = set(payload.role_context).difference(configured_fields)
        if unsupported_fields:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unsupported role context fields: {', '.join(sorted(unsupported_fields))}",
            )
        for key, value in payload.role_context.items():
            options = configured_fields[key].get("options")
            if options and value not in {option["value"] for option in options}:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Choose a valid value for {configured_fields[key]['label']}",
                )
        metadata["role_context"] = payload.role_context
    if (
        task_definition is None
        and payload.work_type == "text"
        and membership is not None
        and isinstance(membership.subroles, list)
        and any(
            SUBROLE_EVALUATION_CONFIG.get(subrole, {}).get("evaluator") == "copywriting"
            for subrole in membership.subroles
        )
    ):
        if payload.role_context is not None:
            role_context = dict(payload.role_context)
        else:
            pilot_config = ensure_pilot_config(db, tenant_id)
            default_brand = pilot_config.brand or ""
            if not default_brand:
                default_brand = db.query(ReferenceDocument.brand).filter(
                    ReferenceDocument.tenant_id == tenant_id,
                    ReferenceDocument.subrole.in_([SHARED_SUBROLE, "copywriter"]),
                    ReferenceDocument.category == "brand_guidelines",
                    ReferenceDocument.approval_status == "approved",
                    ReferenceDocument.brand.isnot(None),
                    ReferenceDocument.brand != "*",
                ).order_by(ReferenceDocument.updated_at.desc()).scalar() or ""
            role_context = {
                "brand": selected_product.brand if selected_product else default_brand,
                "task_type": pilot_config.initial_task_type or "",
                "platform": "",
                "target_audience": "",
                "task_objective": "",
                "creative_brief": "",
            }
        if selected_product is not None:
            role_context["brand"] = selected_product.brand
        metadata["role_context"] = role_context
        metadata["reference_versions"] = payload.reference_versions

    submission = Submission(
        tenant_id=tenant_id,
        user_id=user.id,
        title=payload.title,
        work_type=payload.work_type,
        content_text=payload.content_text,
        file_id=payload.file_id,
        task_definition_id=task_definition.id if task_definition else None,
        task_version_id=task_version.id if task_version else None,
        performing_role_id=payload.performing_role_id if task_version else None,
        task_inputs_json=task_inputs if task_version else None,
        status="draft",
        metadata_json=metadata,
    )
    db.add(submission)
    db.commit()
    db.refresh(submission)
    _create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action="submission_created",
        resource_type="submission",
        resource_id=str(submission.id),
        outcome="success",
        details={
            "work_type": submission.work_type,
            "manager_role": payload.manager_role,
            "task_definition_id": submission.task_definition_id,
            "task_version_id": submission.task_version_id,
            "performing_role_id": submission.performing_role_id,
            "save_as_draft": payload.save_as_draft,
        },
    )
    response = SubmissionResponse.model_validate(submission)
    response.task_validation = task_validation
    return response


@app.get("/api/submissions", response_model=list[SubmissionResponse])
def list_submissions(
    limit: int | None = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    query = db.query(Submission).filter(Submission.tenant_id == tenant_id)
    if limit is None and offset == 0:
        return query.all()
    return query.order_by(
        Submission.created_at.desc(),
        Submission.id.desc(),
    ).offset(offset).limit(limit or 100).all()


@app.get("/api/submissions/{submission_id}", response_model=SubmissionResponse)
def get_submission(
    submission_id: int,
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    submission = db.query(Submission).filter(
        Submission.id == submission_id,
        Submission.tenant_id == tenant_id,
    ).first()
    if submission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    return submission


@app.get(
    "/api/submissions/{submission_id}/task-inputs",
    response_model=TaskDraftResponse,
)
def get_task_draft_inputs(
    submission_id: int,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    submission = _tenant_submission(db, submission_id, tenant_id)
    version = _task_draft_context(
        db,
        submission=submission,
        user=user,
        tenant_id=tenant_id,
    )
    return _task_draft_response(
        db,
        submission=submission,
        version=version,
        tenant_id=tenant_id,
    )


@app.put(
    "/api/submissions/{submission_id}/task-inputs",
    response_model=TaskDraftResponse,
)
def update_task_draft_inputs(
    submission_id: int,
    payload: TaskDraftUpdate,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    submission = _tenant_submission(db, submission_id, tenant_id)
    version = _task_draft_context(
        db,
        submission=submission,
        user=user,
        tenant_id=tenant_id,
    )
    file_id = submission.file_id
    if "file_id" in payload.model_fields_set:
        file_id = payload.file_id
        if file_id is not None:
            file_obj = db.query(UploadedFile).filter(
                UploadedFile.id == file_id,
                UploadedFile.tenant_id == tenant_id,
                UploadedFile.user_id == user.id,
            ).first()
            if file_obj is None:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="File not authorized")
    task_inputs = dict(submission.task_inputs_json or {})
    task_inputs.update(payload.task_inputs)
    validation = validate_task_inputs(
        db,
        tenant_id=tenant_id,
        user_id=user.id,
        version=version,
        role_id=submission.performing_role_id or "",
        work_type=submission.work_type,
        values=task_inputs,
        primary_file_id=file_id,
    )
    if validation["blocking_errors"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "invalid_task_inputs",
                "validation": validation,
                "message": "Correct invalid task inputs before saving this draft.",
            },
        )
    submission.task_inputs_json = validation["normalized_values"]
    submission.file_id = file_id
    _create_audit_log(
        db,
        actor_user=user,
        tenant=submission.tenant,
        action="task_draft_updated",
        resource_type="submission",
        resource_id=str(submission.id),
        outcome="success",
        details={"task_version_id": version.id},
    )
    db.commit()
    db.refresh(submission)
    return _task_draft_response(
        db,
        submission=submission,
        version=version,
        tenant_id=tenant_id,
    )


def _tenant_submission(db: Session, submission_id: int, tenant_id: int) -> Submission:
    submission = db.query(Submission).filter(
        Submission.id == submission_id,
        Submission.tenant_id == tenant_id,
    ).first()
    if submission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    return submission


def _task_draft_context(
    db: Session,
    *,
    submission: Submission,
    user: User,
    tenant_id: int,
) -> TaskDefinitionVersion:
    if submission.status != "draft":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only drafts can be edited")
    if submission.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the draft owner can edit task inputs")
    membership = db.query(Membership).filter(
        Membership.user_id == user.id,
        Membership.tenant_id == tenant_id,
    ).first()
    if membership is None or submission.performing_role_id not in (membership.subroles or []):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="The performing role is not assigned to this user")
    if not submission.task_definition_id or not submission.task_version_id or not submission.performing_role_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This draft is not bound to a task version")
    definition = db.query(TaskDefinition).filter(
        TaskDefinition.id == submission.task_definition_id,
        TaskDefinition.tenant_id == tenant_id,
        TaskDefinition.scope == "tenant",
    ).first()
    version = db.query(TaskDefinitionVersion).filter(
        TaskDefinitionVersion.id == submission.task_version_id,
        TaskDefinitionVersion.task_definition_id == submission.task_definition_id,
        TaskDefinitionVersion.is_published.is_(True),
    ).first()
    if definition is None or version is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The draft's pinned task version is unavailable")
    return version


def _task_draft_response(
    db: Session,
    *,
    submission: Submission,
    version: TaskDefinitionVersion,
    tenant_id: int,
) -> TaskDraftResponse:
    validation = validate_task_inputs(
        db,
        tenant_id=tenant_id,
        user_id=submission.user_id,
        version=version,
        role_id=submission.performing_role_id or "",
        work_type=submission.work_type,
        values=submission.task_inputs_json or {},
        primary_file_id=submission.file_id,
    )
    return TaskDraftResponse(
        submission_id=submission.id,
        task_definition_id=submission.task_definition_id or "",
        task_version_id=version.id,
        task_name=version.name,
        task_version=version.version,
        input_schema=version.input_schema_json or [],
        review_work_types=version.review_work_types_json or ["text"],
        task_inputs=submission.task_inputs_json or {},
        validation=validation,
    )


def _require_current_evaluation_reference_access(
    event: EvaluationEvent,
    *,
    user: User,
    tenant_id: int,
    db: Session,
    operation: str,
) -> None:
    if operation not in {"read", "evaluate"}:
        raise ValueError(f"Unsupported evaluation reference operation: {operation}")
    denied = False
    for reference_id in sorted(_evaluation_reference_ids(event)):
        document = db.query(ReferenceDocument).filter(
            ReferenceDocument.id == reference_id,
            ReferenceDocument.tenant_id == tenant_id,
        ).first()
        if document is None:
            denied = True
            _create_audit_log(
                db,
                actor_user=user,
                tenant=db.get(Tenant, tenant_id),
                action="resource_authorization_decision",
                resource_type="reference_document",
                resource_id=str(reference_id),
                outcome="denied",
                details={
                    "company_id": tenant_id,
                    "operation": operation,
                    "permission": "reference_access",
                    "decision": "deny",
                    "reason": "referenced_resource_unavailable",
                    "permission_revision": "",
                },
            )
            continue
        decision = authorize_reference_document(
            db,
            user=user,
            tenant_id=tenant_id,
            document=document,
            operation=operation,
            requested_subrole=event.subrole,
        )
        denied = denied or not decision.allowed
    db.commit()
    if denied:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Stored evaluation is unavailable because referenced information is not currently authorized",
        )


def _evaluation_response(
    event: EvaluationEvent,
    patterns: list[str],
    *,
    user: User,
    tenant_id: int,
    db: Session,
    authorization_operation: str = "read",
) -> EvaluationEventResponse:
    from app.schemas import DeliveredEvaluationDraft, DeliveredVisualEvidence
    from app.review_delivery import public_review, public_sufficiency

    _require_current_evaluation_reference_access(
        event,
        user=user,
        tenant_id=tenant_id,
        db=db,
        operation=authorization_operation,
    )
    result_data, visual_evidence, context_snapshot = public_review(event.result_json, event.evaluation_context_snapshot)
    rubric_snapshot = context_snapshot.get("rubric")
    historical_rubric_version = (
        rubric_snapshot.get("version")
        if isinstance(rubric_snapshot, dict)
        and isinstance(rubric_snapshot.get("version"), str)
        else event.rubric_version.version
    )
    return EvaluationEventResponse(
        id=event.id,
        submission_id=event.submission_id,
        revision_id=event.revision_id,
        subrole=event.subrole,
        professional_role_name=event.professional_role_name,
        professional_role_responsibilities=event.professional_role_responsibilities,
        responsibility_snapshot=event.responsibility_snapshot,
        task_snapshot=event.task_snapshot,
        task_input_snapshot=event.task_input_snapshot,
        reference_snapshot=event.reference_snapshot,
        evaluation_context_snapshot=context_snapshot or event.evaluation_context_snapshot,
        sufficiency_snapshot=public_sufficiency(event.result_json, event.sufficiency_snapshot),
        instrumentation_snapshot=event.instrumentation_snapshot,
        rubric_version=historical_rubric_version,
        provider=event.provider,
        model=event.model,
        result=DeliveredEvaluationDraft.model_validate(result_data),
        visual_evidence=[DeliveredVisualEvidence.model_validate(item) for item in visual_evidence],
        patterns=patterns,
        created_at=event.created_at,
    )


def _run_review(
    db: Session,
    *,
    user: User,
    submission: Submission,
    tenant_id: int,
    revision: SubmissionRevision | None = None,
    meka_override: bool = False,
    subroles_override: list[str] | None = None,
) -> list[EvaluationEventResponse | CopywritingEvaluationResponse]:
    try:
        evaluations = _execute_formal_review(
            db, user=user, tenant_id=tenant_id,
            context=FormalPersistenceContext(
                submission_id=submission.id,
                revision_id=revision.id if revision is not None else None,
                override_role_id=subroles_override[0] if meka_override and subroles_override else None,
            ),
        )
    except IntelligenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except EvaluationFailure as exc:
        if exc.reason == "text_required":
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Text content is required") from exc
        if exc.reason == "text_too_long":
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Text exceeds the review limit") from exc
        if exc.reason == "image_too_large":
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Image exceeds the vision provider request limit") from exc
        if exc.reason == "source_image_not_found":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Uploaded image not found") from exc
        if exc.reason == "source_image_corrupt":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Uploaded image failed integrity or format verification") from exc
        if exc.reason == "unsupported_image":
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Only JPEG and PNG images can be reviewed") from exc
        if exc.reason == "image_storage_unavailable":
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Uploaded image storage is temporarily unavailable") from exc
        if exc.reason == "invalid_provider_evidence":
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="AI review failed evidence validation") from exc
        if exc.reason == "primary_response_schema_rejected":
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="AI review response failed schema validation") from exc
        if exc.reason == "responsibility_context_too_large":
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Professional responsibility context exceeds the review limit") from exc
        if exc.provider_failure:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="AI review is temporarily unavailable") from exc
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="AI review returned an invalid result") from exc

    return [
        _copywriting_evaluation_response(
            event,
            submission,
            db,
            user=user,
            authorization_operation="evaluate",
        )
        if event.result_json.get("kind") == "copywriting"
        else _evaluation_response(
            event,
            [str(item["text"]) for item in patterns],
            user=user,
            tenant_id=tenant_id,
            db=db,
            authorization_operation="evaluate",
        )
        for event, patterns in evaluations
    ]


@app.post(
    "/api/submissions/{submission_id}/review",
    response_model=list[EvaluationEventResponse | CopywritingEvaluationResponse],
)
def review_submission(
    submission_id: int,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    submission = _tenant_submission(db, submission_id, tenant_id)
    return _run_review(db, user=user, submission=submission, tenant_id=tenant_id)


@app.post(
    "/api/submissions/{submission_id}/mekanic-review",
    response_model=list[EvaluationEventResponse | CopywritingEvaluationResponse],
)
def run_mekanic_submission_review(
    submission_id: int,
    payload: MekanicReviewRequest,
    user: User = Depends(require_mekanic),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    get_professional_role(db, tenant_id=tenant_id, role_id=payload.subrole)
    submission = _tenant_submission(db, submission_id, tenant_id)
    _create_audit_log(
        db,
        actor_user=user,
        tenant=submission.tenant,
        action="mekanic_ai_review_started",
        resource_type="submission",
        resource_id=str(submission.id),
        outcome="success",
        details={
            "mekanic_user_id": user.id,
            "initiating_role": RoleName.MEKANIC.value,
            "submission_id": submission.id,
            "tenant_id": submission.tenant_id,
            "subrole": payload.subrole,
            "initiated_at": datetime.now(timezone.utc).isoformat(),
            "authorization_override_reason": (
                "Mekanic authorization permits reviewing submissions in an accessible tenant "
                "without requiring the submitter's tenant membership or work-subrole assignment."
            ),
        },
    )
    return _run_review(
        db,
        user=user,
        submission=submission,
        tenant_id=submission.tenant_id,
        meka_override=True,
        subroles_override=[payload.subrole],
    )


@app.post("/api/submissions/{submission_id}/revisions", response_model=RevisionResponse)
def create_revision(
    submission_id: int,
    payload: RevisionCreate,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    submission = _tenant_submission(db, submission_id, tenant_id)
    if submission.status == "final":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Finalized work cannot be revised")
    file_id = None
    content_text = None
    if submission.work_type == "text":
        if payload.content_text is None or payload.file_id is not None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Text revisions require text content")
        content_text = payload.content_text
    elif submission.work_type == "image":
        if payload.file_id is None or payload.content_text is not None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Image revisions require an uploaded image")
        file_obj = db.query(UploadedFile).filter(
            UploadedFile.id == payload.file_id,
            UploadedFile.tenant_id == tenant_id,
        ).first()
        is_mekanic = any(membership.role.lower() == RoleName.MEKANIC.value for membership in user.memberships)
        if file_obj is None or (not is_mekanic and file_obj.user_id != user.id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Uploaded image not found")
        if not file_obj.is_valid or file_obj.content_type not in {"image/jpeg", "image/png"}:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Only valid JPEG and PNG uploads can be revisions")
        file_id = file_obj.id
    else:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported submission type")
    latest_number = max((item.revision_number for item in submission.revisions), default=0)
    revision = SubmissionRevision(
        submission_id=submission.id,
        revision_number=latest_number + 1,
        status="draft",
        content_text=content_text,
        file_id=file_id,
    )
    db.add(revision)
    db.commit()
    db.refresh(revision)
    _create_audit_log(
        db,
        actor_user=user,
        tenant=submission.tenant,
        action="revision_created",
        resource_type="submission_revision",
        resource_id=str(revision.id),
        outcome="success",
        details={"submission_id": submission.id, "revision_number": revision.revision_number},
    )
    return revision


@app.post(
    "/api/submissions/{submission_id}/revisions/{revision_id}/review",
    response_model=list[EvaluationEventResponse],
)
def review_revision(
    submission_id: int,
    revision_id: int,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    submission = _tenant_submission(db, submission_id, tenant_id)
    revision = db.query(SubmissionRevision).filter(
        SubmissionRevision.id == revision_id,
        SubmissionRevision.submission_id == submission.id,
    ).first()
    if revision is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found")
    return _run_review(db, user=user, submission=submission, tenant_id=tenant_id, revision=revision)


@app.post("/api/submissions/{submission_id}/finalize", response_model=SubmissionResponse)
def finalize_submission(
    submission_id: int,
    payload: FinalizeRequest,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    submission = _tenant_submission(db, submission_id, tenant_id)
    if submission.status == "final":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Submission is already finalized")
    revision = None
    if payload.revision_id is not None:
        revision = db.query(SubmissionRevision).filter(
            SubmissionRevision.id == payload.revision_id,
            SubmissionRevision.submission_id == submission.id,
        ).first()
        if revision is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found")
    if submission.work_type == "image":
        try:
            image_file, image_bytes = _load_verified_image_file(
                db,
                file_id=revision.file_id if revision is not None else submission.file_id,
                user=user,
                tenant_id=tenant_id,
            )
        except EvaluationFailure as exc:
            if exc.reason == "source_image_not_found":
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Uploaded image not found") from exc
            if exc.reason == "image_storage_unavailable":
                raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Uploaded image storage is temporarily unavailable") from exc
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Uploaded image failed integrity or format verification") from exc
        final_text = ""
        content_hash = hashlib.sha256(image_bytes).hexdigest()
    else:
        final_text = (revision.content_text or "") if revision is not None else (submission.content_text or "")
        content_hash = hashlib.sha256(final_text.encode("utf-8")).hexdigest()
    evaluation = db.query(EvaluationEvent).filter(
        EvaluationEvent.tenant_id == tenant_id,
        EvaluationEvent.submission_id == submission.id,
        EvaluationEvent.revision_id == (revision.id if revision else None),
        EvaluationEvent.content_sha256 == content_hash,
    ).order_by(EvaluationEvent.created_at.desc()).first()
    if evaluation is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A completed review is required before finalizing")

    submission.content_text = final_text
    if submission.work_type == "image" and revision is not None:
        submission.file_id = image_file.id
    submission.status = "final"
    if revision is not None:
        revision.status = "final"
    db.commit()
    db.refresh(submission)
    _create_audit_log(
        db,
        actor_user=user,
        tenant=submission.tenant,
        action="submission_finalized",
        resource_type="submission",
        resource_id=str(submission.id),
        outcome="success",
        details={"evaluation_id": evaluation.id, "revision_id": revision.id if revision else None},
    )
    return submission


@app.get("/api/submissions/{submission_id}/workflow", response_model=WorkflowResponse)
def get_submission_workflow(
    submission_id: int,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    submission = _tenant_submission(db, submission_id, tenant_id)
    revisions = db.query(SubmissionRevision).filter(
        SubmissionRevision.submission_id == submission.id,
    ).order_by(SubmissionRevision.revision_number.asc()).all()
    events = db.query(EvaluationEvent).filter(
        EvaluationEvent.tenant_id == tenant_id,
        EvaluationEvent.submission_id == submission.id,
    ).order_by(EvaluationEvent.created_at.asc(), EvaluationEvent.id.asc()).all()
    generic_events = [event for event in events if event.result_json.get("kind") != "copywriting"]
    copywriting_events = [event for event in events if event.result_json.get("kind") == "copywriting"]
    memory_by_subrole = {
        memory.subrole: [str(item["text"]) for item in memory.patterns_json]
        for memory in db.query(BehavioralMemory).filter(
            BehavioralMemory.tenant_id == tenant_id,
            BehavioralMemory.user_id == submission.user_id,
        ).all()
    }
    patterns = [
        f"{subrole_label(subrole)}: {pattern}"
        for subrole, entries in memory_by_subrole.items()
        for pattern in entries
    ]
    membership = db.query(Membership).filter(
        Membership.user_id == submission.user_id,
        Membership.tenant_id == tenant_id,
    ).first()
    return WorkflowResponse(
        submission=SubmissionResponse.model_validate(submission),
        subroles=(
            membership.subroles
            if membership is not None and isinstance(membership.subroles, list)
            else [UNASSIGNED_SUBROLE]
        ),
        review_unavailable_reason=_review_unavailable_reason(
            membership,
            db=db,
            tenant_id=tenant_id,
        ),
        revisions=[RevisionResponse.model_validate(item) for item in revisions],
        evaluations=[
            _evaluation_response(
                item,
                memory_by_subrole.get(item.subrole, []),
                user=user,
                tenant_id=tenant_id,
                db=db,
            )
            for item in generic_events
        ],
        copywriting_evaluations=[
            _copywriting_evaluation_response(item, submission, db, user=user)
            for item in copywriting_events
        ],
        patterns=patterns,
    )


@app.get("/api/rubric", response_model=RubricVersionResponse)
def get_rubric(
    work_type: str = "text",
    subrole: str = SHARED_SUBROLE,
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    if work_type not in {"text", "image"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported rubric type")
    if subrole == UNASSIGNED_SUBROLE:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported rubric subrole")
    if subrole != SHARED_SUBROLE:
        get_professional_role(db, tenant_id=tenant_id, role_id=subrole)
    try:
        rubric = _active_rubric(db, tenant_id, work_type, subrole)
    except IntelligenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return RubricVersionResponse(
        id=rubric.id,
        tenant_id=rubric.tenant_id,
        version=rubric.version,
        work_type=rubric.work_type,
        subrole=rubric.subrole,
        is_active=rubric.is_active,
        criteria=[
            RubricCriterionResponse(**rubric_criterion_snapshot(item))
            for item in sorted(rubric.criteria, key=lambda criterion: criterion.criterion_key)
        ],
        created_at=rubric.created_at,
    )


@app.post("/api/rubric/versions", response_model=RubricVersionResponse)
def create_rubric_version(
    payload: RubricVersionCreate,
    user: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    keys = [item.key for item in payload.criteria]
    if len(keys) != len(set(keys)):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Rubric criterion keys must be unique")
    if payload.subrole == UNASSIGNED_SUBROLE:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported rubric subrole")
    if payload.subrole != SHARED_SUBROLE:
        get_professional_role(db, tenant_id=tenant_id, role_id=payload.subrole)
    duplicate = db.query(RubricVersion).filter(
        RubricVersion.tenant_id == tenant_id,
        RubricVersion.version == payload.version,
        RubricVersion.work_type == payload.work_type,
        RubricVersion.subrole == payload.subrole,
        RubricVersion.evaluation_type == "general",
    ).first()
    if duplicate is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Rubric version already exists")

    db.query(RubricVersion).filter(
        RubricVersion.tenant_id == tenant_id,
        RubricVersion.work_type == payload.work_type,
        RubricVersion.subrole == payload.subrole,
        RubricVersion.evaluation_type == "general",
        RubricVersion.is_active.is_(True),
    ).update({RubricVersion.is_active: False}, synchronize_session=False)
    rubric = RubricVersion(
        tenant_id=tenant_id,
        version=payload.version,
        work_type=payload.work_type,
        subrole=payload.subrole,
        evaluation_type="general",
        is_active=True,
        created_by_user_id=user.id,
        criteria=[
            RubricCriterion(
                criterion_key=item.key,
                name=item.name,
                guidance=item.guidance,
                scoring_anchors=criterion_evidence_anchors(item.evidence_requirements),
            )
            for item in payload.criteria
        ],
    )
    db.add(rubric)
    db.commit()
    db.refresh(rubric)
    _create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action="rubric_version_created",
        resource_type="rubric_version",
        resource_id=str(rubric.id),
        outcome="success",
        details={
            "version": rubric.version,
            "criterion_count": len(rubric.criteria),
            "subrole": rubric.subrole,
        },
    )
    return get_rubric(
        work_type=payload.work_type,
        subrole=payload.subrole,
        tenant_id=tenant_id,
        db=db,
    )


def _copywriting_rubric_response(rubric: RubricVersion) -> CopywritingRubricVersionResponse:
    return CopywritingRubricVersionResponse(
        id=rubric.id,
        tenant_id=rubric.tenant_id,
        version=rubric.version,
        work_type="text",
        subrole=rubric.subrole,
        evaluation_type="copywriting",
        passing_threshold=rubric.passing_threshold,
        mandatory_gates=rubric.mandatory_gates,
        is_active=rubric.is_active,
        criteria=[
            CopywritingRubricCriterionResponse(
                key=item.criterion_key,
                name=item.name,
                guidance=item.guidance,
                weight=item.weight,
                scoring_anchors=item.scoring_anchors,
            )
            for item in sorted(rubric.criteria, key=lambda criterion: criterion.criterion_key)
        ],
        created_at=rubric.created_at,
    )


@app.get("/api/copywriting/rubric", response_model=CopywritingRubricVersionResponse)
def get_copywriting_rubric(
    subrole: str = "copywriter",
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    role = get_professional_role(db, tenant_id=tenant_id, role_id=subrole)
    if role.evaluator_type != "copywriting":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Copywriting rubrics are only available for the Copywriter role")
    return _copywriting_rubric_response(ensure_copywriting_rubric(db, tenant_id, subrole))


@app.post("/api/copywriting/rubric/versions", response_model=CopywritingRubricVersionResponse)
def create_copywriting_rubric_version(
    payload: CopywritingRubricCreate,
    user: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    role = get_professional_role(db, tenant_id=tenant_id, role_id=payload.subrole)
    if role.evaluator_type != "copywriting":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Copywriting rubrics are only available for the Copywriter role")
    try:
        validate_copywriting_rubric(payload.criteria, payload.passing_threshold, payload.mandatory_gates)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    for criterion in payload.criteria:
        if any(not anchor.strip() for anchor in criterion.scoring_anchors.values()):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Scoring anchors cannot be empty")
    duplicate = db.query(RubricVersion).filter(
        RubricVersion.tenant_id == tenant_id,
        RubricVersion.version == payload.version,
        RubricVersion.work_type == "text",
        RubricVersion.subrole == payload.subrole,
        RubricVersion.evaluation_type == "copywriting",
    ).first()
    if duplicate is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Copywriting rubric version already exists")

    db.query(RubricVersion).filter(
        RubricVersion.tenant_id == tenant_id,
        RubricVersion.work_type == "text",
        RubricVersion.subrole == payload.subrole,
        RubricVersion.evaluation_type == "copywriting",
        RubricVersion.is_active.is_(True),
    ).update({RubricVersion.is_active: False}, synchronize_session=False)
    rubric = RubricVersion(
        tenant_id=tenant_id,
        version=payload.version,
        work_type="text",
        subrole=payload.subrole,
        evaluation_type="copywriting",
        passing_threshold=payload.passing_threshold,
        mandatory_gates=payload.mandatory_gates or dict(COPYWRITING_GATES),
        is_active=True,
        created_by_user_id=user.id,
        criteria=[
            RubricCriterion(
                criterion_key=item.key,
                name=item.name,
                guidance=item.guidance,
                weight=item.weight,
                scoring_anchors=item.scoring_anchors,
            )
            for item in payload.criteria
        ],
    )
    db.add(rubric)
    db.commit()
    db.refresh(rubric)
    _create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action="copywriting_rubric_version_created",
        resource_type="rubric_version",
        resource_id=str(rubric.id),
        outcome="success",
        details={"version": rubric.version, "subrole": rubric.subrole},
    )
    return _copywriting_rubric_response(rubric)


@app.get("/api/copywriting/pilot-config", response_model=CopywritingPilotConfigResponse)
def get_copywriting_pilot_config(
    tenant_id: int = Depends(get_accessible_tenant_id),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ensure_pilot_config(db, tenant_id)


@app.put("/api/copywriting/pilot-config", response_model=CopywritingPilotConfigResponse)
def update_copywriting_pilot_config(
    payload: CopywritingPilotConfigUpdate,
    user: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    pilot_role = get_professional_role(db, tenant_id=tenant_id, role_id=payload.subrole)
    if pilot_role.evaluator_type != "copywriting":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose a Copywriter role for the copywriting pilot")
    get_professional_role(db, tenant_id=tenant_id, role_id=payload.assigned_manager_subrole)
    employee_membership = None
    if payload.employee_user_id is not None:
        employee_membership = db.query(Membership).filter(
            Membership.user_id == payload.employee_user_id,
            Membership.tenant_id == tenant_id,
            Membership.role == RoleName.USER.value,
        ).first()
        if employee_membership is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found in this company")
        if payload.subrole not in employee_membership.subroles:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Employee is not assigned the configured subrole")
    reviewer_user_id = payload.reviewer_user_id or user.id
    if reviewer_user_id != user.id:
        reviewer_membership = db.query(Membership).filter(
            Membership.user_id == reviewer_user_id,
            Membership.tenant_id == tenant_id,
            Membership.role.in_([RoleName.ADMIN.value, RoleName.MEKANIC.value]),
        ).first()
        if reviewer_membership is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reviewer is not a manager in this company")

    config = ensure_pilot_config(db, tenant_id)
    config.employee_name = payload.employee_name
    config.employee_user_id = payload.employee_user_id
    config.subrole = payload.subrole
    config.assigned_manager_subrole = payload.assigned_manager_subrole
    config.brand = payload.brand or None
    config.initial_task_type = payload.initial_task_type
    config.sample_size = payload.sample_size
    config.reviewer_user_id = reviewer_user_id
    config.version += 1
    db.commit()
    db.refresh(config)
    _create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action="copywriting_pilot_config_updated",
        resource_type="copywriting_pilot_config",
        resource_id=str(config.id),
        outcome="success",
        details={
            "version": config.version,
            "subrole": config.subrole,
            "assigned_manager_subrole": config.assigned_manager_subrole,
            "brand": config.brand,
        },
    )
    return config


def _copywriting_evaluation_response(
    event: EvaluationEvent,
    submission: Submission,
    db: Session,
    *,
    user: User,
    authorization_operation: str = "read",
) -> CopywritingEvaluationResponse:
    _require_current_evaluation_reference_access(
        event,
        user=user,
        tenant_id=submission.tenant_id,
        db=db,
        operation=authorization_operation,
    )
    review = db.query(EvaluationManagerReview).filter(
        EvaluationManagerReview.tenant_id == event.tenant_id,
        EvaluationManagerReview.evaluation_event_id == event.id,
    ).order_by(
        EvaluationManagerReview.created_at.desc(),
        EvaluationManagerReview.id.desc(),
    ).first()
    manager_review = (
        {
            "status": "pending",
            "final_approval_status": None,
            "reviewer_user_id": None,
            "reviewed_at": None,
        }
        if review is None
        else {
            **review.review_json,
            "status": "reviewed",
            "reviewer_user_id": review.reviewer_user_id,
            "reviewed_at": review.created_at,
        }
    )
    result = dict(event.result_json)
    return CopywritingEvaluationResponse(
        evaluation_id=event.id,
        submission_id=event.submission_id,
        revision_id=event.revision_id,
        overall_score=result.get("overall_score"),
        status=result["status"],
        passing_threshold=result["passing_threshold"],
        result=result,
        rubric_version=event.rubric_version.version,
        provider=event.provider,
        model=event.model,
        submission_timestamp=submission.created_at,
        evaluation_timestamp=event.created_at,
        manager_review=manager_review,
        responsibility_snapshot=event.responsibility_snapshot,
    )


@app.post("/api/copywriting/submissions", response_model=SubmissionResponse)
def create_copywriting_submission(
    payload: CopywritingSubmissionCreate,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    role = get_professional_role(db, tenant_id=tenant_id, role_id=payload.subrole)
    if role.evaluator_type != "copywriting":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose a Copywriter role")
    selected_product = None
    if payload.product_id is not None:
        selected_product = db.query(Product).filter(
            Product.id == payload.product_id,
            Product.tenant_id == tenant_id,
        ).first()
        if selected_product is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
        if selected_product.brand.casefold() != payload.brand.casefold():
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Product does not match the submission brand")
    content = payload.content_text
    file_id = None
    if payload.file_id is not None:
        file_obj = db.query(UploadedFile).filter(
            UploadedFile.id == payload.file_id,
            UploadedFile.tenant_id == tenant_id,
            UploadedFile.user_id == user.id,
        ).first()
        if file_obj is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="File not authorized")
        if (
            not file_obj.is_valid
            or not file_obj.original_name.lower().endswith(".md")
            or file_obj.content_type not in {"text/markdown", "text/plain"}
        ):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Copywriting submissions require a Markdown file")
        if file_obj.size_bytes > 40000:
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Markdown submission exceeds the 40 KB review limit")
        try:
            file_bytes = storage_service.read_bytes(file_obj.tenant_id, file_obj.user_id, file_obj.object_key)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Uploaded Markdown file not found") from exc
        except (StorageError, OSError) as exc:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Uploaded file storage is temporarily unavailable") from exc
        if (
            len(file_bytes) != file_obj.size_bytes
            or not storage_service.verify_checksum(file_bytes, file_obj.checksum)
        ):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Uploaded Markdown file failed integrity verification")
        try:
            content = file_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Markdown file must contain valid UTF-8 text") from exc
        if "\0" in content:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Markdown file contains invalid binary data")
        file_id = file_obj.id
    if content is None or not content.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Copywriting text is required")
    if len(content) > 40000:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Copywriting submission exceeds the 40 KB review limit")

    submission = Submission(
        tenant_id=tenant_id,
        user_id=user.id,
        title=payload.title,
        work_type="text",
        status="draft",
        content_text=content,
        file_id=file_id,
        metadata_json={
            "source": "copywriting_pilot",
            "workflow": "copywriting",
            "brand": payload.brand,
            **({"product_id": selected_product.id} if selected_product else {}),
            "subrole": payload.subrole,
            "task_type": payload.task_type,
            "platform": payload.platform,
            "target_audience": payload.target_audience,
            "task_objective": payload.task_objective,
            "creative_brief": payload.creative_brief,
            "reference_versions": {str(key): value for key, value in payload.reference_versions.items()},
        },
    )
    db.add(submission)
    db.commit()
    db.refresh(submission)
    _create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action="copywriting_submission_created",
        resource_type="submission",
        resource_id=str(submission.id),
        outcome="success",
        details={"brand": payload.brand, "task_type": payload.task_type, "subrole": payload.subrole},
    )
    return submission


@app.post(
    "/api/copywriting/submissions/{submission_id}/evaluate",
    response_model=CopywritingEvaluationResponse,
)
def review_copywriting_submission(
    submission_id: int,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    submission = _tenant_submission(db, submission_id, tenant_id)
    try:
        [(evaluation, _)] = _execute_formal_review(
            db, user=user, tenant_id=tenant_id,
            context=FormalPersistenceContext(submission_id=submission_id, workflow="copywriting"),
        )
    except IntelligenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except CopywritingEvaluationFailure as exc:
        if exc.reason == "text_required":
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Copywriting text is required") from exc
        if exc.reason == "text_too_long":
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Copywriting submission exceeds the review limit") from exc
        if exc.reason == "responsibility_context_too_large":
            raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Professional responsibility context exceeds the review limit") from exc
        if exc.reason == "product_not_found":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission product not found") from exc
        if exc.reason == "product_brand_mismatch":
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Product does not match the submission brand") from exc
        if exc.reason == "rubric_not_configured":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Copywriting rubric configuration is invalid") from exc
        if exc.reason == "invalid_provider_evidence":
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="AI evaluation failed evidence validation") from exc
        if exc.provider_failure:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="AI evaluation is temporarily unavailable") from exc
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="AI evaluation returned an invalid result") from exc
    return _copywriting_evaluation_response(
        evaluation,
        submission,
        db,
        user=user,
        authorization_operation="evaluate",
    )


@app.get(
    "/api/copywriting/submissions/{submission_id}/workflow",
    response_model=CopywritingWorkflowResponse,
)
def get_copywriting_workflow(
    submission_id: int,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    submission = db.query(Submission).filter(
        Submission.id == submission_id,
        Submission.tenant_id == tenant_id,
    ).first()
    if submission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    try:
        context = _copywriting_context(submission)
    except IntelligenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    events = db.query(EvaluationEvent).filter(
        EvaluationEvent.tenant_id == tenant_id,
        EvaluationEvent.submission_id == submission.id,
    ).order_by(EvaluationEvent.created_at.desc(), EvaluationEvent.id.desc()).all()
    copywriting_events = [event for event in events if event.result_json.get("kind") == "copywriting"]
    return CopywritingWorkflowResponse(
        submission=SubmissionResponse.model_validate(submission),
        context=context,
        evaluations=[
            _copywriting_evaluation_response(event, submission, db, user=user)
            for event in copywriting_events
        ],
    )


@app.post(
    "/api/copywriting/evaluations/{evaluation_id}/manager-review",
    response_model=CopywritingEvaluationResponse,
)
def create_copywriting_manager_review(
    evaluation_id: int,
    payload: CopywritingManagerReviewCreate,
    user: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    evaluation = db.query(EvaluationEvent).filter(
        EvaluationEvent.id == evaluation_id,
        EvaluationEvent.tenant_id == tenant_id,
    ).first()
    if evaluation is None or evaluation.result_json.get("kind") != "copywriting":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Copywriting evaluation not found")
    config = db.query(CopywritingPilotConfig).filter(
        CopywritingPilotConfig.tenant_id == tenant_id,
    ).first()
    if config is not None and config.reviewer_user_id is not None and config.reviewer_user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the assigned reviewer can review this evaluation")

    result = evaluation.result_json
    criterion_map = {item["criterion_key"]: item for item in result.get("criteria", [])}
    override_keys = {item.criterion_key for item in payload.score_overrides}
    correction_keys = {item.criterion_key for item in payload.feedback_corrections}
    if not override_keys.issubset(criterion_map) or not correction_keys.issubset(criterion_map):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Review changes must target evaluated criteria")
    overrides = [item.model_dump() for item in payload.score_overrides]
    corrected = [item.model_dump() for item in payload.feedback_corrections]
    overridden_total_score = None
    if result.get("overall_score") is not None:
        override_by_key = {item["criterion_key"]: item["score"] for item in overrides}
        overridden_total_score = calculate_weighted_score([
            {
                "weight": item["weight"],
                "score": override_by_key.get(item["criterion_key"], item["score"]),
            }
            for item in result["criteria"]
        ])
    review_json = {
        "accept_ai_evaluation": payload.accept_ai_evaluation,
        "score_overrides": overrides,
        "feedback_corrections": corrected,
        "review_comments": payload.review_comments,
        "final_approval_status": payload.final_approval_status,
        "overridden_total_score": overridden_total_score,
    }
    review = EvaluationManagerReview(
        tenant_id=tenant_id,
        evaluation_event_id=evaluation.id,
        reviewer_user_id=user.id,
        review_json=review_json,
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    _create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action="copywriting_manager_review_created",
        resource_type="evaluation",
        resource_id=str(evaluation.id),
        outcome="success",
        details={
            "review_id": review.id,
            "final_approval_status": payload.final_approval_status,
            "overridden_criteria": sorted(override_keys),
            "corrected_feedback_criteria": sorted(correction_keys),
        },
    )
    submission = db.query(Submission).filter(
        Submission.id == evaluation.submission_id,
        Submission.tenant_id == tenant_id,
    ).one()
    return _copywriting_evaluation_response(evaluation, submission, db, user=user)


@app.get("/api/products", response_model=list[ProductResponse])
def list_products(
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    return db.query(Product).filter(
        Product.tenant_id == tenant_id,
    ).order_by(Product.brand.asc(), Product.name.asc(), Product.id.asc()).all()


@app.post("/api/products", response_model=ProductResponse)
def create_product(
    payload: ProductCreate,
    user: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    product = Product(
        tenant_id=tenant_id,
        name=payload.name,
        brand=payload.brand,
        attributes_json=payload.attributes,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    _create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action="product_created",
        resource_type="product",
        resource_id=str(product.id),
        outcome="success",
        details={"name": product.name, "brand": product.brand},
    )
    return product


def _validate_reference_products(
    db: Session,
    *,
    tenant_id: int,
    brand: str | None,
    product_ids: list[int],
) -> list[Product]:
    if len(product_ids) != len(set(product_ids)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Product IDs must be unique",
        )
    if not product_ids:
        return []
    products = db.query(Product).filter(
        Product.tenant_id == tenant_id,
        Product.id.in_(product_ids),
    ).all()
    products_by_id = {product.id: product for product in products}
    if len(products_by_id) != len(product_ids):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="One or more products were not found")
    if not brand or any(
        product.brand.casefold() != brand.casefold()
        for product in products
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Product associations must match the reference brand",
        )
    return [products_by_id[product_id] for product_id in product_ids]


@app.get("/api/references", response_model=list[ReferenceDocumentResponse])
def list_reference_documents(
    category: str | None = None,
    brand: str | None = None,
    subrole: str | None = None,
    task_type: str | None = None,
    approval_status: str | None = None,
    scope: str = "tenant",
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    if scope not in {"tenant", "global"}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid reference scope")
    is_mekanic = RoleName.MEKANIC.value in db_role_names(user, db, user.tenant_id)
    if scope == "global":
        if not is_mekanic:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Global scope requires Mekanic access")
        affected_tenant_ids = [
            row[0]
            for row in db.query(ReferenceDocument.tenant_id)
            .distinct()
            .order_by(ReferenceDocument.tenant_id.asc())
            .all()
        ]
        _create_audit_log(
            db,
            actor_user=user,
            tenant=None,
            action="reference_list_global",
            resource_type="reference_document",
            resource_id=None,
            outcome="success",
            details={
                "scope": "global",
                "selected_tenant_id": tenant_id,
                "affected_tenant_ids": affected_tenant_ids,
            },
        )
    query = db.query(ReferenceDocument)
    if scope == "tenant":
        query = query.filter(ReferenceDocument.tenant_id == tenant_id)
    if category is not None:
        query = query.filter(ReferenceDocument.category == category)
    if brand is not None:
        query = query.filter(
            or_(
                ReferenceDocument.brand == brand,
                ReferenceDocument.brand == "*",
                ReferenceDocument.brand.is_(None),
            )
        )
    if subrole is not None:
        query = query.filter(ReferenceDocument.subrole == subrole)
    if task_type is not None:
        query = query.filter(ReferenceDocument.task_type == task_type)
    if approval_status is not None:
        query = query.filter(ReferenceDocument.approval_status == approval_status)
    roles = db_role_names(user, db, tenant_id) | db_role_names(user, db, user.tenant_id)
    is_admin = RoleName.ADMIN.value in roles
    if not is_mekanic and not is_admin:
        query = query.filter(ReferenceDocument.approval_status == "approved")
        membership = db.query(Membership).filter(
            Membership.user_id == user.id,
            Membership.tenant_id == tenant_id,
        ).first()
        assigned = membership.subroles if membership is not None else [UNASSIGNED_SUBROLE]
        assigned = [
            role_id for role_id in assigned
            if isinstance(role_id, str) and role_id not in {UNASSIGNED_SUBROLE, SHARED_SUBROLE}
        ] if isinstance(assigned, list) else []
        available_roles = db.query(ProfessionalRole).filter(
            ProfessionalRole.id.in_(assigned),
            ProfessionalRole.is_active.is_(True),
            or_(
                ProfessionalRole.scope == "global",
                (ProfessionalRole.scope == "tenant") & (ProfessionalRole.tenant_id == tenant_id),
            ),
        ).all() if assigned else []
        assigned_role_ids = [
            role.id for role in available_roles
            if role.scope != "global"
            or (
                db.get(TenantProfessionalRoleConfig, (tenant_id, role.id)) is None
                or db.get(TenantProfessionalRoleConfig, (tenant_id, role.id)).is_enabled
            )
        ]
        if not assigned_role_ids:
            return []
        query = query.filter(ReferenceDocument.subrole.in_([SHARED_SUBROLE, *assigned_role_ids]))
    documents = query.order_by(
        ReferenceDocument.tenant_id.asc(),
        ReferenceDocument.slug.asc(),
    ).all()
    documents = [
        document
        for document in documents
        if authorize_reference_document(
            db,
            user=user,
            tenant_id=tenant_id if scope == "tenant" else document.tenant_id,
            document=document,
            operation="read",
        ).allowed
    ]
    db.commit()
    return [
        ReferenceDocumentResponse.model_validate(document).model_copy(
            update={"product_ids": document.product_ids}
        )
        for document in documents
    ]


def _persist_reference_document(
    payload: ReferenceDocumentCreate,
    *,
    user: User,
    tenant_id: int,
    db: Session,
    audit_action: str,
) -> ReferenceDocumentResponse:
    if payload.subrole != SHARED_SUBROLE:
        get_professional_role(db, tenant_id=tenant_id, role_id=payload.subrole)
    existing = db.query(ReferenceDocument).filter(
        ReferenceDocument.tenant_id == tenant_id,
        ReferenceDocument.slug == payload.slug,
    ).first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Reference slug already exists")
    products = _validate_reference_products(
        db,
        tenant_id=tenant_id,
        brand=payload.brand,
        product_ids=payload.product_ids,
    )
    if payload.department_id is not None:
        _department_in_tenant(
            db, tenant_id=tenant_id, department_id=payload.department_id,
        )
    document = ReferenceDocument(
        tenant_id=tenant_id,
        department_id=payload.department_id,
        slug=payload.slug,
        title=payload.title,
        markdown_content=payload.markdown_content,
        subrole=payload.subrole,
        category=payload.category,
        brand=payload.brand or None,
        task_type=payload.task_type,
        approval_status=payload.approval_status,
        created_by_user_id=user.id,
        updated_by_user_id=user.id,
    )
    db.add(document)
    db.flush()
    document.product_associations = [
        ReferenceProduct(tenant_id=tenant_id, product=product)
        for product in products
    ]
    index_reference_document(db, document, allow_keyword_fallback=True)
    db.commit()
    db.refresh(document)
    if document.approval_status == "approved":
        generate_reference_handoff(
            db,
            tenant_id=tenant_id,
            actor=user,
            reference=document,
            event_type="reference_created",
        )
    _create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action=audit_action,
        resource_type="reference_document",
        resource_id=str(document.id),
        outcome="success",
        details={
            "slug": document.slug,
            "subrole": document.subrole,
            "category": document.category,
            "brand": document.brand,
            "task_type": document.task_type,
            "approval_status": document.approval_status,
            "product_ids": [product.id for product in products],
            "department_id": document.department_id,
        },
    )
    return ReferenceDocumentResponse.model_validate(document).model_copy(
        update={"product_ids": document.product_ids}
    )


def _validate_reference_mutation_scope(scope: str) -> None:
    if scope == "global":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reference mutations require tenant scope",
        )
    if scope != "tenant":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid reference scope",
        )


@app.post("/api/references", response_model=ReferenceDocumentResponse)
def create_reference_document(
    payload: ReferenceDocumentCreate,
    scope: str = Query(default="tenant"),
    user: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _validate_reference_mutation_scope(scope)
    return _persist_reference_document(
        payload,
        user=user,
        tenant_id=tenant_id,
        db=db,
        audit_action="reference_created",
    )


@app.post(
    "/api/reference-upload-requests",
    response_model=ReferenceDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
def request_reference_upload(
    file: UploadFile = File(...),
    metadata_json: str = Form(...),
    scope: str = Query(default="tenant"),
    user: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _validate_reference_mutation_scope(scope)
    filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Filename required")
    if not filename.lower().endswith(".md"):
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Only Markdown files are accepted")

    content = file.file.read(20_001)
    if len(content) > 20_000:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Reference Markdown exceeds 20 KB",
        )
    try:
        markdown_content = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Reference Markdown must be UTF-8") from exc

    try:
        metadata = ReferenceUploadMetadata.model_validate_json(metadata_json)
        payload = ReferenceDocumentCreate(
            **metadata.model_dump(),
            markdown_content=markdown_content,
            approval_status="pending",
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.errors(include_input=False),
        ) from exc

    return _persist_reference_document(
        payload,
        user=user,
        tenant_id=tenant_id,
        db=db,
        audit_action="reference_upload_requested",
    )


@app.put("/api/references/{reference_id}", response_model=ReferenceDocumentResponse)
def update_reference_document(
    reference_id: int,
    payload: ReferenceDocumentUpdate,
    scope: str = Query(default="tenant"),
    user: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _validate_reference_mutation_scope(scope)
    document = db.query(ReferenceDocument).filter(
        ReferenceDocument.id == reference_id,
        ReferenceDocument.tenant_id == tenant_id,
    ).first()
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reference document not found")
    if payload.subrole is not None and payload.subrole != SHARED_SUBROLE:
        get_professional_role(db, tenant_id=tenant_id, role_id=payload.subrole)
    reference_brand = payload.brand if "brand" in payload.model_fields_set else document.brand
    selected_product_ids = (
        payload.product_ids or []
        if "product_ids" in payload.model_fields_set
        else document.product_ids
    )
    selected_products = _validate_reference_products(
        db,
        tenant_id=tenant_id,
        brand=reference_brand,
        product_ids=selected_product_ids,
    )
    association_changed = set(selected_product_ids) != set(document.product_ids)
    prior_department_id = document.department_id
    department_changed = (
        "department_id" in payload.model_fields_set
        and payload.department_id != document.department_id
    )
    if department_changed:
        if payload.department_id is None:
            raise HTTPException(
                status_code=409,
                detail="A department-scoped reference cannot be made tenant-wide through an update",
            )
        _department_in_tenant(
            db, tenant_id=tenant_id, department_id=payload.department_id,
        )
        document.department_id = payload.department_id
        document.permission_revision += 1
    reference_changed = any((
        payload.title != document.title,
        payload.markdown_content != document.markdown_content,
        payload.subrole is not None and payload.subrole != document.subrole,
        payload.category is not None and payload.category != document.category,
        "brand" in payload.model_fields_set and (payload.brand or None) != document.brand,
        "task_type" in payload.model_fields_set and payload.task_type != document.task_type,
        association_changed,
        department_changed,
    ))
    history = list(document.version_history_json or [])
    history.append({
        "version": document.version,
        "title": document.title,
        "markdown_content": document.markdown_content,
        "department_id": prior_department_id,
        "subrole": document.subrole,
        "category": document.category,
        "brand": document.brand,
        "task_type": document.task_type,
        "approval_status": document.approval_status,
    })
    document.version_history_json = history
    document.title = payload.title
    document.markdown_content = payload.markdown_content
    if payload.subrole is not None:
        document.subrole = payload.subrole
    if "category" in payload.model_fields_set and payload.category is not None:
        document.category = payload.category
    if "brand" in payload.model_fields_set:
        document.brand = payload.brand or None
    if "task_type" in payload.model_fields_set:
        document.task_type = payload.task_type
    if "product_ids" in payload.model_fields_set:
        products_by_id = {product.id: product for product in selected_products}
        document.product_associations = [
            ReferenceProduct(tenant_id=tenant_id, product=products_by_id[product_id])
            for product_id in selected_product_ids
        ]
    if payload.approval_status is not None:
        document.approval_status = payload.approval_status
    elif reference_changed:
        document.approval_status = "pending"
    document.version += 1
    document.updated_by_user_id = user.id
    index_reference_document(db, document, allow_keyword_fallback=True)
    stale_groundings = db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.status == "current",
    ).all()
    for grounding in stale_groundings:
        grounding.status = "stale"
        grounding.stale_at = datetime.now(timezone.utc)
    for onboarding_document in db.query(OnboardingDocument).filter(
        OnboardingDocument.tenant_id == tenant_id,
        OnboardingDocument.reference_id == document.id,
    ).all():
        onboarding_document.approval_status = {
            "approved": "approved",
            "pending": "pending",
            "rejected": "rejected",
            "revoked": "revoked",
            "superseded": "superseded",
        }.get(document.approval_status, "unapproved")
        onboarding_document.reference_version = document.version
    db.commit()
    db.refresh(document)
    supersede_resource_handoffs(
        db,
        tenant_id=tenant_id,
        reference_id=document.id,
        reason="new_source_version",
    )
    if document.approval_status == "approved":
        generate_reference_handoff(
            db,
            tenant_id=tenant_id,
            actor=user,
            reference=document,
            event_type="reference_updated",
        )
    _create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action="reference_updated",
        resource_type="reference_document",
        resource_id=str(document.id),
        outcome="success",
        details={
            "slug": document.slug,
            "version": document.version,
            "subrole": document.subrole,
            "category": document.category,
            "brand": document.brand,
            "task_type": document.task_type,
            "approval_status": document.approval_status,
            "product_ids": document.product_ids,
            "department_id": document.department_id,
            "department_id": document.department_id,
        },
    )
    return ReferenceDocumentResponse.model_validate(document).model_copy(
        update={"product_ids": document.product_ids}
    )


@app.delete("/api/references/{reference_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reference_document(
    reference_id: int,
    scope: str = Query(default="tenant"),
    user: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _validate_reference_mutation_scope(scope)
    document = db.query(ReferenceDocument).filter(
        ReferenceDocument.id == reference_id,
        ReferenceDocument.tenant_id == tenant_id,
    ).first()
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reference document not found")
    slug = document.slug
    stale_groundings = db.query(OrganizationalGroundingOperation).filter(
        OrganizationalGroundingOperation.tenant_id == tenant_id,
        OrganizationalGroundingOperation.status == "current",
    ).all()
    for grounding in stale_groundings:
        grounding.status = "stale"
        grounding.stale_at = datetime.now(timezone.utc)
    onboarding_documents = db.query(OnboardingDocument).filter(
        OnboardingDocument.tenant_id == tenant_id,
        OnboardingDocument.reference_id == document.id,
    ).all()
    for onboarding_document in onboarding_documents:
        onboarding_document.approval_status = "unapproved"
        onboarding_document.reference_id = None
        onboarding_document.reference_version = None
    db.delete(document)
    db.commit()
    _create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action="reference_deleted",
        resource_type="reference_document",
        resource_id=str(reference_id),
        outcome="success",
        details={"slug": slug},
    )


@app.post("/api/files/upload")
def upload_file(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    content = file.file.read(settings.MAX_FILE_SIZE + 1)
    if len(content) > settings.MAX_FILE_SIZE:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="File exceeds size limit")

    if file.filename is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Filename required")

    stored_name = file.filename.replace("\\", "/").rsplit("/", 1)[-1]
    ext = (stored_name.rsplit(".", 1)[-1].lower() if "." in stored_name else "")
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported file type")

    content_type = (file.content_type or "").split(";", 1)[0].strip().lower()
    accepted_content_types = {
        "md": {"text/markdown", "text/plain"},
        "jpg": {"image/jpeg"},
        "jpeg": {"image/jpeg"},
        "png": {"image/png"},
    }
    if content_type not in accepted_content_types[ext]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File content type does not match its extension")

    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File is empty")
    if ext == "md":
        try:
            markdown = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Markdown file must contain valid UTF-8 text") from exc
        if "\x00" in markdown:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Markdown file contains invalid binary data")
    else:
        expected_format = "PNG" if ext == "png" else "JPEG"
        expected_signature = b"\x89PNG\r\n\x1a\n" if ext == "png" else b"\xff\xd8\xff"
        if not content.startswith(expected_signature):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File signature does not match its extension")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(content)) as image:
                    if image.format != expected_format:
                        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File signature does not match its extension")
                    image.load()
        except HTTPException:
            raise
        except (
            UnidentifiedImageError,
            OSError,
            SyntaxError,
            ValueError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ) as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Image file is invalid or corrupted") from exc

    try:
        object_key, checksum, size_bytes = storage_service.save_bytes(
            tenant_id, user.id, stored_name, content, content_type
        )
    except (StorageError, OSError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="File storage is temporarily unavailable",
        ) from exc
    uploaded = UploadedFile(
        tenant_id=tenant_id,
        user_id=user.id,
        original_name=stored_name,
        stored_name=stored_name,
        object_key=object_key,
        content_type=content_type,
        checksum=checksum,
        size_bytes=size_bytes,
        storage_backend=storage_service.backend,
        is_valid=True,
    )
    try:
        db.add(uploaded)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        try:
            storage_service.delete_object(tenant_id, user.id, object_key)
        except (StorageError, OSError, ValueError) as cleanup_error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="File record could not be saved and uploaded object cleanup failed",
            ) from cleanup_error
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="File record could not be saved",
        ) from exc
    db.refresh(uploaded)
    _create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action="file_uploaded",
        resource_type="uploaded_file",
        resource_id=str(uploaded.id),
        outcome="success",
        details={"size_bytes": size_bytes, "checksum": checksum},
    )
    return UploadedFileResponse.model_validate(uploaded)


@app.get("/api/files/{file_id}")
def get_file(
    file_id: int,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    is_mekanic = RoleName.MEKANIC.value in {
        membership.role.lower()
        for membership in user.memberships
        if membership.tenant_id == user.tenant_id
    }
    file_query = db.query(UploadedFile).filter(
        UploadedFile.id == file_id,
        UploadedFile.tenant_id == tenant_id,
    )
    if not is_mekanic:
        file_query = file_query.filter(UploadedFile.user_id == user.id)
    file_obj = file_query.first()
    if file_obj is None:
        _create_audit_log(
            db,
            actor_user=user,
            tenant=db.get(Tenant, tenant_id),
            action="file_read",
            resource_type="uploaded_file",
            resource_id=str(file_id),
            outcome="denied",
            details={"reason": "not_found_or_not_owned"},
        )
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    try:
        payload = storage_service.read_bytes(file_obj.tenant_id, file_obj.user_id, file_obj.object_key)
    except FileNotFoundError as exc:
        _create_audit_log(
            db,
            actor_user=user,
            tenant=db.get(Tenant, tenant_id),
            action="file_read",
            resource_type="uploaded_file",
            resource_id=str(file_id),
            outcome="failure",
            details={"reason": "object_not_found"},
        )
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored file not found") from exc
    except ValueError as exc:
        _create_audit_log(
            db,
            actor_user=user,
            tenant=db.get(Tenant, tenant_id),
            action="file_read",
            resource_type="uploaded_file",
            resource_id=str(file_id),
            outcome="failure",
            details={"reason": "invalid_object_key"},
        )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Stored file reference is invalid") from exc
    except StorageError as exc:
        _create_audit_log(
            db,
            actor_user=user,
            tenant=db.get(Tenant, tenant_id),
            action="file_read",
            resource_type="uploaded_file",
            resource_id=str(file_id),
            outcome="failure",
            details={"reason": "storage_unavailable"},
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="File storage is temporarily unavailable",
        ) from exc
    except OSError as exc:
        _create_audit_log(
            db,
            actor_user=user,
            tenant=db.get(Tenant, tenant_id),
            action="file_read",
            resource_type="uploaded_file",
            resource_id=str(file_id),
            outcome="failure",
            details={"reason": "storage_unavailable"},
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="File storage is temporarily unavailable",
        ) from exc
    if len(payload) != file_obj.size_bytes or not storage_service.verify_checksum(payload, file_obj.checksum):
        _create_audit_log(
            db,
            actor_user=user,
            tenant=db.get(Tenant, tenant_id),
            action="file_read",
            resource_type="uploaded_file",
            resource_id=str(file_id),
            outcome="failure",
            details={"reason": "integrity_check_failed"},
        )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Stored file integrity check failed")
    _create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action="file_read",
        resource_type="uploaded_file",
        resource_id=str(file_id),
        outcome="success",
        details={"size_bytes": len(payload)},
    )
    return {"file_id": file_obj.id, "filename": file_obj.original_name, "content_type": file_obj.content_type, "size_bytes": len(payload), "checksum": file_obj.checksum, "data": payload.hex()}


@app.get("/api/audit-logs", response_model=list[AuditLogResponse])
def audit_logs(
    user: User = Depends(require_tenant_admin),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    logs = db.query(AuditLog).filter(AuditLog.tenant_id == tenant_id).all()
    return [AuditLogResponse.model_validate(log) for log in logs]


def _report_access(user: User, db: Session, tenant_id: int, report_name: str) -> tuple[str, int | None]:
    tenant_roles = db_role_names(user, db, tenant_id)
    home_roles = db_role_names(user, db, user.tenant_id)
    if RoleName.MEKANIC.value in home_roles:
        return "tenant", None
    if RoleName.ADMIN.value in tenant_roles:
        return "tenant", None
    if RoleName.USER.value in tenant_roles:
        return "user", user.id
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"{report_name.capitalize()} report access denied",
    )


def _validate_report_subrole(
    user: User,
    db: Session,
    tenant_id: int,
    subrole: str | None,
) -> None:
    if subrole is None:
        return
    if subrole in {SHARED_SUBROLE, UNASSIGNED_SUBROLE}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unsupported report subrole")
    get_professional_role(db, tenant_id=tenant_id, role_id=subrole)
    roles = db_role_names(user, db, tenant_id) | db_role_names(user, db, user.tenant_id)
    if RoleName.MEKANIC.value in roles or RoleName.ADMIN.value in roles:
        return
    membership = db.query(Membership).filter(
        Membership.user_id == user.id,
        Membership.tenant_id == tenant_id,
    ).first()
    if membership is None or subrole not in membership.subroles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Report subrole access denied")


@app.get("/api/reports/daily", response_model=DailyReportResponse)
def daily_report(
    report_date: date_type | None = Query(default=None, alias="date"),
    subrole: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    scope, report_user_id = _report_access(user, db, tenant_id, "daily")
    _validate_report_subrole(user, db, tenant_id, subrole)

    selected_date = report_date or datetime.now(timezone.utc).date()
    try:
        return build_daily_report(
            db,
            tenant_id=tenant_id,
            report_date=selected_date,
            user_id=report_user_id,
            scope=scope,
            subrole=subrole,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Stored evaluation data is invalid; the daily report could not be generated",
        ) from exc


@app.get("/api/reports/monthly", response_model=MonthlyReportResponse)
def monthly_report(
    month_value: str | None = Query(
        default=None,
        alias="month",
        pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$",
    ),
    subrole: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    if month_value is None:
        current_utc = datetime.now(timezone.utc)
        selected_year, selected_month = current_utc.year, current_utc.month
    else:
        selected_year, selected_month = (int(part) for part in month_value.split("-"))
    if selected_year < 1 or selected_year > 9999 or (selected_year == 9999 and selected_month == 12):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Month is outside supported calendar bounds")
    scope, report_user_id = _report_access(user, db, tenant_id, "monthly")
    _validate_report_subrole(user, db, tenant_id, subrole)
    try:
        return build_monthly_report(
            db,
            tenant_id=tenant_id,
            year=selected_year,
            month=selected_month,
            user_id=report_user_id,
            scope=scope,
            subrole=subrole,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Stored evaluation data is invalid; the monthly report could not be generated",
        ) from exc


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def readiness(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.warning("database readiness check failed error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not ready",
        ) from exc
    return {"status": "ready", "database": "ok"}
