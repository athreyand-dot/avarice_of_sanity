from concurrent.futures import ThreadPoolExecutor
from threading import Event
import pytest
from sqlalchemy import select

from app.ai_provider import ProviderError, _separate_professional_role_context
from app.database import SessionLocal
from app.evaluations import ensure_starter_rubric
from app.external_applications import _VerificationBudget
from app.models import (
    DepartmentMembership, DepartmentResourceGrant, ExternalIdentityMapping, ExternalWorkReceipt, Membership,
    ReferenceDocument, TaskDefinitionVersion, TaskVersionReference,
)
from tests.test_phase5a8 import acceptance, _generate_handoff
from tests.test_phase61 import add_handoffs, assert_only_scoped_authorization_audits_changed, report, snapshot
from tests.test_phase62 import BASE, external
from tests.test_phase63 import INGEST, new_task, payload, setup_application, upload


GUIDANCE = "/api/integrations/v1/guidance"
SCOPES = ("work:ingest", "readiness:validate", "guidance:advisory", "guidance:review")


@pytest.fixture(autouse=True)
def guard(monkeypatch):
    monkeypatch.setattr("app.external_applications._budget", _VerificationBudget())
    monkeypatch.setattr("app.evaluations.create_provider", lambda: pytest.fail("Unexpected provider execution"))
    monkeypatch.setattr("app.evaluations.create_image_provider", lambda: pytest.fail("Unexpected vision execution"))


def registered(client, data, **kwargs):
    kwargs.setdefault("scopes", SCOPES)
    app, key, delegation = setup_application(client, data, **kwargs)
    assert delegation.status_code == 201
    return app, key, external(key, delegation.json()["delegation"])


def ingest(client, headers, work):
    response = client.post(INGEST, headers=headers, json=work)
    assert response.status_code == 201, response.text
    return response.json()["ingestion_id"]


def request(client, headers, receipt_id, work, **options):
    return client.post(GUIDANCE, headers=headers, json={
        "version": "1", "guidance_id": "test-guidance", "ingestion_id": receipt_id,
        "mode": "advisory", "work": work, **options,
    })


def advice(client, headers, receipt_id, work, **options):
    response = request(client, headers, receipt_id, work, **options)
    assert response.status_code == 200, response.text
    return response.json()


def domain_records():
    with SessionLocal() as db:
        return {model: list(db.execute(select(model.__table__))) for model in (
            ExternalWorkReceipt, DepartmentMembership, DepartmentResourceGrant, TaskDefinitionVersion,
            TaskVersionReference, ReferenceDocument,
        )}


class EvidenceProvider:
    name = "phase65-mock"
    model = "offline"

    def __init__(self, *, supported=True, block=None):
        self.contexts = []
        self.supported = supported
        self.block = block

    def review(self, text, criteria, references, context):
        _, role_context = _separate_professional_role_context(context)
        self.contexts.append((role_context, references))
        if self.block:
            self.block()
        return {
            "strengths": ["The submission states a concrete claim."], "mistakes": [],
            "improvements": ["Check the reference for the stated claim."],
            "reference_ids": [item["id"] for item in references],
            "criteria": [{
                "criterion_key": item["key"], "assessment": "met" if self.supported else "partial",
                "feedback": f"Verify the factual claim: {text}", "evidence": [text],
            } for item in criteria],
        }

    def verify_evidence_batch(self, findings, references, *, text_context=None):
        reference = next(item for item in references if item["chunks"])
        chunk = reference["chunks"][0]
        return {"results": [{
            "finding_id": finding["finding_id"], "status": "supported" if self.supported else "unsupported",
            "citations": [{
                "reference_id": reference["id"], "version": reference["version"],
                "chunk_id": chunk["chunk_id"], "quote": chunk["text"],
            }],
        } for finding in findings]}


def prepare_ai(client, data, monkeypatch, provider):
    add_handoffs(client, data)
    with SessionLocal() as db:
        ensure_starter_rubric(db, data["company_a"])
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)


@pytest.mark.parametrize("supported", [True, False])
def test_ai_uses_semantic_verification_and_preserves_domain_records(acceptance, monkeypatch, supported):
    client, data = acceptance
    provider = EvidenceProvider(supported=supported)
    prepare_ai(client, data, monkeypatch, provider)
    _generate_handoff(client, data["admin_a"], data["unrelated_a"], "phase65-unrelated")
    _, _, headers = registered(client, data)
    content = (
        "The approved marketing campaign budget is 100 synthetic units."
        if supported else "The approved marketing campaign budget is 900 synthetic units."
    )
    work = payload(data, content_text=content)
    receipt = ingest(client, headers, work)
    before = snapshot()
    records = domain_records()
    performance = report(data)
    result = advice(client, headers, receipt, work, assistance="ai")
    assert result["provider_status"] == "completed"
    assert result["provider_calls"] == 2
    assert result["persistence"] == "none"
    findings = [item for item in result["findings"] if item["category"] == (
        "evidence_supported" if supported else "unsupported_claim"
    )]
    assert findings and findings[0]["evidence"]
    allowed = {data["budget_a"], data["product_a"]}
    assert {item["reference_id"] for item in result["upstream"]} == allowed
    role_context, provided = provider.contexts[0]
    assert {item["reference_id"] for item in role_context["evaluation_context"]["upstream_context"]} == allowed
    assert {item["id"] for item in provided} <= allowed
    assert all("quote" not in item for finding in findings for item in finding["evidence"])
    assert_only_scoped_authorization_audits_changed(before, data)
    assert domain_records() == records
    assert report(data) == performance


def test_configured_measurement_and_targeted_clarification(acceptance):
    client, data = acceptance
    task = new_task(data["company_a"], data["role_a"], [
        {"key": "gauge", "label": "Gauge reading", "type": "number", "minimum": 2.5, "maximum": 2.7, "required": True},
    ])
    _, _, headers = registered(client, data, owner="manufacturing")
    work = payload(data, task_definition_id=task, attributes={"gauge": 3})
    receipt = ingest(client, headers, work)
    blocked = advice(client, headers, receipt, work, assistance="ai")
    assert blocked["provider_status"] == "blocked"
    assert blocked["provider_calls"] == 0
    assert blocked["findings"][0]["field"] == "gauge"
    assert "configured bounds" in blocked["findings"][0]["explanation"]
    assert blocked["clarification"][0]["field"] == "gauge"
    current = {**work, "work_revision": "r2", "attributes": {"gauge": 2.6}}
    result = advice(client, headers, ingest(client, headers, current), current, mode="readiness")
    assert result["work_revision"] == "r2"
    assert result["readiness"] == "ready" and result["context_sufficient"]
    assert result["clarification"] == [] and result["provider_calls"] == 0


def configured_budget_task(data):
    task = new_task(data["company_a"], data["role_a"], [
        {"key": "amount", "label": "Expense amount", "type": "number", "maximum": 100, "required": True},
    ])
    with SessionLocal() as db:
        version = db.query(TaskDefinitionVersion).filter_by(task_definition_id=task).one()
        db.add(TaskVersionReference(
            tenant_id=data["company_a"], task_version_id=version.id, reference_id=data["budget_a"],
            reference_version=1, is_required=True,
        ))
        db.commit()
    return task


def accounting_employee(data):
    employee = data["users_a"]["unauthorized"]
    with SessionLocal() as db:
        db.query(Membership).filter_by(user_id=employee[0], tenant_id=data["company_a"]).one().subroles = [data["role_a"]]
        db.add(DepartmentMembership(
            tenant_id=data["company_a"], user_id=employee[0], department_id=data["accounting_a"],
            created_by_user_id=data["users_a"]["admin"][0],
        ))
        db.commit()
    return {
        **data, "accounting_a": data["unauthorized_a"], "users_a": {**data["users_a"], "accounting": employee},
    }


def test_accounting_amount_uses_published_limit_and_authorized_budget(acceptance):
    client, data = acceptance
    task = configured_budget_task(data)
    _, _, headers = registered(client, accounting_employee(data), owner="accounting")
    work = payload(data, task_definition_id=task, content_text="Proposed travel expense.", attributes={"amount": 125})
    receipt = ingest(client, headers, work)
    result = advice(client, headers, receipt, work)
    assert result["evidence"] == [{"reference_id": data["budget_a"], "version": 1}]
    assert any(item["field"] == "amount" and "configured bounds" in item["explanation"] for item in result["findings"])
    assert result["provider_calls"] == 0


@pytest.mark.parametrize("changed", ["grant", "reference", "task", "role", "handoff"])
def test_current_authorization_and_context(acceptance, changed):
    client, data = acceptance
    add_handoffs(client, data)
    _, _, headers = registered(client, data)
    work = payload(data)
    receipt = ingest(client, headers, work)
    first = advice(client, headers, receipt, work)
    assert first["readiness"] == "ready"
    repeat = advice(client, headers, receipt, work, observed_context=first["context_revision"])
    assert repeat["previous_context"] == "current"
    assert repeat["guidance_id"] == first["guidance_id"]
    assert request(client, headers, receipt, {**work, "content_text": "different"}).status_code == 409
    assert request(client, headers, receipt, {**work, "work_revision": "r2"}).status_code == 409
    if changed == "grant":
        assert client.delete(
            f"/api/references/{data['budget_a']}/department-grants/{data['grant_budget_a']}", headers=data["admin_a"],
        ).status_code == 200
    elif changed == "handoff":
        _generate_handoff(client, data["admin_a"], data["budget_a"], "phase65-reissued")
    else:
        with SessionLocal() as db:
            if changed == "reference":
                db.get(ReferenceDocument, data["budget_a"]).version += 1
            elif changed == "task":
                db.get(TaskDefinitionVersion, data["version_a"]).completion_expectations_json = ["Confirm the current limit."]
            else:
                db.query(Membership).filter_by(user_id=data["users_a"]["marketing"][0], tenant_id=data["company_a"]).one().subroles = []
            db.commit()
    response = request(client, headers, receipt, work, observed_context=first["context_revision"])
    if changed == "role":
        assert response.status_code == 404
    else:
        assert response.status_code == 200
        result = response.json()
        assert result["previous_context"] == "stale" and result["context_changed_since_ingestion"]
        if changed in {"grant", "reference"}:
            assert all(item["reference_id"] != data["budget_a"] for item in result["upstream"] + result["evidence"])
        if changed == "reference":
            assert result["readiness"] == "stale_information"
            with SessionLocal() as db:
                db.get(ReferenceDocument, data["budget_a"]).approval_status = "draft"
                db.commit()
            unavailable = advice(client, headers, receipt, work, assistance="ai")
            assert unavailable["readiness"] == "missing_upstream_work"
            assert unavailable["provider_status"] == "blocked" and unavailable["provider_calls"] == 0
            assert all(item["reference_id"] != data["budget_a"] for item in unavailable["upstream"] + unavailable["evidence"])


@pytest.mark.parametrize("kind,status", [
    ("scope", 403), ("review_scope", 403), ("delegation", 403), ("disabled", 401), ("revoked", 401), ("foreign", 404),
])
def test_denials_do_not_invoke_provider(acceptance, kind, status):
    client, data = acceptance
    scopes = {"scope": ("work:ingest",), "review_scope": SCOPES[:-1]}.get(kind, SCOPES)
    app, key, headers = registered(client, data, scopes=scopes)
    work = payload(data)
    receipt = ingest(client, headers, work)
    if kind == "delegation":
        headers = {"Authorization": headers["Authorization"]}
    if kind == "disabled":
        assert client.patch(f"{BASE}/{app}", headers=data["admin_a"], json={"enabled": False}).status_code == 200
    if kind == "revoked":
        assert client.delete(f"{BASE}/{app}/credentials/{key['id']}", headers=data["admin_a"]).status_code == 204
    if kind == "foreign":
        _, _, headers = registered(client, data, company="b", owner="admin")
    assert request(client, headers, receipt, work, assistance="ai").status_code == status


def test_unavailable_provider_and_equivalent_inflight_retry(acceptance, monkeypatch):
    client, data = acceptance
    entered = Event()
    release = Event()

    def block():
        entered.set()
        assert release.wait(10)
        raise ProviderError("synthetic outage")

    provider = EvidenceProvider(block=block)
    prepare_ai(client, data, monkeypatch, provider)
    _, _, headers = registered(client, data)
    work = payload(data)
    receipt = ingest(client, headers, work)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(request, client, headers, receipt, work, assistance="ai")
        try:
            assert entered.wait(10)
            retry = request(client, headers, receipt, work, assistance="ai")
            assert retry.status_code == 409
            assert retry.json()["error"] == "guidance_in_progress"
        finally:
            release.set()
        result = first.result().json()
    assert result["provider_status"] == "unavailable" and result["provider_calls"] == 1
    assert result["findings"] == []
    assert len(provider.contexts) == 1


def test_midflight_grant_revocation_withholds_completed_findings(acceptance, monkeypatch):
    client, data = acceptance
    entered = Event()
    release = Event()

    def block():
        entered.set()
        assert release.wait(10)

    provider = EvidenceProvider(block=block)
    prepare_ai(client, data, monkeypatch, provider)
    _, _, headers = registered(client, data)
    work = payload(data)
    receipt = ingest(client, headers, work)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(request, client, headers, receipt, work, assistance="ai")
        try:
            assert entered.wait(10)
            assert client.delete(
                f"/api/references/{data['budget_a']}/department-grants/{data['grant_budget_a']}", headers=data["admin_a"],
            ).status_code == 200
        finally:
            release.set()
        result = first.result()
    assert result.status_code == 409
    assert result.json() == {"error": "stale_context"}
    assert advice(client, headers, receipt, work, assistance="ai")["provider_status"] == "blocked"


def test_artifact_requires_current_proof_even_with_matching_receipt(acceptance):
    client, data = acceptance
    artifact = upload(client, data["marketing_a"], image=False)
    app, key, headers = registered(client, data, artifact=artifact)
    work = payload(data, content_text=None, artifact_id=artifact)
    receipt = ingest(client, headers, work)
    assert advice(client, headers, receipt, work)["provider_calls"] == 0
    with SessionLocal() as db:
        mapping_id = db.query(ExternalIdentityMapping).filter_by(application_id=app).one().id
    plain = client.post("/api/integrations/delegations", headers=data["marketing_a"], json={
        "application_id": app, "mapping_id": mapping_id,
    })
    assert plain.status_code == 201
    response = request(client, external(key, plain.json()["delegation"]), receipt, work)
    assert response.status_code == 404 and response.json() == {"error": "artifact_unavailable"}
