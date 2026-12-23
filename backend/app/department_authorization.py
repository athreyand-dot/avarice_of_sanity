from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Sequence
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


@dataclass(frozen=True)
class ReferencePermissionSnapshot:
    tenant_id: int
    user_id: int | None
    document_ids: frozenset[int]
    actor_role: str
    roles: set[str]
    privileged: bool
    has_membership: bool
    department_ids: set[int]
    membership_revisions: list
    grants_by_document: dict


def load_reference_permissions(
    db: Session, tenant_id: int, users: Sequence[User], document_ids: frozenset[int],
) -> dict[int, ReferencePermissionSnapshot]:
    """Load live inputs for one authorization pass, without making or auditing decisions."""
    if not users:
        return {}
    user_ids = {user.id for user in users}
    memberships = {
        (row.user_id, row.tenant_id): row
        for row in db.query(Membership.user_id, Membership.tenant_id, Membership.role, Membership.subroles)
        .filter(Membership.user_id.in_(user_ids), Membership.tenant_id.in_({tenant_id, *(u.tenant_id for u in users)}))
    }
    departments_by_user = defaultdict(list)
    scoped_user_ids = {uid for uid in user_ids if (uid, tenant_id) in memberships}
    if document_ids and scoped_user_ids:
        for row in db.query(
            DepartmentMembership.user_id, DepartmentMembership.id, DepartmentMembership.department_id,
            DepartmentMembership.revision, DepartmentMembership.is_active,
        ).filter(
            DepartmentMembership.tenant_id == tenant_id,
            DepartmentMembership.user_id.in_(scoped_user_ids),
            DepartmentMembership.is_active.is_(True),
        ).order_by(DepartmentMembership.department_id):
            departments_by_user[row.user_id].append(row)

    all_departments = {row.department_id for rows in departments_by_user.values() for row in rows}
    grants_by_department = defaultdict(list)
    if all_departments:
        for grant in db.query(
            DepartmentResourceGrant.reference_id, DepartmentResourceGrant.id, DepartmentResourceGrant.department_id,
            DepartmentResourceGrant.revision, DepartmentResourceGrant.is_active,
            DepartmentResourceGrant.operations_json, DepartmentResourceGrant.allowed_roles_json,
        ).filter(
            DepartmentResourceGrant.tenant_id == tenant_id,
            DepartmentResourceGrant.reference_id.in_(document_ids),
            DepartmentResourceGrant.department_id.in_(all_departments),
        ).order_by(DepartmentResourceGrant.id):
            grants_by_department[grant.department_id].append(grant)

    snapshots = {}
    for user in users:
        membership = memberships.get((user.id, tenant_id))
        home = memberships.get((user.id, user.tenant_id))
        actor_role = membership.role if membership is not None else RoleName.USER.value
        role_names = {actor_role.lower()}
        if home is not None:
            role_names.add(home.role.lower())
        departments = departments_by_user[user.id]
        department_ids = {item.department_id for item in departments}
        grants_by_document = defaultdict(list)
        for grant in sorted(
            (grant for department_id in department_ids for grant in grants_by_department[department_id]),
            key=lambda grant: grant.id,
        ):
            grants_by_document[grant.reference_id].append(grant)
        snapshots[user.id] = ReferencePermissionSnapshot(
            tenant_id, user.id, document_ids, actor_role,
            _string_values(membership.subroles) if membership is not None else set(),
            bool(role_names & {RoleName.ADMIN.value, RoleName.MEKANIC.value}),
            membership is not None, department_ids,
            [[item.id, item.department_id, item.revision, item.is_active] for item in departments],
            grants_by_document,
        )
    return snapshots


def authorize_reference_document(
    db: Session,
    *,
    user: User | None,
    tenant_id: int,
    document: ReferenceDocument,
    operation: str,
    requested_subrole: str | None = None,
    snapshot: ReferencePermissionSnapshot | None = None,
) -> ResourceAuthorizationDecision:
    return authorize_reference_documents(
        db, user=user, tenant_id=tenant_id, documents=[document],
        operation=operation, requested_subrole=requested_subrole, snapshot=snapshot,
    )[0]


def authorize_reference_documents(
    db: Session,
    *,
    user: User | None,
    tenant_id: int,
    documents: Sequence[ReferenceDocument],
    operation: str,
    requested_subrole: str | None = None,
    snapshot: ReferencePermissionSnapshot | None = None,
) -> list[ResourceAuthorizationDecision]:
    """Read current access inputs once for this batch and audit each resource decision."""
    if operation not in REFERENCE_OPERATIONS:
        raise ValueError(f"Unsupported reference operation: {operation}")
    if not documents:
        return []

    document_ids = frozenset(document.id for document in documents if document.tenant_id == tenant_id)
    if user is None:
        snapshot = ReferencePermissionSnapshot(
            tenant_id, None, document_ids, RoleName.USER.value, set(), False, False, set(), [], {},
        )
    elif (
        snapshot is None or snapshot.tenant_id != tenant_id or snapshot.user_id != user.id
        or not document_ids.issubset(snapshot.document_ids)
    ):
        snapshot = load_reference_permissions(db, tenant_id, [user], document_ids)[user.id]
    decisions = []
    for document in documents:
        if document.tenant_id == tenant_id:
            decision = _reference_decision(
                document, operation, requested_subrole, snapshot,
            )
        else:
            decision = ResourceAuthorizationDecision(False, "tenant_membership", "company_mismatch", "")
        _record_decision(db, user, tenant_id, document, operation, decision, actor_role=snapshot.actor_role)
        decisions.append(decision)
    return decisions


def _reference_decision(
    document: ReferenceDocument, operation: str, requested_subrole: str | None, snapshot: ReferencePermissionSnapshot,
) -> ResourceAuthorizationDecision:
    roles = snapshot.roles
    grant_rows = snapshot.grants_by_document.get(document.id, ())
    revision_payload = {
        "tenant_id": snapshot.tenant_id,
        "document_id": document.id,
        "document_permission_revision": document.permission_revision,
        "user_id": snapshot.user_id,
        "memberships": snapshot.membership_revisions,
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
        if (
            not snapshot.privileged
            and snapshot.user_id is not None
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
                "legacy_unscoped_reference" if not snapshot.privileged else "existing_manager_reference_privilege",
                revision,
            )
        return decision

    if not snapshot.has_membership:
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
    elif document.department_id in snapshot.department_ids:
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

    return decision


def _record_decision(
    db: Session,
    user: User | None,
    tenant_id: int,
    document: ReferenceDocument,
    operation: str,
    decision: ResourceAuthorizationDecision,
    *,
    actor_role: str,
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
