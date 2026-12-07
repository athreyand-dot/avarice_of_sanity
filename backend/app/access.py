from datetime import datetime, timezone

from jose import JWTError
from sqlalchemy.orm import Session

from app.intelligence_contracts import IntelligenceError
from app.models import AuthSession, Membership, RoleName, Tenant, User
from app.security import decode_access_token


def authenticate_access_session(db: Session, token: str) -> tuple[User, AuthSession]:
    try:
        payload = decode_access_token(token)
    except JWTError as exc:
        raise IntelligenceError(status_code=401, detail="Invalid token") from exc

    user_id = payload.get("sub")
    if not user_id:
        raise IntelligenceError(status_code=401, detail="Invalid token payload")

    try:
        internal_user_id = int(user_id)
    except (TypeError, ValueError) as exc:
        raise IntelligenceError(status_code=401, detail="Invalid token payload") from exc
    return resolve_active_session(db, internal_user_id, payload.get("jti"))


def authenticate_access_token(db: Session, token: str) -> User:
    user, _ = authenticate_access_session(db, token)
    return user


def resolve_active_session(db: Session, user_id: int, session_jti: str | None) -> tuple[User, AuthSession]:
    user = db.query(User).filter(User.id == user_id).populate_existing().first()
    if not user or not user.is_active:
        raise IntelligenceError(status_code=401, detail="User not found or inactive")

    session = None
    if isinstance(session_jti, str) and session_jti:
        session = db.query(AuthSession).filter(
            AuthSession.user_id == user.id, AuthSession.jti == session_jti,
        ).populate_existing().first()

    if session is None or session.revoked_at is not None:
        raise IntelligenceError(status_code=401, detail="Session is invalid or revoked")
    expiration = session.expires_at
    if expiration.tzinfo is None:
        expiration = expiration.replace(tzinfo=timezone.utc)
    if expiration <= datetime.now(timezone.utc):
        raise IntelligenceError(status_code=401, detail="Session has expired")

    return user, session


def db_role_names(user: User, db: Session, tenant_id: int | None = None) -> set[str]:
    membership_q = db.query(Membership).filter(Membership.user_id == user.id)
    if tenant_id is not None:
        membership_q = membership_q.filter(Membership.tenant_id == tenant_id)
    return {membership.role.lower() for membership in membership_q.all()}


def resolve_accessible_tenant(db: Session, user: User, tenant_id: int) -> int:
    membership = db.query(Membership.id).filter(
        Membership.user_id == user.id,
        Membership.tenant_id == tenant_id,
    ).first()
    if membership is not None:
        return tenant_id

    if RoleName.MEKANIC.value in db_role_names(user, db, user.tenant_id):
        if db.query(Tenant.id).filter(Tenant.id == tenant_id).first() is None:
            raise IntelligenceError(status_code=404, detail="Tenant not found")
        return tenant_id

    raise IntelligenceError(status_code=403, detail="Tenant access denied")
