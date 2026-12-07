"""Administrative adapters and bounded external authentication endpoints."""

from datetime import datetime
from threading import Lock
from time import monotonic
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import create_audit_log
from app.database import get_db
from app.deps import get_accessible_tenant_id, get_current_user, require_tenant_admin
from app.external_authorization import (
    ExternalPrincipal, IntegrationScope, authorize_external_request, issue_employee_delegation, new_credential,
)
from app.intelligence_contracts import IntelligenceError
from app.models import ExternalApplication, ExternalApplicationCredential, ExternalIdentityMapping, Membership, Tenant, User, utc_now
from app.schemas import StrictInput

router = APIRouter(prefix="/api", tags=["External applications"])
Admin = Annotated[User, Depends(require_tenant_admin)]
Employee = Annotated[User, Depends(get_current_user)]
TenantId = Annotated[int, Depends(get_accessible_tenant_id)]
Database = Annotated[Session, Depends(get_db)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Subject = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255, pattern=r"^[^\x00-\x1f\x7f]+$")]
PageLimit = Annotated[int, Query(ge=1, le=100)]
PageOffset = Annotated[int, Query(ge=0, le=100000)]


class ApplicationCreate(StrictInput):
    name: Name
    description: str = Field(default="", max_length=2000)
    scopes: list[IntegrationScope] = Field(default_factory=list, max_length=len(IntegrationScope))


class ApplicationUpdate(StrictInput):
    name: Name | None = None
    description: str | None = Field(default=None, max_length=2000)
    scopes: list[IntegrationScope] | None = Field(default=None, max_length=len(IntegrationScope))
    enabled: bool | None = None


class ApplicationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    tenant_id: int
    name: str
    description: str
    scopes: list[IntegrationScope]
    created_by_user_id: int
    created_at: datetime
    updated_at: datetime
    disabled_at: datetime | None


class CredentialCreate(StrictInput):
    valid_days: int = Field(default=30, ge=1, le=90)


class CredentialView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    application_id: str
    created_by_user_id: int
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None


class CredentialIssued(CredentialView):
    secret: str


class MappingCreate(StrictInput):
    subject: Subject
    user_id: int = Field(gt=0)


class MappingView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    application_id: str
    subject: str
    user_id: int
    created_by_user_id: int
    created_at: datetime
    revoked_at: datetime | None


class DelegationCreate(StrictInput):
    application_id: UUID
    mapping_id: UUID
    artifact_id: Annotated[int, Field(strict=True, gt=0)] | None = None


class DelegationIssued(BaseModel):
    delegation: str
    expires_at: datetime


def _application(db: Session, tenant_id: int, app_id: UUID, *, lock: bool = False) -> ExternalApplication:
    filters = (ExternalApplication.tenant_id == tenant_id, ExternalApplication.id == str(app_id))
    query = db.query(ExternalApplication).filter(*filters).populate_existing()
    if lock:
        if db.get_bind().dialect.name == "sqlite":
            # SQLite has no SELECT FOR UPDATE. Serialize writers before checking lifecycle state.
            db.execute(update(ExternalApplication).where(*filters).values(updated_at=ExternalApplication.updated_at))
        else:
            query = query.with_for_update()
    application = query.first()
    if application is None:
        raise HTTPException(404, "Application not found")
    return application


def _credential(db: Session, application: ExternalApplication, credential_id: UUID) -> ExternalApplicationCredential:
    credential = db.query(ExternalApplicationCredential).filter_by(
        application_id=application.id, tenant_id=application.tenant_id, id=str(credential_id),
    ).first()
    if credential is None:
        raise HTTPException(404, "Credential not found")
    return credential


def _audit(db: Session, actor: User, application: ExternalApplication, action: str, **details: object) -> None:
    create_audit_log(
        db, actor_user=actor, tenant=db.get(Tenant, application.tenant_id),
        action=action, resource_type="external_application", resource_id=application.id,
        outcome="success", details=details, commit=False,
    )


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Application name, subject, or membership conflicts with current state") from exc


@router.get("/external-applications", response_model=list[ApplicationView])
def list_applications(actor: Admin, tenant_id: TenantId, db: Database, limit: PageLimit = 100, offset: PageOffset = 0):
    return db.query(ExternalApplication).filter_by(tenant_id=tenant_id).order_by(
        ExternalApplication.name_key, ExternalApplication.id,
    ).offset(offset).limit(limit).all()


@router.post("/external-applications", status_code=201, response_model=ApplicationView)
def register_application(payload: ApplicationCreate, actor: Admin, tenant_id: TenantId, db: Database):
    application = ExternalApplication(
        id=str(uuid4()), tenant_id=tenant_id, name=payload.name, name_key=payload.name.casefold(),
        description=payload.description, scopes=sorted(set(payload.scopes)), created_by_user_id=actor.id,
    )
    db.add(application)
    _audit(db, actor, application, "external_application_registered", scopes=application.scopes)
    _commit(db)
    return application


@router.get("/external-applications/{app_id}", response_model=ApplicationView)
def get_application(app_id: UUID, actor: Admin, tenant_id: TenantId, db: Database):
    return _application(db, tenant_id, app_id)


@router.patch("/external-applications/{app_id}", response_model=ApplicationView)
def update_application(
    app_id: UUID, payload: ApplicationUpdate, actor: Admin, tenant_id: TenantId, db: Database,
):
    application = _application(db, tenant_id, app_id, lock=True)
    fields = []
    if payload.name is not None and payload.name != application.name:
        application.name = payload.name
        application.name_key = payload.name.casefold()
        fields.append("name")
    if payload.description is not None and payload.description != application.description:
        application.description = payload.description
        fields.append("description")
    if fields:
        _audit(db, actor, application, "external_application_updated", fields=fields)
    if payload.scopes is not None and set(payload.scopes) != set(application.scopes):
        previous = application.scopes
        application.scopes = sorted(set(payload.scopes))
        application.authorization_revision += 1
        _audit(db, actor, application, "external_application_scopes_changed", previous=previous, scopes=application.scopes)
    if payload.enabled is not None and payload.enabled != (application.disabled_at is None):
        application.disabled_at = None if payload.enabled else utc_now()
        application.authorization_revision += 1
        if not payload.enabled:
            db.query(ExternalApplicationCredential).filter_by(
                application_id=application.id, tenant_id=tenant_id, revoked_at=None,
            ).update({"revoked_at": application.disabled_at})
        action = "external_application_enabled" if payload.enabled else "external_application_disabled"
        _audit(db, actor, application, action)
    _commit(db)
    return application


@router.get("/external-applications/{app_id}/credentials", response_model=list[CredentialView])
def list_credentials(
    app_id: UUID, actor: Admin, tenant_id: TenantId, db: Database, limit: PageLimit = 100, offset: PageOffset = 0,
):
    application = _application(db, tenant_id, app_id)
    return db.query(ExternalApplicationCredential).filter_by(application_id=application.id, tenant_id=tenant_id).order_by(
        ExternalApplicationCredential.created_at.desc(), ExternalApplicationCredential.id,
    ).offset(offset).limit(limit).all()


def _issue(
    db: Session, actor: User, application: ExternalApplication, payload: CredentialCreate,
    response: Response, previous: ExternalApplicationCredential | None = None,
) -> CredentialIssued:
    credential, secret = new_credential(application, actor, payload.valid_days)
    db.add(credential)
    details = {"credential_id": credential.id}
    if previous is not None:
        previous.revoked_at = utc_now()
        details["previous_credential_id"] = previous.id
    action = "external_credential_rotated" if previous else "external_credential_issued"
    _audit(db, actor, application, action, **details)
    _commit(db)
    response.headers["Cache-Control"] = "no-store"
    return CredentialIssued(**CredentialView.model_validate(credential).model_dump(), secret=secret)


@router.post("/external-applications/{app_id}/credentials", status_code=201, response_model=CredentialIssued)
def issue_credential(
    app_id: UUID, payload: CredentialCreate, response: Response, actor: Admin, tenant_id: TenantId, db: Database,
):
    application = _application(db, tenant_id, app_id, lock=True)
    if application.disabled_at is not None:
        raise HTTPException(409, "Application is disabled")
    existing = db.query(ExternalApplicationCredential.id).filter(
        ExternalApplicationCredential.application_id == application.id,
        ExternalApplicationCredential.tenant_id == tenant_id,
        ExternalApplicationCredential.revoked_at.is_(None),
        ExternalApplicationCredential.expires_at > utc_now(),
    ).first()
    if existing:
        raise HTTPException(409, "Rotate the active credential")
    return _issue(db, actor, application, payload, response)


@router.post(
    "/external-applications/{app_id}/credentials/{credential_id}/rotate",
    status_code=201, response_model=CredentialIssued,
)
def rotate_credential(
    app_id: UUID, credential_id: UUID, payload: CredentialCreate, response: Response,
    actor: Admin, tenant_id: TenantId, db: Database,
):
    application = _application(db, tenant_id, app_id, lock=True)
    previous = _credential(db, application, credential_id)
    active = db.query(ExternalApplicationCredential.id).filter(
        ExternalApplicationCredential.id == previous.id,
        ExternalApplicationCredential.revoked_at.is_(None),
        ExternalApplicationCredential.expires_at > utc_now(),
    ).first()
    if application.disabled_at is not None or not active:
        raise HTTPException(409, "Only an active credential can be rotated")
    return _issue(db, actor, application, payload, response, previous)


@router.delete("/external-applications/{app_id}/credentials/{credential_id}", status_code=204)
def revoke_credential(app_id: UUID, credential_id: UUID, actor: Admin, tenant_id: TenantId, db: Database):
    application = _application(db, tenant_id, app_id, lock=True)
    credential = _credential(db, application, credential_id)
    if credential.revoked_at is None:
        credential.revoked_at = utc_now()
        _audit(db, actor, application, "external_credential_revoked", credential_id=credential.id)
    _commit(db)


@router.get("/external-applications/{app_id}/mappings", response_model=list[MappingView])
def list_mappings(
    app_id: UUID, actor: Admin, tenant_id: TenantId, db: Database, limit: PageLimit = 100, offset: PageOffset = 0,
):
    application = _application(db, tenant_id, app_id)
    return db.query(ExternalIdentityMapping).filter_by(application_id=application.id, tenant_id=tenant_id).order_by(
        ExternalIdentityMapping.created_at.desc(), ExternalIdentityMapping.id,
    ).offset(offset).limit(limit).all()


@router.post("/external-applications/{app_id}/mappings", status_code=201, response_model=MappingView)
def create_mapping(app_id: UUID, payload: MappingCreate, actor: Admin, tenant_id: TenantId, db: Database):
    application = _application(db, tenant_id, app_id, lock=True)
    if application.disabled_at is not None:
        raise HTTPException(409, "Application is disabled")
    member = db.query(Membership.id).join(User).filter(
        Membership.tenant_id == tenant_id, Membership.user_id == payload.user_id, User.is_active.is_(True),
    ).first()
    if member is None:
        raise HTTPException(404, "Active tenant member not found")
    mapping = ExternalIdentityMapping(
        id=str(uuid4()), application_id=application.id, tenant_id=tenant_id,
        subject=payload.subject, user_id=payload.user_id, created_by_user_id=actor.id,
    )
    db.add(mapping)
    _audit(db, actor, application, "external_mapping_created", mapping_id=mapping.id, mapped_user_id=mapping.user_id)
    _commit(db)
    return mapping


@router.delete("/external-applications/{app_id}/mappings/{mapping_id}", status_code=204)
def revoke_mapping(app_id: UUID, mapping_id: UUID, actor: Admin, tenant_id: TenantId, db: Database):
    application = _application(db, tenant_id, app_id, lock=True)
    mapping = db.query(ExternalIdentityMapping).filter_by(
        id=str(mapping_id), application_id=application.id, tenant_id=tenant_id,
    ).first()
    if mapping is None:
        raise HTTPException(404, "Mapping not found")
    if mapping.revoked_at is None:
        mapping.revoked_at = utc_now()
        _audit(db, actor, application, "external_mapping_revoked", mapping_id=mapping.id)
    _commit(db)


@router.post("/integrations/delegations", status_code=201, response_model=DelegationIssued)
def delegate_employee(
    payload: DelegationCreate, request: Request, response: Response, user: Employee, tenant_id: TenantId, db: Database,
):
    try:
        token, expiry = issue_employee_delegation(
            db, tenant_id=tenant_id, application_id=str(payload.application_id), mapping_id=str(payload.mapping_id),
            user=user, session_jti=request.state.auth_session_jti, artifact_id=payload.artifact_id,
        )
    except IntelligenceError as exc:
        raise HTTPException(exc.status_code, exc.detail) from exc
    response.headers["Cache-Control"] = "no-store"
    return DelegationIssued(delegation=token, expires_at=expiry)


class _VerificationBudget:
    """Bound verification and unauthenticated audit writes per minute in each worker."""

    def __init__(self):
        self.lock = Lock()
        self.window = -1
        self.total = 0
        self.peers: dict[str, int] = {}

    def allow(self, peer: str) -> bool:
        window = int(monotonic() // 60)
        with self.lock:
            if window != self.window:
                self.window = window
                self.total = 0
                self.peers.clear()
            count = self.peers.get(peer, 0)
            if self.total >= 1200 or count >= 60:
                return False
            self.total += 1
            self.peers[peer] = count + 1
            return True


_budget = _VerificationBudget()


def integration_principal(
    request: Request, db: Session, scope: IntegrationScope | frozenset[IntegrationScope], *, count_request: bool = True,
) -> ExternalPrincipal:
    if count_request and not _budget.allow(request.client.host if request.client else "unknown"):
        raise HTTPException(429, "Integration request limit exceeded", headers={"Retry-After": "60"})
    if request.url.query or "x-tenant-id" in request.headers or "origin" in request.headers:
        create_audit_log(
            db, actor_user=None, tenant=None, action="external_transport_denied",
            resource_type="external_application", resource_id=None, outcome="denied",
        )
        raise IntelligenceError(403, "Integration access denied")
    authentication = request.headers.getlist("authorization")
    delegations = request.headers.getlist("x-kalai-delegation")
    scheme, _, token = authentication[0].partition(" ") if len(authentication) == 1 else ("", "", "")
    return authorize_external_request(
        db, token=token if scheme.lower() == "bearer" else "", scope=scope,
        delegation=delegations[0] if len(delegations) == 1 else None,
    )


def _integration_response(request: Request, db: Session, scope: IntegrationScope) -> JSONResponse:
    headers = {"Cache-Control": "no-store"}
    try:
        principal = integration_principal(request, db, scope)
    except IntelligenceError as exc:
        if exc.status_code == 401:
            headers["WWW-Authenticate"] = "Bearer"
        return JSONResponse({"detail": exc.detail}, exc.status_code, headers=headers)
    except HTTPException as exc:
        return JSONResponse({"detail": exc.detail}, exc.status_code, headers={**headers, **(exc.headers or {})})
    return JSONResponse({
        "application_id": principal.application_id,
        "tenant_id": principal.tenant_id,
        "scopes": sorted(principal.scopes),
        "identity": "employee" if principal.user is not None else "application",
    }, headers=headers)


@router.get("/integrations/capabilities")
def integration_capabilities(request: Request, db: Database):
    return _integration_response(request, db, IntegrationScope.CAPABILITIES)


@router.get("/integrations/identity")
def integration_identity(request: Request, db: Database):
    return _integration_response(request, db, IntegrationScope.IDENTITY)
