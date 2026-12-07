from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Any, Iterable

from sqlalchemy import or_, tuple_
from sqlalchemy.orm import Session

from app.department_authorization import authorize_reference_document
from app.models import (
    WORKFLOW_PATTERN_ENTITY_TYPE,
    AuditLog,
    ClarificationAnswerRevision,
    ClarificationQuestion,
    ConfigurationProposal,
    EvaluationEvent,
    ExpansionSession,
    Membership,
    OnboardingClaim,
    OnboardingContextVersion,
    OnboardingDocument,
    OnboardingExtractedClaim,
    OnboardingSession,
    OrganizationalInference,
    OrganizationalInferenceSource,
    OrganizationalObservation,
    OrganizationalRelationship,
    ProfessionalResponsibility,
    ProfessionalResponsibilityVersion,
    ProfessionalRole,
    ReferenceDocument,
    TenantProfessionalRoleConfig,
    Submission,
    SubmissionRevision,
    TaskDefinition,
    TaskDefinitionVersion,
    TaskVersionReference,
    TaskVersionResponsibility,
    TaskVersionRole,
    PublicationOperation,
    User,
)


DEFAULT_RETRIEVAL_LIMIT = 200


def task_organizational_interpretations(
    db: Session,
    *,
    tenant_id: int,
    task_id: str,
    role_id: str,
    source_versions: set[tuple[str, str, str]],
) -> dict[str, list[dict[str, Any]]]:
    """Project existing interpretations whose complete provenance is in the authorized task scope."""
    observations = db.query(OrganizationalObservation).filter(
        OrganizationalObservation.tenant_id == tenant_id,
        OrganizationalObservation.currentness == "current",
        tuple_(
            OrganizationalObservation.source_type,
            OrganizationalObservation.stable_source_id,
            OrganizationalObservation.source_version,
        ).in_(sorted(source_versions)[:64]),
    ).order_by(OrganizationalObservation.id).limit(128).all()
    by_id = {item.id: item for item in observations}

    def sources(ids: list[str]) -> list[dict[str, Any]]:
        if not ids or not set(ids).issubset(by_id):
            return []
        return [
            {
                "source_type": by_id[item].source_type,
                "source_id": by_id[item].stable_source_id,
                "source_version": by_id[item].source_version,
            }
            for item in sorted(set(ids))
        ]

    inference_ids = db.query(OrganizationalInferenceSource.inference_id).filter(
        OrganizationalInferenceSource.observation_id.in_(by_id),
    )
    inferences = db.query(OrganizationalInference).filter(
        OrganizationalInference.tenant_id == tenant_id,
        OrganizationalInference.entity_type != WORKFLOW_PATTERN_ENTITY_TYPE,
        OrganizationalInference.id.in_(inference_ids),
        OrganizationalInference.currentness == "current",
        OrganizationalInference.verification_state.in_(("supported", "confirmed")),
        OrganizationalInference.operational_authority == "contextual_understanding_only",
    ).order_by(OrganizationalInference.id).limit(24).all()
    entities = []
    for item in inferences:
        links = db.query(OrganizationalInferenceSource).filter_by(inference_id=item.id).all()
        provenance = sources([link.observation_id for link in links])
        if provenance and all(link.role == "supporting" for link in links):
            entities.append({
                "type": item.entity_type,
                "name": item.display_name,
                "revision": item.inference_revision,
                "verification_state": item.verification_state,
                "provenance": provenance,
            })

    relationships = db.query(OrganizationalRelationship).filter(
        OrganizationalRelationship.tenant_id == tenant_id,
        OrganizationalRelationship.currentness == "current",
        OrganizationalRelationship.activation_state == "candidate",
        OrganizationalRelationship.verification_state == "supported",
        OrganizationalRelationship.operational_authority == "contextual_understanding_only",
        or_(
            OrganizationalRelationship.source_entity_id.in_((task_id, role_id)),
            OrganizationalRelationship.target_entity_id.in_((task_id, role_id)),
        ),
    ).order_by(OrganizationalRelationship.id).limit(24).all()
    candidates = []
    for item in relationships:
        provenance = sources(item.supporting_observation_ids)
        if provenance and not item.contradictory_observation_ids:
            candidates.append({
                "type": item.relationship_type,
                "source_entity_id": item.source_entity_id,
                "target_entity_id": item.target_entity_id,
                "revision": item.inference_revision,
                "provenance": provenance,
            })
    return {"entities": entities, "candidate_relationships": candidates}


def evidence_fingerprint(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _timestamp(value: Any) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def _source(
    tenant_id: int,
    source_type: str,
    source_id: str,
    source_version: int | str | None,
    locator: str,
    content: Any,
    *,
    authority: str = "tenant_authorized",
    verification: str = "observed",
    applicability: str = "tenant",
    currentness: str = "current",
    status: str = "available",
    observed_at: str | None = None,
    retrieval_eligible: bool = True,
) -> dict[str, Any]:
    fingerprint_payload = {
        "tenant_id": tenant_id,
        "source_type": source_type,
        "source_id": source_id,
        "source_version": source_version,
        "locator": locator,
        "content": content,
        "authority": authority,
        "verification_status": verification,
        "applicability": applicability,
        "currentness": currentness,
        "status": status,
        "retrieval_eligible": retrieval_eligible,
    }
    return {
        "tenant_id": tenant_id,
        "source_type": source_type,
        "stable_source_id": source_id,
        "source_version": source_version,
        "source_locator": locator,
        "authority": authority,
        "verification_status": verification,
        "applicability": applicability,
        "currentness": currentness,
        "status": status,
        "observed_at": observed_at,
        "retrieval_eligible": retrieval_eligible,
        "structured_value": content,
        "content_fingerprint": evidence_fingerprint(fingerprint_payload),
    }


def _observation(
    tenant_id: int,
    relationship_type: str,
    subject_type: str,
    subject_id: str,
    target_type: str,
    target_id: str,
    source: dict[str, Any],
    *,
    historical: bool = False,
) -> dict[str, Any]:
    observation_key = (
        tenant_id,
        relationship_type,
        subject_type,
        subject_id,
        target_type,
        target_id,
        source["stable_source_id"],
        source["source_version"],
        historical,
    )
    observation_id = hashlib.sha256(
        json.dumps(observation_key, sort_keys=True, ensure_ascii=True, default=str).encode("utf-8")
    ).hexdigest()[:36]
    return {
        "observation_id": observation_id,
        "tenant_id": tenant_id,
        "relationship_type": relationship_type,
        "subject_type": subject_type,
        "subject_id": subject_id,
        "target_type": target_type,
        "target_id": target_id,
        "observed": True,
        "historical": historical,
        "authority": source["authority"],
        "verification_status": source["verification_status"],
        "source_type": source["source_type"],
        "source_id": source["stable_source_id"],
        "source_version": source["source_version"],
        "source_locator": source["source_locator"],
        "content_fingerprint": source["content_fingerprint"],
        "extraction_method": "deterministic_structured_record",
        "observed_at": source["observed_at"],
    }


def extract_organizational_observations(
    db: Session,
    *,
    tenant_id: int,
    session_id: str | None = None,
    limit: int = DEFAULT_RETRIEVAL_LIMIT,
    requesting_user_id: int | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    limit = max(1, min(limit, 1000))
    sources: list[dict[str, Any]] = []
    observations: list[dict[str, Any]] = []
    truncated: set[str] = set()
    inspected = 0
    source_counts: dict[str, int] = {}

    sources.append(_source(
        tenant_id, "tenant_identity", str(tenant_id), None,
        "trusted tenant authentication", {"tenant_id": tenant_id},
    ))
    inspected += 1

    memberships = db.query(Membership).filter(
        Membership.tenant_id == tenant_id
    ).order_by(Membership.id).limit(limit).all()
    membership_count = db.query(Membership).filter(Membership.tenant_id == tenant_id).count()
    source_counts["membership"] = membership_count
    if membership_count > len(memberships):
        truncated.add("membership")
    for membership in memberships:
        subroles = sorted(set(membership.subroles or []))
        source = _source(
            tenant_id, "membership", f"membership:{membership.id}", None,
            f"memberships/{membership.id}",
            {"user_id": membership.user_id, "subroles": subroles},
            observed_at=_timestamp(membership.created_at),
        )
        sources.append(source)
        inspected += 1
        for role_name in subroles:
            if role_name and role_name != "unassigned":
                observations.append(_observation(
                    tenant_id, "employee_role", "employee", str(membership.user_id),
                    "professional_role", role_name, source,
                ))

    active_roles = db.query(ProfessionalRole).filter(
        ProfessionalRole.is_active.is_(True),
        ((ProfessionalRole.scope == "global") | (ProfessionalRole.tenant_id == tenant_id)),
    ).order_by(ProfessionalRole.scope, ProfessionalRole.name).limit(limit).all()
    source_counts["professional_role"] = len(active_roles)
    tenant_roles = [role for role in active_roles if role.scope == "tenant" and role.tenant_id == tenant_id]
    adopted_role_ids = {
        item.professional_role_id
        for item in db.query(TenantProfessionalRoleConfig).filter(
            TenantProfessionalRoleConfig.tenant_id == tenant_id,
            TenantProfessionalRoleConfig.is_enabled.is_(True),
        ).all()
    }
    tenant_role_ids = [role.id for role in tenant_roles]
    for role in active_roles:
        if role.scope == "global":
            authority = "adopted_tenant_template" if role.id in adopted_role_ids else "unused_global_template"
        elif role.tenant_id == tenant_id:
            authority = "tenant_authorized"
        else:
            continue
        source = _source(
            tenant_id, "professional_role", role.id, None,
            f"professional_roles/{role.id}",
            {"name": role.name, "scope": role.scope, "is_active": role.is_active},
            authority=authority,
            observed_at=_timestamp(role.updated_at),
        )
        sources.append(source)
        inspected += 1

    responsibilities = db.query(ProfessionalResponsibility).filter(
        ProfessionalResponsibility.tenant_id == tenant_id,
        ProfessionalResponsibility.professional_role_id.in_(tenant_role_ids),
    ).limit(limit).all() if tenant_role_ids else []
    responsibility_ids = {item.id for item in responsibilities}
    responsibility_by_id = {item.id: item for item in responsibilities}
    versions = db.query(ProfessionalResponsibilityVersion).filter(
        ProfessionalResponsibilityVersion.responsibility_id.in_(responsibility_ids),
        ProfessionalResponsibilityVersion.is_active.is_(True),
        ProfessionalResponsibilityVersion.is_current.is_(True),
    ).order_by(ProfessionalResponsibilityVersion.id).limit(limit).all() if responsibility_ids else []
    source_counts["responsibility"] = len(versions)
    for version in versions:
        responsibility = responsibility_by_id[version.responsibility_id]
        source = _source(
            tenant_id, "responsibility", responsibility.id, version.version,
            f"professional_responsibilities/{responsibility.id}/versions/{version.version}",
            {"title": version.title, "description": version.description},
            observed_at=_timestamp(version.created_at),
        )
        sources.append(source)
        inspected += 1
        observations.append(_observation(
            tenant_id, "role_responsibility", "professional_role",
            responsibility.professional_role_id, "responsibility", responsibility.id, source,
        ))

    tenant_tasks = db.query(TaskDefinition).filter(
        TaskDefinition.tenant_id == tenant_id,
        TaskDefinition.scope == "tenant",
        TaskDefinition.is_active.is_(True),
    ).order_by(TaskDefinition.key).limit(limit).all()
    task_count = db.query(TaskDefinition).filter(
        TaskDefinition.tenant_id == tenant_id,
        TaskDefinition.scope == "tenant",
        TaskDefinition.is_active.is_(True),
    ).count()
    source_counts["published_task"] = task_count
    if task_count > len(tenant_tasks):
        truncated.add("published_task")
    task_ids = {item.id for item in tenant_tasks}
    task_by_id = {item.id: item for item in tenant_tasks}
    task_versions = db.query(TaskDefinitionVersion).filter(
        TaskDefinitionVersion.task_definition_id.in_(task_ids),
        TaskDefinitionVersion.is_published.is_(True),
        TaskDefinitionVersion.is_current.is_(True),
    ).order_by(TaskDefinitionVersion.id).limit(limit).all() if task_ids else []
    for task_version in task_versions:
        task = task_by_id.get(task_version.task_definition_id)
        if task is None:
            continue
        source = _source(
            tenant_id, "published_task", task.id, task_version.version,
            f"tasks/{task.id}/versions/{task_version.version}",
            {
                "key": task.key,
                "name": task_version.name,
                "deliverables": task_version.expected_deliverables_json or [],
                "completion_expectations": task_version.completion_expectations_json or [],
                "prerequisites": task_version.prerequisites_json or [],
            },
            observed_at=_timestamp(task_version.created_at),
        )
        sources.append(source)
        inspected += 1
        for deliverable in task_version.expected_deliverables_json or []:
            observations.append(_observation(
                tenant_id, "task_deliverable", "task", task.id,
                "deliverable", str(deliverable), source,
            ))
        for prerequisite in task_version.prerequisites_json or []:
            observations.append(_observation(
                tenant_id, "task_prerequisite", "task", task.id,
                "task", str(prerequisite), source,
            ))
        for link in db.query(TaskVersionRole).filter(TaskVersionRole.task_version_id == task_version.id).all():
            observations.append(_observation(
                tenant_id, "professional_role_task", "professional_role",
                link.professional_role_id, "task", task.id, source,
            ))
        responsibility_links = db.query(TaskVersionResponsibility).filter(
            TaskVersionResponsibility.task_version_id == task_version.id
        ).all()
        responsibility_version_ids = {
            link.responsibility_version_id for link in responsibility_links
            if link.responsibility_version_id is not None
        }
        responsibility_versions = {
            item.id: item for item in db.query(ProfessionalResponsibilityVersion).filter(
                ProfessionalResponsibilityVersion.id.in_(responsibility_version_ids)
            ).all()
        } if responsibility_version_ids else {}
        for link in responsibility_links:
            rv = responsibility_versions.get(link.responsibility_version_id)
            if rv is not None:
                observations.append(_observation(
                    tenant_id, "responsibility_task", "responsibility",
                    rv.responsibility_id, "task", task.id, source,
                ))
        for link in db.query(TaskVersionReference).filter(
            TaskVersionReference.task_version_id == task_version.id,
            TaskVersionReference.tenant_id == tenant_id,
        ).all():
            observations.append(_observation(
                tenant_id, "approved_reference_task", "reference",
                str(link.reference_id), "task", task.id, source,
            ))

    submissions = db.query(Submission).filter(
        Submission.tenant_id == tenant_id
    ).order_by(Submission.created_at.desc(), Submission.id.desc()).limit(limit).all()
    submission_count = db.query(Submission).filter(Submission.tenant_id == tenant_id).count()
    source_counts["submission"] = submission_count
    if submission_count > len(submissions):
        truncated.add("submission")
    for submission in submissions:
        source = _source(
            tenant_id, "submission", str(submission.id),
            submission.task_version_id,
            f"submissions/{submission.id}",
            {
                "task_definition_id": submission.task_definition_id,
                "status": submission.status,
                "performing_role_id": submission.performing_role_id,
                "task_inputs": submission.task_inputs_json if submission.status != "draft" else None,
                "metadata": submission.metadata_json if submission.status != "draft" else None,
                "completed_work_excerpt": (
                    str(submission.content_text or "")[:2000]
                    if submission.status not in {"draft", "cancelled"}
                    else ""
                ),
            },
            currentness="historical",
            observed_at=_timestamp(submission.created_at),
        )
        sources.append(source)
        inspected += 1
        if submission.status not in {"draft"} and submission.task_definition_id:
            observations.append(_observation(
                tenant_id, "employee_performed_task", "employee",
                str(submission.user_id), "task", submission.task_definition_id,
                source, historical=True,
            ))
        if submission.status not in {"draft"} and submission.performing_role_id:
            observations.append(_observation(
                tenant_id,
                "historical_employee_role" if submission.performing_role_id not in tenant_role_ids else "employee_role_usage",
                "employee", str(submission.user_id), "professional_role",
                submission.performing_role_id, source, historical=True,
            ))
        if submission.status not in {"draft", "cancelled"}:
            task_inputs = submission.task_inputs_json if isinstance(submission.task_inputs_json, (list, dict)) else None
            if isinstance(task_inputs, list):
                input_values = task_inputs
            elif isinstance(task_inputs, dict):
                input_values = task_inputs.values()
            else:
                input_values = []
            for input_value in input_values:
                if isinstance(input_value, (str, int, float)):
                    observations.append(_observation(
                        tenant_id, "task_input_value", "task",
                        str(submission.task_definition_id or ""), "deliverable",
                        str(input_value), source, historical=True,
                    ))
        revisions = db.query(SubmissionRevision).filter(
            SubmissionRevision.submission_id == submission.id
        ).order_by(SubmissionRevision.revision_number.desc()).limit(limit).all()
        inspected += len(revisions)

    evaluations = db.query(EvaluationEvent).filter(
        EvaluationEvent.tenant_id == tenant_id
    ).order_by(EvaluationEvent.created_at.desc(), EvaluationEvent.id.desc()).limit(limit).all()
    evaluation_count = db.query(EvaluationEvent).filter(EvaluationEvent.tenant_id == tenant_id).count()
    source_counts["evaluation"] = evaluation_count
    if evaluation_count > len(evaluations):
        truncated.add("evaluation")
    for evaluation in evaluations:
        task_snapshot = evaluation.task_snapshot or {}
        source = _source(
            tenant_id, "evaluation", str(evaluation.id), task_snapshot.get("version"),
            f"evaluation_events/{evaluation.id}",
            {
                "submission_id": evaluation.submission_id,
                "revision_id": evaluation.revision_id,
                "professional_role_name": evaluation.professional_role_name,
                "task_snapshot": task_snapshot,
            },
            currentness="historical",
            observed_at=_timestamp(evaluation.created_at),
        )
        sources.append(source)
        inspected += 1
        task_id = task_snapshot.get("task_id") or task_snapshot.get("id")
        if task_id:
            observations.append(_observation(
                tenant_id, "submission_evaluated_under_task", "submission",
                str(evaluation.submission_id), "task", str(task_id),
                source, historical=True,
            ))

    session = None
    if session_id is not None:
        session = db.query(OnboardingSession).filter(
            OnboardingSession.id == session_id,
            OnboardingSession.tenant_id == tenant_id,
        ).first()
    if session is not None:
        context_versions = db.query(OnboardingContextVersion).filter(
            OnboardingContextVersion.tenant_id == tenant_id,
            OnboardingContextVersion.session_id == session.id,
        ).order_by(OnboardingContextVersion.version.desc()).limit(limit).all()
        source_counts["onboarding_context"] = len(context_versions)
        for item in context_versions:
            sources.append(_source(
                tenant_id, "onboarding_context", f"{session.id}:context", item.version,
                f"onboarding_sessions/{session.id}/context_versions/{item.version}",
                item.context_json,
                authority="authorized_admin_context",
                verification="approved" if item.version == session.context_version else "historical",
                currentness="current" if item.version == session.context_version else "historical",
                observed_at=_timestamp(item.created_at),
            ))
            inspected += 1

        claims = db.query(OnboardingClaim).filter(
            OnboardingClaim.tenant_id == tenant_id,
            OnboardingClaim.session_id == session.id,
        ).order_by(OnboardingClaim.created_at).limit(limit).all()
        source_counts["onboarding_claim"] = len(claims)
        for claim in claims:
            revoked = claim.authority_state == "revoked"
            sources.append(_source(
                tenant_id, "onboarding_claim", claim.claim_identity, claim.source_version,
                f"onboarding_claims/{claim.id}",
                {"claim": claim.claim_content, "supersedes": claim.supersedes_claim_id},
                authority=claim.authority_state,
                verification=claim.verification_state,
                applicability="none" if revoked else "tenant",
                currentness="stale" if revoked else "current",
                status="revoked" if revoked else "available",
                observed_at=_timestamp(claim.created_at),
                retrieval_eligible=not revoked,
            ))
            inspected += 1

        answers = db.query(ClarificationAnswerRevision).filter(
            ClarificationAnswerRevision.tenant_id == tenant_id,
            ClarificationAnswerRevision.session_id == session.id,
        ).order_by(ClarificationAnswerRevision.created_at.desc(), ClarificationAnswerRevision.revision.desc()).limit(limit).all()
        seen_requirements: set[str] = set()
        source_counts["clarification_answer"] = len(answers)
        for answer in answers:
            if answer.requirement_id in seen_requirements:
                continue
            seen_requirements.add(answer.requirement_id)
            question = db.get(ClarificationQuestion, answer.question_id)
            currentness = "current" if answer.context_version == session.context_version else "stale"
            sources.append(_source(
                tenant_id, "clarification_answer",
                f"{answer.question_id}:{answer.revision}",
                answer.context_version,
                f"clarification_answer_revisions/{answer.id}",
                {
                    "requirement_id": answer.requirement_id,
                    "response": answer.response_value,
                    "status": answer.status,
                    "question": question.question_text if question is not None else None,
                },
                authority="authorized_admin_answer",
                verification="disputed" if answer.status == "disputed" else "confirmed",
                currentness=currentness,
                observed_at=_timestamp(answer.created_at),
                retrieval_eligible=currentness == "current",
            ))
            inspected += 1

        documents = db.query(OnboardingDocument).filter(
            OnboardingDocument.tenant_id == tenant_id,
            OnboardingDocument.session_id == session.id,
        ).order_by(OnboardingDocument.created_at).limit(limit).all()
        source_counts["onboarding_document"] = len(documents)
        for document in documents:
            approved = document.approval_status == "approved"
            sources.append(_source(
                tenant_id, "onboarding_document", document.id,
                document.reference_version,
                f"onboarding_documents/{document.id}",
                {"filename": document.filename, "approval_status": document.approval_status},
                authority=document.approval_status,
                verification=document.extraction_status,
                currentness="stale" if document.approval_status in {"revoked", "superseded"} else "current",
                status="available" if approved else document.approval_status,
                observed_at=_timestamp(document.updated_at),
                retrieval_eligible=approved,
            ))
            inspected += 1
            for claim in db.query(OnboardingExtractedClaim).filter(
                OnboardingExtractedClaim.tenant_id == tenant_id,
                OnboardingExtractedClaim.document_id == document.id,
            ).order_by(OnboardingExtractedClaim.extracted_at).limit(limit).all():
                revoked = claim.authority_state == "revoked" or document.approval_status in {"revoked", "superseded"}
                sources.append(_source(
                    tenant_id, "extracted_document_claim", claim.claim_identity,
                    claim.source_version,
                    f"onboarding_extracted_claims/{claim.id}",
                    {"claim": claim.claim_content, "excerpt": claim.exact_excerpt},
                    authority=claim.authority_state,
                    verification=claim.verification_state,
                    currentness="stale" if revoked else "current",
                    status="excluded" if revoked or not approved else "available",
                    observed_at=_timestamp(claim.extracted_at),
                    retrieval_eligible=approved and not revoked,
                ))
                inspected += 1

    if session is not None:
        proposals = db.query(ConfigurationProposal).filter(
            ConfigurationProposal.tenant_id == tenant_id,
            ConfigurationProposal.session_id == session.id,
        ).order_by(ConfigurationProposal.proposal_version.desc()).limit(limit).all()
        source_counts["publication"] = len(proposals)
        for proposal in proposals:
            sources.append(_source(
                tenant_id, "publication", proposal.id, proposal.proposal_version,
                f"configuration_proposals/{proposal.id}/versions/{proposal.proposal_version}",
                {"status": proposal.status, "supersedes": proposal.supersedes_proposal_id},
                authority="existing_proposal_review",
                verification=proposal.status,
                currentness="current" if proposal.status == "draft" else "historical",
                observed_at=_timestamp(proposal.updated_at),
                retrieval_eligible=proposal.status == "draft",
            ))
            inspected += 1

        expansions = db.query(ExpansionSession).filter(
            ExpansionSession.tenant_id == tenant_id,
            ExpansionSession.onboarding_session_id == session.id,
        ).order_by(ExpansionSession.updated_at.desc()).limit(limit).all()
        source_counts["expansion"] = len(expansions)
        for expansion in expansions:
            sources.append(_source(
                tenant_id, "expansion", expansion.id,
                expansion.organizational_context_version,
                f"expansion_sessions/{expansion.id}",
                {"objective": expansion.expansion_objective, "status": expansion.status},
                authority="authorized_admin_expansion",
                verification=expansion.status,
                currentness="current" if expansion.status not in {"archived"} else "historical",
                observed_at=_timestamp(expansion.updated_at),
            ))
            inspected += 1

        publications = db.query(PublicationOperation).filter(
            PublicationOperation.tenant_id == tenant_id,
            PublicationOperation.session_id == session.id,
        ).order_by(PublicationOperation.started_at.desc()).limit(limit).all()
        source_counts["publication_history"] = len(publications)
        for publication in publications:
            sources.append(_source(
                tenant_id, "publication", publication.id, publication.proposal_version,
                f"publication_operations/{publication.id}",
                {"status": publication.status, "proposal_id": publication.proposal_id},
                authority="authorized_publication",
                verification=publication.status,
                currentness="current" if publication.status == "succeeded" else "historical",
                observed_at=_timestamp(publication.completed_at),
            ))
            inspected += 1

    approved_reference_candidates = db.query(ReferenceDocument).filter(
        ReferenceDocument.tenant_id == tenant_id,
        ReferenceDocument.approval_status == "approved",
    ).order_by(ReferenceDocument.id).limit(limit + 1).all()
    reference_candidates_truncated = len(approved_reference_candidates) > limit
    approved_reference_candidates = approved_reference_candidates[:limit]
    requesting_user = db.get(User, requesting_user_id) if requesting_user_id is not None else None
    approved_references = [
        reference
        for reference in approved_reference_candidates
        if authorize_reference_document(
            db,
            user=requesting_user,
            tenant_id=tenant_id,
            document=reference,
            operation="retrieve",
        ).allowed
    ]
    reference_count = len(approved_references)
    source_counts["approved_reference"] = reference_count
    if reference_candidates_truncated:
        truncated.add("approved_reference")
    for reference in approved_references:
        sources.append(_source(
            tenant_id, "approved_reference", str(reference.id), reference.version,
            f"reference_documents/{reference.id}/versions/{reference.version}",
            {"title": reference.title, "category": reference.category},
            authority="approved",
            verification="approved",
            observed_at=_timestamp(reference.updated_at),
        ))
        inspected += 1

    audit_count = db.query(AuditLog).filter(AuditLog.tenant_id == tenant_id).count()
    audits = db.query(AuditLog).filter(
        AuditLog.tenant_id == tenant_id
    ).order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).all()
    source_counts["audit"] = audit_count
    if audit_count > len(audits):
        truncated.add("audit")
    for audit in audits:
        sources.append(_source(
            tenant_id, "audit", str(audit.id), None,
            f"audit_logs/{audit.id}",
            {"action": audit.action, "resource_type": audit.resource_type, "outcome": audit.outcome},
            authority="tenant_audit",
            verification=audit.outcome,
            currentness="historical",
            observed_at=_timestamp(audit.created_at),
        ))
        inspected += 1

    unique_observations: dict[tuple[Any, ...], dict[str, Any]] = {}
    for item in observations:
        key = (
            item["relationship_type"], item["subject_type"], item["subject_id"],
            item["target_type"], item["target_id"], item["source_id"],
            item["source_version"], item["historical"],
        )
        unique_observations[key] = item
    observations = sorted(
        unique_observations.values(),
        key=lambda item: (
            item["relationship_type"], item["subject_type"], item["subject_id"],
            item["target_type"], item["target_id"], item["source_id"],
        ),
    )
    diagnostics = {
        "source_counts": source_counts,
        "truncated_sources": sorted(truncated),
        "retrieval_limits": {"default_limit": limit, "maximum_limit": 1000},
        "inspected_record_count": inspected,
    }
    return observations, sources, diagnostics


def assess_requirement_sufficiency(
    *,
    tenant_id: int,
    observations: Iterable[dict[str, Any]],
    sources: Iterable[dict[str, Any]],
    context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    context = context or {}
    observations = list(observations)
    sources = list(sources)
    affected_work = str(context.get("intended_use") or "Initial organizational configuration")
    assessments: list[dict[str, Any]] = []

    role_evidence = [
        item for item in observations
        if item["relationship_type"] in {"employee_role", "employee_role_usage"}
        and item["source_type"] == "membership"
    ]
    task_evidence = [
        item for item in observations
        if item["relationship_type"] in {"professional_role_task", "responsibility_task"}
    ]
    intended_use = str(context.get("intended_use") or "").strip().lower()
    context_work_types = context.get("common_work_types")
    if not isinstance(context_work_types, list):
        context_work_types = []
    relevance_terms = {
        term
        for term in [
            intended_use,
            *(str(item).lower() for item in context_work_types),
        ]
        if term
    }

    def relevant_task_source(source: dict[str, Any]) -> bool:
        if not relevance_terms:
            return False
        value = source.get("structured_value") or {}
        candidate = " ".join([
            str(value.get("key") or ""),
            str(value.get("name") or ""),
        ]).lower()
        if not candidate:
            return False
        return any(
            term in candidate
            or candidate in term
            or bool(set(term.split()) & set(candidate.split()))
            for term in relevance_terms
        )

    task_sources = [
        item for item in sources
        if item["source_type"] == "published_task" and item["status"] == "available"
        and relevant_task_source(item)
    ]
    deliverables = [
        item for item in observations
        if item["relationship_type"] == "task_deliverable"
    ]
    knowledge_sources = [
        item for item in sources
        if item["source_type"] in {"approved_reference", "onboarding_document"}
        and item["status"] == "available"
        and (
            not relevance_terms
            or bool(
                set().union(*[
                    set(term.split())
                    for term in relevance_terms
                ])
                & set(
                    " ".join([
                        str((item.get("structured_value") or {}).get("title") or ""),
                        str((item.get("structured_value") or {}).get("category") or ""),
                        str((item.get("structured_value") or {}).get("filename") or ""),
                    ]).lower().replace("-", " ").replace("_", " ").split()
                )
            )
        )
    ]
    conflicting_claims = [
        item for item in sources
        if item["source_type"] in {"onboarding_claim", "extracted_document_claim"}
        and item["verification_status"] == "disputed"
    ]
    revoked = [
        item for item in sources
        if item["source_type"] in {"onboarding_claim", "extracted_document_claim"}
        and item["status"] in {"revoked", "excluded"}
    ]

    intended_use = context.get("intended_use")
    if not isinstance(intended_use, str) or not intended_use.strip():
        assessments.append({
            "information_requirement": "intended_use",
            "affected_work": affected_work,
            "state": "missing",
            "supporting_evidence": [],
            "conflicting_evidence": [],
            "missing_evidence": ["specific intended use for the current operation"],
            "material": True,
            "clarification_necessary": True,
            "reason": "A purpose is needed to determine the relevant current work.",
        })

    functions = context.get("existing_professional_functions")
    if not isinstance(functions, list) or not functions:
        if role_evidence or task_evidence:
            assessments.append({
                "information_requirement": "existing_professional_functions",
                "affected_work": affected_work,
                "state": "sufficient",
                "supporting_evidence": sorted({item["content_fingerprint"] for item in role_evidence + task_evidence}),
                "conflicting_evidence": [],
                "missing_evidence": [],
                "material": True,
                "clarification_necessary": False,
                "reason": "Authorized role and task records establish the relevant professional functions.",
            })
        else:
            assessments.append({
                "information_requirement": "existing_professional_functions",
                "affected_work": affected_work,
                "state": "missing",
                "supporting_evidence": [],
                "conflicting_evidence": [],
                "missing_evidence": ["existing professional functions"],
                "material": True,
                "clarification_necessary": True,
                "reason": "No existing role or task evidence establishes the professional functions for this work.",
            })

    common_work = context.get("common_work_types")
    if not isinstance(common_work, list) or not common_work:
        if task_sources:
            assessments.append({
                "information_requirement": "common_work_types",
                "affected_work": affected_work,
                "state": "sufficient",
                "supporting_evidence": sorted({item["content_fingerprint"] for item in task_sources}),
                "conflicting_evidence": [],
                "missing_evidence": [],
                "material": True,
                "clarification_necessary": False,
                "reason": "Published task definitions establish current work types.",
            })
        else:
            assessments.append({
                "information_requirement": "common_work_types",
                "affected_work": affected_work,
                "state": "missing",
                "supporting_evidence": [],
                "conflicting_evidence": [],
                "missing_evidence": ["current work types"],
                "material": True,
                "clarification_necessary": True,
                "reason": "No published tenant task currently establishes the current work type.",
            })

    expected_deliverables = context.get("expected_deliverables")
    if not isinstance(expected_deliverables, list) or not expected_deliverables:
        if deliverables:
            assessments.append({
                "information_requirement": "expected_deliverables",
                "affected_work": affected_work,
                "state": "sufficient",
                "supporting_evidence": sorted({item["content_fingerprint"] for item in deliverables}),
                "conflicting_evidence": [],
                "missing_evidence": [],
                "material": True,
                "clarification_necessary": False,
                "reason": "Published task versions establish expected deliverables.",
            })

    knowledge = context.get("available_knowledge_sources")
    if not isinstance(knowledge, list) or not knowledge:
        if knowledge_sources:
            assessments.append({
                "information_requirement": "available_knowledge_sources",
                "affected_work": affected_work,
                "state": "sufficient",
                "supporting_evidence": sorted({item["content_fingerprint"] for item in knowledge_sources}),
                "conflicting_evidence": [],
                "missing_evidence": [],
                "material": True,
                "clarification_necessary": False,
                "reason": "Approved tenant references or onboarding documents are available.",
            })
        else:
            assessments.append({
                "information_requirement": "available_knowledge_sources",
                "affected_work": affected_work,
                "state": "missing",
                "supporting_evidence": [],
                "conflicting_evidence": [],
                "missing_evidence": ["approved tenant knowledge source"],
                "material": True,
                "clarification_necessary": True,
                "reason": "No approved tenant reference or approved onboarding document establishes an authoritative knowledge source.",
            })

    if conflicting_claims:
        assessments.append({
            "information_requirement": "disputed_organizational_claim",
            "affected_work": affected_work,
            "state": "conflicting",
            "supporting_evidence": [],
            "conflicting_evidence": sorted({item["content_fingerprint"] for item in conflicting_claims}),
            "missing_evidence": ["authorized resolution"],
            "material": True,
            "clarification_necessary": True,
            "reason": "Conflicting organizational claims require localized human resolution.",
        })
    if revoked:
        assessments.append({
            "information_requirement": "revoked_authoritative_knowledge",
            "affected_work": affected_work,
            "state": "stale",
            "supporting_evidence": [],
            "conflicting_evidence": [],
            "missing_evidence": ["replacement authoritative evidence"],
            "material": True,
            "clarification_necessary": True,
            "reason": "Revoked evidence cannot support the current organizational configuration.",
        })

    approval = context.get("approval_structure")
    explicit_approval = (
        isinstance(approval, list) and bool(approval)
    ) or (
        isinstance(approval, str) and bool(approval.strip())
    )
    approval_cues = re.compile(
        r"\b(?:approval|authori(?:ze|ty|sed)|approv(?:e|er)|budget authorization|sign[- ]?off)\b",
        re.IGNORECASE,
    )
    operation_text = " ".join([
        intended_use if isinstance(intended_use, str) else "",
        " ".join(str(item) for item in context_work_types),
    ])
    approval_sensitive = bool(approval_cues.search(operation_text))
    if explicit_approval:
        assessments.append({
            "information_requirement": "approval_structure",
            "affected_work": affected_work,
            "state": "sufficient",
            "supporting_evidence": [],
            "conflicting_evidence": [],
            "missing_evidence": [],
            "material": True,
            "clarification_necessary": False,
            "reason": "The authorized onboarding context explicitly records approval structure.",
        })
    elif approval_sensitive:
        assessments.append({
            "information_requirement": "approval_structure",
            "affected_work": affected_work,
            "state": "partial",
            "supporting_evidence": sorted({item["content_fingerprint"] for item in task_sources}),
            "conflicting_evidence": [],
            "missing_evidence": ["explicit task approval requirement and authorized approval authority"],
            "material": True,
            "clarification_necessary": True,
            "reason": "The current operation is approval-sensitive and existing work evidence does not establish formal approval authority.",
        })
    return sorted(assessments, key=lambda item: item["information_requirement"])


def build_evidence_inventory(
    db: Session,
    *,
    tenant_id: int,
    session_id: str | None = None,
    limit: int = DEFAULT_RETRIEVAL_LIMIT,
    requesting_user_id: int | None = None,
) -> dict[str, Any]:
    observations, sources, diagnostics = extract_organizational_observations(
        db,
        tenant_id=tenant_id,
        session_id=session_id,
        limit=limit,
        requesting_user_id=requesting_user_id,
    )
    context: dict[str, Any] = {}
    context_version: int | None = None
    if session_id is not None:
        session = db.query(OnboardingSession).filter(
            OnboardingSession.id == session_id,
            OnboardingSession.tenant_id == tenant_id,
        ).first()
        if session is not None:
            context = session.context_json or {}
            context_version = session.context_version
    sufficiency = assess_requirement_sufficiency(
        tenant_id=tenant_id,
        observations=observations,
        sources=sources,
        context=context,
    )
    truncated = bool(diagnostics["truncated_sources"])
    fingerprint_payload = {
        "tenant_id": tenant_id,
        "session_id": session_id,
        "context_version": context_version,
        "sources": sorted({item["content_fingerprint"] for item in sources}),
        "observations": sorted({
            evidence_fingerprint({
                "relationship_type": item["relationship_type"],
                "subject_type": item["subject_type"],
                "subject_id": item["subject_id"],
                "target_type": item["target_type"],
                "target_id": item["target_id"],
                "source_id": item["source_id"],
                "source_version": item["source_version"],
                "historical": item["historical"],
            })
            for item in observations
        }),
    }
    return {
        "tenant_id": tenant_id,
        "session_id": session_id,
        "context_version": context_version,
        "inventory_fingerprint": evidence_fingerprint(fingerprint_payload),
        "complete": not truncated,
        "truncated": truncated,
        "retrieval_limit": limit,
        "inspected_source_families": len({item["source_type"] for item in sources}),
        "inspected_record_count": len(sources),
        "extracted_observation_count": len(observations),
        "sources": sources,
        "observations": observations,
        "sufficiency": sufficiency,
        "diagnostics": diagnostics,
    }


inventory_organizational_evidence = build_evidence_inventory
