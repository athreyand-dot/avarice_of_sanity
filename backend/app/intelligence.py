"""Authorized intelligence orchestration shared by Kalai and internal adapters."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import time
import warnings
from dataclasses import dataclass, replace
from typing import Any

from PIL import Image, UnidentifiedImageError
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.audit import create_audit_log
from app.copywriting import CopywritingEvaluationFailure, ensure_copywriting_rubric, evaluate_copywriting
from app.department_authorization import authorize_reference_document
from app.access import authenticate_access_token, db_role_names, resolve_accessible_tenant
from app.evaluation_context import resolve_evaluation_context
from app.evaluation_instrumentation import empty_evaluation_metrics, mark_stage
from app.evidence_validation import build_guidance_items
from app.review_delivery import public_review, public_sufficiency
from app.criterion_coverage import rubric_criterion_snapshot
from app.evaluations import EvaluationFailure, ensure_starter_rubric, evaluate_image, evaluate_text
from app.intelligence_contracts import (
    AuthorizedOperation, FormalPersistenceContext, IntelligenceError,
    IntelligenceResult, OperationMode, ReadinessIssue, ReadinessState, WorkRequest,
)
from app.models import (
    EvaluationEvent, Membership, Product, ProfessionalRole, ReferenceDocument,
    RoleName, RubricVersion, Submission, SubmissionRevision, TaskDefinition,
    TaskDefinitionVersion, TaskVersionReference, TaskVersionRole, TaskVersionRubric,
    Tenant, UploadedFile, User,
)
from app.operation_context import assemble_task_operation_context
from app.organizational_evidence import evidence_fingerprint, task_organizational_interpretations
from app.professional_responsibilities import resolve_active_responsibilities, role_responsibilities
from app.professional_roles import BUILTIN_PROFESSIONAL_ROLES, resolve_professional_role
from app.storage import StorageError, storage_service
from app.subroles import SHARED_SUBROLE, UNASSIGNED_SUBROLE
from app.task_definitions import _current_version, merge_task_responsibilities, validate_task_inputs

logger = logging.getLogger("kalai.operations")


def _active_rubric(
    db: Session,
    tenant_id: int,
    work_type: str = "text",
    subrole: str = SHARED_SUBROLE,
    *,
    initialize: bool = True,
    commit: bool = True,
) -> RubricVersion:
    if subrole == SHARED_SUBROLE and initialize:
        ensure_starter_rubric(db, tenant_id, work_type, commit=commit)
    rubric = db.query(RubricVersion).filter(
        RubricVersion.tenant_id == tenant_id,
        RubricVersion.work_type == work_type,
        RubricVersion.subrole == subrole,
        RubricVersion.evaluation_type == "general",
        RubricVersion.is_active.is_(True),
    ).first()
    if rubric is None:
        raise IntelligenceError(status_code=409, detail="No active rubric is configured for this subrole")
    return rubric


def _active_task_rubric(
    db: Session, tenant_id: int, work_type: str, subrole: str, *, initialize: bool = True,
) -> RubricVersion:
    rubric = db.query(RubricVersion).filter(
        RubricVersion.tenant_id == tenant_id,
        RubricVersion.work_type == work_type,
        RubricVersion.subrole == subrole,
        RubricVersion.evaluation_type == "general",
        RubricVersion.is_active.is_(True),
    ).first()
    return rubric or _active_rubric(
        db,
        tenant_id,
        work_type,
        SHARED_SUBROLE,
        initialize=initialize,
        commit=False,
    )


def _review_unavailable_reason(
    membership: Membership | None,
    *,
    db: Session,
    tenant_id: int,
) -> str | None:
    if membership is None:
        return (
            "The submission owner is not a member of this tenant. "
            "An administrator must correct the tenant membership or the work must be resubmitted by a tenant member."
        )
    subroles = membership.subroles
    if not isinstance(subroles, list):
        return "The tenant work-subrole assignment is invalid. An administrator must correct it before review."
    if not subroles or subroles == [UNASSIGNED_SUBROLE]:
        return (
            "Assign at least one work subrole to the submission owner in this tenant before requesting a review. "
            "A Mekanic or Admin can do this in User subroles."
        )
    if (
        any(not isinstance(subrole, str) for subrole in subroles)
        or len(subroles) != len(set(subroles))
        or UNASSIGNED_SUBROLE in subroles
    ):
        return "The tenant work-subrole assignment is invalid. An administrator must correct it before review."
    try:
        for role_id in subroles:
            resolve_professional_role(db, tenant_id=tenant_id, role_id=role_id)
    except IntelligenceError:
        return "A professional role assigned to the submission owner is unavailable. An administrator must correct the assignment."
    return None


def _load_verified_image_file(
    db: Session,
    *,
    file_id: int | None,
    user: User,
    tenant_id: int,
    for_review: bool = True,
) -> tuple[UploadedFile, bytes]:
    if file_id is None:
        raise EvaluationFailure("source_image_not_found")
    file_obj = db.query(UploadedFile).filter(
        UploadedFile.id == file_id,
        UploadedFile.tenant_id == tenant_id,
    ).first()
    is_mekanic = any(membership.role.lower() == RoleName.MEKANIC.value for membership in user.memberships)
    if file_obj is None or (not is_mekanic and file_obj.user_id != user.id):
        raise EvaluationFailure("source_image_not_found")
    expected_format = {
        "image/jpeg": ("JPEG", {".jpg", ".jpeg"}, b"\xff\xd8\xff"),
        "image/png": ("PNG", {".png"}, b"\x89PNG\r\n\x1a\n"),
    }.get(file_obj.content_type)
    extension = "." + file_obj.original_name.rsplit(".", 1)[-1].lower() if "." in file_obj.original_name else ""
    if not file_obj.is_valid or expected_format is None or extension not in expected_format[1]:
        raise EvaluationFailure("source_image_corrupt")
    try:
        image_bytes = storage_service.read_bytes(file_obj.tenant_id, file_obj.user_id, file_obj.object_key)
    except (FileNotFoundError, ValueError) as exc:
        raise EvaluationFailure("source_image_corrupt") from exc
    except (StorageError, OSError) as exc:
        raise EvaluationFailure("image_storage_unavailable", provider_failure=True) from exc
    if (
        len(image_bytes) != file_obj.size_bytes
        or not storage_service.verify_checksum(image_bytes, file_obj.checksum)
        or not image_bytes.startswith(expected_format[2])
    ):
        raise EvaluationFailure("source_image_corrupt")
    if for_review:
        image_url_size = len(f"data:{file_obj.content_type};base64,") + ((len(image_bytes) + 2) // 3) * 4
        if image_url_size > 20 * 1024 * 1024:
            raise EvaluationFailure("image_too_large")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(image_bytes)) as image:
                if image.format != expected_format[0]:
                    raise EvaluationFailure("source_image_corrupt")
                image.load()
    except EvaluationFailure:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise EvaluationFailure("source_image_corrupt") from exc
    return file_obj, image_bytes


def _copywriting_context(submission: Submission) -> dict[str, Any]:
    metadata = submission.metadata_json
    if not isinstance(metadata, dict) or metadata.get("workflow") != "copywriting":
        raise IntelligenceError(status_code=409, detail="Submission is not in the copywriting workflow")
    return {
        key: metadata[key]
        for key in (
            "brand",
            "subrole",
            "task_type",
            "platform",
            "target_audience",
            "task_objective",
            "creative_brief",
            "reference_versions",
            "product_id",
        )
        if key in metadata
    }


@dataclass(frozen=True)
class PreparedWork:
    user_id: int
    task_definition_id: str
    task_version_id: int
    performing_role_id: str
    work_type: str
    content_text: str | None
    file_id: int | None
    task_inputs_json: dict[str, Any]
    metadata_json: dict[str, Any]
    operation_context: dict[str, Any]
    id: None = None
    status: str = "draft"


def _evaluate_submission(
    db: Session,
    *,
    user: User,
    submission: Submission | PreparedWork,
    tenant_id: int,
    revision: SubmissionRevision | None = None,
    meka_override: bool = False,
    subroles_override: list[str] | None = None,
    retry_identity: str | None = None,
    release_read_context: bool = False,
) -> list[tuple[EvaluationEvent, list[dict[str, object]]]]:
    review_started_at = time.perf_counter()
    review_metrics = empty_evaluation_metrics()
    formal = isinstance(submission, Submission)
    review_metrics["operation_mode"] = "formal_evaluation" if formal else "requested_review"
    review_metrics["context_reused"] = not formal
    review_metrics["persistence"] = "formal" if formal else "none"
    if (
        not meka_override
        and isinstance(submission.metadata_json, dict)
        and submission.metadata_json.get("workflow") == "copywriting"
    ):
        raise IntelligenceError(
            status_code=409,
            detail="Use the copywriting evaluation workflow for this submission",
        )
    if submission.status == "final" and not meka_override:
        raise IntelligenceError(status_code=409, detail="Finalized work cannot be reviewed again")
    if submission.work_type not in {"text", "image"}:
        raise IntelligenceError(status_code=422, detail="Unsupported submission type")
    membership = db.query(Membership).filter(
        Membership.user_id == submission.user_id,
        Membership.tenant_id == tenant_id,
    ).first()
    task_version = None
    task_definition = None
    prerequisite_started = time.perf_counter()
    if submission.task_version_id is not None or submission.task_definition_id is not None:
        task_definition = db.query(TaskDefinition).filter(
            TaskDefinition.id == submission.task_definition_id,
            TaskDefinition.tenant_id == tenant_id,
            TaskDefinition.scope == "tenant",
        ).first()
        task_version = db.query(TaskDefinitionVersion).filter(
            TaskDefinitionVersion.id == submission.task_version_id,
            TaskDefinitionVersion.task_definition_id == submission.task_definition_id,
            TaskDefinitionVersion.is_published.is_(True),
        ).first()
        if task_definition is None or task_version is None or not submission.performing_role_id:
            raise IntelligenceError(
                status_code=409,
                detail="Pinned task definition, version, or performing role is unavailable.",
            )
    if meka_override:
        if (
            not subroles_override
            or len(subroles_override) != len(set(subroles_override))
        ):
            raise IntelligenceError(status_code=422, detail="Choose a valid review subrole")
        try:
            for role_id in subroles_override:
                resolve_professional_role(db, tenant_id=tenant_id, role_id=role_id)
        except IntelligenceError as exc:
            raise IntelligenceError(status_code=422, detail="Choose a valid review subrole") from exc
        if task_version is not None:
            eligible_role_ids = {
                item.professional_role_id
                for item in db.query(TaskVersionRole).filter(
                    TaskVersionRole.task_version_id == task_version.id,
                ).all()
            }
            if not set(subroles_override).issubset(eligible_role_ids):
                raise IntelligenceError(status_code=422, detail="Review role is not eligible for this task version")
        review_subroles = subroles_override
    else:
        review_unavailable_reason = _review_unavailable_reason(
            membership,
            db=db,
            tenant_id=tenant_id,
        )
        if review_unavailable_reason is not None:
            raise IntelligenceError(status_code=409, detail=review_unavailable_reason)
        assert membership is not None
        if task_version is not None:
            if submission.performing_role_id not in (membership.subroles or []):
                raise IntelligenceError(status_code=403, detail="Performing role is no longer assigned to the submitter")
            review_subroles = [submission.performing_role_id]
        else:
            review_subroles = membership.subroles

    if task_version is not None and formal:
        task_validation = validate_task_inputs(
            db,
            tenant_id=tenant_id,
            user_id=submission.user_id,
            version=task_version,
            role_id=submission.performing_role_id,
            work_type=submission.work_type,
            values=submission.task_inputs_json or {},
            primary_file_id=(
                revision.file_id if revision is not None else submission.file_id
            ),
        )
        if not task_validation["valid"]:
            raise IntelligenceError(
                status_code=409,
                detail={
                    "code": "task_prerequisites_unmet",
                    "validation": task_validation,
                    "message": "Complete the deterministic task prerequisites before requesting AI review.",
                },
            )
        mark_stage(
            review_metrics,
            "prerequisite_validation",
            "executed",
            elapsed_ms=(time.perf_counter() - prerequisite_started) * 1000.0,
        )
    elif task_version is None:
        mark_stage(
            review_metrics,
            "prerequisite_validation",
            "skipped",
            reason="no_dynamic_task_prerequisites",
        )
    task_reference_snapshot: list[dict[str, Any]] = []
    if task_version is not None:
        for association in db.query(TaskVersionReference).filter(
            TaskVersionReference.task_version_id == task_version.id,
            TaskVersionReference.tenant_id == tenant_id,
        ).all():
            document = db.query(ReferenceDocument).filter(
                ReferenceDocument.tenant_id == tenant_id,
                ReferenceDocument.id == association.reference_id,
            ).first()
            if document is not None and not authorize_reference_document(
                db,
                user=user,
                tenant_id=tenant_id,
                document=document,
                operation="evaluate",
                requested_subrole=review_subroles[0],
            ).allowed:
                if association.is_required:
                    db.commit()
                    raise IntelligenceError(403, "A required task reference is not authorized for evaluation")
                continue
            available = bool(
                document is not None
                and document.approval_status == "approved"
                and document.version == association.reference_version
            )
            task_reference_snapshot.append({
                "reference_id": association.reference_id,
                "version": association.reference_version,
                "required": association.is_required,
                "available": available,
                "status": (
                    "unavailable" if document is None else
                    "unapproved" if document.approval_status != "approved" else
                    "stale" if document.version != association.reference_version else
                    "available"
                ),
            })

    rubrics = []
    professional_roles: dict[str, ProfessionalRole] = {}
    for subrole in review_subroles:
        professional_role = resolve_professional_role(db, tenant_id=tenant_id, role_id=subrole)
        professional_roles[subrole] = professional_role
        is_copywriting = (
            task_version is None
            and submission.work_type == "text"
            and professional_role.evaluator_type == "copywriting"
        )
        task_rubric = db.query(TaskVersionRubric).filter(
            TaskVersionRubric.task_version_id == task_version.id,
            TaskVersionRubric.professional_role_id == subrole,
            TaskVersionRubric.work_type == submission.work_type,
        ).first() if task_version is not None else None
        if task_rubric is not None and task_rubric.selection_mode == "pinned":
            rubric = db.query(RubricVersion).filter(
                RubricVersion.id == task_rubric.rubric_version_id,
                RubricVersion.tenant_id == tenant_id,
                RubricVersion.work_type == submission.work_type,
                RubricVersion.subrole == subrole,
                RubricVersion.evaluation_type == "general",
            ).first()
            if rubric is None:
                raise IntelligenceError(status_code=409, detail="Pinned task rubric is unavailable or incompatible")
        elif meka_override:
            evaluation_type = "copywriting" if is_copywriting else "general"
            rubric = (
                _active_task_rubric(db, tenant_id, submission.work_type, subrole)
                if task_version is not None
                else db.query(RubricVersion).filter(
                    RubricVersion.tenant_id == tenant_id,
                    RubricVersion.work_type == submission.work_type,
                    RubricVersion.subrole == subrole,
                    RubricVersion.evaluation_type == evaluation_type,
                    RubricVersion.is_active.is_(True),
                ).first()
            )
            if rubric is None:
                raise IntelligenceError(
                    status_code=409,
                    detail="No active rubric is configured for this subrole in the selected tenant",
                )
        elif is_copywriting:
            rubric = ensure_copywriting_rubric(db, tenant_id, subrole, commit=False)
        elif task_version is not None:
            rubric = _active_task_rubric(db, tenant_id, submission.work_type, subrole, initialize=formal)
        else:
            rubric = _active_rubric(db, tenant_id, submission.work_type, subrole, commit=False)
        rubrics.append((subrole, rubric))
    try:
        image_file = None
        image_bytes = None
        if submission.work_type == "image":
            image_file, image_bytes = _load_verified_image_file(
                db,
                file_id=revision.file_id if revision is not None else submission.file_id,
                user=user,
                tenant_id=tenant_id,
            )
        source_text = revision.content_text if revision is not None else submission.content_text
        submission_metadata = (
            submission.metadata_json
            if isinstance(submission.metadata_json, dict)
            else {}
        )
        role_context = submission_metadata.get("role_context")
        role_context = dict(role_context) if isinstance(role_context, dict) else {}
        task_inputs: dict[str, Any] = {}
        supporting_artifacts: list[dict[str, Any]] = []
        supporting_processing_started = time.perf_counter()
        if task_version is not None and task_definition is not None:
            task_inputs = dict(submission.task_inputs_json or {})
            role_context = dict(task_inputs)
            input_fields = {
                item["key"]: item
                for item in (task_version.input_schema_json or [])
                if isinstance(item, dict) and isinstance(item.get("key"), str)
            }
            product_field = next(
                (key for key, item in input_fields.items() if item.get("type") == "product"),
                None,
            )
            brand_field = next(
                (key for key, item in input_fields.items() if item.get("type") == "brand"),
                None,
            )
            selected_product_id = task_inputs.get(product_field) if product_field else None
            safe_inputs: dict[str, Any] = {}
            for key, value in task_inputs.items():
                field = input_fields.get(key, {})
                if field.get("type") == "file":
                    file_ids = value if isinstance(value, list) else [value]
                    for file_id in file_ids:
                        uploaded = db.query(UploadedFile).filter(
                            UploadedFile.id == file_id,
                            UploadedFile.tenant_id == tenant_id,
                            UploadedFile.user_id == submission.user_id,
                            UploadedFile.is_valid.is_(True),
                        ).first()
                        if uploaded is not None:
                            artifact = {
                                "id": uploaded.id,
                                "field": key,
                                "filename": uploaded.original_name,
                                "content_type": uploaded.content_type,
                                "size_bytes": uploaded.size_bytes,
                                "sha256": uploaded.checksum,
                            }
                            if uploaded.content_type in {"text/markdown", "text/plain"}:
                                try:
                                    content = storage_service.read_bytes(
                                        tenant_id,
                                        submission.user_id,
                                        uploaded.object_key,
                                    )
                                    if len(content) != uploaded.size_bytes or not storage_service.verify_checksum(content, uploaded.checksum):
                                        artifact["content_unavailable"] = True
                                    elif len(content) <= 40000:
                                        artifact["content"] = content.decode("utf-8", errors="replace")
                                    else:
                                        artifact["content_truncated"] = True
                                except (StorageError, FileNotFoundError, ValueError):
                                    artifact["content_unavailable"] = True
                            supporting_artifacts.append(artifact)
                else:
                    safe_inputs[key] = value
            for attachment in submission_metadata.get("attachments", []) or []:
                if not isinstance(attachment, dict) or not attachment.get("id"):
                    continue
                uploaded = db.query(UploadedFile).filter(
                    UploadedFile.id == int(attachment["id"]),
                    UploadedFile.tenant_id == tenant_id,
                    UploadedFile.user_id == submission.user_id,
                    UploadedFile.is_valid.is_(True),
                ).first()
                if uploaded is None:
                    continue
                artifact = {
                    "id": uploaded.id,
                    "field": "attachment",
                    "filename": uploaded.original_name,
                    "content_type": uploaded.content_type,
                    "size_bytes": uploaded.size_bytes,
                    "sha256": uploaded.checksum,
                }
                if uploaded.content_type in {"text/markdown", "text/plain"}:
                    try:
                        content = storage_service.read_bytes(
                            tenant_id,
                            submission.user_id,
                            uploaded.object_key,
                        )
                        if len(content) != uploaded.size_bytes or not storage_service.verify_checksum(content, uploaded.checksum):
                            artifact["content_unavailable"] = True
                        elif len(content) <= 40000:
                            artifact["content"] = content.decode("utf-8", errors="replace")
                        else:
                            artifact["content_truncated"] = True
                    except (StorageError, FileNotFoundError, ValueError):
                        artifact["content_unavailable"] = True
                supporting_artifacts.append(artifact)
            role_context = dict(safe_inputs)
            if not formal and submission_metadata.get("brand"):
                role_context["brand"] = submission_metadata["brand"]
            if brand_field and isinstance(task_inputs.get(brand_field), str):
                role_context["brand"] = task_inputs[brand_field]
        if meka_override:
            for key in ("brand", "task_type", "platform", "target_audience", "task_objective", "creative_brief"):
                value = submission_metadata.get(key)
                if key not in role_context and isinstance(value, str):
                    role_context[key] = value
        retrieval_brand = role_context.get("brand")
        retrieval_task_type = role_context.get("task_type")
        retrieval_brand = retrieval_brand if isinstance(retrieval_brand, str) and retrieval_brand else None
        retrieval_task_type = (
            retrieval_task_type
            if isinstance(retrieval_task_type, str) and retrieval_task_type
            else None
        )
        if task_version is None or (not formal and selected_product_id is None):
            selected_product_id = submission_metadata.get("product_id")
        try:
            selected_product_id = int(selected_product_id) if selected_product_id is not None else None
        except (TypeError, ValueError):
            raise IntelligenceError(status_code=409, detail="Submission product context is invalid")
        if selected_product_id is not None:
            selected_product = db.query(Product).filter(
                Product.id == selected_product_id,
                Product.tenant_id == tenant_id,
            ).first()
            if selected_product is None:
                raise IntelligenceError(status_code=409, detail="Submission product context is unavailable")
            role_context.update({
                "brand": selected_product.brand,
                "product_id": str(selected_product.id),
                "product_name": selected_product.name,
                "product_attributes_text": " ".join(
                    f"{key} {value}"
                    for key, value in sorted(selected_product.attributes.items())
                ),
            })
            retrieval_brand = selected_product.brand
        if task_version is not None:
            mark_stage(
            review_metrics,
            "supporting_artifact_processing",
            "executed",
            elapsed_ms=(time.perf_counter() - supporting_processing_started) * 1000.0,
            )
        else:
            mark_stage(
            review_metrics,
            "supporting_artifact_processing",
            "skipped",
            reason="no_dynamic_task_supporting_artifacts",
            )
        evaluations: list[tuple[EvaluationEvent, list[dict[str, object]]]] = []

        def attach_task_snapshot(evaluation_event: EvaluationEvent) -> None:
            if task_version is None or task_definition is None:
                return
            result = evaluation_event.result_json if isinstance(evaluation_event.result_json, dict) else {}
            evaluation_event.task_snapshot = {
                "task_definition_id": task_definition.id,
                "task_version_id": task_version.id,
                "version": task_version.version,
                "name": task_version.name,
                "description": task_version.description,
                "performing_role_id": submission.performing_role_id,
                "expected_deliverables": task_version.expected_deliverables_json or [],
                "completion_expectations": task_version.completion_expectations_json or [],
            }
            evaluation_event.task_input_snapshot = dict(submission.task_inputs_json or {})
            evaluation_event.reference_snapshot = {
                "task_associations": task_reference_snapshot,
                "evaluation_references": result.get(
                    "retrieved_references",
                    result.get("references", []),
                ),
            }

        actor_membership = (
            membership if user.id == submission.user_id else
            db.query(Membership).filter_by(user_id=user.id, tenant_id=tenant_id).first()
        )
        for subrole, rubric in rubrics:
            evaluation_metrics = dict(review_metrics)
            evaluation_metrics["stage_status"] = {
                **review_metrics["stage_status"],
            }
            context_resolution_started = time.perf_counter()
            professional_role = professional_roles[subrole]
            role_instructions = role_responsibilities(
                db,
                tenant_id=tenant_id,
                role=professional_role,
            )
            responsibility_snapshot, structured_responsibilities, _ = (
                resolve_active_responsibilities(
                    db,
                    tenant_id=tenant_id,
                    role=professional_role,
                    context=role_context,
                    requesting_user_id=user.id,
                )
            )
            if task_version is not None:
                merge_task_responsibilities(
                    db,
                    tenant_id=tenant_id,
                    task_version_id=task_version.id,
                    role_id=subrole,
                    responsibility_snapshot=responsibility_snapshot,
                    structured_responsibilities=structured_responsibilities,
                    requesting_user_id=user.id,
                )
            evaluation_context = None
            if task_version is not None and task_definition is not None:
                context_primary_artifact = {
                    "submission_id": submission.id,
                    "revision_id": revision.id if revision is not None else None,
                    "modality": submission.work_type,
                    "evaluated_content_status": "evaluated",
                }
                if image_file is not None:
                    context_primary_artifact.update({
                        "artifact_id": image_file.id,
                        "content_type": image_file.content_type,
                        "filename": image_file.original_name,
                        "sha256": image_file.checksum,
                        "size_bytes": image_file.size_bytes,
                    })
                else:
                    primary_text = source_text or ""
                    context_primary_artifact.update({
                        "content_type": "text/plain",
                        "sha256": hashlib.sha256(primary_text.encode("utf-8")).hexdigest(),
                        "content_length_chars": len(primary_text),
                    })
                    if not formal and submission.file_id is not None:
                        context_primary_artifact["artifact_id"] = submission.file_id
                evaluation_context = resolve_evaluation_context(
                    tenant_id=tenant_id,
                    submission_owner_id=submission.user_id,
                    performing_role_id=submission.performing_role_id,
                    performing_role_name=professional_role.name,
                    task={
                        "task_definition_id": task_definition.id,
                        "task_version_id": task_version.id,
                        "version": task_version.version,
                        "name": task_version.name,
                        "description": task_version.description,
                        "expected_deliverables": task_version.expected_deliverables_json or [],
                        "completion_expectations": task_version.completion_expectations_json or [],
                        "performing_role_responsibilities": role_instructions,
                    },
                    task_schema=task_version.input_schema_json or [],
                    typed_inputs=task_inputs,
                    responsibilities=structured_responsibilities,
                    rubric={
                        "rubric_version_id": rubric.id,
                        "version": rubric.version,
                        "criteria": [
                            rubric_criterion_snapshot(item)
                            for item in sorted(rubric.criteria, key=lambda criterion: criterion.criterion_key)
                        ],
                    },
                    brand_context={
                        key: value
                        for key, value in role_context.items()
                        if key in {
                            "brand",
                            "product_id",
                            "product_name",
                            "product_attributes_text",
                            "task_type",
                            "platform",
                            "target_audience",
                            "task_objective",
                            "creative_brief",
                        }
                    },
                    primary_artifact=context_primary_artifact,
                    supporting_artifacts=supporting_artifacts,
                    reference_associations=task_reference_snapshot,
                )
                operation_context = submission.operation_context if not formal else None
                if formal and actor_membership is not None and subrole in (actor_membership.subroles or []):
                    operation_context = assemble_task_operation_context(
                        db, tenant_id=tenant_id, user=user, membership=actor_membership,
                        definition=task_definition, version=task_version, role_id=subrole,
                        operation="evaluate",
                    )
                if operation_context is not None:
                    evaluation_context = evaluation_context.model_copy(update={
                        "upstream_context": _upstream_context(operation_context, for_provider=True),
                    })
                    evaluation_metrics["task_context_fingerprint"] = operation_context["context_fingerprint"]
                mark_stage(
                    evaluation_metrics,
                    "context_resolution",
                    "executed",
                    elapsed_ms=(time.perf_counter() - context_resolution_started) * 1000.0,
                )
            else:
                mark_stage(
                    evaluation_metrics,
                    "context_resolution",
                    "skipped",
                    reason="legacy_evaluation_context",
                )
            if submission.work_type == "image":
                assert image_file is not None and image_bytes is not None
                evaluation = evaluate_image(
                    db,
                    tenant_id=tenant_id,
                    user_id=submission.user_id,
                    authorization_user_id=user.id,
                    subrole=subrole,
                    submission_id=submission.id,
                    revision_id=revision.id if revision is not None else None,
                    image_bytes=image_bytes,
                    content_type=image_file.content_type,
                    rubric=rubric,
                    role_name=professional_role.name,
                    role_responsibilities=role_instructions,
                    brand=retrieval_brand,
                    task_type=retrieval_task_type,
                    retrieval_context=(
                        None
                        if evaluation_context is not None
                        else {
                            **role_context,
                            "professional_role_responsibilities": role_instructions,
                            "professional_role_is_custom": professional_role.id not in {
                                role_id for role_id, _name, _kind in BUILTIN_PROFESSIONAL_ROLES
                            },
                        }
                    ),
                    update_behavioral_memory=formal and not meka_override,
                    persist_event=False,
                    structured_responsibilities=structured_responsibilities,
                    responsibility_snapshot=responsibility_snapshot,
                    evaluation_context=evaluation_context,
                    instrumentation_metrics=evaluation_metrics,
                    evaluation_started_at=review_started_at,
                    release_read_context=release_read_context,
                )
                attach_task_snapshot(evaluation[0])
            else:
                if task_version is None and professional_role.evaluator_type == "copywriting":
                    normalized_context = {
                        key: str(role_context.get(key) or "")
                        for key in (
                            "brand",
                            "task_type",
                            "platform",
                            "target_audience",
                            "task_objective",
                            "creative_brief",
                        )
                    }
                    if selected_product_id is not None:
                        normalized_context["product_id"] = str(selected_product_id)
                    requested_versions = submission_metadata.get("reference_versions", {})
                    if not isinstance(requested_versions, dict):
                        requested_versions = {}
                    try:
                        evaluation = evaluate_copywriting(
                            db,
                            tenant_id=tenant_id,
                            user_id=submission.user_id,
                            authorization_user_id=user.id,
                            subrole=subrole,
                            submission_id=submission.id,
                            revision_id=revision.id if revision is not None else None,
                            source_text=source_text or "",
                            context=normalized_context,
                            requested_versions={
                                int(reference_id): int(version)
                                for reference_id, version in requested_versions.items()
                            },
                            rubric=rubric,
                            structured_responsibilities=structured_responsibilities,
                            responsibility_snapshot=responsibility_snapshot,
                        )
                    except CopywritingEvaluationFailure as exc:
                        raise EvaluationFailure(
                            exc.reason,
                            provider_failure=exc.provider_failure,
                        ) from exc
                    evaluations.append((evaluation, []))
                    continue
                evaluation = evaluate_text(
                    db,
                    tenant_id=tenant_id,
                    user_id=submission.user_id,
                    authorization_user_id=user.id,
                    subrole=subrole,
                    submission_id=submission.id,
                    revision_id=revision.id if revision is not None else None,
                    source_text=source_text or "",
                    rubric=rubric,
                    role_name=professional_role.name,
                    brand=retrieval_brand,
                    task_type=retrieval_task_type,
                    retrieval_context=(
                        None
                        if evaluation_context is not None
                        else {
                            **role_context,
                            "professional_role_responsibilities": role_instructions,
                            "professional_role_is_custom": professional_role.id not in {
                                role_id for role_id, _name, _kind in BUILTIN_PROFESSIONAL_ROLES
                            },
                        }
                    ),
                    role_responsibilities=role_instructions,
                    update_behavioral_memory=formal and not meka_override,
                    persist_event=False,
                    structured_responsibilities=structured_responsibilities,
                    responsibility_snapshot=responsibility_snapshot,
                    evaluation_context=evaluation_context,
                    instrumentation_metrics=evaluation_metrics,
                    evaluation_started_at=review_started_at,
                    release_read_context=release_read_context,
                )
                attach_task_snapshot(evaluation[0])
            evaluations.append(evaluation)
    except EvaluationFailure as exc:
        if not formal:
            raise
        db.rollback()
        logger.warning(
            "evaluation failed tenant_id=%s submission_id=%s reason=%s",
            submission.tenant_id,
            submission.id,
            exc.reason,
        )
        create_audit_log(
            db,
            actor_user=user,
            tenant=submission.tenant,
            action="evaluation_completed",
            resource_type="submission",
            resource_id=str(submission.id),
            outcome="failure",
            details={
                "reason": exc.reason,
                **(
                    {"instrumentation": exc.instrumentation}
                    if exc.instrumentation is not None
                    else {}
                ),
            },
        )
        raise

    if not formal:
        return evaluations
    if not meka_override:
        submission.status = "reviewed"
        if revision is not None:
            revision.status = "reviewed"
    for event, _ in evaluations:
        _mark_formal_event(event, retry_identity, review_started_at)
        db.add(event)
    db.flush()
    create_audit_log(
        db,
        actor_user=user,
        tenant=submission.tenant,
        action="evaluation_completed",
        resource_type="submission",
        resource_id=str(submission.id),
        outcome="success",
        details={
            "evaluation_ids": [event.id for event, _ in evaluations],
            "subroles": [event.subrole for event, _ in evaluations],
            "revision_id": revision.id if revision else None,
        },
        commit=False,
    )
    db.commit()
    return evaluations


def _evaluate_copywriting_submission(
    db: Session, *, user: User, tenant_id: int, submission: Submission,
    retry_identity: str | None = None,
) -> EvaluationEvent:
    review_started_at = time.perf_counter()
    context = _copywriting_context(submission)
    actor_roles = db_role_names(user, db, tenant_id)
    if user.id != submission.user_id and not actor_roles.intersection({RoleName.ADMIN.value, RoleName.MEKANIC.value}):
        raise IntelligenceError(status_code=403, detail="Only the submitter or a manager can request evaluation")
    if submission.status == "final":
        raise IntelligenceError(status_code=409, detail="Finalized work cannot be evaluated again")
    membership = db.query(Membership).filter(
        Membership.user_id == submission.user_id,
        Membership.tenant_id == tenant_id,
    ).first()
    if membership is None or context["subrole"] not in membership.subroles:
        raise IntelligenceError(status_code=409, detail="Assign the submission subrole before requesting evaluation")
    professional_role = resolve_professional_role(
        db,
        tenant_id=tenant_id,
        role_id=context["subrole"],
    )
    responsibility_snapshot, structured_responsibilities, _ = (
        resolve_active_responsibilities(
            db,
            tenant_id=tenant_id,
            role=professional_role,
            context=context,
            requesting_user_id=user.id,
        )
    )
    rubric = ensure_copywriting_rubric(db, tenant_id, context["subrole"], commit=False)
    requested_versions = {
        int(key): int(value)
        for key, value in context.get("reference_versions", {}).items()
    }
    try:
        evaluation = evaluate_copywriting(
            db,
            tenant_id=tenant_id,
            user_id=submission.user_id,
            authorization_user_id=user.id,
            subrole=context["subrole"],
            submission_id=submission.id,
            source_text=submission.content_text or "",
            context={
                key: str(context[key])
                for key in (
                    "brand",
                    "task_type",
                    "platform",
                    "target_audience",
                    "task_objective",
                    "creative_brief",
                    "product_id",
                )
                if key in context
            },
            requested_versions=requested_versions,
            rubric=rubric,
            structured_responsibilities=structured_responsibilities,
            responsibility_snapshot=responsibility_snapshot,
        )
    except CopywritingEvaluationFailure as exc:
        db.rollback()
        create_audit_log(
            db,
            actor_user=user,
            tenant=db.get(Tenant, tenant_id),
            action="copywriting_evaluation_completed",
            resource_type="submission",
            resource_id=str(submission.id),
            outcome="failure",
            details={"reason": exc.reason},
        )
        raise
    submission.status = "reviewed"
    _mark_formal_event(evaluation, retry_identity, review_started_at)
    db.add(evaluation)
    db.flush()
    create_audit_log(
        db,
        actor_user=user,
        tenant=db.get(Tenant, tenant_id),
        action="copywriting_evaluation_completed",
        resource_type="evaluation",
        resource_id=str(evaluation.id),
        outcome="success",
        details={
            "submission_id": submission.id,
            "status": evaluation.result_json["status"],
            "rubric_version_id": rubric.id,
            "reference_versions": evaluation.result_json["references"],
        },
        commit=False,
    )
    db.commit()
    return evaluation


def _evaluation_reference_ids(event: EvaluationEvent) -> set[int]:
    reference_ids: set[int] = set()

    def collect_reference_ids(value: object) -> None:
        if isinstance(value, dict):
            reference_id = value.get("reference_id")
            if isinstance(reference_id, int) and not isinstance(reference_id, bool):
                reference_ids.add(reference_id)
            for child in value.values():
                collect_reference_ids(child)
        elif isinstance(value, list):
            for child in value:
                collect_reference_ids(child)

    result = event.result_json if isinstance(event.result_json, dict) else {}
    declared_ids = result.get("reference_ids")
    if isinstance(declared_ids, list):
        for reference_id in declared_ids:
            if isinstance(reference_id, int) and not isinstance(reference_id, bool):
                reference_ids.add(reference_id)
    result_references = result.get("references")
    if isinstance(result_references, list):
        for item in result_references:
            if isinstance(item, dict):
                reference_id = item.get("id")
                if isinstance(reference_id, int) and not isinstance(reference_id, bool):
                    reference_ids.add(reference_id)
    collect_reference_ids(result.get("retrieved_references", []))
    collect_reference_ids(event.reference_snapshot)
    collect_reference_ids(event.evaluation_context_snapshot)
    collect_reference_ids(event.responsibility_snapshot)
    collect_reference_ids(event.task_snapshot)
    return reference_ids

def _upstream_context(context: dict[str, Any], *, for_provider: bool = False) -> list[dict[str, Any]]:
    changes = context["departmental_changes"]
    if for_provider:
        # Handoff metadata supplies provenance. The retrieval engine independently
        # retrieves and verifies the approved reference content.
        changes = [item for item in changes if item["satisfies_pinned_task_reference"]][:20]
    return [{
        "handoff_id": item["handoff_id"],
        "reference_id": item["evidence_id"],
        "version": item["evidence_version"],
        "source_department": item["source_department_name"],
        "verification_state": item["verification_state"],
        "permission_revision": item["permission_revision"],
    } for item in changes]


def _mark_formal_event(event: EvaluationEvent, retry_identity: str | None, started_at: float) -> None:
    diagnostics = event.result_json.get("retrieval_diagnostics", {})
    metrics = {
        "inference_call_count": int(event.provider != "none"),
        "retrieval_calls": len(diagnostics.get("attempts", [])),
        "embedding_query_calls": diagnostics.get("embedding_query_calls", 0),
        **(event.instrumentation_snapshot or {}),
        "operation_mode": OperationMode.FORMAL_EVALUATION.value,
        "persistence": "persisted",
        "total_execution_ms": round((time.perf_counter() - started_at) * 1000, 3),
    }
    if "instrumentation" in event.result_json:
        event.result_json = {**event.result_json, "instrumentation": metrics}
    event.instrumentation_snapshot = {
        **metrics,
        **({"retry_identity": retry_identity} if retry_identity else {}),
    }


def _formal_resources(
    db: Session, user: User, tenant_id: int, context: FormalPersistenceContext,
) -> tuple[Submission, SubmissionRevision | None]:
    if not user.is_active:
        raise IntelligenceError(401, "User not found or inactive")
    resolve_accessible_tenant(db, user, tenant_id)
    submission = db.query(Submission).filter_by(id=context.submission_id, tenant_id=tenant_id).first()
    if submission is None:
        raise IntelligenceError(404, "Submission not found")
    override = context.override_role_id is not None
    home_mekanic = RoleName.MEKANIC.value in db_role_names(user, db, user.tenant_id)
    if override and not home_mekanic:
        raise IntelligenceError(403, "Mekanic access required")
    actor_roles = db_role_names(user, db, tenant_id)
    manager = bool(actor_roles.intersection({RoleName.ADMIN.value, RoleName.MEKANIC.value}))
    if context.workflow == "general":
        manager = manager or home_mekanic
    if user.id != submission.user_id and not manager:
        raise IntelligenceError(403, "Only the submitter or a manager can request evaluation")
    revision = None
    if context.revision_id is not None:
        revision = db.query(SubmissionRevision).filter_by(
            id=context.revision_id, submission_id=submission.id,
        ).first()
        if revision is None:
            raise IntelligenceError(404, "Revision not found")
    return submission, revision


def _retry_events(
    db: Session, *, user: User, submission: Submission, context: FormalPersistenceContext,
    retry_identity: str,
) -> list[EvaluationEvent]:
    # Serialize retry keys on the existing submission row. SQLite uses a
    # transactional write lock since it does not implement SELECT FOR UPDATE.
    if db.get_bind().dialect.name == "sqlite":
        db.execute(update(Submission).where(Submission.id == submission.id).values(
            updated_at=Submission.updated_at,
        ))
    else:
        db.query(Submission.id).filter_by(id=submission.id).with_for_update().one()
    db.refresh(submission)
    events = db.query(EvaluationEvent).filter_by(
        tenant_id=submission.tenant_id, submission_id=submission.id, revision_id=context.revision_id,
    ).order_by(EvaluationEvent.id).all()
    events = [
        event for event in events
        if (event.instrumentation_snapshot or {}).get("retry_identity") == retry_identity
    ]
    if not events:
        return events
    membership = db.query(Membership).filter_by(tenant_id=submission.tenant_id, user_id=submission.user_id).first()
    for event in events:
        resolve_professional_role(db, tenant_id=submission.tenant_id, role_id=event.subrole)
        if context.override_role_id is None and (membership is None or event.subrole not in (membership.subroles or [])):
            raise IntelligenceError(403, "The evaluation role is no longer assigned")
        snapshot = event.evaluation_context_snapshot or {}
        sources = [
            *snapshot.get("upstream_context", []),
            *snapshot.get("retrieved_evidence", []),
            *event.result_json.get("references", []),
        ]
        expected_versions = {
            item.get("reference_id", item.get("id")): item.get("version") for item in sources
        }
        for reference_id in _evaluation_reference_ids(event):
            document = db.query(ReferenceDocument).filter_by(id=reference_id, tenant_id=submission.tenant_id).first()
            if document is None or document.approval_status != "approved" or not authorize_reference_document(
                db, user=user, tenant_id=submission.tenant_id, document=document,
                operation="evaluate", requested_subrole=event.subrole,
            ).allowed:
                db.commit()
                raise IntelligenceError(403, "Stored evaluation evidence is no longer authorized")
            if reference_id in expected_versions and document.version != expected_versions[reference_id]:
                db.commit()
                raise IntelligenceError(409, "Stored evaluation evidence is no longer current")
    return events


def _execute_formal_review(
    db: Session, *, user: User, tenant_id: int, context: FormalPersistenceContext,
) -> list[tuple[EvaluationEvent, list[dict[str, object]]]]:
    """Formal HTTP adapter entry. The user must come from server authentication."""
    try:
        submission, revision = _formal_resources(db, user, tenant_id, context)
        return _run_formal(db, user, submission, revision, context)
    except Exception:
        db.rollback()
        raise


def _run_formal(
    db: Session, user: User, submission: Submission, revision: SubmissionRevision | None,
    context: FormalPersistenceContext, *, retry_identity: str | None = None,
) -> list[tuple[EvaluationEvent, list[dict[str, object]]]]:
    if context.workflow == "copywriting":
        event = _evaluate_copywriting_submission(
            db, user=user, tenant_id=submission.tenant_id, submission=submission, retry_identity=retry_identity,
        )
        return [(event, [])]
    role = context.override_role_id
    return _evaluate_submission(
        db, user=user, tenant_id=submission.tenant_id, submission=submission, revision=revision,
        meka_override=role is not None, subroles_override=[role] if role is not None else None,
        retry_identity=retry_identity,
    )


def _nonformal_inputs(
    db: Session, tenant_id: int, version: TaskDefinitionVersion, request: WorkRequest,
) -> dict[str, Any]:
    values = dict(request.inputs)
    for kind, value in (("brand", request.brand), ("product", request.product_id)):
        if value is None:
            continue
        fields = [field["key"] for field in version.input_schema_json or [] if field.get("type") == kind]
        if len(fields) == 1:
            if fields[0] in values and values[fields[0]] != value:
                raise IntelligenceError(422, "Conflicting values for the selected task field")
            values[fields[0]] = value
    if request.product_id is not None:
        product = db.query(Product).filter_by(id=request.product_id, tenant_id=tenant_id).first()
        if product is None:
            raise IntelligenceError(404, "Product not found")
        if request.brand is not None and request.brand != product.brand:
            raise IntelligenceError(422, "Product does not match the selected brand")
    return values


def _load_text_artifact(db: Session, user: User, tenant_id: int, artifact_id: int) -> str:
    artifact = db.query(UploadedFile).filter_by(
        id=artifact_id, tenant_id=tenant_id, user_id=user.id, is_valid=True,
    ).first()
    if artifact is None:
        raise IntelligenceError(404, "Work artifact not found")
    if artifact.content_type not in {"text/markdown", "text/plain"}:
        raise IntelligenceError(422, "Text work requires a text artifact")
    if artifact.size_bytes > 160000:
        raise IntelligenceError(413, "Text exceeds the review limit")
    try:
        content = storage_service.read_bytes(tenant_id, user.id, artifact.object_key)
        if len(content) != artifact.size_bytes or not storage_service.verify_checksum(content, artifact.checksum):
            raise ValueError("Integrity check failed")
        result = content.decode("utf-8")
    except (FileNotFoundError, ValueError) as exc:
        raise IntelligenceError(409, "Work artifact failed integrity or format verification") from exc
    except (StorageError, OSError) as exc:
        raise IntelligenceError(503, "Work artifact storage is unavailable") from exc
    if len(result) > 40000:
        raise IntelligenceError(413, "Text exceeds the review limit")
    return result


def _prepare_work(
    db: Session, user: User, tenant_id: int, request: WorkRequest, *, external_inputs: bool = False,
) -> tuple[PreparedWork, IntelligenceResult]:
    membership = db.query(Membership).filter_by(user_id=user.id, tenant_id=tenant_id).first()
    if membership is None:
        raise IntelligenceError(403, "Tenant membership is required")
    definition = db.query(TaskDefinition).filter_by(
        id=request.task_definition_id, tenant_id=tenant_id, scope="tenant",
    ).first()
    if definition is None:
        raise IntelligenceError(404, "Task definition not found")
    if not definition.is_active:
        raise IntelligenceError(409, "Task definition is archived")
    version = (
        _current_version(db, definition.id) if request.task_version_id is None else
        db.query(TaskDefinitionVersion).filter_by(
            id=request.task_version_id, task_definition_id=definition.id, is_published=True,
        ).first()
    )
    if version is None:
        raise IntelligenceError(409, "Task definition has no matching published version")
    eligible = {item.professional_role_id for item in db.query(TaskVersionRole).filter_by(
        task_version_id=version.id,
    )}
    assigned = eligible.intersection(membership.subroles or [])
    if request.role_id is None and len(assigned) > 1:
        raise IntelligenceError(
            422, "Select one of the roles assigned to you and eligible for this task", code="ambiguous_role",
        )
    role_id = request.role_id or next(iter(assigned), None)
    if role_id is None or role_id not in assigned:
        raise IntelligenceError(403, "The selected performing role is not assigned to this user and task")
    role = resolve_professional_role(db, tenant_id=tenant_id, role_id=role_id)
    if request.modality not in (version.review_work_types_json or ["text"]):
        raise IntelligenceError(422, "This review modality is not enabled for the task")

    values = _nonformal_inputs(db, tenant_id, version, request)
    if external_inputs:
        field_types = {field["key"]: field["type"] for field in version.input_schema_json or []}
        if any(field_types.get(key) == "file" for key in values):
            raise IntelligenceError(422, "External attributes cannot reference supporting files", code="unsupported_file_field")
        values = {key: value for key, value in values.items() if key in field_types}
    file_id = request.artifact_id
    source_text = request.content_text
    if file_id is not None:
        artifact_is_owned = db.query(UploadedFile.id).filter_by(
            id=file_id, tenant_id=tenant_id, user_id=user.id, is_valid=True,
        ).first()
        if artifact_is_owned is None:
            raise IntelligenceError(404, "Work artifact not found")
        if request.modality == "text":
            source_text = _load_text_artifact(db, user, tenant_id, file_id)
    validation = validate_task_inputs(
        db, tenant_id=tenant_id, user_id=user.id, version=version, role_id=role_id,
        work_type=request.modality, values=values, primary_file_id=file_id,
    )
    mode = OperationMode(request.mode)
    operation = "evaluate" if mode == OperationMode.REQUESTED_REVIEW else "retrieve"
    context = assemble_task_operation_context(
        db, tenant_id=tenant_id, user=user, membership=membership, definition=definition,
        version=version, role_id=role_id, operation=operation,
    )
    responsibility_snapshot, responsibilities, _ = resolve_active_responsibilities(
        db, tenant_id=tenant_id, role=role, context=values, requesting_user_id=user.id,
        authorization_operation=operation,
    )
    sources = {
        ("published_task", definition.id, str(version.version)),
        *(("approved_reference", str(item["source_id"]), str(item["source_version"]))
          for item in context["evidence"]),
        *(("responsibility", str(item["id"]), str(item["version"]))
          for item in responsibility_snapshot["responsibilities"]),
    }
    organizational_context = task_organizational_interpretations(
        db, tenant_id=tenant_id, task_id=definition.id, role_id=role_id, source_versions=sources,
    )
    issues = _readiness_issues(context, validation, request.modality, source_text)
    precedence = (
        ReadinessState.UNAUTHORIZED_UPSTREAM_WORK, ReadinessState.CONFLICTING_INFORMATION,
        ReadinessState.STALE_INFORMATION, ReadinessState.MISSING_UPSTREAM_WORK,
        ReadinessState.MISSING_PREREQUISITE, ReadinessState.CLARIFICATION_REQUIRED,
    )
    readiness = next((state for state in precedence if any(issue.state == state for issue in issues)), ReadinessState.READY)
    work = PreparedWork(
        user_id=user.id, task_definition_id=definition.id, task_version_id=version.id,
        performing_role_id=role_id, work_type=request.modality, content_text=source_text,
        file_id=file_id, task_inputs_json=values,
        metadata_json={"brand": request.brand, "product_id": request.product_id},
        operation_context=context,
    )
    result = IntelligenceResult(
        operation=AuthorizedOperation(
            actor_id=user.id, tenant_id=tenant_id, mode=mode, role_ids=(role_id,),
            task_definition_id=definition.id, task_version_id=version.id,
        ),
        readiness=readiness, issues=issues,
        prerequisites=validation["errors"],
        constraints=context["constraints"],
        organizational_context=organizational_context,
        responsibilities=[
            {key: item[key] for key in ("title", "description", "requirement_level", "expected_outcomes") if key in item}
            for item in [*responsibilities, *context["responsibilities"]]
        ],
        upstream=_upstream_context(context),
        evidence=context["evidence"],
        sufficiency=[
            {key: value for key, value in item.items() if key != "requirement_id" or item["status"] == "resolved"}
            for item in context["requirements"]
        ],
        clarification=[issue for issue in issues if issue.state in {
            ReadinessState.CLARIFICATION_REQUIRED, ReadinessState.MISSING_PREREQUISITE,
        }],
        recommendations=list(dict.fromkeys(issue.next_action for issue in issues if issue.next_action)),
        uncertainty=list(dict.fromkeys(issue.reason for issue in issues)),
        context_fingerprint=evidence_fingerprint({
            "actor": user.id,
            "mode": mode.value,
            "modality": request.modality,
            "work": evidence_fingerprint([source_text, file_id, values, request.product_id, request.brand]),
            "context": context["context_fingerprint"],
            "responsibilities": sorted(sources),
            "organizational_context": organizational_context,
        }),
    )
    return work, result


def _readiness_issues(
    context: dict[str, Any], validation: dict[str, Any], modality: str, source_text: str | None,
) -> list[ReadinessIssue]:
    issues = [
        ReadinessIssue(
            state=ReadinessState(item["resolution_state"]),
            reason=item["reason"], next_action=item.get("next_action"),
        )
        for item in context["requirements"] if item["status"] != "resolved"
    ]
    if context["handoff_conflicts"]:
        issues.append(ReadinessIssue(
            state=ReadinessState.CONFLICTING_INFORMATION,
            reason="An applicable handoff contains conflicting evidence.",
            next_action="Ask the originating department to resolve the conflict.",
        ))
    for item in context["clarification_requirements"]:
        questions = "; ".join(item["missing_information"])
        issues.append(ReadinessIssue(
            state=ReadinessState.CLARIFICATION_REQUIRED, requirement_id=item["requirement_id"],
            reason=questions or "An applicable handoff needs clarification.",
            next_action="Ask the originating department for the missing information.",
        ))
    reference_prerequisites = {
        str(prerequisite.get("reference_id"))
        for prerequisite in context["constraints"]["prerequisites"]
        if isinstance(prerequisite, dict) and prerequisite.get("kind") == "reference_available"
    }
    for item in validation["errors"]:
        if item["kind"] == "reference" or (item["kind"] == "prerequisite" and item["key"] in reference_prerequisites):
            continue
        issues.append(ReadinessIssue(
            state=ReadinessState.MISSING_PREREQUISITE, requirement_id=item["key"],
            reason=item["reason"], next_action=item["next_action"],
        ))
    if modality == "text" and not (source_text or "").strip():
        issues.append(ReadinessIssue(
            state=ReadinessState.MISSING_PREREQUISITE, requirement_id="content",
            reason="Text work content is missing.", next_action="Provide the text to review.",
        ))
    return issues


def _evaluated_roles(operation: AuthorizedOperation, events: list[EvaluationEvent]) -> AuthorizedOperation:
    return replace(operation, role_ids=tuple(event.subrole for event in events))


def _record_findings(result: IntelligenceResult, events: list[EvaluationEvent]) -> None:
    projections = [public_review(event.result_json, event.evaluation_context_snapshot) for event in events]
    result.findings = [
        {"role_id": event.subrole, **{
            key: review[key]
            for key in (
                "kind", "status", "strengths", "mistakes", "improvements", "criteria", "guidance",
                "weighted_score", "normalized_score", "overall_score", "visible_details",
                "responsibility_assessments", "missing_evidence",
            )
            if key in review
        }}
        for event, (review, _, _) in zip(events, projections, strict=True)
    ]
    result.sufficiency.extend(public_sufficiency(event.result_json, event.sufficiency_snapshot)
                              for event in events if event.sufficiency_snapshot)
    for event in events:
        context = event.evaluation_context_snapshot or {}
        result.upstream.extend(item for item in context.get("upstream_context", []) if item not in result.upstream)
        for item in context.get("retrieved_evidence", []) or event.result_json.get("references", []):
            reference = {key: item[key] for key in ("id", "reference_id", "version", "category", "chunk_ids") if key in item}
            if reference and reference not in result.evidence:
                result.evidence.append(reference)
    if result.operation.mode == OperationMode.REQUESTED_REVIEW:
        for record, (_, _, context) in zip(result.findings, projections, strict=True):
            positive = [item for item in record.get("criteria", []) if item.get("assessment") == "met"]
            supported = build_guidance_items(
                draft={"criteria": positive}, missing_evidence=[],
                verification_results=(context.get("semantic_verification_snapshot") or {}).get("results"),
                include_supported_met=True,
            )
            if supported:
                record["guidance"] = [*record.get("guidance", []), *supported]
    result.metrics["evaluations"] = [
        {
            **{key: (event.instrumentation_snapshot or {}).get(key) for key in (
                "primary_evaluation_calls", "semantic_verification_calls", "embedding_query_calls",
                "retrieval_calls", "retrieval_ms", "context_resolution_ms",
            )},
            "inference_call_count": (event.instrumentation_snapshot or {}).get(
                "inference_call_count", int(event.provider != "none"),
            ),
            "context_budget": (event.evaluation_context_snapshot or {}).get("context_budget", {}),
            "semantic_verification": (
                (event.evaluation_context_snapshot or {}).get("semantic_verification_snapshot") or {}
            ).get("status"),
        }
        for event in events
    ]


def run_intelligence(
    db: Session, *, access_token: str, request: WorkRequest | FormalPersistenceContext,
    tenant_id: int | None = None,
) -> IntelligenceResult:
    """Execute an operation in a dedicated session using a verified Kalai identity."""
    started = time.perf_counter()
    try:
        db.expire_all()
        user = authenticate_access_token(db, access_token)
        tenant_id = resolve_accessible_tenant(db, user, user.tenant_id if tenant_id is None else tenant_id)
        if isinstance(request, FormalPersistenceContext):
            submission, revision = _formal_resources(db, user, tenant_id, request)
            result = IntelligenceResult(
                operation=AuthorizedOperation(
                    actor_id=user.id, tenant_id=tenant_id, mode=OperationMode.FORMAL_EVALUATION,
                    task_definition_id=submission.task_definition_id, task_version_id=submission.task_version_id,
                    submission_id=submission.id, revision_id=revision.id if revision is not None else None,
                ),
                readiness=ReadinessState.READY,
            )
            retry_identity = None
            if request.idempotency_key is not None:
                retry_identity = hashlib.sha256(json.dumps([
                    user.id, tenant_id, request.workflow, request.override_role_id, request.idempotency_key,
                ]).encode()).hexdigest()
                existing = _retry_events(db, user=user, submission=submission, context=request, retry_identity=retry_identity)
                if existing:
                    result.persistence = "reused"
                    result.operation = _evaluated_roles(result.operation, existing)
                    result.evaluation_ids = [event.id for event in existing]
                    db.commit()
                    return _finish_result(result, started)
            try:
                evaluations = _run_formal(db, user, submission, revision, request, retry_identity=retry_identity)
            except (EvaluationFailure, CopywritingEvaluationFailure) as exc:
                _record_failure(result, exc)
            else:
                events = [event for event, _ in evaluations]
                result.persistence = "persisted"
                result.operation = _evaluated_roles(result.operation, events)
                result.evaluation_ids = [event.id for event in events]
                if any(event.provider != "none" for event in events):
                    result.provider_status = "completed"
                _record_findings(result, events)
            return _finish_result(result, started)
        return _run_work_as_user(db, user, tenant_id, request, started=started)
    except Exception:
        db.rollback()
        raise


def _run_work_as_user(
    db: Session, user: User, tenant_id: int, request: WorkRequest, *, started: float | None = None,
    external_inputs: bool = False, commit: bool = True, invoke_provider: bool = True,
    expected_context_fingerprint: str | None = None,
) -> IntelligenceResult:
    """Internal execution after an adapter has verified the current user and tenant."""
    if started is None:
        started = time.perf_counter()
    context_started = time.perf_counter()
    work, result = _prepare_work(db, user, tenant_id, request, external_inputs=external_inputs)
    if expected_context_fingerprint is not None and result.context_fingerprint != expected_context_fingerprint:
        raise IntelligenceError(409, "Guidance context changed", code="stale_context")
    result.metrics["context_resolution_ms"] = round((time.perf_counter() - context_started) * 1000, 3)
    result.metrics["deterministic_readiness"] = True
    result.metrics["clarification_count"] = len(result.clarification)
    result.metrics["context_reused"] = False
    if external_inputs and request.mode == OperationMode.ADVISORY and result.readiness == ReadinessState.READY:
        from app.feedback import LearningActor, departments
        from app.learning import active_scoped_policy, preferred_reference

        # Apply preference only to evidence already authorized by the task. This path
        # uses explicit or configured Phase 6 task resolution and never promotes task associations.
        options = {(item["source_id"], item["source_version"]) for item in result.evidence
                   if isinstance(item.get("source_id"), int) and isinstance(item.get("source_version"), int)}
        fields = db.get(TaskDefinitionVersion, work.task_version_id).input_schema_json or []
        contexts = {field["type"]: work.task_inputs_json.get(field["key"]) for field in fields
                    if field.get("type") in {"brand", "product"}}
        product_id = contexts.get("product", request.product_id)
        brand = contexts.get("brand", request.brand)
        product = db.query(Product).filter_by(id=product_id, tenant_id=tenant_id).first() if product_id else None
        if product is not None:
            product_id, brand = product.id, product.brand
        actor_departments = departments(db, tenant_id, user.id)
        if len(actor_departments) <= 1 and (product_id is None or product is not None):
            learning_actor = LearningActor(user, tenant_id)
            learning_scope = {
                "task_id": work.task_definition_id, "task_version_id": work.task_version_id,
                "role_id": work.performing_role_id, "modality": work.work_type,
                "department_id": actor_departments[0] if actor_departments else None,
                "brand": brand.casefold() if isinstance(brand, str) and brand else None, "product_id": product_id,
            }
            if options:
                preferred = preferred_reference(db, learning_actor, learning_scope, options)
                if preferred is not None:
                    identity, checksum = preferred
                    result.metrics["learning_reference"] = identity
                    result.context_fingerprint = evidence_fingerprint([result.context_fingerprint, checksum])
            for policy_kind, metric_key, target_key in (
                ("guidance_priority_policy", "learning_guidance_preference", "preference_key"),
                ("clarification_policy", "learning_clarification", "clarification_id"),
                ("workflow_variant_preference", "learning_workflow_variant", "workflow_variant_id"),
            ):
                active = active_scoped_policy(db, learning_actor, learning_scope, policy_kind)
                if active is not None:
                    target, checksum, _version = active
                    result.metrics[metric_key] = target[target_key]
                    result.context_fingerprint = evidence_fingerprint([result.context_fingerprint, checksum])
    if invoke_provider and request.mode == OperationMode.REQUESTED_REVIEW and result.readiness == ReadinessState.READY:
        try:
            evaluations = _evaluate_submission(
                db, user=user, submission=work, tenant_id=tenant_id, release_read_context=external_inputs,
            )
        except EvaluationFailure as exc:
            _record_failure(result, exc)
        else:
            result.provider_status = "completed"
            result.metrics["context_reused"] = True
            _record_findings(result, [event for event, _ in evaluations])
    # Individual resource authorization audits are the only writes for these modes.
    if commit:
        db.commit()
    return _finish_result(result, started)


def _finish_result(result: IntelligenceResult, started: float) -> IntelligenceResult:
    result.metrics["operation_mode"] = result.operation.mode.value
    result.metrics["persistence"] = result.persistence
    for key in ("inference_call_count", "retrieval_calls"):
        result.metrics.setdefault(key, sum(
            entry[key] or 0 for entry in result.metrics.get("evaluations", [])
        ))
    result.metrics["total_ms"] = round((time.perf_counter() - started) * 1000, 3)
    return result


def _record_failure(result: IntelligenceResult, error: EvaluationFailure | CopywritingEvaluationFailure) -> None:
    result.error = error.reason
    result.provider_status = "unavailable" if error.provider_failure else "invalid_result"
    if error.provider_failure:
        result.uncertainty.append("The evaluation provider was unavailable.")
        result.readiness = ReadinessState.PROVIDER_UNAVAILABLE
    result.metrics.update(getattr(error, "instrumentation", None) or {})
