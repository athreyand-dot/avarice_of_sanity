import os
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase56-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase56-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import ExpansionSession, Membership, OnboardingSession, ProfessionalRole, RoleName, Tenant, User
from app.proposal_generation import build_proposal_context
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
    return {"Authorization": f"Bearer {login.json()['access_token']}", "X-Tenant-ID": str(tenant_id)}, tenant_id


def test_expansion_reuses_existing_context_and_persists_history(client):
    headers, tenant_id = provision_admin(client, "phase56-context")
    initial = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    )
    assert initial.status_code == 200
    session_id = initial.json()["id"]
    saved = client.put(
        f"/api/onboarding/sessions/{session_id}/context",
        headers=headers,
        json={
            "change_summary": "Published baseline",
            "context": {
                "company_identity": "Synthetic marketing company",
                "business_description": "Independent marketing organization.",
                "intended_use": "Marketing review",
                "departments": ["Marketing"],
                "existing_professional_functions": ["Marketing Reviewer"],
            },
        },
    )
    assert saved.status_code == 200

    created = client.post(
        "/api/expansion/sessions",
        headers=headers,
        json={
            "expansion_objective": "Add customer support operations",
            "requested_change": "Create a customer support department and support response task.",
            "affected_areas": ["Customer Support"],
            "supporting_documents": [],
        },
    )
    assert created.status_code == 200
    expansion = created.json()
    assert expansion["tenant_id"] == tenant_id
    assert expansion["organizational_context_version"] == 2
    assert expansion["history"][0]["operation"] == "created"

    with SessionLocal() as db:
        row = db.query(ExpansionSession).filter_by(id=expansion["id"]).first()
        linked = db.query(OnboardingSession).filter_by(id=row.onboarding_session_id).first()
        assert linked is not None
        assert linked.context_json["company_identity"] == "Synthetic marketing company"


def test_expansion_impact_preserves_existing_roles_and_marks_potential_matches(client):
    headers, tenant_id = provision_admin(client, "phase56-impact")
    with SessionLocal() as db:
        role = ProfessionalRole(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            name="Quality Inspector",
            description="Inspect quality work.",
            responsibilities="Quality inspection",
            scope="tenant",
            evaluator_type="general",
            is_active=True,
        )
        db.add(role)
        db.commit()
        role_id = role.id

    created = client.post(
        "/api/expansion/sessions",
        headers=headers,
        json={
            "expansion_objective": "Add inspection task",
            "requested_change": "Quality Inspector adds a final inspection task.",
            "affected_areas": ["Quality"],
            "supporting_documents": [],
        },
    )
    expansion = created.json()
    analyzed = client.post(
        f"/api/expansion/sessions/{expansion['id']}/impact/analyze",
        headers=headers,
    )
    assert analyzed.status_code == 200
    impact = analyzed.json()["impact_analysis"]
    role_item = next(item for item in impact if item["entity_type"] == "professional_role")
    assert role_item["entity_id"] == role_id
    assert role_item["disposition"] in {"potentially_affected", "unaffected_preserved"}
    assert all(item["entity_id"] != role_id or item["proposed_change"] for item in impact)


def test_expansion_inventory_and_history_are_tenant_scoped(client):
    first_headers, first_tenant = provision_admin(client, "phase56-first")
    second_headers, second_tenant = provision_admin(client, "phase56-second")

    first = client.post(
        "/api/expansion/sessions",
        headers=first_headers,
        json={
            "expansion_objective": "First tenant expansion",
            "requested_change": "Add a new support workflow",
            "affected_areas": ["Support"],
            "supporting_documents": [],
        },
    )
    assert first.status_code == 200
    second = client.post(
        "/api/expansion/sessions",
        headers=second_headers,
        json={
            "expansion_objective": "Second tenant expansion",
            "requested_change": "Add a release workflow",
            "affected_areas": ["Engineering"],
            "supporting_documents": [],
        },
    )
    assert second.status_code == 200

    denied = client.get(
        f"/api/expansion/sessions/{first.json()['id']}",
        headers=second_headers,
    )
    assert denied.status_code == 404

    first_history = client.get("/api/expansion/sessions", headers=first_headers)
    second_history = client.get("/api/expansion/sessions", headers=second_headers)
    assert all(item["tenant_id"] == first_tenant for item in first_history.json())
    assert all(item["tenant_id"] == second_tenant for item in second_history.json())


def test_expansion_request_reaches_real_proposal_context(client):
    headers, tenant_id = provision_admin(client, "phase56-planner")
    with SessionLocal() as db:
        role = ProfessionalRole(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            name="Quality Inspector",
            description="Inspect packaged and stitched goods.",
            responsibilities="Quality inspection",
            scope="tenant",
            evaluator_type="general",
            is_active=True,
        )
        db.add(role)
        db.commit()
        role_id = role.id

    created = client.post(
        "/api/expansion/sessions",
        headers=headers,
        json={
            "expansion_objective": "Add stitching inspection",
            "requested_change": "Quality Inspector adds Stitching Inspection.",
            "affected_areas": ["Stitching"],
            "supporting_documents": [],
        },
    )
    assert created.status_code == 200
    expansion_id = created.json()["id"]
    onboarding_id = created.json()["onboarding_session_id"]

    with SessionLocal() as db:
        session = db.query(OnboardingSession).filter_by(id=onboarding_id).first()
        context = build_proposal_context(db, session)
        assert context["expansion_request"]["expansion_id"] == expansion_id
        assert context["expansion_request"]["objective"] == "Add stitching inspection"
        assert context["existing_tenant_roles"] == [
            {
                "role_id": role_id,
                "name": "Quality Inspector",
                "description": "Inspect packaged and stitched goods.",
            }
        ]
        assert context["existing_configuration_inventory"]["professional_roles"][0]["id"] == role_id


def test_partial_expansion_binding_requires_existing_proposal(client):
    headers, _tenant_id = provision_admin(client, "phase56-binding")
    created = client.post(
        "/api/expansion/sessions",
        headers=headers,
        json={
            "expansion_objective": "Add support",
            "requested_change": "Add support task",
            "affected_areas": ["Support"],
            "supporting_documents": [],
        },
    )
    expansion_id = created.json()["id"]
    bound = client.post(
        f"/api/expansion/sessions/{expansion_id}/proposal/not-a-real-proposal/bind",
        headers=headers,
    )
    assert bound.status_code == 404
