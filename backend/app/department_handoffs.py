from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Iterable

from sqlalchemy.orm import Session

from app.department_authorization import authorize_reference_document
from app.models import (
    Department,
    DepartmentHandoff,
    DepartmentMembership,
    DepartmentResourceGrant,
    HandoffNotification,
    Membership,
    ReferenceDocument,
    User,
)
from sqlalchemy.exc import IntegrityError


def _fingerprint(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _event_id(
    *,
    tenant_id: int,
    resource_id: int,
    source_department_id: int,
    destination_department_id: int,
    source_version: int,
    event_type: str,
    origin_event_id: str | None = None,
) -> str:
    if origin_event_id:
        return origin_event_id[:64]
    return _fingerprint({
        "tenant_id": tenant_id,
        "resource_id": resource_id,
        "source_department_id": source_department_id,
        "destination_department_id": destination_department_id,
        "source_version": source_version,
        "event_type": event_type,
    })[:64]


def supersede_resource_handoffs(
    db: Session,
    *,
    tenant_id: int,
    reference_id: int,
    reason: str,
) -> int:
    now = datetime.now(timezone.utc)
    count = 0
    handoffs = db.query(DepartmentHandoff).filter(
        DepartmentHandoff.tenant_id == tenant_id,
        DepartmentHandoff.originating_resource_type == "reference_document",
        DepartmentHandoff.originating_resource_id == str(reference_id),
        DepartmentHandoff.status.in_(("active", "requires_clarification")),
    ).all()
    for handoff in handoffs:
        handoff.status = "revoked" if reason == "permission_revoked" else "stale"
        handoff.currentness = "unavailable" if reason == "permission_revoked" else "stale"
        handoff.verification_state = "revoked" if reason == "permission_revoked" else "stale"
        handoff.updated_at = now
        handoff.superseded_at = now
        for notification in db.query(HandoffNotification).filter(
            HandoffNotification.handoff_id == handoff.id,
            HandoffNotification.notification_status.in_(("pending", "delivered", "read")),
        ).all():
            notification.notification_status = "revoked" if reason == "permission_revoked" else "stale"
            notification.updated_at = now
            notification.delivery_revision += 1
        count += 1
    db.commit()
    return count


def generate_reference_handoff(
    db: Session,
    *,
    tenant_id: int,
    actor: User,
    reference: ReferenceDocument,
    event_type: str = "deliverable_update",
    affected_operations: Iterable[str] = ("read",),
    origin_event_id: str | None = None,
    verification_state: str = "supported",
    currentness: str = "current",
    missing_information: Iterable[str] = (),
) -> list[DepartmentHandoff]:
    if reference.tenant_id != tenant_id or reference.department_id is None:
        return []
    if reference.approval_status != "approved":
        return []
    if verification_state not in {"supported", "confirmed"}:
        return []
    if currentness != "current":
        return []

    source_department = db.query(Department).filter(
        Department.tenant_id == tenant_id,
        Department.id == reference.department_id,
        Department.is_active.is_(True),
    ).first()
    if source_department is None:
        return []

    normalized_operations = sorted(set(affected_operations).intersection({"read", "retrieve", "evaluate"}))
    if not normalized_operations:
        return []

    grants = db.query(DepartmentResourceGrant).filter(
        DepartmentResourceGrant.tenant_id == tenant_id,
        DepartmentResourceGrant.reference_id == reference.id,
        DepartmentResourceGrant.is_active.is_(True),
    ).order_by(DepartmentResourceGrant.department_id.asc()).all()
    created: list[DepartmentHandoff] = []
    now = datetime.now(timezone.utc)

    for grant in grants:
        grant_operations = set(grant.operations_json or [])
        shared_operations = sorted(grant_operations.intersection(normalized_operations))
        if not shared_operations:
            continue
        destination = db.query(Department).filter(
            Department.tenant_id == tenant_id,
            Department.id == grant.department_id,
            Department.is_active.is_(True),
        ).first()
        if destination is None:
            continue

        event_id = _event_id(
            tenant_id=tenant_id,
            resource_id=reference.id,
            source_department_id=source_department.id,
            destination_department_id=destination.id,
            source_version=reference.version,
            event_type=event_type,
            origin_event_id=origin_event_id,
        )
        existing = db.query(DepartmentHandoff).filter(
            DepartmentHandoff.tenant_id == tenant_id,
            DepartmentHandoff.event_id == event_id,
            DepartmentHandoff.destination_department_id == destination.id,
        ).first()
        if existing is not None:
            created.append(existing)
            continue

        clarification = [item for item in missing_information if str(item).strip()]
        handoff = DepartmentHandoff(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            event_id=event_id,
            event_type=event_type,
            source_department_id=source_department.id,
            destination_department_id=destination.id,
            originating_resource_type="reference_document",
            originating_resource_id=str(reference.id),
            source_version=f"{reference.id}:v{reference.version}",
            affected_operations_json=shared_operations,
            evidence_provenance_json={
                "reference_id": reference.id,
                "reference_version": reference.version,
                "approval_status": reference.approval_status,
                "source_department_id": source_department.id,
                "grant_id": grant.id,
                "grant_revision": grant.revision,
                "permission_revision": reference.permission_revision,
                "origin": "department_resource_grant",
            },
            verification_state=verification_state,
            currentness=currentness,
            action_required=bool(clarification),
            clarification_required=bool(clarification),
            clarification_json={
                "missing_information": clarification,
                "classification": "blocking" if clarification else "not_required",
            } if clarification else {},
            status="requires_clarification" if clarification else "active",
            created_by_user_id=actor.id,
        )
        try:
            with db.begin_nested():
                db.add(handoff)
                db.flush()

                recipient_ids: set[int] = set()
                memberships = db.query(DepartmentMembership).filter(
                    DepartmentMembership.tenant_id == tenant_id,
                    DepartmentMembership.department_id == destination.id,
                    DepartmentMembership.is_active.is_(True),
                ).all()
                allowed_roles = set(grant.allowed_roles_json or [])
                for membership in memberships:
                    user_membership = db.query(Membership).filter(
                        Membership.tenant_id == tenant_id,
                        Membership.user_id == membership.user_id,
                    ).first()
                    if user_membership is None:
                        continue
                    assigned_roles = set(user_membership.subroles or [])
                    if allowed_roles and not assigned_roles.intersection(allowed_roles):
                        continue
                    recipient = db.get(User, membership.user_id)
                    if recipient is None or not recipient.is_active:
                        continue
                    decision = authorize_reference_document(
                        db,
                        user=recipient,
                        tenant_id=tenant_id,
                        document=reference,
                        operation="read",
                        requested_subrole=None,
                    )
                    if decision.allowed:
                        recipient_ids.add(recipient.id)

                for recipient_id in sorted(recipient_ids):
                    notification = db.query(HandoffNotification).filter(
                        HandoffNotification.tenant_id == tenant_id,
                        HandoffNotification.event_id == event_id,
                        HandoffNotification.recipient_user_id == recipient_id,
                    ).first()
                    if notification is None:
                        db.add(HandoffNotification(
                            id=str(uuid.uuid4()),
                            tenant_id=tenant_id,
                            handoff_id=handoff.id,
                            event_id=event_id,
                            recipient_user_id=recipient_id,
                            notification_status="pending",
                        ))
                db.flush()
        except IntegrityError:
            existing = db.query(DepartmentHandoff).filter(
                DepartmentHandoff.tenant_id == tenant_id,
                DepartmentHandoff.event_id == event_id,
                DepartmentHandoff.destination_department_id == destination.id,
            ).first()
            if existing is not None:
                created.append(existing)
                continue
            raise
        created.append(handoff)

    for handoff in created:
        db.refresh(handoff)
    return created


def notification_access_allowed(
    db: Session,
    *,
    tenant_id: int,
    recipient: User,
    notification: HandoffNotification,
) -> bool:
    if notification.tenant_id != tenant_id or notification.recipient_user_id != recipient.id:
        return False
    handoff = db.get(DepartmentHandoff, notification.handoff_id)
    if handoff is None or handoff.tenant_id != tenant_id:
        return False
    if handoff.status in {"stale", "superseded", "revoked"}:
        return False
    if notification.notification_status in {"stale", "superseded", "revoked"}:
        return False
    destination_membership = db.query(DepartmentMembership).filter(
        DepartmentMembership.tenant_id == tenant_id,
        DepartmentMembership.department_id == handoff.destination_department_id,
        DepartmentMembership.user_id == recipient.id,
        DepartmentMembership.is_active.is_(True),
    ).first()
    if destination_membership is None:
        return False
    reference = db.query(ReferenceDocument).filter(
        ReferenceDocument.tenant_id == tenant_id,
        ReferenceDocument.id == int(handoff.originating_resource_id),
    ).first()
    if reference is None or reference.approval_status not in {"approved", "superseded"}:
        return False
    decision = authorize_reference_document(
        db,
        user=recipient,
        tenant_id=tenant_id,
        document=reference,
        operation="read",
        requested_subrole=None,
    )
    return decision.allowed
