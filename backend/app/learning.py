"""Bounded validation, learning candidates, and independent policy evaluation."""

from datetime import timedelta
from collections import defaultdict
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, load_only

from app.feedback import (
    LearningActor, StrictInput, active_policy, audit, aware, cached_reference, cached_user,
    clear_session_cache, current_event, departments, is_admin, preload_reference_access, preload_references,
    preload_source_contexts, preload_users, reference_access, require_admin, session_cache,
)
from app.learning_models import (
    FeedbackEvent, FeedbackValidation, LearningCandidate, LearningCandidateSource, LearningPolicy,
    LearningShadowRun, LearningShadowSource, LearningVersion,
)
from app.models import ReferenceDocument, User, utc_now
from app.workflow_evidence import evidence_fingerprint


MAX_CASES = 25
MAX_CHECKED = 100
REFERENCE_KINDS = {"reference_useful", "reference_irrelevant"}
PROMOTABLE_KINDS = {
    "reference_useful": "retrieval_ranking_policy",
    "clarification_reused": "clarification_policy",
    "workflow_correction": "workflow_variant_preference",
    "guidance_preference": "guidance_priority_policy",
    "retrieval_query_improved": "retrieval_query_template",
}
ALL_FEEDBACK_POLICY_KINDS = set(PROMOTABLE_KINDS) | {"reference_irrelevant"}
ADAPTER_KEY_FIELD = {
    "clarification_reused": "clarification_id",
    "workflow_correction": "workflow_variant_id",
    "guidance_preference": "preference_key",
    "retrieval_query_improved": "query_fingerprint",
}
BASELINE = "equal-relevance-reference-order-v1"
POLICY_BASELINES = {
    "retrieval_ranking_policy": BASELINE,
    "clarification_policy": "no-clarification-reuse-v1",
    "workflow_variant_preference": "no-workflow-preference-v1",
    "guidance_priority_policy": "default-guidance-priority-v1",
    "retrieval_query_template": "default-query-plan-v1",
}


def candidate_scope_key(work_scope: dict, policy_kind: str) -> str:
    base = evidence_fingerprint(work_scope)
    if policy_kind == "retrieval_ranking_policy":
        return base
    return evidence_fingerprint([work_scope, policy_kind])


class ValidationInput(StrictInput):
    decision: Literal["confirm", "reject", "requires_clarification"]


class CandidateInput(StrictInput):
    feedback_id: str = Field(pattern=r"^[a-f0-9-]{36}$")


class ShadowInput(StrictInput):
    feedback_ids: list[str] = Field(min_length=2, max_length=MAX_CASES * 2)


class Decision(StrictInput):
    decision: Literal["approve", "reject", "requires_clarification"]
    reason: Literal["evidence_reviewed", "insufficient_evidence", "scope_correction_required", "regression"]
    run_id: str | None = Field(default=None, pattern=r"^[a-f0-9-]{36}$")


class Transition(StrictInput):
    expected_revision: int = Field(ge=1)
    rollout_percent: int = Field(default=100, ge=1, le=100)


def get_scoped(db, model, tenant_id, identifier):
    item = db.query(model).filter_by(tenant_id=tenant_id, id=identifier).first()
    if item is None:
        raise HTTPException(404, "Learning record unavailable")
    return item


def can_inspect(db, actor, event) -> bool:
    scope = event.provenance["evidence"]["scope"]
    if scope["department_id"] is not None and scope["department_id"] not in departments(
        db, actor.tenant_id, actor.user.id, scope["department_id"],
    ):
        return False
    reference_id = event.provenance["reference"].get("reference_id")
    if reference_id is None:
        return True
    reference = cached_reference(db, actor.tenant_id, reference_id)
    return bool(reference and reference_access(db, actor.tenant_id, actor.user, reference, scope["role_id"]))


def event_view(row, validation=None):
    return {
        "id": row.id, "kind": row.kind, "created_at": row.created_at,
        "provenance": row.provenance, "submission_id": row.submission_id, "revision_id": row.revision_id,
        "evaluation_id": row.evaluation_id, "manager_review_id": row.manager_review_id,
        "validation": validation.state if validation else "recorded", "reason": validation.reason if validation else None,
    }


def correction_patterns(db, actor, feedback_id):
    """Assess current independently reviewed corrections without admitting them to ranking."""
    require_admin(db, actor)
    policy, settings = active_policy(db, actor.tenant_id, lock=True)
    seed = get_scoped(db, FeedbackEvent, actor.tenant_id, feedback_id)
    proof = seed.provenance["evidence"]
    if (
        seed.kind != "manager_correction" or not proof.get("corrected_criteria")
        or not can_inspect(db, actor, seed)
        or not current_event(db, seed, policy, settings)
    ):
        raise HTTPException(404, "Current manager correction unavailable")
    rows = db.query(FeedbackEvent).filter(
        FeedbackEvent.tenant_id == actor.tenant_id, FeedbackEvent.scope_key == seed.scope_key,
        FeedbackEvent.kind == "manager_correction",
        FeedbackEvent.created_at > utc_now() - timedelta(days=policy.retention_days),
    ).order_by(FeedbackEvent.created_at.desc(), FeedbackEvent.id).limit(MAX_CHECKED + 1).all()
    events_by_criterion = defaultdict(dict)
    for row in rows[:MAX_CHECKED]:
        item = row.provenance["evidence"]
        review = validation_for(db, row)
        if (
            item.get("rubric_version_id") != proof["rubric_version_id"] or review is None
            or review.state != "observed" or review.validator_id == row.actor_id
            or not is_admin(db, actor.tenant_id, review.validator_id)
            or not can_inspect(db, LearningActor(db.get(User, review.validator_id), row.tenant_id), row)
            or not current_event(db, row, policy, settings)
        ):
            continue
        for criterion in set(item.get("corrected_criteria", [])) & set(proof["corrected_criteria"]):
            events_by_criterion[criterion].setdefault(row.submission_id, row.id)
    limited = len(rows) > MAX_CHECKED
    patterns = [
        {"criterion_key": criterion, "feedback_ids": list(sources.values()), "independent_cases": len(sources),
         "state": "observed_recurring_correction" if len(sources) >= policy.minimum_cases and not limited else "insufficient"}
        for criterion, sources in sorted(events_by_criterion.items())
    ]
    db.commit()
    return {"patterns": patterns, "rubric_version_id": proof["rubric_version_id"],
            "coverage_limited": limited, "provider_invocations": 0}


def preload_validations(db: Session, tenant_id: int, feedback_ids: set[str]) -> None:
    cache = session_cache(db)
    missing = {fid for fid in feedback_ids if ("validation", tenant_id, fid) not in cache}
    if not missing:
        return
    rows = {
        row.feedback_id: row
        for row in db.query(FeedbackValidation).filter(
            FeedbackValidation.tenant_id == tenant_id,
            FeedbackValidation.feedback_id.in_(missing),
        ).populate_existing().all()
    }
    for fid in missing:
        cache[("validation", tenant_id, fid)] = rows.get(fid)


def validation_for(db, row):
    cache = session_cache(db)
    key = ("validation", row.tenant_id, row.id)
    if key not in cache:
        cache[key] = db.get(FeedbackValidation, (row.tenant_id, row.id), populate_existing=True)
    return cache[key]


def preload_feedback_context(
    db: Session, tenant_id: int, policy, settings: dict, events: list[FeedbackEvent],
    extra_user_ids: set[int] | None = None,
    *,
    batch_reference_access: bool = False,
) -> None:
    if not events and not extra_user_ids:
        return
    if events:
        preload_validations(db, tenant_id, {row.id for row in events})
    user_ids = set(extra_user_ids or set())
    ref_ids: set[int] = set()
    sub_pairs: list[tuple[int, int | None]] = []
    for row in events:
        user_ids.add(row.actor_id)
        val = validation_for(db, row)
        if val is not None:
            user_ids.add(val.validator_id)
        ref_id = row.provenance.get("reference", {}).get("reference_id")
        if ref_id is not None:
            ref_ids.add(ref_id)
        sub_pairs.append((row.submission_id, row.revision_id))
    if user_ids:
        preload_users(db, tenant_id, user_ids)
    if ref_ids:
        preload_references(db, tenant_id, ref_ids)
    if sub_pairs:
        preload_source_contexts(db, tenant_id, settings, policy.retention_days, sub_pairs)
    if batch_reference_access and ref_ids:
        preload_reference_access(db, tenant_id, user_ids, ref_ids)


def validate_feedback(db: Session, actor: LearningActor, identifier: str, payload: ValidationInput):
    clear_session_cache(db)
    require_admin(db, actor)
    policy, settings = active_policy(db, actor.tenant_id, lock=True)
    row = get_scoped(db, FeedbackEvent, actor.tenant_id, identifier)
    if not can_inspect(db, actor, row):
        raise HTTPException(404, "Feedback unavailable")
    if row.actor_id == actor.user.id:
        raise HTTPException(403, "An independent administrator must validate feedback")
    state, reason = "eligible", "independent_review"
    if not current_event(db, row, policy, settings):
        state, reason = "quarantined", "source_unavailable"
    elif payload.decision == "reject":
        state, reason = "rejected", "review_rejected"
    elif payload.decision == "requires_clarification":
        state, reason = "quarantined", "clarification_required"
    elif row.kind not in ALL_FEEDBACK_POLICY_KINDS:
        state, reason = "observed", "source_cannot_change_ranking"
    validation = validation_for(db, row)
    if validation is None:
        validation = FeedbackValidation(tenant_id=actor.tenant_id, feedback_id=row.id)
        db.add(validation)
    elif validation.state == state and validation.validator_id == actor.user.id and validation.reason == reason:
        return event_view(row, validation)
    validation.validator_id, validation.state, validation.reason = actor.user.id, state, reason
    validation.updated_at = utc_now()
    audit(db, actor, "feedback_validated", {"fingerprint": row.fingerprint, "state": state, "reason": reason})
    db.flush()
    active = db.query(LearningVersion).filter_by(
        tenant_id=actor.tenant_id, scope_key=row.scope_key, state="active",
    ).first()
    if active is not None and not current_version(db, active, policy, settings):
        active.state = "suspended"
        active.revision += 1
        audit(db, actor, "version_suspended", {"checksum": active.checksum, "reason": "feedback_review_changed"})
    db.commit()
    return event_view(row, validation)


def eligible(db, row, policy, settings):
    validation = validation_for(db, row)
    if not (validation and validation.state == "eligible" and validation.validator_id != row.actor_id):
        return False
    validator = cached_user(db, validation.validator_id)
    return bool(
        validator is not None
        and is_admin(db, row.tenant_id, validation.validator_id)
        and can_inspect(db, LearningActor(validator, row.tenant_id), row)
        and current_event(db, row, policy, settings)
    )


def scope_feedback(db, tenant_id, scope_key, policy, kinds=None):
    target_kinds = tuple(sorted(kinds)) if kinds is not None else tuple(sorted(REFERENCE_KINDS))
    cache = session_cache(db)
    key = ("scope_feedback", tenant_id, scope_key, policy.revision, policy.retention_days, target_kinds)
    if key not in cache:
        cache[key] = db.query(FeedbackEvent).filter(
            FeedbackEvent.tenant_id == tenant_id, FeedbackEvent.scope_key == scope_key,
            FeedbackEvent.kind.in_(target_kinds),
            FeedbackEvent.created_at > utc_now() - timedelta(days=policy.retention_days),
        ).order_by(FeedbackEvent.created_at.desc(), FeedbackEvent.id).limit(MAX_CHECKED + 1).all()
    return cache[key]


def same_reference(row, target):
    return row.provenance["reference"] == target


def target_key_for_event(row: FeedbackEvent) -> tuple[str, object] | None:
    if row.kind in REFERENCE_KINDS:
        return ("reference", row.provenance["reference"])
    field = ADAPTER_KEY_FIELD.get(row.kind)
    if field and field in row.provenance.get("adapter", {}):
        return (field, row.provenance["adapter"][field])
    return None


def contradictory(db, rows, target, policy, settings, policy_kind: str = "retrieval_ranking_policy"):
    if policy_kind == "retrieval_ranking_policy":
        return any(
            row.kind == "reference_irrelevant" and same_reference(row, target) and eligible(db, row, policy, settings)
            for row in rows
        )
    return any(
        row.kind == "guidance_rejected" and eligible(db, row, policy, settings)
        for row in rows
    )


def source_rows(db, candidate):
    cache = session_cache(db)
    key = ("source_rows", candidate.tenant_id, candidate.id)
    if key not in cache:
        cache[key] = db.query(FeedbackEvent).join(LearningCandidateSource, and_(
            LearningCandidateSource.tenant_id == candidate.tenant_id,
            LearningCandidateSource.feedback_id == FeedbackEvent.id,
        )).filter(
            FeedbackEvent.tenant_id == candidate.tenant_id,
            LearningCandidateSource.candidate_id == candidate.id,
        ).order_by(FeedbackEvent.id).all()
    return cache[key]


def evidence_stamp(db, rows):
    return evidence_fingerprint(sorted(
        [row.id, review.validator_id, aware(review.updated_at).isoformat()] if (
            review := validation_for(db, row)
        ) else [row.id, None]
        for row in rows
    ))


def current_candidate(db, candidate, policy, settings, *, check_contradictions=True):
    if candidate.state in {"rejected", "invalidated", "superseded", "expired"} or (
        aware(candidate.expires_at) <= utc_now()
        or policy.revision != candidate.target["policy_revision"]
        or not is_admin(db, candidate.tenant_id, candidate.creator_id)
    ):
        return False
    sources = source_rows(db, candidate)
    scope_rows = scope_feedback(db, candidate.tenant_id, candidate.scope_key, policy) if check_contradictions else []
    preload_feedback_context(db, candidate.tenant_id, policy, settings, sources + scope_rows, {candidate.creator_id})
    if len(sources) != candidate.target["source_count"] or (
        evidence_stamp(db, sources) != candidate.target["evidence_stamp"]
    ) or not all(
        eligible(db, source, policy, settings) for source in sources
    ):
        return False
    if not check_contradictions:
        return True
    policy_kind = candidate.target.get("kind", "retrieval_ranking_policy")
    work_scope = candidate.target.get("scope", {})
    work_scope_key = evidence_fingerprint(work_scope)
    if policy_kind == "retrieval_ranking_policy":
        scope_rows = scope_feedback(db, candidate.tenant_id, work_scope_key, policy)
        target_val = candidate.target["reference"]
    else:
        seed_kind = next(k for k, v in PROMOTABLE_KINDS.items() if v == policy_kind)
        scope_rows = scope_feedback(db, candidate.tenant_id, work_scope_key, policy, kinds={seed_kind, "guidance_rejected"})
        key_field = ADAPTER_KEY_FIELD[seed_kind]
        target_val = candidate.target[key_field]
    return len(scope_rows) <= MAX_CHECKED and not contradictory(
        db, scope_rows, target_val, policy, settings, policy_kind=policy_kind,
    )


def candidate_view(db, actor, candidate, policy, settings):
    sources = source_rows(db, candidate)
    if not sources or not all(can_inspect(db, actor, row) for row in sources):
        raise HTTPException(404, "Learning candidate unavailable")
    state = candidate.state if current_candidate(db, candidate, policy, settings) else (
        "expired" if aware(candidate.expires_at) <= utc_now() else
        candidate.state if candidate.state in {"superseded", "rejected"} else "invalidated"
    )
    return {
        "id": candidate.id, "state": state, "fingerprint": candidate.fingerprint, "target": candidate.target,
        "expires_at": candidate.expires_at, "source_ids": [row.id for row in sources], "provider_invocations": 0,
    }


def create_candidate(db: Session, actor: LearningActor, payload: CandidateInput):
    clear_session_cache(db)
    require_admin(db, actor)
    policy, settings = active_policy(db, actor.tenant_id, lock=True)
    seed = get_scoped(db, FeedbackEvent, actor.tenant_id, payload.feedback_id)
    if not can_inspect(db, actor, seed):
        raise HTTPException(404, "Feedback unavailable")
    policy_kind = PROMOTABLE_KINDS.get(seed.kind)
    if policy_kind is None or not eligible(db, seed, policy, settings):
        raise HTTPException(422, "Current independently reviewed promotable evidence is required")
    target_pair = target_key_for_event(seed)
    if target_pair is None:
        raise HTTPException(422, "Feedback adapter target is missing")
    target_field, target_val = target_pair
    if policy_kind == "retrieval_ranking_policy":
        rows = scope_feedback(db, actor.tenant_id, seed.scope_key, policy)
    else:
        rows = scope_feedback(db, actor.tenant_id, seed.scope_key, policy, kinds={seed.kind, "guidance_rejected"})
    if len(rows) > MAX_CHECKED:
        raise HTTPException(409, "Evidence scope exceeds bounded verification coverage")
    if contradictory(db, rows, target_val, policy, settings, policy_kind=policy_kind):
        raise HTTPException(409, "Reviewed feedback contradicts candidate promotion")
    by_work = {}
    for row in rows:
        if len(by_work) >= MAX_CASES:
            break
        if (
            row.kind == seed.kind and row.submission_id not in by_work
            and target_key_for_event(row) == target_pair
            and can_inspect(db, actor, row) and eligible(db, row, policy, settings)
        ):
            by_work[row.submission_id] = row
    sources = list(by_work.values())
    if len(sources) < policy.minimum_cases:
        raise HTTPException(422, "Insufficient independent submissions for this scope")
    if len({row.actor_id for row in sources}) < 2:
        raise HTTPException(422, "More than one independent feedback contributor is required")
    source_stamp = evidence_stamp(db, sources)
    c_scope_key = candidate_scope_key(seed.provenance["evidence"]["scope"], policy_kind)
    fingerprint = evidence_fingerprint([c_scope_key, policy_kind, target_val, policy.revision, source_stamp])
    existing = db.query(LearningCandidate).filter_by(tenant_id=actor.tenant_id, fingerprint=fingerprint).first()
    if existing is not None:
        return candidate_view(db, actor, existing, policy, settings)
    prior = db.query(LearningCandidate).filter(
        LearningCandidate.tenant_id == actor.tenant_id, LearningCandidate.scope_key == c_scope_key,
        LearningCandidate.state.in_(["candidate", "shadowed"]),
    ).all()
    for item in prior:
        if item.target.get(target_field) == target_val:
            item.state = "superseded"
    target_payload = {
        "kind": policy_kind, "scope": seed.provenance["evidence"]["scope"],
        target_field: target_val, "source_count": len(sources), "policy_revision": policy.revision,
        "confidence": "independently_reviewed", "evidence_stamp": source_stamp,
    }
    if policy_kind == "retrieval_ranking_policy":
        target_payload["limit"] = "equal_relevance_only"
    candidate = LearningCandidate(
        id=str(uuid4()), tenant_id=actor.tenant_id, creator_id=actor.user.id, scope_key=c_scope_key,
        fingerprint=fingerprint, state="candidate", target=target_payload,
        expires_at=min(aware(item.created_at) for item in sources) + timedelta(days=policy.retention_days),
    )
    db.add(candidate)
    db.flush()
    db.add_all(LearningCandidateSource(
        tenant_id=actor.tenant_id, candidate_id=candidate.id, feedback_id=row.id,
    ) for row in sources)
    audit(db, actor, "candidate_created", {"fingerprint": fingerprint, "source_count": len(sources)})
    db.commit()
    return candidate_view(db, actor, candidate, policy, settings)


def heldout_rows(db, run):
    cache = session_cache(db)
    key = ("heldout_rows", run.tenant_id, run.id)
    if key not in cache:
        cache[key] = db.query(FeedbackEvent).join(LearningShadowSource, and_(
            LearningShadowSource.tenant_id == run.tenant_id, LearningShadowSource.feedback_id == FeedbackEvent.id,
        )).filter(FeedbackEvent.tenant_id == run.tenant_id, LearningShadowSource.run_id == run.id).all()
    return cache[key]


def current_shadow(db, run, policy, settings):
    rows = heldout_rows(db, run)
    preload_feedback_context(db, run.tenant_id, policy, settings, rows, {run.operator_id})
    return bool(
        run.passed and len(rows) == run.metrics["label_count"]
        and evidence_stamp(db, rows) == run.metrics["evidence_stamp"]
        and is_admin(db, run.tenant_id, run.operator_id)
        and all(eligible(db, row, policy, settings) for row in rows)
    )


def run_view(run):
    return {"id": run.id, "candidate_id": run.candidate_id, "baseline": run.baseline,
            "metrics": run.metrics, "passed": run.passed, "provider_invocations": 0}


def reference_tie_key(reference_id: int, preferred_id: int | None) -> tuple[int, int]:
    return int(reference_id != preferred_id), reference_id


def evaluate_shadow(db: Session, actor: LearningActor, candidate_id: str, payload: ShadowInput):
    clear_session_cache(db)
    require_admin(db, actor)
    policy, settings = active_policy(db, actor.tenant_id, lock=True)
    candidate = get_scoped(db, LearningCandidate, actor.tenant_id, candidate_id)
    candidate_view(db, actor, candidate, policy, settings)
    if candidate.creator_id == actor.user.id:
        raise HTTPException(403, "A different administrator must run shadow evaluation")
    if not current_candidate(db, candidate, policy, settings, check_contradictions=False) or candidate.state not in {
        "candidate", "shadowed", "requires_clarification",
    }:
        raise HTTPException(409, "Learning candidate is unavailable")
    if len(set(payload.feedback_ids)) != len(payload.feedback_ids):
        raise HTTPException(422, "A holdout cannot contain duplicate labels")
    training = source_rows(db, candidate)
    training_work = {row.submission_id for row in training}
    training_people = {row.actor_id for row in training} | {validation_for(db, row).validator_id for row in training}
    rows = db.query(FeedbackEvent).filter(
        FeedbackEvent.tenant_id == actor.tenant_id, FeedbackEvent.id.in_(payload.feedback_ids),
    ).all()
    if len(rows) != len(payload.feedback_ids):
        raise HTTPException(404, "Holdout evidence unavailable")
    preload_feedback_context(db, actor.tenant_id, policy, settings, rows, {actor.user.id, candidate.creator_id})
    policy_kind = candidate.target.get("kind", "retrieval_ranking_policy")
    work_scope_key = evidence_fingerprint(candidate.target.get("scope", {}))
    pairs = {}
    for row in rows:
        if (
            row.scope_key != work_scope_key or row.submission_id in training_work
            or aware(row.created_at) <= aware(candidate.created_at) or row.actor_id in training_people
            or row.actor_id in {actor.user.id, candidate.creator_id}
            or not can_inspect(db, actor, row) or not eligible(db, row, policy, settings)
            or validation_for(db, row).validator_id in training_people
        ):
            raise HTTPException(422, "Holdout feedback must be current, later, and independent")
        pairs.setdefault(row.submission_id, []).append(row)
    if len(pairs) < policy.minimum_holdout:
        raise HTTPException(422, "Insufficient held-out cases")
    baseline_hits = candidate_hits = regressions = 0
    baseline_name = POLICY_BASELINES.get(policy_kind, BASELINE)
    if policy_kind == "retrieval_ranking_policy":
        preferred = candidate.target["reference"]["reference_id"]
        for pair in pairs.values():
            reference_ids = {row.provenance["reference"]["reference_id"] for row in pair}
            if (
                len(pair) != 2 or len(reference_ids) != 2 or preferred not in reference_ids
                or {row.kind for row in pair} != REFERENCE_KINDS
            ):
                raise HTTPException(422, "Each holdout needs two distinct reference judgments")
            if db.query(ReferenceDocument.category).filter(
                ReferenceDocument.tenant_id == actor.tenant_id, ReferenceDocument.id.in_(reference_ids),
            ).distinct().count() != 1:
                raise HTTPException(422, "The comparison must be within one reference category")
            useful = next(row.provenance["reference"]["reference_id"] for row in pair if row.kind == "reference_useful")
            base_hit = min(reference_ids, key=lambda identifier: reference_tie_key(identifier, None)) == useful
            learned_hit = min(reference_ids, key=lambda identifier: reference_tie_key(identifier, preferred)) == useful
            baseline_hits += base_hit
            candidate_hits += learned_hit
            regressions += base_hit and not learned_hit
    else:
        seed_kind = next(k for k, v in PROMOTABLE_KINDS.items() if v == policy_kind)
        key_field = ADAPTER_KEY_FIELD[seed_kind]
        expected_val = candidate.target[key_field]
        for case_rows in pairs.values():
            if not all(row.kind in {seed_kind, "guidance_rejected", "verified_outcome"} for row in case_rows):
                raise HTTPException(422, "Holdout evidence kind does not match candidate policy")
            has_positive = any(
                row.kind == seed_kind and row.provenance.get("adapter", {}).get(key_field) == expected_val
                for row in case_rows
            )
            has_negative = any(
                row.kind == "guidance_rejected"
                or (row.kind == seed_kind and row.provenance.get("adapter", {}).get(key_field) != expected_val)
                for row in case_rows
            )
            if has_negative:
                regressions += 1
            elif has_positive:
                candidate_hits += 1
    case_count = len(pairs)
    precision = round(candidate_hits / max(candidate_hits + regressions, 1), 4)
    recall = round(candidate_hits / max(case_count, 1), 4)
    false_learning_rate = round(regressions / max(case_count, 1), 4)
    stamp = evidence_stamp(db, rows)
    fingerprint = evidence_fingerprint([candidate.fingerprint, baseline_name, stamp])
    prior = db.query(LearningShadowRun).filter_by(tenant_id=actor.tenant_id, fingerprint=fingerprint).first()
    if prior is not None:
        return run_view(prior)
    run = LearningShadowRun(
        id=str(uuid4()), tenant_id=actor.tenant_id, candidate_id=candidate.id, operator_id=actor.user.id,
        baseline=baseline_name, fingerprint=fingerprint, passed=candidate_hits > baseline_hits and regressions == 0,
        metrics={
            "case_count": case_count, "label_count": len(rows), "baseline_hits": baseline_hits,
            "candidate_hits": candidate_hits, "regressions": regressions,
            "precision": precision, "recall": recall, "false_learning_rate": false_learning_rate,
            "evidence_stamp": stamp,
        },
    )
    db.add(run)
    db.flush()
    db.add_all(LearningShadowSource(tenant_id=actor.tenant_id, run_id=run.id, feedback_id=row.id) for row in rows)
    if run.passed:
        candidate.state = "shadowed"
    audit(db, actor, "shadow_evaluated", {"fingerprint": fingerprint, "passed": run.passed})
    db.commit()
    return run_view(run)


def decide_candidate(db: Session, actor: LearningActor, candidate_id: str, payload: Decision):
    clear_session_cache(db)
    require_admin(db, actor)
    policy, settings = active_policy(db, actor.tenant_id, lock=True)
    candidate = get_scoped(db, LearningCandidate, actor.tenant_id, candidate_id)
    candidate_view(db, actor, candidate, policy, settings)
    if actor.user.id == candidate.creator_id:
        raise HTTPException(403, "An independent administrator must decide the candidate")
    if payload.decision != "approve":
        if candidate.state == "approved" or candidate.state in {"rejected", "superseded", "invalidated"}:
            raise HTTPException(409, "Candidate cannot transition through review")
        candidate.state = "rejected" if payload.decision == "reject" else "requires_clarification"
        candidate.reason = payload.reason
        audit(db, actor, "candidate_decided", {"fingerprint": candidate.fingerprint, "state": candidate.state,
                                               "reason": payload.reason})
        db.commit()
        return {"id": candidate.id, "state": candidate.state}
    if not payload.run_id or payload.reason != "evidence_reviewed":
        raise HTTPException(422, "Approval requires a passing shadow run and reviewed evidence")
    run = get_scoped(db, LearningShadowRun, actor.tenant_id, payload.run_id)
    if (
        run.candidate_id != candidate.id or candidate.state != "shadowed" or not current_shadow(db, run, policy, settings)
        or not current_candidate(db, candidate, policy, settings)
    ):
        raise HTTPException(409, "Current passing evaluation is required")
    if actor.user.id == run.operator_id or not all(
        can_inspect(db, actor, row) and validation_for(db, row).validator_id != actor.user.id
        for row in source_rows(db, candidate) + heldout_rows(db, run)
    ):
        raise HTTPException(403, "Approval requires an independent reviewer authorized for all sources")
    candidate.state = "approved"
    row = LearningVersion(
        id=str(uuid4()), tenant_id=actor.tenant_id, candidate_id=candidate.id, run_id=run.id,
        approver_id=actor.user.id, scope_key=candidate.scope_key, state="approved", revision=1,
        checksum=evidence_fingerprint([candidate.fingerprint, run.fingerprint]),
    )
    db.add(row)
    audit(db, actor, "candidate_approved", {"checksum": row.checksum})
    db.commit()
    return version_view(row)


def version_view(row):
    return {key: getattr(row, key) for key in (
        "id", "candidate_id", "run_id", "state", "revision", "checksum", "rollout_percent",
    )}


def current_version(db, row, policy, settings, *, candidate=None, run=None):
    cache = session_cache(db)
    key = (
        "current_version", row.tenant_id, row.id, row.revision, row.checksum,
        policy.revision, settings.get("policy_revision"),
    )
    if key not in cache:
        if candidate is None:
            candidate = get_scoped(db, LearningCandidate, row.tenant_id, row.candidate_id)
        if run is None:
            run = get_scoped(db, LearningShadowRun, row.tenant_id, row.run_id)
        sources = source_rows(db, candidate)
        heldout = heldout_rows(db, run)
        policy_kind = candidate.target.get("kind", "retrieval_ranking_policy")
        work_scope_key = evidence_fingerprint(candidate.target.get("scope", {}))
        if policy_kind == "retrieval_ranking_policy":
            scope_rows = scope_feedback(db, candidate.tenant_id, work_scope_key, policy)
        else:
            seed_kind = next(k for k, v in PROMOTABLE_KINDS.items() if v == policy_kind)
            scope_rows = scope_feedback(db, candidate.tenant_id, work_scope_key, policy, kinds={seed_kind, "guidance_rejected"})
        preload_feedback_context(
            db, row.tenant_id, policy, settings, sources + heldout + scope_rows,
            {row.approver_id, candidate.creator_id, run.operator_id},
            batch_reference_access=True,
        )
        approver = cached_user(db, row.approver_id)
        cache[key] = (
            candidate.state == "approved" and approver is not None and is_admin(db, row.tenant_id, row.approver_id)
            and row.checksum == evidence_fingerprint([candidate.fingerprint, run.fingerprint])
            and current_candidate(db, candidate, policy, settings) and current_shadow(db, run, policy, settings)
            and all(can_inspect(db, LearningActor(approver, row.tenant_id), item)
                    for item in sources + heldout)
        )
    return cache[key]


def transition_version(db: Session, actor: LearningActor, version_id: str, action: str, payload: Transition):
    clear_session_cache(db)
    require_admin(db, actor)
    policy, settings = active_policy(db, actor.tenant_id, lock=True)
    row = db.query(LearningVersion).filter_by(
        tenant_id=actor.tenant_id, id=version_id,
    ).with_for_update().first()
    if row is None:
        raise HTTPException(404, "Learning record unavailable")
    candidate = get_scoped(db, LearningCandidate, actor.tenant_id, row.candidate_id)
    candidate_view(db, actor, candidate, policy, settings)
    if row.revision != payload.expected_revision:
        raise HTTPException(409, "Learning version changed")
    if action == "suspend":
        if row.state != "active":
            raise HTTPException(409, "Only an active version can be suspended")
        row.state = "suspended"
    else:
        if not current_version(db, row, policy, settings):
            raise HTTPException(409, "Version evidence is unavailable")
        previous = db.query(LearningVersion).filter_by(
            tenant_id=actor.tenant_id, scope_key=row.scope_key, state="active",
        ).with_for_update().first()
        if action == "activate" and row.state not in {"approved", "suspended"}:
            raise HTTPException(409, "Version is not ready for activation")
        if action == "rollback" and (previous is None or row.state != "superseded"):
            raise HTTPException(409, "An eligible prior version is required")
        if previous is not None:
            previous.state = "superseded"
            previous.revision += 1
            db.flush()
        row.state, row.rollout_percent = "active", payload.rollout_percent
    row.revision += 1
    audit(db, actor, f"version_{action}", {"checksum": row.checksum, "revision": row.revision})
    db.commit()
    return version_view(row)


def erase_feedback(db: Session, row: FeedbackEvent) -> None:
    clear_session_cache(db)
    tenant_id = row.tenant_id
    candidates = db.query(LearningCandidateSource.candidate_id).filter_by(tenant_id=tenant_id, feedback_id=row.id)
    runs = db.query(LearningShadowSource.run_id).filter_by(tenant_id=tenant_id, feedback_id=row.id)
    holdout_candidates = db.query(LearningShadowRun.candidate_id).filter(
        LearningShadowRun.tenant_id == tenant_id, LearningShadowRun.id.in_(runs.statement),
    )
    db.query(LearningCandidate).filter(
        LearningCandidate.tenant_id == tenant_id, or_(
            LearningCandidate.id.in_(candidates.statement), LearningCandidate.id.in_(holdout_candidates.statement),
        ),
    ).delete(synchronize_session=False)
    db.delete(row)
    db.flush()


def purge(db: Session, actor: LearningActor, limit: int, after: str | None):
    from app.feedback import member, policies
    from app.models import HostFeedbackEvent

    clear_session_cache(db)
    require_admin(db, actor)
    policy, settings = policies(db, actor.tenant_id, lock=True)
    policy_active = bool(
        policy and policy.enabled and settings.get("enabled")
        and settings.get("submitted_work_enabled") and settings.get("notice_delivered")
    )
    query = db.query(FeedbackEvent).filter_by(tenant_id=actor.tenant_id)
    if after:
        query = query.filter(FeedbackEvent.id > after)
    rows = query.order_by(FeedbackEvent.id).limit(limit + 1).all()
    removed = 0
    for row in rows[:limit]:
        if not policy_active or not current_event(db, row, policy, settings):
            erase_feedback(db, row)
            removed += 1
    host_query = db.query(HostFeedbackEvent).filter_by(tenant_id=actor.tenant_id)
    if after:
        host_query = host_query.filter(HostFeedbackEvent.id > after)
    host_rows = host_query.order_by(HostFeedbackEvent.id).limit(limit + 1).all()
    host_removed = 0
    enrolled = set(settings.get("employee_ids", []))
    cutoff = utc_now() - timedelta(days=policy.retention_days) if policy else None
    for hrow in host_rows[:limit]:
        actor_depts = departments(db, actor.tenant_id, hrow.actor_id)
        if (
            not policy_active
            or hrow.actor_id not in enrolled
            or member(db, actor.tenant_id, hrow.actor_id) is None
            or len(actor_depts) > 1
            or (cutoff is not None and aware(hrow.created_at) <= cutoff)
        ):
            db.delete(hrow)
            host_removed += 1
    cursor = rows[limit - 1].id if len(rows) > limit else (
        host_rows[limit - 1].id if len(host_rows) > limit else None
    )
    audit(db, actor, "retention_page", {
        "removed": removed, "host_removed": host_removed, "scanned": len(rows[:limit]),
    })
    db.commit()
    return {"removed": removed, "host_removed": host_removed, "next": cursor, "provider_invocations": 0}


def reset_restored_learning(db: Session) -> dict:
    from app.models import HostFeedbackEvent

    clear_session_cache(db)
    disabled = db.query(LearningPolicy).filter_by(enabled=True).update(
        {LearningPolicy.enabled: False, LearningPolicy.revision: LearningPolicy.revision + 1},
        synchronize_session=False,
    )
    db.query(HostFeedbackEvent).delete(synchronize_session=False)
    db.query(LearningCandidate).delete(synchronize_session=False)
    removed = db.query(FeedbackEvent).delete(synchronize_session=False)
    db.commit()
    return {"learning_policies_disabled": disabled, "feedback_removed": removed}


def scope_precedence_candidates(scope: dict, user_id: int) -> list[dict]:
    """Return deterministic scope dicts ordered from most specific to broadest."""
    base = {k: v for k, v in scope.items() if k not in {"adaptation_scope", "adaptation_scope_id"}}
    candidates: list[dict] = []
    if "adaptation_scope" in scope:
        candidates.append(dict(scope))
    else:
        candidates.append(dict(base))
    candidates.append({**base, "adaptation_scope": "individual", "adaptation_scope_id": str(user_id)})
    if base.get("product_id") is not None:
        candidates.append({**base, "adaptation_scope": "product", "adaptation_scope_id": str(base["product_id"])})
    if base.get("brand"):
        candidates.append({**base, "adaptation_scope": "brand", "adaptation_scope_id": str(base["brand"])})
    if base.get("task_id"):
        candidates.append({**base, "adaptation_scope": "task", "adaptation_scope_id": str(base["task_id"])})
    if base.get("role_id"):
        candidates.append({**base, "adaptation_scope": "role", "adaptation_scope_id": str(base["role_id"])})
    if base.get("department_id") is not None:
        candidates.append({**base, "adaptation_scope": "department", "adaptation_scope_id": str(base["department_id"])})
    candidates.append({**base, "adaptation_scope": "tenant"})
    seen: set[str] = set()
    ordered: list[dict] = []
    for item in candidates:
        fp = evidence_fingerprint(item)
        if fp not in seen:
            seen.add(fp)
            ordered.append(item)
    return ordered


def active_scoped_policy(
    db, actor: LearningActor, scope: dict, policy_kind: str = "retrieval_ranking_policy",
) -> tuple[dict, str, LearningVersion] | None:
    """Return the highest-precedence active, authorized policy target for a server-verified scope."""
    from app.feedback import member, policies

    cache = session_cache(db)
    cache_key = ("active_scoped_policy", actor.tenant_id, actor.user.id, policy_kind, evidence_fingerprint(scope))
    if cache_key in cache:
        return cache[cache_key]
    policy, settings = policies(db, actor.tenant_id)
    if (
        not policy or not policy.enabled or not settings.get("enabled") or not settings.get("submitted_work_enabled")
        or not settings.get("notice_delivered") or actor.user.id not in settings.get("employee_ids", [])
    ):
        cache[cache_key] = None
        return None
    membership = member(db, actor.tenant_id, actor.user.id)
    if membership is None or scope.get("role_id") not in (membership.subroles or []):
        cache[cache_key] = None
        return None
    actor_departments = departments(db, actor.tenant_id, actor.user.id)
    if len(actor_departments) > 1 or scope.get("department_id") != (actor_departments[0] if actor_departments else None):
        cache[cache_key] = None
        return None
    ordered_keys = [candidate_scope_key(item, policy_kind) for item in scope_precedence_candidates(scope, actor.user.id)]
    versions = {
        version.scope_key: (version, candidate, run)
        for version, candidate, run in db.query(LearningVersion, LearningCandidate, LearningShadowRun).select_from(
            LearningVersion,
        ).outerjoin(
            LearningCandidate,
            and_(LearningCandidate.id == LearningVersion.candidate_id,
                 LearningCandidate.tenant_id == LearningVersion.tenant_id),
        ).outerjoin(
            LearningShadowRun,
            and_(LearningShadowRun.id == LearningVersion.run_id,
                 LearningShadowRun.tenant_id == LearningVersion.tenant_id),
        ).filter(
            LearningVersion.tenant_id == actor.tenant_id,
            LearningVersion.scope_key.in_(ordered_keys),
            LearningVersion.state == "active",
        ).populate_existing()
    }
    rollout_bucket = int(evidence_fingerprint([actor.tenant_id, actor.user.id])[:8], 16) % 100
    for key in ordered_keys:
        match = versions.get(key)
        if match is None:
            continue
        version, candidate, run = match
        if rollout_bucket >= version.rollout_percent:
            continue
        if candidate is None:
            raise HTTPException(404, "Learning record unavailable")
        if candidate.target.get("kind") != policy_kind:
            continue
        if run is None:
            raise HTTPException(404, "Learning record unavailable")
        if not current_version(db, version, policy, settings, candidate=candidate, run=run):
            continue
        result = candidate.target, version.checksum, version
        cache[cache_key] = result
        return result
    cache[cache_key] = None
    return None


def preferred_reference(db, actor: LearningActor, scope: dict, references: set[tuple[int, int]] | None = None):
    """Return a current, authorized reference preference for a server-verified scope."""
    cache = session_cache(db)
    cache_key = ("preferred_reference", actor.tenant_id, actor.user.id, evidence_fingerprint(scope),
                 tuple(sorted(references)) if references is not None else None)
    if cache_key in cache:
        return cache[cache_key]
    resolved = active_scoped_policy(db, actor, scope, "retrieval_ranking_policy")
    if resolved is None:
        cache[cache_key] = None
        return None
    target, checksum, _version = resolved
    ref = target["reference"]
    identity = ref["reference_id"], ref["reference_version"]
    if references is not None and identity not in references:
        cache[cache_key] = None
        return None
    document = cached_reference(db, actor.tenant_id, identity[0])
    if (
        document is None or document.version != identity[1] or document.approval_status != "approved"
        or not reference_access(db, actor.tenant_id, actor.user, document, scope["role_id"])
    ):
        cache[cache_key] = None
        return None
    result = identity, checksum
    cache[cache_key] = result
    return result


def monitor(db, actor, limit, after):
    from app.feedback import policies

    clear_session_cache(db)
    require_admin(db, actor)
    policy, settings = policies(db, actor.tenant_id, lock=True)
    query = db.query(LearningVersion).filter_by(tenant_id=actor.tenant_id, state="active")
    if after:
        query = query.filter(LearningVersion.id > after)
    rows = query.order_by(LearningVersion.id).limit(limit + 1).all()
    suspended = 0
    missing_outcome_evidence = 0
    for row in rows[:limit]:
        if not policy or not policy.enabled or not settings.get("enabled") or not settings.get(
            "submitted_work_enabled"
        ) or not current_version(db, row, policy, settings):
            row.state = "suspended"
            row.revision += 1
            suspended += 1
        else:
            has_outcome = db.query(FeedbackEvent.id).filter(
                FeedbackEvent.tenant_id == actor.tenant_id,
                FeedbackEvent.kind == "verified_outcome",
                FeedbackEvent.created_at >= row.created_at,
            ).first()
            if has_outcome is None:
                missing_outcome_evidence += 1
    report = {
        "checked": len(rows[:limit]), "suspended": suspended,
        "healthy": len(rows[:limit]) - suspended,
        "missing_outcome_evidence": missing_outcome_evidence,
        "provider_invocations": 0,
    }
    audit(db, actor, "versions_monitored", report)
    db.commit()
    return {**report, "next": rows[limit - 1].id if len(rows) > limit else None}
