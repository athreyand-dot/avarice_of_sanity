import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get("KALAI_TEST_DATABASE_URL", f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase51-{_test_id}.db').as_posix()}")
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase51-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Membership, OnboardingClaim, OnboardingContextVersion, OnboardingSession, RoleName, TenantInvitation, User


@pytest.fixture
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def register(client, prefix):
    unique = uuid.uuid4().hex[:12]
    payload = {
        "email": f"{prefix}-{unique}@example.com",
        "username": f"{prefix}-{unique}",
        "password": "StrongPass123!",
    }
    response = client.post("/api/auth/register", json=payload)
    assert response.status_code == 200
    login = client.post(
        "/api/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
    )
    assert login.status_code == 200
    return login.json()["access_token"], login.json()["user"]


def test_approved_company_provisioning_creates_admin_only(client):
    mekanic_token, mekanic = register(client, "mekanic")
    with SessionLocal() as db:
        membership = db.query(Membership).filter(
            Membership.user_id == mekanic["id"],
            Membership.tenant_id == mekanic["tenant_id"],
        ).first()
        membership.role = RoleName.MEKANIC.value
        db.commit()

    payload = {
        "tenant_name": "Secure New Company",
        "tenant_slug": "secure-new-company",
        "founder_username": "secure-founder",
        "founder_email": "founder@example.com",
        "founder_password": "FounderSecurePass123!",
    }
    result = client.post("/api/companies/provision", headers=auth(mekanic_token), json=payload)
    assert result.status_code == 200
    founder = result.json()["user"]
    assert founder["role"] == RoleName.ADMIN.value
    assert founder["tenant_id"] != mekanic["tenant_id"]

    duplicate = client.post("/api/companies/provision", headers=auth(mekanic_token), json=payload)
    assert duplicate.status_code == 409

    with SessionLocal() as db:
        membership = db.query(Membership).filter_by(user_id=founder["id"]).one()
        assert membership.role == RoleName.ADMIN.value
        assert membership.tenant_id == founder["tenant_id"]


def test_invitation_binding_expiry_revoke_and_reuse(client):
    _mekanic_token, mekanic = register(client, "mekanic")
    with SessionLocal() as db:
        membership = db.query(Membership).filter(
            Membership.user_id == mekanic["id"],
            Membership.tenant_id == mekanic["tenant_id"],
        ).first()
        membership.role = RoleName.MEKANIC.value
        db.commit()

    provision = client.post(
        "/api/companies/provision",
        headers=auth(_mekanic_token),
        json={
            "tenant_name": "Invitation Company",
            "tenant_slug": "invitation-company",
            "founder_username": "invitation-founder",
            "founder_email": "invitation-founder@example.com",
            "founder_password": "FounderSecurePass123!",
        },
    )
    assert provision.status_code == 200
    founder_token = provision.json()["access_token"]
    founder = provision.json()["user"]
    tenant_headers = auth(founder_token)
    tenant_headers["X-Tenant-ID"] = str(founder["tenant_id"])

    created = client.post(
        "/api/invitations",
        headers=tenant_headers,
        json={"email": "employee@example.com", "role": "user", "subroles": ["unassigned"], "expires_in_hours": 72},
    )
    assert created.status_code == 200
    token = created.json()["invitation_token"]
    assert len(token) >= 32

    wrong_recipient = client.post(
        "/api/auth/register",
        json={
            "email": "wrong@example.com",
            "username": "wrong-employee",
            "password": "EmployeePass123!",
            "invitation_token": token,
        },
    )
    assert wrong_recipient.status_code == 403

    redeemed = client.post(
        "/api/auth/register",
        json={
            "email": "employee@example.com",
            "username": "employee",
            "password": "EmployeePass123!",
            "invitation_token": token,
        },
    )
    assert redeemed.status_code == 200
    assert redeemed.json()["tenant_id"] == founder["tenant_id"]
    assert redeemed.json()["role"] == RoleName.USER.value

    reused = client.post(
        "/api/auth/register",
        json={
            "email": "employee@example.com",
            "username": "employee-2",
            "password": "EmployeePass123!",
            "invitation_token": token,
        },
    )
    assert reused.status_code == 409

    with SessionLocal() as db:
        invitation = db.query(TenantInvitation).filter_by(email="employee@example.com").one()
        invitation.redeemed_at = None
        invitation.revoked_at = datetime.now(timezone.utc)
        db.commit()

    revoked = client.post(
        "/api/auth/register",
        json={
            "email": "employee@example.com",
            "username": "employee-3",
            "password": "EmployeePass123!",
            "invitation_token": token,
        },
    )
    assert revoked.status_code == 409


def test_onboarding_save_resume_claim_and_cross_tenant_denial(client):
    _mekanic_token, mekanic = register(client, "mekanic")
    with SessionLocal() as db:
        membership = db.query(Membership).filter(
            Membership.user_id == mekanic["id"],
            Membership.tenant_id == mekanic["tenant_id"],
        ).first()
        membership.role = RoleName.MEKANIC.value
        db.commit()

    provision = client.post(
        "/api/companies/provision",
        headers=auth(_mekanic_token),
        json={
            "tenant_name": "Onboarding Company",
            "tenant_slug": "onboarding-company",
            "founder_username": "onboarding-founder",
            "founder_email": "onboarding-founder@example.com",
            "founder_password": "FounderSecurePass123!",
        },
    )
    founder_token = provision.json()["access_token"]
    founder = provision.json()["user"]
    headers = auth(founder_token)
    headers["X-Tenant-ID"] = str(founder["tenant_id"])

    created = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    )
    assert created.status_code == 200
    session_id = created.json()["id"]

    saved = client.put(
        f"/api/onboarding/sessions/{session_id}/context",
        headers=headers,
        json={
            "change_summary": "Captured baseline facts",
            "context": {
                "company_identity": "Onboarding Company",
                "business_description": "Builds test systems.",
                "intended_use": "Review employee work.",
                "industry": None,
                "products_or_services": [],
                "departments": [],
                "team_structure": [],
                "existing_professional_functions": [],
                "common_work_types": ["quality review"],
                "expected_deliverables": ["review report"],
                "approval_structure": [],
                "available_knowledge_sources": [],
                "existing_software_applications": [],
            },
        },
    )
    assert saved.status_code == 200
    assert saved.json()["context_version"] == 2

    resumed = client.get(f"/api/onboarding/sessions/{session_id}", headers=headers)
    assert resumed.status_code == 200
    assert resumed.json()["context"]["intended_use"] == "Review employee work."

    claim = client.post(
        f"/api/onboarding/sessions/{session_id}/claims",
        headers=headers,
        json={
            "claim_identity": "approval-policy",
            "claim_content": "Manager approval is required.",
            "origin": "user",
            "verification_state": "unverified",
            "authority_state": "non_authoritative",
        },
    )
    assert claim.status_code == 200

    superseded = client.post(
        f"/api/onboarding/sessions/{session_id}/claims",
        headers=headers,
        json={
            "claim_identity": "approval-policy",
            "claim_content": "Director approval is required.",
            "origin": "ai",
            "verification_state": "disputed",
            "authority_state": "non_authoritative",
            "supersedes_claim_id": claim.json()["id"],
        },
    )
    assert superseded.status_code == 200

    with SessionLocal() as db:
        assert db.query(OnboardingContextVersion).filter_by(session_id=session_id).count() == 2
        assert db.query(OnboardingClaim).filter_by(session_id=session_id).count() == 2

    employee_token, employee = register(client, "employee")
    denied = client.post(
        "/api/onboarding/sessions",
        headers=auth(employee_token),
        json={"scope": "initial_company"},
    )
    assert denied.status_code == 403
