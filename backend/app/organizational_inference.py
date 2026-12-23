from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable, TypedDict

from sqlalchemy.orm import Session

from app.ai_provider import ProviderError, create_provider
from app.config import settings
from app.models import (
    WORKFLOW_PATTERN_ENTITY_TYPE,
    OrganizationalConflict,
    OrganizationalInference,
    OrganizationalInferenceSource,
    OrganizationalObservation,
    OrganizationalRelationship,
)
from app.organizational_evidence import build_evidence_inventory


class SupportingObservation(TypedDict):
    observation_id: str
    source_id: str
    source_version: int | str | None
    source_locator: str
    fingerprint: str


class ContradictoryObservation(TypedDict):
    observation_id: str
    source_id: str
    source_version: int | str | None
    source_locator: str
    fingerprint: str


class CandidateOrganizationalFunction(TypedDict):
    entity_type: str
    canonical_entity_key: str
    display_name: str
    interpretation: str
    supporting_observations: list[SupportingObservation]
    contradictory_observations: list[ContradictoryObservation]


class CandidateDepartment(TypedDict):
    entity_type: str
    canonical_entity_key: str
    display_name: str
    interpretation: str
    supporting_observations: list[SupportingObservation]


class CandidateTeam(TypedDict):
    entity_type: str
    canonical_entity_key: str
    display_name: str
    interpretation: str
    supporting_observations: list[SupportingObservation]


class CandidateProfessionalRole(TypedDict):
    entity_type: str
    canonical_entity_key: str
    display_name: str
    interpretation: str
    supporting_observations: list[SupportingObservation]


class CandidateEmployeeFunctionAssociation(TypedDict):
    entity_type: str
    canonical_entity_key: str
    display_name: str
    interpretation: str
    supporting_observations: list[SupportingObservation]


class CandidateEmployeeRoleInterpretation(TypedDict):
    entity_type: str
    canonical_entity_key: str
    display_name: str
    interpretation: str
    supporting_observations: list[SupportingObservation]


class CandidateResponsibilityInterpretation(TypedDict):
    entity_type: str
    canonical_entity_key: str
    display_name: str
    interpretation: str
    supporting_observations: list[SupportingObservation]


class OrganizationSpecificTerminology(TypedDict):
    term: str
    meaning: str
    supporting_observations: list[SupportingObservation]


class UnresolvedEntityInterpretation(TypedDict):
    entity_type: str
    canonical_entity_key: str
    interpretation: str
    missing_evidence: list[str]


def fingerprint(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _canonical_key(entity_type: str, display_name: str, stable_context: Iterable[Any] | None = None) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", display_name.strip().lower()).strip("-")
    context = "-".join(sorted({
        str(item).strip().lower()
        for item in (stable_context or [])
        if str(item).strip()
    }))
    if context:
        context_hash = hashlib.sha256(context.encode("utf-8")).hexdigest()[:12]
        return f"{entity_type}:{normalized or 'unresolved'}:{context_hash}"
    return f"{entity_type}:{normalized or 'unresolved'}"


def infer_organizational_entities(
    db: Session,
    *,
    tenant_id: int,
    session_id: str | None = None,
    objective: str = "Infer organizational entities from authorized evidence",
    limit: int = 200,
    created_by_user_id: int | None = None,
    provider: Any = None,
) -> dict[str, Any]:
    inventory = build_evidence_inventory(
        db,
        tenant_id=tenant_id,
        session_id=session_id,
        limit=limit,
    )
    candidates: list[dict[str, Any]] = []
    candidate_keys: set[tuple[str, str]] = set()
    inventory_source_by_id = {
        str(source["stable_source_id"]): source
        for source in inventory["sources"]
        if source["tenant_id"] == tenant_id
        and source["status"] not in {"revoked", "excluded"}
        and source["currentness"] not in {"stale", "superseded", "unavailable"}
    }

    def add_candidate(
        entity_type: str,
        display_name: str,
        interpretation: str,
        supporting: list[dict[str, Any]],
        *,
        contradictory: list[dict[str, Any]] | None = None,
        origin: str = "structured_record",
        verification: str = "supported",
    ) -> dict[str, Any]:
        name = str(display_name).strip()
        if not name:
            return {}
        key = _canonical_key(entity_type, name)
        identity = (entity_type, key)
        if identity in candidate_keys:
            return {}
        candidate_keys.add(identity)
        candidate = {
            "entity_type": entity_type,
            "canonical_entity_key": key,
            "display_name": name,
            "interpretation": interpretation,
            "supporting_observations": supporting,
            "contradictory_observations": contradictory or [],
            "origin": origin,
            "verification_state": verification,
        }
        candidates.append(candidate)
        return candidate

    observations = inventory["observations"]
    for item in observations:
        if item["relationship_type"] in {"employee_role", "employee_role_usage"}:
            role_name = str(item["target_id"]).strip()
            add_candidate(
                "professional_role",
                role_name,
                "An existing tenant role assignment or active role usage establishes this professional role.",
                [item],
            )
        if item["relationship_type"] == "role_responsibility":
            responsibility_name = str(item["target_id"]).strip()
            add_candidate(
                "responsibility",
                responsibility_name,
                "A structured responsibility is associated with an existing professional role.",
                [item],
            )
        if item["relationship_type"] in {"professional_role_task", "responsibility_task"}:
            task_name = str(item["target_id"]).strip()
            add_candidate(
                "organizational_function",
                task_name,
                "Published task evidence may represent an organization-specific function.",
                [item],
                verification="supported",
            )

    disputed_sources = [
        source for source in inventory["sources"]
        if source["source_type"] in {"onboarding_claim", "extracted_document_claim"}
        and source["verification_status"] == "disputed"
    ]
    for candidate in candidates:
        if disputed_sources:
            candidate["contradictory_observations"] = disputed_sources
            candidate["verification_state"] = "conflicting"

    ai_candidates: list[dict[str, Any]] = []
    provider_call_count = 0
    provider_input_tokens: int | None = None
    provider_output_tokens: int | None = None
    unresolved: list[UnresolvedEntityInterpretation] = []
    deterministic_entities = bool(candidates)
    historical_activity = any(
        item["relationship_type"] in {"employee_performed_task", "historical_employee_role", "submission_evaluated_under_task"}
        for item in observations
    )
    existing_confirmed = db.query(OrganizationalInference).filter(
        OrganizationalInference.tenant_id == tenant_id,
        OrganizationalInference.verification_state == "confirmed",
        OrganizationalInference.currentness == "current",
    ).all()
    existing_current = db.query(OrganizationalInference).filter(
        OrganizationalInference.tenant_id == tenant_id,
        OrganizationalInference.entity_type != WORKFLOW_PATTERN_ENTITY_TYPE,
        OrganizationalInference.currentness == "current",
    ).all()
    fallback_needed = (
        not deterministic_entities
        or (historical_activity and not any(
            item["entity_type"] in {"organizational_function", "candidate_department", "candidate_team"}
            for item in candidates
        ))
    )
    unchanged_inventory = False
    if existing_confirmed:
        unchanged_inventory = all(
            item.source_fingerprint in {source["content_fingerprint"] for source in inventory["sources"]}
            for item in existing_confirmed
        )
    if fallback_needed and not unchanged_inventory and (settings.GROQ_API_KEY or provider is not None):
        selected_provider = provider
        if selected_provider is None:
            try:
                selected_provider = create_provider()
            except ProviderError:
                selected_provider = None
        planner = getattr(selected_provider, "infer_organizational_entities", None)
        if callable(planner):
            try:
                result = planner(
                    {
                        "tenant_id": tenant_id,
                        "objective": objective,
                        "deterministic_observations": observations[: limit],
                        "inventory": {
                            "source_fingerprints": [
                                source["content_fingerprint"]
                                for source in inventory["sources"]
                            ][:limit],
                            "sufficiency": inventory["sufficiency"],
                        },
                        "previous_interpretations": [
                            {
                                "canonical_entity_key": item.canonical_entity_key,
                                "display_name": item.display_name,
                                "interpretation": item.interpretation_json,
                                "verification_state": item.verification_state,
                            }
                            for item in existing_confirmed
                        ],
                    }
                )
                provider_call_count = 1
                usage_records = getattr(selected_provider, "usage_records", None) or []
                if usage_records:
                    in_vals = [int(r["input_tokens"]) for r in usage_records if isinstance(r, dict) and r.get("input_tokens") is not None]
                    out_vals = [int(r["output_tokens"]) for r in usage_records if isinstance(r, dict) and r.get("output_tokens") is not None]
                    provider_input_tokens = sum(in_vals) if in_vals else None
                    provider_output_tokens = sum(out_vals) if out_vals else None
                if isinstance(result, dict):
                    ai_candidates = [
                        item for item in result.get("candidates", []) or []
                        if isinstance(item, dict)
                    ]
                    unresolved = [
                        item for item in result.get("unresolved", []) or []
                        if isinstance(item, dict)
                    ]
            except ProviderError:
                ai_candidates = []
                unresolved = [{
                    "entity_type": "organizational_interpretation",
                    "canonical_entity_key": "organizational_interpretation:provider-unavailable",
                    "interpretation": "Organizational inference could not be completed because the provider failed.",
                    "missing_evidence": ["bounded provider result"],
                }]

    for item in ai_candidates:
        entity_type = str(item.get("entity_type") or "organization_term").strip()
        display_name = str(item.get("display_name") or "").strip()
        if not display_name:
            continue
        source_ids = item.get("supporting_source_ids", []) or []
        locators = item.get("supporting_source_locators", []) or []
        if not isinstance(source_ids, list) or not isinstance(locators, list):
            continue
        supporting = [
            source for source in inventory["sources"]
            if str(source["stable_source_id"]) in {str(value) for value in source_ids}
            and str(source["stable_source_id"]) in inventory_source_by_id
        ]
        exact_locators = {
            str(source["source_locator"])
            for source in supporting
        }
        locator_values = {str(value) for value in locators}
        if not supporting or not locator_values or not locator_values.issubset(exact_locators):
            unresolved.append({
                "entity_type": entity_type,
                "canonical_entity_key": _canonical_key(entity_type, display_name),
                "interpretation": "AI candidate lacked valid tenant-authorized supporting evidence.",
                "missing_evidence": ["authorized observation identifier", "exact source locator"],
            })
            continue
        authority_claim = re.search(
            r"\b(?:approval authority|approver|managerial authority|permission|department membership|workflow)\b",
            str(item.get("interpretation") or ""),
            re.IGNORECASE,
        )
        if authority_claim:
            unresolved.append({
                "entity_type": entity_type,
                "canonical_entity_key": _canonical_key(entity_type, display_name),
                "interpretation": "Potential authority interpretation was not accepted as organizational evidence.",
                "missing_evidence": ["explicit authorized operational authority evidence"],
            })
            continue
        add_candidate(
            entity_type,
            display_name,
            str(item.get("interpretation") or "AI-assisted candidate interpretation"),
            supporting,
            origin="ai_derived_inference",
            verification="unverified",
        )

    now = datetime.now(timezone.utc)
    persisted_ids: list[str] = []
    conflict_ids: list[str] = []

    for candidate in candidates:
        key = (candidate["entity_type"], candidate["canonical_entity_key"])
        existing = db.query(OrganizationalInference).filter(
            OrganizationalInference.tenant_id == tenant_id,
            OrganizationalInference.canonical_entity_key == candidate["canonical_entity_key"],
            OrganizationalInference.entity_type == candidate["entity_type"],
            OrganizationalInference.currentness == "current",
        ).order_by(OrganizationalInference.inference_revision.desc()).first()
        source_payload = [
            {
                "source_type": item.get("source_type"),
                "source_id": item.get("source_id"),
                "source_version": item.get("source_version"),
                "source_locator": item.get("source_locator"),
                "content_fingerprint": item.get("content_fingerprint"),
            }
            for item in candidate["supporting_observations"]
        ]
        content_fingerprint = fingerprint({
            "entity_type": candidate["entity_type"],
            "canonical_entity_key": candidate["canonical_entity_key"],
            "display_name": candidate["display_name"],
            "interpretation": candidate["interpretation"],
            "sources": source_payload,
        })
        if existing is not None and existing.source_fingerprint == content_fingerprint:
            persisted_ids.append(existing.id)
            continue
        if (
            existing is not None
            and existing.verification_state == "confirmed"
            and candidate["origin"] != "structured_record"
        ):
            persisted_ids.append(existing.id)
            continue
        if existing is not None:
            existing.currentness = "superseded"
            existing.superseded_at = now
        inference = OrganizationalInference(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            session_id=session_id,
            entity_type=candidate["entity_type"],
            canonical_entity_key=candidate["canonical_entity_key"],
            display_name=candidate["display_name"],
            interpretation_json={
                "interpretation": candidate["interpretation"],
                "entity_type": candidate["entity_type"],
            },
            origin=candidate["origin"],
            verification_state=candidate["verification_state"],
            currentness="current",
            operational_authority="contextual_understanding_only",
            applicability="tenant",
            source_fingerprint=content_fingerprint,
            inference_revision=(existing.inference_revision + 1) if existing is not None else 1,
            supersedes_inference_id=existing.id if existing is not None else None,
            created_by_user_id=created_by_user_id,
        )
        db.add(inference)
        db.flush()
        persisted_ids.append(inference.id)

        seen_observation_ids: set[str] = set()
        for item in candidate["supporting_observations"]:
            observation = db.query(OrganizationalObservation).filter(
                OrganizationalObservation.tenant_id == tenant_id,
                OrganizationalObservation.source_type == item.get("source_type", ""),
                OrganizationalObservation.stable_source_id == str(item.get("source_id", "")),
                OrganizationalObservation.source_fingerprint == item.get("content_fingerprint", ""),
            ).first()
            if observation is None:
                observation = OrganizationalObservation(
                    id=str(uuid.uuid4()),
                    tenant_id=tenant_id,
                    session_id=session_id,
                    source_type=item.get("source_type", "unknown"),
                    stable_source_id=str(item.get("source_id", "")),
                    source_version=str(item.get("source_version")) if item.get("source_version") is not None else None,
                    source_locator=item.get("source_locator", ""),
                    observed_value_json={
                        "relationship_type": item.get("relationship_type"),
                        "subject_type": item.get("subject_type"),
                        "subject_id": item.get("subject_id"),
                        "target_type": item.get("target_type"),
                        "target_id": item.get("target_id"),
                    },
                    extraction_method=item.get("extraction_method", "deterministic_structured_record"),
                    origin="structured_record" if item.get("historical") else "structured_record",
                    verification_state=item.get("verification_status", "supported"),
                    currentness="historical" if item.get("historical") else "current",
                    source_fingerprint=item.get("content_fingerprint", fingerprint(item)),
                    observed_at=datetime.now(timezone.utc),
                )
                db.add(observation)
                db.flush()
            if observation.id not in seen_observation_ids:
                seen_observation_ids.add(observation.id)
                db.add(OrganizationalInferenceSource(
                    inference_id=inference.id,
                    observation_id=observation.id,
                    role="supporting",
                    rationale=candidate["interpretation"],
                ))
        for item in candidate["contradictory_observations"]:
            conflict = OrganizationalConflict(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                session_id=session_id,
                inference_id=inference.id,
                conflict_type="contradictory_observation",
                incompatible_source_ids=[str(item.get("source_id", ""))],
                unresolved=True,
            )
            db.add(conflict)
            db.flush()
            conflict_ids.append(conflict.id)

    candidate_keys = {
        (candidate["entity_type"], candidate["canonical_entity_key"])
        for candidate in candidates
    }
    for existing in existing_current:
        identity = (existing.entity_type, existing.canonical_entity_key)
        if identity not in candidate_keys:
            existing.currentness = "stale"
            existing.updated_at = now
    db.commit()

    inference_response: list[dict[str, Any]] = []
    for item_id in persisted_ids:
        inference = db.get(OrganizationalInference, item_id)
        if inference is None:
            continue
        inference_response.append({
            "id": inference.id,
            "tenant_id": inference.tenant_id,
            "session_id": inference.session_id,
            "entity_type": inference.entity_type,
            "canonical_entity_key": inference.canonical_entity_key,
            "display_name": inference.display_name,
            "interpretation": inference.interpretation_json,
            "origin": inference.origin,
            "verification_state": inference.verification_state,
            "currentness": inference.currentness,
            "operational_authority": inference.operational_authority,
            "applicability": inference.applicability,
            "source_fingerprint": inference.source_fingerprint,
            "inference_revision": inference.inference_revision,
            "supersedes_inference_id": inference.supersedes_inference_id,
            "created_at": inference.created_at,
            "updated_at": inference.updated_at,
            "superseded_at": inference.superseded_at,
        })

    return {
        "tenant_id": tenant_id,
        "session_id": session_id,
        "objective": objective,
        "inferences": inference_response,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "unresolved": unresolved,
        "conflict_ids": conflict_ids,
        "provider": {
            "available": bool(settings.GROQ_API_KEY),
            "call_count": provider_call_count,
            "provider_name": "groq",
            "model_name": settings.GROQ_MODEL,
            "input_tokens": provider_input_tokens,
            "output_tokens": provider_output_tokens,
            "estimated_cost": None,
            "estimated_cost_unavailable_reason": "reliable_model_pricing_unavailable",
        },
        "inventory_fingerprint": inventory["inventory_fingerprint"],
        "source_fingerprints": [source["content_fingerprint"] for source in inventory["sources"]],
    }
