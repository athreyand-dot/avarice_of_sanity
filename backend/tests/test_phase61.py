from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.ai_provider import ProviderError, _separate_professional_role_context
from app.database import SessionLocal
from app.evaluations import ensure_starter_rubric
from app.intelligence import run_intelligence
from app.intelligence_contracts import (
    FormalPersistenceContext, IntelligenceError, ReadinessState, WorkRequest,
)
from app.models import (
    AuditLog, BehavioralMemory, ClarificationAnswerRevision, ClarificationRequirement,
    DepartmentHandoff, EvaluationEvent, EvaluationManagerReview, HandoffNotification,
    OrganizationalInference, OrganizationalObservation, OrganizationalRelationship,
    ReferenceDocument, RubricVersion, Submission, SubmissionRevision,
)
from app.reports import build_daily_report
from app.organizational_inference import infer_organizational_entities
from app.organizational_relationships import infer_organizational_relationships
from tests.test_phase5a8 import acceptance, _generate_handoff


class ReviewProvider:
    name = "phase61-mock"
    model = "deterministic"

    def __init__(self):
        self.contexts = []

    def review(self, submission_text, criteria, references, context):
        _, role_context = _separate_professional_role_context(context)
        self.contexts.append(role_context)
        return {
            "strengths": ["The work addresses the assigned task."],
            "mistakes": [],
            "improvements": ["Check the approved task references."],
            "criteria": [{
                "criterion_key": item["key"],
                "assessment": "not_assessable",
                "feedback": "No claim assessment is made by the mock.",
                "evidence": [],
            } for item in criteria],
            "reference_ids": [],
        }


@pytest.fixture
def provider(monkeypatch):
    mock = ReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: mock)
    return mock


def work(values, mode="advisory", **overrides):
    return WorkRequest(**{
        "task_definition_id": values["task_a"],
        "modality": "text",
        "content_text": "Prepare the campaign using the current budget and specification.",
        "mode": mode,
        **overrides,
    })


def run(values, request, *, actor="marketing_a", tenant=None):
    token = values[actor]["Authorization"].removeprefix("Bearer ")
    with SessionLocal() as db:
        return run_intelligence(db, access_token=token, tenant_id=tenant, request=request)


def snapshot():
    models = (
        Submission, SubmissionRevision, EvaluationEvent, BehavioralMemory, EvaluationManagerReview,
        OrganizationalInference, OrganizationalObservation, OrganizationalRelationship,
        ClarificationRequirement, ClarificationAnswerRevision, DepartmentHandoff,
        HandoffNotification, RubricVersion, AuditLog,
    )
    with SessionLocal() as db:
        return {
            model: set(repr(tuple(row)) for row in db.execute(select(model.__table__)))
            for model in models
        }


def assert_only_scoped_authorization_audits_changed(before, values):
    after = snapshot()
    assert {key: data for key, data in before.items() if key is not AuditLog} == {
        key: data for key, data in after.items() if key is not AuditLog
    }
    assert len(after[AuditLog]) > len(before[AuditLog])
    with SessionLocal() as db:
        latest = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(
            len(after[AuditLog]) - len(before[AuditLog])
        ).all()
        assert all(
            item.action == "resource_authorization_decision"
            and item.tenant_id == values["company_a"]
            and item.actor_user_id == values["users_a"]["marketing"][0]
            for item in latest
        )


def add_handoffs(client, values):
    for field in ("budget_a", "product_a"):
        _generate_handoff(client, values["admin_a"], values[field], f"phase61-{field}")


def report(values):
    with SessionLocal() as db:
        return build_daily_report(
            db, tenant_id=values["company_a"], report_date=datetime.now(timezone.utc).date(),
            user_id=values["users_a"]["marketing"][0], scope="user",
        ).model_dump()


@pytest.mark.parametrize("mode", ["advisory", "readiness", "requested_review"])
def test_phase61_nonformal_modes_preserve_domain_records(acceptance, provider, mode):
    client, values = acceptance
    add_handoffs(client, values)
    with SessionLocal() as db:
        ensure_starter_rubric(db, values["company_a"])
    before = snapshot()
    before_report = report(values)
    result = run(values, work(values, mode))
    assert result.readiness == ReadinessState.READY
    assert result.persistence == "none"
    assert result.clarification == []
    assert {item["source_department"] for item in result.upstream} == {"Accounting", "Manufacturing"}
    assert {item["reference_id"] for item in result.upstream} == {values["budget_a"], values["product_a"]}
    assert result.metrics["deterministic_readiness"] is True
    if mode == "requested_review":
        assert len(provider.contexts) == 1
        sent = provider.contexts[0]["evaluation_context"]["upstream_context"]
        assert {item["reference_id"] for item in sent} == {values["budget_a"], values["product_a"]}
        assert result.provider_status == "completed"
        assert result.findings
    else:
        assert provider.contexts == []
        assert result.metrics["inference_call_count"] == 0
    assert_only_scoped_authorization_audits_changed(before, values)
    assert report(values) == before_report


def test_phase61_direct_service_authorization_and_revocation(acceptance, provider):
    client, values = acceptance
    add_handoffs(client, values)
    before = run(values, work(values))
    with pytest.raises(IntelligenceError) as denied:
        run(values, work(values), actor="admin_b", tenant=values["company_a"])
    assert denied.value.status_code == 403
    with pytest.raises(IntelligenceError) as denied:
        run(values, work(values), actor="admin_b")
    assert denied.value.status_code == 404
    with pytest.raises(IntelligenceError) as denied:
        run(values, work(values, role_id=values["role_b"]))
    assert denied.value.status_code == 403
    with pytest.raises(ValidationError):
        work(values, tenant_id=values["company_b"], is_manager=True)
    revoked = client.delete(
        f"/api/references/{values['budget_a']}/department-grants/{values['grant_budget_a']}",
        headers=values["admin_a"],
    )
    assert revoked.status_code == 200
    after = run(values, work(values, "requested_review"))
    assert after.readiness == ReadinessState.UNAUTHORIZED_UPSTREAM_WORK
    assert after.context_fingerprint != before.context_fingerprint
    assert {item["reference_id"] for item in after.upstream} == {values["product_a"]}
    assert provider.contexts == []


def test_phase61_targets_missing_work_and_stale_upstream(acceptance, provider):
    _, values = acceptance
    missing = run(values, work(values, content_text=None))
    assert missing.readiness == ReadinessState.MISSING_PREREQUISITE
    assert [item.requirement_id for item in missing.clarification] == ["content"]
    with SessionLocal() as db:
        reference = db.get(ReferenceDocument, values["budget_a"])
        reference.version += 1
        db.commit()
    stale = run(values, work(values, mode="readiness"))
    assert stale.readiness == ReadinessState.STALE_INFORMATION
    assert not stale.clarification
    assert provider.contexts == []


def test_phase61_projects_published_task_interpretations_as_context_only(acceptance, provider):
    _, values = acceptance
    with SessionLocal() as db:
        infer_organizational_relationships(db, tenant_id=values["company_a"])
        infer_organizational_entities(db, tenant_id=values["company_a"])
        db.commit()
    before = snapshot()
    result = run(values, work(values))
    context = result.organizational_context
    assert any(
        item["type"] == "organizational_function" and item["name"] == values["task_a"]
        for item in context["entities"]
    )
    assert any(
        item["type"] == "professional_role_performs_task" and item["target_entity_id"] == values["task_a"]
        for item in context["candidate_relationships"]
    )
    assert result.clarification == []
    assert provider.contexts == []
    assert_only_scoped_authorization_audits_changed(before, values)


def create_submission(client, values):
    response = client.post("/api/submissions", headers=values["marketing_a"], json={
        "title": "Phase 6.1 campaign", "work_type": "text",
        "content_text": "Use the current specification and budget for the campaign.",
        "task_definition_id": values["task_a"], "task_version_id": values["version_a"],
        "performing_role_id": values["role_a"], "task_inputs": {},
    })
    assert response.status_code == 200, response.text
    return response.json()["id"]


def test_phase61_concurrent_formal_retry_persists_a_single_immutable_event(acceptance, provider):
    client, values = acceptance
    add_handoffs(client, values)
    submission_id = create_submission(client, values)
    request = FormalPersistenceContext(submission_id=submission_id, idempotency_key="same-review")
    before = snapshot()
    with pytest.raises(IntelligenceError) as denied:
        run(values, request, actor="unauthorized_a")
    assert denied.value.status_code == 403
    assert provider.contexts == []
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(lambda _: run(values, request), range(2)))
    assert {first.persistence, second.persistence} == {"persisted", "reused"}
    assert first.evaluation_ids == second.evaluation_ids
    assert len(provider.contexts) == 1
    with SessionLocal() as db:
        event = db.query(EvaluationEvent).filter_by(submission_id=submission_id).one()
        assert event.id == first.evaluation_ids[0]
        assert db.get(Submission, submission_id).status == "reviewed"
        assert db.query(BehavioralMemory).filter_by(user_id=event.user_id).one().evaluation_count == 1
        event.model = "changed"
        with pytest.raises(ValueError, match="immutable"):
            db.commit()
        db.rollback()
    after = snapshot()
    assert len(after[EvaluationEvent]) == len(before[EvaluationEvent]) + 1
    for model in (SubmissionRevision, EvaluationManagerReview, DepartmentHandoff, HandoffNotification):
        assert after[model] == before[model]
    assert run(values, request).persistence == "reused"
    assert len(provider.contexts) == 1
    revoked = client.delete(
        f"/api/references/{values['budget_a']}/department-grants/{values['grant_budget_a']}",
        headers=values["admin_a"],
    )
    assert revoked.status_code == 200
    with pytest.raises(IntelligenceError) as denied:
        run(values, request)
    assert denied.value.status_code == 403
    assert len(provider.contexts) == 1


def test_phase61_provider_failure_keeps_formal_state_unchanged(acceptance, monkeypatch):
    client, values = acceptance
    submission_id = create_submission(client, values)
    attempts = []

    class Unavailable(ReviewProvider):
        def review(self, *args):
            attempts.append(True)
            raise ProviderError("offline mock")

    monkeypatch.setattr("app.evaluations.create_provider", Unavailable)
    before = snapshot()
    result = run(values, FormalPersistenceContext(submission_id=submission_id))
    assert attempts == [True]
    assert result.provider_status == "unavailable"
    assert result.readiness == ReadinessState.PROVIDER_UNAVAILABLE
    assert result.persistence == "none"
    assert result.metrics["inference_call_count"] == 1
    after = snapshot()
    assert {key: rows for key, rows in before.items() if key is not AuditLog} == {
        key: rows for key, rows in after.items() if key is not AuditLog
    }
    with SessionLocal() as db:
        audit = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
        assert audit.action == "evaluation_completed"
        assert audit.outcome == "failure"
