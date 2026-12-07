from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from app.department_authorization import authorize_reference_document
from app.department_handoffs import notification_access_allowed
from app.models import (
    Department,
    DepartmentHandoff,
    HandoffNotification,
    Membership,
    ProfessionalResponsibility,
    ProfessionalResponsibilityVersion,
    ReferenceDocument,
    TaskDefinition,
    TaskDefinitionVersion,
    TaskVersionReference,
    TaskVersionResponsibility,
    User,
)


def _fingerprint(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _required_reference_ids(
    version: TaskDefinitionVersion,
    associations: list[TaskVersionReference],
) -> set[int]:
    required = {
        item.reference_id
        for item in associations
        if item.is_required
    }
    for prerequisite in version.prerequisites_json or []:
        if (
            isinstance(prerequisite, dict)
            and prerequisite.get("kind") == "reference_available"
            and isinstance(prerequisite.get("reference_id"), int)
        ):
            required.add(prerequisite["reference_id"])
    return required


def _task_responsibilities(
    db: Session,
    *,
    tenant_id: int,
    definition_scope: str,
    version_id: int,
    role_id: str,
) -> list[dict[str, Any]]:
    result = []
    associations = db.query(TaskVersionResponsibility).filter(
        TaskVersionResponsibility.task_version_id == version_id,
        TaskVersionResponsibility.professional_role_id == role_id,
    ).all()
    for association in associations:
        responsibility_version_id = association.responsibility_version_id
        if responsibility_version_id is None:
            continue
        item = db.query(ProfessionalResponsibilityVersion).filter(
            ProfessionalResponsibilityVersion.id == responsibility_version_id,
            ProfessionalResponsibilityVersion.is_active.is_(True),
            ProfessionalResponsibilityVersion.is_current.is_(True),
        ).first()
        if item is None:
            continue
        responsibility = db.get(ProfessionalResponsibility, item.responsibility_id)
        if (
            responsibility is None
            or responsibility.professional_role_id != role_id
            or (
                definition_scope == "tenant"
                and (
                    responsibility.tenant_id != tenant_id
                    or association.responsibility_version_id != item.id
                )
            )
            or (
                definition_scope == "global"
                and (
                    responsibility.tenant_id is not None
                    or association.template_responsibility_version_id != item.id
                )
            )
        ):
            continue
        result.append({
            "responsibility_id": responsibility.id,
            "version_id": item.id,
            "version": item.version,
            "title": item.title,
            "description": item.description,
            "requirement_level": item.requirement_level,
            "expected_outcomes": item.expected_outcomes or [],
        })
    return result


def assemble_task_operation_context(
    db: Session,
    *,
    tenant_id: int,
    user: User,
    membership: Membership,
    definition: TaskDefinition,
    version: TaskDefinitionVersion,
    role_id: str,
    operation: str,
) -> dict[str, Any]:
    associations = db.query(TaskVersionReference).filter(
        TaskVersionReference.task_version_id == version.id,
        TaskVersionReference.tenant_id == tenant_id,
    ).order_by(TaskVersionReference.reference_id).all()
    required_reference_ids = _required_reference_ids(version, associations)
    association_by_id = {item.reference_id: item for item in associations}
    requirements: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    authorization_decisions: list[dict[str, Any]] = []
    relevant_reference_ids = set(association_by_id)
    relevant_reference_ids.update(required_reference_ids)

    for reference_id in sorted(relevant_reference_ids):
        association = association_by_id.get(reference_id)
        required = reference_id in required_reference_ids
        document = db.query(ReferenceDocument).filter(
            ReferenceDocument.tenant_id == tenant_id,
            ReferenceDocument.id == reference_id,
        ).first()
        if document is None:
            if required:
                requirements.append({
                    "requirement_id": f"task_reference:{reference_id}",
                    "requirement_level": "mandatory",
                    "status": "unresolved",
                    "resolution_state": "missing_upstream_work",
                    "reason": "The required task reference is unavailable in this company.",
                    "next_action": "Ask an authorized task administrator to restore or replace the reference.",
                })
            continue

        decision = authorize_reference_document(
            db,
            user=user,
            tenant_id=tenant_id,
            document=document,
            operation=operation,
            requested_subrole=role_id,
        )
        authorization_decisions.append({
            "resource_type": "reference_document",
            "resource_id": reference_id,
            "operation": operation,
            "allowed": decision.allowed,
            "permission": decision.permission,
            "reason": decision.reason,
            "permission_revision": decision.permission_revision,
        })
        if not decision.allowed:
            if required:
                requirements.append({
                    "requirement_id": f"task_reference:{reference_id}",
                    "requirement_level": "mandatory",
                    "status": "authorization_required",
                    "resolution_state": "unauthorized_upstream_work",
                    "reason": "The required task reference is not authorized for this operation.",
                    "next_action": "Request access through an authorized company administrator.",
                })
            continue

        version_matches = association is not None and document.version == association.reference_version
        available = document.approval_status == "approved" and version_matches
        if available:
            evidence.append({
                "source_type": "approved_task_reference",
                "source_id": document.id,
                "source_version": document.version,
                "title": document.title,
                "approval_status": document.approval_status,
                "required": required,
                "brand": document.brand,
                "task_type": document.task_type,
                "permission_revision": decision.permission_revision,
            })
        if required:
            if available:
                requirements.append({
                    "requirement_id": f"task_reference:{reference_id}",
                    "requirement_level": "mandatory",
                    "status": "resolved",
                    "evidence_id": document.id,
                    "evidence_version": document.version,
                })
            else:
                reason = (
                    "The task reference is not approved."
                    if document.approval_status != "approved"
                    else "The task references a superseded version."
                )
                requirements.append({
                    "requirement_id": f"task_reference:{reference_id}",
                    "requirement_level": "mandatory",
                    "status": "unresolved",
                    "resolution_state": (
                        "stale_information" if document.approval_status == "approved" and association is not None
                        else "missing_upstream_work"
                    ),
                    "reason": reason,
                    "next_action": "Ask an authorized task administrator to approve the current reference and update the task version.",
                })

    notifications = db.query(HandoffNotification).filter(
        HandoffNotification.tenant_id == tenant_id,
        HandoffNotification.recipient_user_id == user.id,
        HandoffNotification.notification_status.in_(
            ("pending", "delivered", "read", "acknowledged")
        ),
    ).order_by(HandoffNotification.created_at, HandoffNotification.id).all()
    handoff_context: list[dict[str, Any]] = []
    handoff_conflicts: list[dict[str, Any]] = []
    handoff_clarifications: list[dict[str, Any]] = []
    seen_handoffs: set[str] = set()

    for notification in notifications:
        handoff = db.get(DepartmentHandoff, notification.handoff_id)
        if (
            handoff is None
            or handoff.tenant_id != tenant_id
            or handoff.id in seen_handoffs
            or handoff.originating_resource_type != "reference_document"
            or handoff.originating_resource_id not in {str(item) for item in relevant_reference_ids}
            or handoff.status not in {"active", "requires_clarification"}
            or handoff.currentness != "current"
        ):
            continue
        seen_handoffs.add(handoff.id)
        if not notification_access_allowed(
            db,
            tenant_id=tenant_id,
            recipient=user,
            notification=notification,
        ):
            continue

        try:
            reference_id = int(handoff.originating_resource_id)
        except ValueError:
            continue
        document = db.query(ReferenceDocument).filter(
            ReferenceDocument.tenant_id == tenant_id,
            ReferenceDocument.id == reference_id,
            ReferenceDocument.approval_status == "approved",
        ).first()
        if document is None:
            continue
        decision = authorize_reference_document(
            db,
            user=user,
            tenant_id=tenant_id,
            document=document,
            operation=operation,
            requested_subrole=role_id,
        )
        authorization_decisions.append({
            "resource_type": "department_handoff",
            "resource_id": handoff.id,
            "operation": operation,
            "allowed": decision.allowed,
            "permission": decision.permission,
            "reason": decision.reason,
            "permission_revision": decision.permission_revision,
        })
        if (
            not decision.allowed
            or operation not in (handoff.affected_operations_json or [])
            or handoff.verification_state not in {
                "supported", "confirmed", "conflicting"
            }
        ):
            continue

        source_department = db.query(Department).filter(
            Department.tenant_id == tenant_id,
            Department.id == handoff.source_department_id,
            Department.is_active.is_(True),
        ).first()
        destination_department = db.query(Department).filter(
            Department.tenant_id == tenant_id,
            Department.id == handoff.destination_department_id,
            Department.is_active.is_(True),
        ).first()
        if source_department is None or destination_department is None:
            continue

        expected_source_version = f"{reference_id}:v{document.version}"
        if handoff.source_version != expected_source_version:
            continue
        item = {
            "handoff_id": handoff.id,
            "event_id": handoff.event_id,
            "event_type": handoff.event_type,
            "source_department_id": source_department.id,
            "source_department_name": source_department.name,
            "destination_department_id": destination_department.id,
            "destination_department_name": destination_department.name,
            "evidence_id": document.id,
            "evidence_version": document.version,
            "evidence_title": document.title,
            "verification_state": handoff.verification_state,
            "currentness": handoff.currentness,
            "status": handoff.status,
            "permission_revision": decision.permission_revision,
            "satisfies_pinned_task_reference": (
                association_by_id.get(reference_id) is not None
                and association_by_id[reference_id].reference_version == document.version
            ),
        }
        if handoff.verification_state == "conflicting":
            handoff_conflicts.append(item)
            continue
        handoff_context.append(item)
        if handoff.clarification_required:
            missing = (handoff.clarification_json or {}).get("missing_information", [])
            handoff_clarifications.append({
                "requirement_id": f"handoff:{handoff.id}",
                "handoff_id": handoff.id,
                "evidence_id": document.id,
                "evidence_version": document.version,
                "missing_information": [
                    str(value)[:200] for value in missing
                    if isinstance(value, str) and value.strip()
                ],
                "classification": (
                    handoff.clarification_json or {}
                ).get("classification", "blocking"),
            })

    responsibilities = _task_responsibilities(
        db,
        tenant_id=tenant_id,
        definition_scope=definition.scope,
        version_id=version.id,
        role_id=role_id,
    )
    unresolved = [item for item in requirements if item["status"] != "resolved"]
    if handoff_conflicts:
        readiness = "conflicting_evidence"
    elif handoff_clarifications:
        readiness = "clarification_required"
    elif any(item["status"] == "unresolved" for item in unresolved):
        readiness = "clarification_required"
    elif unresolved:
        readiness = "partially_ready"
    else:
        readiness = "ready"

    context_payload = {
        "tenant_id": tenant_id,
        "company_name": membership.tenant.name if membership.tenant else None,
        "task": {
            "definition_id": definition.id,
            "version_id": version.id,
            "version": version.version,
            "name": version.name,
            "description": version.description,
        },
        "operation": operation,
        "professional_role_id": role_id,
        "requirements": requirements,
        "evidence": evidence,
        "departmental_changes": handoff_context,
        "handoff_conflicts": handoff_conflicts,
        "responsibilities": responsibilities,
        "constraints": {
            "prerequisites": version.prerequisites_json or [],
            "expected_deliverables": version.expected_deliverables_json or [],
            "completion_expectations": version.completion_expectations_json or [],
        },
        "authorization_decisions": authorization_decisions,
        "readiness": readiness,
        "clarification_requirements": handoff_clarifications,
    }
    context_fingerprint = _fingerprint(context_payload)
    return {
        **context_payload,
        "context_fingerprint": context_fingerprint,
        "context_revision": {
            "task_definition_version_id": version.id,
            "fingerprint": context_fingerprint,
        },
    }
