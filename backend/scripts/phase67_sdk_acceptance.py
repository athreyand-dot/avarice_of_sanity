"""Integrated synthetic host and bounded worker failure acceptance."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
from threading import Event
from time import monotonic, sleep

import httpx
import pytest
from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.evaluations import ensure_starter_rubric
from app.models import (
    AuditLog, DepartmentMembership, DepartmentResourceGrant, ExternalWorkReceipt,
    Membership, PassiveGuidanceBudget, PassiveGuidanceState, ReferenceDocument, TaskDefinitionVersion,
)
from scripts.phase64_sdk_acceptance import independent_worker, loopback
from tests.test_phase5a8 import acceptance, _generate_handoff, _login
from tests.test_phase61 import report, snapshot
from tests.test_phase62 import BASE, delegate, issue, make_mapping, register
from tests.test_phase63 import new_task, payload
from tests.test_phase65 import EvidenceProvider, ingest, prepare_ai, registered
from tests.test_phase66 import EVENTS, PASSIVE


class IntegratedProvider(EvidenceProvider):
    def __init__(self):
        super().__init__()
        self.verifications = 0

    def review(self, text, criteria, references, context):
        self.supported = "requires 125" not in text
        return super().review(text, criteria, references, context)

    def verify_evidence_batch(self, findings, references, *, text_context=None):
        self.verifications += 1
        return super().verify_evidence_batch(findings, references, text_context=text_context)


def provision(client, name, admin, employee, user_id, task, scopes=PASSIVE):
    app = register(client, admin, name, scopes=list(scopes))
    credential = issue(client, admin, app)["secret"]
    mapping = make_mapping(client, admin, app, user_id, subject="overlap")
    assert client.put(
        f"{BASE}/{app}/work-operations/review", headers=admin, json={"task_definition_id": task},
    ).status_code == 200
    return {"application": app, "credential": credential, "delegation": delegate(client, employee, app, mapping)}


def additional_domain_snapshot():
    with SessionLocal() as db:
        return {model: list(db.execute(select(model.__table__))) for model in (
            Membership, DepartmentMembership, DepartmentResourceGrant,
        )}


def test_phase67_node_host_lifecycle_and_company_isolation(acceptance, loopback, monkeypatch, tmp_path):
    client, data = acceptance
    provider = IntegratedProvider()
    prepare_ai(client, data, monkeypatch, provider)
    _generate_handoff(client, data["admin_a"], data["unrelated_a"], "phase67-unrelated")
    monkeypatch.setattr(settings, "PASSIVE_AI_PER_APP_HOUR", 2)
    monkeypatch.setattr(settings, "PASSIVE_AI_COOLDOWN_SECONDS", 1)
    admin_c = _login(client, data["users_c"]["admin"][1], data["company_c"])
    with SessionLocal() as db:
        role_c = db.query(Membership).filter_by(
            tenant_id=data["company_c"], user_id=data["users_c"]["admin"][0],
        ).one().subroles[0]
    accounting = new_task(data["company_b"], data["role_b"], [
        {"key": "amount", "label": "Claimed expense", "type": "number", "maximum": 100, "required": True},
    ])
    manufacturing = new_task(data["company_c"], role_c, [
        {"key": "gauge_reading", "label": "Measured gauge", "type": "number", "maximum": 2.7, "required": True},
    ])
    standalone = new_task(data["company_b"], data["role_b"], [
        {"key": "campaign_objective", "label": "Campaign objective", "type": "short_text", "required": True},
    ])
    contexts = {
        "crossFunctional": provision(client, "Review workspace", data["admin_a"], data["marketing_a"],
                                     data["users_a"]["marketing"][0], data["task_a"]),
        "accounting": provision(client, "Review workspace", data["admin_b"], data["admin_b"],
                                data["users_b"]["admin"][0], accounting),
        "manufacturing": provision(client, "Review workspace", admin_c, admin_c,
                                    data["users_c"]["admin"][0], manufacturing),
        "marketing": provision(client, "Campaign editor", data["admin_b"], data["admin_b"],
                                data["users_b"]["admin"][0], standalone, PASSIVE[:-1]),
    }
    initial = snapshot()
    initial_domain = additional_domain_snapshot()
    performance = report(data)
    sdk = Path(__file__).resolve().parents[2] / "kalai-sdk"
    child = subprocess.run(
        ["node", "tests/phase67.integration.test.mjs"], cwd=sdk,
        input=json.dumps({
            "origin": loopback, "contexts": contexts, "upstream": [data["budget_a"], data["product_a"]],
            "employeeLogout": data["marketing_a"]["Authorization"],
        }), capture_output=True, text=True, timeout=90,
    )
    output = child.stdout + child.stderr
    for secret in [data["marketing_a"]["Authorization"], data["marketing_a"]["Authorization"].split(" ", 1)[1], *(
        context[key] for context in contexts.values() for key in ("credential", "delegation")
    )]:
        output = output.replace(secret, "[redacted]")
    if child.returncode:
        (tmp_path / "phase64-host-failure.txt").write_text(output, encoding="utf-8")
        raise AssertionError(output)
    print(output, end="")
    assert len(provider.contexts) == provider.verifications == 2
    for context, references in provider.contexts:
        assert {source["reference_id"] for source in context["evaluation_context"]["upstream_context"]} == {
            data["budget_a"], data["product_a"],
        }
        assert {source["id"] for source in references} <= {data["budget_a"], data["product_a"]}
    assert additional_domain_snapshot() == initial_domain
    assert report(data) == performance
    assert {table: rows for table, rows in snapshot().items() if table is not AuditLog} == {
        table: rows for table, rows in initial.items() if table is not AuditLog
    }
    with SessionLocal() as db:
        budgets = db.query(PassiveGuidanceBudget).all()
        assert sum(row.claimed for row in budgets) == 2
        assert len({row.tenant_id for row in budgets}) == 3
        assert db.query(ExternalWorkReceipt).filter_by(work_id="overlap-work", work_revision="r1").count() == 4
        assert db.query(PassiveGuidanceState).count() >= 4
        assert all("Synthetic phase67" not in str(item.state) for item in db.query(PassiveGuidanceState))
    for company, visible, foreign in (
        ("a", contexts["crossFunctional"]["application"], contexts["accounting"]["application"]),
        ("b", contexts["accounting"]["application"], contexts["crossFunctional"]["application"]),
    ):
        audits = client.get("/api/audit-logs", headers=data[f"admin_{company}"])
        assert audits.status_code == 200
        entries = audits.json()
        assert entries and all(row["tenant_id"] == data[f"company_{company}"] for row in entries)
        registered_apps = {row["resource_id"] for row in entries if row["action"] == "external_application_registered"}
        assert visible in registered_apps and foreign not in registered_apps


def send_worker(origin, headers, work, receipt, sequence, *, assistance="ai"):
    response = httpx.post(origin + EVENTS, trust_env=False, timeout=25, headers=headers, json={
        "version": "1", "event_id": f"crash-test-{sequence}", "sequence": sequence,
        "kind": "checkpoint", "assistance": assistance, "ingestion_id": receipt, "work": work,
    })
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("change,readiness", [
    ("grant", "unauthorized_upstream_work"), ("reference", "stale_information"), ("task", "ready"),
])
def test_phase67_inflight_passive_delivery_rechecks_current_context(acceptance, loopback, monkeypatch, change, readiness):
    client, data = acceptance
    entered, resume = Event(), Event()

    def pause():
        entered.set()
        assert resume.wait(15)

    prepare_ai(client, data, monkeypatch, EvidenceProvider(block=pause))
    _, _, headers = registered(client, data, scopes=PASSIVE)
    work = payload(data, content_text="Current budget and specification apply.")
    receipt = ingest(client, headers, work)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(send_worker, loopback, headers, work, receipt, 1)
        try:
            assert entered.wait(12)
            if change == "grant":
                assert client.delete(
                    f"/api/references/{data['budget_a']}/department-grants/{data['grant_budget_a']}",
                    headers=data["admin_a"],
                ).status_code == 200
            else:
                with SessionLocal() as db:
                    if change == "reference":
                        db.get(ReferenceDocument, data["product_a"]).version += 1
                    else:
                        db.get(TaskDefinitionVersion, data["version_a"]).completion_expectations_json = ["Check new limits."]
                    db.commit()
        finally:
            resume.set()
        result = pending.result()
        assert result["status"] == "stale"
        assert result["provider_calls"] == 2
        assert result["delivery"] == "silent" and result["findings"] == []
    current = send_worker(loopback, headers, work, receipt, 2, assistance="deterministic")
    assert current["readiness"] == readiness
    assert current["provider_calls"] == 0


@pytest.mark.parametrize("mode", ["before_provider", "during_provider"])
def test_phase67_process_failure_keeps_admission_bounded_until_renewal(acceptance, monkeypatch, tmp_path, mode):
    client, data = acceptance
    prepare_ai(client, data, monkeypatch, EvidenceProvider())
    _, _, headers = registered(client, data, scopes=PASSIVE)
    _, _, other_app = registered(client, data, scopes=PASSIVE, title="Independent admission")
    work = payload(data, content_text="Prepare the current approved budget and package availability.")
    receipt = ingest(client, headers, work)
    other = ingest(client, other_app, work)
    hourly_boundary = 500000 * 3600
    clock = tmp_path / "clock"
    clock.write_text(str(hourly_boundary + 10), encoding="ascii")
    (tmp_path / "release").touch()
    with independent_worker(tmp_path, "healthy") as healthy:
        with independent_worker(tmp_path, "crashed", mode) as crashed:
            with pytest.raises(httpx.TransportError):
                send_worker(crashed, headers, work, receipt, 1)
        with SessionLocal() as db:
            assert db.query(PassiveGuidanceBudget).one().claimed == 1
            assert db.query(PassiveGuidanceState).one().state["lease_until"] > hourly_boundary + 10
        assert (tmp_path / "crashed.called").exists() == (mode == "during_provider")
        assert (tmp_path / "crashed.claimed").exists() == (mode == "before_provider")
        assert send_worker(healthy, headers, work, receipt, 2)["reason"] == "in_progress"
        assert send_worker(healthy, other_app, work, other, 1)["provider_calls"] == 2
        clock.write_text(str(hourly_boundary + 900), encoding="ascii")
        expired = send_worker(healthy, headers, work, receipt, 3)
        assert expired["reason"] == "budget_exhausted" and expired["provider_calls"] == 0
        clock.write_text(str(hourly_boundary + 3610), encoding="ascii")
        allowed = send_worker(healthy, headers, work, receipt, 4)
        assert allowed["provider_status"] == "completed" and allowed["provider_calls"] == 2
        assert send_worker(healthy, headers, work, receipt, 5)["reason"] == "unchanged"
    with SessionLocal() as db:
        assert sorted(budget.window for budget in db.query(PassiveGuidanceBudget)) == [500000, 500001]


def test_phase67_workers_process_independent_streams_while_a_revision_supersedes_an_inflight_result(
    acceptance, monkeypatch, tmp_path,
):
    client, data = acceptance
    prepare_ai(client, data, monkeypatch, EvidenceProvider())
    _, _, headers = registered(client, data, scopes=PASSIVE)
    _, _, other_app = registered(client, data, title="Independent local app", scopes=PASSIVE)
    _, _, other_tenant = registered(client, data, company="b", owner="admin", scopes=PASSIVE)
    task_b = new_task(data["company_b"], data["role_b"], [])
    current = payload(data, content_text="Current budget and packaging information apply.")
    foreign_work = {**current, "task_definition_id": task_b}
    old_receipt = ingest(client, headers, current)
    independent_receipt = ingest(client, other_app, current)
    foreign_receipt = ingest(client, other_tenant, foreign_work)
    with independent_worker(tmp_path, "one") as first, independent_worker(tmp_path, "two") as second:
        with ThreadPoolExecutor(max_workers=3) as pool:
            active = pool.submit(send_worker, first, headers, current, old_receipt, 1)
            try:
                deadline = monotonic() + 12
                while not active.done() and not (tmp_path / "one.called").exists() and monotonic() < deadline:
                    sleep(0.03)
                assert (tmp_path / "one.called").exists()
                same_company = pool.submit(
                    send_worker, second, other_app, current, independent_receipt, 1, assistance="deterministic",
                )
                different_company = pool.submit(
                    send_worker, second, other_tenant, foreign_work, foreign_receipt, 1, assistance="deterministic",
                )
                revised = {**current, "work_revision": "r2", "content_text": "The inspection note has changed."}
                revised_receipt = ingest(client, headers, revised)
                latest = send_worker(second, headers, revised, revised_receipt, 2, assistance="deterministic")
                assert latest["status"] == "processed" and latest["work_revision"] == "r2"
                assert same_company.result()["provider_calls"] == different_company.result()["provider_calls"] == 0
            finally:
                (tmp_path / "release").touch()
            old = active.result()
            assert old["status"] == "stale" and old["provider_calls"] == 2 and old["findings"] == []
    assert not (tmp_path / "two.called").exists()
