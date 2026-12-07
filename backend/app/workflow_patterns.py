"""Scoped recurrence assessment over authorized Phase 7.1 facts."""

from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import String, cast
from sqlalchemy.orm import Session

from app.models import (
    WORKFLOW_PATTERN_ENTITY_TYPE, OrganizationalConflict, OrganizationalInference,
    OrganizationalInferenceSource, OrganizationalObservation, Submission, utc_now,
)
from app.organizational_evidence import evidence_fingerprint
from app.workflow_discovery import (
    DiscoveryCaller, _actor, _allowed, _audit, _current_fact, _observations, _operation, _query,
)
from app.workflow_evidence import SOURCE_PREFIX, WORK
from app.workflow_pattern_state import pattern_key, pattern_scope, patterns

MAX_CASES = 25
MAX_PATTERNS = 10
CONFLICT = "recorded_modality_outside_configured_review"


def _context(db: Session, caller: DiscoveryCaller):
    policy, local_admin, families = _allowed(db, caller)
    if not local_admin or not {WORK, "tasks"}.issubset(families):
        raise HTTPException(403, "Work-pattern discovery requires submitted-work and task authorization")
    return policy


def _live_fact(db: Session, policy, observation):
    if observation is None or observation.currentness != "current":
        return None
    family = observation.source_type.removeprefix(SOURCE_PREFIX)
    current = _current_fact(db, policy, family, tuple(observation.observed_value_json["key"]))
    return current if current is not None and current.fingerprint == observation.source_fingerprint else None


def _task_observation(db: Session, policy, task_id: str, version: int):
    current = _current_fact(db, policy, "tasks", (task_id,))
    if current is None or current.version != str(version):
        return None
    return _observations(db, policy.tenant_id, "tasks").filter_by(
        stable_source_id=task_id, source_version=current.version,
        source_fingerprint=current.fingerprint, currentness="current",
    ).first()


def _support(db: Session, policy, scope: tuple[str, str, str], version: int):
    task, role, modality = scope
    row = OrganizationalObservation
    fact = row.observed_value_json["fact"]
    live_work, _ = _query(db, policy, WORK)
    live_ids = live_work.with_entities(cast(Submission.id, String)).filter(
        Submission.task_definition_id == task, Submission.task_version_id == version,
        Submission.performing_role_id == role, Submission.work_type == modality,
    ).statement
    eligible = _observations(db, policy.tenant_id, WORK).filter(
        row.currentness == "current", row.stable_source_id.in_(live_ids), fact["task_id"].as_string() == task,
        fact["task_version_id"].as_integer() == version,
        fact["role_id"].as_string() == role, fact["modality"].as_string() == modality,
    ).order_by(row.stable_source_id, row.id).limit(MAX_CASES + 1).all()
    cases = {}
    for observation in eligible[:MAX_CASES]:
        current = _live_fact(db, policy, observation)
        if current is not None:
            cases.setdefault(current.source_id, observation)
    return list(cases.values()), len(eligible) > MAX_CASES


def _projection(item, work, task) -> dict:
    return {
        "id": item.id, "revision": item.inference_revision,
        "verification_state": item.verification_state, **item.interpretation_json,
        "task_observation_id": task.id, "work_observation_ids": [row.id for row in work],
    }


def assess_pattern(db: Session, caller: DiscoveryCaller, seed_id: UUID) -> dict:
    with _operation(db, caller, "assess_pattern"):
        policy = _context(db, caller)
        seed = _observations(db, policy.tenant_id, WORK).filter_by(id=str(seed_id)).first()
        current = _live_fact(db, policy, seed)
        if current is None:
            raise HTTPException(404, "Work observation unavailable")
        scope = pattern_scope(current.value)
        version = current.value.get("task_version_id")
        if scope is None or not isinstance(version, int):
            raise HTTPException(422, "An exact existing task, role and modality are required")
        task = _task_observation(db, policy, scope[0], version)
        if task is None:
            raise HTTPException(409, "Current task observation unavailable")
        support, limited = _support(db, policy, scope, version)
        if not support:
            raise HTTPException(409, "No current work cases in the bounded assessment")
        modalities = task.observed_value_json["fact"]["modalities"]
        discrepancy = bool(modalities and scope[2] not in modalities)
        state = "conflicting" if discrepancy else "supported" if len(support) >= 2 else "unverified"
        summary = {
            "task_id": scope[0], "task_version_id": version, "role_id": scope[1], "modality": scope[2],
            "observed_case_count": len(support), "coverage_limited": limited,
            "review_modality_discrepancy": discrepancy,
        }
        fingerprint = evidence_fingerprint([summary, task.id, sorted(row.id for row in support)])
        key = pattern_key(scope)
        prior = patterns(db, policy.tenant_id).filter_by(canonical_entity_key=key).order_by(
            # Query the latest revision even if reconciliation already marked it stale.
            OrganizationalInference.inference_revision.desc(),
        ).first()
        if prior and prior.source_fingerprint == fingerprint and prior.currentness != "unavailable":
            item = prior
            item.currentness = "current"
        else:
            if prior and prior.currentness != "unavailable":
                prior.currentness = "superseded"
                prior.superseded_at = utc_now()
            item = _add_pattern(db, caller, key, state, summary, fingerprint, prior, support, task)
        if not _actor(db, caller)[1] or any(
            _live_fact(db, policy, row) is None for row in [task, *support]
        ):
            raise HTTPException(409, "Pattern authorization or source changed")
        _audit(db, caller, "assess_pattern", "success", {"policy_version": policy.version})
        result = _projection(item, support, task)
        db.commit()
        return result


def _add_pattern(db, caller, key, state, summary, fingerprint, prior, support, task):
    item = OrganizationalInference(
        id=str(uuid4()), tenant_id=caller.tenant_id, entity_type=WORKFLOW_PATTERN_ENTITY_TYPE,
        canonical_entity_key=key, display_name="Recorded work pattern", interpretation_json=summary,
        origin="structured_record", verification_state=state, currentness="current",
        source_fingerprint=fingerprint, created_by_user_id=caller.user_id,
        inference_revision=prior.inference_revision + 1 if prior else 1,
        supersedes_inference_id=prior.id if prior else None,
    )
    db.add(item)
    db.flush()
    db.add_all(OrganizationalInferenceSource(
        inference_id=item.id, observation_id=row.id, role="supporting", rationale="Independent submission",
    ) for row in support)
    conflict = summary["review_modality_discrepancy"]
    db.add(OrganizationalInferenceSource(
        inference_id=item.id, observation_id=task.id, role="contradictory" if conflict else "supporting",
        rationale="Published task review modality",
    ))
    if conflict:
        db.add(OrganizationalConflict(
            id=str(uuid4()), tenant_id=caller.tenant_id, inference_id=item.id, conflict_type=CONFLICT,
            incompatible_source_ids=[task.id, *(row.id for row in support)],
        ))
    return item


def list_patterns(db: Session, caller: DiscoveryCaller, after: UUID | None = None) -> dict:
    with _operation(db, caller, "inspect_patterns"):
        policy = _context(db, caller)
        query = patterns(db, policy.tenant_id).filter_by(currentness="current")
        if after is not None:
            query = query.filter(OrganizationalInference.id > str(after))
        candidates = query.order_by(OrganizationalInference.id).limit(MAX_PATTERNS + 1).all()
        visible = []
        for item in candidates[:MAX_PATTERNS]:
            observations = db.query(OrganizationalObservation).join(
                OrganizationalInferenceSource,
                OrganizationalInferenceSource.observation_id == OrganizationalObservation.id,
            ).filter(
                OrganizationalInferenceSource.inference_id == item.id,
                OrganizationalObservation.tenant_id == policy.tenant_id,
                OrganizationalObservation.source_type.in_([SOURCE_PREFIX + WORK, SOURCE_PREFIX + "tasks"]),
            ).order_by(OrganizationalObservation.id).limit(MAX_CASES + 2).all()
            task = next((row for row in observations if row.source_type == SOURCE_PREFIX + "tasks"), None)
            work = [row for row in observations if row.source_type == SOURCE_PREFIX + WORK]
            if task is None or len(work) != item.interpretation_json["observed_case_count"]:
                continue
            if all(_live_fact(db, policy, row) is not None for row in observations):
                visible.append(_projection(item, work, task))
        if not _actor(db, caller)[1]:
            raise HTTPException(409, "Pattern authorization changed")
        result = {
            "patterns": visible, "next": candidates[MAX_PATTERNS - 1].id if len(candidates) > MAX_PATTERNS else None,
        }
        db.commit()
        return result
