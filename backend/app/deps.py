from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import RoleName, User
from app.access import authenticate_access_session, db_role_names, resolve_accessible_tenant
from app.intelligence_contracts import IntelligenceError

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    token = credentials.credentials

    try:
        user, session = authenticate_access_session(db, token)
    except IntelligenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    request.state.current_user_id = user.id
    request.state.auth_session_jti = session.jti
    return user


def get_current_user_with_roles(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> tuple[User, set[str]]:
    return user, db_role_names(user, db, user.tenant_id)


def get_accessible_tenant_id(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> int:
    requested_tenant_id = request.headers.get("X-Tenant-ID")
    if requested_tenant_id is None:
        tenant_id = user.tenant_id
    else:
        try:
            tenant_id = int(requested_tenant_id)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid tenant selection") from exc

    try:
        return resolve_accessible_tenant(db, user, tenant_id)
    except IntelligenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


def require_admin(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    roles = db_role_names(user, db, user.tenant_id)
    if RoleName.ADMIN.value not in roles and RoleName.MEKANIC.value not in roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return user


def require_tenant_admin(
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
) -> User:
    tenant_roles = db_role_names(user, db, tenant_id)
    home_roles = db_role_names(user, db, user.tenant_id)
    if (
        RoleName.ADMIN.value in tenant_roles
        or RoleName.MEKANIC.value in tenant_roles
        or RoleName.MEKANIC.value in home_roles
    ):
        return user
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")


def require_mekanic(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    roles = db_role_names(user, db, user.tenant_id)
    if RoleName.MEKANIC.value not in roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Mekanic access required")
    return user
