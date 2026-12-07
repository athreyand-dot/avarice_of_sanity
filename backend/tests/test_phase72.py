from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

from sqlalchemy import func

from app.models import (
    WORKFLOW_PATTERN_ENTITY_TYPE, OrganizationalConflict, OrganizationalInference,
    OrganizationalInferenceSource, Submission, SubmissionRevision,
)
from app.workflow_patterns import assess_pattern
from tests.test_phase71 import PATH, current, fixture, headers, identities, put_policy, run_pass, seed_config


def enroll(client, admin, employee, **overrides):
    return put_policy(client, admin, **{
        "submitted_work_enabled": True, "employee_ids": [employee.user_id],
        "notice_delivered": True, "notice_version": "synthetic-v1", "retention_days": 7, **overrides,
    })


def add_work(session, employee, pin, modalities):
    task, version, role = pin
    with session() as db:
        rows = [Submission(
            tenant_id=employee.tenant_id, user_id=employee.user_id, title="Work fixture",
            work_type=modality, status="final", task_definition_id=task,
            task_version_id=version, performing_role_id=role,
        ) for modality in modalities]
        db.add_all(rows)
        db.flush()
        ids = [row.id for row in rows]
        db.commit()
    return ids


def work_observation(client, admin, work_id):
    return next(row for row in current(client, admin)
                if row["family"] == "submitted_work" and row["fact"]["submission_id"] == work_id)


def assess(client, admin, observation_id):
    response = client.post(f"{PATH}/patterns/{observation_id}", headers=headers(admin))
    assert response.status_code == 200, response.text
    return response.json()


def visible(client, admin):
    response = client.get(f"{PATH}/patterns", headers=headers(admin))
    assert response.status_code == 200, response.text
    return response.json()["patterns"]


def test_distinct_cases_replay_revision_and_scope(fixture):
    client, session, _ = fixture
    admin, employee = identities(session, "patterns-main")
    outsider, outsider_employee = identities(session, "patterns-outsider")
    pin = seed_config(session, admin.tenant_id)
    enroll(client, admin, employee)
    enroll(client, outsider, outsider_employee)
    first, = add_work(session, employee, pin, ["text"])
    with session() as db:
        db.add_all(SubmissionRevision(submission_id=first, revision_number=i, status="final") for i in (1, 2))
        db.commit()
    run_pass(client, admin)
    seed = work_observation(client, admin, first)
    first_pattern = assess(client, admin, seed["id"])
    assert first_pattern["verification_state"] == "unverified"
    assert first_pattern["observed_case_count"] == 1
    assert assess(client, admin, seed["id"])["id"] == first_pattern["id"]
    assert client.get(f"{PATH}/patterns", headers=headers(employee)).status_code == 403
    assert client.post(f"{PATH}/patterns/{seed['id']}", headers=headers(outsider)).status_code == 404

    add_work(session, employee, pin, ["text"])
    run_pass(client, admin)
    assert visible(client, admin) == []
    supported = assess(client, admin, seed["id"])
    assert supported["verification_state"] == "supported"
    assert supported["observed_case_count"] == 2
    assert supported["revision"] == 2
    assert visible(client, admin)[0]["id"] == supported["id"]
    assert client.get(
        f"/api/organizational/inferences?entity_type={WORKFLOW_PATTERN_ENTITY_TYPE}", headers=headers(admin),
    ).json() == []
    with session() as db:
        prior = db.get(OrganizationalInference, first_pattern["id"])
        assert prior.currentness == "superseded"
        assert db.get(OrganizationalInference, supported["id"]).supersedes_inference_id == prior.id
        db.add(SubmissionRevision(submission_id=first, revision_number=3, status="final"))
        db.commit()
    assert visible(client, admin) == []
    run_pass(client, admin)
    refreshed = assess(client, admin, work_observation(client, admin, first)["id"])
    assert refreshed["observed_case_count"] == 2 and refreshed["revision"] == 3


def test_configured_review_discrepancy_and_opt_out_cleanup(fixture):
    client, session, _ = fixture
    admin, employee = identities(session, "patterns-discrepancy")
    pin = seed_config(session, admin.tenant_id)
    enroll(client, admin, employee)
    text_id, _ = add_work(session, employee, pin, ["text", "text"])
    run_pass(client, admin)
    supported = assess(client, admin, work_observation(client, admin, text_id)["id"])
    image_id, _ = add_work(session, employee, pin, ["image", "image"])
    run_pass(client, admin)
    assert [item["id"] for item in visible(client, admin)] == [supported["id"]]
    discrepancy = assess(client, admin, work_observation(client, admin, image_id)["id"])
    assert discrepancy["verification_state"] == "conflicting"
    assert discrepancy["review_modality_discrepancy"]
    assert discrepancy["observed_case_count"] == 2
    assert {item["id"] for item in visible(client, admin)} == {supported["id"], discrepancy["id"]}
    with session() as db:
        conflict = db.query(OrganizationalConflict).filter_by(inference_id=discrepancy["id"]).one()
        assert set(conflict.incompatible_source_ids) == {
            discrepancy["task_observation_id"], *discrepancy["work_observation_ids"],
        }
        db.get(Submission, image_id).status = "cancelled"
        db.commit()
    assert [item["id"] for item in visible(client, admin)] == [supported["id"]]
    run_pass(client, admin)
    with session() as db:
        assert db.get(OrganizationalInference, discrepancy["id"]).interpretation_json == {}
        assert not db.query(OrganizationalConflict).filter_by(inference_id=discrepancy["id"]).count()
    put_policy(client, admin, expected_version=1)
    assert client.get(f"{PATH}/patterns", headers=headers(admin)).status_code == 403
    assert client.post(f"{PATH}/purge-work", headers=headers(admin)).json()["complete"]
    with session() as db:
        assert db.get(OrganizationalInference, supported["id"]).currentness == "unavailable"
        assert db.query(func.count()).select_from(OrganizationalInferenceSource).filter_by(
            inference_id=supported["id"],
        ).scalar() == 1  # The non-work task observation remains eligible for provenance.
        assert db.get(Submission, text_id).status == "final"


def test_bounded_assessment_and_no_work_permission_by_default(fixture):
    client, session, _ = fixture
    admin, employee = identities(session, "patterns-bounded")
    pin = seed_config(session, admin.tenant_id)
    put_policy(client, admin)
    assert client.get(f"{PATH}/patterns", headers=headers(admin)).status_code == 403
    enroll(client, admin, employee, expected_version=1)
    work = add_work(session, employee, pin, ["text"] * 28)
    run_pass(client, admin)
    observation_id = UUID(work_observation(client, admin, work[0])["id"])

    def concurrent_assessment(_):
        with session() as db:
            return assess_pattern(db, admin, observation_id)

    with ThreadPoolExecutor(max_workers=2) as pool:
        result, replay = pool.map(concurrent_assessment, range(2))
    assert result["id"] == replay["id"]
    assert result["coverage_limited"]
    assert result["observed_case_count"] == 25
    assert len(set(result["work_observation_ids"])) == 25
