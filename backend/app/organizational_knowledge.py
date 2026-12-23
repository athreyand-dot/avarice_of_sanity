from __future__ import annotations

import hashlib
import re
import time
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.config import settings
from app.ai_provider import ProviderError, create_provider
from app.department_authorization import authorize_reference_document
from app.evidence_validation import (
    SemanticVerificationBatch,
    is_support_sensitive,
    validate_semantic_citation,
)
from app.models import ConfigurationProposal, OnboardingClaim, ReferenceDocument, User
from app.reference_retrieval import retrieve_reference_chunks


EXTRACTION_CHARACTER_BUDGET = 20_000
EXTRACTION_CLAIM_BUDGET = 40
RETRIEVAL_QUERY_BUDGET = 100
MAX_RETRIEVAL_RESULTS = 6


def fingerprint(value: Any) -> str:
    import json

    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=True, default=str).encode("utf-8")
    ).hexdigest()


def extract_markdown_claims(content: bytes) -> dict[str, Any]:
    text = content.decode("utf-8-sig")
    bounded = text[:EXTRACTION_CHARACTER_BUDGET]
    truncated = len(text) > len(bounded)
    claims: list[dict[str, Any]] = []
    omitted: list[str] = []
    for line_number, line in enumerate(re.split(r"(?<=[.!?])\s+|\n+", bounded), start=1):
        excerpt = line.strip()
        if not excerpt or len(excerpt) > 1200:
            if excerpt:
                omitted.append(f"line_{line_number}_outside_claim_bound")
            continue
        if re.match(r"^#{1,6}\s+", excerpt):
            continue
        if excerpt.startswith(("```", "<")) or len(excerpt) < 8:
            continue
        claims.append({
            "claim_identity": str(uuid.uuid4()),
            "claim_content": excerpt,
            "exact_excerpt": excerpt,
            "locator": f"line_or_sentence_{line_number}",
        })
        if len(claims) >= EXTRACTION_CLAIM_BUDGET:
            omitted.append("extraction_claim_budget_reached")
            break
    if truncated:
        omitted.append("character_budget_truncated")
    return {
        "status": "partial" if omitted else "extracted",
        "claims": claims,
        "omitted_or_truncated": omitted,
        "character_budget": EXTRACTION_CHARACTER_BUDGET,
        "claim_budget": EXTRACTION_CLAIM_BUDGET,
        "source_characters": len(text),
        "processed_characters": len(bounded),
    }


def _proposal_requirements(proposal: ConfigurationProposal) -> list[dict[str, Any]]:
    entities = proposal.entities_json or {}
    requirements: list[dict[str, Any]] = []
    for knowledge in entities.get("knowledge_requirements", []) or []:
        if not isinstance(knowledge, dict):
            continue
        identifier = str(knowledge.get("entity_id") or str(uuid.uuid4()))
        requirements.append({
            "knowledge_requirement_id": identifier,
            "affected_entity": knowledge.get("related_entity_ids", []) or ["configuration"],
            "required_information": str(knowledge.get("required_information") or ""),
            "reason": str(knowledge.get("reason") or ""),
            "kind": "knowledge_requirement",
            "mandatory": str(knowledge.get("classification") or "") == "required",
        })
    for role in entities.get("roles", []) or []:
        if isinstance(role, dict):
            identifier = f"role:{role.get('entity_id') or str(uuid.uuid4())}"
            assumptions = role.get("unresolved_assumptions") or []
            requirements.append({
                "knowledge_requirement_id": identifier,
                "affected_entity": [role.get("entity_id")],
                "required_information": str(role.get("organizational_purpose") or role.get("description") or ""),
                "reason": "Proposed organizational role scope",
                "kind": "professional_role",
                "assumptions": assumptions,
            })
    for responsibility in entities.get("responsibilities", []) or []:
        if isinstance(responsibility, dict):
            identifier = f"responsibility:{responsibility.get('entity_id') or str(uuid.uuid4())}"
            requirements.append({
                "knowledge_requirement_id": identifier,
                "affected_entity": [responsibility.get("entity_id")],
                "required_information": (
                    str(responsibility.get("description") or "")
                    + " "
                    + " ".join(str(value) for value in responsibility.get("required_authoritative_knowledge", []) or [])
                ).strip(),
                "reason": "Professional responsibility and authority",
                "kind": "responsibility",
                "assumptions": responsibility.get("unresolved_assumptions") or [],
                "mandatory": str(responsibility.get("requirement_level") or "") == "mandatory",
            })
    for task in entities.get("tasks", []) or []:
        if not isinstance(task, dict):
            continue
        identifier = f"task:{task.get('entity_id') or str(uuid.uuid4())}"
        text = " ".join([
            str(task.get("description") or ""),
            " ".join(str(value) for value in task.get("prerequisites", []) or []),
            " ".join(str(value) for value in task.get("expected_deliverables", []) or []),
            " ".join(str(value) for value in task.get("completion_expectations", []) or []),
            " ".join(
                f"{field.get('label', '')} {field.get('description', '')}"
                for field in task.get("input_schema", []) or []
                if isinstance(field, dict)
            ),
        ])
        requirements.append({
            "knowledge_requirement_id": identifier,
            "affected_entity": [task.get("entity_id")],
            "required_information": text,
            "reason": "Dynamic task inputs, prerequisites, deliverables and completion expectations",
            "kind": "task",
            "assumptions": task.get("unresolved_assumptions") or [],
            "mandatory": bool(task.get("knowledge_requirement_ids")),
        })
    for criterion in entities.get("rubric_criteria", []) or []:
        if isinstance(criterion, dict):
            identifier = f"rubric:{criterion.get('key') or str(uuid.uuid4())}"
            requirements.append({
                "knowledge_requirement_id": identifier,
                "affected_entity": [criterion.get("key")],
                "required_information": (
                    str(criterion.get("description") or "")
                    + " "
                    + str(criterion.get("assessment_basis") or "")
                ).strip(),
                "reason": "Rubric criteria and required evidence",
                "kind": "rubric",
                "mandatory": bool(
                    criterion.get("required_evidence")
                    or criterion.get("passing_threshold")
                    or criterion.get("responsibility_entity_ids")
                ),
            })

    unique: dict[str, dict[str, Any]] = {}
    for requirement in requirements:
        unique[requirement["knowledge_requirement_id"]] = requirement
    return list(unique.values())[:RETRIEVAL_QUERY_BUDGET]


def verify_semantic_support(
    requirement: str,
    excerpts: list[str],
    *,
    finding_id: str,
    evidence: list[dict[str, Any]],
    provider=None,
    mandatory: bool = False,
) -> dict[str, Any]:
    if not settings.GROQ_API_KEY:
        return {
            "status": "not_verified",
            "provider_available": False,
            "provider_call_count": 0,
            "explanation": "Semantic verification was not run because no provider API key is available.",
        }
    if not settings.SEMANTIC_EVIDENCE_VERIFICATION_ENABLED:
        return {
            "status": "not_verified",
            "provider_available": True,
            "provider_call_count": 0,
            "explanation": "Semantic evidence verification is disabled.",
        }
    if not is_support_sensitive(requirement, mandatory=mandatory):
        return {
            "status": "not_applicable",
            "provider_available": True,
            "provider_call_count": 0,
            "explanation": "The requirement is not support-sensitive.",
        }
    references = []
    authorized_ids = set()
    for item in evidence:
        reference_id = int(item["reference_id"])
        authorized_ids.add(reference_id)
        reference = next(
            (existing for existing in references if existing["id"] == reference_id),
            None,
        )
        if reference is None:
            reference = {
                "id": reference_id,
                "version": int(item["reference_version"]),
                "title": "",
                "chunks": [],
            }
            references.append(reference)
        if item.get("chunk_id") is not None:
            reference["chunks"].append({
                "chunk_id": int(item["chunk_id"]),
                "text": str(item["excerpt"])[:700],
            })

    findings = [{
        "finding_id": finding_id,
        "finding": requirement[:500],
        "submission_evidence": [excerpt[:300] for excerpt in excerpts[:2]],
        "reference_ids": sorted(authorized_ids),
        "source_evidence_valid": True,
    }]
    selected_provider = provider if provider is not None else create_provider()
    verifier = getattr(selected_provider, "verify_evidence_batch", None)
    if not callable(verifier):
        return {
            "status": "not_verified",
            "provider_available": True,
            "provider_call_count": 0,
            "explanation": "The provider does not support semantic evidence verification.",
        }
    try:
        response = verifier(findings, references[:5])
        batch = SemanticVerificationBatch.model_validate(response)
        result = next(
            (item for item in batch.results if item.finding_id == finding_id),
            None,
        )
        if result is None:
            return {
                "status": "not_verified",
                "provider_available": True,
                "provider_call_count": 1,
                "explanation": "The verifier returned no result for this requirement.",
            }
        locator_states = [
            validate_semantic_citation(
                citation,
                references=references[:5],
                authorized_reference_ids=authorized_ids,
            )
            for citation in result.citations
        ]
        locators_valid = bool(locator_states) and all(
            state == "valid" for state in locator_states
        )
        status = (
            result.status
            if locators_valid or result.status == "inconclusive"
            else "not_verified"
        )
        usage_records = getattr(selected_provider, "usage_records", None) or []
        in_vals = [int(r["input_tokens"]) for r in usage_records if isinstance(r, dict) and r.get("input_tokens") is not None]
        out_vals = [int(r["output_tokens"]) for r in usage_records if isinstance(r, dict) and r.get("output_tokens") is not None]
        return {
            "status": status,
            "provider_available": True,
            "provider_call_count": 1,
            "input_tokens": sum(in_vals) if in_vals else None,
            "output_tokens": sum(out_vals) if out_vals else None,
            "explanation": result.explanation or "",
            "locator_validation": (
                "valid" if locators_valid
                else locator_states[0] if locator_states
                else "not_provided"
            ),
        }
    except (ProviderError, TypeError, ValueError, TimeoutError):
        return {
            "status": "not_verified",
            "provider_available": False,
            "provider_call_count": 1,
            "explanation": "Semantic evidence verification was unavailable or failed.",
        }


def grounding_fingerprint(
    proposal: ConfigurationProposal,
    context_version: int,
    reference_snapshot: list[dict[str, Any]],
    claim_snapshot: list[dict[str, Any]] | None = None,
) -> str:
    return fingerprint({
        "proposal_id": proposal.id,
        "proposal_version": proposal.proposal_version,
        "proposal_fingerprint": proposal.generation_fingerprint,
        "context_version": context_version,
        "references": reference_snapshot,
        "claims": claim_snapshot or [],
    })


def ground_configuration_proposal(
    db: Session,
    *,
    tenant_id: int,
    session_id: str,
    proposal: ConfigurationProposal,
    context_version: int,
    subrole: str = "all",
    semantic_provider=None,
    requesting_user_id: int | None = None,
) -> dict[str, Any]:
    started = time.perf_counter()
    requirements = _proposal_requirements(proposal)
    semantic_input_tokens = 0
    semantic_output_tokens = 0
    has_semantic_usage = False
    requesting_user = db.get(User, requesting_user_id) if requesting_user_id is not None else None
    approved_document_candidates = db.query(ReferenceDocument).filter(
        ReferenceDocument.tenant_id == tenant_id,
        ReferenceDocument.approval_status == "approved",
    ).all()
    approved_documents = [
        document
        for document in approved_document_candidates
        if authorize_reference_document(
            db,
            user=requesting_user,
            tenant_id=tenant_id,
            document=document,
            operation="retrieve",
        ).allowed
    ]
    reference_snapshot = [
        {"reference_id": document.id, "version": document.version, "approval_status": document.approval_status}
        for document in approved_documents
    ]
    claim_rows = db.query(OnboardingClaim).filter(
        OnboardingClaim.tenant_id == tenant_id,
        OnboardingClaim.session_id == session_id,
    ).all()
    claim_snapshot = [
        {
            "claim_identity": claim.claim_identity,
            "verification_state": claim.verification_state,
            "authority_state": claim.authority_state,
            "source_identifier": claim.source_identifier,
            "source_version": claim.source_version,
            "supersedes_claim_id": claim.supersedes_claim_id,
        }
        for claim in claim_rows
    ]
    operation_fingerprint = grounding_fingerprint(
        proposal,
        context_version,
        reference_snapshot,
        claim_snapshot,
    )

    states: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    retrieval_calls = 0
    query_embedding_calls = 0
    semantic_call_count = 0
    query_count = 0

    for requirement in requirements:
        semantic: dict[str, Any] = {
            "status": "not_verified",
            "provider_available": bool(settings.GROQ_API_KEY),
        }
        query_text = (
            str(requirement["required_information"] or "")
            + " "
            + str(requirement["reason"] or "")
        ).strip()
        if not query_text:
            query_text = requirement["knowledge_requirement_id"]
        embedding_stats: dict[str, int] = {"query_calls": 0, "unavailable_calls": 0}
        selected = retrieve_reference_chunks(
            db,
            tenant_id=tenant_id,
            subrole=subrole,
            query_text=query_text[:1000],
            max_results=MAX_RETRIEVAL_RESULTS,
            embedding_stats=embedding_stats,
            requesting_user_id=requesting_user_id,
            authorization_operation="retrieve",
        )
        retrieval_calls += 1
        query_count += 1
        query_embedding_calls += embedding_stats.get("query_calls", 0)

        evidence: list[dict[str, Any]] = []
        excerpts: list[str] = []
        for item in selected:
            document = item["document"]
            chunk = item["chunk"]
            excerpt = str(chunk.chunk_text or "")
            if excerpt:
                excerpts.append(excerpt)
            evidence.append({
                "reference_id": document.id,
                "reference_version": document.version,
                "chunk_id": chunk.id,
                "chunk_index": chunk.chunk_index,
                "excerpt": excerpt,
                "relevance_score": item["relevance_score"],
                "search_type": item["search_type"],
                "locator_validation": "valid" if excerpt in str(chunk.chunk_text or "") else "quote_not_contained",
                "approval_status": document.approval_status,
                "tenant_id": document.tenant_id,
            })

        if not evidence:
            unavailable_candidates = db.query(ReferenceDocument).filter(
                ReferenceDocument.tenant_id == tenant_id,
                ReferenceDocument.approval_status.in_(["pending", "rejected", "revoked", "superseded"]),
            ).all()
            unavailable_documents = [
                document
                for document in unavailable_candidates
                if authorize_reference_document(
                    db,
                    user=requesting_user,
                    tenant_id=tenant_id,
                    document=document,
                    operation="retrieve",
                ).allowed
            ]
            if unavailable_documents:
                if any(document.approval_status in {"revoked", "superseded"} for document in unavailable_documents):
                    state = "stale_reference"
                    reason = "A tenant reference affecting the requirement is revoked or superseded."
                    action = "Attach or approve the current authoritative reference version."
                else:
                    state = "unavailable_reference"
                    reason = "Tenant reference evidence is pending or rejected and not available as authority."
                    action = "Complete the existing reference approval process."
            else:
                state = "missing_authoritative_knowledge"
                reason = "No authorized approved reference evidence was retrieved."
                action = "Attach or approve an applicable tenant reference, or clarify the requirement."
        elif any(item["approval_status"] != "approved" for item in evidence):
            state = "unavailable_reference"
            reason = "Retrieved evidence is not approved for organizational authority."
            action = "Complete the existing reference approval process."
        else:
            semantic = verify_semantic_support(
                query_text,
                excerpts,
                finding_id=f"requirement:{requirement['knowledge_requirement_id']}",
                evidence=evidence,
                provider=semantic_provider,
                mandatory=bool(requirement.get("mandatory")),
            )
            semantic_call_count += semantic["provider_call_count"]
            if semantic.get("input_tokens") is not None or semantic.get("output_tokens") is not None:
                has_semantic_usage = True
                semantic_input_tokens += int(semantic.get("input_tokens") or 0)
                semantic_output_tokens += int(semantic.get("output_tokens") or 0)
            if semantic["status"] == "supported":
                if requirement.get("assumptions"):
                    state = "partially_grounded"
                    reason = "Approved evidence supports part of the requirement, but unresolved assumptions remain."
                    action = "Resolve the remaining assumptions through clarification or approved evidence."
                else:
                    state = "grounded"
                    reason = "Approved evidence passed locator validation and semantic support."
                    action = "Use the grounded requirement as an organizational basis."
            elif semantic["status"] == "not_applicable":
                state = "not_applicable"
                reason = "The requirement is generic or is not support-sensitive."
                action = "Use as a non-authoritative working practice unless organizational authority is required."
            elif semantic["status"] == "unsupported":
                state = "unverified"
                reason = "The approved source locator was valid but did not support the proposed requirement."
                action = "Clarify the requirement and obtain applicable approved evidence."
            elif semantic["status"] == "inconclusive":
                state = "ambiguous"
                reason = "Approved evidence was retrieved but semantic support was inconclusive."
                action = "Use clarification to obtain a precise authoritative specification."
            else:
                state = "unverified"
                reason = "Retrieved evidence was not semantically verified."
                action = "Verify the semantic support or obtain an approved authoritative source."

        assumption_text = " ".join(str(value) for value in requirement.get("assumptions", []) or [])
        if assumption_text and state in {
            "missing_authoritative_knowledge",
            "unverified",
            "ambiguous",
            "partially_grounded",
        }:
            unresolved.append({
                "knowledge_requirement_id": requirement["knowledge_requirement_id"],
                "affected_entity": requirement["affected_entity"],
                "missing_information": assumption_text,
                "reason": reason,
            })

        states.append({
            "state": state,
            "affected_entity": requirement["affected_entity"],
            "knowledge_requirement_id": requirement["knowledge_requirement_id"],
            "requirement_kind": requirement["kind"],
            "required_information": requirement["required_information"],
            "retrieved_evidence": evidence,
            "exact_reference_versions": sorted({
                f"{item['reference_id']}:{item['reference_version']}" for item in evidence
            }),
            "relevant_source_excerpts": excerpts,
            "deterministic_validation": {
                "tenant_authorized": True,
                "approved_authority": all(item["approval_status"] == "approved" for item in evidence),
                "exact_locator": all(item["locator_validation"] == "valid" for item in evidence),
            } if evidence else {
                "tenant_authorized": True,
                "approved_authority": False,
                "exact_locator": False,
            },
            "semantic_support": (
                locals().get("semantic", {"status": "not_verified", "provider_available": bool(settings.GROQ_API_KEY)})
                if evidence and evidence[0]["approval_status"] == "approved"
                else {"status": "not_verified", "provider_available": bool(settings.GROQ_API_KEY)}
            ),
            "missing_information": [] if evidence else [requirement["required_information"]],
            "reason": reason,
            "recommended_resolution_action": action,
        })

    for left_index, left in enumerate(states):
        for right in states[left_index + 1:]:
            if left["knowledge_requirement_id"] == right["knowledge_requirement_id"]:
                continue
            left_excerpts = " ".join(left["relevant_source_excerpts"]).lower()
            right_excerpts = " ".join(right["relevant_source_excerpts"]).lower()
            if (
                left["knowledge_requirement_id"] in left_excerpts
                or right["knowledge_requirement_id"] in right_excerpts
            ):
                continue
            left_negative = bool(re.search(r"\b(?:no|not|never|prohibited)\b", left_excerpts))
            right_negative = bool(re.search(r"\b(?:no|not|never|prohibited)\b", right_excerpts))
            if left_negative != right_negative and left_excerpts and right_excerpts:
                conflict = {
                    "affected_entity": list(set(left["affected_entity"] + right["affected_entity"])),
                    "knowledge_requirement_ids": [
                        left["knowledge_requirement_id"],
                        right["knowledge_requirement_id"],
                    ],
                    "source_references": [
                        item["exact_reference_versions"]
                        for item in (left, right)
                    ],
                    "source_excerpts": [
                        left["relevant_source_excerpts"],
                        right["relevant_source_excerpts"],
                    ],
                    "explanation": "Competing or contradictory source language affects these requirements.",
                    "resolution_status": "unresolved",
                }
                conflicts.append(conflict)
                left["state"] = "conflicting"
                right["state"] = "conflicting"

    elapsed = round((time.perf_counter() - started) * 1000.0, 3)
    return {
        "fingerprint": operation_fingerprint,
        "states": states,
        "conflicts": conflicts,
        "unresolved": unresolved,
        "instrumentation": {
            "duration_ms": elapsed,
            "retrieval_query_count": retrieval_calls,
            "retrieval_budget": RETRIEVAL_QUERY_BUDGET,
            "query_embedding_calls": query_embedding_calls,
            "semantic_verification_calls": semantic_call_count,
            "provider_call_count": semantic_call_count,
            "input_tokens": semantic_input_tokens if has_semantic_usage else None,
            "output_tokens": semantic_output_tokens if has_semantic_usage else None,
            "provider_name": "groq",
            "model_name": settings.GROQ_MODEL,
            "estimated_cost": None,
            "estimated_cost_unavailable_reason": "reliable_model_pricing_unavailable",
            "reference_count": len(approved_documents),
            "requirement_count": len(requirements),
        },
        "source_snapshot": {
            "approved_references": reference_snapshot,
            "organizational_claims": claim_snapshot,
            "context_version": context_version,
            "proposal_version": proposal.proposal_version,
        },
        "deduplicated_queries": query_count,
    }
