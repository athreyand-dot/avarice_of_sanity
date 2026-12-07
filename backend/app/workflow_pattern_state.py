from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    WORKFLOW_PATTERN_ENTITY_TYPE, OrganizationalConflict, OrganizationalInference, OrganizationalInferenceSource,
)
from app.organizational_evidence import evidence_fingerprint

def pattern_scope(fact: dict) -> tuple[str, str, str] | None:
    task, role, modality = (fact.get(key) for key in ("task_id", "role_id", "modality"))
    if not isinstance(task, str) or not task or not isinstance(role, str) or not role:
        return None
    if modality not in ("text", "image", "video"):
        return None
    return task, role, modality


def pattern_key(scope: tuple[str, str, str]) -> str:
    return evidence_fingerprint(scope)


def patterns(db: Session, tenant_id: int):
    return db.query(OrganizationalInference).filter_by(tenant_id=tenant_id, entity_type=WORKFLOW_PATTERN_ENTITY_TYPE)


def _dependent_patterns(db: Session, tenant_id: int, observation_ids):
    linked = select(OrganizationalInferenceSource.inference_id).where(
        OrganizationalInferenceSource.observation_id.in_(observation_ids),
    )
    return patterns(db, tenant_id).filter(OrganizationalInference.id.in_(linked))


def invalidate_pattern_sources(db: Session, tenant_id: int, observation_ids) -> None:
    _dependent_patterns(db, tenant_id, observation_ids).filter_by(currentness="current").update(
        {"currentness": "stale"}, synchronize_session="fetch",
    )


def invalidate_pattern_scope(db: Session, tenant_id: int, fact: dict) -> None:
    scope = pattern_scope(fact)
    if scope is not None:
        patterns(db, tenant_id).filter_by(
            canonical_entity_key=pattern_key(scope), currentness="current",
        ).update({"currentness": "stale"}, synchronize_session="fetch")


def purge_pattern_source(db: Session, tenant_id: int, observation_id: str) -> None:
    affected = _dependent_patterns(db, tenant_id, [observation_id])
    ids = affected.with_entities(OrganizationalInference.id).statement
    db.query(OrganizationalConflict).filter(
        OrganizationalConflict.tenant_id == tenant_id,
        OrganizationalConflict.inference_id.in_(ids),
    ).delete(synchronize_session="fetch")
    affected.update({
        "currentness": "unavailable", "interpretation_json": {},
    }, synchronize_session="fetch")
    db.query(OrganizationalInferenceSource).filter(
        OrganizationalInferenceSource.inference_id.in_(ids),
        OrganizationalInferenceSource.observation_id == observation_id,
    ).delete(synchronize_session="fetch")
