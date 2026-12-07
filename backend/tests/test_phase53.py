import os
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase53-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase53-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Membership, RoleName, Tenant, User
from app.security import hash_password


@pytest.fixture
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def provision_admin(client, prefix):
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
        db.add(Membership(user_id=user.id, tenant_id=tenant.id, role=RoleName.ADMIN.value, subroles=["unassigned"]))
        db.commit()
        tenant_id = tenant.id
        email = user.email
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "AdminPassSecure123!"},
    )
    assert login.status_code == 200
    headers = auth(login.json()["access_token"])
    headers["X-Tenant-ID"] = str(tenant_id)
    return headers, tenant_id


def context_session(client, headers, intended_use, extra=None):
    created = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    )
    assert created.status_code == 200
    session_id = created.json()["id"]
    context = {
        "company_identity": "Synthetic organization",
        "business_description": "An organization with arbitrary professional terminology.",
        "intended_use": intended_use,
        "industry": None,
        "products_or_services": [],
        "departments": [],
        "team_structure": [],
        "existing_professional_functions": [],
        "common_work_types": [],
        "expected_deliverables": [],
        "approval_structure": [],
        "available_knowledge_sources": [],
        "existing_software_applications": [],
    }
    if extra:
        context.update(extra)
    saved = client.put(
        f"/api/onboarding/sessions/{session_id}/context",
        headers=headers,
        json={"change_summary": "Minimal context", "context": context},
    )
    assert saved.status_code == 200
    return session_id


def mocked_proposal(intent):
    role_id = f"{intent}-role"
    responsibility_id = f"{intent}-responsibility"
    task_id = f"{intent}-task"
    knowledge_id = f"{intent}-knowledge"
    return {
        "roles": [
            {
                "entity_id": role_id,
                "name": f"{intent.title()} Specialist",
                "description": f"Review work for {intent}.",
                "organizational_purpose": "Guide the stated organizational work.",
                "department_or_scope": "General",
                "match_type": "new_tenant_role",
                "source_claim_ids": [],
                "unresolved_assumptions": ["Human approval policy is not supplied."],
            }
        ],
        "responsibilities": [
            {
                "entity_id": responsibility_id,
                "role_entity_id": role_id,
                "title": f"{intent.title()} review",
                "description": "Assess evidence against the submitted requirements.",
                "classification": "quality",
                "priority": 50,
                "requirement_level": "advisory",
                "expected_outcomes": ["Structured review"],
                "applicable_conditions": [],
                "required_authoritative_knowledge": [knowledge_id],
                "source_claim_ids": [],
                "unresolved_assumptions": [],
            }
        ],
        "tasks": [
            {
                "entity_id": task_id,
                "name": f"{intent.title()} task",
                "description": f"Evaluate {intent}.",
                "eligible_role_entity_ids": [role_id],
                "responsibility_entity_ids": [responsibility_id],
                "review_work_types": ["text"],
                "input_schema": [
                    {
                        "key": "work_evidence",
                        "label": "Work evidence",
                        "description": "Evidence for review",
                        "type": "long_text",
                        "required": True,
                        "multiple": False,
                        "options": [],
                    }
                ],
                "prerequisites": [
                    {"kind": "required_field", "field_key": "work_evidence", "reason": "Evidence is required"}
                ],
                "expected_deliverables": ["Review report"],
                "completion_expectations": ["Cite available evidence"],
                "knowledge_requirement_ids": [knowledge_id],
                "rubric_criterion_ids": [f"{intent}-clarity"],
                "dependency_ids": [role_id, responsibility_id],
                "source_claim_ids": [],
                "unresolved_assumptions": ["Authoritative policy is missing."],
            }
        ],
        "knowledge_requirements": [
            {
                "entity_id": knowledge_id,
                "related_entity_ids": [role_id, responsibility_id, task_id],
                "required_information": "Approved organizational review criteria",
                "reason": "Required to assess compliance",
                "existing_reference": None,
                "missing_knowledge": True,
                "classification": "required",
                "source_scope": "tenant",
                "conflicts": [],
            }
        ],
        "rubric_criteria": [
            {
                "key": f"{intent}-clarity",
                "title": "Evidence clarity",
                "description": "Whether the available evidence is clear and specific.",
                "provisional_weight": 100,
                "assessment_basis": "Submitted work and approved evidence",
                "responsibility_entity_ids": [responsibility_id],
                "required_evidence": ["Submitted work"],
                "source_claim_ids": [],
            }
        ],
        "dependencies": [
            {"source": responsibility_id, "target": role_id, "kind": "responsibility_depends_on_role"},
            {"source": task_id, "target": responsibility_id, "kind": "task_depends_on_responsibility"},
            {"source": task_id, "target": f"{intent}-clarity", "kind": "task_depends_on_rubric"},
            {"source": task_id, "target": knowledge_id, "kind": "task_depends_on_knowledge"},
        ],
    }


def test_mocked_product_independent_proposals_and_draft_status(client, monkeypatch):
    headers, _tenant_id = provision_admin(client, "phase53-marketing")
    session_id = context_session(
        client,
        headers,
        "Marketing content review",
        {
            "industry": "Apparel",
            "existing_professional_functions": ["Marketing"],
            "common_work_types": ["content review"],
            "expected_deliverables": ["approved copy"],
            "products_or_services": [],
        },
    )
    monkeypatch.setattr(
        "app.main.plan_configuration_proposal",
        lambda context: (
            mocked_proposal("marketing"),
            {
                "provider_available": True,
                "provider_call_count": 1,
                "input_tokens": 200,
                "output_tokens": 80,
                "duration_ms": 25,
                "provider": "groq",
                "model": "test-model",
            },
        ),
    )
    generated = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/generate",
        headers=headers,
        json={},
    )
    assert generated.status_code == 200
    assert generated.json()["status"] == "draft"
    assert len(generated.json()["entities"]["roles"]) == 1
    assert generated.json()["entities"]["tasks"][0]["input_schema"][0]["type"] == "long_text"
    assert generated.json()["diagnostics"]["entity_count"] <= 100
    assert generated.json()["provider"] == "groq"

    current = client.get(
        f"/api/onboarding/sessions/{session_id}/proposal",
        headers=headers,
    )
    assert current.status_code == 200
    assert current.json()["id"] == generated.json()["id"]


def test_context_change_marks_proposal_stale_and_preserves_history(client, monkeypatch):
    headers, _tenant_id = provision_admin(client, "phase53-stale")
    session_id = context_session(client, headers, "Bug investigation")
    monkeypatch.setattr(
        "app.main.plan_configuration_proposal",
        lambda context: (
            mocked_proposal("software"),
            {
                "provider_available": True,
                "provider_call_count": 1,
                "input_tokens": 100,
                "output_tokens": 40,
                "duration_ms": 15,
                "provider": "groq",
                "model": "test-model",
            },
        ),
    )
    first = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/generate",
        headers=headers,
        json={},
    )
    assert first.status_code == 200

    stale = client.put(
        f"/api/onboarding/sessions/{session_id}/context",
        headers=headers,
        json={
            "change_summary": "Changed intended use",
            "context": {
                "company_identity": "Synthetic organization",
                "business_description": "A software organization.",
                "intended_use": "Security investigation",
                "industry": "Software",
                "products_or_services": [],
                "departments": [],
                "team_structure": [],
                "existing_professional_functions": ["Engineering"],
                "common_work_types": ["incident review"],
                "expected_deliverables": ["incident report"],
                "approval_structure": [],
                "available_knowledge_sources": [],
                "existing_software_applications": ["Issue tracker"],
            },
        },
    )
    assert stale.status_code == 200
    old = client.get(
        f"/api/onboarding/sessions/{session_id}/proposal",
        headers=headers,
    )
    assert old.status_code == 200
    assert old.json()["status"] == "stale"

    history = client.get(
        f"/api/onboarding/sessions/{session_id}/proposal/history",
        headers=headers,
    )
    assert history.status_code == 200
    assert len(history.json()) == 1


def test_answer_path_persists_claim_and_preserves_history(client, monkeypatch):
    headers, _tenant_id = provision_admin(client, "phase53-answer")
    session_id = context_session(client, headers, "Quality inspection")
    monkeypatch.setattr(
        "app.main.plan_clarification_questions",
        lambda *, context, requirements: (
            [
                {
                    "requirement_identifier": requirement["requirement_identifier"],
                    "question_text": "What review evidence applies?",
                    "explanation": requirement["reason"],
                    "affected_work": requirement["affected_work"],
                    "classification": requirement["classification"],
                    "response_type": "short_text",
                    "response_options": [],
                    "evidence": [],
                }
                for requirement in requirements[:12]
            ],
            {
                "provider_available": True,
                "provider_call_count": 1,
                "input_tokens": 20,
                "output_tokens": 10,
                "duration_ms": 3,
            },
        ),
    )
    generated = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/generate",
        headers=headers,
        json={},
    )
    assert generated.status_code == 200
    question = generated.json()["questions"][0]
    answered = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/questions/{question['id']}/answer",
        headers=headers,
        json={
            "context_version": question["context_version"],
            "response_value": "Operations and Quality Assurance",
            "status": "answered",
        },
    )
    assert answered.status_code == 200
    assert answered.json()["status"] == "answered"
    history = client.get(
        f"/api/onboarding/sessions/{session_id}/clarification/history",
        headers=headers,
    )
    assert history.status_code == 200
    assert len(history.json()["answers"]) == 1


def test_same_industry_different_intended_use_previous_answer_reuse_and_concurrency(client, monkeypatch):
    headers, _tenant_id = provision_admin(client, "phase53-dependencies")
    quality_session = context_session(
        client,
        headers,
        "Quality inspection",
        {"industry": "Apparel", "common_work_types": ["garment inspection"]},
    )
    marketing_session = context_session(
        client,
        headers,
        "Marketing content review",
        {"industry": "Apparel", "common_work_types": ["campaign copy review"]},
    )

    monkeypatch.setattr(
        "app.main.plan_configuration_proposal",
        lambda context: (
            mocked_proposal(
                "quality" if "quality" in str(context["organization"]["intended_use"]).lower() else "marketing"
            ),
            {
                "provider_available": True,
                "provider_call_count": 1,
                "input_tokens": 30,
                "output_tokens": 10,
                "duration_ms": 4,
                "provider": "groq",
                "model": "test-model",
            },
        ),
    )
    quality = client.post(
        f"/api/onboarding/sessions/{quality_session}/proposal/generate",
        headers=headers,
        json={},
    )
    marketing = client.post(
        f"/api/onboarding/sessions/{marketing_session}/proposal/generate",
        headers=headers,
        json={},
    )
    assert quality.status_code == marketing.status_code == 200
    assert quality.json()["entities"]["roles"][0]["name"] != marketing.json()["entities"]["roles"][0]["name"]

    repeat = client.post(
        f"/api/onboarding/sessions/{quality_session}/proposal/generate",
        headers=headers,
        json={},
    )
    assert repeat.status_code == 200
    assert repeat.json()["id"] == quality.json()["id"]

    history = client.get(
        f"/api/onboarding/sessions/{quality_session}/proposal/history",
        headers=headers,
    )
    assert history.status_code == 200
    assert len(history.json()) == 1


def test_provider_failure_malformed_output_and_cross_tenant(client, monkeypatch):
    headers, tenant_id = provision_admin(client, "phase53-security")
    session_id = context_session(client, headers, "Expense verification")

    monkeypatch.setattr(
        "app.main.plan_configuration_proposal",
        lambda context: (
            None,
            {
                "provider_available": False,
                "provider_call_count": 0,
                "input_tokens": None,
                "output_tokens": None,
                "duration_ms": None,
                "reason": "provider_api_key_unavailable",
            },
        ),
    )
    unavailable = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/generate",
        headers=headers,
        json={},
    )
    assert unavailable.status_code == 200
    assert unavailable.json()["status"] == "unavailable"
    assert "estimated_cost" in unavailable.json()

    monkeypatch.setattr(
        "app.main.plan_configuration_proposal",
        lambda context: (
            {"roles": "not-a-list"},
            {
                "provider_available": True,
                "provider_call_count": 1,
                "input_tokens": 10,
                "output_tokens": 5,
                "duration_ms": 5,
                "provider": "groq",
                "model": "test-model",
            },
        ),
    )
    malformed = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/generate",
        headers=headers,
        json={},
    )
    assert malformed.status_code == 200
    assert malformed.json()["status"] == "draft"

    employee = User(
        email="phase53-employee@example.com",
        username="phase53-employee",
        password_hash=hash_password("EmployeePass123!"),
        tenant_id=tenant_id,
    )
    with SessionLocal() as db:
        db.add(employee)
        db.flush()
        db.add(Membership(user_id=employee.id, tenant_id=tenant_id, role=RoleName.USER.value, subroles=["unassigned"]))
        db.commit()
    employee_login = client.post(
        "/api/auth/login",
        json={"email": "phase53-employee@example.com", "password": "EmployeePass123!"},
    )
    employee_headers = auth(employee_login.json()["access_token"])
    employee_headers["X-Tenant-ID"] = str(tenant_id)
    denied = client.get(
        f"/api/onboarding/sessions/{session_id}/proposal",
        headers=employee_headers,
    )
    assert denied.status_code == 403
