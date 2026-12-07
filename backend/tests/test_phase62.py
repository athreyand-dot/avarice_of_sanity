from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json

import pytest

from app.database import SessionLocal
from app.external_applications import _VerificationBudget
from app.external_authorization import IntegrationScope, authorize_external_request, resolve_external_readiness
from app.intelligence_contracts import IntelligenceError, ReadinessState
from app.models import (
    AuditLog, BehavioralMemory, EvaluationEvent, ExternalApplicationCredential, ExternalIdentityMapping,
    Membership, Submission, User, utc_now,
)
from tests.test_phase5a8 import acceptance
from tests.test_phase61 import add_handoffs, work


BASE = "/api/external-applications"
CAPABILITIES = "/api/integrations/capabilities"
IDENTITY = "/api/integrations/identity"
SCOPES = [scope.value for scope in IntegrationScope]


@pytest.fixture(autouse=True)
def isolated_verification_budget(monkeypatch):
    monkeypatch.setattr("app.external_applications._budget", _VerificationBudget())


def register(client, headers, name="Independent workspace", scopes=SCOPES):
    response = client.post(BASE, headers=headers, json={"name": name, "scopes": scopes})
    assert response.status_code == 201
    return response.json()["id"]


def issue(client, headers, application):
    response = client.post(f"{BASE}/{application}/credentials", headers=headers, json={"valid_days": 2})
    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def make_mapping(client, headers, application, user_id, subject="subject-123"):
    response = client.post(f"{BASE}/{application}/mappings", headers=headers, json={
        "subject": subject, "user_id": user_id,
    })
    assert response.status_code == 201
    return response.json()["id"]


def delegate(client, headers, application, mapping):
    response = client.post("/api/integrations/delegations", headers=headers, json={
        "application_id": application, "mapping_id": mapping,
    })
    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    return response.json()["delegation"]


def external(credential, delegation=None):
    headers = {"Authorization": f"Bearer {credential['secret']}"}
    if delegation is not None:
        headers["X-Kalai-Delegation"] = delegation
    return headers


def test_phase62_management_requires_current_admin_and_scopes_by_tenant(acceptance):
    client, data = acceptance
    first = register(client, data["admin_a"])
    second = register(client, data["admin_b"])
    assert first != second
    assert [item["id"] for item in client.get(BASE, headers=data["admin_a"]).json()] == [first]
    assert [item["id"] for item in client.get(BASE, headers=data["admin_b"]).json()] == [second]
    assert client.post(BASE, headers=data["marketing_a"], json={"name": "Unauthorized"}).status_code == 403
    credential = issue(client, data["admin_a"], first)
    assert client.patch(f"{BASE}/{first}", headers=external(credential), json={"scopes": SCOPES}).status_code == 401
    assert client.get(f"{BASE}/{second}", headers=data["admin_a"]).status_code == 404
    assert client.get(f"{BASE}/{first}/credentials", headers=data["admin_b"]).status_code == 404
    assert client.delete(f"{BASE}/{second}/credentials/{credential['id']}", headers=data["admin_b"]).status_code == 404
    assert client.patch(f"{BASE}/{first}", headers=data["admin_a"], json={
        "name": "Renamed", "description": "Managed by the tenant.",
    }).json()["name"] == "Renamed"
    assert client.post(f"{BASE}/{first}/mappings", headers=data["admin_a"], json={
        "subject": "foreign-employee", "user_id": data["users_b"]["marketing"][0],
    }).status_code == 404


def test_phase62_credential_lifecycle_and_disable_reactivation(acceptance):
    client, data = acceptance
    admin = data["admin_a"]
    application = register(client, admin)
    first = issue(client, admin, application)
    initial = client.get(CAPABILITIES, headers=external(first))
    assert initial.status_code == 200
    assert initial.json() == {
        "application_id": application, "tenant_id": data["company_a"],
        "scopes": sorted(SCOPES), "identity": "application",
    }
    rotating = f"{BASE}/{application}/credentials/{first['id']}/rotate"
    response = client.post(rotating, headers=admin, json={})
    assert response.status_code == 201
    second = response.json()
    assert client.get(CAPABILITIES, headers=external(first)).status_code == 401
    assert client.get(CAPABILITIES, headers=external(second)).status_code == 200
    with SessionLocal() as db:
        db.get(ExternalApplicationCredential, second["id"]).expires_at = utc_now() - timedelta(seconds=1)
        db.commit()
    assert client.get(CAPABILITIES, headers=external(second)).status_code == 401
    third = issue(client, admin, application)
    assert client.patch(f"{BASE}/{application}", headers=admin, json={"enabled": False}).status_code == 200
    assert client.get(CAPABILITIES, headers=external(third)).status_code == 401
    assert client.post(f"{BASE}/{application}/credentials", headers=admin, json={}).status_code == 409
    assert client.patch(f"{BASE}/{application}", headers=admin, json={"enabled": True}).status_code == 200
    assert client.get(CAPABILITIES, headers=external(third)).status_code == 401
    fourth = issue(client, admin, application)
    assert client.delete(f"{BASE}/{application}/credentials/{fourth['id']}", headers=admin).status_code == 204
    assert client.get(CAPABILITIES, headers=external(fourth)).status_code == 401


def test_phase62_invalid_credentials_and_transport_are_denied(acceptance):
    client, data = acceptance
    application = register(client, data["admin_a"], scopes=["identity:resolve"])
    credential = issue(client, data["admin_a"], application)
    headers = external(credential)
    assert client.get(CAPABILITIES, headers=headers).status_code == 403
    assert client.get(IDENTITY, headers=headers).status_code == 403
    for value in ("", "Bearer bad", "Basic invalid", f"Bearer kalai_app_{'0' * 36}.{'x' * 43}"):
        assert client.get(CAPABILITIES, headers={"Authorization": value}).status_code == 401
    raw = credential["secret"]
    changed = raw[:-1] + ("A" if raw[-1] != "A" else "B")
    assert client.get(CAPABILITIES, headers={"Authorization": f"Bearer {changed}"}).status_code == 401
    assert client.get(CAPABILITIES, params={"tenant_id": data["company_b"]}, headers=headers).status_code == 403
    assert client.get(CAPABILITIES, headers={**headers, "X-Tenant-ID": str(data["company_b"])}).status_code == 403
    assert client.get(CAPABILITIES, headers={**headers, "Origin": "https://app.invalid"}).status_code == 403
    assert client.get(CAPABILITIES, headers=[("Authorization", headers["Authorization"])] * 2).status_code == 401
    assert client.patch(f"{BASE}/{application}", headers=data["admin_a"], json={
        "scopes": ["formal_evaluation:write"],
    }).status_code == 422


def test_phase62_employee_delegation_is_session_and_application_bound(acceptance):
    client, data = acceptance
    admin = data["admin_a"]
    employee = data["marketing_a"]
    first_app = register(client, admin, "First")
    second_app = register(client, admin, "Second")
    foreign_app = register(client, data["admin_b"], "First")
    first, second, foreign = [
        issue(client, actor, application) for actor, application in (
            (admin, first_app), (admin, second_app), (data["admin_b"], foreign_app),
        )
    ]
    employee_id = data["users_a"]["marketing"][0]
    other_id = data["users_a"]["manufacturing"][0]
    first_mapping = make_mapping(client, admin, first_app, employee_id)
    second_mapping = make_mapping(client, admin, second_app, other_id)
    make_mapping(client, data["admin_b"], foreign_app, data["users_b"]["admin"][0])
    assert client.post(f"{BASE}/{first_app}/mappings", headers=admin, json={
        "subject": "subject-123", "user_id": other_id,
    }).status_code == 409
    assert client.post("/api/integrations/delegations", headers=employee, json={
        "application_id": second_app, "mapping_id": second_mapping,
    }).status_code == 404
    assert client.get(IDENTITY, headers=external(first, employee["Authorization"].split()[1])).status_code == 403
    delegation = delegate(client, employee, first_app, first_mapping)
    second_delegation = delegate(client, data["manufacturing_a"], second_app, second_mapping)
    assert client.get("/api/me", headers={"Authorization": f"Bearer {delegation}"}).status_code == 401
    assert client.get(IDENTITY, headers=external(first, delegation)).json()["identity"] == "employee"
    assert client.get(IDENTITY, headers=external(second, delegation)).status_code == 403
    assert client.get(IDENTITY, headers=external(foreign, delegation)).status_code == 403
    with SessionLocal() as db:
        for key, proof, expected in ((first, delegation, employee_id), (second, second_delegation, other_id)):
            principal = authorize_external_request(
                db, token=key["secret"], delegation=proof, scope=IntegrationScope.IDENTITY,
            )
            assert principal.user.id == expected
            assert principal.external_subject == "subject-123"
            assert db.get(Membership, principal.membership_id).tenant_id == data["company_a"]
    assert client.post("/api/auth/logout", headers=employee).status_code == 200
    assert client.get(IDENTITY, headers=external(first, delegation)).status_code == 403


@pytest.mark.parametrize("change", ["mapping", "employee", "membership", "scopes", "rotation"])
def test_phase62_delegation_revalidates_current_authority(acceptance, change):
    client, data = acceptance
    member_key = "unauthorized" if change == "membership" else "marketing"
    admin, employee = data["admin_a"], data[f"{member_key}_a"]
    employee_id = data["users_a"][member_key][0]
    application = register(client, admin)
    credential = issue(client, admin, application)
    mapping = make_mapping(client, admin, application, employee_id)
    proof = delegate(client, employee, application, mapping)
    assert client.get(IDENTITY, headers=external(credential, proof)).status_code == 200
    if change == "mapping":
        assert client.delete(f"{BASE}/{application}/mappings/{mapping}", headers=admin).status_code == 204
    elif change == "scopes":
        assert client.patch(f"{BASE}/{application}", headers=admin, json={"scopes": ["capabilities:read"]}).status_code == 200
    elif change == "rotation":
        rotating = f"{BASE}/{application}/credentials/{credential['id']}/rotate"
        response = client.post(rotating, headers=admin, json={})
        assert response.status_code == 201
        credential = response.json()
    else:
        with SessionLocal() as db:
            if change == "employee":
                db.get(User, employee_id).is_active = False
            else:
                membership = db.query(Membership).filter_by(user_id=employee_id, tenant_id=data["company_a"]).one()
                db.delete(membership)
            db.commit()
            if change == "membership":
                assert db.get(ExternalIdentityMapping, mapping) is None
                db.add(Membership(user_id=employee_id, tenant_id=data["company_a"], role="user", subroles=[data["role_a"]]))
                db.commit()
    assert client.get(IDENTITY, headers=external(credential, proof)).status_code == 403


def test_phase62_internal_readiness_uses_current_role_and_upstream_permissions(acceptance, monkeypatch):
    client, data = acceptance
    add_handoffs(client, data)
    monkeypatch.setattr("app.evaluations.create_provider", lambda: pytest.fail("Integration reached inference"))
    admin, employee = data["admin_a"], data["marketing_a"]
    application = register(client, admin)
    credential = issue(client, admin, application)
    mapping = make_mapping(client, admin, application, data["users_a"]["marketing"][0])
    proof = delegate(client, employee, application, mapping)
    readiness = work(data, "readiness")

    def run(request=readiness, delegation=proof):
        with SessionLocal() as db:
            return resolve_external_readiness(db, token=credential["secret"], delegation=delegation, request=request)

    with pytest.raises(IntelligenceError):
        run(delegation="unverified")
    with pytest.raises(IntelligenceError):
        run(request=work(data, "requested_review"))
    assert run().readiness == ReadinessState.READY
    assert client.delete(
        f"/api/references/{data['budget_a']}/department-grants/{data['grant_budget_a']}", headers=admin,
    ).status_code == 200
    after = run()
    assert after.readiness == ReadinessState.UNAUTHORIZED_UPSTREAM_WORK
    assert {item["reference_id"] for item in after.upstream} == {data["product_a"]}
    with SessionLocal() as db:
        member = db.query(Membership).filter_by(
            user_id=data["users_a"]["marketing"][0], tenant_id=data["company_a"],
        ).one()
        member.subroles = []
        db.commit()
    with pytest.raises(IntelligenceError) as denied:
        run()
    assert denied.value.status_code == 403


def test_phase62_secrets_are_one_time_and_authentication_does_not_persist_evaluations(acceptance, caplog):
    client, data = acceptance
    admin = data["admin_a"]
    application = register(client, admin)
    key = issue(client, admin, application)
    secret = key["secret"]
    mapping = make_mapping(client, admin, application, data["users_a"]["marketing"][0])
    proof = delegate(client, data["marketing_a"], application, mapping)
    assert client.get(IDENTITY, headers=external(key, proof)).status_code == 200
    assert client.get(CAPABILITIES, headers=external(key)).status_code == 200
    listed = client.get(f"{BASE}/{application}/credentials", headers=admin).json()
    assert set(listed[0]) == {"id", "application_id", "created_by_user_id", "created_at", "expires_at", "revoked_at"}
    with SessionLocal() as db:
        stored = db.get(ExternalApplicationCredential, key["id"])
        audits = db.query(AuditLog).filter_by(tenant_id=data["company_a"]).all()
        metadata = json.dumps([record.details_json for record in audits]) + caplog.text
        assert len(stored.secret_digest) == 64
        assert all(secret not in value and proof not in value for value in (stored.secret_digest, metadata))
        assert {"external_application_registered", "external_credential_issued", "external_mapping_created",
                "external_delegation_issued"} <= {record.action for record in audits}
        assert not any(db.query(model).count() for model in (EvaluationEvent, BehavioralMemory, Submission))


def test_phase62_concurrent_registration_issuance_and_rotation(acceptance):
    client, data = acceptance
    admin = data["admin_a"]

    def concurrent_post(path, payload):
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(lambda _: client.post(path, headers=admin, json=payload), range(2)))

    created = concurrent_post(BASE, {"name": "Collision", "scopes": SCOPES})
    assert sorted(response.status_code for response in created) == [201, 409]
    application = next(response.json()["id"] for response in created if response.status_code == 201)
    issuance = concurrent_post(f"{BASE}/{application}/credentials", {})
    assert sorted(response.status_code for response in issuance) == [201, 409]
    first = next(response.json() for response in issuance if response.status_code == 201)
    rotations = concurrent_post(f"{BASE}/{application}/credentials/{first['id']}/rotate", {})
    assert sorted(response.status_code for response in rotations) == [201, 409]
    current = next(response.json() for response in rotations if response.status_code == 201)
    assert client.get(CAPABILITIES, headers=external(first)).status_code == 401
    assert client.get(CAPABILITIES, headers=external(current)).status_code == 200


def test_phase62_authentication_rate_limit_bounds_unauthenticated_audits(acceptance, monkeypatch):
    client, _ = acceptance
    with SessionLocal() as db:
        before = db.query(AuditLog).filter_by(action="external_authorization_denied").count()
    monkeypatch.setattr("app.external_applications.monotonic", lambda: 360)
    for _ in range(60):
        assert client.get(CAPABILITIES).status_code == 401
    response = client.get(CAPABILITIES)
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action="external_authorization_denied").count() - before == 60
