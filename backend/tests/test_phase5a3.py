import os
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase5a3-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase5a3-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import (
    Membership,
    OrganizationalRelationship,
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
        email = f"phase5a3-{uuid.uuid4().hex[:8]}@example.com"
        user = User(
            email=email,
            username=f"phase5a3-{uuid.uuid4().hex[:8]}",
            password_hash=hash_password("Phase5A3Admin!2026"),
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
    login = client.post("/api/auth/login", json={"email": email, "password": "Phase5A3Admin!2026"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}", "X-Tenant-ID": str(tenant_id)}
    return headers, tenant_id


def test_deterministic_relationships_repeat_stably_without_provider(client, monkeypatch):
    headers, tenant_id = provision_admin(client, "Accounting Marketing")
    session_id = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    ).json()["id"]
    with SessionLocal() as db:
        role = ProfessionalRole(
            id=f"role-accounting-{tenant_id}",
            tenant_id=tenant_id,
            name="Accountant",
            scope="tenant",
            evaluator_type="general",
            is_active=True,
        )
        db.add(role)
        db.flush()
        membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
        membership.subroles = ["Accountant"]
        task = TaskDefinition(id=f"task-budget-{tenant_id}", tenant_id=tenant_id, key="budget", scope="tenant")
        db.add(task)
        db.flush()
        version = TaskDefinitionVersion(
            task_definition_id=task.id,
            version=1,
            name="Prepare campaign budget",
            expected_deliverables_json=["completed budget"],
            prerequisites_json=[],
            is_published=True,
            is_current=True,
        )
        db.add(version)
        db.commit()

    class GuardedProvider:
        def infer_organizational_relationships(self, payload):
            raise AssertionError("deterministic relationships must not invoke AI")

    monkeypatch.setattr("app.organizational_relationships.settings.GROQ_API_KEY", "mock-key")
    monkeypatch.setattr("app.organizational_relationships.create_provider", lambda: GuardedProvider())

    first = client.post(
        "/api/organizational/relationships/analyze",
        headers=headers,
        params={"session_id": session_id},
    )
    assert first.status_code == 200
    assert first.json()["provider"]["call_count"] == 0
    first_ids = [item["id"] for item in first.json()["relationships"]]
    assert "task_produces_deliverable" in [item["relationship_type"] for item in first.json()["relationships"]]

    second = client.post(
        "/api/organizational/relationships/analyze",
        headers=headers,
        params={"session_id": session_id},
    )
    assert second.status_code == 200
    assert second.json()["relationships"]
    assert [item["id"] for item in second.json()["relationships"]] == first_ids
    assert second.json()["instrumentation"]["reused_relationship_count"] >= 1
    with SessionLocal() as db:
        current = db.query(OrganizationalRelationship).filter(
            OrganizationalRelationship.tenant_id == tenant_id,
            OrganizationalRelationship.currentness == "current",
        ).all()
        identities = {
            (
                item.source_entity_id,
                item.target_entity_id,
                item.relationship_type,
                item.direction,
            )
            for item in current
        }
        assert len(current) == len(identities)
        assert all(item.activation_state == "candidate" for item in current)
        assert all(item.operational_authority == "contextual_understanding_only" for item in current)


def test_sequence_chronology_is_not_dependency_and_history_is_historical(client):
    headers, tenant_id = provision_admin(client, "Sequence Tenant")
    with SessionLocal() as db:
        membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
        db.add(Submission(
            tenant_id=tenant_id,
            user_id=membership.user_id,
            title="Sequential reports",
            work_type="text",
            status="completed",
            content_text="Completed an unrelated report after a planning report.",
        ))
        db.commit()
    analyzed = client.post("/api/organizational/relationships/analyze", headers=headers)
    assert analyzed.status_code == 200
    types = [item["relationship_type"] for item in analyzed.json()["relationships"]]
    assert "candidate_blocking_dependency" not in types


def test_relationship_authorization_tenant_isolation_and_review(client):
    admin_headers, tenant_id = provision_admin(client, "Company A")
    other_headers, other_tenant_id = provision_admin(client, "Company B")
    session_id = client.post(
        "/api/onboarding/sessions",
        headers=admin_headers,
        json={"scope": "initial_company"},
    ).json()["id"]
    analyzed = client.post(
        "/api/organizational/relationships/analyze",
        headers=admin_headers,
        params={"session_id": session_id},
    )
    assert analyzed.status_code == 200

    foreign = client.get(
        "/api/organizational/relationships",
        headers=other_headers,
    )
    assert foreign.status_code == 200
    assert all(item["tenant_id"] == other_tenant_id for item in foreign.json())

    employee = client.post("/api/auth/login", json={
        "email": f"missing-{uuid.uuid4().hex}@example.com",
        "password": "Nope",
    })
    assert employee.status_code == 401

    with SessionLocal() as db:
        relationship = OrganizationalRelationship(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            session_id=session_id,
            source_entity_id="task-a",
            source_entity_type="task",
            target_entity_id="task-b",
            target_entity_type="task",
            relationship_type="candidate_work_sequence",
            direction="outbound",
            supporting_observation_ids=[],
            contradictory_observation_ids=[],
            source_fingerprint="a" * 64,
            evidence_versions_json={},
            origin="structured_record",
            verification_state="ambiguous",
            currentness="current",
            applicability="tenant",
            materiality="contextual",
            rationale="Synthetic sequence evidence.",
            activation_state="candidate",
            operational_authority="contextual_understanding_only",
        )
        db.add(relationship)
        db.commit()
        relationship_id = relationship.id

    reviewed = client.post(
        f"/api/organizational/relationships/{relationship_id}/review",
        headers=admin_headers,
        params={"decision": "reject", "rationale": "Sequencing is insufficient."},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["activation_state"] == "rejected"
    assert reviewed.json()["operational_authority"] == "contextual_understanding_only"

    foreign_detail = client.get(
        f"/api/organizational/relationships/{relationship_id}",
        headers=other_headers,
    )
    assert foreign_detail.status_code == 404
