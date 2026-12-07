"""Purpose-bound workflow observations and resumable administrative batches."""

from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import and_, or_, tuple_, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session
from typing_extensions import Annotated

from app.access import db_role_names, resolve_accessible_tenant, resolve_active_session
from app.audit import create_audit_log
from app.intelligence_contracts import IntelligenceError
from app.models import (
    Membership, OrganizationalObservation, RoleName, Tenant, User, WorkflowDiscoveryCheckpoint,
    WorkflowDiscoveryPolicy, WorkflowClarification, utc_now,
)
from app.workflow_evidence import GROUPS, METHOD, SOURCE_PREFIX, WORK, WorkflowFact, normalize, source_query
from app.workflow_pattern_state import invalidate_pattern_scope, invalidate_pattern_sources, purge_pattern_source

Group = Literal["roles", "responsibilities", "tasks", "relationships"]
Audience = Literal["tenant_administrators", "tenant_administrators_and_mekanics"]
NoticeVersion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[\w.-]+$")]
NOTICE = (
    "Workflow discovery is a separate purpose from guidance, evaluation and employee performance assessment. "
    "For employees explicitly included by an authorized administrator, Kalai may retain work and revision "
    "identifiers, recorded modality and lifecycle status, and existing task and professional-role links. "
    "Where separately enabled, Kalai may also inspect exact configured file-input links between enrolled submissions. "
    "It does not use work content, evaluation findings or employee performance scores for discovery. "
    "Contact your tenant administrator to inspect or correct your enrollment or request removal."
)
DEFAULT_PAGE = 25
MAX_PAGE = 100
MAX_ITEMS = 100
MAX_SECONDS = 5


class DiscoveryPolicyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    expected_version: int = Field(ge=0)
    enabled: bool = False
    families: list[Group] = Field(default_factory=list, max_length=4)
    audience: Audience = "tenant_administrators_and_mekanics"
    submitted_work_enabled: bool = False
    employee_ids: list[int] = Field(default_factory=list, max_length=100)
    notice_version: NoticeVersion | None = None
    notice_delivered: bool = False
    retention_days: int | None = Field(default=None, ge=1, le=365)
    advisory_enabled: bool = False
    publication_handoff_enabled: bool = False
    internal_links_enabled: bool = False

    @model_validator(mode="after")
    def verify_purpose(self):
        if (self.advisory_enabled or self.publication_handoff_enabled or self.internal_links_enabled) and not (
            self.submitted_work_enabled and "tasks" in self.families
        ):
            raise ValueError("Workflow advisory, publication previews and file links require task and submitted-work discovery")
        if self.submitted_work_enabled:
            if not all((self.enabled, self.employee_ids, self.notice_version, self.notice_delivered, self.retention_days)):
                raise ValueError("Submitted-work discovery needs explicit enrollment, delivered notice and retention")
        elif self.employee_ids or self.notice_version or self.notice_delivered or self.retention_days:
            raise ValueError("Submitted-work controls require submitted-work discovery to be enabled")
        if self.enabled and not (self.families or self.submitted_work_enabled):
            raise ValueError("Choose at least one allowed source family")
        if any(user_id <= 0 for user_id in self.employee_ids):
            raise ValueError("Invalid employee enrollment")
        return self


class DiscoveryRunInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    per_family_limit: int = Field(default=DEFAULT_PAGE, strict=True, ge=1, le=MAX_PAGE)
    item_limit: int = Field(default=MAX_ITEMS, strict=True, ge=1, le=MAX_ITEMS)
    operation_id: UUID | None = None


@dataclass(frozen=True)
class DiscoveryCaller:
    user_id: int
    session_jti: str
    tenant_id: int


def _actor(db: Session, caller: DiscoveryCaller) -> tuple[User, bool]:
    try:
        user, _ = resolve_active_session(db, caller.user_id, caller.session_jti)
        resolve_accessible_tenant(db, user, caller.tenant_id)
    except IntelligenceError as exc:
        raise HTTPException(exc.status_code, "Discovery access denied") from exc
    selected = db_role_names(user, db, caller.tenant_id)
    local_admin = bool(selected & {RoleName.ADMIN.value, RoleName.MEKANIC.value})
    if not local_admin and RoleName.MEKANIC.value not in db_role_names(user, db, user.tenant_id):
        raise HTTPException(403, "Discovery access denied")
    return user, local_admin


def _audit(db: Session, caller: DiscoveryCaller, action: str, outcome: str, details: dict) -> None:
    create_audit_log(
        db, actor_user=db.get(User, caller.user_id), tenant=db.get(Tenant, caller.tenant_id),
        action=f"workflow_discovery_{action}", resource_type="workflow_discovery",
        resource_id=None, outcome=outcome, details=details, commit=False,
    )


@contextmanager
def _operation(db: Session, caller: DiscoveryCaller, action: str):
    try:
        yield
    except HTTPException as exc:
        db.rollback()
        if exc.status_code in (401, 403):
            # An unverified actor or tenant must not produce a tenant-scoped audit record.
            try:
                _actor(db, caller)
            except HTTPException:
                create_audit_log(
                    db, actor_user=None, tenant=None, action="workflow_discovery_denied",
                    resource_type="workflow_discovery", resource_id=None, outcome="denied",
                    details={"operation": action},
                )
            else:
                _audit(db, caller, action, "denied", {})
                db.commit()
        raise
    except Exception as exc:
        db.rollback()
        _actor(db, caller)
        _audit(db, caller, action, "failed", {"classification": "transaction_failed"})
        db.commit()
        if action == "run":
            raise HTTPException(503, "Discovery batch could not be committed") from exc
        raise


def _policy(db: Session, tenant_id: int, *, lock: bool = False):
    if lock:
        # A no-op UPDATE serializes discovery policy and page commits across SQLite and PostgreSQL workers.
        db.execute(update(WorkflowDiscoveryPolicy).where(
            WorkflowDiscoveryPolicy.tenant_id == tenant_id,
        ).values(version=WorkflowDiscoveryPolicy.version))
    return db.get(WorkflowDiscoveryPolicy, tenant_id, populate_existing=True)


def _families(policy, local_admin: bool) -> list[str]:
    if not policy or not policy.settings_json["enabled"]:
        return []
    settings = policy.settings_json
    if settings["audience"] == "tenant_administrators" and not local_admin:
        return []
    allowed = set(settings["families"])
    if local_admin and settings["submitted_work_enabled"]:
        allowed.add(WORK)
    return [family for family, group in GROUPS.items() if group in allowed]


def _policy_view(policy, local_admin: bool) -> dict:
    settings = (
        dict(policy.settings_json) if policy else
        DiscoveryPolicyInput(expected_version=0).model_dump(exclude={"expected_version"})
    )
    if not local_admin:
        settings.pop("employee_ids", None)
    settings.setdefault("advisory_enabled", False)
    settings.setdefault("publication_handoff_enabled", False)
    settings.setdefault("internal_links_enabled", False)
    return {"version": policy.version if policy else 0, **settings}


def erase_work_checkpoints(db: Session, tenant_id: int) -> None:
    db.query(WorkflowDiscoveryCheckpoint).filter_by(tenant_id=tenant_id, family=WORK).delete(
        synchronize_session="fetch",
    )


def get_policy(db: Session, caller: DiscoveryCaller) -> dict:
    with _operation(db, caller, "inspect_policy"):
        _actor(db, caller)
        policy = _policy(db, caller.tenant_id, lock=True)
        _, local_admin = _actor(db, caller)
        result = _policy_view(policy, local_admin)
        db.commit()
        return result


def set_policy(db: Session, caller: DiscoveryCaller, request: DiscoveryPolicyInput) -> dict:
    with _operation(db, caller, "set_policy"):
        user, local_admin = _actor(db, caller)
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else postgres_insert
        initial = DiscoveryPolicyInput(expected_version=0).model_dump(exclude={"expected_version"})
        db.execute(insert(WorkflowDiscoveryPolicy).values(
            tenant_id=caller.tenant_id, version=0, settings_json=initial, updated_by_user_id=user.id,
        ).on_conflict_do_nothing(index_elements=[WorkflowDiscoveryPolicy.tenant_id]))
        policy = _policy(db, caller.tenant_id, lock=True)
        user, local_admin = _actor(db, caller)
        if policy.version != request.expected_version:
            raise HTTPException(409, "Discovery policy changed")
        if not local_admin and (request.submitted_work_enabled or policy.settings_json["submitted_work_enabled"]):
            raise HTTPException(403, "Tenant administrative membership required for submitted-work policy")
        settings = request.model_dump(exclude={"expected_version"})
        settings["families"] = sorted(set(request.families))
        settings["employee_ids"] = sorted(set(request.employee_ids))
        if settings["employee_ids"]:
            eligible = {
                user_id for (user_id,) in db.query(Membership.user_id).join(
                    User, User.id == Membership.user_id,
                ).filter(
                    Membership.tenant_id == caller.tenant_id,
                    Membership.user_id.in_(settings["employee_ids"]), User.is_active.is_(True),
                ).all()
            }
            if eligible != set(settings["employee_ids"]):
                raise HTTPException(422, "An enrollment is unavailable in this tenant")
        previous = policy.settings_json
        if (
            settings["internal_links_enabled"] and not previous.get("internal_links_enabled")
            and settings["notice_version"] == previous["notice_version"]
        ):
            raise HTTPException(422, "File links require an updated delivered notice version")
        if policy.version == 0 or settings != previous:
            erase_work_checkpoints(db, caller.tenant_id)
            if all(settings[key] == previous[key] for key in ("enabled", "families", "audience")):
                db.query(WorkflowDiscoveryCheckpoint).filter(
                    WorkflowDiscoveryCheckpoint.tenant_id == caller.tenant_id,
                    WorkflowDiscoveryCheckpoint.family != WORK,
                    WorkflowDiscoveryCheckpoint.policy_version == policy.version,
                ).update({
                    "policy_version": policy.version + 1,
                    "operation_id": str(uuid4()),
                }, synchronize_session="fetch")
            policy.version += 1
            policy.settings_json = settings
            policy.updated_by_user_id = user.id
            policy.updated_at = utc_now()
            action = "policy_created" if policy.version == 1 else "policy_modified"
            _audit(db, caller, action, "success", {
                "version": policy.version, "enabled": settings["enabled"], "families": settings["families"],
                "allowlist_changed": settings["families"] != previous["families"],
                "submitted_work_enabled": settings["submitted_work_enabled"],
                "enrollment_changed": settings["employee_ids"] != previous["employee_ids"],
                "notice_version": settings["notice_version"], "retention_days": settings["retention_days"],
                "audience": settings["audience"],
                "advisory_enabled": settings["advisory_enabled"],
                "publication_handoff_enabled": settings["publication_handoff_enabled"],
                "internal_links_enabled": settings["internal_links_enabled"],
            })
        _, still_local = _actor(db, caller)
        if still_local != local_admin:
            raise HTTPException(409, "Discovery authorization changed")
        result = _policy_view(policy, local_admin)
        db.commit()
        return result


def employee_notice(db: Session, caller: DiscoveryCaller) -> dict:
    try:
        user, _ = resolve_active_session(db, caller.user_id, caller.session_jti)
    except IntelligenceError as exc:
        raise HTTPException(exc.status_code, "Notice unavailable") from exc
    if not db.query(Membership.id).filter_by(tenant_id=caller.tenant_id, user_id=user.id).first():
        raise HTTPException(404, "Notice unavailable")
    policy = _policy(db, caller.tenant_id)
    settings = policy.settings_json if policy else {}
    enrolled = bool(
        settings.get("enabled") and settings.get("submitted_work_enabled")
        and user.id in settings["employee_ids"]
    )
    return {
        "notice": NOTICE, "enrolled": enrolled,
        "notice_version": settings["notice_version"] if enrolled else None,
        "retention_days": settings["retention_days"] if enrolled else None,
    }


def _query(db: Session, policy, family: str):
    settings = policy.settings_json
    days = settings["retention_days"] or 0
    return source_query(
        db, policy.tenant_id, family, settings["employee_ids"], utc_now() - timedelta(days=days),
    )


def _key_filter(columns, key):
    return and_(*(column == value for column, value in zip(columns, key, strict=True)))


def _current_fact(db: Session, policy, family: str, key: tuple) -> WorkflowFact | None:
    query, columns = _query(db, policy, family)
    row = query.filter(_key_filter(columns, key)).first()
    return normalize(family, row) if row is not None else None


def _observations(db: Session, tenant_id: int, family: str):
    return db.query(OrganizationalObservation).filter_by(
        tenant_id=tenant_id, source_type=SOURCE_PREFIX + family, extraction_method=METHOD,
    )


def _persist_fact(db: Session, policy, fact: WorkflowFact, counts: Counter) -> None:
    scope = _observations(db, policy.tenant_id, fact.family).filter_by(stable_source_id=fact.source_id)
    exact = scope.filter_by(
        source_version=fact.version, source_fingerprint=fact.fingerprint,
    ).first()
    if exact is not None and exact.currentness == "current":
        counts["reused"] += 1
        return
    changed = scope.filter_by(currentness="current")
    if exact:
        changed = changed.filter(OrganizationalObservation.id != exact.id)
    if fact.family in (WORK, "tasks"):
        invalidate_pattern_sources(
            db, policy.tenant_id, changed.with_entities(OrganizationalObservation.id).statement,
        )
    if fact.family == WORK:
        db.query(WorkflowClarification).filter(
            WorkflowClarification.tenant_id == policy.tenant_id,
            WorkflowClarification.observation_id.in_(changed.with_entities(OrganizationalObservation.id).statement),
            WorkflowClarification.status != "invalidated",
        ).update({
            "status": "invalidated", "answer_json": None, "answered_by_id": None,
            "reviewed_by_id": None, "updated_at": utc_now(),
        }, synchronize_session="fetch")
    retired = changed.update({"currentness": "superseded"}, synchronize_session="fetch")
    counts["changed"] += retired
    counts["invalidated"] += retired
    if exact:
        if fact.family == WORK and exact.currentness != "current":
            invalidate_pattern_scope(db, policy.tenant_id, fact.value)
        exact.currentness = "current"
        counts["reused"] += 1
        return
    if fact.family == WORK:
        invalidate_pattern_scope(db, policy.tenant_id, fact.value)
    db.add(OrganizationalObservation(
        id=str(uuid4()), tenant_id=policy.tenant_id, source_type=fact.source_type,
        stable_source_id=fact.source_id, source_version=fact.version, source_locator=fact.locator,
        observed_value_json={
            "fact": fact.value, "key": list(fact.key), "authority": fact.authority,
            "capture_policy_version": policy.version,
        },
        extraction_method=METHOD, origin="structured_record",
        verification_state="verified", currentness="current",
        source_fingerprint=fact.fingerprint, observed_at=fact.observed_at,
    ))
    counts["created"] += 1


def _checkpoint_views(db: Session, policy, families: list[str], audience: str):
    return db.query(WorkflowDiscoveryCheckpoint).filter(
        WorkflowDiscoveryCheckpoint.tenant_id == policy.tenant_id,
        WorkflowDiscoveryCheckpoint.policy_version == policy.version,
        WorkflowDiscoveryCheckpoint.audience == audience,
        WorkflowDiscoveryCheckpoint.family.in_(families),
    ).order_by(WorkflowDiscoveryCheckpoint.family).all()


def _progress_view(checkpoint) -> dict:
    return {
        "family": checkpoint.family, "operation_id": checkpoint.operation_id,
        "stage": checkpoint.progress_json["stage"], "updated_at": checkpoint.updated_at,
    }


def _positions(db: Session, policy, families: list[str], audience: str, operation_id: UUID | None):
    previous = _checkpoint_views(db, policy, families, audience)
    work = next((item for item in previous if item.family == WORK), None)
    if work is not None and not _work_position_eligible(db, policy, work):
        erase_work_checkpoints(db, policy.tenant_id)
        previous.remove(work)
        if operation_id is not None:
            # Save the privacy cleanup even though the requested continuation is rejected.
            db.commit()
            raise HTTPException(409, "Discovery operation is no longer current")
    if operation_id is not None:
        if len(previous) != len(families) or any(item.operation_id != str(operation_id) for item in previous):
            raise HTTPException(409, "Discovery operation is no longer current")
        return previous, True
    if len(previous) == len(families) and any(item.progress_json["stage"] != "complete" for item in previous):
        return previous, True
    run_id = str(uuid4())
    reusable = {item.family: item for item in previous} if len(previous) < len(families) else {}
    checkpoints = []
    for family in families:
        checkpoint = db.get(WorkflowDiscoveryCheckpoint, (policy.tenant_id, family, audience))
        if not checkpoint:
            checkpoint = WorkflowDiscoveryCheckpoint(tenant_id=policy.tenant_id, family=family, audience=audience)
            db.add(checkpoint)
        checkpoint.policy_version = policy.version
        checkpoint.operation_id = run_id
        if family not in reusable:
            query, columns = _query(db, policy, family)
            last = query.with_entities(*columns).order_by(*(column.desc() for column in columns)).first()
            checkpoint.progress_json = {"stage": "sources", "cursor": None, "fence": list(last) if last else None}
        checkpoint.updated_at = utc_now()
        checkpoints.append(checkpoint)
    db.flush()
    return checkpoints, False


def _work_position_eligible(db: Session, policy, checkpoint) -> bool:
    position = checkpoint.progress_json
    if position["stage"] == "sources":
        return all(
            not position.get(key) or _current_fact(db, policy, WORK, tuple(position[key])) is not None
            for key in ("cursor", "fence")
        )
    cursor = position.get("cursor")
    if cursor is None:
        return True
    row = _observations(db, policy.tenant_id, WORK).filter_by(id=cursor).first()
    return row is not None and _current_fact(db, policy, WORK, tuple(row.observed_value_json["key"])) is not None


def _after(columns, key):
    if len(columns) == 1:
        return columns[0] > key[0]
    return tuple_(*columns) > tuple_(*key)


def _source_page(db: Session, policy, checkpoint, limit: int, deadline: float, counts: Counter, verified: list):
    query, columns = _query(db, policy, checkpoint.family)
    cursor = checkpoint.progress_json["cursor"]
    fence = checkpoint.progress_json["fence"]
    if fence is None:
        return {"stage": "reconcile", "cursor": None}, 0
    query = query.filter(~_after(columns, fence))
    if cursor is not None:
        query = query.filter(_after(columns, cursor))
    rows = query.order_by(*columns).limit(limit + 1).all()
    scanned = 0
    for row in rows[:limit]:
        if monotonic() >= deadline:
            break
        fact = normalize(checkpoint.family, row)
        current = _current_fact(db, policy, checkpoint.family, fact.key)
        if current is None or current.fingerprint != fact.fingerprint:
            raise HTTPException(409, "A discovery source changed during processing")
        _persist_fact(db, policy, fact, counts)
        verified.append(fact)
        counts["eligible"] += 1
        cursor = list(fact.key)
        scanned += 1
    return ({"stage": "reconcile", "cursor": None} if scanned == len(rows) else {
        "stage": "sources", "cursor": cursor, "fence": fence,
    }), scanned


def _reconcile_page(db: Session, policy, checkpoint, limit: int, deadline: float, counts: Counter, *, allowed=True):
    rows = _observations(db, policy.tenant_id, checkpoint.family)
    if checkpoint.family != WORK:
        rows = rows.filter_by(currentness="current")
    cursor = checkpoint.progress_json["cursor"]
    if cursor is not None:
        rows = rows.filter(OrganizationalObservation.id > cursor)
    observations = rows.order_by(OrganizationalObservation.id).limit(limit + 1).all()
    scanned = 0
    for observation in observations[:limit]:
        if monotonic() >= deadline:
            break
        current = _current_fact(
            db, policy, checkpoint.family, tuple(observation.observed_value_json["key"]),
        ) if allowed else None
        if current is None and checkpoint.family == WORK:
            purge_pattern_source(db, policy.tenant_id, observation.id)
            db.delete(observation)
            counts["invalidated"] += 1
        elif observation.currentness == "current" and (
            current is None or current.fingerprint != observation.source_fingerprint
        ):
            if checkpoint.family in (WORK, "tasks"):
                invalidate_pattern_sources(db, policy.tenant_id, [observation.id])
            observation.currentness = "unavailable" if current is None else "superseded"
            counts["invalidated"] += 1
        if current is not None or checkpoint.family != WORK:
            cursor = observation.id
        scanned += 1
    return ({"stage": "complete", "cursor": None} if scanned == len(observations) else {
        "stage": "reconcile", "cursor": cursor,
    }), scanned


def _allowed(db: Session, caller: DiscoveryCaller):
    _actor(db, caller)
    policy = _policy(db, caller.tenant_id, lock=True)
    _, local_admin = _actor(db, caller)
    families = _families(policy, local_admin)
    if not families:
        raise HTTPException(403, "Discovery is unavailable under the current policy")
    return policy, local_admin, families


def run_discovery(db: Session, caller: DiscoveryCaller, request: DiscoveryRunInput) -> dict:
    with _operation(db, caller, "run"):
        started = monotonic()
        policy, local_admin, families = _allowed(db, caller)
        version = policy.version
        audience = "tenant" if local_admin else "mekanic"
        checkpoints, resumed = _positions(db, policy, families, audience, request.operation_id)
        counts = Counter()
        progress_items = []
        verified = []
        page_limited = False
        remaining = request.item_limit
        for checkpoint in checkpoints:
            family = checkpoint.family
            progress = checkpoint.progress_json
            stats = Counter()
            if remaining > 0 and monotonic() < started + MAX_SECONDS and progress["stage"] != "complete":
                limit = min(remaining, request.per_family_limit)
                stage = progress["stage"]
                if stage == "sources":
                    progress, scanned = _source_page(
                        db, policy, checkpoint, limit, started + MAX_SECONDS, stats, verified,
                    )
                else:
                    progress, scanned = _reconcile_page(
                        db, policy, checkpoint, limit, started + MAX_SECONDS, stats,
                    )
                remaining -= scanned
                page_limited |= scanned == limit and progress["stage"] == stage
                stats["inspected"] += scanned
                stats["checkpoint_advances"] += int(progress != checkpoint.progress_json)
                checkpoint.progress_json = progress
                checkpoint.updated_at = utc_now()
                counts.update(stats)
            progress_items.append({**_progress_view(checkpoint), "batch": dict(stats)})
        for fact in verified:
            current = _current_fact(db, policy, fact.family, fact.key)
            if current is None or current.fingerprint != fact.fingerprint:
                raise HTTPException(409, "A discovery source changed during processing")
        db.flush()
        _, still_local = _actor(db, caller)
        if policy.version != version or _families(policy, still_local) != families or local_admin != still_local:
            raise HTTPException(409, "Discovery authorization changed")
        complete = all(item["stage"] == "complete" for item in progress_items)
        response = {
            "operation_id": checkpoints[0].operation_id, "tenant_id": caller.tenant_id,
            "policy_version": version, "resumed": resumed, "complete": complete,
            "limit_reached": not complete and (page_limited or remaining == 0 or monotonic() >= started + MAX_SECONDS),
            "checkpoints": progress_items, "provider_invocations": 0,
            "counts": {key: counts[key] for key in (
                "inspected", "eligible", "created", "reused", "changed", "invalidated", "checkpoint_advances",
            )},
            "excluded": ["unapproved_families", "ineligible_sources"],
            "unresolved": ["source_coverage_incomplete"] if not complete else [],
            "duration_ms": round((monotonic() - started) * 1000, 2),
        }
        _audit(db, caller, "run", "success", {
            "policy_version": version, "operation_id": response["operation_id"],
            "complete": complete, "resumed": resumed, "provider_invocations": 0,
        })
        db.commit()
        return response


def discovery_status(db: Session, caller: DiscoveryCaller) -> dict:
    with _operation(db, caller, "inspect_status"):
        policy, local_admin, families = _allowed(db, caller)
        audience = "tenant" if local_admin else "mekanic"
        result = {
            "policy_version": policy.version,
            "checkpoints": [_progress_view(item) for item in _checkpoint_views(db, policy, families, audience)],
        }
        if _actor(db, caller)[1] != local_admin:
            raise HTTPException(409, "Discovery authorization changed")
        db.commit()
        return result


def list_observations(db: Session, caller: DiscoveryCaller, limit: int, after: UUID | None) -> dict:
    if not 1 <= limit <= MAX_PAGE:
        raise HTTPException(422, "Invalid discovery page size")
    with _operation(db, caller, "inspect_observations"):
        policy, _, families = _allowed(db, caller)
        statement = db.query(OrganizationalObservation).filter(
            OrganizationalObservation.tenant_id == caller.tenant_id,
            OrganizationalObservation.extraction_method == METHOD,
            OrganizationalObservation.source_type.in_([SOURCE_PREFIX + family for family in families]),
            OrganizationalObservation.currentness == "current",
        )
        if after:
            statement = statement.filter(OrganizationalObservation.id > str(after))
        rows = statement.order_by(OrganizationalObservation.id).limit(limit + 1).all()
        observations = []
        for row in rows[:limit]:
            family = row.source_type.removeprefix(SOURCE_PREFIX)
            current = _current_fact(db, policy, family, tuple(row.observed_value_json["key"]))
            if current is None or current.fingerprint != row.source_fingerprint:
                continue
            observations.append({
                "id": row.id, "family": family, "source_id": row.stable_source_id,
                "source_version": row.source_version, "source_locator": row.source_locator,
                "fingerprint": row.source_fingerprint, "authority": current.authority,
                "capture_policy_version": row.observed_value_json["capture_policy_version"],
                "verification_state": row.verification_state, "currentness": row.currentness,
                "fact": current.value, "source_observed_at": row.observed_at,
            })
        _, local_admin = _actor(db, caller)
        if _families(policy, local_admin) != families:
            raise HTTPException(409, "Discovery authorization changed")
        db.commit()
        return {"observations": observations, "next": rows[limit - 1].id if len(rows) > limit else None}


def purge_work_observations(db: Session, caller: DiscoveryCaller, limit: int, after: UUID | None) -> dict:
    """Allow bounded retention cleanup even when discovery has been disabled."""
    if not 1 <= limit <= MAX_PAGE:
        raise HTTPException(422, "Invalid discovery page size")
    with _operation(db, caller, "purge"):
        _, local_admin = _actor(db, caller)
        policy = _policy(db, caller.tenant_id, lock=True)
        if not local_admin or not _actor(db, caller)[1]:
            raise HTTPException(403, "Tenant administrative membership required")
        if policy is None:
            return {"complete": True, "next": None}
        erase_work_checkpoints(db, caller.tenant_id)
        checkpoint = WorkflowDiscoveryCheckpoint(
            tenant_id=caller.tenant_id, family=WORK,
            progress_json={"stage": "reconcile", "cursor": str(after) if after else None},
        )
        progress, _ = _reconcile_page(
            db, policy, checkpoint, limit, monotonic() + MAX_SECONDS, Counter(),
            allowed=WORK in _families(policy, local_admin),
        )
        if not _actor(db, caller)[1]:
            raise HTTPException(403, "Tenant administrative membership required")
        _audit(db, caller, "purge", "success", {"policy_version": policy.version})
        db.commit()
        return {"complete": progress["stage"] == "complete", "next": progress["cursor"]}


def reset_restored_work_discovery(db: Session) -> dict:
    """Fail closed on restored copies before serving requests. Configuration discovery remains intact."""
    policies = db.query(WorkflowDiscoveryPolicy).order_by(WorkflowDiscoveryPolicy.tenant_id).all()
    removed = 0
    for row in policies:
        policy = _policy(db, row.tenant_id, lock=True)
        settings = dict(policy.settings_json)
        if settings["submitted_work_enabled"]:
            policy.version += 1
            settings.update(
                enabled=settings["enabled"] and bool(settings["families"]),
                submitted_work_enabled=False, employee_ids=[], notice_version=None, notice_delivered=False,
                retention_days=None, advisory_enabled=False, publication_handoff_enabled=False,
                internal_links_enabled=False,
            )
            policy.settings_json = settings
            policy.updated_at = utc_now()
        erase_work_checkpoints(db, policy.tenant_id)
        while batch := _observations(db, policy.tenant_id, WORK).order_by(
            OrganizationalObservation.id,
        ).limit(MAX_PAGE).all():
            for observation in batch:
                purge_pattern_source(db, policy.tenant_id, observation.id)
                db.delete(observation)
                removed += 1
            db.flush()
    db.commit()
    return {"policies_checked": len(policies), "work_observations_removed": removed}
