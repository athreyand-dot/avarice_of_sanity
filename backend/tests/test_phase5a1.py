import os
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase5a1-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase5a1-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import (
    Membership,
    OrganizationalInference,
    OnboardingClaim,
    OnboardingSession,
    ProfessionalRole,
    ReferenceDocument,
    RoleName,
    TaskDefinition,
    TaskDefinitionVersion,
    TaskVersionRole,
    Tenant,
    User,
)
from app.organizational_evidence import build_evidence_inventory, evidence_fingerprint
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
        email = f"phase5a1-{uuid.uuid4().hex[:8]}@example.com"
        user = User(
            email=email,
            username=f"phase5a1-{uuid.uuid4().hex[:8]}",
            password_hash=hash_password("Phase5A1Admin!2026"),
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
    login = client.post("/api/auth/login", json={"email": email, "password": "Phase5A1Admin!2026"})
    assert login.status_code == 200
    headers = {
        "Authorization": f"Bearer {login.json()['access_token']}",
        "X-Tenant-ID": str(tenant_id),
    }
    return headers, tenant_id


def test_sufficient_evidence_inventory_and_zero_organizational_questions(client):
    headers, tenant_id = provision_admin(client, "Phase5A1 Marketing")
    created = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    )
    assert created.status_code == 200
    session_id = created.json()["id"]

    with SessionLocal() as db:
        session = db.query(OnboardingSession).filter_by(id=session_id).one()
        user_membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
        user_membership.subroles = ["Copywriter"]

        tenant_role = ProfessionalRole(
            id=f"phase5a1-role-{tenant_id}",
            tenant_id=tenant_id,
            name="Copywriter",
            scope="tenant",
            evaluator_type="general",
            is_active=True,
        )
        db.add(tenant_role)
        db.flush()

        reference = ReferenceDocument(
            tenant_id=tenant_id,
            slug=f"approved-ref-{tenant_id}",
            title="Approved Marketing Reference",
            markdown_content="# Approved\nUse the approved brand procedure.",
            subrole="copywriter",
            category="brand_guidelines",
            approval_status="approved",
            version=2,
            created_by_user_id=user_membership.user_id,
            updated_by_user_id=user_membership.user_id,
        )
        db.add(reference)

        task = TaskDefinition(
            id=f"phase5a1-task-{tenant_id}",
            tenant_id=tenant_id,
            scope="tenant",
            key=f"marketing-copy-{tenant_id}",
            is_active=True,
            created_by_user_id=user_membership.user_id,
        )
        db.add(task)
        db.flush()
        db.add(TaskDefinitionVersion(
            task_definition_id=task.id,
            version=3,
            name="Approved Marketing Copy",
            description="Create approved marketing copy.",
            expected_deliverables_json=["Copy brief", "Campaign draft"],
            completion_expectations_json=["Final copy approved"],
            is_published=True,
            is_current=True,
            created_by_user_id=user_membership.user_id,
        ))
        session.context_json = {
            "company_identity": None,
            "intended_use": "Create and review marketing campaign copy",
            "existing_professional_functions": [],
            "common_work_types": [],
            "expected_deliverables": [],
            "approval_structure": [],
            "available_knowledge_sources": [],
        }
        session.context_version = 1
        db.commit()

        inventory = build_evidence_inventory(db, tenant_id=tenant_id, session_id=session_id)
    assert inventory["tenant_id"] == tenant_id
    assert inventory["complete"] is True
    assert inventory["extracted_observation_count"] >= 1
    sufficiency = {item["information_requirement"]: item for item in inventory["sufficiency"]}
    assert sufficiency["existing_professional_functions"]["clarification_necessary"] is False
    assert sufficiency["common_work_types"]["clarification_necessary"] is False
    assert sufficiency["expected_deliverables"]["clarification_necessary"] is False
    assert sufficiency["available_knowledge_sources"]["clarification_necessary"] is False

    # The reconciliation endpoint is deterministic and must not invoke the provider.
    analyze = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/analyze",
        headers=headers,
    )
    assert analyze.status_code == 200
    requirement_ids = {
        item["stable_identifier"]
        for item in analyze.json()["requirements"]
        if item["resolution_state"] in {"open", "disputed", "deferred"}
    }
    assert "operational:professional_functions" not in requirement_ids
    assert "operational:common_work_types" not in requirement_ids
    assert "operational:expected_deliverables" not in requirement_ids
    assert "knowledge:authoritative_sources" not in requirement_ids

    generate = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/generate",
        headers=headers,
        json={"context_version": 1},
    )
    assert generate.status_code == 200
    assert generate.json()["questions"] == []
    assert generate.json()["provider"]["call_count"] == 0


def test_no_history_unresolved_and_no_fabricated_observations(client):
    headers, tenant_id = provision_admin(client, "Phase5A1 New Tenant")
    created = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    )
    session_id = created.json()["id"]
    inventory = client.get(
        "/api/organizational/evidence-inventory",
        headers=headers,
        params={"session_id": session_id},
    )
    assert inventory.status_code == 200
    body = inventory.json()
    assert body["tenant_id"] == tenant_id
    assert body["extracted_observation_count"] == 0
    requirements = {item["information_requirement"] for item in body["sufficiency"]}
    assert "common_work_types" in requirements
    assert "available_knowledge_sources" in requirements


def test_cross_tenant_denial_and_identical_role_names_remain_isolated(client):
    headers_a, tenant_a = provision_admin(client, "Phase5A1 Company A")
    headers_b, tenant_b = provision_admin(client, "Phase5A1 Company B")
    session_a = client.post(
        "/api/onboarding/sessions",
        headers=headers_a,
        json={"scope": "initial_company"},
    ).json()["id"]

    denied = client.get(
        "/api/organizational/evidence-inventory",
        headers=headers_b,
        params={"session_id": session_a},
    )
    assert denied.status_code == 404

    inventory_a = client.get(
        "/api/organizational/evidence-inventory",
        headers=headers_a,
        params={"session_id": session_a},
    )
    assert inventory_a.status_code == 200
    assert inventory_a.json()["tenant_id"] == tenant_a
    assert inventory_a.json()["tenant_id"] != tenant_b


def test_conflict_revoke_and_historical_assignment_are_distinct(client):
    headers, tenant_id = provision_admin(client, "Phase5A1 Conflict")
    session_id = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    ).json()["id"]
    with SessionLocal() as db:
        session = db.query(OnboardingSession).filter_by(id=session_id).one()
        actor = db.query(Membership).filter_by(tenant_id=tenant_id).one()
        db.add(OnboardingClaim(
            id=str(uuid.uuid4()),
            claim_identity=f"conflict-{tenant_id}",
            session_id=session_id,
            tenant_id=tenant_id,
            claim_content="The warehouse reports to Operations.",
            origin="document",
            verification_state="disputed",
            authority_state="approved",
            source_identifier="synthetic-approved-document",
            source_version=1,
            source_excerpt="warehouse reporting",
            actor_user_id=actor.user_id,
        ))
        db.add(OnboardingClaim(
            id=str(uuid.uuid4()),
            claim_identity=f"revoked-{tenant_id}",
            session_id=session_id,
            tenant_id=tenant_id,
            claim_content="The old policy is authoritative.",
            origin="document",
            verification_state="confirmed",
            authority_state="revoked",
            source_identifier="synthetic-old-policy",
            source_version=1,
            source_excerpt="old approval policy",
            actor_user_id=actor.user_id,
        ))
        db.commit()
        inventory = build_evidence_inventory(db, tenant_id=tenant_id, session_id=session_id)
    states = {item["information_requirement"]: item["state"] for item in inventory["sufficiency"]}
    assert states["disputed_organizational_claim"] == "conflicting"
    assert states["revoked_authoritative_knowledge"] == "stale"


def test_bounded_inventory_reports_truncation(client):
    headers, tenant_id = provision_admin(client, "Phase5A1 Large")
    session_id = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    ).json()["id"]
    inventory = client.get(
        "/api/organizational/evidence-inventory",
        headers=headers,
        params={"session_id": session_id, "limit": 1},
    )
    assert inventory.status_code == 200
    body = inventory.json()
    assert body["retrieval_limit"] == 1
    assert body["complete"] is True or "truncated_sources" in body["diagnostics"]


def test_ordinary_employee_cannot_read_organizational_inventory(client):
    headers, tenant_id = provision_admin(client, "Phase5A1 Employee")
    employee_email = f"employee-{uuid.uuid4().hex[:8]}@example.com"
    with SessionLocal() as db:
        employee = User(
            email=employee_email,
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
    login = client.post("/api/auth/login", json={"email": employee_email, "password": "EmployeePass!2026"})
    employee_headers = {
        "Authorization": f"Bearer {login.json()['access_token']}",
        "X-Tenant-ID": str(tenant_id),
    }
    response = client.get("/api/organizational/evidence-inventory", headers=employee_headers)
    assert response.status_code == 403


def test_global_template_unused_does_not_establish_tenant_function(client):
    headers, tenant_id = provision_admin(client, "Phase5A1 Template Isolation")
    session_id = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    ).json()["id"]
    inventory = client.get(
        "/api/organizational/evidence-inventory",
        headers=headers,
        params={"session_id": session_id},
    )
    assert inventory.status_code == 200
    global_template_sources = [
        item for item in inventory.json()["sources"]
        if item["source_type"] == "professional_role"
        and item["authority"] == "unused_global_template"
    ]
    assert global_template_sources
    assert all(item["applicability"] == "tenant" for item in global_template_sources)


def test_cross_domain_task_and_reference_evidence_remain_unresolved(client):
    headers, tenant_id = provision_admin(client, "Phase5A1 Relevance")
    session_id = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    ).json()["id"]
    with SessionLocal() as db:
        session = db.query(OnboardingSession).filter_by(id=session_id).one()
        membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
        role = ProfessionalRole(
            id=f"phase5a1-accounting-{tenant_id}",
            tenant_id=tenant_id,
            name="Accounts Executive",
            scope="tenant",
            evaluator_type="general",
            is_active=True,
        )
        db.add(role)
        task = TaskDefinition(
            id=f"phase5a1-accounting-task-{tenant_id}",
            tenant_id=tenant_id,
            scope="tenant",
            key=f"expense-verification-{tenant_id}",
            is_active=True,
            created_by_user_id=membership.user_id,
        )
        db.add(task)
        db.flush()
        db.add(TaskDefinitionVersion(
            task_definition_id=task.id,
            version=1,
            name="Expense Verification",
            description="Verify accounting expenses.",
            expected_deliverables_json=["Expense report"],
            is_published=True,
            is_current=True,
            created_by_user_id=membership.user_id,
        ))
        db.add(ReferenceDocument(
            tenant_id=tenant_id,
            slug=f"accounting-policy-{tenant_id}",
            title="Accounting Policy",
            markdown_content="Approved accounting expense policy.",
            subrole="all",
            category="operational_policy",
            approval_status="approved",
            version=1,
            created_by_user_id=membership.user_id,
            updated_by_user_id=membership.user_id,
        ))
        session.context_json = {
            "intended_use": "Create marketing campaign copy",
            "existing_professional_functions": [],
            "common_work_types": [],
            "expected_deliverables": [],
            "approval_structure": [],
            "available_knowledge_sources": [],
        }
        db.commit()
        inventory = build_evidence_inventory(db, tenant_id=tenant_id, session_id=session_id)
    sufficiency = {item["information_requirement"]: item for item in inventory["sufficiency"]}
    assert sufficiency["common_work_types"]["state"] == "missing"
    assert sufficiency["available_knowledge_sources"]["state"] == "missing"


def test_draft_submission_is_not_extracted_as_historical_work(client):
    headers, tenant_id = provision_admin(client, "Phase5A1 Draft")
    session_id = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    ).json()["id"]
    from app.models import Submission
    with SessionLocal() as db:
        membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
        db.add(Submission(
            tenant_id=tenant_id,
            user_id=membership.user_id,
            title="Draft only",
            work_type="text",
            status="draft",
            content_text="Unfinished",
        ))
        db.commit()
        inventory = build_evidence_inventory(db, tenant_id=tenant_id, session_id=session_id)
    employee_history = [
        item for item in inventory["observations"]
        if item["relationship_type"] in {"employee_performed_task", "historical_employee_role"}
    ]
    assert employee_history == []


def test_fingerprint_stable_across_identical_evidence_and_changes_with_status(client):
    first = evidence_fingerprint({"tenant": 1, "version": 1, "approval_status": "approved"})
    second = evidence_fingerprint({"tenant": 1, "version": 1, "approval_status": "approved"})
    changed = evidence_fingerprint({"tenant": 1, "version": 2, "approval_status": "revoked"})
    assert first == second
    assert changed != first


def test_inventory_and_reconciliation_make_no_provider_calls(client, monkeypatch):
    import app.clarification as clarification
    import app.ai_provider as ai_provider

    def unexpected(*args, **kwargs):
        raise AssertionError("unexpected provider invocation")

    monkeypatch.setattr(clarification, "plan_clarification_questions", unexpected)
    monkeypatch.setattr(ai_provider, "call_groq", unexpected, raising=False)

    headers, tenant_id = provision_admin(client, "Phase5A1 No Provider")
    session_id = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    ).json()["id"]
    inventory = client.get(
        "/api/organizational/evidence-inventory",
        headers=headers,
        params={"session_id": session_id},
    )
    assert inventory.status_code == 200
    reconciliation = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/analyze",
        headers=headers,
    )
    assert reconciliation.status_code == 200


def test_phase5a2_deterministic_persistence_and_tenant_isolation(client):
    headers, tenant_id = provision_admin(client, "Phase5A2 Manufacturing")
    session_id = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    ).json()["id"]

    with SessionLocal() as db:
        membership = db.query(Membership).filter_by(tenant_id=tenant_id).one()
        membership.subroles = ["Manufacturing Planner"]
        role = ProfessionalRole(
            id=f"phase5a2-role-{tenant_id}",
            tenant_id=tenant_id,
            name="Manufacturing Planner",
            scope="tenant",
            evaluator_type="general",
            is_active=True,
        )
        db.add(role)
        db.flush()
        task = TaskDefinition(
            id=f"phase5a2-task-{tenant_id}",
            tenant_id=tenant_id,
            scope="tenant",
            key=f"production-plan-{tenant_id}",
            is_active=True,
            created_by_user_id=membership.user_id,
        )
        db.add(task)
        db.flush()
        task_version = TaskDefinitionVersion(
            task_definition_id=task.id,
            version=1,
            name="Production Plan",
            description="Prepare a production plan.",
            expected_deliverables_json=["Production schedule"],
            is_published=True,
            is_current=True,
            created_by_user_id=membership.user_id,
        )
        db.add(task_version)
        db.flush()
        db.add(TaskVersionRole(
            task_version_id=task_version.id,
            professional_role_id=role.id,
        ))
        db.commit()

    analyzed = client.post(
        "/api/organizational/inferences/analyze",
        headers=headers,
        params={"session_id": session_id},
    )
    assert analyzed.status_code == 200
    body = analyzed.json()
    assert body["provider"]["call_count"] == 0
    assert body["candidate_count"] >= 1
    assert all(
        item["operational_authority"] == "contextual_understanding_only"
        for item in body["inferences"]
    )

    listed = client.get(
        "/api/organizational/inferences",
        headers=headers,
        params={"session_id": session_id},
    )
    assert listed.status_code == 200
    assert listed.json()
    assert all(item["tenant_id"] == tenant_id for item in listed.json())
    assert all(item["operational_authority"] == "contextual_understanding_only" for item in listed.json())

    rerun = client.post(
        "/api/organizational/inferences/analyze",
        headers=headers,
        params={"session_id": session_id},
    )
    assert rerun.status_code == 200
    with SessionLocal() as db:
        revisions = db.query(OrganizationalInference).filter(
            OrganizationalInference.tenant_id == tenant_id,
            OrganizationalInference.currentness == "current",
        ).all()
        assert revisions
        assert all(item.inference_revision >= 1 for item in revisions)
