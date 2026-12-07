from __future__ import annotations

from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.department_authorization import authorize_reference_document
from app.models import (
    ProfessionalResponsibility,
    ProfessionalResponsibilityReference,
    ProfessionalResponsibilityVersion,
    ProfessionalRole,
    ReferenceDocument,
    User,
    ReferenceProduct,
    Tenant,
    TenantProfessionalRoleConfig,
)
from app.schemas import ProfessionalResponsibilityInput, ResponsibilityReferenceInput
from app.subroles import SHARED_SUBROLE


def _validate_references(
    db: Session,
    *,
    role_id: str,
    tenant_id: int | None,
    references: list[ResponsibilityReferenceInput],
) -> list[ReferenceDocument]:
    if not references:
        return []
    if tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Global responsibility templates cannot reference tenant documents",
        )
    reference_ids = [item.reference_id for item in references]
    documents = db.query(ReferenceDocument).filter(
        ReferenceDocument.tenant_id == tenant_id,
        ReferenceDocument.id.in_(reference_ids),
    ).all()
    documents_by_id = {document.id: document for document in documents}
    if len(documents_by_id) != len(reference_ids):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="One or more references were not found")
    for selected in references:
        document = documents_by_id[selected.reference_id]
        if document.approval_status != "approved":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Only approved references can be associated",
            )
        if document.version != selected.version:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Reference {document.title} changed; refresh the approved references and try again",
            )
        if document.subrole not in {role_id, SHARED_SUBROLE}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="A reference must be approved for this professional role",
            )
    return [documents_by_id[reference_id] for reference_id in reference_ids]


def _add_reference_links(
    db: Session,
    *,
    version: ProfessionalResponsibilityVersion,
    tenant_id: int | None,
    documents: list[ReferenceDocument],
) -> None:
    if tenant_id is None:
        return
    for document in documents:
        db.add(
            ProfessionalResponsibilityReference(
                version_id=version.id,
                tenant_id=tenant_id,
                reference_id=document.id,
                reference_version=document.version,
            )
        )


def create_responsibility(
    db: Session,
    *,
    role: ProfessionalRole,
    owner_tenant_id: int | None,
    payload: ProfessionalResponsibilityInput,
    actor_id: int | None,
    source_template_responsibility_id: str | None = None,
) -> ProfessionalResponsibility:
    documents = _validate_references(
        db,
        role_id=role.id,
        tenant_id=owner_tenant_id,
        references=payload.supporting_references,
    )
    responsibility = ProfessionalResponsibility(
        id=str(uuid4()),
        professional_role_id=role.id,
        tenant_id=owner_tenant_id,
        source_template_responsibility_id=source_template_responsibility_id,
        created_by_user_id=actor_id,
    )
    db.add(responsibility)
    db.flush()
    version = ProfessionalResponsibilityVersion(
        responsibility_id=responsibility.id,
        version=1,
        title=payload.title,
        description=payload.description,
        classification=payload.classification,
        priority=payload.priority,
        requirement_level=payload.requirement_level,
        expected_outcomes=payload.expected_outcomes,
        applicable_conditions=payload.applicable_conditions,
        is_active=payload.is_active,
        is_current=True,
        created_by_user_id=actor_id,
    )
    db.add(version)
    db.flush()
    _add_reference_links(
        db,
        version=version,
        tenant_id=owner_tenant_id,
        documents=documents,
    )
    return responsibility


def create_responsibility_version(
    db: Session,
    *,
    responsibility: ProfessionalResponsibility,
    role: ProfessionalRole,
    payload: ProfessionalResponsibilityInput,
    actor_id: int | None,
) -> ProfessionalResponsibilityVersion:
    documents = _validate_references(
        db,
        role_id=role.id,
        tenant_id=responsibility.tenant_id,
        references=payload.supporting_references,
    )
    current = db.query(ProfessionalResponsibilityVersion).filter(
        ProfessionalResponsibilityVersion.responsibility_id == responsibility.id,
        ProfessionalResponsibilityVersion.is_current.is_(True),
    ).first()
    if current is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Responsibility has no current version",
        )
    latest_version = db.query(func.max(ProfessionalResponsibilityVersion.version)).filter(
        ProfessionalResponsibilityVersion.responsibility_id == responsibility.id,
    ).scalar() or current.version
    current.is_current = False
    version = ProfessionalResponsibilityVersion(
        responsibility_id=responsibility.id,
        version=latest_version + 1,
        title=payload.title,
        description=payload.description,
        classification=payload.classification,
        priority=payload.priority,
        requirement_level=payload.requirement_level,
        expected_outcomes=payload.expected_outcomes,
        applicable_conditions=payload.applicable_conditions,
        is_active=payload.is_active,
        is_current=True,
        created_by_user_id=actor_id,
    )
    db.add(version)
    db.flush()
    _add_reference_links(
        db,
        version=version,
        tenant_id=responsibility.tenant_id,
        documents=documents,
    )
    return version


def clone_template_responsibility(
    db: Session,
    *,
    template: ProfessionalResponsibility,
    tenant_id: int,
    actor_id: int | None = None,
) -> ProfessionalResponsibility:
    existing = db.query(ProfessionalResponsibility).filter(
        ProfessionalResponsibility.tenant_id == tenant_id,
        ProfessionalResponsibility.source_template_responsibility_id == template.id,
    ).first()
    if existing is not None:
        return existing
    source_version = db.query(ProfessionalResponsibilityVersion).filter(
        ProfessionalResponsibilityVersion.responsibility_id == template.id,
        ProfessionalResponsibilityVersion.is_current.is_(True),
    ).first()
    if source_version is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Global responsibility template has no current version",
        )
    role = db.get(ProfessionalRole, template.professional_role_id)
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Global responsibility template has no professional role",
        )
    payload = ProfessionalResponsibilityInput(
        title=source_version.title,
        description=source_version.description,
        classification=source_version.classification,
        priority=source_version.priority,
        requirement_level=source_version.requirement_level,
        expected_outcomes=source_version.expected_outcomes or [],
        applicable_conditions=source_version.applicable_conditions or [],
        is_active=source_version.is_active,
    )
    return create_responsibility(
        db,
        role=role,
        owner_tenant_id=tenant_id,
        payload=payload,
        actor_id=actor_id,
        source_template_responsibility_id=template.id,
    )


def ensure_tenant_responsibility_template_copies(
    db: Session,
    tenant_id: int,
    actor_id: int | None = None,
) -> None:
    if db.get(Tenant, tenant_id) is None:
        return
    templates = db.query(ProfessionalResponsibility).join(
        ProfessionalRole,
        ProfessionalRole.id == ProfessionalResponsibility.professional_role_id,
    ).filter(
        ProfessionalResponsibility.tenant_id.is_(None),
        ProfessionalRole.scope == "global",
        ProfessionalRole.is_active.is_(True),
    ).all()
    for template in templates:
        config = db.get(TenantProfessionalRoleConfig, (tenant_id, template.professional_role_id))
        if config is not None:
            clone_template_responsibility(
                db,
                template=template,
                tenant_id=tenant_id,
                actor_id=actor_id,
            )


def upsert_legacy_role_guidance(
    db: Session,
    *,
    role: ProfessionalRole,
    owner_tenant_id: int | None,
    description: str,
    actor_id: int | None,
) -> None:
    existing_records = db.query(ProfessionalResponsibility).filter(
        ProfessionalResponsibility.professional_role_id == role.id,
        ProfessionalResponsibility.tenant_id == owner_tenant_id,
    ).all()
    existing = None
    for record in existing_records:
        current = db.query(ProfessionalResponsibilityVersion).filter(
            ProfessionalResponsibilityVersion.responsibility_id == record.id,
            ProfessionalResponsibilityVersion.is_current.is_(True),
            ProfessionalResponsibilityVersion.classification == "legacy_guidance",
        ).first()
        if current is not None:
            existing = record
            break
    if existing is None and not description.strip():
        return
    payload = ProfessionalResponsibilityInput(
        title="Legacy role guidance",
        description=description,
        classification="legacy_guidance",
        priority=50,
        requirement_level="advisory",
        is_active=bool(description.strip()),
    )
    if existing is None:
        create_responsibility(
            db,
            role=role,
            owner_tenant_id=owner_tenant_id,
            payload=payload,
            actor_id=actor_id,
        )
    else:
        create_responsibility_version(
            db,
            responsibility=existing,
            role=role,
            payload=payload,
            actor_id=actor_id,
        )


def _version_reference_responses(
    db: Session,
    *,
    version_id: int,
) -> list[dict[str, int | str]]:
    associations = db.query(ProfessionalResponsibilityReference).filter(
        ProfessionalResponsibilityReference.version_id == version_id,
    ).all()
    references: list[dict[str, int | str]] = []
    for association in associations:
        document = db.query(ReferenceDocument).filter(
            ReferenceDocument.tenant_id == association.tenant_id,
            ReferenceDocument.id == association.reference_id,
        ).first()
        if document is not None:
            references.append({
                "reference_id": document.id,
                "title": document.title,
                "version": association.reference_version,
            })
    return references


def responsibility_response(
    db: Session,
    *,
    responsibility: ProfessionalResponsibility,
    version: ProfessionalResponsibilityVersion | None = None,
) -> dict[str, object]:
    current = version or db.query(ProfessionalResponsibilityVersion).filter(
        ProfessionalResponsibilityVersion.responsibility_id == responsibility.id,
        ProfessionalResponsibilityVersion.is_current.is_(True),
    ).first()
    if current is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Responsibility has no current version",
        )
    return {
        "id": responsibility.id,
        "professional_role_id": responsibility.professional_role_id,
        "tenant_id": responsibility.tenant_id,
        "source_template_responsibility_id": responsibility.source_template_responsibility_id,
        "version": current.version,
        "title": current.title,
        "description": current.description,
        "classification": current.classification,
        "priority": current.priority,
        "requirement_level": current.requirement_level,
        "expected_outcomes": current.expected_outcomes or [],
        "applicable_conditions": current.applicable_conditions or [],
        "supporting_references": _version_reference_responses(db, version_id=current.id),
        "is_active": current.is_active,
        "created_at": current.created_at,
    }


def list_responsibilities(
    db: Session,
    *,
    role: ProfessionalRole,
    owner_tenant_id: int | None,
    include_archived: bool,
) -> list[dict[str, object]]:
    responsibilities = db.query(ProfessionalResponsibility).filter(
        ProfessionalResponsibility.professional_role_id == role.id,
        ProfessionalResponsibility.tenant_id == owner_tenant_id,
    ).order_by(ProfessionalResponsibility.created_at.asc(), ProfessionalResponsibility.id.asc()).all()
    result: list[dict[str, object]] = []
    for responsibility in responsibilities:
        current = db.query(ProfessionalResponsibilityVersion).filter(
            ProfessionalResponsibilityVersion.responsibility_id == responsibility.id,
            ProfessionalResponsibilityVersion.is_current.is_(True),
        ).first()
        if current is None or (not include_archived and not current.is_active):
            continue
        result.append(responsibility_response(db, responsibility=responsibility, version=current))
    return result


def list_responsibility_versions(
    db: Session,
    *,
    responsibility: ProfessionalResponsibility,
) -> list[dict[str, object]]:
    versions = db.query(ProfessionalResponsibilityVersion).filter(
        ProfessionalResponsibilityVersion.responsibility_id == responsibility.id,
    ).order_by(ProfessionalResponsibilityVersion.version.desc()).all()
    return [
        {
            "version": version.version,
            "title": version.title,
            "description": version.description,
            "classification": version.classification,
            "priority": version.priority,
            "requirement_level": version.requirement_level,
            "expected_outcomes": version.expected_outcomes or [],
            "applicable_conditions": version.applicable_conditions or [],
            "supporting_references": _version_reference_responses(db, version_id=version.id),
            "is_active": version.is_active,
            "created_at": version.created_at,
        }
        for version in versions
    ]


def role_responsibilities(
    db: Session,
    *,
    tenant_id: int | None,
    role: ProfessionalRole,
) -> str:
    owner_tenant_id = (
        None if role.scope == "global" and tenant_id == 0
        else tenant_id if role.scope == "global"
        else role.tenant_id
    )
    responsibilities = list_responsibilities(
        db,
        role=role,
        owner_tenant_id=owner_tenant_id,
        include_archived=False,
    )
    if len(responsibilities) == 1 and responsibilities[0]["classification"] == "legacy_guidance":
        return str(responsibilities[0]["description"])
    rendered: list[str] = []
    for responsibility in responsibilities:
        requirement = str(responsibility["requirement_level"]).capitalize()
        lines = [
            f"{responsibility['title']} ({requirement}; priority {responsibility['priority']}; "
            f"classification {responsibility['classification']})",
            str(responsibility["description"]),
        ]
        outcomes = responsibility["expected_outcomes"]
        conditions = responsibility["applicable_conditions"]
        references = responsibility["supporting_references"]
        if outcomes:
            lines.append("Expected outcomes: " + "; ".join(outcomes))
        if conditions:
            lines.append("Applicable conditions: " + "; ".join(conditions))
        if references:
            lines.append(
                "Supporting approved references: "
                + "; ".join(f"{item['title']} v{item['version']}" for item in references)
            )
        rendered.append("\n".join(line for line in lines if line))
    return "\n\n".join(rendered)


def resolve_active_responsibilities(
    db: Session,
    *,
    tenant_id: int,
    role: ProfessionalRole,
    context: dict[str, object],
    requesting_user_id: int | None = None,
    authorization_operation: str = 'evaluate',
) -> tuple[dict[str, object], list[dict[str, object]], list[str]]:
    if role.scope == "tenant" and role.tenant_id != tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Professional role not found")
    owner_tenant_id = tenant_id
    active_versions = db.query(
        ProfessionalResponsibility,
        ProfessionalResponsibilityVersion,
    ).join(
        ProfessionalResponsibilityVersion,
        ProfessionalResponsibilityVersion.responsibility_id == ProfessionalResponsibility.id,
    ).filter(
        ProfessionalResponsibility.professional_role_id == role.id,
        ProfessionalResponsibility.tenant_id == owner_tenant_id,
        ProfessionalResponsibilityVersion.is_current.is_(True),
        ProfessionalResponsibilityVersion.is_active.is_(True),
    ).order_by(
        ProfessionalResponsibilityVersion.requirement_level.asc(),
        ProfessionalResponsibilityVersion.priority.desc(),
        ProfessionalResponsibility.created_at.asc(),
        ProfessionalResponsibility.id.asc(),
    ).all()
    versions = [item[1] for item in active_versions]
    associations = db.query(ProfessionalResponsibilityReference).filter(
        ProfessionalResponsibilityReference.tenant_id == tenant_id,
        ProfessionalResponsibilityReference.version_id.in_([version.id for version in versions]),
    ).all() if versions else []
    associations_by_version: dict[int, list[ProfessionalResponsibilityReference]] = {}
    for association in associations:
        associations_by_version.setdefault(association.version_id, []).append(association)

    context_values = {
        key: str(value).strip()
        for key, value in context.items()
        if key in {
            "brand",
            "product_id",
            "product_name",
            "task_type",
            "platform",
            "target_audience",
            "task_objective",
            "creative_brief",
        } and value is not None and str(value).strip()
    }
    product_id_value = context_values.get("product_id")
    try:
        product_id = int(product_id_value) if product_id_value else None
    except ValueError:
        product_id = None
    requesting_user = db.get(User, requesting_user_id) if requesting_user_id is not None else None
    responsibilities: list[dict[str, object]] = []
    for responsibility, version in active_versions:
        supporting_references: list[dict[str, object]] = []
        for association in sorted(
            associations_by_version.get(version.id, []),
            key=lambda item: (item.reference_id, item.reference_version),
        ):
            document = db.query(ReferenceDocument).filter(
                ReferenceDocument.tenant_id == tenant_id,
                ReferenceDocument.id == association.reference_id,
            ).first()
            status_value = "available"
            title = None
            category = None
            if document is None:
                status_value = "unavailable"
            elif not authorize_reference_document(
                db,
                user=requesting_user,
                tenant_id=tenant_id,
                document=document,
                operation=authorization_operation,
                requested_subrole=role.id,
            ).allowed:
                continue
            elif document.approval_status != "approved":
                status_value = "unapproved"
            elif document.version != association.reference_version:
                status_value = "stale"
            elif document.subrole not in {"all", role.id}:
                status_value = "context_mismatch"
            elif document.brand not in {None, "", "*"} and (
                not context_values.get("brand")
                or document.brand.casefold() != context_values["brand"].casefold()
            ):
                status_value = "context_mismatch"
            elif document.task_type not in {None, ""} and (
                not context_values.get("task_type")
                or document.task_type != context_values["task_type"]
            ):
                status_value = "context_mismatch"
            else:
                product_associations = db.query(ReferenceProduct).filter(
                    ReferenceProduct.tenant_id == tenant_id,
                    ReferenceProduct.reference_id == association.reference_id,
                ).all()
                if product_id is None and product_associations:
                    status_value = "context_mismatch"
                elif product_id is not None and product_associations and not any(
                    item.product_id == product_id for item in product_associations
                ):
                    status_value = "context_mismatch"
                elif (
                    product_id is not None
                    and not product_associations
                    and document.category == "product_truth"
                ):
                    status_value = "context_mismatch"
            if document is not None and status_value == "available":
                title = document.title
                category = document.category
            supporting_references.append({
                "reference_id": association.reference_id,
                "version": association.reference_version,
                "title": title,
                "category": category,
                "status": status_value,
            })
        responsibilities.append({
            "id": responsibility.id,
            "professional_role_id": responsibility.professional_role_id,
            "tenant_id": responsibility.tenant_id,
            "version": version.version,
            "title": version.title,
            "description": version.description,
            "classification": version.classification,
            "priority": version.priority,
            "requirement_level": version.requirement_level,
            "expected_outcomes": version.expected_outcomes or [],
            "applicable_conditions": version.applicable_conditions or [],
            "supporting_references": supporting_references,
            "is_active": True,
        })

    snapshot: dict[str, object] = {
        "tenant_id": tenant_id,
        "professional_role_id": role.id,
        "professional_role_name": role.name,
        "context": context_values,
        "responsibilities": responsibilities,
    }
    assessment_responsibilities = [
        item for item in responsibilities
        if item["classification"] != "legacy_guidance"
    ]
    missing_evidence: list[str] = []
    for responsibility in assessment_responsibilities:
        references = responsibility["supporting_references"]
        if responsibility["requirement_level"] == "mandatory" and not references:
            missing_evidence.append(
                f"Mandatory responsibility '{responsibility['title']}' has no supporting reference association."
            )
        for reference in references:
            if reference["status"] != "available":
                missing_evidence.append(
                    f"Supporting reference {reference['reference_id']} v{reference['version']} "
                    f"for '{responsibility['title']}' is {reference['status']}."
                )
    return snapshot, assessment_responsibilities, missing_evidence
