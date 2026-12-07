import os
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase5a6-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase5a6-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import (
    DepartmentHandoff,
    HandoffNotification,
    Membership,
    OrganizationalRelationship,
    RoleName,
    Tenant,
    User,
)
from app.security import hash_password


PASSWORD = "Phase5A6-Disposable-Test!"


def _company(name, member_roles):
    with SessionLocal() as db:
        tenant = Tenant(name=name, slug=f"{name.lower().replace(' ', '-')}-{uuid.uuid4().hex[:8]}")
        db.add(tenant)
        db.flush()
        users = {}
        for key, role in member_roles.items():
            suffix = uuid.uuid4().hex[:10]
            user = User(
                email=f"phase5a6-{suffix}@example.com",
                username=f"phase5a6-{suffix}",
                password_hash=hash_password(PASSWORD),
                tenant_id=tenant.id,
            )
            db.add(user)
            db.flush()
            db.add(Membership(
                user_id=user.id,
                tenant_id=tenant.id,
                role=role,
                subroles=["copywriter"],
            ))
            users[key] = (user.id, user.email)
        db.commit()
        return tenant.id, users


def _login(client, email, tenant_id):
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {
        "Authorization": f"Bearer {response.json()['access_token']}",
        "X-Tenant-ID": str(tenant_id),
    }


def _department(client, headers, name):
    response = client.post(
        "/api/organizational/departments",
        headers=headers,
        json={"name": name},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _member(client, headers, department_id, user_id):
    response = client.post(
        f"/api/organizational/departments/{department_id}/members",
        headers=headers,
        json={"user_id": user_id},
    )
    assert response.status_code == 200, response.text


def _reference(client, headers, slug, title, department_id, content):
    response = client.post(
        "/api/references",
        headers=headers,
        json={
            "slug": slug,
            "title": title,
            "markdown_content": content,
            "subrole": "copywriter",
            "category": "brand_guidelines",
            "approval_status": "approved",
            "department_id": department_id,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _grant(client, headers, reference_id, department_id, operations=None):
    response = client.post(
        f"/api/references/{reference_id}/department-grants",
        headers=headers,
        json={
            "department_id": department_id,
            "operations": operations or ["read", "retrieve", "evaluate"],
            "allowed_roles": ["copywriter"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_department_handoffs_are_duplicate_safe_cross_tenant_and_current_authorization_safe():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    with TestClient(app) as client:
        tenant_a, users_a = _company(
            "Handoff Company A",
            {"admin": RoleName.ADMIN.value, "marketing": RoleName.USER.value,
             "unauthorized": RoleName.USER.value, "multi": RoleName.USER.value},
        )
        tenant_b, users_b = _company(
            "Handoff Company B",
            {"admin": RoleName.ADMIN.value, "marketing": RoleName.USER.value},
        )
        admin_a = _login(client, users_a["admin"][1], tenant_a)
        marketing_a = _login(client, users_a["marketing"][1], tenant_a)
        unauthorized_a = _login(client, users_a["unauthorized"][1], tenant_a)
        multi_a = _login(client, users_a["multi"][1], tenant_a)
        admin_b = _login(client, users_b["admin"][1], tenant_b)

        accounting = _department(client, admin_a, "Accounting")
        marketing = _department(client, admin_a, "Marketing")
        manufacturing = _department(client, admin_a, "Manufacturing")
        _department(client, admin_b, "Marketing")
        _member(client, admin_a, marketing, users_a["marketing"][0])
        _member(client, admin_a, marketing, users_a["multi"][0])
        _member(client, admin_a, accounting, users_a["multi"][0])

        budget = _reference(
            client, admin_a, "approved-budget",
            "Approved campaign budget", accounting,
            "The approved campaign budget is shared only through the marketing grant.",
        )
        grant_id = _grant(client, admin_a, budget, marketing)

        payload = {
            "reference_id": budget,
            "event_type": "approved_budget_update",
            "affected_operations": ["read", "retrieve"],
            "origin_event_id": "budget-event-" + uuid.uuid4().hex,
            "verification_state": "supported",
            "currentness": "current",
        }
        first = client.post("/api/organizational/handoffs", headers=admin_a, json=payload)
        second = client.post("/api/organizational/handoffs", headers=admin_a, json=payload)
        assert first.status_code == 201, first.text
        assert second.status_code == 201, second.text

        with SessionLocal() as db:
            handoffs = db.query(DepartmentHandoff).filter(
                DepartmentHandoff.tenant_id == tenant_a,
            ).all()
            notifications = db.query(HandoffNotification).filter(
                HandoffNotification.tenant_id == tenant_a,
            ).all()
            assert len(handoffs) == 1
            assert len(notifications) == 2
            assert len({item.recipient_user_id for item in notifications}) == 2

        marketing_notifications = client.get(
            "/api/organizational/notifications", headers=marketing_a,
        )
        assert marketing_notifications.status_code == 200
        assert len(marketing_notifications.json()) == 1
        unauthorized_notifications = client.get(
            "/api/organizational/notifications", headers=unauthorized_a,
        )
        assert unauthorized_notifications.status_code == 200
        assert unauthorized_notifications.json() == []

        marketing_b = _login(client, users_b["marketing"][1], tenant_b)
        company_b_notifications = client.get(
            "/api/organizational/notifications", headers=marketing_b,
        )
        assert company_b_notifications.status_code == 200
        assert company_b_notifications.json() == []

        revoke = client.delete(
            f"/api/references/{budget}/department-grants/{grant_id}",
            headers=admin_a,
        )
        assert revoke.status_code == 200, revoke.text
        revoked = client.get(
            "/api/organizational/notifications", headers=marketing_a,
        )
        assert revoked.status_code == 200
        assert revoked.json() == []

        # Revoke membership: another recipient loses notification access immediately.
        response = client.delete(
            f"/api/organizational/departments/{marketing}/members/{users_a['multi'][0]}",
            headers=admin_a,
        )
        assert response.status_code == 200, response.text
        assert client.get(
            "/api/organizational/notifications", headers=multi_a,
        ).json() == []


def test_inferred_and_unverified_changes_do_not_activate_handoffs():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    with TestClient(app) as client:
        tenant_id, users = _company(
            "Handoff Evidence Company",
            {"admin": RoleName.ADMIN.value},
        )
        admin = _login(client, users["admin"][1], tenant_id)
        source = _department(client, admin, "Source Function")
        destination = _department(client, admin, "Destination Function")

        reference_id = _reference(
            client, admin, "inferred-private",
            "No explicit sharing grant", source,
            "This content must not generate a handoff.",
        )
        with SessionLocal() as db:
            db.add(OrganizationalRelationship(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                source_entity_id=str(source),
                source_entity_type="department",
                target_entity_id=str(destination),
                target_entity_type="department",
                relationship_type="candidate_work_dependency",
                direction="outbound",
                source_fingerprint="synthetic",
                origin="ai_derived_inference",
                verification_state="ambiguous",
                currentness="current",
                activation_state="candidate",
                operational_authority="contextual_understanding_only",
            ))
            db.commit()

        stale = client.post(
            "/api/organizational/handoffs",
            headers=admin,
            json={
                "reference_id": reference_id,
                "event_type": "candidate_change",
                "verification_state": "ambiguous",
                "currentness": "current",
            },
        )
        assert stale.status_code == 201
        assert stale.json() == []
        with SessionLocal() as db:
            assert db.query(DepartmentHandoff).filter(
                DepartmentHandoff.tenant_id == tenant_id,
            ).count() == 0


def test_missing_information_clarifies_but_stale_and_conflicting_evidence_do_not():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    with TestClient(app) as client:
        tenant_id, users = _company(
            "Handoff Clarification Company",
            {"admin": RoleName.ADMIN.value, "employee": RoleName.USER.value},
        )
        admin = _login(client, users["admin"][1], tenant_id)
        source = _department(client, admin, "Source")
        destination = _department(client, admin, "Destination")
        _member(client, admin, destination, users["employee"][0])
        reference_id = _reference(
            client, admin, "clarification-reference",
            "Approved destination update", source,
            "Approved information awaiting an exact effective date.",
        )
        _grant(client, admin, reference_id, destination)

        clarification = client.post(
            "/api/organizational/handoffs",
            headers=admin,
            json={
                "reference_id": reference_id,
                "event_type": "effective_date_change",
                "missing_information": ["effective_date"],
                "verification_state": "supported",
                "currentness": "current",
            },
        )
        assert clarification.status_code == 201, clarification.text
        assert len(clarification.json()) == 1
        handoff = clarification.json()[0]
        assert handoff["clarification_required"] is True
        assert handoff["status"] == "requires_clarification"
        assert handoff["clarification"]["missing_information"] == ["effective_date"]

        for payload in (
            {
                "reference_id": reference_id,
                "event_type": "stale_change",
                "verification_state": "supported",
                "currentness": "stale",
            },
            {
                "reference_id": reference_id,
                "event_type": "conflicting_change",
                "verification_state": "conflicting",
                "currentness": "current",
            },
        ):
            response = client.post(
                "/api/organizational/handoffs",
                headers=admin,
                json=payload,
            )
            assert response.status_code == 201
            assert response.json() == []
