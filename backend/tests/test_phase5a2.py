import os
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase5a2-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase5a2-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import (
    Membership,
    OrganizationalInference,
    ProfessionalRole,
    RoleName,
    Submission,
    TaskDefinition,
    TaskDefinitionVersion,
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


def provision_admin(client, name):
    with SessionLocal() as db:
        tenant = Tenant(name=name, slug=f"{name.lower().replace(' ', '-')}-{uuid.uuid4().hex[:8]}")
        db.add(tenant)
        db.flush()
        email = f"phase5a2-{uuid.uuid4().hex[:8]}@example.com"
        user = User(
            email=email,
            username=f"phase5a2-{uuid.uuid4().hex[:8]}",
            password_hash=hash_password("Phase5A2Admin!2026"),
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
    login = client.post("/api/auth/login", json={"email": email, "password": "Phase5A2Admin!2026"})
    assert login.status_code == 200
    headers = {
        "Authorization": f"Bearer {login.json()['access_token']}",
        "X-Tenant-ID": str(tenant_id),
    }
    return headers, tenant_id


def create_historical_submission(db, tenant_id, task_id=None):
    membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
    db.add(Submission(
        tenant_id=tenant_id,
        user_id=membership.user_id,
        title="Historical accounting and campaign work",
        work_type="text",
        status="completed",
        content_text="Prepared budgets, verified invoices, and prepared campaign advertisements.",
        task_definition_id=task_id,
    ))
    db.commit()


def test_ai_fallback_receives_authorized_history_and_persists_valid_candidate(client, monkeypatch):
    headers, tenant_id = provision_admin(client, "Phase5A2 Multi Function")
    session_id = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    ).json()["id"]

    with SessionLocal() as db:
        create_historical_submission(db, tenant_id)

    inventory = client.get(
        "/api/organizational/evidence-inventory",
        headers=headers,
        params={"session_id": session_id},
    )
    assert inventory.status_code == 200
    submission_sources = [
        item for item in inventory.json()["sources"]
        if item["source_type"] == "submission"
    ]
    assert submission_sources

    class MockPlanner:
        calls = 0
        input_payload = None

        def infer_organizational_entities(self, payload):
            MockPlanner.calls += 1
            MockPlanner.input_payload = payload
            source = submission_sources[0]
            return {
                "candidates": [{
                    "entity_type": "organizational_function",
                    "display_name": "Integrated Commercial Operations",
                    "interpretation": "Budget preparation and campaign work indicate candidate organizational functions.",
                    "supporting_source_ids": [source["stable_source_id"]],
                    "supporting_source_locators": [source["source_locator"]],
                }],
                "unresolved": [{
                    "entity_type": "candidate_department",
                    "canonical_entity_key": "candidate_department:accounting",
                    "interpretation": "Formal departmental boundaries remain unresolved.",
                    "missing_evidence": ["explicit department structure"],
                }],
            }

    mock_provider = MockPlanner()
    monkeypatch.setattr("app.config.settings.GROQ_API_KEY", "mock-key")
    monkeypatch.setattr("app.organizational_inference.settings.GROQ_API_KEY", "mock-key")
    monkeypatch.setattr("app.organizational_inference.create_provider", lambda: mock_provider)

    analyzed = client.post(
        "/api/organizational/inferences/analyze",
        headers=headers,
        params={"session_id": session_id},
    )
    assert analyzed.status_code == 200
    body = analyzed.json()
    assert MockPlanner.calls == 1
    assert MockPlanner.input_payload["tenant_id"] == tenant_id
    assert body["provider"]["call_count"] == 1
    assert body["inferences"]
    inference = body["inferences"][0]
    assert inference["tenant_id"] == tenant_id
    assert inference["origin"] == "ai_derived_inference"
    assert inference["verification_state"] == "unverified"
    assert inference["operational_authority"] == "contextual_understanding_only"


def test_ai_output_rejects_foreign_missing_and_authority_claims(client, monkeypatch):
    headers, tenant_id = provision_admin(client, "Phase5A2 Evidence Validation")
    session_id = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    ).json()["id"]

    class RejectingPlanner:
        def infer_organizational_entities(self, payload):
            return {
                "candidates": [
                    {
                        "entity_type": "candidate_department",
                        "display_name": "Foreign Department",
                        "interpretation": "This candidate is supported by a foreign observation.",
                        "supporting_source_ids": ["submission:999999"],
                        "supporting_source_locators": ["submissions/999999"],
                    },
                    {
                        "entity_type": "candidate_department",
                        "display_name": "Approval Department",
                        "interpretation": "This interpretation grants approval authority and department membership.",
                        "supporting_source_ids": [],
                        "supporting_source_locators": [],
                    },
                ],
                "unresolved": [],
            }

    monkeypatch.setattr("app.organizational_inference.settings.GROQ_API_KEY", "mock-key")
    monkeypatch.setattr("app.organizational_inference.create_provider", lambda: RejectingPlanner())

    analyzed = client.post(
        "/api/organizational/inferences/analyze",
        headers=headers,
        params={"session_id": session_id},
    )
    assert analyzed.status_code == 200
    assert analyzed.json()["inferences"] == []
    assert len(analyzed.json()["unresolved"]) >= 1


def test_repeated_analysis_is_duplicate_free_and_no_second_provider_call(client, monkeypatch):
    headers, tenant_id = provision_admin(client, "Phase5A2 Stable Identity")
    session_id = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    ).json()["id"]
    role_id = f"phase5a2-role-{tenant_id}"
    with SessionLocal() as db:
        role = ProfessionalRole(
            id=role_id,
            tenant_id=tenant_id,
            name="Laboratory Analyst",
            scope="tenant",
            evaluator_type="general",
            is_active=True,
        )
        db.add(role)
        db.commit()
        membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
        membership.subroles = ["Laboratory Analyst"]
        db.commit()

    first = client.post(
        "/api/organizational/inferences/analyze",
        headers=headers,
        params={"session_id": session_id},
    )
    assert first.status_code == 200
    assert first.json()["provider"]["call_count"] == 0
    first_ids = [item["id"] for item in first.json()["inferences"]]

    second = client.post(
        "/api/organizational/inferences/analyze",
        headers=headers,
        params={"session_id": session_id},
    )
    assert second.status_code == 200
    second_ids = [item["id"] for item in second.json()["inferences"]]
    assert second_ids == first_ids
    assert second.json()["provider"]["call_count"] == 0
    with SessionLocal() as db:
        current = db.query(OrganizationalInference).filter(
            OrganizationalInference.tenant_id == tenant_id,
            OrganizationalInference.currentness == "current",
        ).all()
        assert len(current) == len({item.canonical_entity_key for item in current})


def test_ordinary_employee_cannot_analyze_or_list(client):
    admin_headers, tenant_id = provision_admin(client, "Phase5A2 Authorization")
    with SessionLocal() as db:
        email = f"employee-{uuid.uuid4().hex[:8]}@example.com"
        employee = User(
            email=email,
            username=f"employee-{uuid.uuid4().hex[:8]}",
            password_hash=hash_password("EmployeePass!2026"),
            tenant_id=tenant_id,
        )
        db.add(employee)
        db.flush()
        db.add(Membership(
            user_id=employee.id,
            tenant_id=tenant_id,
            role=RoleName.USER.value,
            subroles=["unassigned"],
        ))
        db.commit()
    login = client.post("/api/auth/login", json={"email": email, "password": "EmployeePass!2026"})
    employee_headers = {
        "Authorization": f"Bearer {login.json()['access_token']}",
        "X-Tenant-ID": str(tenant_id),
    }
    assert client.post("/api/organizational/inferences/analyze", headers=employee_headers).status_code == 403
    assert client.get("/api/organizational/inferences", headers=employee_headers).status_code == 403
