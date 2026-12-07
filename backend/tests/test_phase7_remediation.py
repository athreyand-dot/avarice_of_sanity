import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from app.database import create_database_engine
from app.models import (
    Membership, OrganizationalObservation, ProfessionalRole, ReferenceDocument, Submission, SubmissionRevision,
    TaskDefinition, TaskDefinitionVersion, TaskVersionReference, TaskVersionRole,
    WorkflowDiscoveryCheckpoint, WorkflowDiscoveryPolicy, utc_now,
)
from app.workflow_discovery import reset_restored_work_discovery
from tests.test_phase71 import PATH, fixture, headers, identities, put_policy, run_pass, seed_config
from tests.test_phase72 import add_work, enroll, work_observation
from tests.test_phase7_context import read


def work_positions(sessions, tenant_id):
    with sessions() as db:
        return [
            item.progress_json for item in db.query(WorkflowDiscoveryCheckpoint).filter_by(
                tenant_id=tenant_id, family="submitted_work",
            ).all()
        ]


@pytest.mark.parametrize("complete", [False, True])
def test_revocation_and_purge_erase_work_positions(fixture, complete):
    client, sessions, _ = fixture
    admin, employee = identities(sessions, f"positions-{complete}")
    pin = seed_config(sessions, admin.tenant_id)
    enroll(client, admin, employee, families=["tasks"])
    add_work(sessions, employee, pin, ["text", "text"])
    if complete:
        operation = run_pass(client, admin)[-1]["operation_id"]
        assert work_positions(sessions, admin.tenant_id) == [{"stage": "complete", "cursor": None}]
    else:
        batch = client.post(f"{PATH}/run", headers=headers(admin), json={"per_family_limit": 1}).json()
        operation = batch["operation_id"]
        assert all(work_positions(sessions, admin.tenant_id)[0].get(key) for key in ("cursor", "fence"))
    with sessions() as db:
        prior_config = db.get(WorkflowDiscoveryCheckpoint, (admin.tenant_id, "tasks", "tenant")).progress_json
    put_policy(client, admin, expected_version=1, enabled=complete, families=["tasks"])
    assert work_positions(sessions, admin.tenant_id) == []
    if complete:
        old_run = client.post(f"{PATH}/run", headers=headers(admin), json={"operation_id": operation})
        assert old_run.status_code == 409
    assert client.post(f"{PATH}/purge-work", headers=headers(admin)).json()["complete"]
    with sessions() as db:
        assert db.get(WorkflowDiscoveryCheckpoint, (admin.tenant_id, "tasks", "tenant")).progress_json == prior_config
        assert not db.query(OrganizationalObservation).filter_by(
            tenant_id=admin.tenant_id, source_type="workflow71_submitted_work",
        ).count()
    enroll(client, admin, employee, expected_version=2, families=["tasks"])
    assert client.post(f"{PATH}/run", headers=headers(admin), json={"operation_id": operation}).status_code == 409


def test_roster_change_and_concurrent_purge_preserve_unrelated_work(fixture):
    client, sessions, _ = fixture
    admin, employee = identities(sessions, "positions-roster")
    pin = seed_config(sessions, admin.tenant_id)
    enroll(client, admin, employee, families=["tasks"], employee_ids=[employee.user_id, admin.user_id])
    revoked, = add_work(sessions, employee, pin, ["text"])
    retained, = add_work(sessions, admin, pin, ["text"])
    batch = client.post(f"{PATH}/run", headers=headers(admin), json={"per_family_limit": 1}).json()
    enroll(client, admin, employee, expected_version=1, families=["tasks"], employee_ids=[admin.user_id])
    assert work_positions(sessions, admin.tenant_id) == []
    with ThreadPoolExecutor(max_workers=2) as pool:
        resume = pool.submit(client.post, f"{PATH}/run", headers=headers(admin),
                             json={"operation_id": batch["operation_id"]})
        purge = pool.submit(client.post, f"{PATH}/purge-work", headers=headers(admin))
        assert resume.result().status_code == 409
        assert purge.result().json()["complete"]
    run_pass(client, admin)
    assert work_observation(client, admin, retained)
    with sessions() as db:
        assert not db.query(OrganizationalObservation).filter_by(
            tenant_id=admin.tenant_id, source_type="workflow71_submitted_work", stable_source_id=str(revoked),
        ).count()


def test_expired_interrupted_position_is_erased_before_resume(fixture):
    client, sessions, _ = fixture
    admin, employee = identities(sessions, "positions-expired")
    pin = seed_config(sessions, admin.tenant_id)
    enroll(client, admin, employee, families=["tasks"])
    eligible, expired = add_work(sessions, employee, pin, ["text", "text"])
    batch = client.post(f"{PATH}/run", headers=headers(admin), json={"per_family_limit": 1}).json()
    assert work_positions(sessions, admin.tenant_id)[0]["fence"] == [expired]
    with sessions() as db:
        db.get(Submission, expired).created_at = utc_now() - timedelta(days=8)
        db.commit()
    assert client.post(
        f"{PATH}/run", headers=headers(admin), json={"operation_id": batch["operation_id"]},
    ).status_code == 409
    assert work_positions(sessions, admin.tenant_id) == []
    run_pass(client, admin)
    assert work_observation(client, admin, eligible)


def test_restored_copy_fails_closed_before_serving(fixture, tmp_path):
    client, sessions, engine = fixture
    admin, employee = identities(sessions, "restore-purpose")
    pin = seed_config(sessions, admin.tenant_id)
    enroll(client, admin, employee, families=["tasks"])
    add_work(sessions, employee, pin, ["text", "text"])
    client.post(f"{PATH}/run", headers=headers(admin), json={"per_family_limit": 1})
    source = engine.url.database
    backup = tmp_path / "kalai-disposable-restored-work.db"
    with closing(sqlite3.connect(source)) as original, closing(sqlite3.connect(backup)) as restored:
        original.backup(restored)
    put_policy(client, admin, expected_version=1, enabled=False, families=["tasks"])
    disposable = create_database_engine(f"sqlite:///{backup.as_posix()}")
    try:
        with Session(disposable) as db:
            assert reset_restored_work_discovery(db)["work_observations_removed"] == 1
            policy = db.get(WorkflowDiscoveryPolicy, admin.tenant_id)
            assert policy.settings_json["enabled"] and not policy.settings_json["submitted_work_enabled"]
            assert not policy.settings_json["employee_ids"]
            assert not db.query(WorkflowDiscoveryCheckpoint).filter_by(family="submitted_work").count()
            assert db.query(OrganizationalObservation).filter_by(source_type="workflow71_tasks").count() == 1
    finally:
        disposable.dispose()


@pytest.mark.parametrize(("basis", "category"), [("objective", "creative_brief"), ("output", "approved_copy")])
def test_independent_reviewed_reference_reuses_answer_and_revokes(fixture, basis, category):
    client, sessions, _ = fixture
    admin, reviewer = identities(sessions, f"clarify-{basis}")
    foreign, _ = identities(sessions, f"clarify-foreign-{basis}")
    pin = seed_config(sessions, admin.tenant_id)
    enroll(client, admin, reviewer, advisory_enabled=True)
    work, = add_work(sessions, reviewer, (None, None, pin[2]), ["text"])
    add_work(sessions, reviewer, pin, ["text", "text"])
    with sessions() as db:
        db.query(Membership).filter_by(tenant_id=admin.tenant_id, user_id=reviewer.user_id).one().role = "admin"
        document = ReferenceDocument(
            tenant_id=admin.tenant_id, slug=f"pinned-{basis}", title="Synthetic approved reference", subrole="all",
            category=category, markdown_content="Synthetic evidence", approval_status="approved", version=1,
            created_by_user_id=admin.user_id, updated_by_user_id=admin.user_id,
        )
        db.add(document)
        db.flush()
        document_id = document.id
        db.add(TaskVersionReference(
            tenant_id=admin.tenant_id, task_version_id=pin[1], reference_id=document_id, reference_version=1,
        ))
        db.commit()
    run_pass(client, admin)
    observation = work_observation(client, admin, work)
    assert read(client, admin, observation)["recognition"] == "shortlist"
    route = f"{PATH}/context/{observation['id']}/clarifications"
    opened = client.post(route, headers=headers(admin)).json()
    assert opened["status"] == "pending"
    assert client.post(route, headers=headers(admin)).json()["id"] == opened["id"]
    assert client.post(route, headers=headers(foreign)).status_code in (403, 404)
    question = f"{route}/{opened['id']}"
    answer = {"task_version_id": pin[1], "reference_id": document_id, "reference_version": 1, "basis": basis}
    bad = {**answer, "basis": "output" if basis == "objective" else "objective"}
    assert client.put(f"{question}/answer", json=bad, headers=headers(admin)).status_code == 422
    assert client.put(f"{question}/answer", json=answer, headers=headers(admin)).json()["status"] == "answered"
    assert read(client, admin, observation)["recognition"] == "shortlist"
    assert read(client, reviewer, observation)["verification"]["clarification"]["answer"] == answer
    assert client.post(f"{question}/review", json={"decision": "approve"}, headers=headers(admin)).status_code == 403
    assert client.post(
        f"{question}/review", json={"decision": "approve"}, headers=headers(reviewer),
    ).json()["status"] == "reviewed"
    resolved = read(client, admin, observation)
    assert resolved["recognition"] == "supported" and resolved["verification"]["clarification"] is None
    assert read(client, admin, observation)["fingerprint"] == resolved["fingerprint"]
    assert client.post(route, headers=headers(admin)).json()["status"] == "resolved"
    with sessions() as db:
        db.get(ReferenceDocument, document_id).approval_status = "pending"
        db.commit()
    reopened = read(client, admin, observation)
    assert reopened["recognition"] == "shortlist"
    assert reopened["verification"]["clarification"]["status"] == "invalidated"
    assert reopened["provider_invocations"] == 0


def test_multi_function_work_preserves_case_role_and_recorded_revision(fixture):
    client, sessions, _ = fixture
    admin, employee = identities(sessions, "multiple-function")
    first_pin = seed_config(sessions, admin.tenant_id)
    with sessions() as db:
        role = ProfessionalRole(id="second-function", tenant_id=admin.tenant_id, scope="tenant", name="Producer")
        task = TaskDefinition(id="second-task", tenant_id=admin.tenant_id, scope="tenant", key="produce")
        db.add_all([role, task])
        db.flush()
        version = TaskDefinitionVersion(task_definition_id=task.id, version=1, name="Produce",
                                        is_current=True, is_published=True)
        db.add(version)
        db.flush()
        db.add(TaskVersionRole(task_version_id=version.id, professional_role_id=role.id))
        db.query(Membership).filter_by(tenant_id=admin.tenant_id, user_id=employee.user_id).one().subroles = [
            first_pin[2], role.id,
        ]
        second_pin = (task.id, version.id, role.id)
        db.commit()
    enroll(client, admin, employee)
    a, = add_work(sessions, employee, first_pin, ["text"])
    b, = add_work(sessions, employee, second_pin, ["text"])
    with sessions() as db:
        db.add_all(SubmissionRevision(submission_id=b, revision_number=i, status="final") for i in (1, 2))
        db.commit()
    run_pass(client, admin)
    first = read(client, admin, work_observation(client, admin, a))
    second = read(client, admin, work_observation(client, admin, b))
    assert first["workflow"]["variant"][1] == first_pin[2]
    assert second["workflow"]["variant"][1] == second_pin[2]
    assert next(stage for stage in second["workflow"]["stages"] if stage["kind"] == "recorded_revision")["repeat"]
