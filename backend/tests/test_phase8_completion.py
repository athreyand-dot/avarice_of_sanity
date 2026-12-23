from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from statistics import quantiles
from threading import Event
from time import perf_counter
from uuid import uuid4

import pytest
from sqlalchemy import event

from app import learning_routes
from app.feedback import LearningActor, clear_session_cache
from app.learning import active_scoped_policy, preferred_reference
from app.models import (
    Department, DepartmentMembership, DepartmentResourceGrant, Membership, PassiveGuidanceState,
    ReferenceChunk, ReferenceDocument, SubmissionRevision, User, utc_now,
)
from tests.test_phase65 import ingest, registered
from tests.test_phase66 import event as passive_event
from tests.test_phase71 import fixture, headers, identities, seed_config
from tests.test_phase72 import add_work, enroll
from tests.test_phase8_learning import (
    PATH, actor, assign, configure, document, reference_feedback, registered_task, send, validate,
)


def _promote_and_activate(client, admin, operator, approver, training_ids, make_holdouts):
    for eid in training_ids:
        assert validate(client, admin, eid)["validation"] == "eligible"
    cand = client.post(f"{PATH}/candidates", headers=headers(admin), json={"feedback_id": training_ids[0]})
    assert cand.status_code == 200, cand.text
    candidate = cand.json()
    holdout_ids = make_holdouts()
    for eid in holdout_ids:
        assert validate(client, operator, eid)["validation"] == "eligible"
    shadow = client.post(
        f"{PATH}/candidates/{candidate['id']}/submit-shadow",
        headers=headers(operator),
        json={"feedback_ids": holdout_ids},
    )
    assert shadow.status_code == 200 and shadow.json()["passed"], shadow.text
    approved = client.post(
        f"{PATH}/candidates/{candidate['id']}/approve",
        headers=headers(approver),
        json={"decision": "approve", "reason": "evidence_reviewed", "run_id": shadow.json()["id"]},
    )
    assert approved.status_code == 200, approved.text
    version = approved.json()
    activated = client.post(
        f"{PATH}/versions/{version['id']}/activate",
        headers=headers(admin),
        json={"expected_revision": 1, "rollout_percent": 100},
    )
    assert activated.status_code == 200 and activated.json()["state"] == "active", activated.text
    return candidate, shadow.json(), activated.json()


def test_host_feedback_attribution_rejects_ambiguous_conflicting_and_stale(fixture):
    client, sessions, _ = fixture
    admin, employee = identities(sessions, "host-attr")
    pin = seed_config(sessions, admin.tenant_id)
    ref_id = document(sessions, admin, "host-attr-ref")
    pin = registered_task(sessions, admin, pin[2], (ref_id,))
    assign(sessions, employee, pin[2])
    second = actor(sessions, admin, "host-attr-second", "user")
    holdout = actor(sessions, admin, "host-attr-holdout", "user")
    operator = actor(sessions, admin, "host-attr-operator", "admin")
    approver = actor(sessions, admin, "host-attr-approver", "admin")
    for p in (second, holdout):
        assign(sessions, p, pin[2])
    enroll(client, admin, employee, employee_ids=[p.user_id for p in (employee, second, holdout)])
    configure(client, admin)
    w1, = add_work(sessions, employee, pin, ["text"])
    w2, = add_work(sessions, second, pin, ["text"])
    h1, h2 = add_work(sessions, holdout, pin, ["text", "text"])
    t1 = send(client, employee, {"submission_id": w1, "kind": "guidance_preference", "preference_key": "host-attr-pref"})["id"]
    t2 = send(client, second, {"submission_id": w2, "kind": "guidance_preference", "preference_key": "host-attr-pref"})["id"]
    _promote_and_activate(
        client, admin, operator, approver, [t1, t2],
        lambda: [
            send(client, holdout, {"submission_id": h1, "kind": "guidance_preference", "preference_key": "host-attr-pref"})["id"],
            send(client, holdout, {"submission_id": h2, "kind": "guidance_preference", "preference_key": "host-attr-pref"})["id"],
        ],
    )

    _, _, integration = registered(client, {
        "admin_a": headers(admin), "marketing_a": headers(employee), "users_a": {"marketing": (employee.user_id,)},
    }, scopes=("work:ingest", "guidance:advisory", "guidance:passive", "readiness:validate"))
    envelope = {
        "version": "1", "work_id": "host-attr-work", "work_revision": "1", "operation_id": "review",
        "modality": "text", "content_text": "Synthetic work for host attribution", "task_definition_id": pin[0],
    }
    receipt = ingest(client, integration, envelope)
    opened = passive_event(client, integration, receipt, envelope, 1)
    assert opened["findings"], opened
    finding_id = opened["findings"][0]["finding_id"]

    # Out-of-order sequence is rejected
    stale_seq = client.post("/api/integrations/v1/host-feedback", headers=integration, json={
        "version": "1", "guidance_event_id": "evt-1", "sequence": 0, "ingestion_id": receipt,
        "work_id": envelope["work_id"], "work_revision": envelope["work_revision"],
        "operation_id": envelope["operation_id"], "finding_id": finding_id, "kind": "guidance_accepted",
    })
    assert stale_seq.status_code == 422

    # Stale timestamp (>24 hours old) is rejected
    old_ts = (utc_now() - timedelta(hours=25)).isoformat()
    stale_time = client.post("/api/integrations/v1/host-feedback", headers=integration, json={
        "version": "1", "guidance_event_id": "evt-1", "sequence": 1, "ingestion_id": receipt,
        "work_id": envelope["work_id"], "work_revision": envelope["work_revision"],
        "operation_id": envelope["operation_id"], "finding_id": finding_id, "kind": "guidance_accepted",
        "occurred_at": old_ts,
    })
    assert stale_time.status_code == 409

    # Valid attribution succeeds
    ok = client.post("/api/integrations/v1/host-feedback", headers=integration, json={
        "version": "1", "guidance_event_id": "evt-1", "sequence": 1, "ingestion_id": receipt,
        "work_id": envelope["work_id"], "work_revision": envelope["work_revision"],
        "operation_id": envelope["operation_id"], "finding_id": finding_id, "kind": "guidance_accepted",
    })
    assert ok.status_code == 200 and ok.json()["reused"] is False

    with sessions() as db:
        stream = db.query(PassiveGuidanceState).filter(
            PassiveGuidanceState.tenant_id == admin.tenant_id,
        ).first()
        assert stream is not None
        assert stream.state["sequence"] == 1

    # Conflicting kind on the same guidance event & finding is rejected
    conflict = client.post("/api/integrations/v1/host-feedback", headers=integration, json={
        "version": "1", "guidance_event_id": "evt-1", "sequence": 1, "ingestion_id": receipt,
        "work_id": envelope["work_id"], "work_revision": envelope["work_revision"],
        "operation_id": envelope["operation_id"], "finding_id": finding_id, "kind": "guidance_rejected",
    })
    assert conflict.status_code == 409

    if len(opened["findings"]) > 1:
        later_finding = next(row["finding_id"] for row in opened["findings"] if row["finding_id"] != finding_id)
        later = client.post("/api/integrations/v1/host-feedback", headers=integration, json={
            "version": "1", "guidance_event_id": "evt-1", "sequence": 2, "ingestion_id": receipt,
            "work_id": envelope["work_id"], "work_revision": envelope["work_revision"],
            "operation_id": envelope["operation_id"], "finding_id": later_finding, "kind": "guidance_dismissed",
        })
        assert later.status_code == 200
        replay_lower = client.post("/api/integrations/v1/host-feedback", headers=integration, json={
            "version": "1", "guidance_event_id": "evt-1", "sequence": 1, "ingestion_id": receipt,
            "work_id": envelope["work_id"], "work_revision": envelope["work_revision"],
            "operation_id": envelope["operation_id"], "finding_id": later_finding, "kind": "guidance_dismissed",
        })
        assert replay_lower.status_code == 409

    # Ambiguous employee subroles (2 subroles) are rejected server-side
    with sessions() as db:
        db.query(Membership).filter_by(tenant_id=admin.tenant_id, user_id=employee.user_id).one().subroles = [
            pin[2], "extra-role",
        ]
        db.commit()
    ambiguous = client.post("/api/integrations/v1/host-feedback", headers=integration, json={
        "version": "1", "guidance_event_id": "evt-1", "sequence": 2, "ingestion_id": receipt,
        "work_id": envelope["work_id"], "work_revision": envelope["work_revision"],
        "operation_id": envelope["operation_id"], "finding_id": finding_id, "kind": "guidance_dismissed",
    })
    assert ambiguous.status_code == 409


def test_extended_policy_families_and_passive_guidance_integration(fixture):
    client, sessions, _ = fixture
    admin, employee = identities(sessions, "ext-families")
    pin = seed_config(sessions, admin.tenant_id)
    ref_id = document(sessions, admin, "ext-ref")
    pin = registered_task(sessions, admin, pin[2], (ref_id,))
    second = actor(sessions, admin, "ext-second", "user")
    holdout = actor(sessions, admin, "ext-holdout", "user")
    operator = actor(sessions, admin, "ext-operator", "admin")
    approver = actor(sessions, admin, "ext-approver", "admin")
    for person in (employee, second, holdout):
        assign(sessions, person, pin[2])
    enroll(client, admin, employee, employee_ids=[p.user_id for p in (employee, second, holdout)])
    configure(client, admin)

    w1, = add_work(sessions, employee, pin, ["text"])
    w2, = add_work(sessions, second, pin, ["text"])
    h1, h2 = add_work(sessions, holdout, pin, ["text", "text"])

    # Observational-only feedback (guidance_accepted) cannot become a learning candidate
    obs_id = send(client, employee, {"submission_id": w1, "kind": "employee_correction"})["id"]
    assert validate(client, admin, obs_id)["validation"] == "observed"
    assert client.post(f"{PATH}/candidates", headers=headers(admin), json={"feedback_id": obs_id}).status_code == 422

    # Test clarification_policy, workflow_variant_preference, guidance_priority_policy, retrieval_query_template
    family_payloads = [
        ("clarification_reused", {"clarification_id": "clar-brand-voice-v1"}, "clarification_reuse"),
        ("workflow_correction", {"workflow_variant_id": "wf-editorial-check-v1"}, "workflow_variant"),
        ("guidance_preference", {"preference_key": "pref-concise-checklist-v1"}, "guidance_preference"),
        ("retrieval_query_improved", {"query_fingerprint": "b" * 64}, None),
    ]
    for kind, extra, expected_finding_field in family_payloads:
        t1 = send(client, employee, {"submission_id": w1, "kind": kind, **extra})["id"]
        t2 = send(client, second, {"submission_id": w2, "kind": kind, **extra})["id"]
        cand, run, ver = _promote_and_activate(
            client, admin, operator, approver, [t1, t2],
            lambda k=kind, ex=extra: [
                send(client, holdout, {"submission_id": h1, "kind": k, **ex})["id"],
                send(client, holdout, {"submission_id": h2, "kind": k, **ex})["id"],
            ],
        )
        assert run["metrics"]["precision"] == 1.0
        assert run["metrics"]["recall"] == 1.0
        assert run["metrics"]["false_learning_rate"] == 0.0

    # Verify passive guidance surfaces all 3 guidance findings with zero provider calls
    _, _, integration = registered(client, {
        "admin_a": headers(admin), "marketing_a": headers(employee), "users_a": {"marketing": (employee.user_id,)},
    }, scopes=("work:ingest", "guidance:advisory", "guidance:passive", "readiness:validate"))
    envelope = {
        "version": "1", "work_id": "ext-host-work", "work_revision": "1", "operation_id": "review",
        "modality": "text", "content_text": "Synthetic work for extended families", "task_definition_id": pin[0],
    }
    receipt = ingest(client, integration, envelope)
    opened = passive_event(client, integration, receipt, envelope, 1)
    assert opened["provider_calls"] == 0
    fields = {item["guidance"]["field"] for item in opened["findings"]}
    assert {"clarification_reuse", "workflow_variant", "guidance_preference"}.issubset(fields)

    # Verify retrieval_query_template is visible in /reference-guidance with 0 provider calls
    rg = client.post(f"{PATH}/reference-guidance", headers=headers(employee), json={
        "submission_id": w1, "query": "brand voice checklist",
    })
    assert rg.status_code == 200 and rg.json()["query_template_applied"] == "b" * 64
    assert rg.json()["provider_invocations"] == 0

    # Monitoring distinguishes missing outcome evidence from degradation
    mon = client.post(f"{PATH}/monitor", headers=headers(admin))
    assert mon.status_code == 200
    body = mon.json()
    assert body["checked"] == 4 and body["suspended"] == 0 and body["missing_outcome_evidence"] == 4


def test_scoped_adaptation_precedence_and_department_isolation(fixture):
    client, sessions, _ = fixture
    admin, employee = identities(sessions, "scope-prec")
    pin = seed_config(sessions, admin.tenant_id)
    second = actor(sessions, admin, "scope-second", "user")
    holdout = actor(sessions, admin, "scope-holdout", "user")
    operator = actor(sessions, admin, "scope-operator", "admin")
    approver = actor(sessions, admin, "scope-approver", "admin")
    with sessions() as db:
        dept = Department(tenant_id=admin.tenant_id, slug="mfg", name="Manufacturing", created_by_user_id=admin.user_id)
        db.add(dept)
        db.flush()
        dept_id = dept.id
        for p in (admin, employee, second, holdout, operator, approver):
            db.add(DepartmentMembership(
                tenant_id=admin.tenant_id, department_id=dept_id, user_id=p.user_id, created_by_user_id=admin.user_id,
            ))
        db.commit()
    for p in (employee, second, holdout):
        assign(sessions, p, pin[2])
    enroll(client, admin, employee, employee_ids=[p.user_id for p in (employee, second, holdout)])
    configure(client, admin)

    ref_base = document(sessions, admin, "base-ref")
    ref_dept = document(sessions, admin, "dept-ref")
    ref_indiv = document(sessions, admin, "indiv-ref")
    pin = registered_task(sessions, admin, pin[2], (ref_base, ref_dept, ref_indiv))
    w1, = add_work(sessions, employee, pin, ["text"])
    w2, = add_work(sessions, second, pin, ["text"])
    h1, h2 = add_work(sessions, holdout, pin, ["text", "text"])

    # Activate department-scoped policy preferring ref_dept over ref_base
    dt1 = send(client, employee, {
        **reference_feedback(w1, ref_dept), "adaptation_scope": "department", "adaptation_scope_id": str(dept_id),
    })["id"]
    dt2 = send(client, second, {
        **reference_feedback(w2, ref_dept), "adaptation_scope": "department", "adaptation_scope_id": str(dept_id),
    })["id"]
    _promote_and_activate(
        client, admin, operator, approver, [dt1, dt2],
        lambda: [
            send(client, holdout, {
                **reference_feedback(hw, rid, k), "adaptation_scope": "department", "adaptation_scope_id": str(dept_id),
            })["id"]
            for hw in (h1, h2) for rid, k in ((ref_dept, "reference_useful"), (ref_base, "reference_irrelevant"))
        ],
    )

    # Activate role-scoped policy preferring ref_indiv (role > department)
    w3, = add_work(sessions, employee, pin, ["text"])
    w4, = add_work(sessions, second, pin, ["text"])
    h3, h4 = add_work(sessions, holdout, pin, ["text", "text"])
    rt1 = send(client, employee, {
        **reference_feedback(w3, ref_indiv), "adaptation_scope": "role", "adaptation_scope_id": pin[2],
    })["id"]
    rt2 = send(client, second, {
        **reference_feedback(w4, ref_indiv), "adaptation_scope": "role", "adaptation_scope_id": pin[2],
    })["id"]
    _promote_and_activate(
        client, admin, operator, approver, [rt1, rt2],
        lambda: [
            send(client, holdout, {
                **reference_feedback(hw, rid, k), "adaptation_scope": "role", "adaptation_scope_id": pin[2],
            })["id"]
            for hw in (h3, h4) for rid, k in ((ref_indiv, "reference_useful"), (ref_dept, "reference_irrelevant"))
        ],
    )

    with sessions() as db:
        scope = {
            "task_id": pin[0], "task_version_id": pin[1], "role_id": pin[2],
            "modality": "text", "department_id": dept_id, "brand": None, "product_id": None,
        }
        # Role scope takes precedence over department scope
        pref = preferred_reference(db, LearningActor(db.get(User, employee.user_id), admin.tenant_id), scope)
        assert pref is not None and pref[0][0] == ref_indiv
        # Cross-department query is denied
        assert preferred_reference(
            db, LearningActor(db.get(User, employee.user_id), admin.tenant_id), {**scope, "department_id": 999999},
        ) is None


def test_performance_benchmark_scaling_and_concurrency(fixture):
    client, sessions, engine = fixture
    admin, employee = identities(sessions, "perf-scale")
    pin = seed_config(sessions, admin.tenant_id)
    second = actor(sessions, admin, "perf-second", "user")
    holdout = actor(sessions, admin, "perf-holdout", "user")
    operator = actor(sessions, admin, "perf-operator", "admin")
    approver = actor(sessions, admin, "perf-approver", "admin")
    for p in (employee, second, holdout):
        assign(sessions, p, pin[2])
    enroll(client, admin, employee, employee_ids=[p.user_id for p in (employee, second, holdout)])
    configure(client, admin)
    ref_base = document(sessions, admin, "perf-base")
    ref_pref = document(sessions, admin, "perf-pref")
    pin = registered_task(sessions, admin, pin[2], (ref_base, ref_pref))

    # Scale up to 10 training sources + 4 holdout labels
    works_e = add_work(sessions, employee, pin, ["text"] * 5)
    works_s = add_work(sessions, second, pin, ["text"] * 5)
    training_ids = [
        send(client, employee, reference_feedback(w, ref_pref))["id"] for w in works_e
    ] + [
        send(client, second, reference_feedback(w, ref_pref))["id"] for w in works_s
    ]
    h_works = add_work(sessions, holdout, pin, ["text", "text"])
    cand, _, _ = _promote_and_activate(
        client, admin, operator, approver, training_ids,
        lambda: [
            send(client, holdout, reference_feedback(hw, rid, k))["id"]
            for hw in h_works for rid, k in ((ref_pref, "reference_useful"), (ref_base, "reference_irrelevant"))
        ],
    )
    scope = cand["target"]["scope"]

    latencies_ms = []
    sql_counts = []
    for _ in range(15):
        statements = []

        def count(_c, _cur, stmt, _a, _ctx, _ex):
            statements.append(stmt)

        with sessions() as db:
            clear_session_cache(db)
            reader = LearningActor(db.get(User, employee.user_id), admin.tenant_id)
            event.listen(engine, "before_cursor_execute", count)
            t0 = perf_counter()
            try:
                res = preferred_reference(db, reader, scope)
                assert res is not None and res[0][0] == ref_pref
            finally:
                event.remove(engine, "before_cursor_execute", count)
            latencies_ms.append((perf_counter() - t0) * 1000.0)
            sql_counts.append(len(statements))

    p50, p95 = quantiles(latencies_ms, n=20)[9], quantiles(latencies_ms, n=20)[18]
    print(f"Phase 8 scaled (10 sources + 4 holdout): {sql_counts[0]} SQL statements, p50={p50:.1f}ms, p95={p95:.1f}ms")
    assert sql_counts[0] < 80

    # Concurrency check across threads
    def lookup_once(_):
        with sessions() as db:
            reader = LearningActor(db.get(User, employee.user_id), admin.tenant_id)
            res = preferred_reference(db, reader, scope)
            return res[0][0] if res else None

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lookup_once, range(8)))
    assert results == [ref_pref] * 8


@pytest.mark.parametrize("change", ["grant", "membership", "source_revision", "suspension"])
def test_reference_guidance_rechecks_active_ranking_before_delivery(fixture, monkeypatch, change):
    client, sessions, _ = fixture
    admin, employee = identities(sessions, "ranking-race")
    foreign, _ = identities(sessions, "ranking-foreign")
    pin = seed_config(sessions, admin.tenant_id)
    second = actor(sessions, admin, "ranking-race-second", "user")
    holdout = actor(sessions, admin, "ranking-race-holdout", "user")
    operator = actor(sessions, admin, "ranking-race-operator", "admin")
    approver = actor(sessions, admin, "ranking-race-approver", "admin")
    people = (admin, employee, second, holdout, operator, approver)
    for person in people:
        assign(sessions, person, pin[2])
    enroll(client, admin, employee, employee_ids=[p.user_id for p in (employee, second, holdout)])
    configure(client, admin)
    baseline = document(sessions, admin, "race-baseline")
    preferred = document(sessions, admin, "race-preferred")
    pin = registered_task(sessions, admin, pin[2], (baseline, preferred))
    with sessions() as db:
        editing = Department(tenant_id=admin.tenant_id, slug="race-edit", name="Editing", created_by_user_id=admin.user_id)
        archive = Department(tenant_id=admin.tenant_id, slug="race-archive", name="Archive", created_by_user_id=admin.user_id)
        db.add_all([editing, archive])
        db.flush()
        db.add_all([
            DepartmentMembership(
                tenant_id=admin.tenant_id, department_id=editing.id, user_id=person.user_id,
                created_by_user_id=admin.user_id,
            )
            for person in people
        ])
        db.get(ReferenceDocument, preferred).department_id = archive.id
        grant = DepartmentResourceGrant(
            tenant_id=admin.tenant_id, department_id=editing.id, reference_id=preferred,
            operations_json=["retrieve"], allowed_roles_json=[pin[2]], created_by_user_id=admin.user_id,
        )
        db.add(grant)
        db.add_all([
            ReferenceChunk(
                tenant_id=admin.tenant_id, reference_id=reference_id, document_version=1,
                chunk_index=0, chunk_text="Synthetic reference evidence", content_sha256="b" * 64,
            )
            for reference_id in (baseline, preferred)
        ])
        db.flush()
        grant_id = grant.id
        db.commit()

    source, work = add_work(sessions, employee, pin, ["text", "text"])
    other, = add_work(sessions, second, pin, ["text"])
    holdouts = add_work(sessions, holdout, pin, ["text", "text"])
    training = [
        send(client, person, reference_feedback(work_id, preferred))["id"]
        for person, work_id in ((employee, source), (second, other))
    ]
    _, _, version = _promote_and_activate(
        client, admin, operator, approver, training,
        lambda: [
            send(client, holdout, reference_feedback(work_id, identifier, label))["id"]
            for work_id in holdouts
            for identifier, label in ((preferred, "reference_useful"), (baseline, "reference_irrelevant"))
        ],
    )
    path = f"{PATH}/reference-guidance"
    payload = {"submission_id": work, "query": "Synthetic approved copy example reference evidence"}
    warm = client.post(path, headers=headers(employee), json=payload)
    assert warm.status_code == 200, warm.text
    assert warm.json()["references"][0]["reference_id"] == preferred
    assert warm.json()["provider_invocations"] == 0
    assert client.post(path, headers=headers(foreign), json=payload).status_code in {403, 404}

    ready, resume = Event(), Event()
    retrieve = learning_routes.retrieve_adaptively

    def pause_after_retrieval(*args, **kwargs):
        result = retrieve(*args, **kwargs)
        assert result.matches[0]["document"].id == preferred
        ready.set()
        assert resume.wait(15)
        return result

    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=1) as pool:
        patch.setattr(learning_routes, "retrieve_adaptively", pause_after_retrieval)
        pending = pool.submit(client.post, path, headers=headers(employee), json=payload)
        try:
            assert ready.wait(15)
            if change == "suspension":
                suspended = client.post(
                    f"{PATH}/versions/{version['id']}/suspend", headers=headers(admin),
                    json={"expected_revision": version["revision"]},
                )
                assert suspended.status_code == 200, suspended.text
            else:
                with sessions() as db:
                    if change == "grant":
                        grant = db.get(DepartmentResourceGrant, grant_id)
                        grant.is_active = False
                        grant.revision += 1
                    elif change == "membership":
                        membership = db.query(Membership).filter_by(tenant_id=admin.tenant_id, user_id=employee.user_id).one()
                        membership.subroles = ["unassigned"]
                    else:
                        db.add(SubmissionRevision(submission_id=source, revision_number=1, status="final"))
                    db.commit()
        finally:
            resume.set()
        blocked = pending.result(timeout=15)
    assert blocked.status_code == 409, blocked.text
    assert "references" not in blocked.json()
    retry = client.post(path, headers=headers(employee), json=payload)
    if change == "membership":
        assert retry.status_code == 404
    else:
        assert retry.status_code == 200, retry.text
        assert retry.json()["references"][0]["reference_id"] == baseline
        assert retry.json()["provider_invocations"] == 0


def test_host_feedback_immutability_retention_purge_and_policy_rollback(fixture):
    import pytest
    from app.learning import reset_restored_learning
    from app.models import HostFeedbackEvent

    client, sessions, _ = fixture
    admin, employee = identities(sessions, "host-ret")
    pin = seed_config(sessions, admin.tenant_id)
    ref_id = document(sessions, admin, "host-ret-ref")
    pin = registered_task(sessions, admin, pin[2], (ref_id,))
    assign(sessions, employee, pin[2])
    second = actor(sessions, admin, "host-ret-second", "user")
    holdout = actor(sessions, admin, "host-ret-holdout", "user")
    operator = actor(sessions, admin, "host-ret-operator", "admin")
    approver = actor(sessions, admin, "host-ret-approver", "admin")
    outside_admin = actor(sessions, admin, "host-ret-outside", "admin")
    with sessions() as db:
        dept = Department(tenant_id=admin.tenant_id, slug="acct", name="Accounting", created_by_user_id=admin.user_id)
        db.add(dept)
        db.flush()
        for p in (admin, employee, second, holdout, operator, approver):
            db.add(DepartmentMembership(
                tenant_id=admin.tenant_id, department_id=dept.id, user_id=p.user_id, created_by_user_id=admin.user_id,
            ))
        db.commit()
    for p in (second, holdout):
        assign(sessions, p, pin[2])
    enroll(client, admin, employee, employee_ids=[p.user_id for p in (employee, second, holdout)])
    configure(client, admin)

    w1, = add_work(sessions, employee, pin, ["text"])
    w2, = add_work(sessions, second, pin, ["text"])
    h1, h2 = add_work(sessions, holdout, pin, ["text", "text"])
    t1 = send(client, employee, {"submission_id": w1, "kind": "guidance_preference", "preference_key": "pref-v1"})["id"]
    t2 = send(client, second, {"submission_id": w2, "kind": "guidance_preference", "preference_key": "pref-v1"})["id"]
    _, _, ver1 = _promote_and_activate(
        client, admin, operator, approver, [t1, t2],
        lambda: [
            send(client, holdout, {"submission_id": h1, "kind": "guidance_preference", "preference_key": "pref-v1"})["id"],
            send(client, holdout, {"submission_id": h2, "kind": "guidance_preference", "preference_key": "pref-v1"})["id"],
        ],
    )

    _, _, integration = registered(client, {
        "admin_a": headers(admin), "marketing_a": headers(employee), "users_a": {"marketing": (employee.user_id,)},
    }, scopes=("work:ingest", "guidance:advisory", "guidance:passive", "readiness:validate"))
    envelope = {
        "version": "1", "work_id": "host-ret-work", "work_revision": "1", "operation_id": "review",
        "modality": "text", "content_text": "Synthetic work for host retention", "task_definition_id": pin[0],
    }
    receipt = ingest(client, integration, envelope)
    opened = passive_event(client, integration, receipt, envelope, 1)
    finding = next(f for f in opened["findings"] if f["guidance"]["field"] == "guidance_preference")
    hf = client.post("/api/integrations/v1/host-feedback", headers=integration, json={
        "version": "1", "guidance_event_id": "evt-1", "sequence": 1, "ingestion_id": receipt,
        "work_id": envelope["work_id"], "work_revision": envelope["work_revision"],
        "operation_id": envelope["operation_id"], "finding_id": finding["finding_id"], "kind": "guidance_accepted",
    })
    assert hf.status_code == 200, hf.text
    hf_id = hf.json()["feedback_id"]

    # Department-isolated host-feedback listing
    assert len(client.get(f"{PATH}/host-feedback", headers=headers(admin)).json()["items"]) == 1
    assert client.get(f"{PATH}/host-feedback", headers=headers(outside_admin)).json()["items"] == []

    # HostFeedbackEvent immutability guard
    with sessions() as db:
        row = db.get(HostFeedbackEvent, hf_id)
        row.kind = "guidance_rejected"
        with pytest.raises(ValueError, match="immutable"):
            db.commit()
        db.rollback()

    # Suspending active guidance_priority_policy resolves the passive finding with 0 provider calls
    susp = client.post(
        f"{PATH}/versions/{ver1['id']}/suspend", headers=headers(admin),
        json={"expected_revision": 2, "rollout_percent": 100},
    )
    assert susp.status_code == 200 and susp.json()["state"] == "suspended"
    resolved = passive_event(client, integration, receipt, envelope, 2)
    assert resolved["provider_calls"] == 0
    assert any(f["finding_id"] == finding["finding_id"] and f["state"] == "resolved" for f in resolved["findings"])

    # Reactivate then verify purge when policy is disabled removes HostFeedbackEvent
    react = client.post(
        f"{PATH}/versions/{ver1['id']}/activate", headers=headers(admin),
        json={"expected_revision": 3, "rollout_percent": 100},
    )
    assert react.status_code == 200 and react.json()["state"] == "active"
    configure(client, admin, expected_revision=1, enabled=False)
    assert client.get(f"{PATH}/host-feedback", headers=headers(admin)).json()["items"] == []
    purged = client.post(f"{PATH}/purge", headers=headers(admin)).json()
    assert purged["host_removed"] == 1
    with sessions() as db:
        assert db.query(HostFeedbackEvent).count() == 0
        reset_restored_learning(db)


def test_host_feedback_preserves_integration_retry_after(fixture, monkeypatch):
    client, _, _ = fixture
    monkeypatch.setattr("app.external_applications._budget.allow", lambda _peer: False)

    response = client.post("/api/integrations/v1/host-feedback", json={
        "version": "1", "guidance_event_id": "evt-1", "sequence": 1,
        "ingestion_id": str(uuid4()), "work_id": "synthetic-work", "work_revision": "r1",
        "operation_id": "review", "finding_id": "a" * 64, "kind": "guidance_accepted",
    })

    assert response.status_code == 429
    assert response.headers.get("Retry-After") == "60"
    assert response.json()["error"] == "rate_limited"
