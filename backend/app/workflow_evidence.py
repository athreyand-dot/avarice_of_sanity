"""Deterministic, column-projected sources for Phase 7.1 discovery."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, exists, or_
from sqlalchemy.orm import Session, aliased

from app.models import (
    Membership, ProfessionalResponsibility, ProfessionalResponsibilityVersion,
    ProfessionalRole, Submission, SubmissionRevision, TaskDefinition, TaskDefinitionVersion,
    TaskVersionResponsibility, TaskVersionRole, TenantProfessionalRoleConfig, User,
)
from app.organizational_evidence import evidence_fingerprint

METHOD = "workflow_discovery_v1"
SOURCE_PREFIX = "workflow71_"
WORK = "submitted_work"
GROUPS = {
    "roles": "roles",
    "responsibilities": "responsibilities",
    "tasks": "tasks",
    "task_roles": "relationships",
    "task_responsibilities": "relationships",
    WORK: WORK,
}
WORK_STATES = ("submitted", "reviewed", "final")


@dataclass(frozen=True)
class WorkflowFact:
    family: str
    key: tuple[str | int, ...]
    version: str
    value: dict
    observed_at: datetime | None = None

    @property
    def source_id(self) -> str:
        return ":".join(map(str, self.key))

    @property
    def source_type(self) -> str:
        return SOURCE_PREFIX + self.family

    @property
    def authority(self) -> str:
        return "recorded_work_metadata" if self.family == WORK else "published_tenant_configuration"

    @property
    def fingerprint(self) -> str:
        return evidence_fingerprint([self.family, self.key, self.version, self.authority, self.value])

    @property
    def locator(self) -> str:
        return f"{self.family}/{self.source_id}/versions/{self.version}"


def _active_role(tenant_id: int, role_id):
    role = aliased(ProfessionalRole)
    task, version, edge = aliased(TaskDefinition), aliased(TaskDefinitionVersion), aliased(TaskVersionRole)
    published_use = exists().where(
        task.tenant_id == tenant_id, task.scope == "tenant", task.is_active.is_(True),
        version.task_definition_id == task.id, version.is_published.is_(True), version.is_current.is_(True),
        edge.task_version_id == version.id, edge.professional_role_id == role.id,
    ).correlate(role)
    adopted = exists().where(
        TenantProfessionalRoleConfig.tenant_id == tenant_id,
        TenantProfessionalRoleConfig.professional_role_id == role.id,
        TenantProfessionalRoleConfig.is_enabled.is_(True),
        or_(TenantProfessionalRoleConfig.updated_by_user_id.is_not(None), published_use),
    ).correlate(role)
    return exists().where(
        role.id == role_id,
        role.is_active.is_(True),
        or_(
            and_(role.scope == "tenant", role.tenant_id == tenant_id),
            and_(role.scope == "global", adopted),
        ),
    )


def _current_task(tenant_id: int):
    return (
        TaskDefinition.tenant_id == tenant_id,
        TaskDefinition.scope == "tenant",
        TaskDefinition.is_active.is_(True),
        TaskDefinitionVersion.is_published.is_(True),
        TaskDefinitionVersion.is_current.is_(True),
    )


def _current_responsibility(tenant_id: int):
    return (
        ProfessionalResponsibility.tenant_id == tenant_id,
        ProfessionalResponsibilityVersion.is_current.is_(True),
        ProfessionalResponsibilityVersion.is_active.is_(True),
        _active_role(tenant_id, ProfessionalResponsibility.professional_role_id),
    )


def source_query(db: Session, tenant_id: int, family: str, employees: list[int], cutoff):
    """Return the scope-filtered query and its stable key columns."""
    if family == "roles":
        role = ProfessionalRole
        return db.query(role.id, role.name, role.scope).filter(
            _active_role(tenant_id, role.id),
        ), (role.id,)

    if family == "responsibilities":
        responsibility, version = ProfessionalResponsibility, ProfessionalResponsibilityVersion
        return db.query(
            responsibility.id, responsibility.professional_role_id.label("role_id"),
            version.id.label("version_id"), version.version, version.title, version.requirement_level,
        ).join(version, version.responsibility_id == responsibility.id).filter(
            *_current_responsibility(tenant_id),
        ), (responsibility.id,)

    if family == "tasks":
        task, version = TaskDefinition, TaskDefinitionVersion
        return db.query(
            task.id, task.key, version.id.label("version_id"), version.version, version.name,
            version.prerequisites_json.label("prerequisites"), version.review_work_types_json.label("modalities"),
            version.input_schema_json.label("inputs"),
        ).join(version, version.task_definition_id == task.id).filter(
            *_current_task(tenant_id),
        ), (task.id,)

    if family == "task_roles":
        edge, task, version = TaskVersionRole, TaskDefinition, TaskDefinitionVersion
        return db.query(
            task.id, edge.professional_role_id.label("role_id"), version.id.label("version_id"),
        ).select_from(task).join(version, version.task_definition_id == task.id).join(
            edge, edge.task_version_id == version.id,
        ).filter(*_current_task(tenant_id), _active_role(tenant_id, edge.professional_role_id)), (
            task.id, edge.professional_role_id,
        )

    if family == "task_responsibilities":
        edge, task, task_version = TaskVersionResponsibility, TaskDefinition, TaskDefinitionVersion
        responsibility, version = ProfessionalResponsibility, ProfessionalResponsibilityVersion
        return db.query(
            task.id, responsibility.id.label("responsibility_id"),
            edge.professional_role_id.label("role_id"), task_version.id.label("task_version_id"),
            version.id.label("responsibility_version_id"), edge.id.label("association_id"),
        ).select_from(task).join(task_version, task_version.task_definition_id == task.id).join(
            edge, edge.task_version_id == task_version.id,
        ).join(version, edge.responsibility_version_id == version.id).join(
            responsibility, responsibility.id == version.responsibility_id,
        ).filter(
            *_current_task(tenant_id), *_current_responsibility(tenant_id),
            edge.professional_role_id == responsibility.professional_role_id,
            exists().where(
                TaskVersionRole.task_version_id == task_version.id,
                TaskVersionRole.professional_role_id == edge.professional_role_id,
            ),
        ), (task.id, responsibility.id)

    if family != WORK:
        raise ValueError("Unsupported workflow evidence family")
    work = Submission
    revision = aliased(SubmissionRevision)
    latest_revision = db.query(revision.id).filter(
        revision.submission_id == work.id, revision.status.in_(WORK_STATES),
    ).order_by(revision.revision_number.desc(), revision.id.desc()).limit(1).correlate(work).scalar_subquery()
    eligible_employee = exists().where(
        Membership.tenant_id == tenant_id, Membership.user_id == work.user_id,
        User.id == work.user_id, User.is_active.is_(True),
    )
    # Project only tenant-owned pinned task associations and roles visible in this tenant.
    task_pin = exists().where(
        TaskDefinition.id == work.task_definition_id, TaskDefinition.tenant_id == tenant_id,
        TaskDefinitionVersion.id == work.task_version_id,
        TaskDefinitionVersion.task_definition_id == TaskDefinition.id,
        TaskDefinitionVersion.is_published.is_(True),
    )
    return db.query(
        work.id, work.status, work.work_type.label("modality"), work.created_at,
        work.task_definition_id, work.task_version_id, work.performing_role_id,
        task_pin.label("task_allowed"), _active_role(tenant_id, work.performing_role_id).label("role_allowed"),
        SubmissionRevision.id.label("revision_id"),
        SubmissionRevision.revision_number, SubmissionRevision.status.label("revision_status"),
    ).outerjoin(SubmissionRevision, SubmissionRevision.id == latest_revision).filter(
        work.tenant_id == tenant_id, work.user_id.in_(employees), eligible_employee,
        work.status.in_(WORK_STATES), work.created_at > cutoff,
    ), (work.id,)


def normalize(family: str, row) -> WorkflowFact:
    if family == "roles":
        value = {"role_id": row.id, "name": row.name, "adopted_template": row.scope == "global"}
        return WorkflowFact(family, (row.id,), evidence_fingerprint(value), value)
    if family == "responsibilities":
        value = {
            "responsibility_id": row.id, "role_id": row.role_id, "version": row.version,
            "version_id": row.version_id, "title": row.title, "requirement_level": row.requirement_level,
        }
        return WorkflowFact(family, (row.id,), str(row.version_id), value)
    if family == "tasks":
        prerequisites = [
            {"kind": item["kind"], "field_key": item.get("field_key")}
            for item in (row.prerequisites or [])
            if isinstance(item, dict) and item.get("kind") in {
                "required_field", "allowed_values", "entity_association", "supporting_artifact", "reference_available",
            }
        ]
        value = {
            "task_id": row.id, "key": row.key, "name": row.name, "version": row.version,
            "version_id": row.version_id, "prerequisites": prerequisites,
            "inputs": [
                {"key": field["key"], "required": field.get("required") is True,
                 "single_file": field.get("type") == "file" and field.get("multiple") is not True}
                for field in (row.inputs or []) if isinstance(field, dict) and isinstance(field.get("key"), str)
            ],
            "modalities": [item for item in (row.modalities or []) if item in ("text", "image", "video")],
        }
        return WorkflowFact(family, (row.id,), str(row.version_id), value)
    if family == "task_roles":
        value = {"task_id": row.id, "role_id": row.role_id, "task_version_id": row.version_id}
        return WorkflowFact(family, (row.id, row.role_id), str(row.version_id), value)
    if family == "task_responsibilities":
        value = {
            "task_id": row.id, "responsibility_id": row.responsibility_id, "role_id": row.role_id,
            "task_version_id": row.task_version_id, "responsibility_version_id": row.responsibility_version_id,
            "association_id": row.association_id,
        }
        version = f"{row.task_version_id}:{row.responsibility_version_id}:{row.association_id}"
        return WorkflowFact(family, (row.id, row.responsibility_id), version, value)
    if family != WORK:
        raise ValueError("Unsupported workflow evidence family")
    value = {
        "submission_id": row.id, "status": row.status, "modality": row.modality,
        "revision_id": row.revision_id, "revision_number": row.revision_number,
        "revision_status": row.revision_status,
        "task_id": row.task_definition_id if row.task_allowed else None,
        "task_version_id": row.task_version_id if row.task_allowed else None,
        "task_pin_unavailable": bool(
            not row.task_allowed and (row.task_definition_id is not None or row.task_version_id is not None)
        ),
        "role_id": row.performing_role_id if row.role_allowed else None,
    }
    return WorkflowFact(family, (row.id,), evidence_fingerprint(value), value, row.created_at)
