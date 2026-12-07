import os
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase5a5-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase5a5-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["GROQ_API_KEY"] = ""

from app.database import Base, SessionLocal, engine
from app.main import app, _require_current_evaluation_reference_access
from app.models import (
    AuditLog,
    ClarificationRequirement,
    Membership,
    OrganizationalRelationship,
    RoleName,
    Tenant,
    User,
)
from app.organizational_evidence import build_evidence_inventory
from app.reference_retrieval import retrieve_reference_chunks
from app.security import hash_password


PASSWORD = "Phase5A5-Disposable-Test!"


def _create_company(name, members):
    with SessionLocal() as db:
        tenant = Tenant(
            name=name,
            slug=f"{name.lower().replace(' ', '-')}-{uuid.uuid4().hex[:8]}",
        )
        db.add(tenant)
        db.flush()
        created = {}
        for key, role in members.items():
            suffix = uuid.uuid4().hex[:10]
            user = User(
                email=f"phase5a5-{suffix}@example.com",
                username=f"phase5a5-{suffix}",
                password_hash=hash_password(PASSWORD),
                tenant_id=tenant.id,
            )
            db.add(user)
            db.flush()
            db.add(Membership(
                user_id=user.id,
                tenant_id=tenant.id,
                role=role,
                subroles=["copywriter"] if key != "no_role" else [],
            ))
            created[key] = (user.id, user.email)
        db.commit()
        return tenant.id, created


def _login(client, email, tenant_id):
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {
        "Authorization": f"Bearer {response.json()['access_token']}",
        "X-Tenant-ID": str(tenant_id),
    }


def _create_department(client, headers, name):
    response = client.post(
        "/api/organizational/departments",
        headers=headers,
        json={"name": name},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _add_member(client, headers, department_id, user_id):
    response = client.post(
        f"/api/organizational/departments/{department_id}/members",
        headers=headers,
        json={"user_id": user_id},
    )
    assert response.status_code == 200, response.text


def _create_reference(client, headers, *, slug, title, department_id, content):
    response = client.post(
        "/api/references",
        headers=headers,
        json={
            "slug": slug,
            "title": title,
            "markdown_content": content,
            "subrole": "copywriter",
            "category": "brand_guidelines",
            "approval_status": "approved",
            "department_id": department_id,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _grant(client, headers, reference_id, department_id, operations):
    response = client.post(
        f"/api/references/{reference_id}/department-grants",
        headers=headers,
        json={
            "department_id": department_id,
            "operations": operations,
            "allowed_roles": ["copywriter"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_department_access_is_tenant_role_operation_and_revocation_scoped(monkeypatch):
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    monkeypatch.setattr("app.clarification.settings.GROQ_API_KEY", "")

    with TestClient(app) as client:
        tenant_a, users_a = _create_company(
            "Phase 5A5 Company A",
            {
                "admin": RoleName.ADMIN.value,
                "marketing": RoleName.USER.value,
                "multi": RoleName.USER.value,
                "no_role": RoleName.USER.value,
                "mekanic": RoleName.MEKANIC.value,
            },
        )
        tenant_b, users_b = _create_company(
            "Phase 5A5 Company B",
            {
                "admin": RoleName.ADMIN.value,
                "marketing": RoleName.USER.value,
            },
        )
        admin_a = _login(client, users_a["admin"][1], tenant_a)
        marketing_a = _login(client, users_a["marketing"][1], tenant_a)
        multi_a = _login(client, users_a["multi"][1], tenant_a)
        no_role_a = _login(client, users_a["no_role"][1], tenant_a)
        meka_a = _login(client, users_a["mekanic"][1], tenant_a)
        admin_b = _login(client, users_b["admin"][1], tenant_b)
        marketing_b = _login(client, users_b["marketing"][1], tenant_b)

        marketing_dept_a = _create_department(client, admin_a, "Marketing")
        accounting_dept_a = _create_department(client, admin_a, "Accounting")
        manufacturing_dept_a = _create_department(client, admin_a, "Manufacturing")
        marketing_dept_b = _create_department(client, admin_b, "Marketing")
        accounting_dept_b = _create_department(client, admin_b, "Accounting")
        _add_member(client, admin_a, marketing_dept_a, users_a["marketing"][0])
        _add_member(client, admin_a, marketing_dept_a, users_a["multi"][0])
        _add_member(client, admin_a, marketing_dept_a, users_a["admin"][0])
        _add_member(client, admin_a, accounting_dept_a, users_a["multi"][0])
        _add_member(client, admin_a, marketing_dept_a, users_a["no_role"][0])
        _add_member(client, admin_b, marketing_dept_b, users_b["marketing"][0])

        shared_a = _create_reference(
            client, admin_a, slug="accounting-shared",
            title="Campaign budget approval procedures", department_id=accounting_dept_a,
            content="Campaign budget invoices use the approved shared accounting procedure.",
        )
        private_a = _create_reference(
            client, admin_a, slug="accounting-private",
            title="Restricted accounting procedure", department_id=accounting_dept_a,
            content="Restricted ledger forecast: violet-otter-7391.",
        )
        product_a = _create_reference(
            client, admin_a, slug="manufacturing-product",
            title="Authorized product information", department_id=manufacturing_dept_a,
            content="Product launch details describe the approved campaign product specification.",
        )
        read_only_a = _create_reference(
            client, admin_a, slug="accounting-read-only",
            title="Read-only finance note", department_id=accounting_dept_a,
            content="Read-only planning note for campaign budget operations.",
        )
        private_b = _create_reference(
            client, admin_b, slug="accounting-private-b",
            title="Company B restricted procedure", department_id=accounting_dept_b,
            content="Company B restricted ledger forecast: cobalt-fox-2846.",
        )
        legacy_unscoped_a = _create_reference(
            client, admin_a, slug="legacy-unscoped",
            title="Legacy tenant reference", department_id=None,
            content="Existing tenant-wide reference remains governed by prior RBAC.",
        )
        shared_grant = _grant(
            client, admin_a, shared_a, marketing_dept_a,
            ["read", "retrieve", "evaluate"],
        )
        _grant(
            client, admin_a, product_a, marketing_dept_a,
            ["read", "retrieve", "evaluate"],
        )
        _grant(client, admin_a, read_only_a, marketing_dept_a, ["read"])

        with SessionLocal() as db:
            db.add(OrganizationalRelationship(
                id=str(uuid.uuid4()),
                tenant_id=tenant_a,
                source_entity_id=str(accounting_dept_a),
                source_entity_type="department",
                target_entity_id=str(marketing_dept_a),
                target_entity_type="department",
                relationship_type="works_with",
                direction="bidirectional",
                supporting_observation_ids=[],
                contradictory_observation_ids=[],
                source_fingerprint="candidate-only",
                evidence_versions_json={},
                origin="ai_derived_inference",
                verification_state="supported",
                currentness="current",
                applicability="tenant",
                materiality="contextual",
                rationale="Synthetic candidate relationship; not an access grant.",
                alternative_interpretations=[],
                missing_evidence=[],
                activation_state="candidate",
                operational_authority="contextual_understanding_only",
            ))
            db.commit()

        visible_a = client.get("/api/references", headers=marketing_a)
        assert visible_a.status_code == 200
        visible_ids_a = {item["id"] for item in visible_a.json()}
        assert {shared_a, product_a, read_only_a}.issubset(visible_ids_a)
        assert private_a not in visible_ids_a
        assert private_b not in visible_ids_a

        visible_multi = client.get("/api/references", headers=multi_a)
        assert private_a in {item["id"] for item in visible_multi.json()}
        visible_b = client.get("/api/references", headers=marketing_b)
        assert private_b not in {item["id"] for item in visible_b.json()}
        global_meka = client.get(
            "/api/references?scope=global",
            headers=meka_a,
        )
        assert global_meka.status_code == 200
        global_reference_ids = {item["id"] for item in global_meka.json()}
        assert legacy_unscoped_a in global_reference_ids
        assert shared_a not in global_reference_ids
        assert private_a not in global_reference_ids
        assert private_b not in global_reference_ids
        cross_tenant = client.get("/api/references", headers={
            **marketing_a, "X-Tenant-ID": str(tenant_b),
        })
        assert cross_tenant.status_code == 403

        no_role_visible = client.get("/api/references", headers=no_role_a)
        assert shared_a not in {item["id"] for item in no_role_visible.json()}
        forbidden_update = client.put(
            f"/api/references/{private_a}",
            headers=marketing_a,
            json={
                "title": "Attempted direct edit",
                "markdown_content": "must not modify the source",
            },
        )
        assert forbidden_update.status_code == 403

        with SessionLocal() as db:
            retrieved = retrieve_reference_chunks(
                db,
                tenant_id=tenant_a,
                subrole="copywriter",
                query_text="campaign budget product launch specification",
                categories={"brand_guidelines"},
                reference_ids={shared_a, private_a, product_a, read_only_a},
                required_reference_ids={shared_a, private_a, product_a, read_only_a},
                max_results=12,
                requesting_user_id=users_a["marketing"][0],
                authorization_operation="retrieve",
                requested_subrole="copywriter",
            )
            retrieved_ids = {item["document"].id for item in retrieved}
            assert shared_a in retrieved_ids
            assert product_a in retrieved_ids
            assert private_a not in retrieved_ids
            assert read_only_a not in retrieved_ids
            assert all(
                "violet-otter-7391" not in item["chunk"].chunk_text
                for item in retrieved
            )
            inventory = build_evidence_inventory(
                db,
                tenant_id=tenant_a,
                requesting_user_id=users_a["marketing"][0],
            )
            accessible_reference_ids = {
                int(item["stable_source_id"])
                for item in inventory["sources"]
                if item["source_type"] == "approved_reference"
            }
            assert shared_a in accessible_reference_ids
            assert private_a not in accessible_reference_ids

        with SessionLocal() as db:
            decisions = db.query(AuditLog).filter(
                AuditLog.tenant_id == tenant_a,
                AuditLog.actor_user_id == users_a["marketing"][0],
                AuditLog.action == "resource_authorization_decision",
            ).all()
            assert any(
                item.resource_id == str(private_a)
                and item.outcome == "denied"
                and item.details_json["decision"] == "deny"
                and item.details_json["permission_revision"]
                for item in decisions
            )
            assert all(
                "markdown_content" not in item.details_json
                and "violet-otter-7391" not in str(item.details_json)
                for item in decisions
            )

        session_response = client.post(
            "/api/onboarding/sessions",
            headers=admin_a,
            json={"scope": "initial_company"},
        )
        assert session_response.status_code == 200, session_response.text
        session_id = session_response.json()["id"]
        context_response = client.put(
            f"/api/onboarding/sessions/{session_id}/context",
            headers=admin_a,
            json={
                "change_summary": "Campaign budget approval context",
                "context": {
                    "intended_use": "Authorize the final campaign budget",
                    "existing_professional_functions": ["Accounting", "Marketing"],
                    "common_work_types": ["campaign budget approval"],
                    "expected_deliverables": [],
                    "approval_structure": [],
                    "available_knowledge_sources": [],
                },
            },
        )
        assert context_response.status_code == 200, context_response.text
        generated = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/generate",
            headers=admin_a,
            json={"context_version": context_response.json()["context_version"]},
        )
        assert generated.status_code == 200, generated.text
        approval_questions = [
            item for item in generated.json()["questions"]
            if "authorized approval authority" in item["question_text"].lower()
        ]
        assert len(approval_questions) == 1
        question = approval_questions[0]
        answer = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/questions/{question['id']}/answer",
            headers=admin_a,
            json={
                "context_version": context_response.json()["context_version"],
                "response_value": "Finance Director",
                "status": "answered",
                "justification": "Synthetic acceptance answer",
            },
        )
        assert answer.status_code == 200, answer.text
        engineering_dept_a = _create_department(client, admin_a, "Engineering")
        unrelated_reference = _create_reference(
            client, admin_a, slug="unrelated-engineering",
            title="Kiln calibration instructions",
            department_id=engineering_dept_a,
            content="Unrelated ceramic kiln temperature calibration and equipment maintenance.",
        )
        _grant(
            client, admin_a, unrelated_reference, marketing_dept_a,
            ["read", "retrieve", "evaluate"],
        )
        unchanged_answer = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/generate",
            headers=admin_a,
            json={"context_version": context_response.json()["context_version"]},
        )
        assert unchanged_answer.status_code == 200, unchanged_answer.text
        with SessionLocal() as db:
            requirement = db.query(ClarificationRequirement).filter_by(
                session_id=session_id,
                stable_identifier="operational:approval_structure",
            ).one()
            assert requirement.resolution_state in {"answered", "resolved"}

        revoked = client.delete(
            f"/api/references/{shared_a}/department-grants/{shared_grant}",
            headers=admin_a,
        )
        assert revoked.status_code == 200, revoked.text
        after_revoke = client.get("/api/references", headers=marketing_a)
        after_revoke_ids = {item["id"] for item in after_revoke.json()}
        assert shared_a not in after_revoke_ids
        assert product_a in after_revoke_ids
        with SessionLocal() as db:
            retrieved_after_revoke = retrieve_reference_chunks(
                db,
                tenant_id=tenant_a,
                subrole="copywriter",
                query_text="campaign budget product launch specification",
                categories={"brand_guidelines"},
                reference_ids={shared_a, private_a, product_a, read_only_a},
                required_reference_ids={shared_a, private_a, product_a, read_only_a},
                max_results=12,
                requesting_user_id=users_a["marketing"][0],
                authorization_operation="retrieve",
                requested_subrole="copywriter",
            )
            post_revoke_ids = {
                item["document"].id for item in retrieved_after_revoke
            }
            assert shared_a not in post_revoke_ids
            assert product_a in post_revoke_ids
        with SessionLocal() as db:
            evaluation = SimpleNamespace(
                result_json={"references": [{"id": shared_a}]},
                reference_snapshot=None,
                evaluation_context_snapshot=None,
                responsibility_snapshot=None,
                task_snapshot=None,
                subrole="copywriter",
            )
            with pytest.raises(HTTPException) as denied_evaluation:
                _require_current_evaluation_reference_access(
                    evaluation,
                    user=db.get(User, users_a["marketing"][0]),
                    tenant_id=tenant_a,
                    db=db,
                    operation="read",
                )
            assert denied_evaluation.value.status_code == 403
        regenerated = client.post(
            f"/api/onboarding/sessions/{session_id}/clarification/generate",
            headers=admin_a,
            json={"context_version": context_response.json()["context_version"]},
        )
        assert regenerated.status_code == 200, regenerated.text
        with SessionLocal() as db:
            requirement = db.query(ClarificationRequirement).filter_by(
                session_id=session_id,
                stable_identifier="operational:approval_structure",
            ).one()
            assert requirement.resolution_state == "open"
