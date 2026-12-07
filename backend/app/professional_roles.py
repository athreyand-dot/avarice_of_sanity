from __future__ import annotations

from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.intelligence_contracts import IntelligenceError
from app.models import ProfessionalRole, RoleName, Tenant, TenantProfessionalRoleConfig
from app.professional_responsibilities import (
    ensure_tenant_responsibility_template_copies,
    role_responsibilities,
    upsert_legacy_role_guidance,
)

BUILTIN_PROFESSIONAL_ROLES = (
    ("copywriter", "Copywriter", "copywriting"),
    ("influencer_reachout", "Influencer Reachout", "general"),
    ("media_buying", "Media Buying", "general"),
    ("creative_generation", "Creative Generation", "general"),
    ("creative_strategy", "Creative Strategy", "general"),
    ("ad_analyst", "Ad Analyst", "general"),
)
SHARED_ROLE_ID = "all"
UNASSIGNED_ROLE_ID = "unassigned"


def ensure_global_professional_roles(db: Session) -> None:
    for role_id, name, evaluator_type in BUILTIN_PROFESSIONAL_ROLES:
        if db.get(ProfessionalRole, role_id) is None:
            db.add(
                ProfessionalRole(
                    id=role_id,
                    name=name,
                    scope="global",
                    evaluator_type=evaluator_type,
                    is_active=True,
                )
            )
    db.flush()


def ensure_tenant_professional_role_configs(db: Session, tenant_id: int) -> None:
    ensure_global_professional_roles(db)
    if db.get(Tenant, tenant_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    global_roles = db.query(ProfessionalRole).filter(
        ProfessionalRole.scope == "global",
        ProfessionalRole.is_active.is_(True),
    ).all()
    for role in global_roles:
        if db.get(TenantProfessionalRoleConfig, (tenant_id, role.id)) is None:
            db.add(
                TenantProfessionalRoleConfig(
                    tenant_id=tenant_id,
                    professional_role_id=role.id,
                    responsibilities=role.responsibilities,
                    is_enabled=True,
                )
            )
    db.flush()
    ensure_tenant_responsibility_template_copies(db, tenant_id)


def resolve_professional_role(
    db: Session,
    *,
    tenant_id: int,
    role_id: str,
    require_active: bool = True,
) -> ProfessionalRole:
    role = db.get(ProfessionalRole, role_id)
    if role is None or (require_active and not role.is_active):
        raise IntelligenceError(status_code=422, detail="Unknown or archived professional role")
    if role.scope == "tenant" and role.tenant_id != tenant_id:
        raise IntelligenceError(status_code=404, detail="Professional role not found")
    if role.scope == "global":
        config = db.get(TenantProfessionalRoleConfig, (tenant_id, role.id))
        if config is not None and not config.is_enabled:
            raise IntelligenceError(status_code=422, detail="Professional role is not enabled for this tenant")
    else:
        config = None
    return role


def get_professional_role(
    db: Session, *, tenant_id: int, role_id: str, require_active: bool = True,
) -> ProfessionalRole:
    try:
        return resolve_professional_role(
            db, tenant_id=tenant_id, role_id=role_id, require_active=require_active,
        )
    except IntelligenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


def role_response(db: Session, *, tenant_id: int, role: ProfessionalRole) -> dict[str, object]:
    config = db.get(TenantProfessionalRoleConfig, (tenant_id, role.id)) if role.scope == "global" else None
    return {
        "id": role.id,
        "key": role.id,
        "name": role.name,
        "label": role.name,
        "description": role.description,
        "responsibilities": role_responsibilities(db, tenant_id=tenant_id, role=role),
        "scope": role.scope,
        "is_active": role.is_active,
        "is_enabled": config.is_enabled if config is not None else True,
        "evaluator_type": role.evaluator_type,
    }


def create_professional_role(
    db: Session,
    *,
    tenant_id: int | None,
    name: str,
    description: str,
    responsibilities: str,
    actor_id: int | None,
    scope: str = "tenant",
) -> ProfessionalRole:
    role = ProfessionalRole(
        id=str(uuid4()),
        tenant_id=tenant_id,
        name=name,
        description=description,
        responsibilities=responsibilities,
        scope=scope,
        evaluator_type="general",
        is_active=True,
        created_by_user_id=actor_id,
    )
    db.add(role)
    db.flush()
    if scope == "tenant" and tenant_id is not None:
        owner_tenant_id = tenant_id
    else:
        owner_tenant_id = None
    if responsibilities.strip():
        upsert_legacy_role_guidance(
            db,
            role=role,
            owner_tenant_id=owner_tenant_id,
            description=responsibilities,
            actor_id=actor_id,
        )
    return role


def actor_is_mekanic(role_names: set[str]) -> bool:
    return RoleName.MEKANIC.value in role_names
