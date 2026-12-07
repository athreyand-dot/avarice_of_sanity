import os
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError
from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase5a8-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase5a8-storage-{_test_id}")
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
    AuditLog,
    HandoffNotification,
    Membership,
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
from app.department_handoffs import generate_reference_handoff

PASSWORD = "Phase5A8-Disposable-Test!"


def _login(client: TestClient, email: str, tenant_id: int) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {
        "Authorization": f"Bearer {response.json()['access_token']}",
        "X-Tenant-ID": str(tenant_id),
    }


def _create_company(db, name: str, slug: str):
    tenant = Tenant(name=name, slug=f"{slug}-{uuid.uuid4().hex[:8]}")
    db.add(tenant)
    db.flush()
    users = {}
    for key, role in (
        ("admin", RoleName.ADMIN.value),
        ("marketing", RoleName.USER.value),
        ("manufacturing", RoleName.USER.value),
        ("unauthorized", RoleName.USER.value),
    ):
        suffix = uuid.uuid4().hex[:10]
        user = User(
            email=f"phase5a8-{slug}-{suffix}@example.com",
            username=f"phase5a8-{slug}-{suffix}",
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
        name="Campaign and Product Specialist",
        description="Uses approved departmental references.",
        responsibilities="Apply the exact authorized current references.",
        scope="tenant",
        created_by_user_id=users["admin"][0],
    ))
    db.flush()
    for key in ("admin", "marketing", "manufacturing"):
        membership = db.query(Membership).filter_by(
            tenant_id=tenant.id,
            user_id=users[key][0],
        ).one()
        membership.subroles = [role_id]
    return tenant, users, role_id


def _create_fixture():
    with SessionLocal() as db:
        company_a, users_a, role_a = _create_company(db, "Company A", "company-a")
        company_b, users_b, role_b = _create_company(db, "Company B", "company-b")
        company_c, users_c, role_c = _create_company(db, "Company C", "company-c")

        # Company A: conventional departments and approved task references.
        accounting_a = Department(
            tenant_id=company_a.id, slug="accounting", name="Accounting",
            created_by_user_id=users_a["admin"][0],
        )
        marketing_a = Department(
            tenant_id=company_a.id, slug="marketing", name="Marketing",
            created_by_user_id=users_a["admin"][0],
        )
        manufacturing_a = Department(
            tenant_id=company_a.id, slug="manufacturing", name="Manufacturing",
            created_by_user_id=users_a["admin"][0],
        )
        db.add_all((accounting_a, marketing_a, manufacturing_a))
        db.flush()
        for department, user_key in (
            (marketing_a, "marketing"),
            (manufacturing_a, "manufacturing"),
        ):
            db.add(DepartmentMembership(
                tenant_id=company_a.id,
                user_id=users_a[user_key][0],
                department_id=department.id,
                created_by_user_id=users_a["admin"][0],
            ))
        db.add(DepartmentMembership(
            tenant_id=company_a.id,
            user_id=users_a["marketing"][0],
            department_id=manufacturing_a.id,
            created_by_user_id=users_a["admin"][0],
        ))
        db.add(DepartmentMembership(
            tenant_id=company_a.id,
            user_id=users_a["admin"][0],
            department_id=marketing_a.id,
            created_by_user_id=users_a["admin"][0],
        ))

        budget_a = ReferenceDocument(
            tenant_id=company_a.id, department_id=accounting_a.id,
            slug="approved-campaign-budget", title="Approved Campaign Budget",
            markdown_content="The approved marketing campaign budget is 100 synthetic units.",
            subrole=role_a, category="financial", approval_status="approved",
            version=1, created_by_user_id=users_a["admin"][0],
            updated_by_user_id=users_a["admin"][0],
        )
        product_a = ReferenceDocument(
            tenant_id=company_a.id, department_id=manufacturing_a.id,
            slug="approved-product-specification", title="Approved Product Specification",
            markdown_content="The approved product uses synthetic blue finish and 24-unit packaging.",
            subrole=role_a, category="product_facts", approval_status="approved",
            version=1, created_by_user_id=users_a["admin"][0],
            updated_by_user_id=users_a["admin"][0],
        )
        unrelated_a = ReferenceDocument(
            tenant_id=company_a.id, department_id=manufacturing_a.id,
            slug="unrelated-product-specification", title="Unrelated Product Specification",
            markdown_content="This specification belongs to a separate product.",
            subrole=role_a, category="product_facts", approval_status="approved",
            version=1, created_by_user_id=users_a["admin"][0],
            updated_by_user_id=users_a["admin"][0],
        )
        db.add_all((budget_a, product_a, unrelated_a))
        db.flush()
        for reference in (budget_a, product_a, unrelated_a):
            db.add(DepartmentResourceGrant(
                tenant_id=company_a.id,
                department_id=marketing_a.id,
                reference_id=reference.id,
                operations_json=["read", "retrieve", "evaluate"],
                allowed_roles_json=[role_a],
                created_by_user_id=users_a["admin"][0],
            ))

        task_a = TaskDefinition(
            id=str(uuid.uuid4()), tenant_id=company_a.id,
            key="downstream-marketing-deliverable", scope="tenant",
            created_by_user_id=users_a["admin"][0],
        )
        db.add(task_a)
        db.flush()
        version_a = TaskDefinitionVersion(
            task_definition_id=task_a.id, version=1,
            name="Prepare downstream campaign",
            description="Prepare campaign work using authorized upstream references.",
            prerequisites_json=[{
                "kind": "reference_available",
                "reference_id": budget_a.id,
                "reason": "Use the approved campaign budget.",
            }, {
                "kind": "reference_available",
                "reference_id": product_a.id,
                "reason": "Use the approved product specification.",
            }],
            expected_deliverables_json=["Campaign brief"],
            completion_expectations_json=["Use exact approved budget and product versions."],
            is_published=True,
            is_current=True,
            created_by_user_id=users_a["admin"][0],
        )
        db.add(version_a)
        db.flush()
        db.add(TaskVersionRole(task_version_id=version_a.id, professional_role_id=role_a))
        db.add_all((
            TaskVersionReference(
                task_version_id=version_a.id, tenant_id=company_a.id,
                reference_id=budget_a.id, reference_version=1, is_required=True,
            ),
            TaskVersionReference(
                task_version_id=version_a.id, tenant_id=company_a.id,
                reference_id=product_a.id, reference_version=1, is_required=True,
            ),
        ))

        # Company B: identical names and identifiers remain structurally separate.
        marketing_b = Department(
            tenant_id=company_b.id, slug="marketing", name="Marketing",
            created_by_user_id=users_b["admin"][0],
        )
        accounting_b = Department(
            tenant_id=company_b.id, slug="accounting", name="Accounting",
            created_by_user_id=users_b["admin"][0],
        )
        db.add_all((marketing_b, accounting_b))
        db.flush()
        db.add(DepartmentMembership(
            tenant_id=company_b.id, user_id=users_b["marketing"][0],
            department_id=marketing_b.id, created_by_user_id=users_b["admin"][0],
        ))
        budget_b = ReferenceDocument(
            tenant_id=company_b.id, department_id=accounting_b.id,
            slug="approved-campaign-budget", title="Approved Campaign Budget",
            markdown_content="Company B has a different private budget.",
            subrole=role_b, category="financial", approval_status="approved",
            version=1, created_by_user_id=users_b["admin"][0],
            updated_by_user_id=users_b["admin"][0],
        )
        db.add(budget_b)

        # Company C: differently named functions and incomplete information.
        operations_c = Department(
            tenant_id=company_c.id, slug="operations-hub", name="Operations Hub",
            created_by_user_id=users_c["admin"][0],
        )
        messaging_c = Department(
            tenant_id=company_c.id, slug="external-messaging", name="External Messaging",
            created_by_user_id=users_c["admin"][0],
        )
        db.add_all((operations_c, messaging_c))
        db.flush()
        db.add(DepartmentMembership(
            tenant_id=company_c.id, user_id=users_c["marketing"][0],
            department_id=operations_c.id, created_by_user_id=users_c["admin"][0],
        ))
        db.add(DepartmentMembership(
            tenant_id=company_c.id, user_id=users_c["marketing"][0],
            department_id=messaging_c.id, created_by_user_id=users_c["admin"][0],
        ))
        db.commit()

        return {
            "company_a": company_a.id,
            "company_b": company_b.id,
            "company_c": company_c.id,
            "users_a": users_a,
            "users_b": users_b,
            "users_c": users_c,
            "role_a": role_a,
            "role_b": role_b,
            "accounting_a": accounting_a.id,
            "marketing_a": marketing_a.id,
            "manufacturing_a": manufacturing_a.id,
            "budget_a": budget_a.id,
            "product_a": product_a.id,
            "unrelated_a": unrelated_a.id,
            "budget_b": budget_b.id,
            "task_a": task_a.id,
            "version_a": version_a.id,
            "grant_budget_a": db.query(DepartmentResourceGrant).filter_by(
                tenant_id=company_a.id, reference_id=budget_a.id,
            ).one().id,
            "grant_product_a": db.query(DepartmentResourceGrant).filter_by(
                tenant_id=company_a.id, reference_id=product_a.id,
            ).one().id,
        }


@pytest.fixture
def acceptance():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        values = _create_fixture()
        values["admin_a"] = _login(client, values["users_a"]["admin"][1], values["company_a"])
        values["marketing_a"] = _login(client, values["users_a"]["marketing"][1], values["company_a"])
        values["manufacturing_a"] = _login(client, values["users_a"]["manufacturing"][1], values["company_a"])
        values["unauthorized_a"] = _login(client, values["users_a"]["unauthorized"][1], values["company_a"])
        values["admin_b"] = _login(client, values["users_b"]["admin"][1], values["company_b"])
        yield client, values


def _generate_handoff(client: TestClient, headers: dict[str, str], reference_id: int, event_id: str):
    response = client.post(
        "/api/organizational/handoffs",
        headers=headers,
        json={
            "reference_id": reference_id,
            "event_type": "approved_reference_update",
            "affected_operations": ["read", "retrieve", "evaluate"],
            "origin_event_id": event_id,
            "verification_state": "supported",
            "currentness": "current",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _read_context(client: TestClient, values: dict):
    return client.post(
        f"/api/task-definitions/{values['task_a']}/context",
        headers=values["marketing_a"],
        json={
            "task_version_id": values["version_a"],
            "professional_role_id": values["role_a"],
            "operation": "retrieve",
        },
    )


def test_phase5a8_organizational_inventory_clarification_and_company_c_are_isolated(acceptance):
    client, values = acceptance
    inventory = client.get(
        "/api/organizational/evidence-inventory",
        headers=values["admin_a"],
    )
    assert inventory.status_code == 200, inventory.text
    body = inventory.json()
    assert body["tenant_id"] == values["company_a"]
    assert any(item["source_type"] == "approved_reference" for item in body["sources"])

    analyze = client.post(
        "/api/organizational/inferences/analyze",
        headers=values["admin_a"],
        json={"scope": "tenant"},
    )
    assert analyze.status_code in {200, 201}
    relationship = client.post(
        "/api/organizational/relationships/analyze",
        headers=values["admin_a"],
        json={"scope": "tenant"},
    )
    assert relationship.status_code in {200, 201}

    # Company C uses an unconventional structure and multiple memberships.
    with SessionLocal() as db:
        assert db.query(Department).filter_by(
            tenant_id=values["company_c"], name="Operations Hub",
        ).count() == 1
        assert db.query(DepartmentMembership).filter_by(
            tenant_id=values["company_c"],
            user_id=values["users_c"]["marketing"][0],
        ).count() == 2

    cross_inventory = client.get(
        "/api/organizational/evidence-inventory",
        headers=values["admin_b"],
    )
    assert cross_inventory.status_code == 200
    assert cross_inventory.json()["tenant_id"] == values["company_b"]
    assert all(
        item["tenant_id"] != values["company_a"]
        for item in cross_inventory.json().get("sources", [])
        if isinstance(item, dict) and "tenant_id" in item
    )


def test_phase5a8_accounting_and_manufacturing_handoffs_drive_readiness(acceptance):
    client, values = acceptance
    budget = _generate_handoff(
        client, values["admin_a"], values["budget_a"], "phase5a8-budget-update",
    )
    product = _generate_handoff(
        client, values["admin_a"], values["product_a"], "phase5a8-product-update",
    )
    assert len({item["id"] for item in budget}) == 1
    assert len({item["id"] for item in product}) == 1

    initial = _read_context(client, values)
    assert initial.status_code == 200, initial.text
    body = initial.json()
    assert body["readiness"] == "ready"
    assert {item["source_id"] for item in body["evidence"]} == {
        values["budget_a"], values["product_a"],
    }
    assert {item["evidence_id"] for item in body["departmental_changes"]} == {
        values["budget_a"], values["product_a"],
    }

    before = body["context_fingerprint"]
    _generate_handoff(
        client, values["admin_a"], values["unrelated_a"], "phase5a8-unrelated-update",
    )
    after = _read_context(client, values)
    assert after.status_code == 200
    assert after.json()["context_fingerprint"] == before

    duplicate = _generate_handoff(
        client, values["admin_a"], values["product_a"], "phase5a8-product-update",
    )
    assert len(duplicate) == 1


def test_phase5a8_permission_revocation_removes_context_notifications_and_submission(acceptance):
    client, values = acceptance
    _generate_handoff(
        client, values["admin_a"], values["budget_a"], "phase5a8-revoke-budget",
    )
    before = _read_context(client, values)
    assert before.status_code == 200
    assert before.json()["readiness"] == "ready"
    assert before.json()["departmental_changes"]

    revoked = client.delete(
        f"/api/references/{values['budget_a']}/department-grants/{values['grant_budget_a']}",
        headers=values["admin_a"],
    )
    assert revoked.status_code == 200, revoked.text

    after = _read_context(client, values)
    assert after.status_code == 200
    body = after.json()
    assert body["context_fingerprint"] != before.json()["context_fingerprint"]
    assert not any(item["source_id"] == values["budget_a"] for item in body["evidence"])
    assert not any(item["evidence_id"] == values["budget_a"] for item in body["departmental_changes"])
    assert body["readiness"] in {"partially_ready", "clarification_required"}

    notifications = client.get(
        "/api/organizational/notifications",
        headers=values["marketing_a"],
    )
    assert notifications.status_code == 200
    assert not any(
        str(values["budget_a"]) in str(item)
        for item in notifications.json()
    )

    submission = client.post(
        "/api/submissions",
        headers=values["marketing_a"],
        json={
            "title": "Post-revocation campaign",
            "work_type": "text",
            "content_text": "Campaign work without current budget access.",
            "task_definition_id": values["task_a"],
            "task_version_id": values["version_a"],
            "performing_role_id": values["role_a"],
            "task_inputs": {},
        },
    )
    assert submission.status_code == 422
    assert submission.json()["detail"]["code"] == "task_context_not_ready"


def test_phase5a8_cross_company_id_tenant_and_modified_request_isolation(acceptance):
    client, values = acceptance
    direct = client.post(
        f"/api/task-definitions/{values['task_a']}/context",
        headers=values["admin_b"],
        json={
            "task_version_id": values["version_a"],
            "professional_role_id": values["role_a"],
            "operation": "retrieve",
        },
    )
    assert direct.status_code == 404

    reference = client.get("/api/references", headers=values["admin_b"])
    assert reference.status_code == 200
    assert not any(item["id"] == values["budget_a"] for item in reference.json())

    notifications = client.get(
        "/api/organizational/notifications",
        headers=values["admin_b"],
    )
    assert notifications.status_code == 200
    assert notifications.json() == []

    unauthorized = client.post(
        f"/api/task-definitions/{values['task_a']}/context",
        headers=values["unauthorized_a"],
        json={
            "task_version_id": values["version_a"],
            "professional_role_id": values["role_a"],
            "operation": "retrieve",
        },
    )
    assert unauthorized.status_code in {403, 404, 422}


def test_phase5a8_conflicting_stale_and_incomplete_evidence_stay_unresolved(acceptance):
    client, values = acceptance
    handoffs = _generate_handoff(
        client, values["admin_a"], values["budget_a"], "phase5a8-conflicting-budget",
    )
    with SessionLocal() as db:
        handoff = db.get(DepartmentHandoff, handoffs[0]["id"])
        handoff.verification_state = "conflicting"
        db.commit()
    conflicting = _read_context(client, values)
    assert conflicting.status_code == 200
    assert conflicting.json()["readiness"] == "conflicting_evidence"
    assert conflicting.json()["departmental_changes"] == []

    with SessionLocal() as db:
        handoff = db.get(DepartmentHandoff, handoffs[0]["id"])
        handoff.status = "stale"
        handoff.currentness = "stale"
        product = db.get(ReferenceDocument, values["product_a"])
        product.approval_status = "pending"
        db.commit()
    stale = _read_context(client, values)
    assert stale.status_code == 200
    assert stale.json()["readiness"] in {"clarification_required", "partially_ready"}
    assert stale.json()["evidence"]


def test_handoff_insert_collision_preserves_unrelated_transaction_work(acceptance, monkeypatch):
    _, values = acceptance
    marker = f"phase5a8-unrelated-{uuid.uuid4().hex}"
    with SessionLocal() as db:
        reference = db.get(ReferenceDocument, values["budget_a"])
        actor = db.get(User, values["users_a"]["admin"][0])
        pending_audit = AuditLog(
            tenant_id=values["company_a"],
            actor_user_id=actor.id,
            action="unrelated_pending_change",
            resource_type="test",
            resource_id=marker,
            outcome="success",
        )
        db.add(pending_audit)
        original_flush = db.flush
        collision_raised = False

        def fail_handoff_flush(objects=None):
            nonlocal collision_raised
            if not collision_raised and any(
                isinstance(item, DepartmentHandoff) for item in db.new
            ):
                collision_raised = True
                raise IntegrityError(
                    "INSERT INTO department_handoffs",
                    {},
                    RuntimeError("simulated unique constraint collision"),
                )
            return original_flush(objects)

        monkeypatch.setattr(db, "flush", fail_handoff_flush)
        with pytest.raises(IntegrityError, match="simulated unique constraint collision"):
            generate_reference_handoff(
                db,
                tenant_id=values["company_a"],
                actor=actor,
                reference=reference,
                origin_event_id=marker,
            )

        assert db.query(AuditLog).filter(AuditLog.resource_id == marker).count() == 1
        with SessionLocal() as observer:
            assert observer.query(AuditLog).filter(
                AuditLog.resource_id == marker,
            ).count() == 0
        db.commit()

    with SessionLocal() as observer:
        assert observer.query(AuditLog).filter(
            AuditLog.resource_id == marker,
        ).count() == 1


def test_handoff_notification_flush_failure_rolls_back_handoff_and_notifications(
    acceptance,
    monkeypatch,
):
    _, values = acceptance
    marker = f"phase5a8-notification-failure-{uuid.uuid4().hex}"
    with SessionLocal() as db:
        reference = db.get(ReferenceDocument, values["budget_a"])
        actor = db.get(User, values["users_a"]["admin"][0])
        db.add(AuditLog(
            tenant_id=values["company_a"],
            actor_user_id=actor.id,
            action="unrelated_pending_change",
            resource_type="test",
            resource_id=marker,
            outcome="success",
        ))
        original_flush = db.flush

        def fail_notification_flush(objects=None):
            if any(isinstance(item, HandoffNotification) for item in db.new):
                raise IntegrityError(
                    "INSERT INTO handoff_notifications",
                    {},
                    RuntimeError("simulated notification flush failure"),
                )
            return original_flush(objects)

        monkeypatch.setattr(db, "flush", fail_notification_flush)
        with pytest.raises(IntegrityError, match="simulated notification flush failure"):
            generate_reference_handoff(
                db,
                tenant_id=values["company_a"],
                actor=actor,
                reference=reference,
                origin_event_id=marker,
            )

        assert db.query(DepartmentHandoff).filter(
            DepartmentHandoff.tenant_id == values["company_a"],
            DepartmentHandoff.event_id == marker,
        ).count() == 0
        assert db.query(HandoffNotification).filter(
            HandoffNotification.tenant_id == values["company_a"],
            HandoffNotification.event_id == marker,
        ).count() == 0
        assert db.query(AuditLog).filter(AuditLog.resource_id == marker).count() == 1
        with SessionLocal() as observer:
            assert observer.query(AuditLog).filter(
                AuditLog.resource_id == marker,
            ).count() == 0
        db.commit()

    with SessionLocal() as observer:
        assert observer.query(AuditLog).filter(
            AuditLog.resource_id == marker,
        ).count() == 1


def test_phase5a8_bounded_concurrency_duplicate_handoff_and_revocation(acceptance):
    client, values = acceptance
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(
                _generate_handoff,
                client,
                values["admin_a"],
                values["budget_a"] if index % 2 == 0 else values["product_a"],
                f"phase5a8-concurrency-{index % 2}",
            )
            for index in range(8)
        ]
        results = [future.result(timeout=30) for future in futures]
    assert all(results)

    with SessionLocal() as db:
        budget_handoffs = db.query(DepartmentHandoff).filter(
            DepartmentHandoff.tenant_id == values["company_a"],
            DepartmentHandoff.originating_resource_id == str(values["budget_a"]),
        ).count()
        product_handoffs = db.query(DepartmentHandoff).filter(
            DepartmentHandoff.tenant_id == values["company_a"],
            DepartmentHandoff.originating_resource_id == str(values["product_a"]),
        ).count()
        notifications = db.query(HandoffNotification).filter(
            HandoffNotification.tenant_id == values["company_a"],
            HandoffNotification.event_id.in_({
                "phase5a8-concurrency-0",
                "phase5a8-concurrency-1",
            }),
        ).all()
        assert budget_handoffs == 1
        assert product_handoffs == 1
        notification_keys = {
            (item.event_id, item.recipient_user_id)
            for item in notifications
        }
        assert len(notification_keys) == len(notifications) == 4
        assert {
            (item.event_id, item.recipient_user_id)
            for item in notifications
        } == {
            (event_id, recipient_id)
            for event_id in (
                "phase5a8-concurrency-0",
                "phase5a8-concurrency-1",
            )
            for recipient_id in (
                values["users_a"]["admin"][0],
                values["users_a"]["marketing"][0],
            )
        }

    contexts = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        context_futures = [pool.submit(_read_context, client, values) for _ in range(6)]
        contexts = [future.result(timeout=30) for future in context_futures]
    assert all(response.status_code == 200 for response in contexts)
    assert len({response.json()["context_fingerprint"] for response in contexts}) == 1


def test_phase5a8_mocked_evaluation_provider_receives_only_authorized_context(
    acceptance, monkeypatch,
):
    client, values = acceptance
    _generate_handoff(
        client, values["admin_a"], values["budget_a"], "phase5a8-ai-budget",
    )
    submission = client.post(
        "/api/submissions",
        headers=values["marketing_a"],
        json={
            "title": "AI-bound campaign",
            "work_type": "text",
            "content_text": "Use the approved budget and exact product specification.",
            "task_definition_id": values["task_a"],
            "task_version_id": values["version_a"],
            "performing_role_id": values["role_a"],
            "task_inputs": {},
        },
    )
    assert submission.status_code == 200, submission.text
    submission_id = submission.json()["id"]

    captured = {}

    class MockEvaluationProvider:
        name = "phase5a8-mocked-evaluation"
        model = "offline-deterministic"

        def review(self, submission_text, criteria, references, context):
            captured["submission_text"] = submission_text
            captured["references"] = references
            captured["context"] = context
            payload = {
                "strengths": ["Synthetic context accepted."],
                "mistakes": [],
                "improvements": ["Preserve authorized upstream context."],
                "criteria": [{
                    "criterion_key": item["key"],
                    "assessment": "not_assessable",
                    "feedback": "Mocked review.",
                    "evidence": [],
                } for item in criteria],
                "reference_ids": [],
            }
            return payload

    monkeypatch.setattr(
        "app.evaluations.create_provider",
        lambda: MockEvaluationProvider(),
    )
    response = client.post(
        f"/api/submissions/{submission_id}/review",
        headers=values["marketing_a"],
        json={},
    )
    assert response.status_code == 200, response.text
    serialized = response.json()
    snapshot = serialized[0]["evaluation_context_snapshot"]
    returned_reference_ids = {
        item["reference_id"]
        for item in snapshot.get("reference_associations", [])
    }
    assert values["budget_a"] in returned_reference_ids
    assert values["budget_b"] not in returned_reference_ids
    assert all(
        item["reference_id"] != values["budget_b"]
        for item in snapshot.get("reference_associations", [])
    )
