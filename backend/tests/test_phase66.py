from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from app.ai_provider import ProviderError
from app.database import SessionLocal
from app.models import AuthSession, PassiveGuidanceBudget, PassiveGuidanceState, ReferenceDocument, utc_now
from tests.test_phase5a8 import acceptance, _generate_handoff
from tests.test_phase61 import report, snapshot, assert_only_scoped_authorization_audits_changed
from tests.test_phase62 import BASE, external
from tests.test_phase63 import new_task, payload
from tests.test_phase65 import (
    SCOPES, EvidenceProvider, configured_budget_task, guard,
    ingest, prepare_ai, registered, request,
)

EVENTS = "/api/integrations/v1/work-events"
PASSIVE = (*SCOPES, "guidance:passive", "guidance:passive-ai")


def send(client, headers, receipt, work, sequence, **options):
    return client.post(EVENTS, headers=headers, json={
        "version": "1", "event_id": f"evt-{sequence}", "sequence": sequence, "kind": "saved",
        "ingestion_id": receipt, "work": work, **options,
    })


def event(client, headers, receipt, work, sequence, **options):
    response = send(client, headers, receipt, work, sequence, **options)
    assert response.status_code == 200, response.text
    return response.json()


def clock(monkeypatch):
    tick = [1780000000]
    monkeypatch.setattr("app.passive_guidance.time", lambda: tick[0])
    monkeypatch.setattr("app.config.settings.PASSIVE_DEBOUNCE_SECONDS", 3)
    monkeypatch.setattr("app.config.settings.PASSIVE_AI_COOLDOWN_SECONDS", 5)
    return tick


def test_configured_finding_dismisses_stays_quiet_and_resolves_on_new_revision(acceptance):
    client, data = acceptance
    task = new_task(data["company_a"], data["role_a"], [
        {"key": "gauge", "label": "Gauge", "type": "number", "required": True, "maximum": 2.7},
    ])
    _, _, headers = registered(client, data, owner="manufacturing", scopes=PASSIVE)
    work = payload(data, task_definition_id=task, attributes={"gauge": 3})
    receipt = ingest(client, headers, work)
    opened = event(client, headers, receipt, work, 1)
    assert opened["delivery"] == "clarification" and opened["provider_calls"] == 0
    finding = opened["findings"][0]
    assert finding["state"] == "new" and finding["guidance"]["field"] == "gauge"
    equivalent = event(client, headers, receipt, {**work, "correlation_id": "incidental"}, 1)
    assert equivalent["reason"] == "duplicate" and equivalent["findings"] == []
    assert send(client, headers, receipt, work, 1, kind="checkpoint").json() == {"error": "event_conflict"}
    event(client, headers, receipt, work, 2, kind="dismiss", dismiss=[finding["finding_id"]])
    quiet = event(client, headers, receipt, work, 3)
    assert quiet["delivery"] == "silent" and quiet["findings"] == [{
        "finding_id": finding["finding_id"], "state": "dismissed", "guidance": None,
    }]
    assert event(client, headers, receipt, work, 2)["reason"] == "out_of_order"
    revised = {**work, "work_revision": "r2", "attributes": {"gauge": 2.6}}
    revised_receipt = ingest(client, headers, revised)
    assert event(client, headers, receipt, work, 4)["reason"] == "obsolete_revision"
    newer = event(client, headers, revised_receipt, revised, 4)
    assert newer["readiness"] == "ready" and newer["findings"][0]["state"] == "resolved"
    assert event(client, headers, receipt, work, 5)["reason"] == "obsolete_revision"
    assert send(client, headers, receipt, {**work, "content_text": "Changed"}, 6).json() == {"error": "revision_conflict"}


def test_ai_coalesces_reuses_and_reassesses_with_current_cross_functional_evidence(acceptance, monkeypatch):
    client, data = acceptance
    tick = clock(monkeypatch)
    provider = EvidenceProvider()
    prepare_ai(client, data, monkeypatch, provider)
    _generate_handoff(client, data["admin_a"], data["unrelated_a"], "passive-unrelated")
    _, _, headers = registered(client, data, scopes=PASSIVE)
    work = payload(data, content_text="The approved marketing campaign budget is 100 synthetic units.")
    receipt = ingest(client, headers, work)
    before = snapshot()
    before_report = report(data)
    ai = {"kind": "checkpoint", "assistance": "ai"}
    assert event(client, headers, receipt, work, 1)["provider_calls"] == 0
    assert event(client, headers, receipt, work, 2, **ai)["reason"] == "debounce"
    tick[0] += 3
    first = event(client, headers, receipt, work, 3, **ai)
    assert first["provider_status"] == "completed" and first["provider_calls"] == 2
    assert any(item["guidance"]["semantic_support"] == "supported" for item in first["findings"] if item["guidance"])
    assert event(client, headers, receipt, work, 3, **ai)["reason"] == "duplicate"
    assert event(client, headers, receipt, work, 4, **ai)["reason"] == "unchanged"
    assert len(provider.contexts) == 1
    assert {item["reference_id"] for item in provider.contexts[0][0]["evaluation_context"]["upstream_context"]} == {
        data["budget_a"], data["product_a"],
    }
    assert data["unrelated_a"] not in {item["id"] for item in provider.contexts[0][1]}
    assert_only_scoped_authorization_audits_changed(before, data)
    assert report(data) == before_report
    with SessionLocal() as db:
        state = db.query(PassiveGuidanceState).one().state
        assert work["content_text"] not in str(state) and "explanation" not in str(state)
        assert db.query(PassiveGuidanceBudget).one().claimed == 1
    revised = {**work, "work_revision": "r2", "content_text": "Allow 125 synthetic units for this campaign."}
    receipt2 = ingest(client, headers, revised)
    cooldown = event(client, headers, receipt2, revised, 5, **ai)
    assert cooldown["reason"] == "cooldown" and any(item["state"] == "superseded" for item in cooldown["findings"])
    tick[0] += 6
    assert event(client, headers, receipt2, revised, 6, **ai)["provider_status"] == "completed"
    assert len(provider.contexts) == 2
    with SessionLocal() as db:
        db.get(ReferenceDocument, data["product_a"]).approval_status = "draft"
        db.commit()
    unavailable = event(client, headers, receipt2, revised, 7, **ai)
    assert unavailable["readiness"] == "missing_upstream_work" and unavailable["provider_calls"] == 0
    assert any(item["state"] == "superseded" for item in unavailable["findings"])
    with SessionLocal() as db:
        db.get(ReferenceDocument, data["product_a"]).approval_status = "approved"
        db.commit()
    assert client.delete(
        f"/api/references/{data['budget_a']}/department-grants/{data['grant_budget_a']}", headers=data["admin_a"],
    ).status_code == 200
    denied = event(client, headers, receipt2, revised, 8, **ai)
    assert denied["reason"] == "prerequisite" and denied["provider_calls"] == 0
    assert denied["readiness"] == "unauthorized_upstream_work"


@pytest.mark.parametrize("denial", ["missing", "disabled", "session", "foreign", "no_ai"])
def test_passive_scope_proof_and_explicit_boundary(acceptance, denial):
    client, data = acceptance
    scopes = SCOPES if denial == "missing" else PASSIVE[:-1] if denial == "no_ai" else PASSIVE
    app, key, headers = registered(client, data, scopes=scopes)
    work = payload(data)
    receipt = ingest(client, headers, work)
    if denial == "disabled":
        assert client.patch(f"{BASE}/{app}", headers=data["admin_a"], json={"scopes": list(SCOPES)}).status_code == 200
        from tests.test_phase62 import delegate
        from app.models import ExternalIdentityMapping
        with SessionLocal() as db:
            mapping = db.query(ExternalIdentityMapping).filter_by(application_id=app).one().id
        headers = external(key, delegate(client, data["marketing_a"], app, mapping))
    if denial == "session":
        with SessionLocal() as db:
            db.query(AuthSession).filter_by(user_id=data["users_a"]["marketing"][0]).one().revoked_at = utc_now()
            db.commit()
    if denial == "foreign":
        _, _, headers = registered(client, data, company="b", owner="admin", scopes=PASSIVE)
    response = send(client, headers, receipt, work, 1, kind="checkpoint", assistance="ai")
    if denial == "no_ai":
        assert response.status_code == 200
        assert response.json()["reason"] == "ai_disabled" and response.json()["provider_calls"] == 0
    else:
        assert response.status_code == (404 if denial == "foreign" else 403)
    if denial in {"missing", "disabled", "no_ai"}:
        assert request(client, headers, receipt, work).status_code == 200
    if denial == "disabled":
        assert client.patch(f"{BASE}/{app}", headers=data["admin_a"], json={"enabled": False}).status_code == 200
        assert send(client, headers, receipt, work, 2).status_code == 401
        assert send(client, {"Authorization": "Bearer unknown"}, receipt, work, 2).status_code == 401
    if denial == "no_ai":
        _, _, other_headers = registered(client, data, scopes=PASSIVE[:-1], title="Independent app")
        other_receipt = ingest(client, other_headers, work)
        assert event(client, other_headers, other_receipt, work, 1)["material_change"]
        assert send(client, other_headers, receipt, work, 2).status_code == 404


def test_concurrent_claim_and_app_budget_preserve_deterministic_findings(acceptance, monkeypatch):
    client, data = acceptance
    clock(monkeypatch)
    monkeypatch.setattr("app.config.settings.PASSIVE_AI_PER_APP_HOUR", 1)
    entered, release = Event(), Event()

    def pause():
        entered.set()
        assert release.wait(12)

    provider = EvidenceProvider(block=pause)
    prepare_ai(client, data, monkeypatch, provider)
    _, _, headers = registered(client, data, scopes=PASSIVE)
    work = payload(data)
    receipt = ingest(client, headers, work)
    other = {**work, "work_id": "other"}
    other_receipt = ingest(client, headers, other)
    ai = {"kind": "checkpoint", "assistance": "ai"}
    with ThreadPoolExecutor(1) as pool:
        running = pool.submit(event, client, headers, receipt, work, 1, **ai)
        try:
            assert entered.wait(10)
            assert event(client, headers, receipt, work, 1, **ai)["reason"] == "duplicate"
            assert event(client, headers, other_receipt, other, 1, **ai)["reason"] == "budget_exhausted"
        finally:
            release.set()
        assert running.result()["provider_calls"] == 2
    assert len(provider.contexts) == 1
    task = configured_budget_task(data)
    expense = payload(data, task_definition_id=task, work_id="expense", attributes={"amount": 125})
    result = event(client, headers, ingest(client, headers, expense), expense, 1, **ai)
    assert result["readiness"] == "missing_prerequisite" and result["provider_calls"] == 0
    assert result["findings"][0]["guidance"]["field"] == "amount"


def test_provider_failure_is_recoverable_without_automatic_retry(acceptance, monkeypatch):
    client, data = acceptance
    tick = clock(monkeypatch)

    def provider_failure():
        raise ProviderError("synthetic")

    provider = EvidenceProvider(block=provider_failure)
    prepare_ai(client, data, monkeypatch, provider)
    _, _, headers = registered(client, data, scopes=PASSIVE)
    work = payload(data)
    receipt = ingest(client, headers, work)
    ai = {"kind": "checkpoint", "assistance": "ai"}
    failed = event(client, headers, receipt, work, 1, **ai)
    assert failed["provider_status"] == "unavailable" and failed["provider_calls"] == 1
    assert failed["reason"] == "provider_failure" and failed["retry"] == "new_checkpoint"
    assert event(client, headers, receipt, work, 1, **ai)["provider_calls"] == 0
    tick[0] += 6
    provider.block = None
    assert event(client, headers, receipt, work, 2, **ai)["provider_status"] == "completed"
