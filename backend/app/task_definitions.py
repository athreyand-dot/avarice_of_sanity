from __future__ import annotations

from datetime import date
import json
import math
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.deps import db_role_names, get_accessible_tenant_id, get_current_user
from app.department_authorization import authorize_reference_document
from app.models import (
    AuditLog,
    Membership,
    Product,
    ProfessionalResponsibility,
    ProfessionalResponsibilityVersion,
    ProfessionalRole,
    ReferenceDocument,
    RoleName,
    RubricVersion,
    TaskDefinition,
    TaskDefinitionVersion,
    TaskVersionReference,
    TaskVersionResponsibility,
    TaskVersionRole,
    TaskVersionRubric,
    TenantProfessionalRoleConfig,
    UploadedFile,
    User,
)
from app.professional_roles import get_professional_role
from app.professional_responsibilities import responsibility_response
from app.schemas import (
    TaskDefinitionCreate,
    TaskDefinitionVersionCreate,
    TaskOperationContextRequest,
    TaskSubmissionValidationRequest,
)
from app.database import get_db
from app.operation_context import assemble_task_operation_context

router = APIRouter(prefix="/api/task-definitions", tags=["task-definitions"])

ALLOWED_TASK_FILE_TYPES = {
    "text/markdown",
    "text/plain",
    "image/jpeg",
    "image/png",
}


def _is_mekanic(user: User, db: Session) -> bool:
    return RoleName.MEKANIC.value in db_role_names(user, db, user.tenant_id)


def _is_tenant_manager(user: User, db: Session, tenant_id: int) -> bool:
    roles = db_role_names(user, db, tenant_id) | db_role_names(user, db, user.tenant_id)
    return RoleName.ADMIN.value in roles or RoleName.MEKANIC.value in roles


def _require_manager(user: User, db: Session, tenant_id: int, *, global_scope: bool = False) -> None:
    if global_scope:
        if not _is_mekanic(user, db):
            raise HTTPException(status_code=403, detail="Global task templates require Mekanic access")
    elif not _is_tenant_manager(user, db, tenant_id):
        raise HTTPException(status_code=403, detail="Task definition management requires tenant Admin access")


def _audit(
    db: Session,
    *,
    user: User,
    tenant_id: int | None,
    action: str,
    resource_id: str,
    details: dict[str, Any],
) -> None:
    role_names = db_role_names(user, db, tenant_id or user.tenant_id)
    actor_role = next(
        (name for name in (RoleName.MEKANIC.value, RoleName.ADMIN.value, RoleName.USER.value) if name in role_names),
        RoleName.USER.value,
    )
    db.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=user.id,
            actor_role=actor_role,
            action=action,
            resource_type="task_definition",
            resource_id=resource_id,
            outcome="success",
            details_json=details,
        )
    )


def _definition_for_tenant(db: Session, *, definition_id: str, tenant_id: int) -> TaskDefinition:
    definition = db.query(TaskDefinition).filter(TaskDefinition.id == definition_id).first()
    if definition is None or (
        definition.scope == "tenant" and definition.tenant_id != tenant_id
    ):
        raise HTTPException(status_code=404, detail="Task definition not found")
    return definition


def _current_version(db: Session, definition_id: str) -> TaskDefinitionVersion | None:
    return db.query(TaskDefinitionVersion).filter(
        TaskDefinitionVersion.task_definition_id == definition_id,
        TaskDefinitionVersion.is_current.is_(True),
        TaskDefinitionVersion.is_published.is_(True),
    ).first()


def _reference_status(
    db: Session,
    *,
    tenant_id: int,
    reference_id: int,
    reference_version: int,
) -> tuple[bool, str]:
    document = db.query(ReferenceDocument).filter(
        ReferenceDocument.tenant_id == tenant_id,
        ReferenceDocument.id == reference_id,
    ).first()
    if document is None:
        return False, "Reference is unavailable in this tenant."
    if document.approval_status != "approved":
        return False, "Reference is not approved."
    if document.version != reference_version:
        return False, "Reference version is stale."
    return True, ""


def _version_response(db: Session, version: TaskDefinitionVersion) -> dict[str, Any]:
    definition = db.get(TaskDefinition, version.task_definition_id)
    roles = db.query(TaskVersionRole).filter(
        TaskVersionRole.task_version_id == version.id,
    ).all()
    responsibilities = db.query(TaskVersionResponsibility).filter(
        TaskVersionResponsibility.task_version_id == version.id,
    ).all()
    references = db.query(TaskVersionReference).filter(
        TaskVersionReference.task_version_id == version.id,
    ).all()
    rubrics = db.query(TaskVersionRubric).filter(
        TaskVersionRubric.task_version_id == version.id,
    ).all()
    unresolved = [
        item.id for item in responsibilities
        if definition is not None
        and definition.scope == "tenant"
        and item.responsibility_version_id is None
    ]
    return {
        "id": version.id,
        "task_definition_id": version.task_definition_id,
        "version": version.version,
        "name": version.name,
        "description": version.description,
        "input_schema": version.input_schema_json,
        "review_work_types": version.review_work_types_json,
        "prerequisites": version.prerequisites_json,
        "expected_deliverables": version.expected_deliverables_json,
        "completion_expectations": version.completion_expectations_json,
        "professional_role_ids": [item.professional_role_id for item in roles],
        "responsibilities": [
            {
                "professional_role_id": item.professional_role_id,
                "responsibility_version_id": item.responsibility_version_id,
                "template_responsibility_version_id": item.template_responsibility_version_id,
                "unresolved": definition is not None
                and definition.scope == "tenant"
                and item.responsibility_version_id is None,
            }
            for item in responsibilities
        ],
        "references": [
            {
                "reference_id": item.reference_id,
                "reference_version": item.reference_version,
                "is_required": item.is_required,
            }
            for item in references
        ],
        "rubrics": [
            {
                "professional_role_id": item.professional_role_id,
                "work_type": item.work_type,
                "selection_mode": item.selection_mode,
                "rubric_version_id": item.rubric_version_id,
            }
            for item in rubrics
        ],
        "unresolved_responsibility_association_ids": unresolved,
        "is_published": version.is_published,
        "is_current": version.is_current,
        "created_at": version.created_at,
    }


def _definition_response(
    db: Session,
    definition: TaskDefinition,
    *,
    include_drafts: bool,
) -> dict[str, Any]:
    query = db.query(TaskDefinitionVersion).filter(
        TaskDefinitionVersion.task_definition_id == definition.id,
    )
    if not include_drafts:
        query = query.filter(TaskDefinitionVersion.is_published.is_(True))
    versions = query.order_by(TaskDefinitionVersion.version.desc()).all()
    current = next((item for item in versions if item.is_current), None)
    return {
        "id": definition.id,
        "tenant_id": definition.tenant_id,
        "scope": definition.scope,
        "source_template_id": definition.source_template_id,
        "key": definition.key,
        "is_active": definition.is_active,
        "current_version": _version_response(db, current) if current else None,
        "versions": [_version_response(db, item) for item in versions],
        "created_at": definition.created_at,
        "updated_at": definition.updated_at,
    }


def _validate_version_associations(
    db: Session,
    *,
    definition: TaskDefinition,
    tenant_id: int,
    payload: TaskDefinitionVersionCreate,
) -> None:
    allowed_roles: set[str] = set()
    for role_id in payload.professional_role_ids:
        if definition.scope == "global":
            role = db.query(ProfessionalRole).filter(
                ProfessionalRole.id == role_id,
                ProfessionalRole.scope == "global",
                ProfessionalRole.is_active.is_(True),
            ).first()
            if role is None:
                raise HTTPException(status_code=422, detail=f"Global task role is unavailable: {role_id}")
        else:
            try:
                get_professional_role(db, tenant_id=tenant_id, role_id=role_id)
            except HTTPException as exc:
                raise HTTPException(status_code=422, detail=f"Task role is unavailable: {role_id}") from exc
        allowed_roles.add(role_id)

    for association in payload.responsibilities:
        role_id = association.professional_role_id
        if role_id not in allowed_roles:
            raise HTTPException(status_code=422, detail="Responsibility role is not eligible for this task")
        requested_id = (
            association.template_responsibility_version_id
            if definition.scope == "global"
            else association.responsibility_version_id
        )
        if requested_id is None:
            raise HTTPException(
                status_code=422,
                detail="Global templates require template responsibility versions; tenant tasks require resolved tenant versions.",
            )
        version = db.query(ProfessionalResponsibilityVersion).filter(
            ProfessionalResponsibilityVersion.id == requested_id,
        ).first()
        if version is None:
            raise HTTPException(status_code=404, detail="Responsibility version not found")
        responsibility = db.query(ProfessionalResponsibility).filter(
            ProfessionalResponsibility.id == version.responsibility_id,
        ).first()
        if responsibility is None or responsibility.professional_role_id != role_id:
            raise HTTPException(status_code=422, detail="Responsibility does not belong to the selected role")
        expected_tenant_id = None if definition.scope == "global" else tenant_id
        if responsibility.tenant_id != expected_tenant_id:
            raise HTTPException(status_code=422, detail="Responsibility is outside the task scope")
        if not version.is_active:
            raise HTTPException(status_code=422, detail="Archived responsibility versions cannot be associated")

    if definition.scope == "global" and payload.references:
        raise HTTPException(status_code=422, detail="Global templates cannot associate tenant reference documents")
    if definition.scope == "tenant":
        for association in payload.references:
            document = db.query(ReferenceDocument).filter(
                ReferenceDocument.tenant_id == tenant_id,
                ReferenceDocument.id == association.reference_id,
            ).first()
            if document is None:
                raise HTTPException(status_code=404, detail="Task reference not found in this tenant")
            if document.version != association.reference_version:
                raise HTTPException(status_code=409, detail="Task reference version is stale")
            if document.subrole not in {"all", *allowed_roles}:
                raise HTTPException(status_code=422, detail="Task reference is not available to an eligible role")

    for rubric in payload.rubrics:
        if definition.scope == "global":
            if rubric.selection_mode != "active":
                raise HTTPException(status_code=422, detail="Global templates must use tenant active-rubric selection")
            continue
        if rubric.selection_mode == "pinned":
            selected = db.query(RubricVersion).filter(
                RubricVersion.id == rubric.rubric_version_id,
                RubricVersion.tenant_id == tenant_id,
                RubricVersion.work_type == rubric.work_type,
                RubricVersion.subrole == rubric.professional_role_id,
                RubricVersion.evaluation_type == "general",
            ).first()
            if selected is None:
                raise HTTPException(status_code=422, detail="Pinned rubric is not compatible with this task role and modality")


def _save_version_associations(
    db: Session,
    *,
    version: TaskDefinitionVersion,
    definition: TaskDefinition,
    tenant_id: int,
    payload: TaskDefinitionVersionCreate,
) -> None:
    version.input_schema_json = [item.model_dump() for item in payload.input_schema]
    version.review_work_types_json = payload.review_work_types
    version.prerequisites_json = [item.model_dump() for item in payload.prerequisites]
    version.expected_deliverables_json = payload.expected_deliverables
    version.completion_expectations_json = payload.completion_expectations
    for role_id in payload.professional_role_ids:
        db.add(TaskVersionRole(task_version_id=version.id, professional_role_id=role_id))
    for item in payload.responsibilities:
        db.add(
            TaskVersionResponsibility(
                task_version_id=version.id,
                professional_role_id=item.professional_role_id,
                responsibility_version_id=(
                    item.responsibility_version_id if definition.scope == "tenant" else None
                ),
                template_responsibility_version_id=(
                    item.template_responsibility_version_id
                ),
            )
        )
    for item in payload.references:
        if definition.scope == "tenant":
            db.add(
                TaskVersionReference(
                    task_version_id=version.id,
                    tenant_id=tenant_id,
                    reference_id=item.reference_id,
                    reference_version=item.reference_version,
                    is_required=item.is_required,
                )
            )
    for item in payload.rubrics:
        db.add(
            TaskVersionRubric(
                task_version_id=version.id,
                professional_role_id=item.professional_role_id,
                work_type=item.work_type,
                selection_mode=item.selection_mode,
                rubric_version_id=item.rubric_version_id,
            )
        )


def _version_payload(version: TaskDefinitionVersion, db: Session) -> TaskDefinitionVersionCreate:
    return TaskDefinitionVersionCreate(
        name=version.name,
        description=version.description,
        input_schema=version.input_schema_json or [],
        review_work_types=version.review_work_types_json or ["text"],
        professional_role_ids=[
            item.professional_role_id
            for item in db.query(TaskVersionRole).filter(TaskVersionRole.task_version_id == version.id).all()
        ],
        responsibilities=[
            {
                "professional_role_id": item.professional_role_id,
                "responsibility_version_id": item.responsibility_version_id,
                "template_responsibility_version_id": item.template_responsibility_version_id,
            }
            for item in db.query(TaskVersionResponsibility).filter(
                TaskVersionResponsibility.task_version_id == version.id,
            ).all()
        ],
        prerequisites=version.prerequisites_json or [],
        references=[
            {
                "reference_id": item.reference_id,
                "reference_version": item.reference_version,
                "is_required": item.is_required,
            }
            for item in db.query(TaskVersionReference).filter(
                TaskVersionReference.task_version_id == version.id,
            ).all()
        ],
        rubrics=[
            {
                "professional_role_id": item.professional_role_id,
                "work_type": item.work_type,
                "selection_mode": item.selection_mode,
                "rubric_version_id": item.rubric_version_id,
            }
            for item in db.query(TaskVersionRubric).filter(
                TaskVersionRubric.task_version_id == version.id,
            ).all()
        ],
        expected_deliverables=version.expected_deliverables_json or [],
        completion_expectations=version.completion_expectations_json or [],
    )


def _field_map(version: TaskDefinitionVersion) -> dict[str, dict[str, Any]]:
    return {
        field["key"]: field
        for field in (version.input_schema_json or [])
        if isinstance(field, dict) and isinstance(field.get("key"), str)
    }


def _validation_item(
    *,
    kind: str,
    key: str | None,
    reason: str,
    next_action: str,
) -> dict[str, str | None]:
    return {"kind": kind, "key": key, "reason": reason, "next_action": next_action}


def validate_task_inputs(
    db: Session,
    *,
    tenant_id: int,
    user_id: int,
    version: TaskDefinitionVersion,
    role_id: str,
    work_type: str,
    values: dict[str, Any],
    primary_file_id: int | None = None,
) -> dict[str, Any]:
    errors: list[dict[str, str | None]] = []
    try:
        oversized_values = len(json.dumps(values, ensure_ascii=True)) > 20000
    except (TypeError, ValueError):
        oversized_values = True
    if oversized_values:
        errors.append(_validation_item(
            kind="input_size",
            key=None,
            reason="Task inputs exceed the supported context size.",
            next_action="Reduce the input size and submit again.",
        ))
    fields = _field_map(version)
    if role_id not in {
        item.professional_role_id
        for item in db.query(TaskVersionRole).filter(TaskVersionRole.task_version_id == version.id).all()
    }:
        errors.append(_validation_item(
            kind="role",
            key=role_id,
            reason="The selected professional role is not eligible for this task version.",
            next_action="Choose an eligible role assigned to your account.",
        ))
    if work_type not in (version.review_work_types_json or ["text"]):
        errors.append(_validation_item(
            kind="work_type",
            key=work_type,
            reason="This review modality is not enabled for the task.",
            next_action="Choose a supported review modality.",
        ))
    for key in values:
        if key not in fields:
            errors.append(_validation_item(
                kind="field",
                key=key,
                reason="This input is not defined by the selected task version.",
                next_action="Remove the unsupported input and reload the task form.",
            ))
    normalized = dict(values)
    valid_fields: set[str] = set()
    for key, field in fields.items():
        value = values.get(key)
        missing = value is None or value == "" or value == []
        if missing:
            if field.get("required"):
                errors.append(_validation_item(
                    kind="missing_field",
                    key=key,
                    reason=f"{field.get('label', key)} is required.",
                    next_action=f"Provide {field.get('label', key)}.",
                ))
            continue
        field_type = field.get("type")
        valid = True
        reason = "The value does not match the configured field type."
        if field_type in {"short_text", "long_text"}:
            valid = isinstance(value, str)
            if valid:
                valid = len(value) >= int(field.get("min_length") or 0)
                valid = valid and len(value) <= int(field.get("max_length") or (500 if field_type == "short_text" else 5000))
                reason = "Text does not satisfy the configured length limits."
        elif field_type == "number":
            valid = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))
            if valid:
                valid = field.get("minimum") is None or value >= field["minimum"]
                valid = valid and (field.get("maximum") is None or value <= field["maximum"])
                reason = "Number is outside the configured bounds."
        elif field_type == "boolean":
            valid = isinstance(value, bool)
        elif field_type == "date":
            try:
                date.fromisoformat(value) if isinstance(value, str) else (_ for _ in ()).throw(ValueError())
            except ValueError:
                valid = False
        elif field_type in {"single_select", "multi_select"}:
            allowed = {option["value"] for option in field.get("options", [])}
            valid = value in allowed if field_type == "single_select" and isinstance(value, str) else (
                isinstance(value, list) and all(isinstance(item, str) and item in allowed for item in value)
                if field_type == "multi_select"
                else False
            )
        elif field_type == "brand":
            valid = isinstance(value, str) and bool(value.strip()) and db.query(Product.id).filter(
                Product.tenant_id == tenant_id,
                Product.brand.ilike(value.strip()),
            ).first() is not None
            reason = "Choose a brand represented by a product in this tenant."
        elif field_type == "product":
            try:
                product_id = int(value)
            except (TypeError, ValueError):
                valid = False
            else:
                product = db.query(Product).filter(
                    Product.id == product_id,
                    Product.tenant_id == tenant_id,
                ).first()
                valid = product is not None
                if product is not None:
                    normalized[key] = product.id
                    valid_fields.add(key)
                    for brand_key, brand_field in fields.items():
                        if brand_field.get("type") == "brand" and normalized.get(brand_key):
                            if str(normalized[brand_key]).casefold() != product.brand.casefold():
                                errors.append(_validation_item(
                                    kind="entity",
                                    key=brand_key,
                                    reason="Selected brand does not match the selected product.",
                                    next_action="Choose a product belonging to the selected brand.",
                                ))
                reason = "Choose a product that belongs to this tenant."
        elif field_type == "file":
            file_ids = value if field.get("multiple") and isinstance(value, list) else [value]
            if not field.get("multiple") and isinstance(value, list):
                valid = False
            else:
                valid = bool(file_ids) and all(
                    isinstance(item, int)
                    and db.query(UploadedFile.id).filter(
                        UploadedFile.id == item,
                        UploadedFile.tenant_id == tenant_id,
                        UploadedFile.user_id == user_id,
                        UploadedFile.is_valid.is_(True),
                        UploadedFile.content_type.in_(ALLOWED_TASK_FILE_TYPES),
                    ).first() is not None
                    for item in file_ids
                )
            reason = "Attach a valid, authorized Markdown, JPEG, or PNG upload."
        if valid:
            valid_fields.add(key)
        else:
            errors.append(_validation_item(
                kind="field",
                key=key,
                reason=reason,
                next_action=f"Correct {field.get('label', key)}.",
            ))

    if primary_file_id is not None and work_type == "image":
        file_valid = db.query(UploadedFile.id).filter(
            UploadedFile.id == primary_file_id,
            UploadedFile.tenant_id == tenant_id,
            UploadedFile.user_id == user_id,
            UploadedFile.is_valid.is_(True),
            UploadedFile.content_type.in_({"image/jpeg", "image/png"}),
        ).first() is not None
        if not file_valid:
            errors.append(_validation_item(
                kind="artifact",
                key="submission_file",
                reason="The primary image is not a valid authorized JPEG or PNG upload.",
                next_action="Upload a valid JPEG or PNG image owned by this account.",
            ))
    elif primary_file_id is None and work_type == "image":
        errors.append(_validation_item(
            kind="missing_field",
            key="submission_file",
            reason="Image review requires a JPEG or PNG primary upload.",
            next_action="Upload the image to review.",
        ))

    for prerequisite in version.prerequisites_json or []:
        if not isinstance(prerequisite, dict):
            continue
        kind = prerequisite.get("kind")
        key = prerequisite.get("field_key")
        value = normalized.get(key) if isinstance(key, str) else None
        field_definition = fields.get(key, {}) if isinstance(key, str) else {}
        if (
            field_definition.get("required")
            and (
                kind == "required_field"
                or (
                    kind == "supporting_artifact"
                    and field_definition.get("type") == "file"
                )
            )
        ):
            continue
        satisfied = True
        if kind == "required_field":
            satisfied = key in valid_fields and value not in (None, "", [])
        elif kind == "allowed_values":
            satisfied = value in prerequisite.get("allowed_values", [])
        elif kind == "entity_association":
            satisfied = key in valid_fields
        elif kind == "supporting_artifact":
            satisfied = key in valid_fields and bool(value)
        elif kind == "reference_available":
            associated = db.query(TaskVersionReference).filter(
                TaskVersionReference.task_version_id == version.id,
                TaskVersionReference.reference_id == prerequisite.get("reference_id"),
            ).first()
            satisfied = False
            if associated is not None:
                satisfied, _ = _reference_status(
                    db,
                    tenant_id=tenant_id,
                    reference_id=associated.reference_id,
                    reference_version=associated.reference_version,
                )
        if not satisfied:
            errors.append(_validation_item(
                kind="prerequisite",
                key=str(key) if key else str(prerequisite.get("reference_id", "")),
                reason=prerequisite.get("reason") or "A required task prerequisite is not satisfied.",
                next_action=prerequisite.get("next_action") or "Complete the prerequisite and try again.",
            ))

    for association in db.query(TaskVersionReference).filter(
        TaskVersionReference.task_version_id == version.id,
        TaskVersionReference.is_required.is_(True),
    ).all():
        available, reason = _reference_status(
            db,
            tenant_id=tenant_id,
            reference_id=association.reference_id,
            reference_version=association.reference_version,
        )
        if not available:
            errors.append(_validation_item(
                kind="reference",
                key=str(association.reference_id),
                reason=reason,
                next_action="Ask an authorized Admin to restore or update the task reference association.",
            ))
    return {
        "valid": not errors,
        "submission_ready": not errors,
        "blocking_errors": [
            item for item in errors
            if item["kind"] not in {"missing_field", "prerequisite", "reference"}
        ],
        "errors": errors,
        "normalized_values": normalized,
    }


def merge_task_responsibilities(
    db: Session,
    *,
    tenant_id: int,
    task_version_id: int,
    role_id: str,
    responsibility_snapshot: dict[str, Any],
    structured_responsibilities: list[dict[str, Any]],
    requesting_user_id: int | None = None,
) -> None:
    requesting_user = db.get(User, requesting_user_id) if requesting_user_id is not None else None
    associations = db.query(TaskVersionResponsibility).filter(
        TaskVersionResponsibility.task_version_id == task_version_id,
        TaskVersionResponsibility.professional_role_id == role_id,
    ).all()
    existing = {
        (item.get("id"), item.get("version"))
        for item in responsibility_snapshot.get("responsibilities", [])
        if isinstance(item, dict)
    }
    for association in associations:
        version = db.query(ProfessionalResponsibilityVersion).filter(
            ProfessionalResponsibilityVersion.id == association.responsibility_version_id,
        ).first()
        if version is None:
            continue
        responsibility = db.query(ProfessionalResponsibility).filter(
            ProfessionalResponsibility.id == version.responsibility_id,
            ProfessionalResponsibility.tenant_id == tenant_id,
            ProfessionalResponsibility.professional_role_id == role_id,
        ).first()
        if responsibility is None:
            continue
        item = responsibility_response(db, responsibility=responsibility, version=version)
        item["is_active"] = True
        item["supporting_references"] = [
            reference
            for reference in item.get("supporting_references", [])
            if (
                (document := db.query(ReferenceDocument).filter(
                    ReferenceDocument.tenant_id == tenant_id,
                    ReferenceDocument.id == reference.get("reference_id"),
                ).first())
                is not None
                and authorize_reference_document(
                    db,
                    user=requesting_user,
                    tenant_id=tenant_id,
                    document=document,
                    operation="evaluate",
                    requested_subrole=role_id,
                ).allowed
            )
        ]
        key = (item["id"], item["version"])
        if key in existing:
            continue
        responsibility_snapshot.setdefault("responsibilities", []).append(item)
        if item.get("classification") != "legacy_guidance":
            structured_responsibilities.append(item)
        existing.add(key)


@router.get("")
def list_task_definitions(
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    membership = db.query(Membership).filter(
        Membership.user_id == user.id,
        Membership.tenant_id == tenant_id,
    ).first()
    assigned = set(membership.subroles or []) if membership is not None and isinstance(membership.subroles, list) else set()
    manager = _is_tenant_manager(user, db, tenant_id)
    query = db.query(TaskDefinition).filter(
        TaskDefinition.is_active.is_(True),
        or_(
            (TaskDefinition.scope == "tenant") & (TaskDefinition.tenant_id == tenant_id),
            TaskDefinition.scope == "global",
        ),
    ).order_by(TaskDefinition.key.asc())
    results = []
    for definition in query.all():
        version = _current_version(db, definition.id)
        if version is None:
            continue
        eligible = {
            item.professional_role_id
            for item in db.query(TaskVersionRole).filter(TaskVersionRole.task_version_id == version.id).all()
        }
        if definition.scope == "global" and not manager:
            continue
        if not manager and not (assigned & eligible):
            continue
        results.append(_definition_response(db, definition, include_drafts=manager))
    return results


@router.get("/options")
def task_configuration_options(
    scope: str = "tenant",
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    if scope not in {"tenant", "global"}:
        raise HTTPException(status_code=422, detail="Invalid task configuration scope")
    _require_manager(user, db, tenant_id, global_scope=scope == "global")
    roles_query = db.query(ProfessionalRole).filter(
        ProfessionalRole.is_active.is_(True),
        ProfessionalRole.scope == ("global" if scope == "global" else "tenant"),
    )
    if scope == "tenant":
        roles_query = db.query(ProfessionalRole).filter(
            ProfessionalRole.is_active.is_(True),
            or_(
                (ProfessionalRole.scope == "tenant") & (ProfessionalRole.tenant_id == tenant_id),
                ProfessionalRole.scope == "global",
            ),
        )
    roles = []
    for role in roles_query.order_by(ProfessionalRole.name.asc()).all():
        config = db.get(TenantProfessionalRoleConfig, (tenant_id, role.id)) if role.scope == "global" else None
        if config is not None and not config.is_enabled:
            continue
        if scope == "global" and role.scope != "global":
            continue
        roles.append({"id": role.id, "name": role.name, "scope": role.scope})

    owner_tenant_id = None if scope == "global" else tenant_id
    responsibility_rows = db.query(
        ProfessionalResponsibility,
        ProfessionalResponsibilityVersion,
    ).join(
        ProfessionalResponsibilityVersion,
        ProfessionalResponsibilityVersion.responsibility_id == ProfessionalResponsibility.id,
    ).filter(
        ProfessionalResponsibility.tenant_id == owner_tenant_id,
        ProfessionalResponsibilityVersion.is_current.is_(True),
        ProfessionalResponsibilityVersion.is_active.is_(True),
    ).order_by(
        ProfessionalResponsibility.professional_role_id.asc(),
        ProfessionalResponsibilityVersion.title.asc(),
    ).all()
    responsibilities = [
        {
            "professional_role_id": responsibility.professional_role_id,
            "responsibility_version_id": version.id,
            "responsibility_id": responsibility.id,
            "title": version.title,
            "version": version.version,
            "requirement_level": version.requirement_level,
        }
        for responsibility, version in responsibility_rows
        if responsibility.professional_role_id in {role["id"] for role in roles}
    ]
    references = []
    products = []
    brands = []
    rubrics = []
    if scope == "tenant":
        references = [
            {
                "id": item.id,
                "title": item.title,
                "version": item.version,
                "subrole": item.subrole,
                "brand": item.brand,
                "task_type": item.task_type,
                "category": item.category,
            }
            for item in db.query(ReferenceDocument).filter(
                ReferenceDocument.tenant_id == tenant_id,
                ReferenceDocument.approval_status == "approved",
            ).order_by(ReferenceDocument.title.asc()).all()
        ]
        products = [
            {"id": item.id, "name": item.name, "brand": item.brand}
            for item in db.query(Product).filter(
                Product.tenant_id == tenant_id,
            ).order_by(Product.brand.asc(), Product.name.asc()).all()
        ]
        brands = sorted({item["brand"] for item in products}, key=str.casefold)
        rubrics = [
            {
                "id": item.id,
                "version": item.version,
                "work_type": item.work_type,
                "professional_role_id": item.subrole,
                "evaluation_type": item.evaluation_type,
            }
            for item in db.query(RubricVersion).filter(
                RubricVersion.tenant_id == tenant_id,
                RubricVersion.evaluation_type == "general",
            ).order_by(RubricVersion.created_at.desc()).all()
        ]
    return {
        "scope": scope,
        "roles": roles,
        "responsibilities": responsibilities,
        "references": references,
        "products": products,
        "brands": brands,
        "rubrics": rubrics,
    }


@router.post("")
def create_task_definition(
    payload: TaskDefinitionCreate,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _require_manager(user, db, tenant_id, global_scope=payload.scope == "global")
    owner_tenant = None if payload.scope == "global" else tenant_id
    existing = db.query(TaskDefinition).filter(
        TaskDefinition.scope == payload.scope,
        TaskDefinition.tenant_id == owner_tenant,
        TaskDefinition.key == payload.key,
    ).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Task definition key already exists in this scope")
    definition = TaskDefinition(
        id=str(uuid.uuid4()),
        tenant_id=owner_tenant,
        scope=payload.scope,
        key=payload.key,
        is_active=True,
        created_by_user_id=user.id,
    )
    db.add(definition)
    _audit(
        db,
        user=user,
        tenant_id=owner_tenant,
        action="task_definition_created",
        resource_id=definition.id,
        details={"scope": payload.scope, "key": payload.key},
    )
    db.commit()
    db.refresh(definition)
    return _definition_response(db, definition, include_drafts=True)


@router.post("/{definition_id}/versions")
def create_task_version(
    definition_id: str,
    payload: TaskDefinitionVersionCreate,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    definition = _definition_for_tenant(db, definition_id=definition_id, tenant_id=tenant_id)
    _require_manager(user, db, tenant_id, global_scope=definition.scope == "global")
    if not definition.is_active:
        raise HTTPException(status_code=409, detail="Archived task definitions cannot be edited")
    _validate_version_associations(db, definition=definition, tenant_id=tenant_id, payload=payload)
    next_version = (db.query(TaskDefinitionVersion.version).filter(
        TaskDefinitionVersion.task_definition_id == definition.id,
    ).order_by(TaskDefinitionVersion.version.desc()).first() or (0,))[0] + 1
    version = TaskDefinitionVersion(
        task_definition_id=definition.id,
        version=next_version,
        name=payload.name,
        description=payload.description,
        created_by_user_id=user.id,
    )
    db.add(version)
    db.flush()
    _save_version_associations(
        db,
        version=version,
        definition=definition,
        tenant_id=tenant_id,
        payload=payload,
    )
    _audit(
        db,
        user=user,
        tenant_id=definition.tenant_id,
        action="task_definition_version_created",
        resource_id=definition.id,
        details={"version": version.version, "name": version.name},
    )
    db.commit()
    db.refresh(version)
    return _version_response(db, version)


@router.put("/{definition_id}/versions/{version_id}")
def update_task_draft(
    definition_id: str,
    version_id: int,
    payload: TaskDefinitionVersionCreate,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    definition = _definition_for_tenant(db, definition_id=definition_id, tenant_id=tenant_id)
    _require_manager(user, db, tenant_id, global_scope=definition.scope == "global")
    version = db.query(TaskDefinitionVersion).filter(
        TaskDefinitionVersion.id == version_id,
        TaskDefinitionVersion.task_definition_id == definition.id,
    ).first()
    if version is None:
        raise HTTPException(status_code=404, detail="Task version not found")
    if version.is_published:
        raise HTTPException(status_code=409, detail="Published task versions are immutable")
    _validate_version_associations(db, definition=definition, tenant_id=tenant_id, payload=payload)
    for model in (TaskVersionRole, TaskVersionResponsibility, TaskVersionReference, TaskVersionRubric):
        db.query(model).filter(model.task_version_id == version.id).delete(synchronize_session=False)
    version.name = payload.name
    version.description = payload.description
    _save_version_associations(
        db,
        version=version,
        definition=definition,
        tenant_id=tenant_id,
        payload=payload,
    )
    _audit(
        db,
        user=user,
        tenant_id=definition.tenant_id,
        action="task_definition_draft_updated",
        resource_id=definition.id,
        details={"version": version.version},
    )
    db.commit()
    db.refresh(version)
    return _version_response(db, version)


@router.post("/{definition_id}/versions/{version_id}/publish")
def publish_task_version(
    definition_id: str,
    version_id: int,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    definition = _definition_for_tenant(db, definition_id=definition_id, tenant_id=tenant_id)
    _require_manager(user, db, tenant_id, global_scope=definition.scope == "global")
    version = db.query(TaskDefinitionVersion).filter(
        TaskDefinitionVersion.id == version_id,
        TaskDefinitionVersion.task_definition_id == definition.id,
    ).first()
    if version is None:
        raise HTTPException(status_code=404, detail="Task version not found")
    if version.is_published:
        raise HTTPException(status_code=409, detail="Task version is already published")
    role_ids = {
        item.professional_role_id
        for item in db.query(TaskVersionRole).filter(TaskVersionRole.task_version_id == version.id).all()
    }
    if not role_ids:
        raise HTTPException(status_code=422, detail="At least one professional role is required")
    field_keys = set(_field_map(version))
    for prerequisite in version.prerequisites_json or []:
        key = prerequisite.get("field_key") if isinstance(prerequisite, dict) else None
        if key and key not in field_keys:
            raise HTTPException(status_code=422, detail=f"Prerequisite refers to an unknown field: {key}")
        if isinstance(prerequisite, dict) and prerequisite.get("kind") == "entity_association":
            if _field_map(version).get(key, {}).get("type") not in {"brand", "product"}:
                raise HTTPException(status_code=422, detail="Entity prerequisite must use a brand or product field")
        if isinstance(prerequisite, dict) and prerequisite.get("kind") == "supporting_artifact":
            if _field_map(version).get(key, {}).get("type") != "file":
                raise HTTPException(status_code=422, detail="Supporting artifact prerequisite must use a file field")
        if isinstance(prerequisite, dict) and prerequisite.get("kind") == "reference_available":
            if not db.query(TaskVersionReference).filter(
                TaskVersionReference.task_version_id == version.id,
                TaskVersionReference.reference_id == prerequisite.get("reference_id"),
            ).first():
                raise HTTPException(status_code=422, detail="Reference prerequisite must be associated with the task version")
    unresolved = db.query(TaskVersionResponsibility).filter(
        TaskVersionResponsibility.task_version_id == version.id,
        TaskVersionResponsibility.responsibility_version_id.is_(None),
    ).first()
    if definition.scope == "tenant" and unresolved is not None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "unresolved_responsibility_association",
                "association_id": unresolved.id,
                "message": "Resolve the global responsibility template to a tenant-owned version before publication.",
            },
        )
    references = db.query(TaskVersionReference).filter(
        TaskVersionReference.task_version_id == version.id,
    ).all()
    for association in references:
        if definition.scope == "global":
            raise HTTPException(status_code=422, detail="Global templates cannot have tenant references")
        available, reason = _reference_status(
            db,
            tenant_id=tenant_id,
            reference_id=association.reference_id,
            reference_version=association.reference_version,
        )
        if not available:
            raise HTTPException(status_code=409, detail=f"Task reference {association.reference_id}: {reason}")
    db.query(TaskDefinitionVersion).filter(
        TaskDefinitionVersion.task_definition_id == definition.id,
        TaskDefinitionVersion.id != version.id,
        TaskDefinitionVersion.is_current.is_(True),
    ).update({TaskDefinitionVersion.is_current: False}, synchronize_session=False)
    version.is_published = True
    version.is_current = True
    _audit(
        db,
        user=user,
        tenant_id=definition.tenant_id,
        action="task_definition_version_published",
        resource_id=definition.id,
        details={"version": version.version},
    )
    db.commit()
    db.refresh(version)
    return _version_response(db, version)


@router.post("/{definition_id}/instantiate")
def instantiate_global_template(
    definition_id: str,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    _require_manager(user, db, tenant_id)
    template = db.query(TaskDefinition).filter(
        TaskDefinition.id == definition_id,
        TaskDefinition.scope == "global",
        TaskDefinition.is_active.is_(True),
    ).first()
    source_version = _current_version(db, definition_id)
    if template is None or source_version is None:
        raise HTTPException(status_code=404, detail="Active global task template not found")
    tenant_definition = TaskDefinition(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        scope="tenant",
        source_template_id=template.id,
        key=f"{template.key}-{uuid.uuid4().hex[:8]}",
        is_active=True,
        created_by_user_id=user.id,
    )
    db.add(tenant_definition)
    db.flush()
    source_payload = _version_payload(source_version, db)
    tenant_roles: list[str] = []
    for role_id in source_payload.professional_role_ids:
        try:
            get_professional_role(db, tenant_id=tenant_id, role_id=role_id)
        except HTTPException:
            continue
        tenant_roles.append(role_id)
    if not tenant_roles:
        db.rollback()
        raise HTTPException(status_code=409, detail="No template roles are enabled for this tenant")
    responsibilities: list[dict[str, Any]] = []
    unresolved_ids: list[int] = []
    for association in source_payload.responsibilities:
        template_version_id = association.template_responsibility_version_id or association.responsibility_version_id
        if template_version_id is None or association.professional_role_id not in tenant_roles:
            continue
        template_version = db.query(ProfessionalResponsibilityVersion).filter(
            ProfessionalResponsibilityVersion.id == template_version_id,
        ).first()
        template_responsibility = db.query(ProfessionalResponsibility).filter(
            ProfessionalResponsibility.id == template_version.responsibility_id,
        ).first() if template_version else None
        local_responsibility = db.query(ProfessionalResponsibility).filter(
            ProfessionalResponsibility.tenant_id == tenant_id,
            ProfessionalResponsibility.professional_role_id == association.professional_role_id,
            ProfessionalResponsibility.source_template_responsibility_id == (
                template_responsibility.id if template_responsibility else None
            ),
        ).first() if template_responsibility else None
        local_version = db.query(ProfessionalResponsibilityVersion).filter(
            ProfessionalResponsibilityVersion.responsibility_id == local_responsibility.id,
            ProfessionalResponsibilityVersion.is_current.is_(True),
            ProfessionalResponsibilityVersion.is_active.is_(True),
        ).first() if local_responsibility else None
        if local_version is None:
            unresolved_ids.append(int(template_version_id))
            responsibilities.append({
                "professional_role_id": association.professional_role_id,
                "template_responsibility_version_id": int(template_version_id),
            })
        else:
            responsibilities.append({
                "professional_role_id": association.professional_role_id,
                "responsibility_version_id": local_version.id,
                "template_responsibility_version_id": int(template_version_id),
            })
    rubrics = [
        item for item in source_payload.rubrics
        if item.professional_role_id in tenant_roles
    ]
    payload = source_payload.model_copy(update={
        "professional_role_ids": tenant_roles,
        "responsibilities": responsibilities,
        "references": [],
        "rubrics": [
            item.model_copy(update={"selection_mode": "active", "rubric_version_id": None})
            for item in rubrics
        ],
    })
    draft = TaskDefinitionVersion(
        task_definition_id=tenant_definition.id,
        version=1,
        name=payload.name,
        description=payload.description,
        created_by_user_id=user.id,
    )
    db.add(draft)
    db.flush()
    _save_version_associations(
        db,
        version=draft,
        definition=tenant_definition,
        tenant_id=tenant_id,
        payload=payload,
    )
    _audit(
        db,
        user=user,
        tenant_id=tenant_id,
        action="global_task_template_instantiated",
        resource_id=tenant_definition.id,
        details={
            "source_template_id": template.id,
            "source_version": source_version.version,
            "unresolved_responsibility_template_versions": unresolved_ids,
        },
    )
    db.commit()
    db.refresh(tenant_definition)
    return {
        **_definition_response(db, tenant_definition, include_drafts=True),
        "unresolved_responsibility_template_versions": unresolved_ids,
    }


@router.post("/{definition_id}/archive")
def archive_task_definition(
    definition_id: str,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    definition = _definition_for_tenant(db, definition_id=definition_id, tenant_id=tenant_id)
    _require_manager(user, db, tenant_id, global_scope=definition.scope == "global")
    if not definition.is_active:
        return _definition_response(db, definition, include_drafts=True)
    definition.is_active = False
    _audit(
        db,
        user=user,
        tenant_id=definition.tenant_id,
        action="task_definition_archived",
        resource_id=definition.id,
        details={"key": definition.key},
    )
    db.commit()
    db.refresh(definition)
    return _definition_response(db, definition, include_drafts=True)


@router.post("/{definition_id}/validate")
def validate_task_submission(
    definition_id: str,
    payload: TaskSubmissionValidationRequest,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    definition = _definition_for_tenant(db, definition_id=definition_id, tenant_id=tenant_id)
    version = (
        db.query(TaskDefinitionVersion).filter(
            TaskDefinitionVersion.id == payload.task_version_id,
            TaskDefinitionVersion.task_definition_id == definition.id,
            TaskDefinitionVersion.is_published.is_(True),
        ).first()
        if payload.task_version_id is not None
        else _current_version(db, definition.id)
    )
    if not definition.is_active or version is None:
        raise HTTPException(status_code=409, detail="Task definition is archived or has no published version")
    membership = db.query(Membership).filter(
        Membership.user_id == user.id,
        Membership.tenant_id == tenant_id,
    ).first()
    if membership is None:
        raise HTTPException(status_code=403, detail="Tenant membership is required")
    if payload.professional_role_id not in (membership.subroles or []):
        raise HTTPException(status_code=403, detail="The selected performing role is not assigned to this user")
    return validate_task_inputs(
        db,
        tenant_id=tenant_id,
        user_id=user.id,
        version=version,
        role_id=payload.professional_role_id,
        work_type=payload.work_type,
        values=payload.input_values,
        primary_file_id=payload.primary_file_id,
    )


@router.post("/{definition_id}/context")
def get_task_operation_context(
    definition_id: str,
    payload: TaskOperationContextRequest,
    user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_accessible_tenant_id),
    db: Session = Depends(get_db),
):
    membership = db.query(Membership).filter(
        Membership.user_id == user.id,
        Membership.tenant_id == tenant_id,
    ).first()
    if membership is None:
        raise HTTPException(status_code=403, detail="Tenant membership is required")

    definition = _definition_for_tenant(
        db, definition_id=definition_id, tenant_id=tenant_id,
    )
    if not definition.is_active:
        raise HTTPException(status_code=409, detail="Task definition is archived")
    version = (
        db.query(TaskDefinitionVersion).filter(
            TaskDefinitionVersion.id == payload.task_version_id,
            TaskDefinitionVersion.task_definition_id == definition.id,
            TaskDefinitionVersion.is_published.is_(True),
        ).first()
        if payload.task_version_id is not None
        else _current_version(db, definition.id)
    )
    if version is None:
        raise HTTPException(status_code=409, detail="Task definition has no matching published version")

    eligible_role = db.query(TaskVersionRole).filter(
        TaskVersionRole.task_version_id == version.id,
        TaskVersionRole.professional_role_id == payload.professional_role_id,
    ).first()
    if (
        eligible_role is None
        or payload.professional_role_id not in (membership.subroles or [])
    ):
        raise HTTPException(
            status_code=403,
            detail="The selected performing role is not assigned to this user and task",
        )
    get_professional_role(
        db, tenant_id=tenant_id, role_id=payload.professional_role_id,
    )

    result = assemble_task_operation_context(
        db,
        tenant_id=tenant_id,
        user=user,
        membership=membership,
        definition=definition,
        version=version,
        role_id=payload.professional_role_id,
        operation=payload.operation,
    )
    _audit(
        db,
        user=user,
        tenant_id=tenant_id,
        action="task_operation_context_assembled",
        resource_id=definition.id,
        details={
            "task_version_id": version.id,
            "operation": payload.operation,
            "professional_role_id": payload.professional_role_id,
            "readiness": result["readiness"],
            "context_fingerprint": result["context_fingerprint"],
            "evidence_count": len(result["evidence"]),
            "handoff_count": len(result["departmental_changes"]),
        },
    )
    db.commit()
    return result
