"""Resolve application credentials and employee delegation before intelligence runs."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import StrEnum
import hashlib
import hmac
import re
import secrets
from uuid import uuid4

from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.access import resolve_active_session
from app.audit import create_audit_log
from app.config import settings
from app.intelligence_contracts import IntelligenceError, IntelligenceResult, OperationMode, WorkRequest
from app.models import (
    ExternalApplication, ExternalApplicationCredential, ExternalIdentityMapping, Membership, Tenant, UploadedFile, User, utc_now,
)


class IntegrationScope(StrEnum):
    CAPABILITIES = "capabilities:read"
    IDENTITY = "identity:resolve"
    READINESS = "readiness:validate"
    INGESTION = "work:ingest"
    ADVISORY = "guidance:advisory"
    REVIEW = "guidance:review"
    PASSIVE = "guidance:passive"
    PASSIVE_AI = "guidance:passive-ai"


_APP_TOKEN = re.compile(r"kalai_app_([0-9a-f-]{36})\.([A-Za-z0-9_-]{43})", re.ASCII)
_AUDIENCE = "kalai:external-delegation"
_DELEGATION_PREFIX = "kalai_delegate_"


@dataclass(frozen=True)
class ExternalPrincipal:
    application_id: str
    credential_id: str
    tenant_id: int
    scopes: frozenset[IntegrationScope]
    mapping_id: str | None = None
    external_subject: str | None = None
    membership_id: int | None = None
    user: User | None = None
    artifact_id: int | None = None
    artifact_checksum: str | None = None


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def new_credential(
    application: ExternalApplication, actor: User, days: int,
) -> tuple[ExternalApplicationCredential, str]:
    credential_id = str(uuid4())
    token = f"kalai_app_{credential_id}.{secrets.token_urlsafe(32)}"
    credential = ExternalApplicationCredential(
        id=credential_id, application_id=application.id, tenant_id=application.tenant_id,
        secret_digest=hashlib.sha256(token.encode("ascii")).hexdigest(),
        created_by_user_id=actor.id, expires_at=utc_now() + timedelta(days=days),
    )
    return credential, token


def _credential_active(credential: ExternalApplicationCredential) -> bool:
    return credential.revoked_at is None and _utc(credential.expires_at) > utc_now()


def _denial(
    db: Session, code: int, reason: str, application: ExternalApplication | None = None,
) -> IntelligenceError:
    create_audit_log(
        db, actor_user=None, tenant=db.get(Tenant, application.tenant_id) if application else None,
        action="external_authorization_denied", resource_type="external_application",
        resource_id=application.id if application else None, outcome="denied",
        details={"reason": reason},
    )
    detail = "Invalid integration credentials" if code == 401 else "Integration access denied"
    return IntelligenceError(code, detail)


def _decode_delegation(token: str | None) -> dict:
    if not token or len(token) > 2048 or not token.startswith(_DELEGATION_PREFIX):
        raise JWTError("Missing or invalid delegation")
    return jwt.decode(
        token.removeprefix(_DELEGATION_PREFIX), settings.SECRET_KEY, algorithms=[settings.ALGORITHM],
        audience=_AUDIENCE, options={"require_exp": True, "require_iat": True, "require_sub": True},
    )


def authorize_external_request(
    db: Session, *, token: str, scope: IntegrationScope | frozenset[IntegrationScope], delegation: str | None = None,
) -> ExternalPrincipal:
    """Resolve an external principal afresh. Use a session dedicated to the request."""
    parsed = _APP_TOKEN.fullmatch(token)
    row = (
        db.query(ExternalApplicationCredential, ExternalApplication).join(
            ExternalApplication,
            (ExternalApplication.id == ExternalApplicationCredential.application_id)
            & (ExternalApplication.tenant_id == ExternalApplicationCredential.tenant_id),
        ).filter(ExternalApplicationCredential.id == parsed[1]).populate_existing().first()
        if parsed else None
    )
    digest = hashlib.sha256(token.encode("ascii")).hexdigest() if parsed else "0" * 64
    matches = hmac.compare_digest(digest, row[0].secret_digest if row else "f" * 64)
    if not matches or row is None:
        raise _denial(db, 401, "invalid_credential")
    credential, application = row
    if application.disabled_at is not None or not _credential_active(credential):
        raise _denial(db, 401, "inactive_credential_or_application", application)
    scopes = frozenset(item for item in IntegrationScope if item.value in application.scopes)
    required = frozenset({scope}) if isinstance(scope, IntegrationScope) else scope
    if not required.issubset(scopes):
        raise _denial(db, 403, "scope_denied", application)
    if required == {IntegrationScope.CAPABILITIES}:
        return ExternalPrincipal(application.id, credential.id, application.tenant_id, scopes)

    try:
        claims = _decode_delegation(delegation)
        if (
            claims.get("app") != application.id or claims.get("credential") != credential.id
            or claims.get("revision") != application.authorization_revision
        ):
            raise JWTError("Delegation does not match the application credential")
        mapping = db.query(ExternalIdentityMapping).filter_by(
            id=claims["sub"], application_id=application.id, tenant_id=application.tenant_id, revoked_at=None,
        ).populate_existing().first()
        if mapping is None:
            raise JWTError("Inactive mapping")
        user, _ = resolve_active_session(db, mapping.user_id, claims.get("sid"))
        membership = db.query(Membership).filter_by(
            user_id=user.id, tenant_id=application.tenant_id,
        ).populate_existing().first()
        if membership is None:
            raise JWTError("Inactive tenant membership")
    except (JWTError, IntelligenceError):
        raise _denial(db, 403, "employee_delegation_denied", application) from None
    return ExternalPrincipal(
        application.id, credential.id, application.tenant_id, scopes,
        mapping_id=mapping.id, external_subject=mapping.subject, membership_id=membership.id, user=user,
        artifact_id=claims.get("artifact_id"), artifact_checksum=claims.get("artifact_checksum"),
    )


def issue_employee_delegation(
    db: Session, *, tenant_id: int, application_id: str, mapping_id: str, user: User, session_jti: str,
    artifact_id: int | None = None,
) -> tuple[str, datetime]:
    _, session = resolve_active_session(db, user.id, session_jti)
    application = db.query(ExternalApplication).filter_by(
        id=application_id, tenant_id=tenant_id, disabled_at=None,
    ).first()
    mapping = db.query(ExternalIdentityMapping).filter_by(
        id=mapping_id, application_id=application_id, tenant_id=tenant_id, user_id=user.id, revoked_at=None,
    ).first()
    if application is None or mapping is None:
        raise IntelligenceError(404, "Active mapping not found")
    if not db.query(Membership.id).filter_by(user_id=user.id, tenant_id=tenant_id).first():
        raise IntelligenceError(403, "Tenant membership is required")
    if not (set(IntegrationScope) - {IntegrationScope.CAPABILITIES}).intersection(application.scopes):
        raise IntelligenceError(403, "Application has no employee scope")
    credential = db.query(ExternalApplicationCredential).filter(
        ExternalApplicationCredential.application_id == application.id,
        ExternalApplicationCredential.tenant_id == tenant_id,
        ExternalApplicationCredential.revoked_at.is_(None),
        ExternalApplicationCredential.expires_at > utc_now(),
    ).one_or_none()
    if credential is None:
        raise IntelligenceError(409, "Application has no active credential")

    now = utc_now()
    expiry = min(now + timedelta(minutes=5), _utc(session.expires_at), _utc(credential.expires_at))
    claims = {
        "sub": mapping.id, "app": application.id, "credential": credential.id, "sid": session.jti,
        "revision": application.authorization_revision, "aud": _AUDIENCE, "iat": now, "exp": expiry,
    }
    if artifact_id is not None:
        if not {
            IntegrationScope.INGESTION, IntegrationScope.READINESS, IntegrationScope.ADVISORY, IntegrationScope.PASSIVE,
        }.intersection(application.scopes):
            raise IntelligenceError(403, "Application has no work scope")
        artifact = owned_ingestion_artifact(db, user, tenant_id, artifact_id)
        claims.update(artifact_id=artifact.id, artifact_checksum=artifact.checksum)
    token = _DELEGATION_PREFIX + jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    create_audit_log(
        db, actor_user=user, tenant=db.get(Tenant, tenant_id), action="external_delegation_issued",
        resource_type="external_application", resource_id=application.id, outcome="success",
        details={"mapping_id": mapping.id},
    )
    return token, expiry


def owned_ingestion_artifact(db: Session, user: User, tenant_id: int, artifact_id: int) -> UploadedFile:
    artifact = db.query(UploadedFile).filter(
        UploadedFile.id == artifact_id, UploadedFile.tenant_id == tenant_id,
        UploadedFile.user_id == user.id, UploadedFile.is_valid.is_(True),
        UploadedFile.content_type.in_(("text/markdown", "image/jpeg", "image/png")),
    ).populate_existing().first()
    if artifact is None:
        raise IntelligenceError(404, "Artifact unavailable")
    return artifact


def resolve_external_readiness(
    db: Session, *, token: str, delegation: str, request: WorkRequest,
) -> IntelligenceResult:
    """Internal bridge only. Authentication and business authorization both run on each call."""
    from app.intelligence import _run_work_as_user

    principal = authorize_external_request(
        db, token=token, delegation=delegation, scope=IntegrationScope.READINESS,
    )
    if not isinstance(request, WorkRequest) or request.mode != OperationMode.READINESS or principal.user is None:
        raise IntelligenceError(403, "Integration access denied")
    try:
        return _run_work_as_user(db, principal.user, principal.tenant_id, request)
    except Exception:
        db.rollback()
        raise
