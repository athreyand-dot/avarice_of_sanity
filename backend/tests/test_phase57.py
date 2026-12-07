import os
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase57-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase57-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, SessionLocal, engine
from app.evidence_validation import is_support_sensitive
from app.main import app
from app.models import Membership, OnboardingSession, RoleName, Tenant, User
from app.proposal_generation import build_proposal_context
from app.security import hash_password


@pytest.fixture
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


def provision_admin(client: TestClient, name: str):
    with SessionLocal() as db:
        tenant = Tenant(name=name, slug=f"{name.lower().replace(' ', '-')}-{uuid.uuid4().hex[:8]}")
        db.add(tenant)
        db.flush()
        email = f"phase57-{uuid.uuid4().hex[:8]}@example.com"
        user = User(
            email=email,
            username=f"phase57-{uuid.uuid4().hex[:8]}",
            password_hash=hash_password("Phase57Admin!2026"),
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
    login = client.post("/api/auth/login", json={"email": email, "password": "Phase57Admin!2026"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}", "X-Tenant-ID": str(tenant_id)}, tenant_id


@pytest.mark.parametrize(
    ("industry", "function_name", "task_name"),
    [
        ("marketing agency", "Advertising Copywriter", "Advertisement Copy Review"),
        ("garment manufacturing", "Quality Inspector", "Packaging Inspection"),
        ("software development", "QA Engineer", "Bug Investigation"),
        ("professional accounting", "Accounts Executive", "Expense Verification"),
        ("facilities operations", "Facilities Coordinator", "Vendor Access Review"),
    ],
)
def test_phase57_cross_industry_and_holdout_context_is_generic(
    client, industry, function_name, task_name
):
    headers, tenant_id = provision_admin(client, f"Phase57 {industry}")
    created = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    )
    assert created.status_code == 200
    session_id = created.json()["id"]
    context = {
        "company_identity": f"Synthetic {industry}",
        "business_description": f"A synthetic organization in {industry}.",
        "intended_use": f"Use Kalai for {task_name}.",
        "industry": industry,
        "existing_professional_functions": [function_name],
        "common_work_types": [task_name],
    }
    saved = client.put(
        f"/api/onboarding/sessions/{session_id}/context",
        headers=headers,
        json={"change_summary": "Phase 5.7 synthetic baseline", "context": context},
    )
    assert saved.status_code == 200

    with SessionLocal() as db:
        session = db.query(OnboardingSession).filter_by(id=session_id).first()
        actual = build_proposal_context(db, session)
    assert actual["tenant_id"] == tenant_id
    assert actual["organization"]["intended_use"] == f"Use Kalai for {task_name}."
    assert actual["organization"]["existing_professional_functions"] == [function_name]


def test_phase57_same_industry_differentiation_uses_intended_use(client):
    marketing_headers, marketing_tenant = provision_admin(client, "Phase57 Apparel Marketing")
    quality_headers, quality_tenant = provision_admin(client, "Phase57 Apparel Quality")

    cases = [
        (marketing_headers, marketing_tenant, "Produce apparel marketing copy and brand content"),
        (quality_headers, quality_tenant, "Inspect apparel packaging and stitching quality"),
    ]
    uses = {}
    for headers, tenant_id, intended_use in cases:
        created = client.post(
            "/api/onboarding/sessions",
            headers=headers,
            json={"scope": "initial_company"},
        )
        session_id = created.json()["id"]
        saved = client.put(
            f"/api/onboarding/sessions/{session_id}/context",
            headers=headers,
            json={
                "change_summary": "Different intended use",
                "context": {
                    "company_identity": f"Apparel tenant {tenant_id}",
                    "business_description": "A synthetic apparel company.",
                    "industry": "Apparel",
                    "intended_use": intended_use,
                },
            },
        )
        assert saved.status_code == 200
        with SessionLocal() as db:
            session = db.query(OnboardingSession).filter_by(id=session_id).first()
            uses[tenant_id] = build_proposal_context(db, session)["organization"]["intended_use"]

    assert uses[marketing_tenant] != uses[quality_tenant]
    assert "marketing" in uses[marketing_tenant].lower()
    assert "inspect" in uses[quality_tenant].lower()


@pytest.mark.parametrize(
    "requirement",
    [
        "Follow the ordinary company procedure",
        "Obtain approval from the operations manager",
        "Preserve the approved brand guideline",
        "Complete the required vendor documentation",
        "Apply the numerical threshold from the approved policy",
        "Follow the organizational policy",
        "Meet the technical specification",
    ],
)
def test_mandatory_requirements_never_bypass_grounding_by_wording(requirement):
    assert is_support_sensitive(requirement, mandatory=True)


@pytest.mark.parametrize(
    "requirement",
    [
        "Use an approved technical tolerance",
        "Write an advertisement with the approved brand voice",
        "Verify reproduction steps and acceptance criteria",
        "Use the approved expense approval responsibility",
        "Apply the authorized vendor access policy",
    ],
)
def test_support_sensitive_requirements_remain_detected(requirement):
    assert is_support_sensitive(requirement)


def test_phase57_negative_tenant_isolation_is_reusable(client):
    first_headers, first_tenant = provision_admin(client, "Phase57 Tenant One")
    second_headers, second_tenant = provision_admin(client, "Phase57 Tenant Two")
    first = client.post(
        "/api/onboarding/sessions",
        headers=first_headers,
        json={"scope": "initial_company"},
    )
    session_id = first.json()["id"]
    denied = client.get(
        f"/api/onboarding/sessions/{session_id}",
        headers=second_headers,
    )
    assert denied.status_code == 404
    assert first_tenant != second_tenant
