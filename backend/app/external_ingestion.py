"""Versioned external work intake and fresh, deterministic readiness."""

from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
from time import perf_counter
from typing import Annotated, Literal, TypeVar
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Path, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from app.config import settings
from app.evaluations import EvaluationFailure
from app.external_applications import Admin, Database, TenantId, _application, _audit, _commit, integration_principal
from app.external_authorization import ExternalPrincipal, IntegrationScope, owned_ingestion_artifact
from app.external_work_contract import (
    INGESTION_PATH, MAX_ENVELOPE_BYTES, ReferenceVersion, WorkEnvelope, WorkIssue, WorkReceiptResult,
    _IDENTIFIER_PATTERN,
)
from app.intelligence import _load_text_artifact, _load_verified_image_file, _run_work_as_user
from app.intelligence_contracts import IntelligenceError, IntelligenceResult, OperationMode, ReadinessState, WorkRequest
from app.models import ExternalWorkOperation, ExternalWorkReceipt, TaskDefinition, utc_now
from app.schemas import StrictInput
from app.task_definitions import _current_version

router = APIRouter(prefix="/api", tags=["External work"])
logger = logging.getLogger("kalai.ingestion")
OperationId = Annotated[str, Path(pattern=_IDENTIFIER_PATTERN)]


class TaskBinding(StrictInput):
    task_definition_id: UUID


@router.put("/external-applications/{app_id}/work-operations/{operation_id}")
def bind_operation(app_id: UUID, operation_id: OperationId, payload: TaskBinding, actor: Admin, tenant_id: TenantId, db: Database):
    application = _application(db, tenant_id, app_id, lock=True)
    definition = db.query(TaskDefinition).filter_by(
        id=str(payload.task_definition_id), tenant_id=tenant_id, scope="tenant", is_active=True,
    ).first()
    if definition is None or _current_version(db, definition.id) is None:
        raise HTTPException(404, "Published task unavailable")
    binding = db.get(ExternalWorkOperation, (application.id, operation_id))
    if binding is None:
        binding = ExternalWorkOperation(application_id=application.id, tenant_id=tenant_id, operation_id=operation_id)
        db.add(binding)
    binding.task_definition_id = definition.id
    binding.updated_by_user_id = actor.id
    _audit(db, actor, application, "external_work_operation_bound")
    _commit(db)
    return {"operation_id": operation_id, "task_definition_id": definition.id}


@router.get("/external-applications/{app_id}/work-operations/{operation_id}")
def get_operation(app_id: UUID, operation_id: OperationId, actor: Admin, tenant_id: TenantId, db: Database):
    application = _application(db, tenant_id, app_id)
    binding = db.get(ExternalWorkOperation, (application.id, operation_id))
    if binding is None:
        raise HTTPException(404, "Operation mapping unavailable")
    return {"operation_id": operation_id, "task_definition_id": binding.task_definition_id}


@router.delete("/external-applications/{app_id}/work-operations/{operation_id}", status_code=204)
def unbind_operation(app_id: UUID, operation_id: OperationId, actor: Admin, tenant_id: TenantId, db: Database):
    application = _application(db, tenant_id, app_id, lock=True)
    binding = db.get(ExternalWorkOperation, (application.id, operation_id))
    if binding is not None:
        db.delete(binding)
        _audit(db, actor, application, "external_work_operation_unbound")
    _commit(db)


def _validated_content(db: Session, principal: ExternalPrincipal, envelope: WorkEnvelope) -> tuple[str | None, str | None]:
    if envelope.artifact_id is None:
        return envelope.content_text, None
    if envelope.artifact_id != principal.artifact_id:
        raise IntelligenceError(404, "Artifact unavailable", code="artifact_unavailable")
    artifact = owned_ingestion_artifact(db, principal.user, principal.tenant_id, envelope.artifact_id)
    if artifact.checksum != principal.artifact_checksum:
        raise IntelligenceError(404, "Artifact unavailable", code="artifact_unavailable")
    if artifact.size_bytes > min(settings.MAX_FILE_SIZE, 50 * 1024 * 1024):
        raise IntelligenceError(413, "Artifact exceeds the upload limit", code="artifact_too_large")
    if envelope.modality == "text" and artifact.content_type == "text/markdown":
        return _load_text_artifact(db, principal.user, principal.tenant_id, artifact.id), artifact.checksum
    if envelope.modality == "image" and artifact.content_type in {"image/png", "image/jpeg"}:
        try:
            _load_verified_image_file(
                db, file_id=artifact.id, user=principal.user, tenant_id=principal.tenant_id, for_review=False,
            )
        except EvaluationFailure as exc:
            code = 503 if exc.provider_failure else 409
            raise IntelligenceError(code, "Artifact could not be verified", code="artifact_invalid") from exc
        return None, artifact.checksum
    raise IntelligenceError(422, "Artifact modality does not match", code="artifact_modality")


def resolve_external_work(
    db: Session, principal: ExternalPrincipal, envelope: WorkEnvelope, content_text: str | None,
    *, mode: OperationMode = OperationMode.READINESS, invoke_provider: bool = True,
    expected_context_fingerprint: str | None = None,
) -> tuple[Literal["explicit", "mapped", "missing", "ambiguous"], IntelligenceResult | None]:
    explicit = str(envelope.task_definition_id) if envelope.task_definition_id else None
    binding = db.query(ExternalWorkOperation).filter_by(
        application_id=principal.application_id, tenant_id=principal.tenant_id, operation_id=envelope.operation_id,
    ).first()
    mapped = binding.task_definition_id if binding else None
    if explicit and mapped and explicit != mapped:
        return "ambiguous", None
    task_id = explicit or mapped
    if task_id is None:
        return "missing", None
    try:
        result = _run_work_as_user(
            db, principal.user, principal.tenant_id, WorkRequest(
                task_definition_id=task_id, mode=mode.value, modality=envelope.modality, content_text=content_text,
                artifact_id=envelope.artifact_id if envelope.modality == "image" else None, inputs=envelope.attributes,
            ),
            external_inputs=True, commit=False, invoke_provider=invoke_provider,
            expected_context_fingerprint=expected_context_fingerprint,
        )
    except IntelligenceError as exc:
        if exc.code == "stale_context":
            raise
        if exc.code == "ambiguous_role":
            return "ambiguous", None
        if exc.status_code in {403, 404, 409}:
            raise IntelligenceError(404, "Task unavailable", code="task_unavailable") from None
        raise
    return "explicit" if explicit else "mapped", result


def _payload_fingerprint(envelope: WorkEnvelope, artifact_checksum: str | None) -> str:
    payload = envelope.model_dump(mode="json", exclude={"idempotency_key", "correlation_id"})
    if envelope.source_at:
        payload["source_at"] = envelope.source_at.astimezone(timezone.utc).isoformat()
    payload["artifact_checksum"] = artifact_checksum
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    key = settings.SECRET_KEY.encode()
    return hmac.new(key, b"external-work-v1\0" + encoded, hashlib.sha256).hexdigest()


def _save_receipt(
    db: Session, principal: ExternalPrincipal, envelope: WorkEnvelope, fingerprint: str,
    result: WorkReceiptResult, context_fingerprint: str | None,
) -> Literal["created", "reused"]:
    owner = {
        "tenant_id": principal.tenant_id, "application_id": principal.application_id,
        "mapping_id": principal.mapping_id, "operation_id": envelope.operation_id,
    }
    revision = {"work_id": envelope.work_id, "work_revision": envelope.work_revision}
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else postgres_insert
    inserted = db.execute(insert(ExternalWorkReceipt).values(
        **owner, **revision, id=result.ingestion_id, employee_id=principal.user.id,
        idempotency_key=envelope.idempotency_key, payload_fingerprint=fingerprint,
        source_at=envelope.source_at, created_at=utc_now(), initial_status=result.readiness.value,
        initial_context={
            "task_definition_id": result.task_definition_id, "task_version_id": result.task_version_id,
            "context_fingerprint": context_fingerprint,
            "evidence": [item.model_dump() for item in result.evidence],
            "upstream": [item.model_dump() for item in result.upstream],
        },
    ).on_conflict_do_nothing().returning(ExternalWorkReceipt.id)).scalar_one_or_none()
    if inserted is not None:
        return "created"
    receipt = db.query(ExternalWorkReceipt).filter_by(**owner, **revision).first()
    if (
        receipt is None or receipt.idempotency_key != envelope.idempotency_key
        or not hmac.compare_digest(receipt.payload_fingerprint, fingerprint)
    ):
        raise IntelligenceError(409, "Work revision or retry key conflicts", code="revision_conflict")
    result.ingestion_id = receipt.id
    return "reused"


def _issues(result: IntelligenceResult) -> list[WorkIssue]:
    # Include configured prerequisite names, but omit raw validation reasons and permission diagnostics.
    fields = {item["key"] for item in result.prerequisites if item["kind"] in {"field", "missing_field", "artifact"}}
    fields.add("content")
    actions = {
        ReadinessState.MISSING_PREREQUISITE: "Complete the configured prerequisite.",
        ReadinessState.MISSING_UPSTREAM_WORK: "Ask an authorized task administrator to resolve the upstream requirement.",
        ReadinessState.UNAUTHORIZED_UPSTREAM_WORK: "Request access through an authorized administrator.",
        ReadinessState.CONFLICTING_INFORMATION: "Ask an authorized task administrator to reconcile the conflicting information.",
        ReadinessState.STALE_INFORMATION: "Ask an authorized task administrator to verify current information.",
        ReadinessState.CLARIFICATION_REQUIRED: "Ask the authorized task or handoff owner for the missing information.",
    }
    return [
        WorkIssue(state=item.state, field=item.requirement_id if item.requirement_id in fields else None, action=actions[item.state])
        for item in result.issues if item.state in actions
    ]


def _ingest(db: Session, principal: ExternalPrincipal, envelope: WorkEnvelope) -> tuple[WorkReceiptResult, dict]:
    if principal.user is None or principal.mapping_id is None or IntegrationScope.INGESTION not in principal.scopes:
        raise IntelligenceError(403, "Integration access denied")
    content, checksum = _validated_content(db, principal, envelope)
    resolution, intelligence = resolve_external_work(db, principal, envelope, content)
    result = WorkReceiptResult(
        ingestion_id=str(uuid4()), work_id=envelope.work_id, work_revision=envelope.work_revision,
        operation_id=envelope.operation_id, correlation_id=envelope.correlation_id,
        readiness=intelligence.readiness if intelligence else ReadinessState.CLARIFICATION_REQUIRED,
        task_resolution=resolution,
        task_definition_id=intelligence.operation.task_definition_id if intelligence else None,
        task_version_id=intelligence.operation.task_version_id if intelligence else None,
        issues=_issues(intelligence) if intelligence else [WorkIssue(
            state=ReadinessState.CLARIFICATION_REQUIRED, field="task_definition_id",
            action="Confirm the applicable published task and performing role with a tenant administrator.",
        )],
        evidence=[ReferenceVersion(reference_id=item["source_id"], version=item["source_version"]) for item in intelligence.evidence] if intelligence else [],
        upstream=[ReferenceVersion(reference_id=item["reference_id"], version=item["version"]) for item in intelligence.upstream] if intelligence else [],
        idempotency="created",
    )
    result.idempotency = _save_receipt(
        db, principal, envelope, _payload_fingerprint(envelope, checksum),
        result, intelligence.context_fingerprint if intelligence else None,
    )
    db.commit()
    return result, intelligence.metrics if intelligence else {"clarification_count": 1}


Envelope = TypeVar("Envelope", bound=BaseModel)


async def read_external_json(
    request: Request, model: type[Envelope], *, max_bytes: int = MAX_ENVELOPE_BYTES,
) -> Envelope:
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise IntelligenceError(415, "Expected application/json", code="unsupported_media_type")
    payload = bytearray()
    try:
        async for chunk in request.stream():
            if len(payload) + len(chunk) > max_bytes:
                raise IntelligenceError(413, "Work envelope is too large", code="payload_too_large")
            payload.extend(chunk)
        return model.model_validate_json(payload)
    except (ValidationError, RecursionError, ClientDisconnect):
        raise IntelligenceError(422, "Invalid work envelope", code="invalid_envelope") from None


@router.post(INGESTION_PATH.removeprefix("/api"), response_model=WorkReceiptResult, status_code=201)
async def ingest_work(request: Request, db: Database):
    started = perf_counter()
    classification = "internal_error"
    result = None
    metrics = {}
    headers = {"Cache-Control": "no-store"}
    try:
        principal = await run_in_threadpool(integration_principal, request, db, IntegrationScope.INGESTION)
        envelope = await read_external_json(request, WorkEnvelope)
        result, metrics = await run_in_threadpool(_ingest, db, principal, envelope)
        classification = "accepted"
        return JSONResponse(result.model_dump(mode="json"), 201 if result.idempotency == "created" else 200, headers=headers)
    except (IntelligenceError, HTTPException) as exc:
        await run_in_threadpool(db.rollback)
        status = exc.status_code
        classification = getattr(exc, "code", None) or {
            401: "authentication_denied", 403: "authorization_denied", 404: "resource_unavailable",
            413: "content_too_large", 429: "rate_limited", 503: "storage_unavailable",
        }.get(status, "validation_failed")
        if status == 401:
            headers["WWW-Authenticate"] = "Bearer"
        headers.update(getattr(exc, "headers", None) or {})
        return JSONResponse({"error": classification}, status, headers=headers)
    finally:
        logger.info(
            "external_ingestion received=1 outcome=%s readiness=%s clarification_count=%d "
            "context_ms=%s retrieval_calls=%s provider_calls=%s persistence=%s elapsed_ms=%.3f",
            classification, result.readiness if result else None,
            metrics.get("clarification_count", 0),
            metrics.get("context_resolution_ms"), metrics.get("retrieval_calls", 0),
            metrics.get("inference_call_count", 0), result.idempotency if result else "none",
            (perf_counter() - started) * 1000,
        )
