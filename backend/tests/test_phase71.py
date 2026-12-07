from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from app import workflow_discovery as discovery
from app.database import Base, create_database_engine, get_db
from app.main import app
from app.migration_safety import validate_isolated_sqlite_database_url
from app.models import (
    AuthSession, BehavioralMemory, DepartmentResourceGrant, EvaluationEvent, Membership,
    OrganizationalObservation, ProfessionalResponsibility, ProfessionalResponsibilityVersion,
    ProfessionalRole, Submission, SubmissionRevision, TaskDefinition, TaskDefinitionVersion,
    TaskVersionResponsibility, TaskVersionRole, Tenant, TenantProfessionalRoleConfig, User,
    WorkflowDiscoveryCheckpoint, utc_now,
)
from app.security import create_access_token
from app.workflow_evidence import METHOD

PATH = "/api/organizational/discovery"
CONFIG = ["roles", "responsibilities", "tasks", "relationships"]
PROTECTED_TABLES = (
    ProfessionalRole, ProfessionalResponsibility, ProfessionalResponsibilityVersion, TaskDefinition,
    TaskDefinitionVersion, Membership, DepartmentResourceGrant, EvaluationEvent, BehavioralMemory, Submission,
)


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    target = tmp_path / "kalai-phase71-test.db"
    url = f"sqlite:///{target.as_posix()}"
    assert validate_isolated_sqlite_database_url(url) == target
    engine = create_database_engine(url)
    Base.metadata.create_all(engine)
    session = sessionmaker(engine, autoflush=False)

    def db_dependency():
        with session() as db:
            yield db

    def no_network(*_args, **_kwargs):
        pytest.fail("Phase 7.1 attempted an outbound provider request")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", no_network)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", no_network)
    for provider_call in (
        "app.evaluations.create_provider", "app.evaluations.create_image_provider",
        "app.organizational_knowledge.create_provider", "app.reference_retrieval.embed_query",
        "app.reference_embeddings.embed_passages",
    ):
        monkeypatch.setattr(provider_call, no_network)
    monkeypatch.setitem(app.dependency_overrides, get_db, db_dependency)
    monkeypatch.setattr("app.main.SessionLocal", session)
    with TestClient(app) as client:
        yield client, session, engine
    engine.dispose()


def identities(session, slug):
    with session() as db:
        tenant = Tenant(name=f"Synthetic {slug}", slug=slug)
        db.add(tenant)
        db.flush()
        tenant_id = tenant.id
        users = []
        for role in ("admin", "user"):
            user = User(
                email=f"{slug}-{role}@example.test", username=f"{slug}-{role}",
                password_hash="test-only", tenant_id=tenant_id,
            )
            db.add(user)
            db.flush()
            jti = str(uuid4())
            db.add_all([
                Membership(user_id=user.id, tenant_id=tenant_id, role=role),
                AuthSession(user_id=user.id, jti=jti, expires_at=utc_now() + timedelta(hours=1)),
            ])
            users.append(discovery.DiscoveryCaller(user.id, jti, tenant_id))
        db.commit()
    return users


def headers(caller):
    token = create_access_token(str(caller.user_id), jti=caller.session_jti)
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(caller.tenant_id)}


def put_policy(client, admin, **changes):
    payload = {"expected_version": 0, "enabled": True, "families": CONFIG, **changes}
    response = client.put(f"{PATH}/policy", json=payload, headers=headers(admin))
    assert response.status_code == 200, response.text
    return response.json()


def seed_config(session, tenant_id):
    with session() as db:
        role = ProfessionalRole(id=f"role-{tenant_id}", tenant_id=tenant_id, scope="tenant", name="Editor")
        default = ProfessionalRole(id=f"seeded-{tenant_id}", scope="global", name=f"Seeded {tenant_id}")
        adopted = ProfessionalRole(id=f"adopted-{tenant_id}", scope="global", name=f"Adopted {tenant_id}")
        db.add_all([role, default, adopted])
        db.flush()
        admin_id = db.query(Membership.user_id).filter_by(tenant_id=tenant_id, role="admin").scalar()
        db.add_all([
            TenantProfessionalRoleConfig(tenant_id=tenant_id, professional_role_id=default.id),
            TenantProfessionalRoleConfig(
                tenant_id=tenant_id, professional_role_id=adopted.id, updated_by_user_id=admin_id,
            ),
        ])
        task = TaskDefinition(id=f"task-{tenant_id}", tenant_id=tenant_id, scope="tenant", key="edit")
        responsibility = ProfessionalResponsibility(
            id=f"resp-{tenant_id}", tenant_id=tenant_id, professional_role_id=role.id,
        )
        db.add_all([task, responsibility])
        db.flush()
        version = TaskDefinitionVersion(
            task_definition_id=task.id, version=1, name="Edit", is_current=True, is_published=True,
            prerequisites_json=[{"kind": "entity_association", "field_key": "product"}],
        )
        draft = TaskDefinitionVersion(task_definition_id=task.id, version=2, name="Draft")
        requirement = ProfessionalResponsibilityVersion(
            responsibility_id=responsibility.id, version=1, title="Proofread",
        )
        db.add_all([version, draft, requirement])
        db.flush()
        db.add_all([
            TaskVersionRole(task_version_id=version.id, professional_role_id=role.id),
            TaskVersionResponsibility(
                task_version_id=version.id, professional_role_id=role.id, responsibility_version_id=requirement.id,
            ),
        ])
        ids = (task.id, version.id, role.id)
        db.commit()
        return ids


def run_pass(client, admin, limit=25):
    payload = {"per_family_limit": limit}
    batches = []
    for _ in range(80):
        response = client.post(f"{PATH}/run", json=payload, headers=headers(admin))
        assert response.status_code == 200, response.text
        batch = response.json()
        assert batch["provider_invocations"] == 0
        batches.append(batch)
        if batch["complete"]:
            return batches
        payload["operation_id"] = batch["operation_id"]
    pytest.fail("Discovery pass failed to complete")


def current(client, admin):
    response = client.get(f"{PATH}/observations?limit=100", headers=headers(admin))
    assert response.status_code == 200, response.text
    return response.json()["observations"]


def test_admin_access_disabled_policy_and_direct_denial(fixture):
    client, session, _ = fixture
    admin, employee = identities(session, "discovery-access")
    foreign, _ = identities(session, "discovery-foreign")
    assert client.get(f"{PATH}/policy", headers=headers(admin)).json()["version"] == 0
    assert client.post(f"{PATH}/run", json={}, headers=headers(admin)).status_code == 403
    assert client.put(f"{PATH}/policy", json={"expected_version": 0}, headers=headers(employee)).status_code == 403
    assert client.get(f"{PATH}/policy", headers=headers(employee)).status_code == 403
    registration = client.post("/api/external-applications", headers=headers(admin), json={
        "name": "Synthetic discovery host", "scopes": ["capabilities:read"],
    })
    assert registration.status_code == 201, registration.text
    issued = client.post(f"/api/external-applications/{registration.json()['id']}/credentials", headers=headers(admin), json={})
    assert issued.status_code == 201, issued.text
    host_headers = {"Authorization": f"Bearer {issued.json()['secret']}"}
    assert client.get("/api/integrations/capabilities", headers=host_headers).status_code == 200
    assert client.get(f"{PATH}/policy", headers=host_headers).status_code == 401
    wrong = {**headers(foreign), "X-Tenant-ID": str(admin.tenant_id)}
    assert client.get(f"{PATH}/policy", headers=wrong).status_code == 403
    with session() as db, pytest.raises(HTTPException, match="Discovery access denied"):
        discovery.run_discovery(db, employee, discovery.DiscoveryRunInput())
    with session() as db, pytest.raises(HTTPException, match="Discovery access denied"):
        discovery.get_policy(db, discovery.DiscoveryCaller(admin.user_id, "invalid-session", admin.tenant_id))


def test_published_facts_adopted_roles_and_duplicate_suppression(fixture):
    client, session, _ = fixture
    admin, _ = identities(session, "discovery-config")
    foreign, _ = identities(session, "discovery-lookalike")
    task, version, role = seed_config(session, admin.tenant_id)
    seed_config(session, foreign.tenant_id)
    put_policy(client, admin)
    with session() as db:
        before = [db.query(table).count() for table in PROTECTED_TABLES]
    batches = run_pass(client, admin, limit=1)
    assert any(batch["limit_reached"] for batch in batches)
    facts = current(client, admin)
    assert len(facts) == 6
    assert {item["family"] for item in facts} == {
        "roles", "tasks", "responsibilities", "task_roles", "task_responsibilities",
    }
    assert {item["source_id"] for item in facts if item["family"] == "roles"} == {role, f"adopted-{admin.tenant_id}"}
    assert next(item["fact"] for item in facts if item["family"] == "task_roles") == {
        "task_id": task, "task_version_id": version, "role_id": role,
    }
    assert next(item["fact"] for item in facts if item["family"] == "tasks")["prerequisites"] == [
        {"kind": "entity_association", "field_key": "product"},
    ]
    assert all(batch["counts"]["created"] == 0 for batch in run_pass(client, admin))
    assert {item["id"] for item in current(client, admin)} == {item["id"] for item in facts}
    with session() as db:
        assert [db.query(table).count() for table in PROTECTED_TABLES] == before
        assert db.query(OrganizationalObservation).count() == 6


def test_changed_versions_revocation_and_stale_checkpoint(fixture):
    client, session, _ = fixture
    admin, _ = identities(session, "discovery-version")
    task, version, _ = seed_config(session, admin.tenant_id)
    put_policy(client, admin)
    first = run_pass(client, admin)[-1]
    previous = current(client, admin)
    role_ids = {item["id"] for item in previous if item["family"] == "roles"}
    with session() as db:
        db.get(TaskDefinitionVersion, version).is_current = False
        db.flush()
        previous_draft = db.query(TaskDefinitionVersion).filter_by(task_definition_id=task, version=2).one()
        previous_draft.is_current = True
        previous_draft.is_published = True
        db.commit()
    assert not any(item["family"] == "tasks" for item in current(client, admin))
    run_pass(client, admin)
    assert {item["id"] for item in current(client, admin) if item["family"] == "roles"} == role_ids
    with session() as db:
        old = db.query(OrganizationalObservation).filter_by(
            source_type="workflow71_tasks", source_version=str(version),
        ).one()
        assert old.currentness == "superseded"
        db.get(TaskDefinition, task).is_active = False
        db.commit()
    assert not any(item["family"] == "tasks" for item in current(client, admin))
    run_pass(client, admin)
    put_policy(client, admin, expected_version=1, enabled=False)
    assert client.get(f"{PATH}/observations", headers=headers(admin)).status_code == 403
    put_policy(client, admin, expected_version=2)
    assert client.post(
        f"{PATH}/run", json={"operation_id": first["operation_id"]}, headers=headers(admin),
    ).status_code == 409


def test_employee_notice_enrollment_minimization_and_deletion(fixture):
    client, session, _ = fixture
    admin, employee = identities(session, "discovery-work")
    task, version, role = seed_config(session, admin.tenant_id)
    with session() as db:
        work = Submission(
            tenant_id=admin.tenant_id, user_id=employee.user_id, title="SECRET TITLE", work_type="text",
            status="final", content_text="SECRET RAW WORK", task_definition_id=task, task_version_id=version,
            performing_role_id=role, task_inputs_json={"secret": "SECRET INPUT"},
        )
        db.add(work)
        db.flush()
        revision = SubmissionRevision(
            submission_id=work.id, revision_number=1, status="final", content_text="SECRET REVISION",
        )
        db.add(revision)
        db.flush()
        work_id, revision_id = work.id, revision.id
        db.add(Submission(
            tenant_id=admin.tenant_id, user_id=admin.user_id, title="Unenrolled", work_type="text", status="final",
        ))
        db.commit()
    put_policy(client, admin)
    run_pass(client, admin)
    assert not any(item["family"] == "submitted_work" for item in current(client, admin))
    opt_in = {
        "expected_version": 1, "enabled": True, "submitted_work_enabled": True,
        "employee_ids": [employee.user_id], "notice_version": "notice-v1",
    }
    assert client.put(f"{PATH}/policy", json=opt_in, headers=headers(admin)).status_code == 422
    put_policy(client, admin, **{**opt_in, "notice_delivered": True, "retention_days": 7})
    assert client.get(f"{PATH}/employee-notice", headers=headers(employee)).json()["enrolled"]
    run_pass(client, admin)
    facts = [item for item in current(client, admin) if item["family"] == "submitted_work"]
    assert len(facts) == 1
    assert facts[0]["fact"]["submission_id"] == work_id
    assert facts[0]["fact"]["revision_id"] == revision_id
    with session() as db:
        stored = db.query(OrganizationalObservation).filter_by(source_type="workflow71_submitted_work").one()
        assert "SECRET" not in str(stored.observed_value_json)
        assert "user_id" not in stored.observed_value_json["fact"]
    put_policy(client, admin, expected_version=2, enabled=False)
    assert not client.get(f"{PATH}/employee-notice", headers=headers(employee)).json()["enrolled"]
    assert client.post(f"{PATH}/purge-work", headers=headers(admin)).json()["complete"]
    with session() as db:
        assert db.query(OrganizationalObservation).filter_by(source_type="workflow71_submitted_work").count() == 0
        assert db.get(Submission, work_id).content_text == "SECRET RAW WORK"


def test_batch_atomicity_concurrent_resume_and_query_bound(fixture, monkeypatch, record_property):
    client, session, engine = fixture
    admin, _ = identities(session, "discovery-bounded")
    put_policy(client, admin, families=["roles"])
    with session() as db:
        db.add_all([
            ProfessionalRole(id=f"batch-role-{i:03}", tenant_id=admin.tenant_id, scope="tenant", name=f"Role {i}")
            for i in range(120)
        ])
        db.commit()
    first = client.post(f"{PATH}/run", json={"item_limit": 10}, headers=headers(admin)).json()
    assert not first["complete"] and first["limit_reached"] and first["counts"]["created"] == 10
    run_id = UUID(first["operation_id"])
    with session() as db:
        saved = db.query(WorkflowDiscoveryCheckpoint).one().progress_json
    real = discovery._persist_fact

    def fail_after_write(db, *args):
        real(db, *args)
        db.flush()
        raise RuntimeError("synthetic interruption")

    with monkeypatch.context() as patch:
        patch.setattr(discovery, "_persist_fact", fail_after_write)
        response = client.post(f"{PATH}/run", json={"operation_id": str(run_id)}, headers=headers(admin))
        assert response.status_code == 503
    with session() as db:
        assert db.query(WorkflowDiscoveryCheckpoint).one().progress_json == saved
        assert db.query(OrganizationalObservation).filter_by(extraction_method=METHOD).count() == 10

    def advance():
        with session() as db:
            return discovery.run_discovery(
                db, admin, discovery.DiscoveryRunInput(operation_id=run_id, item_limit=10),
            )

    statements = []

    def count(_conn, _cursor, statement, _params, _context, _executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        sample = advance()
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert sample["counts"]["created"] == 10
    assert len(statements) < 100
    record_property("ten_item_sql_statements", len(statements))
    record_property("ten_item_service_duration_ms", sample["duration_ms"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: advance(), range(2)))
    assert sum(batch["counts"]["created"] for batch in results) == 20
    run_pass(client, admin)
    with session() as db:
        assert db.query(OrganizationalObservation).filter_by(extraction_method=METHOD).count() == 120


def test_source_changed_after_enumeration_rolls_back(fixture, monkeypatch):
    client, session, _ = fixture
    admin, _ = identities(session, "discovery-revalidate")
    _, _, role = seed_config(session, admin.tenant_id)
    put_policy(client, admin, families=["roles"])
    persist = discovery._persist_fact

    def revoke_source(db, policy, fact, counts):
        persist(db, policy, fact, counts)
        if fact.source_id == role:
            db.get(ProfessionalRole, role).is_active = False
            db.flush()

    monkeypatch.setattr(discovery, "_persist_fact", revoke_source)
    assert client.post(f"{PATH}/run", json={}, headers=headers(admin)).status_code == 409
    with session() as db:
        assert db.query(WorkflowDiscoveryCheckpoint).count() == 0
        assert db.query(OrganizationalObservation).count() == 0
        assert db.get(ProfessionalRole, role).is_active
