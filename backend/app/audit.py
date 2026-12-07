from sqlalchemy.orm import Session

from app.models import AuditLog, RoleName, Tenant, User


def create_audit_log(
    db: Session,
    *,
    actor_user: User | None,
    tenant: Tenant | None,
    action: str,
    resource_type: str,
    resource_id: str | None,
    outcome: str,
    details: dict | None = None,
    commit: bool = True,
) -> None:
    db.add(
        AuditLog(
            tenant_id=tenant.id if tenant else None,
            actor_user_id=actor_user.id if actor_user else None,
            actor_role=(
                next(
                    (membership.role for membership in actor_user.memberships if membership.tenant_id == tenant.id),
                    next(
                        (membership.role for membership in actor_user.memberships if membership.tenant_id == actor_user.tenant_id),
                        RoleName.USER.value,
                    ),
                )
                if actor_user and tenant
                else next(
                    (
                        membership.role
                        for membership in (actor_user.memberships if actor_user else [])
                        if membership.tenant_id == (actor_user.tenant_id if actor_user else None)
                    ),
                    RoleName.USER.value,
                )
            ),
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            details_json=details,
        )
    )
    if commit:
        db.commit()


