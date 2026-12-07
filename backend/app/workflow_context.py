"""Read-only contextual recognition over current, authorized discovery facts."""

from dataclasses import dataclass
import re
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel, ConfigDict, Field

from app.intelligence import _run_work_as_user
from app.intelligence_contracts import IntelligenceError, WorkRequest
from app.models import (
    OrganizationalObservation, ProfessionalResponsibility, ProfessionalResponsibilityVersion,
    PublicationEntityMapping, PublicationOperation, Submission, SubmissionRevision, TaskDefinition,
    TaskDefinitionVersion, TaskVersionResponsibility, TaskVersionRole, UploadedFile, WorkflowClarification, utc_now,
)
from app.organizational_evidence import evidence_fingerprint
from app.workflow_clarification import (
    ClarificationAnswer, ClarificationReview, admin_for_review, invalidate_clarification, reference_proof,
)
from app.workflow_discovery import DiscoveryCaller, _actor, _allowed, _audit, _observations, _operation, _query
from app.workflow_evidence import WORK
from app.workflow_patterns import _live_fact, _support, _task_observation

MAX_TASKS = 10
MAX_LINKS = 20
MAX_STAGES = 25
MAX_FILE_LINKS = 5


class WorkflowClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=50)
    target: str = Field(min_length=1, max_length=50)
    relation: str = Field(min_length=1, max_length=50)
    observation_id: UUID
    upstream_observation_id: UUID | None = None


@dataclass(frozen=True)
class Recognition:
    outcome: str
    candidates: list[dict]
    complete: bool = True


def _task_candidates(db: Session, tenant_id: int, role: str):
    return db.query(TaskDefinitionVersion).join(
        TaskDefinition, TaskDefinition.id == TaskDefinitionVersion.task_definition_id,
    ).join(TaskVersionRole, TaskVersionRole.task_version_id == TaskDefinitionVersion.id).filter(
        TaskDefinition.tenant_id == tenant_id, TaskDefinition.scope == "tenant", TaskDefinition.is_active.is_(True),
        TaskDefinitionVersion.is_current.is_(True), TaskDefinitionVersion.is_published.is_(True),
        TaskVersionRole.professional_role_id == role,
    )


def _candidate(db: Session, policy, version: TaskDefinitionVersion, role: str, modality: str):
    task = _task_observation(db, policy, version.task_definition_id, version.id)
    if task is None:
        return None
    support, limited = _support(db, policy, (version.task_definition_id, role, modality), version.id)
    return {
        "task_id": version.task_definition_id, "task_version_id": version.id,
        "role_id": role, "modality": modality, "task_observation_id": task.id,
        "work_observation_ids": [item.id for item in support], "coverage_limited": limited,
    }


def recognize(db: Session, policy, work: dict) -> Recognition:
    if work.get("task_pin_unavailable"):
        return Recognition("conflicting", [])
    role, modality = work.get("role_id"), work.get("modality")
    if not role or modality not in {"text", "image", "video"}:
        return Recognition("insufficient", [])
    query = _task_candidates(db, policy.tenant_id, role)
    task_id, version_id = work.get("task_id"), work.get("task_version_id")
    if task_id:
        version = query.filter(
            TaskDefinitionVersion.task_definition_id == task_id,
            TaskDefinitionVersion.id == version_id,
        ).first()
        if version is None or modality not in (version.review_work_types_json or ["text"]):
            return Recognition("conflicting", [])
        candidate = _candidate(db, policy, version, role, modality)
        return Recognition("explicit", [candidate]) if candidate else Recognition("insufficient", [], False)

    versions = query.order_by(TaskDefinitionVersion.id).limit(MAX_TASKS + 1).all()
    shortlist = [version for version in versions[:MAX_TASKS] if modality in (version.review_work_types_json or ["text"])]
    truncated = len(versions) > MAX_TASKS
    candidates = [candidate for version in shortlist if (candidate := _candidate(db, policy, version, role, modality))]
    if truncated or len(shortlist) > 1:
        return Recognition("ambiguous", candidates, not truncated and len(candidates) == len(shortlist))
    if not shortlist:
        return Recognition("potential_undefined_type", [])
    if len(candidates) == 1 and len(candidates[0]["work_observation_ids"]) >= 2:
        return Recognition("shortlist", candidates)
    return Recognition("insufficient", candidates, bool(candidates))


def _responsibilities(db: Session, policy, candidate: dict, families: list[str]) -> list[dict]:
    if not {"responsibilities", "task_responsibilities"}.issubset(families):
        return []
    rows = db.query(TaskVersionResponsibility, ProfessionalResponsibilityVersion, ProfessionalResponsibility).select_from(
        TaskVersionResponsibility,
    ).join(
        ProfessionalResponsibilityVersion,
        ProfessionalResponsibilityVersion.id == TaskVersionResponsibility.responsibility_version_id,
    ).join(ProfessionalResponsibility, ProfessionalResponsibility.id == ProfessionalResponsibilityVersion.responsibility_id).filter(
        TaskVersionResponsibility.task_version_id == candidate["task_version_id"],
        TaskVersionResponsibility.professional_role_id == candidate["role_id"],
        ProfessionalResponsibility.tenant_id == policy.tenant_id,
        ProfessionalResponsibility.professional_role_id == candidate["role_id"],
        ProfessionalResponsibilityVersion.is_current.is_(True), ProfessionalResponsibilityVersion.is_active.is_(True),
    ).order_by(TaskVersionResponsibility.id).limit(MAX_LINKS).all()
    results = []
    for link, version, responsibility in rows:
        source = _observations(db, policy.tenant_id, "responsibilities").filter_by(
            stable_source_id=responsibility.id, source_version=str(version.id), currentness="current",
        ).first()
        edge = _observations(db, policy.tenant_id, "task_responsibilities").filter_by(
            stable_source_id=f'{candidate["task_id"]}:{responsibility.id}',
            source_version=f'{candidate["task_version_id"]}:{version.id}:{link.id}', currentness="current",
        ).first()
        if _live_fact(db, policy, source) and _live_fact(db, policy, edge):
            results.append({
                "responsibility_id": responsibility.id, "version_id": version.id,
                "requirement_level": version.requirement_level,
                "observation_ids": [source.id, edge.id],
            })
    return results


def _linked_work(db: Session, policy, work: dict, key: str):
    if re.fullmatch(r"[a-z][a-z0-9_]{0,63}", key) is None:
        return None
    input_file = Submission.task_inputs_json[key].as_integer()
    consumer = db.query(input_file, Submission.user_id).filter(
        Submission.tenant_id == policy.tenant_id, Submission.id == work["submission_id"],
        Submission.task_version_id == work["task_version_id"],
    ).first()
    if consumer is None or type(consumer[0]) is not int or consumer[0] < 1:
        return None
    visible_file = db.query(UploadedFile.id, UploadedFile.checksum).filter_by(
        tenant_id=policy.tenant_id, id=consumer[0], user_id=consumer[1], is_valid=True,
    ).first()
    if visible_file is None:
        return None
    eligible, _ = _query(db, policy, WORK)
    producers = eligible.with_entities(Submission.id).filter(
        Submission.id != work["submission_id"], Submission.file_id == consumer[0],
        Submission.user_id == consumer[1],
    ).order_by(Submission.id).limit(2).all()
    if len(producers) != 1:
        return None
    producer = _observations(db, policy.tenant_id, WORK).filter_by(
        stable_source_id=str(producers[0][0]), currentness="current",
    ).first()
    if not _live_fact(db, policy, producer):
        return None
    return producer, evidence_fingerprint([producer.id, visible_file.id, visible_file.checksum, key])


def _workflow(db: Session, policy, seed, work: dict, candidate: dict, recorded_task: bool) -> dict:
    task = _observations(db, policy.tenant_id, "tasks").filter_by(id=candidate["task_observation_id"]).first()
    task_fact = _live_fact(db, policy, task)
    if task_fact is None:
        raise HTTPException(409, "The published task evidence changed")
    required = {item.get("field_key") for item in task_fact.value["prerequisites"] if item.get("field_key")}
    fields = task_fact.value["inputs"]
    stages = [{"id": "work", "kind": "recorded_work", "observation_id": seed.id}]
    edges = []
    link_checks = 0
    for index, field in enumerate(fields[:MAX_STAGES]):
        if not isinstance(field, dict) or not isinstance(field.get("key"), str):
            continue
        stage = f"input:{index}"
        stages.append({
            "id": stage, "kind": "declared_input", "field": field["key"],
            "optional": not (field.get("required") or field["key"] in required),
            "observation_id": task.id,
        })
        edges.append({"from": stage, "to": "work", "relation": "declared_input", "observation_id": task.id})
        if (
            recorded_task and policy.settings_json.get("internal_links_enabled")
            and field.get("single_file") and link_checks < MAX_FILE_LINKS
        ):
            link_checks += 1
            link = _linked_work(db, policy, work, field["key"])
            if link is not None:
                producer, link_fingerprint = link
                recorded = f"upstream:{index}"
                stages.append({"id": recorded, "kind": "recorded_work_artifact", "observation_id": producer.id})
                edges.append({
                    "from": recorded, "to": stage, "relation": "recorded_file_input",
                    "observation_id": seed.id, "upstream_observation_id": producer.id,
                    "link_fingerprint": link_fingerprint,
                })
    if work.get("revision_id") is not None:
        revision = db.query(SubmissionRevision.id).filter_by(
            id=work["revision_id"], submission_id=work["submission_id"],
        ).first()
        if revision is not None:
            stages.append({
                "id": "revision", "kind": "recorded_revision", "observation_id": seed.id,
                "revision_number": work["revision_number"], "repeat": (work["revision_number"] or 0) > 1,
            })
            edges.append({"from": "work", "to": "revision", "relation": "revision_of_work", "observation_id": seed.id})
    return {
        "variant": [candidate["task_version_id"], candidate["role_id"], candidate["modality"]],
        "stages": stages, "edges": edges, "truncated": len(fields) > MAX_STAGES or (
            policy.settings_json.get("internal_links_enabled", False)
            and sum(field.get("single_file") is True for field in fields) > MAX_FILE_LINKS
        ),
        "unresolved": ["review_and_handoff_transitions", *(
            [] if any(edge["relation"] == "recorded_file_input" for edge in edges) else ["cross_work_consumption"]
        )],
    }


def _verify_and_clarify(recognition: Recognition, scope: str, question_row=None) -> dict:
    if recognition.outcome in {"explicit", "supported"}:
        return {
            "state": "verified", "basis": "reviewed_reference" if question_row else "live_structured_observations",
            "clarification": None,
        }
    question = {
        "ambiguous": "Which current published task does this work belong to?",
        "conflicting": "Which current task version and performing role should be recorded for this work?",
        "potential_undefined_type": "Is there a published task for this type of work?",
        "insufficient": "Is there a recorded task association for this work?",
        "shortlist": "Which approved objective or output reference supports this task for the work?",
    }[recognition.outcome]
    if not recognition.complete:
        question = None
    return {
        "state": "unresolved", "basis": "bounded_authorized_search",
        "clarification": (
            {"key": scope, "question": question, "id": question_row.id if question_row else None,
             "status": question_row.status if question_row else None} if question else None
        ),
    }


def _case(db: Session, caller: DiscoveryCaller, observation_id: UUID):
    policy, local_admin, families = _allowed(db, caller)
    if not local_admin or not {WORK, "tasks"}.issubset(families):
        raise HTTPException(403, "Workflow context requires submitted-work and task authorization")
    seed = _observations(db, caller.tenant_id, WORK).filter_by(id=str(observation_id)).first()
    fact = _live_fact(db, policy, seed)
    if fact is None:
        raise HTTPException(404, "Work observation unavailable")
    recognition = recognize(db, policy, fact.value)
    scope = evidence_fingerprint([
        policy.tenant_id, seed.id, fact.fingerprint, recognition.complete,
        [(item["task_version_id"], item["task_observation_id"]) for item in recognition.candidates],
    ])
    db.query(WorkflowClarification).filter(
        WorkflowClarification.tenant_id == policy.tenant_id, WorkflowClarification.observation_id == seed.id,
        WorkflowClarification.scope_fingerprint != scope, WorkflowClarification.status != "invalidated",
    ).update({
        "status": "invalidated", "answer_json": None, "answered_by_id": None, "reviewed_by_id": None,
        "updated_at": utc_now(),
    }, synchronize_session="fetch")
    return policy, families, seed, fact, recognition, scope


def _question(db: Session, caller: DiscoveryCaller, seed, scope: str):
    return db.query(WorkflowClarification).filter_by(
        tenant_id=caller.tenant_id, observation_id=seed.id, scope_fingerprint=scope,
    ).populate_existing().first()


def _reviewed_candidate(db: Session, caller: DiscoveryCaller, row, recognition: Recognition):
    if row is None or row.status not in {"reviewed", "resolved"}:
        return None
    answer = row.answer_json or {}
    candidate = next((
        item for item in recognition.candidates if item["task_version_id"] == answer.get("task_version_id")
    ), None) if recognition.complete else None
    answerer = admin_for_review(db, caller.tenant_id, row.answered_by_id)
    reviewer = admin_for_review(db, caller.tenant_id, row.reviewed_by_id)
    if (
        candidate is None or answerer is None or reviewer is None or answerer.id == reviewer.id
        or reference_proof(db, caller.tenant_id, answerer, candidate, answer) != answer
        or reference_proof(db, caller.tenant_id, reviewer, candidate, answer) != answer
    ):
        invalidate_clarification(row)
        return None
    actor, _ = _actor(db, caller)
    if actor.id not in {answerer.id, reviewer.id} and reference_proof(
        db, caller.tenant_id, actor, candidate, answer,
    ) != answer:
        return None
    if row.status == "reviewed":
        row.status = "resolved"
        row.updated_at = utc_now()
    return {**candidate, "reviewed_evidence": {"clarification_id": row.id, **answer}}


def manage_clarification(
    db: Session, caller: DiscoveryCaller, observation_id: UUID, *,
    question_id: UUID | None = None, payload: ClarificationAnswer | ClarificationReview | None = None,
) -> dict:
    with _operation(db, caller, "clarification"):
        _, _, seed, _, recognition, scope = _case(db, caller, observation_id)
        row = _question(db, caller, seed, scope)
        if question_id is not None and (row is None or row.id != str(question_id)):
            raise HTTPException(409, "Clarification is unavailable for the current evidence")
        if question_id is None:
            if not recognition.complete or recognition.outcome == "explicit":
                raise HTTPException(409, "A complete unresolved evidence scope is required")
            if row is None:
                row = WorkflowClarification(
                    id=str(uuid4()), tenant_id=caller.tenant_id, observation_id=seed.id,
                    scope_fingerprint=scope, status="pending",
                )
                db.add(row)
                _audit(db, caller, "clarification_opened", "success", {"clarification_id": row.id})
            elif row.status in {"invalidated", "rejected"}:
                row.status, row.answer_json, row.answered_by_id, row.reviewed_by_id = "pending", None, None, None
                row.updated_at = utc_now()
                _audit(db, caller, "clarification_reopened", "success", {"clarification_id": row.id})
        elif isinstance(payload, ClarificationAnswer):
            if row.status != "pending":
                raise HTTPException(409, "Clarification is not pending")
            candidate = next(
                (item for item in recognition.candidates if item["task_version_id"] == payload.task_version_id), None,
            )
            actor, _ = _actor(db, caller)
            proof = reference_proof(db, caller.tenant_id, actor, candidate, payload.model_dump()) if candidate else None
            if proof is None:
                raise HTTPException(422, "An eligible approved reference for this task version is required")
            row.answer_json, row.answered_by_id, row.status = proof, actor.id, "answered"
            row.updated_at = utc_now()
            _audit(db, caller, "clarification_answered", "success", {
                "clarification_id": row.id, "proof_fingerprint": evidence_fingerprint(proof),
            })
        elif isinstance(payload, ClarificationReview):
            if row.status != "answered":
                raise HTTPException(409, "Clarification has no pending answer to review")
            actor, _ = _actor(db, caller)
            if actor.id == row.answered_by_id:
                raise HTTPException(403, "An independent administrator must review this answer")
            answer = row.answer_json or {}
            candidate = next((
                item for item in recognition.candidates if item["task_version_id"] == answer.get("task_version_id")
            ), None)
            answerer = admin_for_review(db, caller.tenant_id, row.answered_by_id)
            if (
                candidate is None or answerer is None
                or reference_proof(db, caller.tenant_id, actor, candidate, answer) != answer
                or reference_proof(db, caller.tenant_id, answerer, candidate, answer) != answer
            ):
                invalidate_clarification(row)
            else:
                row.status = "reviewed" if payload.decision == "approve" else "rejected"
                row.reviewed_by_id = actor.id
                row.updated_at = utc_now()
            _audit(db, caller, "clarification_reviewed", "success", {"clarification_id": row.id, "status": row.status})
        result = {"id": row.id, "status": row.status, "scope_fingerprint": scope, "provider_invocations": 0}
        db.commit()
        return result


def inspect_context(
    db: Session, caller: DiscoveryCaller, observation_id: UUID, *,
    commit: bool = True, mode: str = "inspection",
) -> dict:
    with _operation(db, caller, "inspect_context"):
        policy, families, seed, fact, recognition, scope = _case(db, caller, observation_id)
        question_row = _question(db, caller, seed, scope)
        reviewed = _reviewed_candidate(db, caller, question_row, recognition)
        if reviewed is not None:
            recognition = Recognition("supported", [reviewed])
        selected = recognition.candidates[0] if recognition.outcome in {"explicit", "supported"} else None
        responsibilities = _responsibilities(db, policy, selected, families) if selected else []
        workflow = _workflow(
            db, policy, seed, fact.value, selected, recognition.outcome == "explicit",
        ) if selected else None
        fingerprint = evidence_fingerprint([
            policy.tenant_id, policy.version, seed.id, fact.fingerprint, recognition.outcome,
            recognition.complete, recognition.candidates, responsibilities, workflow,
        ])
        verification = _verify_and_clarify(recognition, scope, question_row if recognition.outcome != "explicit" else None)
        pending = verification["clarification"]
        if pending and question_row and question_row.status == "answered":
            answer = question_row.answer_json or {}
            proposed = next((
                item for item in recognition.candidates if item["task_version_id"] == answer.get("task_version_id")
            ), None)
            actor, _ = _actor(db, caller)
            if proposed is not None and reference_proof(db, caller.tenant_id, actor, proposed, answer) == answer:
                pending["answer"] = {
                    key: answer[key] for key in ("task_version_id", "reference_id", "reference_version", "basis")
                }
        advisory = None
        if mode == "advisory":
            if not policy.settings_json.get("advisory_enabled"):
                raise HTTPException(403, "Discovery advisory is disabled")
            advisory = _advisory(db, caller, selected)
        elif mode == "publication":
            if not policy.settings_json.get("publication_handoff_enabled"):
                raise HTTPException(403, "Discovery publication handoff is disabled")
            if selected is None or not recognition.complete or selected["coverage_limited"]:
                raise HTTPException(409, "A complete verified task association is required")
        ids = {
            *(candidate["task_observation_id"] for candidate in recognition.candidates),
            *(source_id for candidate in recognition.candidates for source_id in candidate["work_observation_ids"]),
            *(source_id for item in responsibilities for source_id in item["observation_ids"]),
            *(stage["observation_id"] for stage in (workflow or {}).get("stages", [])),
        }
        if not _actor(db, caller)[1] or _live_fact(db, policy, seed) is None:
            raise HTTPException(409, "Workflow authorization or evidence changed")
        evidence = db.query(OrganizationalObservation).filter(
            OrganizationalObservation.tenant_id == policy.tenant_id, OrganizationalObservation.id.in_(ids),
        ).populate_existing().all()
        if len(evidence) != len(ids) or any(_live_fact(db, policy, row) is None for row in evidence):
            raise HTTPException(409, "Workflow authorization or evidence changed")
        if reviewed is not None and _reviewed_candidate(
            db, caller, question_row, Recognition("shortlist", [reviewed]),
        ) != reviewed:
            raise HTTPException(409, "Reviewed reference evidence changed")
        if selected and policy.settings_json.get("internal_links_enabled") and workflow != _workflow(
            db, policy, seed, fact.value, selected, recognition.outcome == "explicit",
        ):
            raise HTTPException(409, "Workflow links changed")
        if commit:
            db.commit()
        return {
            "recognition": recognition.outcome, "coverage_complete": recognition.complete,
            "candidates": recognition.candidates, "responsibilities": responsibilities,
            "workflow": workflow, "verification": verification, "fingerprint": fingerprint,
            "provider_invocations": 0, "advisory": advisory,
        }


def verify_claim(db: Session, caller: DiscoveryCaller, observation_id: UUID, claim: WorkflowClaim) -> dict:
    context = inspect_context(db, caller, observation_id)
    supplied = {
        "from": claim.source, "to": claim.target, "relation": claim.relation,
        "observation_id": str(claim.observation_id),
    }
    if claim.upstream_observation_id is not None:
        supplied["upstream_observation_id"] = str(claim.upstream_observation_id)
    edges = (context["workflow"] or {}).get("edges", [])
    verified = any(supplied == {key: value for key, value in edge.items() if key != "link_fingerprint"} for edge in edges)
    return {"state": "verified" if verified else "unsupported", "provider_invocations": 0}


def _advisory(db: Session, caller: DiscoveryCaller, candidate: dict | None) -> dict | None:
    if candidate is None or candidate["modality"] not in {"text", "image"}:
        return None
    actor, _ = _actor(db, caller)
    try:
        result = _run_work_as_user(
            db, actor, caller.tenant_id, WorkRequest(
                task_definition_id=candidate["task_id"], task_version_id=candidate["task_version_id"],
                role_id=candidate["role_id"], modality=candidate["modality"], mode="advisory",
            ), invoke_provider=False, commit=False,
        )
    except IntelligenceError as exc:
        raise HTTPException(exc.status_code, "Advisory task unavailable") from exc
    return {
        "readiness": result.readiness, "issues": result.issues,
        "task_id": result.operation.task_definition_id, "task_version_id": result.operation.task_version_id,
    }


def publication_lineage(db: Session, tenant_id: int, session_id: str, proposal_id: str, candidate: dict) -> list[dict]:
    version = db.query(TaskDefinitionVersion).filter_by(
        id=candidate["task_version_id"], task_definition_id=candidate["task_id"],
    ).one()
    rows = db.query(PublicationEntityMapping).join(
        PublicationOperation, PublicationOperation.id == PublicationEntityMapping.operation_id,
    ).filter(
        PublicationEntityMapping.tenant_id == tenant_id, PublicationOperation.tenant_id == tenant_id,
        PublicationOperation.session_id == session_id, PublicationOperation.proposal_id == proposal_id,
        PublicationOperation.status == "succeeded",
        PublicationEntityMapping.proposal_id == proposal_id,
        PublicationEntityMapping.target_entity_type == "task_definition",
        PublicationEntityMapping.target_entity_id == candidate["task_id"],
        PublicationEntityMapping.target_version == version.version,
    ).order_by(PublicationEntityMapping.created_at.desc()).limit(MAX_LINKS).all()
    return [{"operation_id": row.operation_id, "proposal_entity_id": row.proposal_entity_id,
             "version": row.target_version, "disposition": row.disposition} for row in rows]
