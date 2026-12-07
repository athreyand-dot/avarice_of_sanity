from uuid import uuid4

from app.models import (
    ConfigurationProposal, Membership, OnboardingSession, OrganizationalGroundingOperation, ProposalReviewDecision,
    PublicationEntityMapping, PublicationOperation, SubmissionRevision,
    Submission, TaskDefinition, TaskDefinitionVersion, TaskVersionRole, UploadedFile,
)
from tests.test_phase71 import PATH, fixture, headers, identities, run_pass, seed_config
from tests.test_phase72 import add_work, enroll, work_observation


def read(client, admin, observation):
    response = client.get(f"{PATH}/context/{observation['id']}", headers=headers(admin))
    assert response.status_code == 200, response.text
    return response.json()


def alternate(session, tenant_id, role):
    with session() as db:
        task = TaskDefinition(id=str(uuid4()), tenant_id=tenant_id, scope="tenant", key="alternate")
        db.add(task)
        db.flush()
        version = TaskDefinitionVersion(
            task_definition_id=task.id, name="Alternate", version=1, is_current=True, is_published=True,
        )
        db.add(version)
        db.flush()
        db.add(TaskVersionRole(task_version_id=version.id, professional_role_id=role))
        db.commit()


def test_recognition_needs_both_current_configuration_and_independent_support(fixture):
    client, session, _ = fixture
    admin, employee = identities(session, "recognition")
    other, other_employee = identities(session, "recognition-other")
    pin = seed_config(session, admin.tenant_id)
    enroll(client, admin, employee)
    enroll(client, other, other_employee)
    foreign_pin = seed_config(session, other.tenant_id)
    single, = add_work(session, employee, pin, ["text"])
    unbound, = add_work(session, employee, (None, None, pin[2]), ["text"])
    run_pass(client, admin)
    observation = work_observation(client, admin, unbound)
    initial = read(client, admin, observation)
    assert initial["recognition"] == "insufficient"
    assert initial["verification"]["clarification"] == read(client, admin, observation)["verification"]["clarification"]
    assert read(client, admin, work_observation(client, admin, single))["recognition"] == "explicit"
    assert client.get(f"{PATH}/context/{observation['id']}", headers=headers(other)).status_code == 404
    add_work(session, employee, pin, ["text"])
    restricted, = add_work(session, employee, (*foreign_pin[:2], pin[2]), ["text"])
    run_pass(client, admin)
    shortlist = read(client, admin, observation)
    assert shortlist["recognition"] == "shortlist"
    assert shortlist["verification"]["clarification"]
    assert shortlist["responsibilities"] == []
    assert shortlist["provider_invocations"] == 0
    restricted_observation = work_observation(client, admin, restricted)
    assert restricted_observation["fact"]["task_id"] is None
    assert read(client, admin, restricted_observation)["recognition"] == "conflicting"
    alternate(session, admin.tenant_id, pin[2])
    assert read(client, admin, observation)["recognition"] == "ambiguous"
    run_pass(client, admin)
    result = read(client, admin, observation)
    assert len(result["candidates"]) == 2
    assert result["recognition"] == "ambiguous"


def test_topology_and_exact_claim_verification_with_independent_variants(fixture):
    client, session, _ = fixture
    admin, employee = identities(session, "context-topology")
    pin = seed_config(session, admin.tenant_id)
    enroll(client, admin, employee)
    with session() as db:
        version = db.get(TaskDefinitionVersion, pin[1])
        version.review_work_types_json = ["text", "image"]
        version.input_schema_json = [
            {"key": "detail", "label": "Detail", "type": "short_text", "required": True},
            {"key": "note", "label": "Note", "type": "short_text", "required": False},
            {"key": "code", "label": "Code", "type": "short_text", "required": False},
        ]
        version.prerequisites_json = [{"kind": "required_field", "field_key": "code"}]
        db.commit()
    text_id, image_id = add_work(session, employee, pin, ["text", "image"])
    with session() as db:
        db.add(SubmissionRevision(submission_id=text_id, revision_number=1, status="final"))
        db.commit()
    run_pass(client, admin)
    seed = work_observation(client, admin, text_id)
    first = read(client, admin, seed)
    variant = read(client, admin, work_observation(client, admin, image_id))
    assert first["workflow"]["variant"] != variant["workflow"]["variant"]
    graph = first["workflow"]
    assert any(item.get("optional") for item in graph["stages"])
    assert next(item for item in graph["stages"] if item.get("field") == "code")["optional"] is False
    assert "cross_work_consumption" in graph["unresolved"]
    revision = next(edge for edge in graph["edges"] if edge["relation"] == "revision_of_work")
    endpoint = f"{PATH}/context/{seed['id']}/verify"
    claim = {"source": revision["from"], "target": revision["to"],
             "relation": revision["relation"], "observation_id": revision["observation_id"]}
    assert client.post(endpoint, headers=headers(admin), json=claim).json()["state"] == "verified"
    assert client.post(endpoint, headers=headers(admin), json={
        **claim, "relation": "consumed_output",
    }).json()["state"] == "unsupported"
    assert client.post(endpoint, headers=headers(admin), json={
        **claim, "observation_id": str(uuid4()),
    }).json()["state"] == "unsupported"
    with session() as db:
        db.get(TaskDefinition, pin[0]).is_active = False
        db.commit()
    assert client.post(endpoint, headers=headers(admin), json=claim).json()["state"] == "unsupported"


def test_advisory_and_proposal_preview_are_gated_and_preserve_authority(fixture):
    client, session, _ = fixture
    admin, employee = identities(session, "context-advisory")
    pin = seed_config(session, admin.tenant_id)
    enroll(client, admin, employee)
    work_id, = add_work(session, employee, pin, ["text"])
    run_pass(client, admin)
    seed = work_observation(client, admin, work_id)
    endpoint = f"{PATH}/context/{seed['id']}"
    assert client.post(f"{endpoint}/advisory", headers=headers(admin)).status_code == 403
    enroll(client, admin, employee, expected_version=1, advisory_enabled=True, publication_handoff_enabled=True)
    assert client.post(f"{endpoint}/advisory", headers=headers(admin)).status_code == 403
    session_id, proposal_id = str(uuid4()), str(uuid4())
    with session() as db:
        db.query(Membership).filter_by(tenant_id=admin.tenant_id, user_id=admin.user_id).one().subroles = [pin[2]]
        db.add(OnboardingSession(id=session_id, tenant_id=admin.tenant_id, created_by_user_id=admin.user_id))
        db.flush()
        db.add(ConfigurationProposal(
            id=proposal_id, tenant_id=admin.tenant_id, session_id=session_id, base_context_version=1,
            proposal_version=1, generation_fingerprint="a" * 64, created_by_user_id=admin.user_id,
            entities_json={"tasks": [{"entity_id": "reuse", "reuse_mode": "reuse", "existing_id": pin[0]}]},
        ))
        db.commit()
    response = client.post(f"{endpoint}/advisory", headers=headers(admin))
    assert response.status_code == 200, response.text
    assert response.json()["advisory"]["task_id"] == pin[0]
    assert response.json()["provider_invocations"] == 0
    response = client.post(
        f"{endpoint}/publication-preview/{session_id}/{proposal_id}", headers=headers(admin),
        json={"selected_group": ["reuse"], "proposal_version": 1},
    )
    assert response.status_code == 200, response.text
    assert response.json()["matched_entity_id"] == "reuse"
    assert any(blocker["code"] == "grounding_missing" for blocker in response.json()["preview"]["blocking_reasons"])
    with session() as db:
        assert db.query(PublicationOperation).count() == 0
        operation_id = str(uuid4())
        db.add(PublicationOperation(
            id=operation_id, tenant_id=admin.tenant_id, session_id=session_id, proposal_id=proposal_id,
            proposal_version=1, idempotency_key="synthetic-existing-mapping", idempotency_fingerprint="b" * 64,
            status="succeeded", actor_user_id=admin.user_id,
        ))
        db.flush()
        for version, entity_id in ((1, "reuse"), (2, "different-version")):
            db.add(PublicationEntityMapping(
                id=str(uuid4()), tenant_id=admin.tenant_id, operation_id=operation_id, proposal_id=proposal_id,
                proposal_entity_type="task", proposal_entity_id=entity_id, target_entity_type="task_definition",
                target_entity_id=pin[0], target_version=version, disposition="reused", fingerprint="c" * 64,
            ))
        db.commit()
    response = client.post(
        f"{endpoint}/publication-preview/{session_id}/{proposal_id}", headers=headers(admin),
        json={"selected_group": ["reuse"], "proposal_version": 1},
    )
    assert response.status_code == 200, response.text
    assert response.json()["publication_mappings"] == [
        {"operation_id": operation_id, "proposal_entity_id": "reuse", "version": 1, "disposition": "reused"},
    ]
    publish = f"/api/onboarding/sessions/{session_id}/proposal/{proposal_id}/publish"
    payload = {
        "idempotency_key": "pin-regression", "selected_group": ["reuse"], "proposal_version": 1,
        "discovery_pin": response.json()["discovery_pin"],
    }
    assert client.post(publish, headers=headers(employee), json=payload).status_code == 403
    blocked = client.post(publish, headers=headers(admin), json=payload)
    assert blocked.status_code == 409 and "grounding_missing" in blocked.text
    with session() as db:
        db.add(OrganizationalGroundingOperation(
            id=str(uuid4()), tenant_id=admin.tenant_id, session_id=session_id, proposal_id=proposal_id,
            proposal_version=1, context_version=1, grounding_fingerprint="d" * 64,
            status="current", actor_user_id=admin.user_id,
        ))
        db.add(ProposalReviewDecision(
            id=str(uuid4()), tenant_id=admin.tenant_id, session_id=session_id, proposal_id=proposal_id,
            proposal_version=1, entity_type="task", entity_id="reuse", decision="accepted",
            reviewer_user_id=admin.user_id, content_fingerprint="e" * 64,
        ))
        db.commit()
    adopted = client.post(publish, headers=headers(admin), json=payload)
    assert adopted.status_code == 200, adopted.text
    assert adopted.json()["exact_versions"]["discovery_provenance"] == {
        "evidence_fingerprint": payload["discovery_pin"]["source_fingerprint"], "proposal_entity_id": "reuse",
        "task_id": pin[0], "task_version_id": pin[1], "task_version": 1,
    }
    assert client.post(publish, headers=headers(admin), json=payload).json() == adopted.json()
    payload["idempotency_key"] = "stale-after-adoption"
    with session() as db:
        db.get(TaskDefinition, pin[0]).is_active = False
        db.commit()
    stale = client.post(publish, headers=headers(admin), json=payload)
    assert stale.status_code == 409 and "stale" in stale.json()["detail"].lower()
    with session() as db:
        assert db.query(PublicationOperation).count() == 2


def test_exact_file_link_requires_notice_and_live_authorization(fixture):
    client, session, _ = fixture
    admin, employee = identities(session, "context-file-links")
    pin = seed_config(session, admin.tenant_id)
    enroll(client, admin, employee)
    producer, consumer = add_work(session, employee, pin, ["text", "text"])
    with session() as db:
        version = db.get(TaskDefinitionVersion, pin[1])
        version.input_schema_json = [{"key": "source_file", "label": "Source file", "type": "file"}]
        upload = UploadedFile(
            tenant_id=admin.tenant_id, user_id=employee.user_id, original_name="fixture.txt",
            stored_name="fixture.txt", object_key="synthetic/fixture.txt", content_type="text/plain",
            checksum="a" * 64, size_bytes=1,
        )
        db.add(upload)
        db.flush()
        file_id = upload.id
        db.get(Submission, producer).file_id = file_id
        db.get(Submission, consumer).task_inputs_json = {"source_file": file_id}
        db.commit()
    run_pass(client, admin)
    seed = work_observation(client, admin, consumer)
    assert "cross_work_consumption" in read(client, admin, seed)["workflow"]["unresolved"]
    unchanged_notice = {
        "expected_version": 1, "enabled": True, "families": ["tasks"], "submitted_work_enabled": True,
        "employee_ids": [employee.user_id], "notice_delivered": True, "notice_version": "synthetic-v1",
        "retention_days": 7, "internal_links_enabled": True,
    }
    assert client.put(f"{PATH}/policy", json=unchanged_notice, headers=headers(admin)).status_code == 422
    enroll(client, admin, employee, expected_version=1, internal_links_enabled=True, notice_version="notice-with-links")
    linked = read(client, admin, seed)
    edge = next(edge for edge in linked["workflow"]["edges"] if edge["relation"] == "recorded_file_input")
    assert edge["upstream_observation_id"] == work_observation(client, admin, producer)["id"]
    claim = {"source": edge["from"], "target": edge["to"], "relation": edge["relation"],
             "observation_id": edge["observation_id"], "upstream_observation_id": edge["upstream_observation_id"]}
    endpoint = f"{PATH}/context/{seed['id']}/verify"
    assert client.post(endpoint, headers=headers(admin), json=claim).json()["state"] == "verified"
    with session() as db:
        db.get(UploadedFile, file_id).is_valid = False
        db.commit()
    assert client.post(endpoint, headers=headers(admin), json=claim).json()["state"] == "unsupported"
