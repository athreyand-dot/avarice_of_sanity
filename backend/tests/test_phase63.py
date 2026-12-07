from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import logging
from uuid import uuid4

from PIL import Image
import pytest

from app.database import SessionLocal
from app.external_applications import _VerificationBudget
from app.models import (
    BehavioralMemory, EvaluationEvent, ExternalWorkReceipt, Membership, Submission,
    TaskDefinition, TaskDefinitionVersion, TaskVersionRole, UploadedFile,
)
from app.storage import storage_service
from tests.test_phase5a8 import acceptance
from tests.test_phase61 import add_handoffs
from tests.test_phase62 import BASE, delegate, external, issue, make_mapping, register


INGEST = "/api/integrations/v1/work"


@pytest.fixture(autouse=True)
def guard_inference_and_rate_window(monkeypatch):
    monkeypatch.setattr("app.external_applications._budget", _VerificationBudget())
    monkeypatch.setattr("app.evaluations.create_provider", lambda: pytest.fail("Ingestion called inference"))
    monkeypatch.setattr("app.evaluations.create_image_provider", lambda: pytest.fail("Ingestion called vision"))


def setup_application(client, data, *, title="Workspace", company="a", owner="marketing", artifact=None, scopes=("work:ingest",)):
    admin = data[f"admin_{company}"]
    employee = data[f"{owner}_{company}"]
    app = register(client, admin, title, scopes=list(scopes))
    key = issue(client, admin, app)
    mapping = make_mapping(client, admin, app, data[f"users_{company}"][owner][0])
    body = {"application_id": app, "mapping_id": mapping}
    if artifact is not None:
        body["artifact_id"] = artifact
    response = client.post("/api/integrations/delegations", headers=employee, json=body)
    return app, key, response


def payload(data, **extra):
    return {
        "version": "1", "work_id": "work-17", "work_revision": "r1", "operation_id": "review",
        "modality": "text", "content_text": "Prepared work for review",
        "task_definition_id": data["task_a"], **extra,
    }


def new_task(tenant_id, role_id, fields, modality="text"):
    with SessionLocal() as db:
        definition = TaskDefinition(id=str(uuid4()), tenant_id=tenant_id, scope="tenant", key=str(uuid4()))
        db.add(definition)
        db.flush()
        version = TaskDefinitionVersion(
            task_definition_id=definition.id, version=1, name="Review sample",
            input_schema_json=fields, review_work_types_json=[modality], is_published=True, is_current=True,
        )
        db.add(version)
        db.flush()
        db.add(TaskVersionRole(task_version_id=version.id, professional_role_id=role_id))
        db.commit()
        return definition.id


def test_phase63_marketing_readiness_uses_current_authorized_upstream_and_revision_receipts(acceptance, caplog):
    client, data = acceptance
    caplog.set_level(logging.INFO, logger="kalai.ingestion")
    add_handoffs(client, data)
    _, key, delegated = setup_application(client, data)
    assert delegated.status_code == 201
    headers = external(key, delegated.json()["delegation"])
    body = payload(data, attributes={"campaign_objective": "Improve reach"}, correlation_id="trace1", idempotency_key="same")
    first = client.post(INGEST, headers=headers, json=body)
    assert first.status_code == 201
    receipt = first.json()
    assert receipt["readiness"] == "ready"
    assert receipt["issues"] == []
    assert {item["reference_id"] for item in receipt["upstream"]} == {data["budget_a"], data["product_a"]}
    assert client.delete(
        f"/api/references/{data['budget_a']}/department-grants/{data['grant_budget_a']}", headers=data["admin_a"],
    ).status_code == 200
    retry = client.post(INGEST, headers=headers, json={**body, "correlation_id": "trace2"})
    assert retry.status_code == 200
    assert retry.json()["ingestion_id"] == receipt["ingestion_id"]
    assert retry.json()["correlation_id"] == "trace2"
    assert retry.json()["readiness"] == "unauthorized_upstream_work"
    assert {item["reference_id"] for item in retry.json()["upstream"]} == {data["product_a"]}
    with SessionLocal() as db:
        stored = db.query(ExternalWorkReceipt).one()
        assert stored.employee_id == data["users_a"]["marketing"][0]
        assert stored.initial_status == "ready"
        assert len(stored.initial_context["upstream"]) == 2
        assert not any(db.query(model).count() for model in (BehavioralMemory, EvaluationEvent, Submission))
        member = db.query(Membership).filter_by(tenant_id=data["company_a"], user_id=stored.employee_id).one()
        member.subroles = []
        db.commit()
    assert client.post(INGEST, headers=headers, json=body).status_code == 404
    assert "provider_calls=0 persistence=reused" in caplog.text
    assert all(value not in caplog.text for value in (
        key["secret"], delegated.json()["delegation"], "Prepared work for review", "Improve reach",
    ))


@pytest.mark.parametrize("field,value", [("lot", "LOT-11"), ("reporting_period", "2026-12")])
def test_phase63_industry_neutral_typed_attributes_and_targeted_questions(acceptance, field, value):
    client, data = acceptance
    task = new_task(data["company_a"], data["role_a"], [{"key": field, "label": field, "type": "short_text", "required": True}])
    _, key, delegated = setup_application(client, data)
    assert delegated.status_code == 201
    headers = external(key, delegated.json()["delegation"])
    missing = client.post(INGEST, headers=headers, json=payload(data, task_definition_id=task))
    assert missing.status_code == 201
    assert missing.json()["issues"][0]["field"] == field
    ready = client.post(INGEST, headers=headers, json=payload(
        data, task_definition_id=task, work_revision="r2", attributes={field: value, "host_hint": "irrelevant"},
    ))
    assert ready.status_code == 201
    assert ready.json()["readiness"] == "ready"
    assert ready.json()["issues"] == []


def test_phase63_operation_mapping_enables_deterministic_resolution_and_preserves_original_receipt(acceptance):
    client, data = acceptance
    app, key, delegated = setup_application(client, data)
    headers = external(key, delegated.json()["delegation"])
    body = payload(data, task_definition_id=None)
    missing = client.post(INGEST, headers=headers, json=body)
    assert missing.status_code == 201
    assert missing.json()["task_resolution"] == "missing"
    assert missing.json()["issues"][0]["field"] == "task_definition_id"
    path = f"{BASE}/{app}/work-operations/review"
    task = {"task_definition_id": data["task_a"]}
    assert client.put(path, headers=data["marketing_a"], json=task).status_code == 403
    assert client.put(path, headers=data["admin_b"], json=task).status_code == 404
    assert client.put(path, headers=data["admin_a"], json=task).status_code == 200
    retry = client.post(INGEST, headers=headers, json=body)
    assert retry.status_code == 200
    assert retry.json()["task_resolution"] == "mapped"
    assert retry.json()["readiness"] == "ready"
    ambiguous = client.post(INGEST, headers=headers, json={**body, "work_revision": "r2", "task_definition_id": str(uuid4())})
    assert ambiguous.json()["task_resolution"] == "ambiguous"
    assert client.delete(path, headers=data["admin_a"]).status_code == 204
    assert client.post(INGEST, headers=headers, json=body).json()["task_resolution"] == "missing"


@pytest.mark.parametrize("state,status", [("invalid", 401), ("revoked", 401), ("disabled", 401), ("scope", 403), ("delegation", 403)])
def test_phase63_denials_precede_payload_resolution(acceptance, state, status):
    client, data = acceptance
    scopes = ("identity:resolve",) if state == "scope" else ("work:ingest",)
    app, key, delegated = setup_application(client, data, scopes=scopes)
    headers = external(key, delegated.json()["delegation"])
    if state == "invalid":
        headers["Authorization"] = "Bearer invalid"
    elif state == "delegation":
        del headers["X-Kalai-Delegation"]
    elif state == "disabled":
        assert client.patch(f"{BASE}/{app}", headers=data["admin_a"], json={"enabled": False}).status_code == 200
    elif state == "revoked":
        assert client.delete(f"{BASE}/{app}/credentials/{key['id']}", headers=data["admin_a"]).status_code == 204
    assert client.post(INGEST, headers=headers, content=b"malformed", cookies=None).status_code == status
    with SessionLocal() as db:
        assert db.query(ExternalWorkReceipt).count() == 0


def test_phase63_tenant_isolation_and_application_independent_ids(acceptance):
    client, data = acceptance
    foreign_task = new_task(data["company_b"], data["role_b"], [])
    app_a, first, delegation_a = setup_application(client, data, title="App same name")
    _, second, delegation_a2 = setup_application(client, data, title="Second app")
    _, third, delegation_b = setup_application(client, data, title="App same name", company="b", owner="admin")
    h1 = external(first, delegation_a.json()["delegation"])
    h2 = external(second, delegation_a2.json()["delegation"])
    h3 = external(third, delegation_b.json()["delegation"])
    mapping = make_mapping(
        client, data["admin_a"], app_a, data["users_a"]["manufacturing"][0], subject="manufacturing-subject",
    )
    h4 = external(first, delegate(client, data["manufacturing_a"], app_a, mapping))
    body = payload(data, idempotency_key="same")
    assert client.post(INGEST, headers=h3, json=body).status_code == 404
    assert client.post(INGEST, headers={**h1, "X-Tenant-ID": str(data["company_b"])}, json=body).status_code == 403
    responses = [
        client.post(INGEST, headers=h1, json=body),
        client.post(INGEST, headers=h2, json=body),
        client.post(INGEST, headers=h3, json={**body, "task_definition_id": foreign_task}),
        client.post(INGEST, headers=h4, json=body),
    ]
    assert [response.status_code for response in responses] == [201] * 4
    assert len({response.json()["ingestion_id"] for response in responses}) == 4


def upload(client, headers, image=False):
    if image:
        stream = BytesIO()
        Image.new("RGB", (8, 8)).save(stream, format="PNG")
        file = ("sample.png", stream.getvalue(), "image/png")
    else:
        file = ("sample.md", b"# Inspection record", "text/markdown")
    response = client.post("/api/files/upload", headers=headers, files={"file": file})
    assert response.status_code == 200
    return response.json()["id"]


@pytest.mark.parametrize("image", [False, True])
def test_phase63_artifact_requires_current_app_bound_grant_and_content_integrity(acceptance, image):
    client, data = acceptance
    artifact = upload(client, data["marketing_a"], image)
    foreign = upload(client, data["admin_b"])
    _, _, rejected = setup_application(client, data, title="Invalid artifact grant", artifact=foreign)
    assert rejected.status_code == 404
    _, key, delegated = setup_application(client, data, artifact=artifact)
    _, other, other_delegation = setup_application(client, data, title="Separate application")
    assert delegated.status_code == 201
    headers = external(key, delegated.json()["delegation"])
    modality = "image" if image else "text"
    task = new_task(data["company_a"], data["role_a"], [], modality)
    body = payload(data, task_definition_id=task, content_text=None, modality=modality, artifact_id=artifact)
    assert client.post(INGEST, headers=external(other, other_delegation.json()["delegation"]), json=body).status_code == 404
    ready = client.post(INGEST, headers=headers, json=body)
    assert ready.status_code == 201
    assert ready.json()["readiness"] == "ready"
    with SessionLocal() as db:
        record = db.get(UploadedFile, artifact)
        (storage_service.base_path / record.object_key).write_bytes(b"corrupted")
    assert client.post(INGEST, headers=headers, json=body).status_code == 409
    with SessionLocal() as db:
        db.get(UploadedFile, artifact).is_valid = False
        db.commit()
    assert client.post(INGEST, headers=headers, json=body).status_code == 404


def test_phase63_invalid_format_size_paths_and_authority_fields(acceptance):
    client, data = acceptance
    _, key, delegated = setup_application(client, data)
    headers = external(key, delegated.json()["delegation"])
    for change in (
        {"version": "99"}, {"modality": "pdf"}, {"tenant_id": data["company_b"]},
        {"role_id": data["role_a"]}, {"artifact_id": "../file"}, {"artifact_id": "https://external.invalid/file"},
        {"artifact_url": "https://external.invalid/file"}, {"attributes": {"role_id": "admin"}},
        {"attributes": {"deep": {"nested": {"value": "invalid"}}}}, {"content_text": "a" * 40001},
    ):
        assert client.post(INGEST, headers=headers, json=payload(data, **change)).status_code == 422
    assert client.post(INGEST, headers=headers, content=b"a" * (256 * 1024 + 1)).status_code == 415
    assert client.post(INGEST, headers={**headers, "Content-Type": "application/json"}, content=b"a" * (256 * 1024 + 1)).status_code == 413


def test_phase63_retry_conflicts_and_concurrent_duplicate_are_atomic(acceptance):
    client, data = acceptance
    _, key, delegated = setup_application(client, data)
    headers = external(key, delegated.json()["delegation"])
    body = payload(data, idempotency_key="retry")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post(INGEST, headers=headers, json=body), range(2)))
    assert sorted(result.status_code for result in results) == [200, 201]
    assert len({result.json()["ingestion_id"] for result in results}) == 1
    assert client.post(INGEST, headers=headers, json={**body, "content_text": "changed"}).status_code == 409
    assert client.post(INGEST, headers=headers, json={**body, "work_revision": "r2"}).status_code == 409
    assert client.post(INGEST, headers=headers, json={**body, "work_revision": "r2", "idempotency_key": "new"}).status_code == 201
    with SessionLocal() as db:
        assert db.query(ExternalWorkReceipt).count() == 2
