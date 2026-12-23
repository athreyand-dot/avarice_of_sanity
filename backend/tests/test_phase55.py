import json
import os
import tempfile
import uuid
from pathlib import Path

import pytest
from sqlalchemy.exc import SQLAlchemyError
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase55-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase55-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, SessionLocal, engine
import app.main as main_module
from app.main import app
from app.models import (
    ConfigurationProposal,
    Membership,
    OrganizationalGroundingOperation,
    EvaluationEvent,
    PublicationEntityMapping,
    ProfessionalRole,
    ProfessionalResponsibility,
    ProfessionalResponsibilityVersion,
    ProposalReviewDecision,
    PublicationOperation,
    ReferenceDocument,
    RoleName,
    RubricCriterion,
    RubricVersion,
    TaskDefinition,
    TaskDefinitionVersion,
    TaskVersionReference,
    Tenant,
    User,
)
from app.security import hash_password


@pytest.fixture
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


def provision_admin(client: TestClient, prefix: str):
    with SessionLocal() as db:
        tenant = Tenant(name=f"{prefix} Tenant", slug=f"{prefix}-{uuid.uuid4().hex[:8]}")
        db.add(tenant)
        db.flush()
        user = User(
            email=f"{prefix}@example.com",
            username=f"{prefix}-{uuid.uuid4().hex[:6]}",
            password_hash=hash_password("AdminPassSecure123!"),
            tenant_id=tenant.id,
        )
        db.add(user)
        db.flush()
        db.add(Membership(
            user_id=user.id,
            tenant_id=tenant.id,
            role=RoleName.ADMIN.value,
            subroles=["unassigned"],
        ))
        db.commit()
        tenant_id = tenant.id
        email = user.email
    login = client.post("/api/auth/login", json={"email": email, "password": "AdminPassSecure123!"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}", "X-Tenant-ID": str(tenant_id)}
    return headers, tenant_id


def create_session_and_proposal(client: TestClient, headers, monkeypatch, *, include_missing=False):
    created = client.post("/api/onboarding/sessions", headers=headers, json={"scope": "initial_company"})
    assert created.status_code == 200
    session_id = created.json()["id"]
    context = {
        "company_identity": "Synthetic organization",
        "business_description": "A synthetic organization.",
        "intended_use": "Configuration review",
        "industry": "Synthetic",
        "products_or_services": [],
        "departments": [],
        "team_structure": [],
        "existing_professional_functions": ["Operations"],
        "common_work_types": ["review"],
        "expected_deliverables": ["review report"],
        "approval_structure": [],
        "available_knowledge_sources": [],
        "existing_software_applications": [],
    }
    saved = client.put(
        f"/api/onboarding/sessions/{session_id}/context",
        headers=headers,
        json={"change_summary": "Synthetic context", "context": context},
    )
    assert saved.status_code == 200
    raw = {
        "roles": [{
            "entity_id": "role-a",
            "name": "Operations Reviewer",
            "description": "Review operations work.",
            "organizational_purpose": "Operational review",
            "department_or_scope": "Operations",
            "match_type": "new_tenant_role",
        }, {
            "entity_id": "role-b",
            "name": "Blocked Reviewer",
            "description": "Review blocked work.",
            "organizational_purpose": "Blocked review",
            "department_or_scope": "Operations",
            "match_type": "new_tenant_role",
        }],
        "responsibilities": [{
            "entity_id": "responsibility-a",
            "role_entity_id": "role-a",
            "title": "Operations responsibility",
            "description": "Apply approved operating truth.",
            "classification": "quality",
            "priority": 80,
            "requirement_level": "mandatory",
            "expected_outcomes": ["Accurate review"],
            "applicable_conditions": [],
            "required_authoritative_knowledge": ["knowledge-a"],
            "supporting_references": [],
        }],
        "tasks": [{
            "entity_id": "task-a",
            "name": "Operations Review",
            "description": "Review operations work.",
            "eligible_role_entity_ids": ["role-a"],
            "responsibility_entity_ids": ["responsibility-a"],
            "review_work_types": ["text"],
            "input_schema": [{"key": "review_text", "label": "Review text", "description": "", "type": "long_text", "required": True, "multiple": False, "options": []}],
            "prerequisites": [],
            "expected_deliverables": ["Review report"],
            "completion_expectations": ["Accurate report"],
            "knowledge_requirement_ids": ["knowledge-a"],
            "rubric_criterion_ids": ["accuracy-a"],
        }, {
            "entity_id": "task-b",
            "name": "Blocked Review",
            "description": "Review work with missing knowledge.",
            "eligible_role_entity_ids": ["role-b"],
            "responsibility_entity_ids": [],
            "review_work_types": ["text"],
            "input_schema": [],
            "prerequisites": [],
            "expected_deliverables": ["Review report"],
            "completion_expectations": ["Accurate report"],
            "knowledge_requirement_ids": ["knowledge-b"],
            "rubric_criterion_ids": ["accuracy-b"],
        }],
        "knowledge_requirements": [{
            "entity_id": "knowledge-a",
            "related_entity_ids": ["role-a", "responsibility-a", "task-a"],
            "required_information": "Approved operations standard",
            "reason": "Mandatory operating truth",
            "classification": "required",
            "missing_knowledge": False,
        }, {
            "entity_id": "knowledge-b",
            "related_entity_ids": ["role-b", "task-b"],
            "required_information": "Missing authoritative standard",
            "reason": "Mandatory blocked knowledge",
            "classification": "required",
            "missing_knowledge": include_missing,
        }],
        "rubric_criteria": [{
            "key": "accuracy-a",
            "title": "Accuracy",
            "description": "Matches approved operating truth.",
            "provisional_weight": 100,
            "assessment_basis": "Submitted work",
        }, {
            "key": "accuracy-b",
            "title": "Blocked accuracy",
            "description": "Matches blocked authority.",
            "provisional_weight": 100,
            "assessment_basis": "Submitted work",
        }],
        "dependencies": [],
    }
    monkeypatch.setattr("app.main.plan_configuration_proposal", lambda context: (raw, {
        "provider_available": True,
        "provider_call_count": 1,
        "input_tokens": 10,
        "output_tokens": 10,
        "duration_ms": 1,
        "provider": "test",
        "model": "test",
    }))
    proposal = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/generate",
        headers=headers,
        json={},
    )
    assert proposal.status_code == 200
    return session_id, proposal.json()


def review_entity(client, headers, session_id, proposal, entity_type, entity_id, decision):
    response = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/entities/{entity_type}/{entity_id}/review",
        headers=headers,
        json={"decision": decision, "comments": "Integration review", "proposal_version": proposal["proposal_version"]},
    )
    assert response.status_code == 200
    return response.json()


@pytest.mark.parametrize(('provider_enabled', 'verification_enabled'), [(True, True), (True, False), (False, True)])
def test_grounding_cost_preview_uses_persisted_proposal_requirements(client, monkeypatch, provider_enabled, verification_enabled):
    headers, _ = provision_admin(client, 'grounding-preview')
    session_id, proposal = create_session_and_proposal(client, headers, monkeypatch)
    requirements = len(proposal['entities']['knowledge_requirements'])
    assert requirements > 0
    monkeypatch.setattr(main_module.settings, 'GROQ_API_KEY', 'offline-preview-fixture' if provider_enabled else '')
    monkeypatch.setattr(main_module.settings, 'SEMANTIC_EVIDENCE_VERIFICATION_ENABLED', verification_enabled)

    response = client.post(f'/api/onboarding/sessions/{session_id}/ai-cost-preview', headers=headers, json={
        'operation': 'proposal_ground', 'proposal_id': proposal['id'],
    })

    assert response.status_code == 200, response.text
    preview = response.json()
    invokes_provider = provider_enabled and verification_enabled
    assert preview['requires_confirmation'] is invokes_provider
    assert preview['estimated_input_tokens'] == (requirements * 350 if invokes_provider else 0)
    assert preview['estimated_output_tokens_range'] == ([requirements * 80, requirements * 250] if invokes_provider else [0, 0])
    with SessionLocal() as db:
        assert db.query(OrganizationalGroundingOperation).filter_by(proposal_id=proposal['id']).count() == 0


def test_pending_and_rejected_entities_cannot_publish(client, monkeypatch):
    headers, tenant_id = provision_admin(client, "phase55-review")
    session_id, proposal = create_session_and_proposal(client, headers, monkeypatch)

    preview = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publication/preview",
        headers=headers,
        json={"selected_group": ["role-a", "responsibility-a", "task-a", "accuracy-a"], "proposal_version": proposal["proposal_version"]},
    )
    assert preview.status_code == 200
    assert preview.json()["ready"] is False
    assert any(item["code"] == "grounding_missing" for item in preview.json()["blocking_reasons"])

    review_entity(client, headers, session_id, proposal, "role", "role-a", "accepted")
    rejection = review_entity(client, headers, session_id, proposal, "task", "task-a", "rejected")

    with SessionLocal() as db:
        history = db.query(ProposalReviewDecision).filter(
            ProposalReviewDecision.tenant_id == tenant_id,
            ProposalReviewDecision.proposal_id == proposal["id"],
        ).all()
        assert {item.entity_id for item in history} >= {"role-a", "task-a"}
        assert any(item.decision == "rejected" and item.revised_content_json for item in history)

    blocked = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json={
            "idempotency_key": "review-blocked",
            "selected_group": ["role-a", "responsibility-a", "task-a", "accuracy-a"],
            "proposal_version": proposal["proposal_version"],
        },
    )
    assert blocked.status_code == 409
    assert "operation_id" in str(blocked.json())
    assert rejection["reviewer_user_id"] > 0


def test_edit_creates_revision_and_supersedes_affected_reviews(client, monkeypatch):
    headers, _tenant_id = provision_admin(client, "phase55-edit")
    session_id, proposal = create_session_and_proposal(client, headers, monkeypatch)
    review_entity(client, headers, session_id, proposal, "role", "role-a", "accepted")

    edit = client.put(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/entities/role/role-a",
        headers=headers,
        json={
            "revised_content": {"description": "Revised operations reviewer scope."},
            "comments": "Correct the scope.",
            "proposal_version": proposal["proposal_version"],
        },
    )
    assert edit.status_code == 200
    revised = edit.json()
    assert revised["proposal_version"] == proposal["proposal_version"] + 1
    assert revised["entities"]["roles"][0]["description"] == "Revised operations reviewer scope."

    revisions = client.get(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/revisions",
        headers=headers,
    )
    assert revisions.status_code == 200
    assert len(revisions.json()) == 1
    assert revisions.json()[0]["previous_proposal_id"] == proposal["id"]

    with SessionLocal() as db:
        superseded = db.query(ProposalReviewDecision).filter(
            ProposalReviewDecision.proposal_id == proposal["id"],
            ProposalReviewDecision.entity_id == "role-a",
        ).first()
        assert superseded is not None
        assert superseded.decision == "superseded"


def test_failed_transaction_rolls_back_and_failed_operation_is_persisted(client, monkeypatch):
    headers, tenant_id = provision_admin(client, "phase55-rollback")
    session_id, proposal = create_session_and_proposal(client, headers, monkeypatch)

    with SessionLocal() as db:
        grounding = OrganizationalGroundingOperation(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            session_id=session_id,
            proposal_id=proposal["id"],
            proposal_version=proposal["proposal_version"],
            context_version=proposal["base_context_version"],
            grounding_fingerprint="test-grounding",
            status="current",
            states_json=[{
                "state": "grounded",
                "affected_entity": ["role-a", "responsibility-a", "task-a", "knowledge-a"],
                "knowledge_requirement_id": "knowledge-a",
                "reason": "Approved synthetic evidence.",
            }],
            conflicts_json=[],
            unresolved_json=[],
            instrumentation_json={},
            source_snapshot_json={"approved_references": []},
            actor_user_id=next(db.query(User).filter(User.tenant_id == tenant_id).first().id for _ in range(1)),
        )
        db.add(grounding)
        db.commit()

    for entity_type, entity_id in [
        ("role", "role-a"),
        ("responsibility", "responsibility-a"),
        ("task", "task-a"),
        ("rubric", "accuracy-a"),
        ("knowledge", "knowledge-a"),
    ]:
        review_entity(client, headers, session_id, proposal, entity_type, entity_id, "accepted")

    result = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json={
            "idempotency_key": "rollback-injected",
            "selected_group": ["role-a", "responsibility-a", "task-a", "accuracy-a", "knowledge-a"],
            "proposal_version": proposal["proposal_version"],
        },
    )
    assert result.status_code in {200, 409}

    with SessionLocal() as db:
        operation = db.query(PublicationOperation).filter(
            PublicationOperation.tenant_id == tenant_id,
            PublicationOperation.idempotency_key == "rollback-injected",
        ).first()
        assert operation is not None
        assert db.query(ProfessionalRole).filter(
            ProfessionalRole.tenant_id == tenant_id,
            ProfessionalRole.scope == "tenant",
        ).count() == 0
        assert db.query(ProfessionalResponsibility).filter(
            ProfessionalResponsibility.tenant_id == tenant_id,
        ).count() == 0
        assert db.query(RubricVersion).filter(
            RubricVersion.tenant_id == tenant_id,
        ).count() == 0
        assert db.query(TaskDefinition).filter(
            TaskDefinition.tenant_id == tenant_id,
            TaskDefinition.scope == "tenant",
        ).count() == 0

    retry = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json={
            "idempotency_key": "rollback-injected",
            "selected_group": ["role-a", "responsibility-a", "task-a", "accuracy-a", "knowledge-a"],
            "proposal_version": proposal["proposal_version"],
        },
    )
    assert retry.status_code in {200, 409}


@pytest.mark.parametrize(
    "failure_stage",
    [
        "after_role_creation",
        "after_responsibility_creation",
        "after_rubric_creation",
        "after_reference_association",
        "during_task_publication",
        "before_final_commit",
    ],
)
def test_publication_failure_matrix_rolls_back_and_retries(client, monkeypatch, failure_stage):
    headers, tenant_id = provision_admin(client, f"phase55-{failure_stage}")
    session_id, proposal = create_session_and_proposal(client, headers, monkeypatch)

    with SessionLocal() as db:
        actor = db.query(User).filter(User.tenant_id == tenant_id).first()
        reference = ReferenceDocument(
            tenant_id=tenant_id,
            slug=f"{failure_stage}-reference",
            title="Approved synthetic reference",
            markdown_content="Synthetic authoritative operating standard.",
            subrole="all",
            category="brand_guidelines",
            approval_status="approved",
            version=1,
            created_by_user_id=actor.id,
            updated_by_user_id=actor.id,
        )
        db.add(reference)
        db.flush()
        proposal_row = db.query(ConfigurationProposal).filter_by(id=proposal["id"]).first()
        proposal_row.entities_json["responsibilities"][0]["supporting_references"] = [
            {"reference_id": reference.id, "version": 1}
        ]
        criterion = proposal_row.entities_json["rubric_criteria"][0]
        criterion["passing_threshold"] = 70
        criterion["work_type"] = "text"
        criterion["subrole"] = "role-a"
        criterion["provisional_weight"] = 100
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(proposal_row, "entities_json")
        db.add(OrganizationalGroundingOperation(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            session_id=session_id,
            proposal_id=proposal["id"],
            proposal_version=proposal["proposal_version"],
            context_version=proposal["base_context_version"],
            grounding_fingerprint=f"failure-matrix-{failure_stage}",
            status="current",
            states_json=[{
                "state": "grounded",
                "affected_entity": ["role-a", "responsibility-a", "task-a", "knowledge-a"],
                "knowledge_requirement_id": "knowledge-a",
                "exact_reference_versions": [f"{reference.id}:1"],
                "reason": "Approved synthetic evidence.",
            }],
            conflicts_json=[],
            unresolved_json=[],
            instrumentation_json={},
            source_snapshot_json={"approved_references": [{"reference_id": reference.id, "version": 1}]},
            actor_user_id=actor.id,
        ))
        db.commit()

    selected_group = ["role-a", "responsibility-a", "task-a", "accuracy-a", "knowledge-a"]
    for entity_type, entity_id in [
        ("role", "role-a"),
        ("responsibility", "responsibility-a"),
        ("task", "task-a"),
        ("rubric", "accuracy-a"),
        ("knowledge", "knowledge-a"),
    ]:
        review_entity(client, headers, session_id, proposal, entity_type, entity_id, "accepted")

    def published_entity_counts(db):
        return {
            "roles": db.query(ProfessionalRole).filter_by(tenant_id=tenant_id, scope="tenant").count(),
            "responsibilities": db.query(ProfessionalResponsibility).filter_by(tenant_id=tenant_id).count(),
            "responsibility_versions": db.query(ProfessionalResponsibilityVersion)
                .join(ProfessionalResponsibility)
                .filter(ProfessionalResponsibility.tenant_id == tenant_id).count(),
            "rubrics": db.query(RubricVersion).filter_by(tenant_id=tenant_id).count(),
            "rubric_criteria": db.query(RubricCriterion)
                .join(RubricVersion, RubricCriterion.rubric_version_id == RubricVersion.id)
                .filter(RubricVersion.tenant_id == tenant_id).count(),
            "tasks": db.query(TaskDefinition).filter_by(tenant_id=tenant_id, scope="tenant").count(),
            "task_versions": db.query(TaskDefinitionVersion)
                .join(TaskDefinition)
                .filter(TaskDefinition.tenant_id == tenant_id, TaskDefinition.scope == "tenant").count(),
            "task_references": db.query(TaskVersionReference)
                .join(TaskDefinitionVersion)
                .join(TaskDefinition)
                .filter(TaskDefinition.tenant_id == tenant_id, TaskDefinition.scope == "tenant").count(),
            "mappings": db.query(PublicationEntityMapping).filter_by(tenant_id=tenant_id).count(),
        }

    with SessionLocal() as db:
        initial_entity_counts = published_entity_counts(db)

    def inject_after(original):
        def injected(*args, **kwargs):
            result = original(*args, **kwargs)
            raise SQLAlchemyError(f"injected failure: {failure_stage}")
        return injected

    with monkeypatch.context() as patch:
        if failure_stage == "after_role_creation":
            patch.setattr("app.main.create_professional_role", inject_after(main_module.create_professional_role))
        elif failure_stage == "after_responsibility_creation":
            patch.setattr("app.main.create_responsibility", inject_after(main_module.create_responsibility))
        else:
            original_add = Session.add

            def failing_add(db_session, instance, *args, **kwargs):
                result = original_add(db_session, instance, *args, **kwargs)
                target = {
                    "after_rubric_creation": RubricVersion,
                    "after_reference_association": TaskVersionReference,
                    "during_task_publication": TaskDefinitionVersion,
                }.get(failure_stage)
                if target is not None and isinstance(instance, target):
                    raise SQLAlchemyError(f"injected failure: {failure_stage}")
                return result

            patch.setattr(Session, "add", failing_add)
            if failure_stage == "before_final_commit":
                original_commit = Session.commit
                injected_once = {"done": False}

                def failing_commit(db_session):
                    operation = next(
                        (
                            item for item in db_session.identity_map.values()
                            if isinstance(item, PublicationOperation) and item.status == "succeeded"
                        ),
                        None,
                    )
                    if operation is not None and not injected_once["done"]:
                        injected_once["done"] = True
                        raise SQLAlchemyError(f"injected failure: {failure_stage}")
                    return original_commit(db_session)

                patch.setattr(Session, "commit", failing_commit)

        result = client.post(
            f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
            headers=headers,
            json={
                "idempotency_key": f"failure-matrix-{failure_stage}",
                "selected_group": selected_group,
                "proposal_version": proposal["proposal_version"],
            },
        )

    assert result.status_code == 409, result.text
    with SessionLocal() as db:
        operation = db.query(PublicationOperation).filter_by(
            tenant_id=tenant_id,
            idempotency_key=f"failure-matrix-{failure_stage}",
        ).one()
        assert operation.status == "failed"
        assert published_entity_counts(db) == initial_entity_counts

    retry = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json={
            "idempotency_key": f"failure-matrix-{failure_stage}",
            "selected_group": selected_group,
            "proposal_version": proposal["proposal_version"],
        },
    )
    assert retry.status_code == 200, retry.text
    assert retry.json()["status"] == "succeeded"


def test_idempotency_replay_and_changed_payload(client, monkeypatch):
    headers, tenant_id = provision_admin(client, "phase55-idempotency")
    session_id, proposal = create_session_and_proposal(client, headers, monkeypatch)
    payload = {
        "idempotency_key": "same-request",
        "selected_group": ["role-a"],
        "proposal_version": proposal["proposal_version"],
    }
    first = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json=payload,
    )
    assert first.status_code == 409
    replay = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json=payload,
    )
    assert replay.status_code == 409
    changed = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json={**payload, "selected_group": ["role-b"]},
    )
    assert changed.status_code == 409

    with SessionLocal() as db:
        assert db.query(PublicationOperation).filter(PublicationOperation.tenant_id == tenant_id).count() >= 1


def test_reference_revocation_after_preview_blocks_publication(client, monkeypatch):
    headers, tenant_id = provision_admin(client, "phase55-reference-race")
    session_id, proposal = create_session_and_proposal(client, headers, monkeypatch)

    with SessionLocal() as db:
        actor = db.query(User).filter(User.tenant_id == tenant_id).first()
        reference = __import__("app.models", fromlist=["ReferenceDocument"]).ReferenceDocument(
            tenant_id=tenant_id,
            slug="race-reference",
            title="Race reference",
            markdown_content="Authorized synthetic truth.",
            subrole="all",
            category="brand_guidelines",
            approval_status="approved",
            version=1,
            created_by_user_id=actor.id,
            updated_by_user_id=actor.id,
        )
        db.add(reference)
        db.flush()
        proposal_row = db.query(__import__("app.models", fromlist=["ConfigurationProposal"]).ConfigurationProposal).filter(
            __import__("app.models", fromlist=["ConfigurationProposal"]).ConfigurationProposal.id == proposal["id"]
        ).first()
        proposal_row.entities_json["responsibilities"][0]["supporting_references"] = [
            {"reference_id": reference.id, "version": 1}
        ]
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(proposal_row, "entities_json")
        db.add(OrganizationalGroundingOperation(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            session_id=session_id,
            proposal_id=proposal["id"],
            proposal_version=proposal["proposal_version"],
            context_version=proposal["base_context_version"],
            grounding_fingerprint="reference-race-grounding",
            status="current",
            states_json=[{
                "state": "grounded",
                "affected_entity": ["role-a", "responsibility-a", "task-a", "knowledge-a"],
                "knowledge_requirement_id": "knowledge-a",
                "exact_reference_versions": [f"{reference.id}:1"],
                "reason": "Exact reference is approved.",
            }],
            conflicts_json=[],
            unresolved_json=[],
            instrumentation_json={},
            source_snapshot_json={"approved_references": [{"reference_id": reference.id, "version": 1}]},
            actor_user_id=actor.id,
        ))
        db.commit()
        reference_id = reference.id

    selected = ["role-a", "responsibility-a", "task-a", "accuracy-a", "knowledge-a"]
    for entity_type, entity_id in [
        ("role", "role-a"),
        ("responsibility", "responsibility-a"),
        ("task", "task-a"),
        ("rubric", "accuracy-a"),
        ("knowledge", "knowledge-a"),
    ]:
        review_entity(client, headers, session_id, proposal, entity_type, entity_id, "accepted")

    preview = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publication/preview",
        headers=headers,
        json={"selected_group": selected, "proposal_version": proposal["proposal_version"]},
    )
    assert preview.status_code == 200
    assert preview.json()["ready"] is False

    with SessionLocal() as db:
        reference = db.query(__import__("app.models", fromlist=["ReferenceDocument"]).ReferenceDocument).filter(
            __import__("app.models", fromlist=["ReferenceDocument"]).ReferenceDocument.id == reference_id
        ).first()
        reference.approval_status = "revoked"
        db.commit()

    publish = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json={
            "idempotency_key": "reference-race-key",
            "selected_group": selected,
            "proposal_version": proposal["proposal_version"],
        },
    )
    assert publish.status_code == 409
    assert "reference_authority_changed" in str(publish.json()) or "publication_blocked" in str(publish.json())


def test_stale_proposal_revision_and_concurrent_key_replay(client, monkeypatch):
    headers, tenant_id = provision_admin(client, "phase55-concurrency")
    session_id, proposal = create_session_and_proposal(client, headers, monkeypatch)

    stale = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publication/preview",
        headers=headers,
        json={"selected_group": ["role-a"], "proposal_version": proposal["proposal_version"] + 1},
    )
    assert stale.status_code == 409

    payload = {
        "idempotency_key": "concurrent-identical-key",
        "selected_group": ["role-a"],
        "proposal_version": proposal["proposal_version"],
    }
    first = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json=payload,
    )
    second = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json=payload,
    )
    assert first.status_code == second.status_code == 409

    with SessionLocal() as db:
        operations = db.query(PublicationOperation).filter(
            PublicationOperation.tenant_id == tenant_id,
            PublicationOperation.idempotency_key == "concurrent-identical-key",
        ).all()
        assert len(operations) == 1


def test_successful_publication_creates_active_records_and_employee_task_submission(client, monkeypatch):
    headers, tenant_id = provision_admin(client, "phase55-success")
    session_id, proposal = create_session_and_proposal(client, headers, monkeypatch)
    operations_report = (
        "Reviewed 12 procurement and receiving records. Matched each purchase order to its "
        "invoice and receiving confirmation; 11 records reconciled with no discrepancy. One "
        "record, PO-2047 item 3, showed 18 units received against 20 invoiced, a two-unit "
        "variance. I verified the source documents, recorded the variance for follow-up, and "
        "retained the invoice and receiving references. All other totals and approvals matched "
        "the approved operations standard."
    )
    approved_reference_text = (
        "Review every submitted operations record against its source entry. Record the total "
        "number checked, the number reconciled, and each discrepancy with the affected record "
        "identifier. Do not mark an unverified record as compliant. Escalate unresolved "
        "discrepancies to the operations manager."
    )
    contract_path = Path(__file__).resolve().parents[1] / "evaluation/phase55-operations-acceptance-v2.json"
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    assert contract["approved_excerpt"] in approved_reference_text

    with SessionLocal() as db:
        from app.models import ReferenceDocument
        from app.reference_embeddings import index_reference_document

        reference = ReferenceDocument(
            tenant_id=tenant_id,
            slug="approved-operation-standard",
            title="Approved operation standard",
            markdown_content=approved_reference_text,
            subrole="all",
            category="brand_guidelines",
            approval_status="approved",
            version=1,
            created_by_user_id=db.query(User).filter(User.tenant_id == tenant_id).first().id,
            updated_by_user_id=db.query(User).filter(User.tenant_id == tenant_id).first().id,
        )
        db.add(reference)
        db.flush()
        reference_id = reference.id

        proposal_row = db.query(__import__("app.models", fromlist=["ConfigurationProposal"]).ConfigurationProposal).filter(
            __import__("app.models", fromlist=["ConfigurationProposal"]).ConfigurationProposal.id == proposal["id"]
        ).first()
        proposal_row.entities_json["responsibilities"][0]["supporting_references"] = [
            {"reference_id": reference_id, "version": 1}
        ]
        task_entity = proposal_row.entities_json["tasks"][0]
        task_entity["description"] = (
            "Review every submitted operations record against its source entry and document "
            "the reconciliation results."
        )
        task_entity["input_schema"] = [{
            "key": "operations_review_report",
            "label": "Operations review report",
            "description": "Record totals checked, reconciliation outcomes, and discrepancies.",
            "type": "long_text",
            "required": True,
            "multiple": False,
            "options": [],
        }]
        task_entity["expected_deliverables"] = ["Operations review report"]
        task_entity["completion_expectations"] = [
            "State scope, reconcile outcomes, and explain any discrepancy."
        ]
        proposal_row.entities_json["rubric_criteria"][0]["passing_threshold"] = 80
        proposal_row.entities_json["rubric_criteria"][0]["work_type"] = "text"
        proposal_row.entities_json["rubric_criteria"][0]["subrole"] = "role-a"
        proposal_row.entities_json["rubric_criteria"][0]["provisional_weight"] = 100
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(proposal_row, "entities_json")
        proposal_row.generation_fingerprint = "phase55-success-fixture"
        index_reference_document(db, reference)
        db.commit()

        grounding = OrganizationalGroundingOperation(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            session_id=session_id,
            proposal_id=proposal["id"],
            proposal_version=proposal["proposal_version"],
            context_version=proposal["base_context_version"],
            grounding_fingerprint="phase55-success-grounding",
            status="current",
            states_json=[{
                "state": "grounded",
                "affected_entity": ["role-a", "responsibility-a", "task-a", "knowledge-a"],
                "knowledge_requirement_id": "knowledge-a",
                "exact_reference_versions": [f"{reference_id}:1"],
                "reason": "Approved synthetic evidence.",
            }],
            conflicts_json=[],
            unresolved_json=[],
            instrumentation_json={"provider_call_count": 0},
            source_snapshot_json={"approved_references": [{"reference_id": reference_id, "version": 1}]},
            actor_user_id=db.query(User).filter(User.tenant_id == tenant_id).first().id,
        )
        db.add(grounding)
        db.commit()

    selected = ["role-a", "responsibility-a", "task-a", "accuracy-a", "knowledge-a"]
    for entity_type, entity_id in [
        ("role", "role-a"),
        ("responsibility", "responsibility-a"),
        ("task", "task-a"),
        ("rubric", "accuracy-a"),
        ("knowledge", "knowledge-a"),
    ]:
        review_entity(client, headers, session_id, proposal, entity_type, entity_id, "accepted")

    published = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json={
            "idempotency_key": "phase55-success-publication",
            "selected_group": selected,
            "proposal_version": proposal["proposal_version"],
        },
    )
    assert published.status_code == 200, published.json()
    operation = published.json()
    assert operation["status"] == "succeeded"
    assert operation["entity_mappings"]
    assert operation["exact_versions"]

    replay = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json={
            "idempotency_key": "phase55-success-publication",
            "selected_group": selected,
            "proposal_version": proposal["proposal_version"],
        },
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == operation["id"]

    with SessionLocal() as db:
        role = db.query(ProfessionalRole).filter(
            ProfessionalRole.tenant_id == tenant_id,
            ProfessionalRole.scope == "tenant",
            ProfessionalRole.name == "Operations Reviewer",
        ).first()
        assert role is not None
        responsibility = db.query(ProfessionalResponsibility).filter(
            ProfessionalResponsibility.tenant_id == tenant_id,
            ProfessionalResponsibility.professional_role_id == role.id,
        ).first()
        assert responsibility is not None
        task = db.query(TaskDefinition).filter(
            TaskDefinition.tenant_id == tenant_id,
            TaskDefinition.key == "operations-review",
        ).first()
        assert task is not None
        task_version = db.query(TaskDefinitionVersion).filter(
            TaskDefinitionVersion.task_definition_id == task.id,
            TaskDefinitionVersion.is_current.is_(True),
            TaskDefinitionVersion.is_published.is_(True),
        ).first()
        assert task_version is not None
        assert [field["key"] for field in task_version.input_schema_json if field["required"]] == (
            contract["required_input_keys"]
        )

    employee_login_email = f"phase55-employee-{uuid.uuid4().hex[:6]}@example.com"
    employee_username = f"employee-{uuid.uuid4().hex[:6]}"
    with SessionLocal() as db:
        tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
        employee = User(
            email=employee_login_email,
            username=employee_username,
            password_hash=hash_password("EmployeePassSecure123!"),
            tenant_id=tenant_id,
        )
        db.add(employee)
        db.flush()
        role = db.query(ProfessionalRole).filter(
            ProfessionalRole.tenant_id == tenant_id,
            ProfessionalRole.name == "Operations Reviewer",
        ).first()
        db.add(Membership(
            user_id=employee.id,
            tenant_id=tenant_id,
            role=RoleName.USER.value,
            subroles=[role.id],
        ))
        db.commit()

    employee_login = client.post(
        "/api/auth/login",
        json={"email": employee_login_email, "password": "EmployeePassSecure123!"},
    )
    assert employee_login.status_code == 200
    employee_headers = {
        "Authorization": f"Bearer {employee_login.json()['access_token']}",
        "X-Tenant-ID": str(tenant_id),
    }
    submission = client.post(
        "/api/submissions",
        headers=employee_headers,
        json={
            "title": "Published task employee submission",
            "work_type": "text",
            "content_text": operations_report,
            "task_definition_id": operation["entity_mappings"]["task-a"]["target_entity_id"],
            "task_version_id": operation["entity_mappings"]["task-a"]["target_version"],
            "performing_role_id": operation["entity_mappings"]["role-a"]["target_entity_id"],
            "task_inputs": {"operations_review_report": operations_report},
        },
    )
    assert submission.status_code == 200
    submission_id = submission.json()["id"]

    class MockOperationsEvaluationProvider:
        name = "phase55-sufficiency-mock"
        model = "offline-operations-review"

        def review(self, submission_text, criteria, references, context):
            from app.schemas import EvaluationDraft

            evaluation_context = next(
                item["professional_role_context"]["evaluation_context"]
                for item in context
                if isinstance(item.get("professional_role_context"), dict)
                and isinstance(
                    item["professional_role_context"].get("evaluation_context"),
                    dict,
                )
            )
            assessments = []
            for responsibility_item in evaluation_context["responsibilities"]:
                assessments.append({
                    "responsibility_id": responsibility_item["responsibility_id"],
                    "responsibility_version": responsibility_item["responsibility_version"],
                    "state": "insufficient_evidence",
                    "reasoning_summary": "The report does not identify an escalation owner.",
                    "evidence": [{
                        "source_type": "submission_text",
                        "quote": submission_text[:180],
                    }],
                    "supporting_references": [
                        {
                            "reference_id": item["reference_id"],
                            "version": item["version"],
                        }
                        for item in responsibility_item.get("supporting_references", [])
                    ],
                    "missing_information": [
                    "Escalation owner for the unresolved discrepancy",
                    ],
                    "actionable_guidance": [
                    "Identify the operations manager responsible for escalation.",
                    ],
                })
            return EvaluationDraft(
                strengths=["The report records the checked totals and identified variance."],
                mistakes=[],
                improvements=["Keep the source references with the follow-up record."],
                criteria=[
                    {
                        "criterion_key": criterion["key"],
                        "assessment": "met",
                        "feedback": "The submitted report provides review details.",
                        "evidence": [submission_text[:120]],
                    }
                    for criterion in criteria
                ],
                reference_ids=[reference["id"] for reference in references],
                responsibility_assessments=assessments,
            )

    from app.config import settings
    monkeypatch.setattr(settings, "SEMANTIC_EVIDENCE_VERIFICATION_ENABLED", False)
    monkeypatch.setattr(
        "app.reference_retrieval.cosine_similarity",
        lambda *_args: 1.0,
    )
    monkeypatch.setattr(
        "app.evaluations.create_provider",
        lambda: MockOperationsEvaluationProvider(),
    )
    evaluated = client.post(
        f"/api/submissions/{submission_id}/review",
        headers=employee_headers,
        json={},
    )
    assert evaluated.status_code == 200, evaluated.text
    evaluation_response = evaluated.json()[0]
    evaluation_context_snapshot = evaluation_response["evaluation_context_snapshot"]
    need_by_id = {
        item["id"]: item for item in evaluation_context_snapshot.get("evidence_needs", [])
    }
    deliverable_coverage = [
        item for item in evaluation_context_snapshot.get("evidence_need_coverage", [])
        if need_by_id[item["need_id"]]["source_type"] in {
            "expected_deliverable",
            "completion_expectation",
        }
    ]
    assert len(deliverable_coverage) == 2
    assert all(item["submission_information_provided"] for item in deliverable_coverage)
    assert all(
        item["coverage_status"] != "missing_submission_information"
        for item in deliverable_coverage
    )
    expected_state = contract["unverified_owner_claim_state"]
    assert evaluation_response["sufficiency_snapshot"]["state"] == expected_state
    assert evaluation_response["result"]["sufficiency"]["state"] == expected_state
    assert any(issue["state"] == expected_state and issue["responsibility_ids"]
               for issue in evaluation_response["sufficiency_snapshot"]["issues"])
    assert any(
        item["finding_type"] == contract["unverified_owner_claim_finding_type"]
        and item["semantic_support_state"] in {"not_verified", "inconclusive"}
        and item["responsibility_ids"]
        for item in evaluation_response["result"]["guidance"]
    )
    assert evaluation_response["task_input_snapshot"] == {
        "operations_review_report": operations_report,
    }

    with SessionLocal() as db:
        persisted_submission = db.query(__import__("app.models", fromlist=["Submission"]).Submission).filter(
            __import__("app.models", fromlist=["Submission"]).Submission.id == submission_id
        ).first()
        assert persisted_submission is not None
        assert persisted_submission.tenant_id == tenant_id
        assert persisted_submission.task_version_id is not None
        assert persisted_submission.performing_role_id is not None
        persisted_event = db.query(EvaluationEvent).filter(
            EvaluationEvent.submission_id == submission_id,
        ).one()
        assert persisted_event.sufficiency_snapshot["state"] == expected_state
        assert persisted_event.task_snapshot["expected_deliverables"] == [
            "Operations review report",
        ]
        assert persisted_event.task_snapshot["task_version_id"] == (
            operation["entity_mappings"]["task-a"]["target_version"]
        )
        assert persisted_event.task_input_snapshot == {
            "operations_review_report": operations_report,
        }


def test_role_only_selection_is_blocked_by_dependency_closure(client, monkeypatch):
    headers, _tenant_id = provision_admin(client, "phase55-closure")
    session_id, proposal = create_session_and_proposal(client, headers, monkeypatch)

    with SessionLocal() as db:
        grounding = OrganizationalGroundingOperation(
            id=str(uuid.uuid4()),
            tenant_id=db.query(Tenant).filter(Tenant.slug.like("phase55-closure-%")).first().id,
            session_id=session_id,
            proposal_id=proposal["id"],
            proposal_version=proposal["proposal_version"],
            context_version=proposal["base_context_version"],
            grounding_fingerprint="closure-grounding",
            status="current",
            states_json=[{
                "state": "grounded",
                "affected_entity": ["role-a", "responsibility-a", "task-a", "knowledge-a"],
                "knowledge_requirement_id": "knowledge-a",
                "reason": "Approved closure evidence.",
            }],
            conflicts_json=[],
            unresolved_json=[],
            instrumentation_json={},
            source_snapshot_json={},
            actor_user_id=db.query(User).filter(User.username.like("phase55-closure-%")).first().id,
        )
        db.add(grounding)
        db.commit()

    for entity_type, entity_id in [
        ("role", "role-a"),
        ("responsibility", "responsibility-a"),
        ("task", "task-a"),
        ("rubric", "accuracy-a"),
        ("knowledge", "knowledge-a"),
    ]:
        review_entity(client, headers, session_id, proposal, entity_type, entity_id, "accepted")

    preview = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publication/preview",
        headers=headers,
        json={"selected_group": ["role-a"], "proposal_version": proposal["proposal_version"]},
    )
    assert preview.status_code == 200
    reasons = preview.json()["blocking_reasons"]
    assert any(item["code"] == "dependency_closure_missing" for item in reasons)


def test_partial_group_publication_and_resolution(client, monkeypatch):
    headers, tenant_id = provision_admin(client, "phase55-partial")
    session_id, proposal = create_session_and_proposal(client, headers, monkeypatch)

    with SessionLocal() as db:
        proposal_row = db.query(__import__("app.models", fromlist=["ConfigurationProposal"]).ConfigurationProposal).filter(
            __import__("app.models", fromlist=["ConfigurationProposal"]).ConfigurationProposal.id == proposal["id"]
        ).first()
        for criterion in proposal_row.entities_json["rubric_criteria"]:
            criterion["provisional_weight"] = 100
            criterion["passing_threshold"] = 80
            criterion["work_type"] = "text"
        proposal_row.entities_json["tasks"][1]["eligible_role_entity_ids"] = ["role-a"]
        proposal_row.entities_json["tasks"][1]["responsibility_entity_ids"] = ["responsibility-a"]
        proposal_row.entities_json["knowledge_requirements"][0]["required_information"] = (
            "Compliance policy for operational record verification"
        )
        proposal_row.entities_json["knowledge_requirements"][0]["reason"] = "Required audit evidence"
        proposal_row.entities_json["knowledge_requirements"][1]["required_information"] = (
            "Kiln safety temperature calibration table"
        )
        proposal_row.entities_json["knowledge_requirements"][1]["reason"] = "Required firing limits"
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(proposal_row, "entities_json")
        db.commit()

    def create_approved_reference(slug, title, content):
        response = client.post(
            "/api/references",
            headers=headers,
            json={
                "slug": slug,
                "title": title,
                "markdown_content": content,
                "subrole": "all",
                "category": "brand_guidelines",
                "approval_status": "approved",
                "product_ids": [],
            },
        )
        assert response.status_code in {200, 201}, response.text
        return response.json()

    reference_a = create_approved_reference(
        "group-a-operations-records",
        "Group A operational records",
        "Compliance policy for operational record verification. Operations review accurate report. "
        "Review operations work and produce an accurate review report.",
    )

    class MockGroundingVerifier:
        def verify_evidence_batch(self, findings, references):
            finding = findings[0]["finding"].casefold()
            search_term = "kiln" if "kiln" in finding else "compliance"
            reference = next(
                (
                    candidate for candidate in references
                    if any(search_term in chunk["text"].casefold() for chunk in candidate["chunks"])
                ),
                references[0],
            )
            chunk = reference["chunks"][0]
            return {
                "results": [{
                    "finding_id": findings[0]["finding_id"],
                    "status": "supported",
                    "explanation": "The approved synthetic source supports the requirement.",
                    "citations": [{
                        "reference_id": reference["id"],
                        "version": reference["version"],
                        "chunk_id": chunk["chunk_id"],
                        "quote": chunk["text"],
                    }],
                }]
            }

    from app.config import settings
    import app.organizational_knowledge as knowledge_module
    monkeypatch.setattr(settings, "GROQ_API_KEY", "mock-offline-key")
    monkeypatch.setattr(settings, "SEMANTIC_EVIDENCE_VERIFICATION_ENABLED", True)
    monkeypatch.setattr(
        "app.organizational_knowledge.create_provider",
        lambda: MockGroundingVerifier(),
    )
    monkeypatch.setattr("app.reference_retrieval.embed_query", lambda _query: [1.0])
    monkeypatch.setattr("app.reference_retrieval.cosine_similarity", lambda _left, _right: 1.0)
    original_retrieve = knowledge_module.retrieve_reference_chunks

    def scoped_retrieval(db, **kwargs):
        results = original_retrieve(db, **kwargs)
        query = str(kwargs.get("query_text", "")).casefold()
        marker = "kiln" if "kiln" in query else "compliance"
        return [
            item for item in results
            if marker in str(item["chunk"].chunk_text or "").casefold()
        ]

    monkeypatch.setattr(knowledge_module, "retrieve_reference_chunks", scoped_retrieval)
    grounded_a = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/ground",
        headers=headers,
        json={},
    )
    assert grounded_a.status_code == 200, grounded_a.text
    assert any(
        state["knowledge_requirement_id"] == "knowledge-a" and state["state"] == "grounded"
        for state in grounded_a.json()["states"]
    ), [
        (state["knowledge_requirement_id"], state["state"], state.get("reason"))
        for state in grounded_a.json()["states"]
    ]
    assert any(
        state["knowledge_requirement_id"] == "knowledge-b"
        and state["state"] == "missing_authoritative_knowledge"
        for state in grounded_a.json()["states"]
    )

    for entity_type, entity_id in [
        ("role", "role-a"),
        ("responsibility", "responsibility-a"),
        ("task", "task-a"),
        ("rubric", "accuracy-a"),
        ("knowledge", "knowledge-a"),
    ]:
        review_entity(client, headers, session_id, proposal, entity_type, entity_id, "accepted")
    for entity_type, entity_id in [
        ("role", "role-b"),
        ("task", "task-b"),
        ("rubric", "accuracy-b"),
        ("knowledge", "knowledge-b"),
    ]:
        review_entity(client, headers, session_id, proposal, entity_type, entity_id, "accepted")

    group_a = ["role-a", "responsibility-a", "task-a", "accuracy-a", "knowledge-a"]
    group_b = ["role-a", "responsibility-a", "task-b", "accuracy-b", "knowledge-b"]

    preview_b = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publication/preview",
        headers=headers,
        json={"selected_group": group_b, "proposal_version": proposal["proposal_version"]},
    )
    assert preview_b.status_code == 200
    assert preview_b.json()["ready"] is False

    def published_entity_counts(db):
        return {
            "roles": db.query(ProfessionalRole).filter_by(tenant_id=tenant_id, scope="tenant").count(),
            "responsibilities": db.query(ProfessionalResponsibility).filter_by(tenant_id=tenant_id).count(),
            "responsibility_versions": db.query(ProfessionalResponsibilityVersion)
                .join(ProfessionalResponsibility)
                .filter(ProfessionalResponsibility.tenant_id == tenant_id).count(),
            "rubrics": db.query(RubricVersion).filter_by(tenant_id=tenant_id).count(),
            "rubric_criteria": db.query(RubricCriterion)
                .join(RubricVersion, RubricCriterion.rubric_version_id == RubricVersion.id)
                .filter(RubricVersion.tenant_id == tenant_id).count(),
            "tasks": db.query(TaskDefinition).filter_by(tenant_id=tenant_id, scope="tenant").count(),
            "task_versions": db.query(TaskDefinitionVersion)
                .join(TaskDefinition)
                .filter(TaskDefinition.tenant_id == tenant_id, TaskDefinition.scope == "tenant").count(),
        }

    with SessionLocal() as db:
        initial_entity_counts = published_entity_counts(db)

    published_a = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json={
            "idempotency_key": "partial-group-a",
            "selected_group": group_a,
            "proposal_version": proposal["proposal_version"],
        },
    )
    assert published_a.status_code == 200, published_a.json()
    assert published_a.json()["status"] == "succeeded"

    with SessionLocal() as db:
        after_group_a_counts = published_entity_counts(db)
        assert after_group_a_counts == {
            **initial_entity_counts,
            "roles": initial_entity_counts["roles"] + 1,
            "responsibilities": initial_entity_counts["responsibilities"] + 2,
            "responsibility_versions": initial_entity_counts["responsibility_versions"] + 2,
            "rubrics": initial_entity_counts["rubrics"] + 1,
            "rubric_criteria": initial_entity_counts["rubric_criteria"] + 1,
            "tasks": initial_entity_counts["tasks"] + 1,
            "task_versions": initial_entity_counts["task_versions"] + 1,
        }

    reference_b = create_approved_reference(
        "group-b-kiln-calibration",
        "Group B kiln calibration table",
        "Kiln safety temperature calibration table: use the approved firing temperature ranges for each material.",
    )
    grounded_b = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/ground",
        headers=headers,
        json={},
    )
    assert grounded_b.status_code == 200, grounded_b.text
    assert any(
        state["knowledge_requirement_id"] == "knowledge-b" and state["state"] == "grounded"
        for state in grounded_b.json()["states"]
    )
    assert grounded_b.json()["id"] != grounded_a.json()["id"]

    published_b = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/publish",
        headers=headers,
        json={
            "idempotency_key": "partial-group-b",
            "selected_group": group_b,
            "proposal_version": proposal["proposal_version"],
        },
    )
    assert published_b.status_code == 200
    assert published_b.json()["status"] == "succeeded"

    with SessionLocal() as db:
        roles = db.query(ProfessionalRole).filter(
            ProfessionalRole.tenant_id == tenant_id,
            ProfessionalRole.scope == "tenant",
        ).all()
        assert published_entity_counts(db) == {
            **initial_entity_counts,
            "roles": initial_entity_counts["roles"] + 1,
            "responsibilities": initial_entity_counts["responsibilities"] + 2,
            "responsibility_versions": initial_entity_counts["responsibility_versions"] + 2,
            "rubrics": initial_entity_counts["rubrics"] + 1,
            "rubric_criteria": initial_entity_counts["rubric_criteria"] + 1,
            "tasks": initial_entity_counts["tasks"] + 2,
            "task_versions": initial_entity_counts["task_versions"] + 2,
        }
        assert len(roles) == initial_entity_counts["roles"] + 1
        role_id = roles[0].id
        responsibilities = db.query(ProfessionalResponsibility).filter_by(tenant_id=tenant_id).all()
        assert len(responsibilities) == initial_entity_counts["responsibilities"] + 2
        rubrics = db.query(RubricVersion).filter_by(tenant_id=tenant_id, subrole=role_id).all()
        assert len(rubrics) == 1
        assert db.query(RubricCriterion).filter_by(rubric_version_id=rubrics[0].id).count() == 1
        assert db.query(TaskDefinition).filter_by(tenant_id=tenant_id, scope="tenant").count() == 2
        operation_ids = {
            published_a.json()["id"],
            published_b.json()["id"],
        }
        role_mappings = db.query(PublicationEntityMapping).filter(
            PublicationEntityMapping.operation_id.in_(operation_ids),
            PublicationEntityMapping.proposal_entity_type == "role",
            PublicationEntityMapping.proposal_entity_id == "role-a",
        ).order_by(PublicationEntityMapping.created_at.asc()).all()
        responsibility_mappings = db.query(PublicationEntityMapping).filter(
            PublicationEntityMapping.operation_id.in_(operation_ids),
            PublicationEntityMapping.proposal_entity_type == "responsibility",
            PublicationEntityMapping.proposal_entity_id == "responsibility-a",
        ).order_by(PublicationEntityMapping.created_at.asc()).all()
        assert [item.disposition for item in role_mappings] == ["created", "reused"]
        assert [item.target_entity_id for item in role_mappings] == [role_id, role_id]
        assert [item.disposition for item in responsibility_mappings] == ["created", "reused"]
        assert len({item.target_version for item in responsibility_mappings}) == 1
        responsibility_id = responsibility_mappings[0].target_entity_id
        assert responsibility_mappings[1].target_entity_id == responsibility_id
        assert db.query(ProfessionalResponsibilityVersion).filter_by(
            responsibility_id=responsibility_id,
        ).count() == 1
        rubric_mappings = db.query(PublicationEntityMapping).filter(
            PublicationEntityMapping.operation_id.in_(operation_ids),
            PublicationEntityMapping.proposal_entity_type == "rubric",
        ).all()
        accuracy_mappings = {
            item.proposal_entity_id: item
            for item in rubric_mappings
            if item.proposal_entity_id in {"accuracy-a", "accuracy-b"}
        }
        assert accuracy_mappings["accuracy-a"].disposition == "created"
        assert accuracy_mappings["accuracy-b"].disposition == "reused"
        assert accuracy_mappings["accuracy-a"].target_entity_id == accuracy_mappings["accuracy-b"].target_entity_id
        task_mappings = {
            item.proposal_entity_id: item
            for item in db.query(PublicationEntityMapping).filter(
                PublicationEntityMapping.operation_id.in_(operation_ids),
                PublicationEntityMapping.proposal_entity_type == "task",
            ).all()
        }
        assert task_mappings["task-a"].disposition == "created"
        assert task_mappings["task-b"].disposition == "created"
        for task_id, expected_reference in [
            ("task-a", reference_a),
            ("task-b", reference_b),
        ]:
            version = db.query(TaskDefinitionVersion).filter_by(
                task_definition_id=task_mappings[task_id].target_entity_id,
                version=task_mappings[task_id].target_version,
            ).one()
            associations = db.query(TaskVersionReference).filter_by(
                task_version_id=version.id,
            ).all()
            assert (int(expected_reference["id"]), expected_reference["version"]) in {
                (item.reference_id, item.reference_version) for item in associations
            }
        assert db.query(TaskDefinitionVersion).filter(
            TaskDefinitionVersion.task_definition_id.in_(
                db.query(TaskDefinition.id).filter_by(tenant_id=tenant_id, scope="tenant")
            ),
        ).count() == 2
        operations = db.query(PublicationOperation).filter(
            PublicationOperation.tenant_id == tenant_id,
        ).all()
        assert len(operations) == 2
    grounding_history = client.get(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/grounding/history",
        headers=headers,
    )
    assert grounding_history.status_code == 200
    assert {item["id"] for item in grounding_history.json()} >= {
        grounded_a.json()["id"],
        grounded_b.json()["id"],
    }
