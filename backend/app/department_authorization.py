from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    DepartmentMembership,
    DepartmentResourceGrant,
    Membership,
    ReferenceDocument,
    RoleName,
    User,
)


REFERENCE_OPERATIONS = {"read", "retrieve", "evaluate"}


def _string_values(value: object) -> set[str]:
    if not isinstance(value, list):
        return set()
    return {item for item in value if isinstance(item, str)}


@dataclass(frozen=True)
class ResourceAuthorizationDecision:
    allowed: bool
    permission: str
    reason: str
    permission_revision: str


def authorize_reference_document(
    db: Session,
    *,
    user: User | None,
    tenant_id: int,
    document: ReferenceDocument,
    operation: str,
    requested_subrole: str | None = None,
) -> ResourceAuthorizationDecision:
    if operation not in REFERENCE_OPERATIONS:
        raise ValueError(f"Unsupported reference operation: {operation}")

    if document.tenant_id != tenant_id:
        decision = ResourceAuthorizationDecision(
            False, "tenant_membership", "company_mismatch", "",
        )
        _record_decision(db, user, tenant_id, document, operation, decision)
        return decision

    membership = None
    if user is not None:
        # Read fresh role values for this decision and its audit entry.
        membership = db.query(Membership.role, Membership.subroles).filter(
            Membership.user_id == user.id,
            Membership.tenant_id == tenant_id,
        ).first()

    actor_role = membership.role if membership is not None else RoleName.USER.value
    roles = _string_values(membership.subroles) if membership is not None else set()
    department_memberships = []
    if user is not None and membership is not None:
        department_memberships = db.query(DepartmentMembership).filter(
            DepartmentMembership.tenant_id == tenant_id,
            DepartmentMembership.user_id == user.id,
            DepartmentMembership.is_active.is_(True),
        ).order_by(DepartmentMembership.department_id).all()

    department_ids = {item.department_id for item in department_memberships}
    grant_rows = (
        db.query(DepartmentResourceGrant)
        .filter(
            DepartmentResourceGrant.tenant_id == tenant_id,
            DepartmentResourceGrant.reference_id == document.id,
            DepartmentResourceGrant.department_id.in_(department_ids),
        )
        .order_by(DepartmentResourceGrant.id)
        .all()
        if department_ids
        else []
    )
    revision_payload = {
        "tenant_id": tenant_id,
        "document_id": document.id,
        "document_permission_revision": document.permission_revision,
        "user_id": user.id if user else None,
        "memberships": [
            [item.id, item.department_id, item.revision, item.is_active]
            for item in department_memberships
        ],
        "grants": [
            [
                item.id,
                item.department_id,
                item.revision,
                item.is_active,
                item.operations_json,
                item.allowed_roles_json,
            ]
            for item in grant_rows
        ],
    }
    revision = hashlib.sha256(
        json.dumps(revision_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    if document.department_id is None:
        user_role_names = {actor_role.lower()}
        if user is not None and user.tenant_id != tenant_id:
            user_role_names.update(
                role.lower()
                for (role,) in db.query(Membership.role).filter(
                    Membership.user_id == user.id,
                    Membership.tenant_id == user.tenant_id,
                ).all()
            )
        privileged = bool(user_role_names.intersection({
            RoleName.ADMIN.value,
            RoleName.MEKANIC.value,
        }))
        if (
            not privileged
            and user is not None
            and requested_subrole is not None
            and requested_subrole not in roles
        ):
            decision = ResourceAuthorizationDecision(
                False, "assigned_professional_role", "requested_role_not_assigned", revision,
            )
        else:
            decision = ResourceAuthorizationDecision(
                True,
                "existing_tenant_reference_policy",
                "legacy_unscoped_reference" if not privileged else "existing_manager_reference_privilege",
                revision,
            )
        _record_decision(db, user, tenant_id, document, operation, decision, actor_role=actor_role)
        return decision

    if membership is None:
        decision = ResourceAuthorizationDecision(
            False, "department_membership_or_grant", "tenant_membership_required", revision,
        )
    elif (
        document.subrole not in {"all", *roles}
        or (
            requested_subrole is not None
            and requested_subrole not in roles
            and requested_subrole != "all"
        )
    ):
        decision = ResourceAuthorizationDecision(
            False, "assigned_professional_role", "professional_role_not_assigned", revision,
        )
    elif document.department_id in department_ids:
        decision = ResourceAuthorizationDecision(
            True, "department_membership", "member_of_resource_department", revision,
        )
    else:
        applicable = [
            grant
            for grant in grant_rows
            if grant.is_active
            and operation in _string_values(grant.operations_json)
            and isinstance(grant.allowed_roles_json, list)
            and (
                not grant.allowed_roles_json
                or bool(roles.intersection(_string_values(grant.allowed_roles_json)))
            )
        ]
        if applicable:
            decision = ResourceAuthorizationDecision(
                True, "explicit_department_resource_grant", "active_matching_grant", revision,
            )
        else:
            has_active_grant = any(
                grant.is_active and operation in _string_values(grant.operations_json)
                for grant in grant_rows
            )
            reason = (
                "role_not_authorized_by_grant"
                if has_active_grant
                else "no_active_grant_for_department_and_operation"
            )
            decision = ResourceAuthorizationDecision(
                False, "department_membership_or_grant", reason, revision,
            )

    _record_decision(db, user, tenant_id, document, operation, decision, actor_role=actor_role)
    return decision


def _record_decision(
    db: Session,
    user: User | None,
    tenant_id: int,
    document: ReferenceDocument,
    operation: str,
    decision: ResourceAuthorizationDecision,
    *,
    actor_role: str | None = None,
) -> None:
    if user is None:
        return
    recorded = db.info.setdefault("department_authorization_decisions", set())
    key = (
        user.id,
        tenant_id,
        document.id,
        operation,
        decision.allowed,
        decision.permission_revision,
    )
    if key in recorded:
        return
    recorded.add(key)
    if actor_role is None:
        membership_role = db.query(Membership.role).filter(
            Membership.user_id == user.id,
            Membership.tenant_id == tenant_id,
        ).scalar()
        actor_role = membership_role if membership_role is not None else RoleName.USER.value
    db.add(AuditLog(
        tenant_id=tenant_id,
        actor_user_id=user.id,
        actor_role=actor_role,
        action="resource_authorization_decision",
        resource_type="reference_document",
        resource_id=str(document.id),
        outcome="success" if decision.allowed else "denied",
        details_json={
            "company_id": tenant_id,
            "operation": operation,
            "permission": decision.permission,
            "decision": "allow" if decision.allowed else "deny",
            "reason": decision.reason,
            "permission_revision": decision.permission_revision,
        },
    ))
