from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.ai_provider import ProviderError, create_provider
from app.config import settings
from app.models import OrganizationalObservation, OrganizationalRelationship
from app.organizational_evidence import build_evidence_inventory


def _fingerprint(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def infer_organizational_relationships(
    db: Session,
    *,
    tenant_id: int,
    session_id: str | None = None,
    objective: str = "Infer organizational relationships from authorized evidence",
    limit: int = 200,
    created_by_user_id: int | None = None,
    provider: Any = None,
) -> dict[str, Any]:
    inventory = build_evidence_inventory(db, tenant_id=tenant_id, session_id=session_id, limit=limit)
    observations = inventory["observations"]
    candidates: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []

    def add_candidate(
        source_type: str,
        source_id: str,
        target_type: str,
        target_id: str,
        relationship_type: str,
        direction: str,
        supporting: list[dict[str, Any]],
        *,
        verification: str = "supported",
        rationale: str,
        origin: str = "structured_record",
        alternatives: list[str] | None = None,
        missing: list[str] | None = None,
        contradictory: list[dict[str, Any]] | None = None,
        materiality: str = "contextual",
    ) -> None:
        source_id = str(source_id).strip()
        target_id = str(target_id).strip()
        if not source_id or not target_id:
            return
        candidates.append({
            "source_entity_type": source_type,
            "source_entity_id": source_id,
            "target_entity_type": target_type,
            "target_entity_id": target_id,
            "relationship_type": relationship_type,
            "direction": direction,
            "supporting_observation_ids": [str(item["observation_id"]) for item in supporting],
            "contradictory_observation_ids": [str(item["observation_id"]) for item in (contradictory or [])],
            "origin": origin,
            "verification_state": verification,
            "rationale": rationale,
            "alternative_interpretations": alternatives or [],
            "missing_evidence": missing or [],
            "materiality": materiality,
            "supporting": supporting,
            "contradictory": contradictory or [],
        })

    for item in observations:
        relationship_type = item["relationship_type"]
        if relationship_type == "employee_role":
            add_candidate(
                "employee", str(item["subject_id"]), "professional_role", str(item["target_id"]),
                "employee_performs_professional_role", "outbound", [item],
                rationale="The existing membership explicitly assigns this professional role.",
            )
        elif relationship_type == "employee_role_usage":
            add_candidate(
                "employee", str(item["subject_id"]), "professional_role", str(item["target_id"]),
                "employee_performs_professional_role", "outbound", [item],
                verification="partially_supported",
                rationale="Active role usage is evidence of role participation, not a new formal assignment.",
                alternatives=["historical_role_usage", "formal_role_assignment"],
                materiality="low",
            )
        elif relationship_type == "role_responsibility":
            add_candidate(
                "professional_role", str(item["subject_id"]), "responsibility", str(item["target_id"]),
                "professional_role_owns_responsibility", "outbound", [item],
                rationale="The structured role-responsibility association establishes the responsibility link.",
            )
        elif relationship_type == "responsibility_task":
            add_candidate(
                "responsibility", str(item["subject_id"]), "task", str(item["target_id"]),
                "responsibility_relates_to_task", "outbound", [item],
                rationale="The published task explicitly associates this responsibility.",
            )
        elif relationship_type == "professional_role_task":
            add_candidate(
                "professional_role", str(item["subject_id"]), "task", str(item["target_id"]),
                "professional_role_performs_task", "outbound", [item],
                rationale="The published task version explicitly associates this professional role.",
            )
        elif relationship_type == "task_deliverable":
            add_candidate(
                "task", str(item["subject_id"]), "deliverable", str(item["target_id"]),
                "task_produces_deliverable", "outbound", [item],
                rationale="The published task definition explicitly declares this deliverable.",
            )
        elif relationship_type == "task_prerequisite":
            add_candidate(
                "task", str(item["subject_id"]), "task", str(item["target_id"]),
                "candidate_work_sequence", "outbound", [item],
                verification="ambiguous",
                rationale="A published prerequisite is structured sequence evidence, but it is not evidence of a blocking operational dependency.",
                alternatives=["candidate_blocking_dependency", "candidate_work_sequence"],
                missing=["explicit blocking dependency semantics"],
                materiality="contextual",
            )
        elif relationship_type == "task_input_value":
            add_candidate(
                "deliverable", str(item["target_id"]), "task", str(item["subject_id"]),
                "candidate_work_dependency", "outbound", [item],
                verification="ambiguous",
                rationale="A completed submission used a task input, but the evidence does not establish a mandatory dependency.",
                alternatives=["information_sharing", "advisory_dependency", "blocking_dependency"],
                missing=["explicit consumption or dependency authority"],
                materiality="contextual",
            )
        elif relationship_type == "employee_performed_task":
            add_candidate(
                "employee", str(item["subject_id"]), "task", str(item["target_id"]),
                "employee_performs_work", "outbound", [item],
                verification="partially_supported",
                rationale="Completed or approved historical work indicates participation; it does not establish current assignment.",
                alternatives=["historical_participation", "current_assignment"],
                missing=["current work assignment"],
                materiality="contextual",
            )

    # Chronology and shared terminology are never sufficient on their own.
    for item in observations:
        if item["relationship_type"] in {"submission_evaluated_under_task", "historical_employee_role"}:
            rejected.append({
                "observation_id": item["observation_id"],
                "reason": "Historical chronology or role usage alone cannot establish a current relationship.",
            })

    provider_call_count = 0
    provider_input_tokens: int | None = None
    provider_output_tokens: int | None = None
    semantic_sources = [
        source for source in inventory["sources"]
        if source["source_type"] in {"onboarding_claim", "extracted_document_claim", "approved_reference"}
        and source["status"] == "available"
        and source["currentness"] == "current"
    ]
    needs_ai = bool(semantic_sources) and not all(
        item["verification_state"] == "supported" for item in candidates
    )
    if needs_ai and (settings.GROQ_API_KEY or provider is not None):
        selected_provider = provider
        if selected_provider is None:
            try:
                selected_provider = create_provider()
            except ProviderError:
                selected_provider = None
        planner = getattr(selected_provider, "infer_organizational_relationships", None)
        if callable(planner) and observations:
            try:
                result = planner({
                    "tenant_id": tenant_id,
                    "objective": objective,
                    "observations": observations[:limit],
                    "existing_candidates": candidates[:limit],
                    "inventory_fingerprint": inventory["inventory_fingerprint"],
                })
                provider_call_count = 1
                usage_records = getattr(selected_provider, "usage_records", None) or []
                if usage_records:
                    in_vals = [int(r["input_tokens"]) for r in usage_records if isinstance(r, dict) and r.get("input_tokens") is not None]
                    out_vals = [int(r["output_tokens"]) for r in usage_records if isinstance(r, dict) and r.get("output_tokens") is not None]
                    provider_input_tokens = sum(in_vals) if in_vals else None
                    provider_output_tokens = sum(out_vals) if out_vals else None
                if isinstance(result, dict):
                    for item in result.get("candidates", []) or []:
                        if not isinstance(item, dict):
                            continue
                        source_ids = item.get("supporting_source_ids", []) or []
                        locators = item.get("supporting_source_locators", []) or []
                        if not isinstance(source_ids, list) or not isinstance(locators, list):
                            unresolved.append({"interpretation": "Invalid AI relationship output shape.", "missing_evidence": ["valid source identifiers"]})
                            continue
                        supporting = [
                            observation for observation in observations
                            if str(observation["source_id"]) in {str(value) for value in source_ids}
                            and observation["source_id"] in {
                                str(source["stable_source_id"]) for source in inventory["sources"]
                                if source["tenant_id"] == tenant_id
                            }
                            and str(observation["source_locator"]) in {str(value) for value in locators}
                        ]
                        relationship_type = str(item.get("relationship_type") or "").strip()
                        if not supporting or not relationship_type or relationship_type in {
                            "blocking_dependency", "approval_authority", "permission", "department_membership"
                        }:
                            unresolved.append({"interpretation": "AI relationship lacked valid evidence or requested an operational side effect.", "missing_evidence": ["authorized semantic evidence"]})
                            continue
                        text = str(item.get("interpretation") or "")
                        if any(term in text.lower() for term in ("approval authority", "permission", "department membership", "activate workflow")):
                            unresolved.append({"interpretation": "AI relationship exceeded organizational understanding boundaries.", "missing_evidence": ["explicit existing authorized configuration"]})
                            continue
                        add_candidate(
                            str(item.get("source_entity_type") or "organizational_entity"),
                            str(item.get("source_entity_id") or ""),
                            str(item.get("target_entity_type") or "organizational_entity"),
                            str(item.get("target_entity_id") or ""),
                            relationship_type,
                            str(item.get("direction") or "ambiguous"),
                            supporting,
                            verification=str(item.get("verification_state") or "partially_supported"),
                            rationale=text or "Bounded AI-assisted candidate relationship.",
                            origin="ai_derived_inference",
                            alternatives=list(item.get("alternative_interpretations") or []),
                            missing=list(item.get("missing_evidence") or []),
                            materiality=str(item.get("materiality") or "contextual"),
                        )
            except ProviderError:
                unresolved.append({"interpretation": "Relationship provider failed.", "missing_evidence": ["bounded provider result"]})

    now = datetime.now(timezone.utc)
    persisted: list[dict[str, Any]] = []
    reused_count = 0
    new_revision_count = 0
    seen: set[tuple[str, str, str, str]] = set()
    for candidate in candidates:
        identity = (
            candidate["source_entity_id"],
            candidate["target_entity_id"],
            candidate["relationship_type"],
            candidate["direction"],
        )
        if identity in seen:
            reused_count += 1
            continue
        seen.add(identity)
        evidence_payload = {
            "source_entity_id": candidate["source_entity_id"],
            "source_entity_type": candidate["source_entity_type"],
            "target_entity_id": candidate["target_entity_id"],
            "target_entity_type": candidate["target_entity_type"],
            "relationship_type": candidate["relationship_type"],
            "direction": candidate["direction"],
            "sources": [
                {
                    "source_id": item["source_id"],
                    "source_type": item["source_type"],
                    "source_version": item["source_version"],
                    "source_locator": item["source_locator"],
                    "fingerprint": item["content_fingerprint"],
                }
                for item in candidate["supporting"]
            ],
        }
        source_fingerprint = _fingerprint(evidence_payload)
        existing = db.query(OrganizationalRelationship).filter(
            OrganizationalRelationship.tenant_id == tenant_id,
            OrganizationalRelationship.source_entity_id == candidate["source_entity_id"],
            OrganizationalRelationship.target_entity_id == candidate["target_entity_id"],
            OrganizationalRelationship.relationship_type == candidate["relationship_type"],
            OrganizationalRelationship.direction == candidate["direction"],
            OrganizationalRelationship.currentness == "current",
        ).order_by(OrganizationalRelationship.inference_revision.desc()).first()
        if existing is not None and existing.source_fingerprint == source_fingerprint:
            reused_count += 1
            persisted.append(existing)
            continue
        if existing is not None:
            existing.currentness = "superseded"
            existing.superseded_at = now
        relationship = OrganizationalRelationship(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            session_id=session_id,
            source_entity_id=candidate["source_entity_id"],
            source_entity_type=candidate["source_entity_type"],
            target_entity_id=candidate["target_entity_id"],
            target_entity_type=candidate["target_entity_type"],
            relationship_type=candidate["relationship_type"],
            direction=candidate["direction"],
            supporting_observation_ids=candidate["supporting_observation_ids"],
            contradictory_observation_ids=candidate["contradictory_observation_ids"],
            source_fingerprint=source_fingerprint,
            evidence_versions_json={
                str(item["source_id"]): item["source_version"]
                for item in candidate["supporting"]
            },
            origin=candidate["origin"],
            verification_state=candidate["verification_state"],
            currentness="current",
            applicability="tenant",
            materiality=candidate["materiality"],
            rationale=candidate["rationale"],
            alternative_interpretations=candidate["alternative_interpretations"],
            missing_evidence=candidate["missing_evidence"],
            inference_revision=(existing.inference_revision + 1) if existing is not None else 1,
            supersedes_relationship_id=existing.id if existing is not None else None,
            activation_state="candidate",
            operational_authority="contextual_understanding_only",
            created_by_user_id=created_by_user_id,
        )
        db.add(relationship)
        db.flush()
        persisted.append(relationship)
        new_revision_count += 1

        for item in candidate["supporting"]:
            observation = db.query(OrganizationalObservation).filter(
                OrganizationalObservation.tenant_id == tenant_id,
                OrganizationalObservation.source_type == item["source_type"],
                OrganizationalObservation.stable_source_id == str(item["source_id"]),
                OrganizationalObservation.source_fingerprint == item["content_fingerprint"],
            ).first()
            if observation is None:
                db.add(OrganizationalObservation(
                    id=str(item["observation_id"]),
                    tenant_id=tenant_id,
                    session_id=session_id,
                    source_type=item["source_type"],
                    stable_source_id=str(item["source_id"]),
                    source_version=str(item["source_version"]) if item["source_version"] is not None else None,
                    source_locator=item["source_locator"],
                    observed_value_json={
                        "relationship_type": item["relationship_type"],
                        "subject_type": item["subject_type"],
                        "subject_id": item["subject_id"],
                        "target_type": item["target_type"],
                        "target_id": item["target_id"],
                    },
                    extraction_method=item["extraction_method"],
                    origin="structured_record",
                    verification_state=item["verification_status"],
                    currentness="historical" if item["historical"] else "current",
                    source_fingerprint=item["content_fingerprint"],
                    observed_at=datetime.now(timezone.utc),
                ))

    for existing in db.query(OrganizationalRelationship).filter(
        OrganizationalRelationship.tenant_id == tenant_id,
        OrganizationalRelationship.currentness == "current",
    ).all():
        identity = (
            existing.source_entity_id,
            existing.target_entity_id,
            existing.relationship_type,
            existing.direction,
        )
        if identity not in seen:
            existing.currentness = "stale"
            existing.updated_at = now

    db.commit()
    response = [{
        "id": item.id,
        "tenant_id": item.tenant_id,
        "session_id": item.session_id,
        "source_entity_id": item.source_entity_id,
        "source_entity_type": item.source_entity_type,
        "target_entity_id": item.target_entity_id,
        "target_entity_type": item.target_entity_type,
        "relationship_type": item.relationship_type,
        "direction": item.direction,
        "supporting_observation_ids": item.supporting_observation_ids,
        "contradictory_observation_ids": item.contradictory_observation_ids,
        "source_fingerprint": item.source_fingerprint,
        "evidence_versions": item.evidence_versions_json,
        "origin": item.origin,
        "verification_state": item.verification_state,
        "currentness": item.currentness,
        "applicability": item.applicability,
        "materiality": item.materiality,
        "rationale": item.rationale,
        "alternative_interpretations": item.alternative_interpretations,
        "missing_evidence": item.missing_evidence,
        "inference_revision": item.inference_revision,
        "supersedes_relationship_id": item.supersedes_relationship_id,
        "activation_state": item.activation_state,
        "operational_authority": item.operational_authority,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
        "superseded_at": item.superseded_at,
    } for item in persisted]
    return {
        "tenant_id": tenant_id,
        "session_id": session_id,
        "objective": objective,
        "relationships": response,
        "candidate_count": len(candidates),
        "rejected": rejected,
        "unresolved": unresolved,
        "instrumentation": {
            "entities_considered": len({
                str(item.get("subject_id")) for item in observations
            } | {
                str(item.get("target_id")) for item in observations
            }),
            "observations_considered": len(observations),
            "candidate_relationship_count": len(candidates),
            "supported_count": sum(item["verification_state"] == "supported" for item in candidates),
            "ambiguous_count": sum(item["verification_state"] == "ambiguous" for item in candidates),
            "rejected_count": len(rejected),
            "unresolved_count": len(unresolved),
            "reused_relationship_count": reused_count,
            "new_revision_count": new_revision_count,
            "provider_call_count": provider_call_count,
            "context_truncated": inventory["truncated"],
            "inventory_fingerprint": inventory["inventory_fingerprint"],
        },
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
    }
