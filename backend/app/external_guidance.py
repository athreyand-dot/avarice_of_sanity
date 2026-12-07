"""Explicit guidance over current, employee-authorized external work."""

from contextlib import contextmanager, nullcontext
import hashlib
import hmac
import logging
from threading import Lock
from time import perf_counter

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.department_authorization import authorize_reference_document
from app.external_applications import Database, integration_principal
from app.external_authorization import ExternalPrincipal, IntegrationScope
from app.external_ingestion import (
    _issues, _payload_fingerprint, _validated_content, read_external_json, resolve_external_work,
)
from app.external_work_contract import (
    GUIDANCE_PATH, MAX_GUIDANCE_BYTES, GuidanceEvidence, GuidanceFinding, GuidanceRequest,
    GuidanceResult, ReferenceVersion, WorkIssue,
)
from app.intelligence_contracts import IntelligenceError, IntelligenceResult, OperationMode, ReadinessState
from app.models import ExternalWorkReceipt, ReferenceDocument

router = APIRouter(tags=["External guidance"])
logger = logging.getLogger("kalai.guidance")
_in_flight: set[str] = set()
_flight_lock = Lock()


@contextmanager
def _provider_slot(receipt_id: str):
    # Serialize AI requests for the same receipt without retaining work or guidance.
    with _flight_lock:
        if receipt_id in _in_flight:
            raise IntelligenceError(409, "Guidance is already running", code="guidance_in_progress")
        if len(_in_flight) >= 128:
            raise IntelligenceError(429, "Guidance is busy", code="rate_limited")
        _in_flight.add(receipt_id)
    try:
        yield
    finally:
        with _flight_lock:
            _in_flight.remove(receipt_id)


def _scope(payload: GuidanceRequest) -> frozenset[IntegrationScope]:
    if payload.mode == "readiness":
        return frozenset({IntegrationScope.READINESS})
    if payload.assistance == "ai":
        return frozenset({IntegrationScope.ADVISORY, IntegrationScope.REVIEW})
    return frozenset({IntegrationScope.ADVISORY})


def _scoped_references(items: list[dict]) -> list[ReferenceVersion]:
    versions = set()
    for item in items:
        identity = item.get("reference_id", item.get("source_id"))
        version = item.get("version", item.get("source_version"))
        if isinstance(identity, int) and isinstance(version, int):
            versions.add((identity, version))
    return [ReferenceVersion(reference_id=identity, version=version) for identity, version in sorted(versions)]


def _check_review_sources(db: Session, principal: ExternalPrincipal, result: IntelligenceResult) -> None:
    """Recheck adaptively retrieved evidence that may be outside the pinned task context."""
    for reference in _scoped_references(result.evidence + result.upstream):
        document = db.query(ReferenceDocument).filter_by(
            id=reference.reference_id, version=reference.version, tenant_id=principal.tenant_id,
            approval_status="approved",
        ).first()
        if document is None or not authorize_reference_document(
            db, user=principal.user, tenant_id=principal.tenant_id, document=document,
            operation="evaluate", requested_subrole=result.operation.role_ids[0],
        ).allowed:
            raise IntelligenceError(409, "Guidance context changed", code="stale_context")


def _findings(result: IntelligenceResult) -> list[GuidanceFinding]:
    findings = [
        GuidanceFinding(
            category="configured_prerequisite", field=item["key"], explanation=item["reason"],
            recommendation=item["next_action"],
        )
        for item in result.prerequisites if item["kind"] in {"field", "missing_field", "artifact"}
    ]
    sources = {(item.reference_id, item.version) for item in _scoped_references(result.evidence)}
    for record in result.findings:
        for item in record.get("guidance", []):
            semantic = item["semantic_support_state"]
            links = [
                GuidanceEvidence(reference_id=loc["reference_id"], version=loc["version"], chunk_id=loc["chunk_id"])
                for loc in item["supporting_reference_locators"]
                if (loc["reference_id"], loc["version"]) in sources
            ] if item["locator_validation_state"] == "valid" else []
            if item["finding_type"] == "conflicting_requirements":
                category = "conflicting_evidence"
            elif semantic == "supported" and links:
                category = "evidence_supported"
            elif semantic == "unsupported":
                category = "unsupported_claim"
            elif item["finding_type"] == "suggestion":
                category = "suggested_improvement"
            else:
                category = "uncertain"
            explanation = item["finding"][:1200]
            recommendation = item["recommended_corrective_action"][:1000]
            if category in {"unsupported_claim", "uncertain", "conflicting_evidence"}:
                recommendation = "Verify the claim or requirement with an applicable, current source before acting."
            findings.append(GuidanceFinding(
                category=category, requirement=(item["applicable_requirement"][:200]
                    if item["rubric_criterion_ids"] else None),
                explanation=explanation, recommendation=recommendation or "Review the finding against the applicable requirement.",
                semantic_support="not_verified" if semantic == "supported" and not links else semantic,
                evidence=links,
            ))
    return findings


def validate_receipted_work(
    db: Session, principal: ExternalPrincipal, payload: GuidanceRequest,
) -> tuple[ExternalWorkReceipt, str | None]:
    receipt = db.query(ExternalWorkReceipt).filter_by(
        id=str(payload.ingestion_id), tenant_id=principal.tenant_id, application_id=principal.application_id,
        mapping_id=principal.mapping_id, employee_id=principal.user.id,
    ).first()
    if receipt is None:
        raise IntelligenceError(404, "Work receipt unavailable", code="receipt_unavailable")
    work = payload.work
    content, checksum = _validated_content(db, principal, work)
    if not hmac.compare_digest(receipt.payload_fingerprint, _payload_fingerprint(work, checksum)):
        raise IntelligenceError(409, "Work does not match its receipt", code="revision_conflict")
    return receipt, content


def _guidance(db: Session, request: Request, payload: GuidanceRequest, metrics: dict) -> GuidanceResult:
    principal = integration_principal(request, db, _scope(payload))
    receipt, content = validate_receipted_work(db, principal, payload)
    receipt_id = receipt.id
    original_context = receipt.initial_context["context_fingerprint"]
    admission = _provider_slot(receipt_id) if payload.assistance == "ai" else nullcontext()
    with admission:
        return _execute_guidance(db, request, principal, payload, content, original_context, metrics)


def _execute_guidance(
    db: Session, request: Request, principal: ExternalPrincipal, payload: GuidanceRequest,
    content: str | None, original_context: str | None, metrics: dict,
    *, required_scopes: frozenset[IntegrationScope] | None = None,
    expected_review_context: str | None = None,
) -> GuidanceResult:
    work = payload.work
    receipt_id = str(payload.ingestion_id)
    resolution, baseline = resolve_external_work(db, principal, work, content)
    baseline_revision = baseline.context_fingerprint if baseline else None
    mode = OperationMode.REQUESTED_REVIEW if payload.assistance == "ai" else OperationMode.ADVISORY
    result = baseline
    if payload.mode == "advisory" and baseline and baseline.readiness == ReadinessState.READY:
        if payload.assistance == "ai":
            _, result = resolve_external_work(
                db, principal, work, content, mode=mode, expected_context_fingerprint=expected_review_context,
            )
            if result:
                metrics.update(result.metrics)
                if result.metrics["inference_call_count"]:
                    db.expire_all()
                    current = integration_principal(request, db, required_scopes or _scope(payload), count_request=False)
                    if work.artifact_id is not None:
                        _validated_content(db, current, work)
                    _, check = resolve_external_work(db, current, work, content, mode=mode, invoke_provider=False)
                    _, current_baseline = resolve_external_work(db, current, work, content)
                    if (
                        not check or check.context_fingerprint != result.context_fingerprint
                        or not current_baseline or current_baseline.context_fingerprint != baseline_revision
                    ):
                        raise IntelligenceError(409, "Guidance context changed", code="stale_context")
                    _check_review_sources(db, current, result)
        else:
            _, result = resolve_external_work(db, principal, work, content, mode=mode)

    if result:
        metrics.update(result.metrics)
    revision_data = f"{receipt_id}:{payload.mode}:{payload.assistance}:{baseline_revision}:{result.context_fingerprint if result else resolution}"
    revision = hmac.new(settings.SECRET_KEY.encode(), revision_data.encode(), hashlib.sha256).hexdigest()
    issues = _issues(result) if result else [WorkIssue(
        state=ReadinessState.CLARIFICATION_REQUIRED, field="task_definition_id",
        action="Confirm the applicable published task and performing role with a tenant administrator.",
    )]
    readiness = result.readiness if result else ReadinessState.CLARIFICATION_REQUIRED
    provider_status = result.provider_status if result else "not_requested"
    if payload.assistance == "ai" and provider_status == "not_requested":
        provider_status = "blocked"
    findings = _findings(result) if result else []
    evidence = _scoped_references(result.evidence) if result else []
    if result and (preferred := result.metrics.get("learning_reference")):
        evidence.sort(key=lambda item: (item.reference_id, item.version) != preferred)
        reference_id, version = preferred
        reference = next(item for item in result.evidence if (
            item.get("source_id"), item.get("source_version")
        ) == preferred)
        title = str(reference.get("title") or f"Reference {reference_id}")[:180]
        findings.append(GuidanceFinding(
            category="suggested_improvement", field="approved_reference",
            explanation="Independent reviews found this approved reference useful in the current task scope.",
            recommendation=f"Consult {title} (version {version}) while completing this work.",
        ))
    if result and (clar_id := result.metrics.get("learning_clarification")):
        findings.append(GuidanceFinding(
            category="suggested_improvement", field="clarification_reuse",
            explanation="Independent reviews validated reuse of this clarification in the current task scope.",
            recommendation=f"Reuse validated clarification {str(clar_id)[:80]} when resolving gaps.",
        ))
    if result and (variant_id := result.metrics.get("learning_workflow_variant")):
        findings.append(GuidanceFinding(
            category="suggested_improvement", field="workflow_variant",
            explanation="Independent reviews validated this workflow correction in the current task scope.",
            recommendation=f"Apply validated workflow variant {str(variant_id)[:80]} for this task.",
        ))
    if result and (pref_key := result.metrics.get("learning_guidance_preference")):
        findings.append(GuidanceFinding(
            category="suggested_improvement", field="guidance_preference",
            explanation="Independent reviews validated this guidance preference in the current task scope.",
            recommendation=f"Apply guidance preference {str(pref_key)[:80]} for this task.",
        ))
    clarification = [item for item in issues if item.state in {
        ReadinessState.CLARIFICATION_REQUIRED, ReadinessState.MISSING_PREREQUISITE,
    }]
    if result:
        questions = [
            WorkIssue(state=item.state, action=item.reason[:400])
            for item in result.clarification if (item.requirement_id or "").startswith("handoff:")
        ]
        clarification.extend(questions)
    if any(item.category == "uncertain" for item in findings):
        clarification.append(WorkIssue(
            state=ReadinessState.CLARIFICATION_REQUIRED,
            action="Supply or confirm an authoritative source for the unresolved finding.",
        ))
    db.commit()
    return GuidanceResult(
        guidance_id=payload.guidance_id, ingestion_id=receipt_id, work_id=work.work_id,
        work_revision=work.work_revision, operation_id=work.operation_id, correlation_id=work.correlation_id,
        mode=payload.mode, assistance=payload.assistance, readiness=readiness,
        context_sufficient=readiness == ReadinessState.READY and not clarification and provider_status != "invalid_result",
        task_resolution=resolution, task_definition_id=result.operation.task_definition_id if result else None,
        task_version_id=result.operation.task_version_id if result else None, context_revision=revision,
        context_changed_since_ingestion=baseline_revision != original_context,
        previous_context=("unknown" if payload.observed_context is None
                          else "current" if hmac.compare_digest(payload.observed_context, revision) else "stale"),
        issues=issues, findings=findings, clarification=clarification,
        responsibilities=list(dict.fromkeys(item["title"] for item in result.responsibilities if item.get("title"))) if result else [],
        completion_expectations=[
            item for item in result.constraints["completion_expectations"] if isinstance(item, str)
        ] if result else [],
        evidence=evidence,
        upstream=_scoped_references(result.upstream) if result else [],
        provider_status=provider_status, provider_calls=metrics.get("inference_call_count", 0),
    )


@router.post(GUIDANCE_PATH, response_model=GuidanceResult)
async def request_guidance(request: Request, db: Database):
    started = perf_counter()
    outcome = "internal_error"
    payload = result = None
    metrics = {}
    headers = {"Cache-Control": "no-store"}
    try:
        payload = await read_external_json(request, GuidanceRequest, max_bytes=MAX_GUIDANCE_BYTES)
        result = await run_in_threadpool(_guidance, db, request, payload, metrics)
        outcome = "accepted"
        return JSONResponse(result.model_dump(mode="json"), headers=headers)
    except (IntelligenceError, HTTPException) as exc:
        await run_in_threadpool(db.rollback)
        outcome = getattr(exc, "code", None) or {
            401: "authentication_denied", 403: "authorization_denied", 404: "resource_unavailable",
            413: "content_too_large", 429: "rate_limited", 503: "storage_unavailable",
        }.get(exc.status_code, "validation_failed")
        if exc.status_code == 401:
            headers["WWW-Authenticate"] = "Bearer"
        headers.update(getattr(exc, "headers", None) or {})
        return JSONResponse({"error": outcome}, exc.status_code, headers=headers)
    finally:
        evaluation = next(iter(metrics.get("evaluations", [])), {})
        budget = evaluation.get("context_budget", {})
        logger.info(
            "external_guidance received=1 outcome=%s mode=%s assistance=%s provider_calls=%d retrieval_calls=%d "
            "provider_status=%s verification=%s reference_count=%s reference_limit=%s chunk_count=%s "
            "clarification=%s previous_context=%s supported_findings=%d persistence=none elapsed_ms=%.3f",
            outcome, payload.mode if payload else None, payload.assistance if payload else None,
            metrics.get("inference_call_count", 0), metrics.get("retrieval_calls", 0),
            result.provider_status if result else None, evaluation.get("semantic_verification"),
            budget.get("provider_reference_count"), budget.get("provider_reference_limit"), budget.get("provider_chunk_count"),
            len(result.clarification) if result else None, result.previous_context if result else None,
            sum(item.category == "evidence_supported" for item in result.findings) if result else 0,
            (perf_counter() - started) * 1000,
        )
