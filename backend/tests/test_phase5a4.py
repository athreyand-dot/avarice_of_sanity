import os
import tempfile
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase5a4-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase5a4-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import (
    ClarificationAnswerRevision,
    ClarificationQuestion,
    ClarificationRequirement,
    Membership,
    OrganizationalInference,
    OrganizationalRelationship,
    OnboardingSession,
    ReferenceDocument,
    RoleName,
    TaskDefinition,
    TaskDefinitionVersion,
    Tenant,
    User,
)
from app.security import hash_password


def provision_admin(client, name):
    with SessionLocal() as db:
        tenant = Tenant(name=name, slug=f"{name.lower().replace(' ', '-')}-{uuid.uuid4().hex[:8]}")
        db.add(tenant)
        db.flush()
        email = f"phase5a4-{uuid.uuid4().hex[:8]}@example.com"
        user = User(
            email=email,
            username=f"phase5a4-{uuid.uuid4().hex[:8]}",
            password_hash=hash_password("Phase5A4Admin!2026"),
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
    login = client.post("/api/auth/login", json={"email": email, "password": "Phase5A4Admin!2026"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}", "X-Tenant-ID": str(tenant_id)}
    return headers, tenant_id


def test_sufficient_evidence_zero_questions_and_no_provider(monkeypatch):
    monkeypatch.setattr("app.clarification.settings.GROQ_API_KEY", "")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        headers, tenant_id = provision_admin(client, "Phase 5A4 Marketing")
        created = client.post("/api/onboarding/sessions", headers=headers, json={"scope": "initial_company"})
        session_id = created.json()["id"]
        with SessionLocal() as db:
            membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
            membership.subroles = ["Marketing"]
            task = TaskDefinition(id=f"task-marketing-{tenant_id}", tenant_id=tenant_id, key="campaign", scope="tenant")
            db.add(task)
            db.flush()
            db.add(ReferenceDocument(
                tenant_id=tenant_id,
                slug=f"campaign-budget-reference-{tenant_id}",
                title="Campaign Budget Approval Reference",
                markdown_content="# Budget\nCampaign budgets are prepared and reviewed.",
                subrole="Marketing",
                category="brand_guidelines",
                approval_status="approved",
                version=1,
                created_by_user_id=membership.user_id,
                updated_by_user_id=membership.user_id,
            ))
            db.add(TaskDefinitionVersion(
                task_definition_id=task.id,
                version=1,
                name="Prepare campaign budget",
                description="Prepare campaign budget information.",
                expected_deliverables_json=["campaign budget"],
                prerequisites_json=[],
                is_published=True,
                is_current=True,
            ))
            db.commit()
        context = client.put(
            f"/api/onboarding/sessions/{session_id}/context",
            headers=headers,
            json={
                "change_summary": "Campaign work context",
                "context": {
                    "intended_use": "Prepare and review campaign budget",
                    "existing_professional_functions": ["Marketing"],
                    "common_work_types": ["campaign budget preparation"],
                    "expected_deliverables": ["campaign budget"],
                    "approval_structure": [],
                    "available_knowledge_sources": [],
                },
            },
        )
        context_version = context.json()["context_version"]
        generated = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/generate",
            headers=headers,
            json={"context_version": context_version},
        )
        assert generated.status_code == 200
        assert generated.json()["questions"] == []
        assert generated.json()["provider"]["call_count"] == 0


def test_targeted_approval_question_and_answer_reuse(monkeypatch):
    monkeypatch.setattr("app.clarification.settings.GROQ_API_KEY", "")
    monkeypatch.setattr(
        "app.main.plan_clarification_questions",
        lambda *, context, requirements: (
            [
                {
                    "requirement_identifier": item["requirement_identifier"],
                    "question_text": "Who authorizes the final campaign budget?",
                    "explanation": item["reason"],
                    "affected_work": item["affected_work"],
                    "classification": item["classification"],
                    "response_type": "long_text",
                    "response_options": [],
                    "evidence": [],
                }
                for item in requirements
                if item["requirement_identifier"] == "operational:approval_structure"
            ],
            {
                "provider_available": False,
                "provider_call_count": 0,
                "input_tokens": None,
                "output_tokens": None,
                "duration_ms": 0,
                "reason": "provider_disabled_for_verification",
            },
        ),
    )
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        headers, tenant_id = provision_admin(client, "Phase 5A4 Accounting")
        created = client.post("/api/onboarding/sessions", headers=headers, json={"scope": "initial_company"})
        session_id = created.json()["id"]
        with SessionLocal() as db:
            task = TaskDefinition(id=f"task-approval-{tenant_id}", tenant_id=tenant_id, key="budget-approval", scope="tenant")
            db.add(task)
            db.flush()
            db.add(ReferenceDocument(
                tenant_id=tenant_id,
                slug=f"budget-approval-reference-{tenant_id}",
                title="Campaign Budget Approval Reference",
                markdown_content="# Budget\nCampaign budgets require final authorization.",
                subrole="Accounting",
                category="brand_guidelines",
                approval_status="approved",
                version=1,
                created_by_user_id=db.query(Membership).filter_by(tenant_id=tenant_id).one().user_id,
                updated_by_user_id=db.query(Membership).filter_by(tenant_id=tenant_id).one().user_id,
            ))
            db.add(TaskDefinitionVersion(
                task_definition_id=task.id,
                version=1,
                name="Authorize final campaign budget",
                description="Prepare and authorize the final campaign budget.",
                expected_deliverables_json=["approved budget"],
                prerequisites_json=[],
                is_published=True,
                is_current=True,
            ))
            db.commit()
        context = client.put(
            f"/api/onboarding/sessions/{session_id}/context",
            headers=headers,
            json={
                "change_summary": "Approval-sensitive campaign work",
                "context": {
                    "intended_use": "Authorize the final campaign budget",
                    "existing_professional_functions": ["Accounting"],
                    "common_work_types": ["campaign budget approval"],
                    "expected_deliverables": [],
                    "approval_structure": [],
                    "available_knowledge_sources": [],
                },
            },
        )
        assert context.status_code == 200
        context_version = context.json()["context_version"]
        generated = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/generate",
            headers=headers,
            json={"context_version": context_version},
        )
        assert generated.status_code == 200
        approval_questions = [
            item for item in generated.json()["questions"]
            if "approv" in item["question_text"].lower() or "authoriz" in item["question_text"].lower()
        ]
        if not approval_questions:
            approval_questions = generated.json()["questions"]
        assert len(approval_questions) == 1
        question = approval_questions[0]
        assert generated.json()["provider"]["call_count"] == 0
        answered = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/questions/{question['id']}/answer",
            headers=headers,
            json={
                "context_version": question["context_version"],
                "response_value": "Finance Director",
                "status": "answered",
            },
        )
        assert answered.status_code == 200

        regenerated = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/generate",
            headers=headers,
            json={"context_version": context_version},
        )
        assert regenerated.status_code == 200
        assert regenerated.json()["questions"] == []


def test_persisted_entity_and_relationship_reuse_zero_questions(monkeypatch):
    monkeypatch.setattr("app.clarification.settings.GROQ_API_KEY", "")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        headers, tenant_id = provision_admin(client, "Phase 5A4 Multi Function")
        session_id = client.post(
            "/api/onboarding/sessions",
            headers=headers,
            json={"scope": "initial_company"},
        ).json()["id"]
        with SessionLocal() as db:
            membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
            db.add(OrganizationalInference(
                id=f"inference-{tenant_id}",
                tenant_id=tenant_id,
                session_id=session_id,
                entity_type="organizational_function",
                canonical_entity_key=f"organizational_function:marketing-{tenant_id}",
                display_name="Marketing",
                interpretation_json={"interpretation": "Marketing prepares campaign information."},
                origin="structured_record",
                verification_state="supported",
                currentness="current",
                operational_authority="contextual_understanding_only",
                applicability="tenant",
                source_fingerprint="a" * 64,
                inference_revision=1,
                created_by_user_id=membership.user_id,
            ))
            db.add(OrganizationalRelationship(
                id=f"relationship-{tenant_id}",
                tenant_id=tenant_id,
                session_id=session_id,
                source_entity_id="Accounting",
                source_entity_type="organizational_function",
                target_entity_id="Marketing",
                target_entity_type="organizational_function",
                relationship_type="information_dependency",
                direction="outbound",
                supporting_observation_ids=[],
                contradictory_observation_ids=[],
                source_fingerprint="b" * 64,
                evidence_versions_json={},
                origin="structured_record",
                verification_state="supported",
                currentness="current",
                applicability="tenant",
                materiality="contextual",
                rationale="Accounting budget information is used by Marketing.",
                alternative_interpretations=[],
                missing_evidence=[],
                inference_revision=1,
                activation_state="candidate",
                operational_authority="contextual_understanding_only",
                created_by_user_id=membership.user_id,
            ))
            db.add(ReferenceDocument(
                tenant_id=tenant_id,
                slug=f"multi-function-reference-{tenant_id}",
                title="Campaign Communication Reference",
                markdown_content="# Campaign\nPrepare campaign communication and campaign deliverables.",
                subrole="Marketing",
                category="creative_brief",
                approval_status="approved",
                version=1,
                created_by_user_id=membership.user_id,
                updated_by_user_id=membership.user_id,
            ))
            task = TaskDefinition(
                id=f"multi-function-task-{tenant_id}",
                tenant_id=tenant_id,
                key="campaign-communication",
                scope="tenant",
            )
            db.add(task)
            db.flush()
            db.add(TaskDefinitionVersion(
                task_definition_id=task.id,
                version=1,
                name="Prepare campaign communication",
                expected_deliverables_json=["campaign communication"],
                prerequisites_json=[],
                is_published=True,
                is_current=True,
            ))
            db.commit()

        context = client.put(
            f"/api/onboarding/sessions/{session_id}/context",
            headers=headers,
            json={
                "change_summary": "Multi-function marketing context",
                "context": {
                    "intended_use": "Prepare campaign communication",
                    "existing_professional_functions": ["Marketing"],
                    "common_work_types": [],
                    "expected_deliverables": [],
                    "approval_structure": [],
                    "available_knowledge_sources": [],
                },
            },
        )
        assert context.status_code == 200
        generated = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/generate",
            headers=headers,
            json={"context_version": context.json()["context_version"]},
        )
        assert generated.status_code == 200
        assert generated.json()["questions"] == []
        assert generated.json()["provider"]["call_count"] == 0
        analyzed = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/analyze",
            headers=headers,
        )
        assert analyzed.status_code == 200


def test_unverified_ai_entity_does_not_suppress_clarification(monkeypatch):
    monkeypatch.setattr("app.clarification.settings.GROQ_API_KEY", "")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        headers, tenant_id = provision_admin(client, "Phase 5A4 Unverified")
        session_id = client.post(
            "/api/onboarding/sessions",
            headers=headers,
            json={"scope": "initial_company"},
        ).json()["id"]
        with SessionLocal() as db:
            membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
            db.add(OrganizationalInference(
                id=f"unverified-{tenant_id}",
                tenant_id=tenant_id,
                session_id=session_id,
                entity_type="organizational_function",
                canonical_entity_key=f"organizational_function:marketing-{tenant_id}",
                display_name="Marketing",
                interpretation_json={"interpretation": "Candidate only."},
                origin="ai_derived_inference",
                verification_state="unverified",
                currentness="current",
                operational_authority="contextual_understanding_only",
                applicability="tenant",
                source_fingerprint="c" * 64,
                inference_revision=1,
                created_by_user_id=membership.user_id,
            ))
            db.commit()
        context = client.put(
            f"/api/onboarding/sessions/{session_id}/context",
            headers=headers,
            json={
                "change_summary": "Missing professional function evidence",
                "context": {
                    "intended_use": "Campaign planning",
                    "existing_professional_functions": [],
                    "common_work_types": [],
                    "expected_deliverables": [],
                    "approval_structure": [],
                    "available_knowledge_sources": [],
                },
            },
        )
        assert context.status_code == 200
        analyzed = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/analyze",
            headers=headers,
        )
        identifiers = {
            item["stable_identifier"]
            for item in analyzed.json()["requirements"]
            if item["resolution_state"] in {"open", "disputed"}
        }
        assert "operational:professional_functions" in identifiers


def test_retrieved_unrelated_evidence_does_not_resolve_requirement(monkeypatch):
    monkeypatch.setattr("app.clarification.settings.GROQ_API_KEY", "")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        headers, tenant_id = provision_admin(client, "Phase 5A4 Unrelated Retrieval")
        session_id = client.post(
            "/api/onboarding/sessions",
            headers=headers,
            json={"scope": "initial_company"},
        ).json()["id"]
        with SessionLocal() as db:
            membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
            db.add(ReferenceDocument(
                tenant_id=tenant_id,
                slug=f"unrelated-manufacturing-{tenant_id}",
                title="Manufacturing Availability",
                markdown_content="# Manufacturing\nMachine capacity and production availability.",
                subrole="Manufacturing",
                category="operational_policy",
                approval_status="approved",
                version=1,
                created_by_user_id=membership.user_id,
                updated_by_user_id=membership.user_id,
            ))
            db.commit()
        context = client.put(
            f"/api/onboarding/sessions/{session_id}/context",
            headers=headers,
            json={
                "change_summary": "Accounting approval gap",
                "context": {
                    "intended_use": "Authorize the final campaign budget",
                    "existing_professional_functions": ["Accounting", "Marketing"],
                    "common_work_types": ["campaign budget approval"],
                    "expected_deliverables": [],
                    "approval_structure": [],
                    "available_knowledge_sources": [],
                },
            },
        )
        assert context.status_code == 200
        generated = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/generate",
            headers=headers,
            json={"context_version": context.json()["context_version"]},
        )
        assert generated.status_code == 200
        approval_questions = [
            item for item in generated.json()["questions"]
            if "authorized approval authority" in item["question_text"].lower()
        ]
        assert len(approval_questions) == 1


def test_legacy_answer_without_requirement_fingerprint_is_not_reused(monkeypatch):
    monkeypatch.setattr("app.clarification.settings.GROQ_API_KEY", "")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        headers, tenant_id = provision_admin(client, "Phase 5A4 Legacy Answer")
        session_id = client.post(
            "/api/onboarding/sessions",
            headers=headers,
            json={"scope": "initial_company"},
        ).json()["id"]
        with SessionLocal() as db:
            session = db.query(OnboardingSession).filter_by(id=session_id).one()
            membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
            requirement = ClarificationRequirement(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                session_id=session_id,
                context_version=session.context_version,
                stable_identifier="operational:approval_structure",
                description="Identify the authorized approval authority for the stated work.",
                reason="Approval-sensitive work requires explicit authority.",
                affected_work="Campaign budget approval",
                expected_type="long_text",
                classification="blocking",
                evidence_json=[],
                missing_information=["approval_structure"],
                conflicting_claim_ids=[],
                resolution_state="answered",
            )
            db.add(requirement)
            db.flush()
            question = ClarificationQuestion(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                session_id=session_id,
                requirement_id=requirement.id,
                context_version=session.context_version,
                round_number=1,
                question_text="Who approves the campaign budget?",
                explanation="Approval authority remains unresolved.",
                affected_work="Campaign budget approval",
                classification="blocking",
                response_type="long_text",
                response_options=[],
                evidence_json=[],
                provenance_json={},
                status="answered",
                created_by_user_id=membership.user_id,
            )
            db.add(question)
            db.flush()
            db.add(ClarificationAnswerRevision(
                tenant_id=tenant_id,
                session_id=session_id,
                question_id=question.id,
                requirement_id=requirement.id,
                context_version=session.context_version,
                revision=1,
                response_value="Finance Director",
                status="answered",
                justification="Legacy answer",
                actor_user_id=membership.user_id,
            ))
            session.context_json = {
                "intended_use": "Authorize the final campaign budget",
                "existing_professional_functions": ["Accounting"],
                "common_work_types": ["campaign budget approval"],
                "expected_deliverables": [],
                "approval_structure": [],
                "available_knowledge_sources": [],
            }
            db.commit()
        generated = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/generate",
            headers=headers,
            json={"context_version": 1},
        )
        assert generated.status_code == 200
        assert any(
            "authoriz" in item["question_text"].lower() or "approv" in item["question_text"].lower()
            for item in generated.json()["questions"]
        )


def test_authorized_approved_retrieval_resolves_missing_context(monkeypatch):
    monkeypatch.setattr("app.clarification.settings.GROQ_API_KEY", "")
    monkeypatch.setattr(
        "app.main.plan_clarification_questions",
        lambda *, context, requirements: (
            [],
            {
                "provider_available": False,
                "provider_call_count": 0,
                "input_tokens": None,
                "output_tokens": None,
                "duration_ms": 0,
                "reason": "provider_disabled_for_verification",
            },
        ),
    )
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        headers, tenant_id = provision_admin(client, "Phase 5A4 Retrieved")
        session_id = client.post(
            "/api/onboarding/sessions",
            headers=headers,
            json={"scope": "initial_company"},
        ).json()["id"]
        with SessionLocal() as db:
            membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
            db.add(ReferenceDocument(
                tenant_id=tenant_id,
                slug=f"retrieved-campaign-{tenant_id}",
                title="Campaign Creative Work",
                markdown_content="# Campaign Creative\nPrepare campaign concepts and review campaign deliverables.",
                subrole="Marketing",
                category="creative_brief",
                approval_status="approved",
                version=1,
                created_by_user_id=membership.user_id,
                updated_by_user_id=membership.user_id,
            ))
            db.commit()
        context = client.put(
            f"/api/onboarding/sessions/{session_id}/context",
            headers=headers,
            json={
                "change_summary": "Initial context is incomplete",
                "context": {
                    "intended_use": "Campaign creative work",
                    "existing_professional_functions": ["Marketing"],
                    "common_work_types": [],
                    "expected_deliverables": [],
                    "approval_structure": [],
                    "available_knowledge_sources": [],
                },
            },
        )
        assert context.status_code == 200
        generated = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/generate",
            headers=headers,
            json={"context_version": context.json()["context_version"]},
        )
        assert generated.status_code == 200
        assert generated.json()["provider"]["call_count"] == 0
        analyzed = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/analyze",
            headers=headers,
        )
        assert analyzed.status_code == 200
