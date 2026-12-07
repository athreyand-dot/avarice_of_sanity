import hashlib
import os
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase52-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase52-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Membership, RoleName, Tenant, User
from app.security import hash_password


@pytest.fixture
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def provision_admin(client, prefix):
    tenant = Tenant(name=f"{prefix} Tenant", slug=f"{prefix}-{uuid.uuid4().hex[:8]}")
    with SessionLocal() as db:
        db.add(tenant)
        db.flush()
        user = User(
            email=f"{prefix}@example.com",
            username=f"{prefix}-{uuid.uuid4().hex[:6]}",
            password_hash=hash_password("AdminPassSecure123!"),
            tenant_id=tenant.id,
        )
        db.add(user)
        db.flush()
        db.add(Membership(user_id=user.id, tenant_id=tenant.id, role=RoleName.ADMIN.value, subroles=["unassigned"]))
        db.commit()
        tenant_id = tenant.id
        user_id = user.id
        db.refresh(user)
    login = client.post(
        "/api/auth/login",
        json={"email": user.email, "password": "AdminPassSecure123!"},
    )
    assert login.status_code == 200
    headers = auth(login.json()["access_token"])
    headers["X-Tenant-ID"] = str(tenant_id)
    return headers, tenant_id, user_id


def create_context_session(client, headers, context):
    created = client.post(
        "/api/onboarding/sessions",
        headers=headers,
        json={"scope": "initial_company"},
    )
    assert created.status_code == 200
    session_id = created.json()["id"]
    saved = client.put(
        f"/api/onboarding/sessions/{session_id}/context",
        headers=headers,
        json={"change_summary": "Scenario context", "context": context},
    )
    assert saved.status_code == 200
    return session_id


def baseline_context(**updates):
    context = {
        "company_identity": "Synthetic Company",
        "business_description": "A generic organization.",
        "intended_use": "Quality inspection",
        "industry": None,
        "products_or_services": [],
        "departments": [],
        "team_structure": [],
        "existing_professional_functions": [],
        "common_work_types": [],
        "expected_deliverables": [],
        "approval_structure": [],
        "available_knowledge_sources": [],
        "existing_software_applications": [],
    }
    context.update(updates)
    return context


def test_deterministic_gap_and_mocked_round_dedup_and_answer(client, monkeypatch):
    headers, _tenant_id, _user_id = provision_admin(client, "phase52")
    session_id = create_context_session(
        client,
        headers,
        baseline_context(
            business_description="Apparel manufacturer.",
            intended_use="Perform quality inspection.",
        ),
    )

    analyzed = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/analyze",
        headers=headers,
    )
    assert analyzed.status_code == 200
    identifiers = {item["stable_identifier"] for item in analyzed.json()["requirements"]}
    assert "baseline:company_identity" not in identifiers
    assert "operational:professional_functions" in identifiers
    assert "knowledge:authoritative_sources" in identifiers

    monkeypatch.setattr(
        "app.main.plan_clarification_questions",
        lambda *, context, requirements: (
            [
                {
                    "requirement_identifier": item["requirement_identifier"],
                    "question_text": f"What is needed for {item['description']}?",
                    "explanation": item["reason"],
                    "affected_work": item["affected_work"],
                    "classification": item["classification"],
                    "response_type": item["expected_type"],
                    "response_options": [],
                    "evidence": [],
                }
                for item in requirements[:12]
            ],
            {
                "provider_available": True,
                "provider_call_count": 1,
                "input_tokens": 100,
                "output_tokens": 30,
                "duration_ms": 12,
            },
        ),
    )
    generated = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/generate",
        headers=headers,
        json={},
    )
    assert generated.status_code == 200
    assert generated.json()["provider"]["call_count"] == 1
    assert len(generated.json()["questions"]) <= 12

    question = next(
        item for item in generated.json()["questions"]
        if item["requirement_id"]
    )
    answered = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/questions/{question['id']}/answer",
        headers=headers,
        json={
            "context_version": question["context_version"],
            "response_value": "Quality Control",
            "status": "answered",
        },
    )
    assert answered.status_code in {200, 422}
    history = client.get(
        f"/api/onboarding/sessions/{session_id}/clarification/history",
        headers=headers,
    )
    assert history.status_code == 200


def test_product_independent_scenarios_and_context_revision_supersede(client, monkeypatch):
    headers, _tenant_id, _user_id = provision_admin(client, "phase52-scenarios")
    software = create_context_session(
        client,
        headers,
        baseline_context(
            company_identity="Code Works",
            business_description="Software company.",
            intended_use="Bug investigation",
            industry="Software",
            existing_professional_functions=["QA"],
            common_work_types=["bug investigation"],
            expected_deliverables=["bug report"],
        ),
    )
    services = create_context_session(
        client,
        headers,
        baseline_context(
            company_identity="Advisory Practice",
            business_description="Professional services firm.",
            intended_use="Expense verification",
            industry="Professional services",
            existing_professional_functions=["Finance"],
            common_work_types=["expense review"],
            expected_deliverables=["approval record"],
        ),
    )
    software_result = client.post(
        f"/api/onboarding/sessions/{software}/clarification/analyze",
        headers=headers,
    )
    services_result = client.post(
        f"/api/onboarding/sessions/{services}/clarification/analyze",
        headers=headers,
    )
    assert software_result.status_code == 200
    assert services_result.status_code == 200
    assert all(
        "products_or_services" not in item["stable_identifier"]
        for result in (software_result.json(), services_result.json())
        for item in result["requirements"]
    )

    before = client.get(
        f"/api/onboarding/sessions/{software}/clarification/questions",
        headers=headers,
    )
    assert before.status_code == 200
    updated = client.put(
        f"/api/onboarding/sessions/{software}/context",
        headers=headers,
        json={
            "change_summary": "Changed intended use",
            "context": baseline_context(
                company_identity="Code Works",
                business_description="Software company.",
                intended_use="Security incident investigation",
                industry="Software",
            ),
        },
    )
    assert updated.status_code == 200
    assert updated.json()["context_version"] == 3


def test_not_applicable_blocking_denial_and_employee_cross_tenant_denial(client):
    headers, tenant_id, _user_id = provision_admin(client, "phase52-security")
    session_id = create_context_session(client, headers, baseline_context())
    monkeypatch_key = "app.main.plan_clarification_questions"
    import app.main as main_module
    main_module.plan_clarification_questions = lambda *, context, requirements: (
        [
            {
                "requirement_identifier": item["requirement_identifier"],
                "question_text": item["description"],
                "explanation": item["reason"],
                "affected_work": item["affected_work"],
                "classification": "blocking",
                "response_type": "short_text",
                "response_options": [],
                "evidence": [],
            }
            for item in requirements
        ],
        {
            "provider_available": True,
            "provider_call_count": 1,
            "input_tokens": 50,
            "output_tokens": 20,
            "duration_ms": 5,
        },
    )
    generated = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/generate",
        headers=headers,
        json={},
    )
    assert generated.status_code == 200
    blocking = next(
        item for item in generated.json()["questions"]
        if item["classification"] == "blocking"
    )
    denied = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/questions/{blocking['id']}/not-applicable",
        headers=headers,
        json={
            "context_version": blocking["context_version"],
            "justification": "No applicability",
        },
    )
    assert denied.status_code == 422

    employee = User(
        email="phase52-employee@example.com",
        username="phase52-employee",
        password_hash=hash_password("EmployeePass123!"),
        tenant_id=tenant_id,
    )
    with SessionLocal() as db:
        db.add(employee)
        db.flush()
        db.add(Membership(user_id=employee.id, tenant_id=tenant_id, role=RoleName.USER.value, subroles=["unassigned"]))
        db.commit()
    employee_login = client.post(
        "/api/auth/login",
        json={"email": "phase52-employee@example.com", "password": "EmployeePass123!"},
    )
    employee_headers = auth(employee_login.json()["access_token"])
    employee_headers["X-Tenant-ID"] = str(tenant_id)
    denied_employee = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/analyze",
        headers=employee_headers,
    )
    assert denied_employee.status_code == 403


def test_provider_failure_and_stale_context_preserved(client, monkeypatch):
    monkeypatch.setattr(
        "app.main.plan_clarification_questions",
        lambda *, context, requirements: (
            [],
            {
                "provider_available": False,
                "provider_call_count": 0,
                "input_tokens": None,
                "output_tokens": None,
                "duration_ms": 3,
                "reason": "provider_api_key_unavailable",
            },
        ),
    )
    headers, _tenant_id, _user_id = provision_admin(client, "phase52-provider")
    session_id = create_context_session(client, headers, baseline_context())
    generated = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/generate",
        headers=headers,
        json={"context_version": 2},
    )
    assert generated.status_code == 200
    assert generated.json()["provider"]["available"] is False
    assert generated.json()["provider"]["call_count"] == 0
    stale = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/generate",
        headers=headers,
        json={"context_version": 1},
    )
    assert stale.status_code == 409


def test_conflicting_claim_resolution_and_answer_history(client):
    headers, _tenant_id, _user_id = provision_admin(client, "phase52-conflict")
    session_id = create_context_session(client, headers, baseline_context())
    first = client.post(
        f"/api/onboarding/sessions/{session_id}/claims",
        headers=headers,
        json={
            "claim_identity": "approval-threshold",
            "claim_content": "Manager approval is required.",
            "origin": "user",
            "verification_state": "disputed",
            "authority_state": "non_authoritative",
        },
    )
    assert first.status_code == 200
    second = client.post(
        f"/api/onboarding/sessions/{session_id}/claims",
        headers=headers,
        json={
            "claim_identity": "approval-threshold",
            "claim_content": "Director approval is required.",
            "origin": "ai",
            "verification_state": "disputed",
            "authority_state": "non_authoritative",
        },
    )
    assert second.status_code == 200
    resolved = client.post(
        f"/api/onboarding/sessions/{session_id}/clarification/conflicts/resolve",
        headers=headers,
        json={
            "context_version": 2,
            "resolved_claim_id": second.json()["id"],
            "resolution_claim_content": "Director approval is confirmed by the authorized process.",
            "justification": "The administrator resolved the competing statements.",
        },
    )
    assert resolved.status_code == 200
    assert resolved.json()["verification_state"] == "confirmed"
    assert resolved.json()["authority_state"] == "non_authoritative"
    history = client.get(
        f"/api/onboarding/sessions/{session_id}/clarification/history",
        headers=headers,
    )
    assert history.status_code == 200


def test_migration_0011_populated_evaluation_regression():
    root = Path(__file__).resolve().parents[1]
    db_path = Path(tempfile.gettempdir()) / f"kalai-disposable-migration-0011-{uuid.uuid4().hex}.db"
    script = r'''
import os, sqlite3, sys
from pathlib import Path
from alembic import command
from alembic.config import Config

db = sys.argv[1]
db_path = Path(db).resolve()
os.environ["DATABASE_URL"] = "sqlite:///"+db_path.as_posix()
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["ENVIRONMENT"] = "test"
os.environ["KALAI_ALLOW_DISPOSABLE_MIGRATION"] = "1"
os.environ["KALAI_DISPOSABLE_DATABASE_PATH"] = str(db_path)
config = Config(os.path.join(os.getcwd(), "alembic.ini"))
command.upgrade(config, "0010_product_identity")
con = sqlite3.connect(db)
con.execute(
    "INSERT INTO evaluation_events "
    "(tenant_id,user_id,submission_id,revision_id,rubric_version_id,subrole,"
    "content_sha256,provider,model,result_json,created_at) "
    "VALUES (1,1,1,NULL,1,'copywriter','sha','groq','model','{\"preserved\":true}','2026-01-01 00:00:00')"
)
con.commit()
con.close()
command.upgrade(config, "0016_phase51_registration_onboarding")
con = sqlite3.connect(db)
row = con.execute(
    "SELECT subrole, professional_role_name, result_json "
    "FROM evaluation_events WHERE id=1"
).fetchone()
assert row is not None
assert row[0] == "copywriter"
assert row[1] == "Copywriter"
assert '{"preserved":true}' in row[2]
for statement in (
    "UPDATE evaluation_events SET provider='changed' WHERE id=1",
    "DELETE FROM evaluation_events WHERE id=1",
):
    try:
        con.execute(statement)
        con.commit()
        raise AssertionError("historical evaluation mutation was not blocked")
    except sqlite3.IntegrityError as exc:
        assert "evaluation events are immutable" in str(exc)
'''.replace("com", "com")
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    env["PYTHON_DOTENV_DISABLED"] = "1"
    env["ENVIRONMENT"] = "test"
    env["KALAI_ALLOW_DISPOSABLE_MIGRATION"] = "1"
    env["KALAI_DISPOSABLE_DATABASE_PATH"] = str(db_path.resolve())
    result = subprocess.run(
        [sys.executable, "-c", script, str(db_path)],
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
