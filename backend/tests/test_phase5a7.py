import os
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase5a7-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase5a7-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import (
    Department,
    DepartmentHandoff,
    DepartmentMembership,
    DepartmentResourceGrant,
    Membership,
    OrganizationalRelationship,
    ProfessionalRole,
    ReferenceDocument,
    RoleName,
    TaskDefinition,
    TaskDefinitionVersion,
    TaskVersionReference,
    TaskVersionRole,
    Tenant,
    User,
)
from app.security import hash_password


PASSWORD = "Phase5A7-Disposable-Test!"


def _login(client, email: str, tenant_id: int) -> dict[str, str]:
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {
        "Authorization": f"Bearer {response.json()['access_token']}",
        "X-Tenant-ID": str(tenant_id),
    }


def _create_context_fixture():
    with SessionLocal() as db:
        tenant = Tenant(
            name="Phase 5A.7 Context Company",
            slug=f"phase5a7-context-{uuid.uuid4().hex[:8]}",
        )
        db.add(tenant)
        db.flush()
        users = {}
        for key, role in (
            ("admin", RoleName.ADMIN.value),
            ("employee", RoleName.USER.value),
        ):
            suffix = uuid.uuid4().hex[:10]
            user = User(
                email=f"phase5a7-{suffix}@example.com",
                username=f"phase5a7-{suffix}",
                password_hash=hash_password(PASSWORD),
                tenant_id=tenant.id,
            )
            db.add(user)
            db.flush()
            db.add(Membership(
                user_id=user.id,
                tenant_id=tenant.id,
                role=role,
                subroles=[],
            ))
            users[key] = (user.id, user.email)
        db.flush()

        role_id = str(uuid.uuid4())
        db.add(ProfessionalRole(
            id=role_id,
            tenant_id=tenant.id,
            name="Campaign Specialist",
            description="Prepares campaign deliverables.",
            responsibilities="Use current approved campaign context.",
            scope="tenant",
            created_by_user_id=users["admin"][0],
        ))
        employee_membership = db.query(Membership).filter_by(
            tenant_id=tenant.id,
            user_id=users["employee"][0],
        ).one()
        employee_membership.subroles = [role_id]
        admin_membership = db.query(Membership).filter_by(
            tenant_id=tenant.id,
            user_id=users["admin"][0],
        ).one()
        admin_membership.subroles = [role_id]

        accounting = Department(
            tenant_id=tenant.id,
            slug="accounting",
            name="Accounting",
            created_by_user_id=users["admin"][0],
        )
        marketing = Department(
            tenant_id=tenant.id,
            slug="marketing",
            name="Marketing",
            created_by_user_id=users["admin"][0],
        )
        research = Department(
            tenant_id=tenant.id,
            slug="research",
            name="Research",
            created_by_user_id=users["admin"][0],
        )
        db.add_all((accounting, marketing, research))
        db.flush()
        for user_id in (users["employee"][0], users["admin"][0]):
            db.add(DepartmentMembership(
                tenant_id=tenant.id,
                user_id=user_id,
                department_id=marketing.id,
                created_by_user_id=users["admin"][0],
            ))
        db.add(DepartmentMembership(
            tenant_id=tenant.id,
            user_id=users["employee"][0],
            department_id=research.id,
            created_by_user_id=users["admin"][0],
        ))
        db.add(DepartmentMembership(
            tenant_id=tenant.id,
            user_id=users["admin"][0],
            department_id=accounting.id,
            created_by_user_id=users["admin"][0],
        ))

        reference = ReferenceDocument(
            tenant_id=tenant.id,
            department_id=accounting.id,
            slug="campaign-budget",
            title="Approved Campaign Budget",
            markdown_content="Approved budget evidence.",
            subrole=role_id,
            category="brand_guidelines",
            approval_status="approved",
            version=1,
            created_by_user_id=users["admin"][0],
            updated_by_user_id=users["admin"][0],
        )
        unrelated_reference = ReferenceDocument(
            tenant_id=tenant.id,
            department_id=accounting.id,
            slug="unrelated-product",
            title="Unrelated Product Context",
            markdown_content="A separate product update.",
            subrole=role_id,
            category="product_facts",
            approval_status="approved",
            version=1,
            created_by_user_id=users["admin"][0],
            updated_by_user_id=users["admin"][0],
        )
        db.add_all((reference, unrelated_reference))
        db.flush()
        for item in (reference, unrelated_reference):
            db.add(DepartmentResourceGrant(
                tenant_id=tenant.id,
                department_id=marketing.id,
                reference_id=item.id,
                operations_json=["read", "retrieve", "evaluate"],
                allowed_roles_json=[role_id],
                created_by_user_id=users["admin"][0],
            ))

        definition = TaskDefinition(
            id=str(uuid.uuid4()),
            tenant_id=tenant.id,
            key="campaign-communication",
            scope="tenant",
            created_by_user_id=users["admin"][0],
        )
        db.add(definition)
        db.flush()
        version = TaskDefinitionVersion(
            task_definition_id=definition.id,
            version=1,
            name="Prepare campaign communication",
            description="Prepare the assigned campaign communication.",
            prerequisites_json=[{
                "kind": "reference_available",
                "reference_id": reference.id,
                "reason": "Use the approved campaign budget.",
            }],
            expected_deliverables_json=["campaign communication"],
            completion_expectations_json=["Use approved current information."],
            is_published=True,
            is_current=True,
            created_by_user_id=users["admin"][0],
        )
        db.add(version)
        db.flush()
        db.add(TaskVersionRole(
            task_version_id=version.id,
            professional_role_id=role_id,
        ))
        db.add(TaskVersionReference(
            task_version_id=version.id,
            tenant_id=tenant.id,
            reference_id=reference.id,
            reference_version=1,
            is_required=True,
        ))
        db.commit()
        return {
            "tenant_id": tenant.id,
            "users": users,
            "role_id": role_id,
            "reference_id": reference.id,
            "unrelated_reference_id": unrelated_reference.id,
            "grant_id": db.query(DepartmentResourceGrant).filter_by(
                tenant_id=tenant.id, reference_id=reference.id,
            ).one().id,
            "definition_id": definition.id,
            "version_id": version.id,
            "accounting_id": accounting.id,
            "marketing_id": marketing.id,
            "research_id": research.id,
        }


@pytest.fixture
def phase5a7_context():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        values = _create_context_fixture()
        values["admin_headers"] = _login(
            client, values["users"]["admin"][1], values["tenant_id"],
        )
        values["employee_headers"] = _login(
            client, values["users"]["employee"][1], values["tenant_id"],
        )
        yield client, values


def _generate_handoff(client, values, reference_id: int, event_id: str):
    response = client.post(
        "/api/organizational/handoffs",
        headers=values["admin_headers"],
        json={
            "reference_id": reference_id,
            "event_type": "approved_change",
            "affected_operations": ["read", "retrieve", "evaluate"],
            "origin_event_id": event_id,
            "verification_state": "supported",
            "currentness": "current",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _read_context(client, values):
    return client.post(
        f"/api/task-definitions/{values['definition_id']}/context",
        headers=values["employee_headers"],
        json={
            "task_version_id": values["version_id"],
            "professional_role_id": values["role_id"],
            "operation": "retrieve",
        },
    )


def test_sufficient_context_includes_authorized_handoff_and_ignores_unrelated_updates(
    phase5a7_context,
):
    client, values = phase5a7_context
    _generate_handoff(
        client, values, values["reference_id"], "campaign-budget-update",
    )
    initial = _read_context(client, values)
    assert initial.status_code == 200, initial.text
    context = initial.json()
    assert context["readiness"] == "ready"
    assert context["clarification_requirements"] == []
    assert context["requirements"] == [{
        "requirement_id": f"task_reference:{values['reference_id']}",
        "requirement_level": "mandatory",
        "status": "resolved",
        "evidence_id": values["reference_id"],
        "evidence_version": 1,
    }]
    assert len(context["departmental_changes"]) == 1
    assert context["departmental_changes"][0]["evidence_id"] == values["reference_id"]
    fingerprint = context["context_fingerprint"]

    _generate_handoff(
        client,
        values,
        values["unrelated_reference_id"],
        "unrelated-product-update",
    )
    after_unrelated_update = _read_context(client, values)
    assert after_unrelated_update.status_code == 200
    assert after_unrelated_update.json()["context_fingerprint"] == fingerprint
    assert len(after_unrelated_update.json()["departmental_changes"]) == 1


def test_missing_required_reference_requests_targeted_clarification(phase5a7_context):
    client, values = phase5a7_context
    with SessionLocal() as db:
        reference = db.get(ReferenceDocument, values["reference_id"])
        reference.approval_status = "pending"
        db.commit()

    response = _read_context(client, values)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["readiness"] == "clarification_required"
    assert result["departmental_changes"] == []
    assert result["requirements"][0]["status"] == "unresolved"
    assert "not approved" in result["requirements"][0]["reason"]


def test_revocation_removes_previously_authorized_context(phase5a7_context):
    client, values = phase5a7_context
    _generate_handoff(
        client, values, values["reference_id"], "revoked-budget-update",
    )
    before = _read_context(client, values)
    assert before.status_code == 200
    assert len(before.json()["departmental_changes"]) == 1

    revoked = client.delete(
        f"/api/references/{values['reference_id']}/department-grants/{values['grant_id']}",
        headers=values["admin_headers"],
    )
    assert revoked.status_code == 200, revoked.text
    after = _read_context(client, values)
    assert after.status_code == 200, after.text
    result = after.json()
    assert result["departmental_changes"] == []
    assert result["evidence"] == []
    assert result["readiness"] == "partially_ready"
    assert result["requirements"][0]["status"] == "authorization_required"
    assert result["context_fingerprint"] != before.json()["context_fingerprint"]
    assert any(not item["allowed"] for item in result["authorization_decisions"])


def test_direct_api_enforces_tenant_and_task_role_authorization(phase5a7_context):
    client, values = phase5a7_context
    with SessionLocal() as db:
        company_b = Tenant(
            name="Phase 5A.7 Lookalike Company",
            slug=f"phase5a7-lookalike-{uuid.uuid4().hex[:8]}",
        )
        db.add(company_b)
        db.flush()
        user = User(
            email=f"phase5a7-lookalike-{uuid.uuid4().hex[:8]}@example.com",
            username=f"phase5a7-lookalike-{uuid.uuid4().hex[:8]}",
            password_hash=hash_password(PASSWORD),
            tenant_id=company_b.id,
        )
        db.add(user)
        db.flush()
        db.add(Membership(
            user_id=user.id,
            tenant_id=company_b.id,
            role=RoleName.USER.value,
            subroles=[],
        ))
        role_b_id = str(uuid.uuid4())
        db.add(ProfessionalRole(
            id=role_b_id,
            tenant_id=company_b.id,
            name="Campaign Specialist",
            scope="tenant",
            created_by_user_id=user.id,
        ))
        db.flush()
        db.query(Membership).filter_by(
            tenant_id=company_b.id,
            user_id=user.id,
        ).one().subroles = [role_b_id]
        reference_b = ReferenceDocument(
            tenant_id=company_b.id,
            slug="campaign-budget",
            title="Approved Campaign Budget",
            markdown_content="Company B's distinct budget.",
            subrole=role_b_id,
            category="brand_guidelines",
            approval_status="approved",
            version=1,
            created_by_user_id=user.id,
            updated_by_user_id=user.id,
        )
        db.add(reference_b)
        db.flush()
        definition_b = TaskDefinition(
            id=str(uuid.uuid4()),
            tenant_id=company_b.id,
            key="campaign-communication",
            scope="tenant",
            created_by_user_id=user.id,
        )
        db.add(definition_b)
        db.flush()
        version_b = TaskDefinitionVersion(
            task_definition_id=definition_b.id,
            version=1,
            name="Prepare campaign communication",
            description="Prepare the assigned campaign communication.",
            is_published=True,
            is_current=True,
            created_by_user_id=user.id,
        )
        db.add(version_b)
        db.flush()
        db.add(TaskVersionRole(
            task_version_id=version_b.id,
            professional_role_id=role_b_id,
        ))
        db.add(TaskVersionReference(
            task_version_id=version_b.id,
            tenant_id=company_b.id,
            reference_id=reference_b.id,
            reference_version=1,
            is_required=True,
        ))
        db.commit()
        company_b_id = company_b.id
        company_b_email = user.email
        company_b_task_id = definition_b.id
        company_b_version_id = version_b.id
        company_b_role_id = role_b_id
        company_b_reference_id = reference_b.id
    company_b_headers = _login(client, company_b_email, company_b_id)

    cross_company = client.post(
        f"/api/task-definitions/{values['definition_id']}/context",
        headers=company_b_headers,
        json={
            "task_version_id": values["version_id"],
            "professional_role_id": values["role_id"],
            "operation": "retrieve",
        },
    )
    assert cross_company.status_code == 404
    own_company = client.post(
        f"/api/task-definitions/{company_b_task_id}/context",
        headers=company_b_headers,
        json={
            "task_version_id": company_b_version_id,
            "professional_role_id": company_b_role_id,
            "operation": "retrieve",
        },
    )
    assert own_company.status_code == 200, own_company.text
    assert own_company.json()["company_name"] == "Phase 5A.7 Lookalike Company"
    assert [item["source_id"] for item in own_company.json()["evidence"]] == [
        company_b_reference_id
    ]

    wrong_role = client.post(
        f"/api/task-definitions/{values['definition_id']}/context",
        headers=values["employee_headers"],
        json={
            "task_version_id": values["version_id"],
            "professional_role_id": str(uuid.uuid4()),
            "operation": "retrieve",
        },
    )
    assert wrong_role.status_code == 403


def test_conflicting_active_handoff_is_not_resolved_as_context(phase5a7_context):
    client, values = phase5a7_context
    handoffs = _generate_handoff(
        client, values, values["reference_id"], "conflicting-budget-update",
    )
    assert len(handoffs) == 1
    with SessionLocal() as db:
        handoff = db.get(DepartmentHandoff, handoffs[0]["id"])
        handoff.verification_state = "conflicting"
        db.commit()

    response = _read_context(client, values)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["readiness"] == "conflicting_evidence"
    assert result["departmental_changes"] == []
    assert len(result["handoff_conflicts"]) == 1


def test_stale_handoff_cannot_resolve_a_superseded_task_reference(phase5a7_context):
    client, values = phase5a7_context
    handoffs = _generate_handoff(
        client, values, values["reference_id"], "superseded-budget-update",
    )
    with SessionLocal() as db:
        handoff = db.get(DepartmentHandoff, handoffs[0]["id"])
        handoff.status = "stale"
        handoff.currentness = "stale"
        reference = db.get(ReferenceDocument, values["reference_id"])
        reference.version = 2
        db.commit()

    response = _read_context(client, values)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["readiness"] == "clarification_required"
    assert result["departmental_changes"] == []
    assert result["evidence"] == []
    assert result["requirements"][0]["status"] == "unresolved"
    assert "superseded" in result["requirements"][0]["reason"]


def test_unverified_relationship_cannot_grant_reference_access(phase5a7_context):
    client, values = phase5a7_context
    with SessionLocal() as db:
        db.query(DepartmentResourceGrant).filter_by(
            tenant_id=values["tenant_id"],
            reference_id=values["reference_id"],
        ).delete()
        db.add(OrganizationalRelationship(
            id=str(uuid.uuid4()),
            tenant_id=values["tenant_id"],
            source_entity_id=str(values["accounting_id"]),
            source_entity_type="department",
            target_entity_id=str(values["marketing_id"]),
            target_entity_type="department",
            relationship_type="candidate_work_dependency",
            direction="outbound",
            source_fingerprint="synthetic-candidate",
            origin="ai_derived_inference",
            verification_state="unresolved",
            currentness="current",
            activation_state="candidate",
            operational_authority="contextual_understanding_only",
        ))
        db.commit()

    response = _read_context(client, values)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["readiness"] == "partially_ready"
    assert result["departmental_changes"] == []
    assert result["evidence"] == []
    assert result["requirements"][0]["status"] == "authorization_required"
    submission = client.post(
        "/api/submissions",
        headers=values["employee_headers"],
        json={
            "title": "Campaign communication",
            "work_type": "text",
            "content_text": "Draft copy",
            "task_definition_id": values["definition_id"],
            "task_version_id": values["version_id"],
            "performing_role_id": values["role_id"],
            "task_inputs": {},
        },
    )
    assert submission.status_code == 422, submission.text
    assert submission.json()["detail"]["code"] == "task_context_not_ready"
