from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
import sqlite3
from time import perf_counter
from uuid import uuid4

import pytest
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker

from app.database import create_database_engine
from app.feedback import LearningActor
from app.learning import preferred_reference, reset_restored_learning
from app.learning_models import FeedbackEvent, LearningCandidate, LearningVersion
from app.models import (
    AuditLog, AuthSession, Department, DepartmentMembership, EvaluationEvent, EvaluationManagerReview, Membership,
    ReferenceChunk, ReferenceDocument, RubricVersion, SubmissionRevision, TaskDefinition, TaskDefinitionVersion,
    TaskVersionReference, TaskVersionRole, User, utc_now,
)
from app.reference_embeddings import EMBEDDING_DIMENSIONS, EmbeddingUnavailable
from app.reference_retrieval import retrieve_reference_chunks
from app.workflow_discovery import reset_restored_work_discovery
from tests.test_phase71 import fixture, headers, identities, put_policy, seed_config
from tests.test_phase72 import add_work, enroll
from tests.test_phase65 import ingest, registered
from tests.test_phase66 import event as passive_event


PATH = "/api/learning"


def actor(sessions, admin, name, role):
    with sessions() as db:
        user = User(tenant_id=admin.tenant_id, email=f"{name}@example.test", username=name, password_hash="test")
        db.add(user)
        db.flush()
        jti = str(uuid4())
        db.add_all([
            Membership(tenant_id=admin.tenant_id, user_id=user.id, role=role),
            AuthSession(user_id=user.id, jti=jti, expires_at=utc_now() + timedelta(hours=2)),
        ])
        db.commit()
        return type(admin)(user.id, jti, admin.tenant_id)


def assign(sessions, principal, role):
    with sessions() as db:
        db.query(Membership).filter_by(tenant_id=principal.tenant_id, user_id=principal.user_id).one().subroles = [role]
        db.commit()


def configure(client, admin, **changes):
    data = {
        "expected_revision": 0, "enabled": True, "notice_version": "feedback-v1", "notice_delivered": True,
        "retention_days": 5, "minimum_cases": 2, "minimum_holdout": 2, **changes,
    }
    response = client.put(f"{PATH}/policy", json=data, headers=headers(admin))
    assert response.status_code == 200, response.text


def document(sessions, admin, slug):
    with sessions() as db:
        row = ReferenceDocument(
            tenant_id=admin.tenant_id, slug=slug, title=slug, approval_status="approved", version=1,
            category="approved_copy", subrole="all", markdown_content="Synthetic reference evidence",
            created_by_user_id=admin.user_id, updated_by_user_id=admin.user_id,
        )
        db.add(row)
        db.flush()
        identifier = row.id
        db.commit()
    return identifier


def registered_task(sessions, admin, role, references):
    with sessions() as db:
        task = TaskDefinition(id=str(uuid4()), tenant_id=admin.tenant_id, scope="tenant", key="learning-advisory")
        db.add(task)
        db.flush()
        version = TaskDefinitionVersion(
            task_definition_id=task.id, version=1, name="Review work", is_current=True, is_published=True,
        )
        db.add(version)
        db.flush()
        db.add(TaskVersionRole(task_version_id=version.id, professional_role_id=role))
        db.add_all(TaskVersionReference(
            task_version_id=version.id, tenant_id=admin.tenant_id, reference_id=reference_id, reference_version=1,
        ) for reference_id in references)
        pin = (task.id, version.id, role)
        db.commit()
        return pin


def send(client, who, payload, status_code=200):
    response = client.post(f"{PATH}/feedback", headers=headers(who), json=payload)
    assert response.status_code == status_code, response.text
    return response.json()


def validate(client, reviewer, event_id, status_code=200, decision="confirm"):
    response = client.post(f"{PATH}/feedback/{event_id}/validate", headers=headers(reviewer), json={"decision": decision})
    assert response.status_code == status_code, response.text
    return response.json()


def reference_feedback(work, reference, kind="reference_useful"):
    return {"submission_id": work, "kind": kind, "reference_id": reference, "reference_version": 1}


def test_keyword_retrieval_batches_reads_and_indexes_only_missing_current_chunks(fixture, monkeypatch):
    _, sessions, engine = fixture
    admin, employee = identities(sessions, "batched-reference")
    _, _, role = seed_config(sessions, admin.tenant_id)
    assign(sessions, employee, role)
    indexed_ids = {document(sessions, admin, f"indexed-{i}") for i in range(12)}
    legacy_id = document(sessions, admin, "legacy")
    with sessions() as db:
        db.add_all([
            ReferenceChunk(
                tenant_id=admin.tenant_id, reference_id=reference_id,
                document_version=1 if reference_id in indexed_ids else 0, chunk_index=0,
                chunk_text="Synthetic reference evidence", content_sha256="a" * 64,
            )
            for reference_id in indexed_ids | {legacy_id}
        ])
        db.commit()

    def count_select(_conn, _cursor, statement, _params, _context, _many):
        if statement.strip().lower().startswith("select"):
            selects.append(" ".join(statement.lower().split()))

    def unexpected_embedding(_query):
        pytest.fail("A keyword-only corpus should never need a query embedding")

    selects = []
    retrieval_args = dict(
        tenant_id=admin.tenant_id, subrole=role, query_text="Synthetic reference evidence",
        requesting_user_id=employee.user_id,
    )
    with sessions() as db, monkeypatch.context() as keyword_only:
        keyword_only.setattr("app.reference_retrieval.embed_query", unexpected_embedding)
        event.listen(engine, "before_cursor_execute", count_select)
        try:
            result = retrieve_reference_chunks(db, **retrieval_args, reference_ids=indexed_ids)
        finally:
            event.remove(engine, "before_cursor_execute", count_select)
        assert result and all(item["search_type"] == "keyword" for item in result)
        assert sum("from memberships " in sql for sql in selects) == 1
        assert sum("from department_memberships " in sql for sql in selects) == 1
        assert sum("from reference_chunks " in sql for sql in selects) == 1
        db.flush()
        assert {
            (row.resource_id, row.outcome, row.actor_role)
            for row in db.query(AuditLog).filter_by(action="resource_authorization_decision")
        } == {(str(identifier), "success", "user") for identifier in indexed_ids}

    vector = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)
    monkeypatch.setattr("app.reference_embeddings.embed_passages", lambda passages: [vector] * len(passages))
    monkeypatch.setattr("app.reference_retrieval.embed_query", lambda _query: vector)
    with sessions() as db:
        result = retrieve_reference_chunks(db, **retrieval_args, reference_ids={legacy_id})
        assert result[0]["chunk"].document_version == 1
        assert result[0]["search_type"] == "vector"
        assert {row.document_version for row in db.query(ReferenceChunk).filter_by(reference_id=legacy_id)} == {0, 1}


def test_feedback_authority_replay_revision_and_retention(fixture):
    client, sessions, _ = fixture
    admin, employee = identities(sessions, "feedback-auth")
    other, _ = identities(sessions, "feedback-foreign")
    pin = seed_config(sessions, admin.tenant_id)
    assign(sessions, employee, pin[2])
    work, = add_work(sessions, employee, pin, ["text"])
    reference = document(sessions, admin, "feedback-reference")
    payload = reference_feedback(work, reference)
    send(client, employee, payload, 403)
    enroll(client, admin, employee)
    configure(client, admin)
    send(client, other, payload, 403)
    send(client, employee, {**payload, "raw_content": "untrusted"}, 422)
    send(client, employee, {**payload, "reference_version": 2}, 404)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: send(client, employee, payload), range(2)))
    assert results[0]["id"] == results[1]["id"] and sorted(row["reused"] for row in results) == [False, True]
    assert all(row["provider_invocations"] == 0 for row in results)
    assert validate(client, employee, results[0]["id"], 403)
    assert validate(client, admin, results[0]["id"])["validation"] == "eligible"
    assert client.get(f"{PATH}/feedback/{results[0]['id']}", headers=headers(other)).status_code == 403
    with sessions() as db:
        db.add(SubmissionRevision(submission_id=work, revision_number=1, status="final"))
        db.commit()
    assert client.get(f"{PATH}/feedback/{results[0]['id']}", headers=headers(admin)).status_code == 404
    assert client.post(f"{PATH}/purge", headers=headers(admin)).json()["removed"] == 1
    assert client.get(f"{PATH}/feedback", headers=headers(admin)).json()["items"] == []


def test_independent_learning_shadow_activation_and_source_revocation(fixture, tmp_path, monkeypatch):
    client, sessions, engine = fixture
    admin, employee = identities(sessions, "feedback-lifecycle")
    pin = seed_config(sessions, admin.tenant_id)
    second = actor(sessions, admin, "learning-second", "user")
    holdout = actor(sessions, admin, "learning-holdout", "user")
    next_holdout = actor(sessions, admin, "learning-next-holdout", "user")
    operator = actor(sessions, admin, "learning-operator", "admin")
    next_reviewer = actor(sessions, admin, "learning-next-reviewer", "admin")
    approver = actor(sessions, admin, "learning-approver", "admin")
    for person in (employee, second, holdout, next_holdout):
        assign(sessions, person, pin[2])
    enroll(client, admin, employee, employee_ids=[person.user_id for person in (employee, second, holdout, next_holdout)])
    configure(client, admin)
    baseline_id = document(sessions, admin, "baseline-reference")
    preferred_id = document(sessions, admin, "preferred-reference")
    pin = registered_task(sessions, admin, pin[2], (baseline_id, preferred_id))
    first, = add_work(sessions, employee, pin, ["text"])
    other, = add_work(sessions, second, pin, ["text"])
    training = [
        send(client, who, reference_feedback(work, preferred_id))["id"]
        for who, work in ((employee, first), (second, other))
    ]
    assert client.post(f"{PATH}/candidates", headers=headers(admin), json={"feedback_id": training[0]}).status_code == 422
    for identifier in training:
        validate(client, admin, identifier)
    response = client.post(f"{PATH}/candidates", headers=headers(admin), json={"feedback_id": training[0]})
    assert response.status_code == 200, response.text
    candidate = response.json()
    assert candidate["target"]["source_count"] == 2
    assert client.post(f"{PATH}/candidates", headers=headers(admin), json={"feedback_id": training[0]}).json() == candidate
    assert client.post(
        f"{PATH}/candidates/{candidate['id']}/approve", headers=headers(approver),
        json={"decision": "approve", "reason": "evidence_reviewed"},
    ).status_code == 422
    scope = candidate["target"]["scope"]
    with sessions() as db:
        assert preferred_reference(db, LearningActor(db.get(User, employee.user_id), admin.tenant_id), scope) is None

    holdout_cases = add_work(sessions, holdout, pin, ["text", "text"])
    labels = []
    for work in holdout_cases:
        for ref_id, kind in ((preferred_id, "reference_useful"), (baseline_id, "reference_irrelevant")):
            identifier = send(client, holdout, reference_feedback(work, ref_id, kind))["id"]
            validate(client, operator, identifier)
            labels.append(identifier)
    shadow_path = f"{PATH}/candidates/{candidate['id']}/submit-shadow"
    assert client.post(shadow_path, headers=headers(operator), json={"feedback_ids": training * 2}).status_code == 422
    response = client.post(shadow_path, headers=headers(operator), json={"feedback_ids": labels})
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["passed"] and run["metrics"]["baseline_hits"] == 0 and run["metrics"]["candidate_hits"] == 2
    request = {"decision": "approve", "reason": "evidence_reviewed", "run_id": run["id"]}
    assert client.post(f"{PATH}/candidates/{candidate['id']}/approve", headers=headers(operator), json=request).status_code == 403
    response = client.post(f"{PATH}/candidates/{candidate['id']}/approve", headers=headers(approver), json=request)
    assert response.status_code == 200, response.text
    version = response.json()
    activation = f"{PATH}/versions/{version['id']}/activate"
    assert client.post(activation, headers=headers(admin), json={"expected_revision": 1}).json()["state"] == "active"
    assert client.post(activation, headers=headers(admin), json={"expected_revision": 1}).status_code == 409
    _, _, integration = registered(client, {
        "admin_a": headers(admin), "marketing_a": headers(employee), "users_a": {"marketing": (employee.user_id,)},
    }, scopes=("work:ingest", "guidance:advisory", "guidance:passive", "readiness:validate"))
    envelope = {
        "version": "1", "work_id": "learning-host-work", "work_revision": "1", "operation_id": "review",
        "modality": "text", "content_text": "Synthetic work for the approved task", "task_definition_id": pin[0],
    }
    receipt = ingest(client, integration, envelope)
    opened = passive_event(client, integration, receipt, envelope, 1)
    finding = next(item for item in opened["findings"] if item["guidance"]["field"] == "approved_reference")
    assert finding["state"] == "new" and opened["provider_calls"] == 0
    host_feedback = client.post(
        "/api/integrations/v1/host-feedback",
        headers=integration,
        json={
            "version": "1", "guidance_event_id": "evt-1",
            "sequence": 1, "ingestion_id": receipt,
            "work_id": envelope["work_id"], "work_revision": envelope["work_revision"],
            "operation_id": envelope["operation_id"], "finding_id": finding["finding_id"],
            "kind": "guidance_accepted",
        },
    )
    assert host_feedback.status_code == 200, host_feedback.text
    assert host_feedback.json()["reused"] is False
    replay = client.post(
        "/api/integrations/v1/host-feedback",
        headers=integration,
        json={
            "version": "1", "guidance_event_id": "evt-1",
            "sequence": 1, "ingestion_id": receipt,
            "work_id": envelope["work_id"], "work_revision": envelope["work_revision"],
            "operation_id": envelope["operation_id"], "finding_id": finding["finding_id"],
            "kind": "guidance_accepted",
        },
    )
    assert replay.status_code == 200 and replay.json()["reused"] is True
    assert "preferred-reference (version 1)" in finding["guidance"]["recommendation"]
    quiet = passive_event(client, integration, receipt, envelope, 2)
    assert quiet["delivery"] == "silent"
    statements = []

    def count(_connection, _cursor, statement, _args, _context, _executemany):
        statements.append(statement)

    with sessions() as db:
        reader = LearningActor(db.get(User, employee.user_id), admin.tenant_id)
        event.listen(engine, "before_cursor_execute", count)
        start = perf_counter()
        try:
            assert preferred_reference(db, reader, scope)[0] == (preferred_id, 1)
        finally:
            event.remove(engine, "before_cursor_execute", count)
        print(f"Phase 8 active lookup: {len(statements)} SQL statements, {(perf_counter() - start) * 1000:.1f} ms")
        assert preferred_reference(db, reader, {**scope, "brand": "wrong"}) is None
        assert preferred_reference(db, reader, {**scope, "product_id": 999}) is None
        for identifier in (baseline_id, preferred_id):
            db.add(ReferenceChunk(
                tenant_id=admin.tenant_id, reference_id=identifier, document_version=1, chunk_index=0,
                chunk_text="Independent synthetic reference example", content_sha256="a" * 64,
            ))
        db.commit()

        def offline_embedding(_query):
            raise EmbeddingUnavailable("synthetic local keyword ranking")

        monkeypatch.setattr("app.reference_retrieval.embed_query", offline_embedding)
        args = {
            "tenant_id": admin.tenant_id, "subrole": pin[2], "query_text": "synthetic reference",
            "categories": {"approved_copy"}, "requesting_user_id": employee.user_id, "max_results": 2,
        }
        baseline = retrieve_reference_chunks(db, **args)
        learned = retrieve_reference_chunks(db, **args, preferred_reference_id=preferred_id)
        assert [item["document"].id for item in baseline] == [baseline_id, preferred_id]
        assert [item["document"].id for item in learned] == [preferred_id, baseline_id]
        db.commit()

    query = {"submission_id": first, "query": "Use a synthetic reference example for this draft."}
    result = client.post(f"{PATH}/reference-guidance", headers=headers(employee), json=query)
    assert result.status_code == 200, result.text
    assert result.json()["references"][0]["reference_id"] == preferred_id
    assert result.json()["provider_invocations"] == 0
    assert client.post(f"{PATH}/reference-guidance", headers=headers(second), json=query).status_code == 404

    backup = tmp_path / "kalai-disposable-phase8-restored.db"
    with closing(sqlite3.connect(engine.url.database)) as source, closing(sqlite3.connect(backup)) as target:
        source.backup(target)
    restored = create_database_engine(f"sqlite:///{backup.as_posix()}")
    try:
        with sessionmaker(restored)() as db:
            assert db.query(LearningVersion).filter_by(state="active").count() == 1
            assert reset_restored_learning(db)["feedback_removed"] == 6
            reset_restored_work_discovery(db)
            assert db.query(FeedbackEvent).count() == db.query(LearningVersion).count() == 0
            assert preferred_reference(db, LearningActor(db.get(User, employee.user_id), admin.tenant_id), scope) is None
    finally:
        restored.dispose()

    # A second independently evaluated source revision can replace the active version,
    # and rollback must restore the previous known-good policy with a fresh revision.
    replacement_work, = add_work(sessions, employee, pin, ["text"])
    replacement_event = send(client, employee, reference_feedback(replacement_work, preferred_id))["id"]
    validate(client, admin, replacement_event)
    response = client.post(
        f"{PATH}/candidates", headers=headers(admin), json={"feedback_id": replacement_event},
    )
    assert response.status_code == 200, response.text
    replacement = response.json()
    assert replacement["id"] != candidate["id"]
    assert client.post(
        f"{PATH}/versions/{version['id']}/rollback", headers=headers(admin), json={"expected_revision": 2},
    ).status_code == 409
    next_labels = []
    for work in add_work(sessions, next_holdout, pin, ["text", "text"]):
        for ref_id, kind in ((preferred_id, "reference_useful"), (baseline_id, "reference_irrelevant")):
            identifier = send(client, next_holdout, reference_feedback(work, ref_id, kind))["id"]
            validate(client, next_reviewer, identifier)
            next_labels.append(identifier)
    shadow = client.post(
        f"{PATH}/candidates/{replacement['id']}/submit-shadow", headers=headers(next_reviewer),
        json={"feedback_ids": next_labels},
    )
    assert shadow.status_code == 200 and shadow.json()["passed"], shadow.text
    response = client.post(
        f"{PATH}/candidates/{replacement['id']}/approve", headers=headers(approver),
        json={**request, "run_id": shadow.json()["id"]},
    )
    assert response.status_code == 200, response.text
    next_version = response.json()
    assert client.post(
        f"{PATH}/versions/{next_version['id']}/activate", headers=headers(admin),
        json={"expected_revision": 1, "rollout_percent": 20},
    ).json()["state"] == "active"
    response = client.post(
        f"{PATH}/versions/{version['id']}/rollback", headers=headers(admin), json={"expected_revision": 3},
    )
    assert response.status_code == 200 and response.json()["state"] == "active", response.text

    with sessions() as db:
        reader = LearningActor(db.get(User, employee.user_id), admin.tenant_id)
        db.get(ReferenceDocument, preferred_id).approval_status = "pending"
        db.commit()
        assert preferred_reference(db, reader, scope) is None
    assert client.post(f"{PATH}/monitor", headers=headers(admin)).json()["suspended"] == 1
    revoked = passive_event(client, integration, receipt, envelope, 3)
    assert any(row["finding_id"] == finding["finding_id"] and row["state"] == "resolved" for row in revoked["findings"])
    assert revoked["provider_calls"] == 0
    with sessions() as db:
        assert set(reset_restored_learning(db)) == {"learning_policies_disabled", "feedback_removed"}
        assert db.query(FeedbackEvent).count() == db.query(LearningCandidate).count() == db.query(LearningVersion).count() == 0
    assert client.get(f"{PATH}/policy", headers=headers(admin)).json()["enabled"] is False


def test_lookalike_and_contradictory_feedback_cannot_promote(fixture):
    client, sessions, _ = fixture
    admin, employee = identities(sessions, "feedback-conflict")
    pin = seed_config(sessions, admin.tenant_id)
    assign(sessions, employee, pin[2])
    enroll(client, admin, employee)
    configure(client, admin)
    work, = add_work(sessions, employee, pin, ["text"])
    ref_id = document(sessions, admin, "contradictory-reference")
    favorable = send(client, employee, reference_feedback(work, ref_id))["id"]
    unfavorable = send(client, employee, reference_feedback(work, ref_id, "reference_irrelevant"))["id"]
    for identifier in (favorable, unfavorable):
        validate(client, admin, identifier)
    response = client.post(f"{PATH}/candidates", headers=headers(admin), json={"feedback_id": favorable})
    assert response.status_code == 409
    put_policy(client, admin, expected_version=1, enabled=False)
    assert client.post(f"{PATH}/purge", headers=headers(admin)).json()["removed"] == 2


def test_manager_corrections_preserve_formal_attribution_and_department_scope(fixture):
    client, sessions, _ = fixture
    admin, employee = identities(sessions, "feedback-manager")
    pin = seed_config(sessions, admin.tenant_id)
    validator = actor(sessions, admin, "feedback-manager-validator", "admin")
    outside = actor(sessions, admin, "feedback-manager-outside", "admin")
    assign(sessions, employee, pin[2])
    enroll(client, admin, employee)
    configure(client, admin)
    first, second = add_work(sessions, employee, pin, ["text", "text"])
    ids = []
    with sessions() as db:
        department = Department(tenant_id=admin.tenant_id, slug="editing", name="Editing", created_by_user_id=admin.user_id)
        rubric = RubricVersion(tenant_id=admin.tenant_id, version="feedback-fixture", subrole=pin[2])
        db.add_all([department, rubric])
        db.flush()
        db.add_all(DepartmentMembership(
            tenant_id=admin.tenant_id, department_id=department.id, user_id=person.user_id, created_by_user_id=admin.user_id,
        ) for person in (admin, validator, employee))
        for work in (first, second):
            evaluation = EvaluationEvent(
                tenant_id=admin.tenant_id, user_id=employee.user_id, submission_id=work, rubric_version_id=rubric.id,
                subrole=pin[2], result_json={"criteria": [{"criterion_key": "deliverable"}]}, provider="none",
                model="synthetic", content_sha256="a" * 64,
                task_snapshot={"task_definition_id": pin[0], "task_version_id": pin[1], "performing_role_id": pin[2]},
            )
            db.add(evaluation)
            db.flush()
            review = EvaluationManagerReview(
                tenant_id=admin.tenant_id, reviewer_user_id=admin.user_id, evaluation_event_id=evaluation.id,
                review_json={"feedback_corrections": [{"criterion_key": "deliverable", "feedback": "Keep private review text out"}]},
            )
            db.add(review)
            db.flush()
            ids.append((evaluation.id, review.id))
        db.commit()
    events = []
    for work, (evaluation_id, review_id) in zip((first, second), ids):
        payload = {"submission_id": work, "evaluation_id": evaluation_id, "manager_review_id": review_id,
                   "kind": "manager_correction"}
        send(client, outside, payload, 404)
        send(client, admin, {**payload, "submission_id": second if work == first else first}, 404)
        identifier = send(client, admin, payload)["id"]
        events.append(identifier)
        validate(client, outside, identifier, 404)
        assert validate(client, validator, identifier)["validation"] == "observed"
    drill = client.post(f"{PATH}/patterns/{events[0]}", headers=headers(validator))
    assert drill.status_code == 200, drill.text
    pattern, = drill.json()["patterns"]
    assert pattern["independent_cases"] == 2 and pattern["state"] == "observed_recurring_correction"
    assert "private review text" not in client.get(f"{PATH}/feedback", headers=headers(validator)).text
    with sessions() as db:
        stored = db.get(FeedbackEvent, events[0])
        stored.kind = "different"
        with pytest.raises(ValueError, match="immutable"):
            db.commit()
        db.rollback()
        assert db.get(EvaluationEvent, ids[0][0]).result_json == {"criteria": [{"criterion_key": "deliverable"}]}
