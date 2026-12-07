"""Server-side work events, with short transactions around shared admission."""

import hashlib
import hmac
import json
import logging
from time import perf_counter, time
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.audit import create_audit_log
from app.department_authorization import authorize_reference_document
from app.external_applications import Database, integration_principal
from app.external_authorization import ExternalPrincipal, IntegrationScope, _utc
from app.external_guidance import _execute_guidance, validate_receipted_work
from app.external_ingestion import read_external_json, resolve_external_work
from app.external_work_contract import (
    MAX_GUIDANCE_BYTES, PASSIVE_PATH, GuidanceRequest, GuidanceResult, HostFeedback, HostFeedbackResult,
    PassiveEvent, PassiveFinding, PassiveResult,
)
from app.intelligence_contracts import IntelligenceError, OperationMode, ReadinessState
from app.models import (
    ExternalWorkReceipt, HostFeedbackEvent, Membership, PassiveGuidanceBudget, PassiveGuidanceState,
    ReferenceDocument, Tenant,
)

router = APIRouter(tags=["Passive guidance"])
logger = logging.getLogger("kalai.passive")
PASSIVE_SCOPE = frozenset({IntegrationScope.PASSIVE})
PASSIVE_AI_SCOPES = PASSIVE_SCOPE | {IntegrationScope.PASSIVE_AI}
STATE_SECONDS = 24 * 3600
LEASE_SECONDS = 600


def _key(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(settings.SECRET_KEY.encode(), b"passive-guidance-v1\0" + encoded, hashlib.sha256).hexdigest()


def _lock_application(db: Session, principal: ExternalPrincipal, now: int) -> PassiveGuidanceBudget:
    # A write obtains the SQLite writer lock or the PostgreSQL row lock. Both
    # workers then read the same budget and stream state until this transaction ends.
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else postgres_insert
    table = PassiveGuidanceBudget.__table__
    statement = insert(table).values(
        application_id=principal.application_id, tenant_id=principal.tenant_id, window=now // 3600, claimed=0,
    )
    db.execute(statement.on_conflict_do_update(
        index_elements=[table.c.application_id], set_={"claimed": table.c.claimed},
    ))
    budget = db.get(PassiveGuidanceBudget, principal.application_id, populate_existing=True)
    if budget.window < now // 3600:
        budget.window, budget.claimed = now // 3600, 0
    return budget


def _source_stamps(db: Session, principal: ExternalPrincipal, role: str, versions: list) -> list | None:
    stamps = []
    for ref_id, version in versions:
        document = db.query(ReferenceDocument).filter_by(
            tenant_id=principal.tenant_id, id=ref_id, version=version, approval_status="approved",
        ).populate_existing().first()
        if document is None:
            return None
        permission = authorize_reference_document(
            db, user=principal.user, tenant_id=principal.tenant_id, document=document,
            operation="evaluate", requested_subrole=role,
        )
        if not permission.allowed:
            return None
        stamps.append([ref_id, version, permission.permission_revision])
    return stamps


def _has_newer_receipt(db: Session, receipt: ExternalWorkReceipt) -> bool:
    return db.query(ExternalWorkReceipt.id).filter_by(
        application_id=receipt.application_id, tenant_id=receipt.tenant_id, mapping_id=receipt.mapping_id,
        employee_id=receipt.employee_id, operation_id=receipt.operation_id, work_id=receipt.work_id,
    ).filter(ExternalWorkReceipt.created_at > receipt.created_at).first() is not None


def _project_findings(
    guidance: GuidanceResult, state: dict, channel: str, stream_key: str, *, refresh: bool = False,
) -> list[PassiveFinding]:
    previous = set(state.get(channel, []))
    dismissed = set(state.get("dismissed", []))
    by_id = {
        _key([stream_key, channel, item.category, item.field, item.requirement]): item
        for item in guidance.findings[:64]
    }
    state[channel] = sorted(by_id)
    findings = [
        PassiveFinding(finding_id=identity, state="resolved") for identity in sorted(previous - by_id.keys())
    ]
    for identity, item in by_id.items():
        if identity in dismissed:
            findings.append(PassiveFinding(finding_id=identity, state="dismissed"))
        elif identity in previous and not refresh:
            findings.append(PassiveFinding(finding_id=identity, state="applicable"))
        else:
            findings.append(PassiveFinding(finding_id=identity, state="new", guidance=item))
    return findings


def _detect_delivery(result: PassiveResult) -> None:
    if result.clarification:
        result.delivery = "clarification"
    elif result.issues:
        result.delivery = "attention"
    elif any(item.state == "new" for item in result.findings):
        result.delivery = "suggestion"


def _event(db: Session, request: Request, event: PassiveEvent, metrics: dict) -> PassiveResult:
    principal = integration_principal(request, db, PASSIVE_SCOPE)
    payload = GuidanceRequest(
        version="1", guidance_id=event.event_id, ingestion_id=event.ingestion_id,
        mode="advisory", work=event.work,
    )
    receipt, content = validate_receipted_work(db, principal, payload)
    created_at = _utc(receipt.created_at).isoformat()
    original_context = receipt.initial_context["context_fingerprint"]
    baseline = _execute_guidance(db, request, principal, payload, content, original_context, {})
    result = PassiveResult(
        event_id=event.event_id, sequence=event.sequence, ingestion_id=baseline.ingestion_id,
        work_id=baseline.work_id, work_revision=baseline.work_revision, operation_id=baseline.operation_id,
        correlation_id=baseline.correlation_id, status="processed", readiness=baseline.readiness,
        material_change=False, context_revision=baseline.context_revision,
    )
    now = int(time())
    if event.occurred_at is not None and not now - STATE_SECONDS <= event.occurred_at.timestamp() <= now + 300:
        result.status, result.reason = "stale", "expired"
        result.context_revision = None
        return result
    wants_ai = event.assistance == "ai"
    can_ai = IntegrationScope.PASSIVE_AI in principal.scopes
    evaluate_context = None
    if can_ai and baseline.context_sufficient:
        _, evaluate_context = resolve_external_work(
            db, principal, event.work, content, mode=OperationMode.REQUESTED_REVIEW, invoke_provider=False,
        )
    ai_ready = evaluate_context is not None and evaluate_context.readiness == ReadinessState.READY
    result.ai_eligible = wants_ai and ai_ready
    stream_key = _key([principal.tenant_id, principal.application_id, principal.mapping_id,
                       event.work.operation_id, event.work.work_id])
    material = baseline.context_revision
    opportunity = _key([material, evaluate_context.context_fingerprint]) if ai_ready else None
    event_key = _key([event.event_id, event.kind, event.assistance, baseline.ingestion_id, sorted(event.dismiss)])

    budget = _lock_application(db, principal, now)
    principal = integration_principal(request, db, PASSIVE_SCOPE, count_request=False)
    db.query(PassiveGuidanceState).filter(
        PassiveGuidanceState.application_id == principal.application_id, PassiveGuidanceState.expires_at <= now,
    ).delete(synchronize_session=False)
    record = db.get(PassiveGuidanceState, stream_key, populate_existing=True)
    state = dict(record.state) if record is not None else {}
    obsolete = created_at < state.get("receipt_time", "") or _has_newer_receipt(db, receipt)
    if obsolete or event.sequence < state.get("sequence", 0):
        result.status = "stale"
        result.reason = "obsolete_revision" if obsolete else "out_of_order"
        result.context_revision = None
        db.commit()
        return result
    if event.sequence == state.get("sequence"):
        if event_key != state["event_key"]:
            raise IntelligenceError(409, "Event sequence conflicts", code="event_conflict")
        result.status, result.reason = "suppressed", "duplicate"
        db.commit()
        return result
    event_identity = _key(event.event_id)
    if state.get("event_id") == event_identity:
        raise IntelligenceError(409, "Event identity conflicts", code="event_conflict")
    result.material_change = material != state.get("material")
    prior_sources = state.get("sources", [])
    invalid_ai = bool(state.get("completed")) and (
        not ai_ready or IntegrationScope.PASSIVE_AI not in principal.scopes
        or state["completed"] != opportunity
        or _source_stamps(db, principal, evaluate_context.operation.role_ids[0], [stamp[:2] for stamp in prior_sources])
        != prior_sources
    )
    if result.material_change:
        state["dismissed"] = []
        state["saved_at"] = now if event.kind == "saved" else 0
    if result.material_change or invalid_ai:
        result.findings.extend(
            PassiveFinding(finding_id=identity, state="superseded") for identity in state.get("ai", [])
        )
        state["dismissed"] = sorted(set(state.get("dismissed", [])) - set(state.get("ai", [])))
        state["ai"] = []
        state.update(completed=None, sources=[])
    state.update(sequence=event.sequence, event_key=event_key, event_id=event_identity, receipt_time=created_at, material=material)
    if record is None:
        record = PassiveGuidanceState(
            stream_key=stream_key, application_id=principal.application_id, tenant_id=principal.tenant_id,
        )
        db.add(record)
    record.expires_at = now + STATE_SECONDS
    if event.kind == "dismiss":
        active = set(state.get("deterministic", [])) | set(state.get("ai", []))
        accepted = sorted(active.intersection(event.dismiss))
        state["dismissed"] = sorted(set(state.get("dismissed", [])) | set(accepted))
        result.findings.extend(PassiveFinding(finding_id=identity, state="dismissed") for identity in accepted)
    else:
        result.findings.extend(_project_findings(baseline, state, "deterministic", stream_key, refresh=result.material_change))
        issues = _key([material, [item.model_dump() for item in baseline.issues],
                       [item.model_dump() for item in baseline.clarification]])
        if state.get("notices") != issues:
            result.issues = baseline.issues
            result.clarification = baseline.clarification
            state["notices"] = issues

    claim = None
    if wants_ai:
        can_ai = IntegrationScope.PASSIVE_AI in principal.scopes
        result.ai_eligible = bool(ai_ready and can_ai)
        result.provider_status = "blocked"
        if not can_ai:
            result.reason = "ai_disabled"
        elif not ai_ready:
            result.reason = "prerequisite"
        elif state.get("lease_until", 0) > now:
            result.reason = "in_progress"
        elif state.get("completed") == opportunity:
            result.reason = "unchanged"
            metrics["reused"] = True
        elif now < state.get("saved_at", 0) + settings.PASSIVE_DEBOUNCE_SECONDS:
            result.reason = "debounce"
        elif now < state.get("ai_at", 0) + settings.PASSIVE_AI_COOLDOWN_SECONDS:
            result.reason = "cooldown"
        elif budget.claimed >= settings.PASSIVE_AI_PER_APP_HOUR:
            result.reason = "budget_exhausted"
        else:
            claim = str(uuid4())
            state.update(claim=claim, lease_until=now + LEASE_SECONDS, ai_at=now)
            budget.claimed += 1
            metrics["budget_consumed"] = 1
        if result.reason in {"in_progress", "debounce", "cooldown", "budget_exhausted"}:
            result.status, result.retry = "deferred", "new_checkpoint"
        elif result.reason != "none":
            result.status = "suppressed"
    elif event.kind != "dismiss" and not result.material_change:
        result.status, result.reason = "suppressed", "unchanged"
    record.state = state
    db.commit()
    _detect_delivery(result)
    if claim is not None:
        return _complete_ai(db, request, payload, principal, result, stream_key, claim,
                            opportunity, evaluate_context.operation.role_ids[0],
                            evaluate_context.context_fingerprint, original_context, metrics)
    return result


def _complete_ai(
    db: Session, request: Request, payload: GuidanceRequest, principal: ExternalPrincipal, result: PassiveResult,
    stream_key: str, claim: str, opportunity: str, role: str, review_context: str, original_context: str | None,
    metrics: dict,
) -> PassiveResult:
    principal = integration_principal(request, db, PASSIVE_AI_SCOPES, count_request=False)
    receipt, content = validate_receipted_work(db, principal, payload)
    advisory = None
    try:
        if not _has_newer_receipt(db, receipt):
            advisory = _execute_guidance(
                db, request, principal, payload.model_copy(update={"assistance": "ai"}), content, original_context, metrics,
                required_scopes=PASSIVE_AI_SCOPES, expected_review_context=review_context,
            )
    except IntelligenceError as exc:
        if exc.code != "stale_context":
            raise
        db.rollback()
    result.provider_calls = metrics.get("inference_call_count", 0)
    result.provider_status = advisory.provider_status if advisory else "blocked"
    _lock_application(db, principal, int(time()))
    principal = integration_principal(request, db, PASSIVE_AI_SCOPES, count_request=False)
    record = db.get(PassiveGuidanceState, stream_key, populate_existing=True)
    state = dict(record.state) if record is not None else {}
    owns_claim = state.get("claim") == claim
    if owns_claim:
        state.update(claim=None, lease_until=0)
    sources = None
    if advisory and advisory.provider_status == "completed":
        sources = _source_stamps(db, principal, role, sorted({
            (item.reference_id, item.version) for item in advisory.evidence + advisory.upstream
        }))
    if not owns_claim or state.get("sequence") != result.sequence or not advisory or _has_newer_receipt(db, receipt) or (
        advisory.provider_status == "completed" and sources is None
    ):
        result.status, result.reason = "stale", "context_changed"
        result.delivery, result.context_revision = "silent", None
        result.findings, result.issues, result.clarification = [], [], []
    elif advisory.provider_status != "completed":
        result.status, result.reason, result.retry = "deferred", "provider_failure", "new_checkpoint"
        result.readiness = advisory.readiness
    else:
        state.update(completed=opportunity, sources=sources)
        result.findings.extend(_project_findings(advisory, state, "ai", stream_key, refresh=True))
        result.clarification = advisory.clarification
        _detect_delivery(result)
    if owns_claim:
        record.state = state
    db.commit()
    return result


def _host_feedback(db: Session, request: Request, payload: HostFeedback) -> HostFeedbackResult:
    principal = integration_principal(request, db, PASSIVE_SCOPE)
    if principal.user is None or principal.mapping_id is None:
        raise IntelligenceError(403, "Integration access denied")

    from app.feedback import policies
    policy, learning_settings = policies(db, principal.tenant_id)
    if (
        not policy or not policy.enabled or not learning_settings.get("enabled")
        or not learning_settings.get("submitted_work_enabled") or not learning_settings.get("notice_delivered")
        or principal.user.id not in learning_settings.get("employee_ids", [])
    ):
        raise IntelligenceError(403, "Host feedback processing is disabled")

    receipt = db.query(ExternalWorkReceipt).filter_by(
        id=str(payload.ingestion_id), tenant_id=principal.tenant_id,
        application_id=principal.application_id, mapping_id=principal.mapping_id,
        employee_id=principal.user.id, work_id=payload.work_id,
        work_revision=payload.work_revision, operation_id=payload.operation_id,
    ).populate_existing().first()
    if receipt is None or _has_newer_receipt(db, receipt):
        raise IntelligenceError(404, "Exact host work receipt unavailable")
    if payload.occurred_at is not None:
        occurred = payload.occurred_at.timestamp()
        now = time()
        if not now - STATE_SECONDS <= occurred <= now + 300:
            raise IntelligenceError(409, "Host feedback is stale")

    stream_key = _key([
        principal.tenant_id, principal.application_id, principal.mapping_id,
        payload.operation_id, payload.work_id,
    ])
    record = db.get(PassiveGuidanceState, stream_key, populate_existing=True)
    state = dict(record.state) if record is not None else {}
    if payload.sequence < state.get("sequence", 0):
        raise IntelligenceError(409, "Host feedback sequence is out of order")
    if state.get("event_id") != _key(payload.guidance_event_id):
        raise IntelligenceError(404, "Host guidance event unavailable")
    active_findings = set(state.get("deterministic", [])) | set(state.get("ai", [])) | set(state.get("dismissed", []))
    if payload.finding_id not in active_findings:
        raise IntelligenceError(404, "Exact host finding unavailable")

    from app.models import TaskDefinition, TaskDefinitionVersion, TaskVersionRole

    context = receipt.initial_context or {}
    task_id = context.get("task_definition_id")
    task_version_id = context.get("task_version_id")
    membership = db.query(Membership).filter_by(
        tenant_id=principal.tenant_id, user_id=principal.user.id,
    ).populate_existing().first()
    subroles = membership.subroles or [] if membership else []
    if len(subroles) != 1 or not task_id or not task_version_id:
        raise IntelligenceError(409, "Ambiguous or unresolved host task or role attribution", code="event_conflict")
    role_id = subroles[0]
    task_valid = db.query(TaskDefinition.id).join(
        TaskDefinitionVersion, TaskDefinitionVersion.task_definition_id == TaskDefinition.id,
    ).join(
        TaskVersionRole, TaskVersionRole.task_version_id == TaskDefinitionVersion.id,
    ).filter(
        TaskDefinition.id == task_id, TaskDefinition.tenant_id == principal.tenant_id,
        TaskDefinition.is_active.is_(True), TaskDefinitionVersion.id == task_version_id,
        TaskDefinitionVersion.is_current.is_(True), TaskDefinitionVersion.is_published.is_(True),
        TaskVersionRole.professional_role_id == role_id,
    ).first()
    if task_valid is None:
        raise IntelligenceError(404, "Host task or role authorization is unavailable")
    encoded = json.dumps({
        "tenant_id": principal.tenant_id,
        "application_id": principal.application_id,
        "credential_id": principal.credential_id,
        "mapping_id": principal.mapping_id,
        "actor_id": principal.user.id,
        "receipt_id": str(receipt.id),
        "work_id": payload.work_id,
        "work_revision": payload.work_revision,
        "operation_id": payload.operation_id,
        "task_definition_id": context.get("task_definition_id"),
        "task_version_id": context.get("task_version_id"),
        "role_id": role_id,
        "guidance_event_id": payload.guidance_event_id,
        "finding_id": payload.finding_id,
        "kind": payload.kind,
        "sequence": payload.sequence,
    }, sort_keys=True, separators=(",", ":")).encode()
    fingerprint = hmac.new(settings.SECRET_KEY.encode(), b"host-feedback-v1\0" + encoded, hashlib.sha256).hexdigest()
    prior = db.query(HostFeedbackEvent).filter_by(
        tenant_id=principal.tenant_id, fingerprint=fingerprint,
    ).first()
    if prior is not None:
        db.commit()
        return HostFeedbackResult(feedback_id=prior.id, reused=True, kind=payload.kind)
    conflict = db.query(HostFeedbackEvent).filter_by(
        tenant_id=principal.tenant_id, receipt_id=receipt.id,
        guidance_event_id=payload.guidance_event_id, finding_id=payload.finding_id,
    ).first()
    if conflict is not None:
        raise IntelligenceError(409, "Conflicting host feedback for guidance event", code="event_conflict")

    row = HostFeedbackEvent(
        id=str(uuid4()), tenant_id=principal.tenant_id, application_id=principal.application_id,
        credential_id=principal.credential_id, mapping_id=principal.mapping_id, actor_id=principal.user.id,
        receipt_id=receipt.id, work_id=payload.work_id, work_revision=payload.work_revision,
        operation_id=payload.operation_id, task_definition_id=context.get("task_definition_id"),
        task_version_id=context.get("task_version_id"), role_id=role_id,
        guidance_event_id=payload.guidance_event_id, finding_id=payload.finding_id,
        kind=payload.kind, fingerprint=fingerprint,
        provenance={
            "credential_id": principal.credential_id,
            "mapping_id": principal.mapping_id,
            "notice_version": learning_settings.get("notice_version"),
            "policy_revision": policy.revision,
            "task_definition_id": context.get("task_definition_id"),
            "task_version_id": context.get("task_version_id"),
            "role_id": role_id,
            "sequence": payload.sequence,
        },
    )
    db.add(row)
    state["sequence"] = payload.sequence
    record.state = state
    create_audit_log(
        db, actor_user=principal.user, tenant=db.get(Tenant, principal.tenant_id),
        action="learning_host_feedback_recorded", resource_type="host_feedback",
        resource_id=row.id, outcome="recorded",
        details={"kind": payload.kind, "finding_id": payload.finding_id, "work_revision": payload.work_revision},
        commit=False,
    )
    db.commit()
    return HostFeedbackResult(feedback_id=row.id, reused=False, kind=payload.kind)


@router.post("/api/integrations/v1/host-feedback", response_model=HostFeedbackResult)
async def submit_host_feedback(request: Request, db: Database):
    headers = {"Cache-Control": "no-store"}
    try:
        payload = await read_external_json(request, HostFeedback, max_bytes=MAX_GUIDANCE_BYTES)
        result = await run_in_threadpool(_host_feedback, db, request, payload)
        return JSONResponse(result.model_dump(mode="json"), headers=headers)
    except (IntelligenceError, HTTPException) as exc:
        await run_in_threadpool(db.rollback)
        outcome = getattr(exc, "code", None) or {
            401: "authentication_denied", 403: "authorization_denied",
            404: "resource_unavailable", 409: "conflict", 429: "rate_limited",
        }.get(exc.status_code, "validation_failed")
        headers.update(getattr(exc, "headers", None) or {})
        return JSONResponse(
            {"error": outcome, "detail": exc.detail if hasattr(exc, "detail") else None},
            exc.status_code, headers=headers,
        )


@router.post(PASSIVE_PATH, response_model=PassiveResult)
async def submit_passive_event(request: Request, db: Database):
    started = perf_counter()
    result = None
    outcome = "internal_error"
    metrics = {}
    headers = {"Cache-Control": "no-store"}
    try:
        event = await read_external_json(request, PassiveEvent, max_bytes=MAX_GUIDANCE_BYTES)
        result = await run_in_threadpool(_event, db, request, event, metrics)
        outcome = "accepted"
        return JSONResponse(result.model_dump(mode="json"), headers=headers)
    except (IntelligenceError, HTTPException) as exc:
        await run_in_threadpool(db.rollback)
        outcome = getattr(exc, "code", None) or {
            401: "authentication_denied", 403: "authorization_denied", 404: "resource_unavailable",
            429: "rate_limited", 503: "storage_unavailable",
        }.get(exc.status_code, "validation_failed")
        headers.update(getattr(exc, "headers", None) or {})
        if exc.status_code == 401:
            headers["WWW-Authenticate"] = "Bearer"
        return JSONResponse({"error": outcome}, exc.status_code, headers=headers)
    finally:
        logger.info(
            "passive_event received=1 outcome=%s status=%s reason=%s material=%s ai_eligible=%s "
            "provider_calls=%d budget_consumed=%d reused=%s delivered=%d suppressed=%d resolved=%d "
            "clarifications=%d elapsed_ms=%.3f",
            outcome, result.status if result else None, result.reason if result else None,
            result.material_change if result else None, result.ai_eligible if result else None,
            metrics.get("inference_call_count", 0), metrics.get("budget_consumed", 0), metrics.get("reused", False),
            sum(item.state == "new" for item in result.findings) if result else 0,
            sum(item.state in {"dismissed", "applicable"} for item in result.findings) if result else 0,
            sum(item.state == "resolved" for item in result.findings) if result else 0,
            len(result.clarification) if result else 0, (perf_counter() - started) * 1000,
        )
