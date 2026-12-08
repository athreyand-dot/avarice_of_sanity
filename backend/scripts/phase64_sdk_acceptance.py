"""Invoke explicitly with pytest. Exercises the packaged SDK over a real loopback socket."""

from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from threading import Thread
from time import monotonic, sleep

import pytest
import uvicorn
import httpx

from app.database import SessionLocal, engine
from app.config import settings
from app.external_applications import _VerificationBudget
from app.main import app
from app.migration_safety import validate_isolated_sqlite_database_url
from app.models import AuthSession, BehavioralMemory, EvaluationEvent, ExternalIdentityMapping, ExternalWorkReceipt, Submission, utc_now
from app.security import decode_access_token
from tests.test_phase5a8 import acceptance, _login
from tests.test_phase61 import add_handoffs
from tests.test_phase62 import BASE
from tests.test_phase63 import new_task, payload, setup_application, upload
from tests.test_phase65 import SCOPES, EvidenceProvider, accounting_employee, configured_budget_task, ingest, prepare_ai, registered
from tests.test_phase66 import EVENTS, PASSIVE


@pytest.fixture
def loopback(acceptance, monkeypatch):
    validate_isolated_sqlite_database_url(str(engine.url))
    # Each temporary server starts with the verification budget of a fresh worker.
    monkeypatch.setattr("app.external_applications._budget", _VerificationBudget())
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", access_log=False, log_config=None))
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = monotonic() + 10
            while not server.started and worker.is_alive() and monotonic() < deadline:
                sleep(0.02)
            assert server.started, "Isolated backend did not start"
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            assert not worker.is_alive(), "Isolated backend did not stop"


def test_phase64_sdk_over_isolated_http(acceptance, loopback, monkeypatch, tmp_path):
    client, data = acceptance
    monkeypatch.setattr("app.evaluations.create_provider", lambda: pytest.fail("SDK ingestion reached inference"))
    monkeypatch.setattr("app.evaluations.create_image_provider", lambda: pytest.fail("SDK ingestion reached vision"))
    add_handoffs(client, data)
    artifact = upload(client, data["manufacturing_a"], image=True)
    lot_task = new_task(data["company_a"], data["role_a"], [
        {"key": "lot", "label": "Lot", "type": "short_text", "required": True},
    ], "image")
    accounting_task = new_task(data["company_b"], data["role_b"], [
        {"key": "reporting_period", "label": "Reporting period", "type": "short_text", "required": True},
    ])
    secrets = []

    def application(title, **kwargs):
        registration, key, proof = setup_application(client, kwargs.pop("data", data), title=title, **kwargs)
        assert proof.status_code == 201
        result = {"application": registration, "credential": key["secret"], "delegation": proof.json()["delegation"]}
        secrets.extend((result["credential"], result["delegation"]))
        return result, key["id"]

    marketing, _ = application("SDK marketing")
    manufacturing, _ = application("SDK manufacturing", owner="manufacturing", artifact=artifact)
    accounting, _ = application("SDK accounting", company="b", owner="admin")
    second, _ = application("SDK second app")
    revoked, revoked_id = application("SDK revoked credential")
    disabled, _ = application("SDK disabled app")
    scope, _ = application("SDK missing scope", scopes=("identity:resolve",))
    removed, _ = application("SDK removed mapping")
    expired_data = dict(data, marketing_a=_login(client, data["users_a"]["marketing"][1], data["company_a"]))
    expired, _ = application("SDK expired employee session", data=expired_data)
    jti = decode_access_token(expired_data["marketing_a"]["Authorization"].split()[1])["jti"]
    with SessionLocal() as db:
        db.query(AuthSession).filter_by(jti=jti).one().expires_at = utc_now() - timedelta(seconds=1)
        mapping_id = db.query(ExternalIdentityMapping).filter_by(application_id=removed["application"]).one().id
        db.commit()
    admin = data["admin_a"]
    assert client.delete(f"{BASE}/{revoked['application']}/credentials/{revoked_id}", headers=admin).status_code == 204
    assert client.patch(f"{BASE}/{disabled['application']}", headers=admin, json={"enabled": False}).status_code == 200
    assert client.delete(f"{BASE}/{removed['application']}/mappings/{mapping_id}", headers=admin).status_code == 204
    assert client.put(
        f"{BASE}/{marketing['application']}/work-operations/marketing",
        headers=admin, json={"task_definition_id": data["task_a"]},
    ).status_code == 200
    secrets.append(admin["Authorization"].split()[1])
    fixture = {
        "baseUrl": loopback,
        "marketing": marketing, "manufacturing": manufacturing, "accounting": accounting, "second": second,
        "revoked": revoked, "disabled": disabled, "scope": scope, "removed": removed, "expired": expired,
        "marketingTask": data["task_a"], "manufacturingTask": lot_task, "accountingTask": accounting_task,
        "artifactId": artifact, "accountingReference": data["budget_a"], "manufacturingReference": data["product_a"],
        "grantId": data["grant_budget_a"], "adminAuthorization": admin["Authorization"], "tenant": data["company_a"],
    }
    sdk = Path(__file__).resolve().parents[2] / "kalai-sdk"
    assert (sdk / "dist" / "index.js").is_file(), "Build the SDK before running host acceptance"
    result = subprocess.run(
        ["node", "tests/integration.test.mjs"], cwd=sdk, input=json.dumps(fixture),
        capture_output=True, text=True, timeout=90,
    )
    output = result.stdout + result.stderr
    for secret in secrets:
        output = output.replace(secret, "[redacted]")
    if result.returncode:
        report = tmp_path / "phase64-host-failure.txt"
        report.write_text(output, encoding="utf-8")
        pytest.fail(f"SDK acceptance failed. Redacted report: {report}\n{output}")
    print(output, end="")
    with SessionLocal() as db:
        assert db.query(ExternalWorkReceipt).filter_by(work_id="sdk-retry").count() == 1
        assert db.query(ExternalWorkReceipt).filter_by(work_id="sdk-concurrent").count() == 1
        assert not any(db.query(model).count() for model in (Submission, EvaluationEvent, BehavioralMemory))


def test_phase65_guidance_over_isolated_http(acceptance, loopback, monkeypatch, tmp_path):
    client, data = acceptance
    provider = EvidenceProvider()
    prepare_ai(client, data, monkeypatch, provider)
    tasks = {
        "marketing": data["task_a"],
        "manufacturing": new_task(data["company_a"], data["role_a"], [
            {"key": "gauge_reading", "label": "Gauge reading", "type": "number", "maximum": 2.7, "required": True},
        ]),
        "accounting": configured_budget_task(data),
    }
    contexts = {}
    employee_data = accounting_employee(data)
    for owner, task_id in tasks.items():
        _, key, proof = setup_application(client, employee_data, title=f"SDK guidance {owner}", scopes=SCOPES, owner=owner)
        assert proof.status_code == 201
        contexts[owner] = {"credential": key["secret"], "delegation": proof.json()["delegation"], "task": task_id}
    fixture = {"baseUrl": loopback, "contexts": contexts, "budget": data["budget_a"], "product": data["product_a"]}
    sdk = Path(__file__).resolve().parents[2] / "kalai-sdk"
    result = subprocess.run(
        ["node", "tests/guidance.integration.test.mjs"], cwd=sdk, input=json.dumps(fixture),
        capture_output=True, text=True, timeout=90,
    )
    output = result.stdout + result.stderr
    for item in contexts.values():
        output = output.replace(item["credential"], "[redacted]").replace(item["delegation"], "[redacted]")
    if result.returncode:
        failure = tmp_path / "phase64-host-failure.txt"
        failure.write_text(output, encoding="utf-8")
        pytest.fail(f"SDK guidance failed. Redacted report: {failure}\n{output}")
    print(output, end="")
    assert len(provider.contexts) == 1
    with SessionLocal() as db:
        assert not any(db.query(model).count() for model in (Submission, EvaluationEvent, BehavioralMemory))


def test_phase66_passive_host_over_isolated_http(acceptance, loopback, monkeypatch, tmp_path):
    client, data = acceptance
    provider = EvidenceProvider()
    prepare_ai(client, data, monkeypatch, provider)
    tasks = {
        "marketing": data["task_a"],
        "manufacturing": new_task(data["company_a"], data["role_a"], [
            {"key": "gauge_reading", "label": "Gauge reading", "type": "number", "maximum": 2.7, "required": True},
        ]),
        "accounting": configured_budget_task(data),
    }
    contexts = {}
    employees = accounting_employee(data)
    for owner, task_id in tasks.items():
        _, key, proof = setup_application(client, employees, title=f"Passive {owner}", scopes=PASSIVE, owner=owner)
        assert proof.status_code == 201
        contexts[owner] = {"credential": key["secret"], "delegation": proof.json()["delegation"], "task": task_id}
    sdk = Path(__file__).resolve().parents[2] / "kalai-sdk"
    result = subprocess.run(
        ["node", "tests/passive.integration.test.mjs"], cwd=sdk,
        input=json.dumps({"baseUrl": loopback, "contexts": contexts}), capture_output=True, text=True, timeout=90,
    )
    output = result.stdout + result.stderr
    for item in contexts.values():
        output = output.replace(item["credential"], "[redacted]").replace(item["delegation"], "[redacted]")
    if result.returncode:
        failure = tmp_path / "phase64-host-failure.txt"
        failure.write_text(output, encoding="utf-8")
        pytest.fail(f"Passive SDK acceptance failed. Redacted report: {failure}\n{output}")
    print(output, end="")
    assert len(provider.contexts) == 1
    with SessionLocal() as db:
        assert not any(db.query(model).count() for model in (Submission, EvaluationEvent, BehavioralMemory))


WORKER = """
import os
import socket
import sys
from pathlib import Path
from threading import Thread
from time import monotonic, sleep
from scripts.run_phase64_sdk_acceptance import _loopback_only
socket.socket.connect = _loopback_only(socket.socket.connect)
socket.socket.connect_ex = _loopback_only(socket.socket.connect_ex)
from app import evaluations, passive_guidance, reference_embeddings, reference_retrieval
from app.config import settings
from app.database import engine
from app.main import app
from app.migration_safety import validate_isolated_sqlite_database_url
from tests.conftest import _test_embedding
from tests.test_phase65 import EvidenceProvider
import uvicorn
root, suffix, port, expected, mode = sys.argv[1:]
root = Path(root)
assert validate_isolated_sqlite_database_url(str(engine.url)) == Path(expected)
settings.PASSIVE_AI_PER_APP_HOUR = 1
if (root / 'clock').exists():
    passive_guidance.time = lambda: int((root / 'clock').read_text())
if mode == "before_provider":
    def stop_after_claim(*_args, **_kwargs):
        (root / (suffix + '.claimed')).touch()
        os._exit(71)
    passive_guidance._complete_ai = stop_after_claim
def observe():
    (root / (suffix + '.called')).touch()
    if mode == "during_provider":
        os._exit(72)
    end = monotonic() + 15
    while not (root / 'release').exists() and monotonic() < end:
        sleep(0.02)
evaluations.create_provider = lambda: EvidenceProvider(block=observe)
reference_embeddings.embed_passages = lambda texts: [_test_embedding(text) for text in texts]
reference_retrieval.embed_query = _test_embedding
server = uvicorn.Server(uvicorn.Config(
    app, host='127.0.0.1', port=int(port), lifespan='off', access_log=False, log_level='critical',
))
def stop_when_requested():
    while not (root / (suffix + '.stop')).exists():
        sleep(0.05)
    server.should_exit = True
Thread(target=stop_when_requested, daemon=True).start()
server.run()
"""


@contextmanager
def independent_worker(root, name, mode="normal"):
    with socket.socket() as port_socket:
        port_socket.bind(("127.0.0.1", 0))
        port = port_socket.getsockname()[1]
    expected = validate_isolated_sqlite_database_url(str(engine.url))
    process = subprocess.Popen(
        [sys.executable, "-c", WORKER, str(root), name, str(port), str(expected), mode],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={**os.environ, "SECRET_KEY": settings.SECRET_KEY},
    )
    url = f"http://127.0.0.1:{port}"
    try:
        deadline = monotonic() + 20
        while monotonic() < deadline and process.poll() is None:
            try:
                httpx.get(f"{url}/openapi.json", timeout=1, trust_env=False).raise_for_status()
                break
            except httpx.HTTPError:
                sleep(0.1)
        else:
            pytest.fail("Independent passive worker did not start")
        yield url
    finally:
        (root / f"{name}.stop").touch()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            if sys.platform == "win32":
                subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=10)
            else:
                process.terminate()
            process.wait(timeout=10)


def test_phase66_independent_processes_share_claim_and_budget(acceptance, monkeypatch, tmp_path):
    client, data = acceptance
    prepare_ai(client, data, monkeypatch, EvidenceProvider())
    _, _, headers = registered(client, data, scopes=PASSIVE)
    work = payload(data)
    other = {**work, "work_id": "separate-work"}
    first_id, other_id = ingest(client, headers, work), ingest(client, headers, other)

    def submit(origin, content, receipt, sequence):
        response = httpx.post(origin + EVENTS, trust_env=False, timeout=25, headers=headers, json={
            "version": "1", "event_id": f"worker-{sequence}", "sequence": sequence, "kind": "checkpoint",
            "assistance": "ai", "ingestion_id": receipt, "work": content,
        })
        assert response.status_code == 200, response.text
        return response.json()

    with ExitStack() as stack:
        first = stack.enter_context(independent_worker(tmp_path, "one"))
        second = stack.enter_context(independent_worker(tmp_path, "two"))
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(submit, first, work, first_id, 1)
            try:
                deadline = monotonic() + 12
                while not pending.done() and not (tmp_path / "one.called").exists() and monotonic() < deadline:
                    sleep(0.03)
                if pending.done() and not (tmp_path / "one.called").exists():
                    completed = pending.result()
                    pytest.fail(f"Worker returned before inference: {completed['status']}/{completed['reason']}")
                assert (tmp_path / "one.called").exists()
                assert submit(second, work, first_id, 1)["reason"] == "duplicate"
                assert submit(second, other, other_id, 1)["reason"] == "budget_exhausted"
                assert submit(second, work, first_id, 2)["reason"] == "in_progress"
            finally:
                (tmp_path / "release").touch()
            result = pending.result()
            assert result["provider_calls"] == 2
            assert result["status"] == "stale" and not result["findings"]
    assert not (tmp_path / "two.called").exists()
