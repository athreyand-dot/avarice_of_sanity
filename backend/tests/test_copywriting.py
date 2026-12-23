import json
import logging
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.test_phase1 import auth, register_and_login
from scripts.bootstrap_admin import provision_admin_account, validate_admin_password
from app.adaptive_retrieval import (
    MAX_RETRIEVAL_RETRIES,
    build_retrieval_plan,
    retrieve_adaptively,
)
from app.copywriting import calculate_weighted_score, retrieve_copywriting_references
from app.database import Base, SessionLocal, engine
from app.evaluations import _select_references
from app.main import app
from app.models import AuditLog, EvaluationEvent, EvaluationManagerReview, Membership, Product, ReferenceChunk, ReferenceDocument, ReferenceProduct, RoleName, RubricVersion, Tenant
from app.reference_embeddings import index_reference_document
from app.storage import storage_service
from tests.rag_eval import (
    ProductRetrievalCase,
    evaluate_product_retrieval,
    evaluate_product_retrieval_suite,
)


@pytest.fixture
def copy_client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    storage_service.base_path = Path(os.environ["STORAGE_PATH"])
    with TestClient(app) as test_client:
        yield test_client
    Base.metadata.drop_all(bind=engine)


class FakeCopywritingProvider:
    name = "fake"
    model = "copywriting-test"

    def __init__(self, *, scores=None, claim_status=None, critical=False):
        self.scores = scores or {}
        self.claim_status = claim_status
        self.critical = critical
        self.calls = 0

    def review_copywriting(self, submission_text, context, criteria, references, reference_conflicts):
        self.calls += 1
        quote = submission_text.strip().splitlines()[0]
        results = []
        for criterion in criteria:
            results.append({
                "criterion_key": criterion["key"],
                "score": self.scores.get(criterion["key"], 4),
                "reasoning": f"Evidence-based assessment for {criterion['name']}.",
                "evidence": [{
                    "source_type": "submission",
                    "submission_quote": quote,
                }],
                "suggestions": [f"Improve {criterion['name'].lower()} with a concrete edit."],
            })
        claims = []
        if self.claim_status:
            cited = [
                reference for reference in references
                if reference["category"] == "product_truth"
            ]
            evidence = [{"source_type": "submission", "submission_quote": quote}]
            if self.claim_status == "supported" and cited:
                fact_line = cited[0]["markdown_content"].splitlines()[0]
                evidence[0].update({
                    "reference_id": cited[0]["id"],
                    "reference_quote": fact_line,
                })
            elif self.claim_status == "conflicting":
                for reference in cited[:2]:
                    evidence.append({
                        "source_type": "submission",
                        "submission_quote": quote,
                        "reference_id": reference["id"],
                        "reference_quote": reference["markdown_content"].splitlines()[0],
                    })
            claims.append({
                "submission_quote": quote,
                "status": self.claim_status,
                "critical": self.critical,
                "reasoning": "This product statement was checked against the supplied approved references.",
                "evidence": evidence,
                "suggested_correction": "Use only the verified product statement.",
            })
        return {"criteria": results, "claims": claims}


class StructuredFakeCopywritingProvider(FakeCopywritingProvider):
    def review_copywriting(self, submission_text, context, criteria, references, reference_conflicts):
        response = super().review_copywriting(
            submission_text, context, criteria, references, reference_conflicts
        )
        responsibilities = json.loads(context["structured_responsibilities"])
        quote = submission_text.strip().splitlines()[0]
        response["responsibility_assessments"] = [
            {
                "responsibility_id": item["responsibility_id"],
                "responsibility_version": item["responsibility_version"],
                "state": "conflict_detected",
                "reasoning_summary": "The responsibility conflicts with the configured task guidance.",
                "evidence": [{
                    "source_type": "submission_text",
                    "quote": quote,
                }],
                "supporting_references": [],
                "missing_information": [],
                "actionable_guidance": ["Ask a manager to clarify the conflicting instruction."],
            }
            for item in responsibilities
        ]
        return response


def create_employee_and_manager(client: TestClient):
    employee_token, employee = register_and_login(client, subroles=["copywriter"])
    manager_token, manager = register_and_login(client)
    with SessionLocal() as db:
        membership = db.query(Membership).filter_by(user_id=manager["id"]).one()
        membership.role = RoleName.MEKANIC.value
        db.commit()
    return employee_token, employee, manager_token, manager


def test_backend_reference_upload_request_creates_pending_reference_for_mekanic(copy_client):
    employee_token, employee, manager_token, manager = create_employee_and_manager(copy_client)
    tenant_id = employee["tenant_id"]
    metadata = {
        "slug": "twin-birds-brand-guidelines",
        "title": "Twin Birds Brand Guidelines",
        "subrole": "all",
        "category": "brand_guidelines",
        "brand": "Twin Birds",
    }

    upload = copy_client.post(
        "/api/reference-upload-requests",
        headers=manager_headers(manager_token, tenant_id),
        data={"metadata_json": json.dumps(metadata)},
        files={"file": ("twin-birds.md", b"Everyday lifestyle imagery.", "text/markdown")},
    )

    assert upload.status_code == 201, upload.text
    result = upload.json()
    assert result["approval_status"] == "pending"
    assert result["markdown_content"] == "Everyday lifestyle imagery."
    assert result["brand"] == "Twin Birds"
    assert result["product_ids"] == []

    regular_create = copy_client.post(
        "/api/references",
        headers=manager_headers(employee_token, tenant_id),
        json={
            **metadata,
            "markdown_content": "Manager-only manual reference.",
        },
    )
    assert regular_create.status_code == 403

    with SessionLocal() as db:
        audit_event = db.query(AuditLog).filter_by(
            action="reference_upload_requested",
            resource_id=str(result["id"]),
        ).one()
        assert audit_event.        actor_user_id == manager["id"]


def test_reference_management_is_available_to_admin(copy_client):
    admin_token, admin = register_and_login(copy_client)
    with SessionLocal() as db:
        membership = db.query(Membership).filter_by(user_id=admin["id"]).one()
        membership.role = RoleName.ADMIN.value
        db.commit()

    response = copy_client.post(
        "/api/references",
        headers=manager_headers(admin_token, admin["tenant_id"]),
        json={
            "slug": "admin-brand-guide",
            "title": "Admin brand guide",
            "markdown_content": "Use clear, supported claims.",
            "subrole": "all",
            "category": "brand_guidelines",
            "brand": "Acme",
            "approval_status": "pending",
        },
    )

    assert response.status_code == 200, response.text


def test_local_admin_bootstrap_creates_new_isolated_admin_tenant(copy_client):
    with SessionLocal() as db:
        admin, tenant = provision_admin_account(
            db,
            username="Viber",
            email="viber-admin@example.com",
            password="A-unique-admin-passphrase-2026!",
            tenant_name="Viber's Tenant",
            tenant_slug="viber-tenant",
        )
        membership = db.query(Membership).filter_by(
            user_id=admin.id,
            tenant_id=tenant.id,
        ).one()
        assert admin.username == "viber"
        assert admin.tenant_id == tenant.id
        assert membership.role == RoleName.ADMIN.value
        assert db.query(RubricVersion).filter_by(
            tenant_id=tenant.id,
            work_type="text",
        ).count() == 1
        assert db.query(AuditLog).filter_by(
            action="admin_account_bootstrapped",
            resource_id=str(admin.id),
        ).one()


def test_local_admin_bootstrap_rejects_weak_password(copy_client):
    with pytest.raises(ValueError, match="at least 16 characters"):
        validate_admin_password(
            "weak-password",
            username="viber",
            email="viber@example.com",
        )


def test_backend_reference_upload_request_requires_auth_and_markdown(copy_client):
    _employee_token, employee = register_and_login(copy_client, subroles=["copywriter"])
    with SessionLocal() as db:
        db.query(Membership).filter_by(user_id=employee["id"]).one().role = RoleName.ADMIN.value
        db.commit()
    metadata = {
        "slug": "requested-guide",
        "title": "Requested guide",
        "subrole": "copywriter",
        "category": "brand_guidelines",
    }
    form_data = {"metadata_json": json.dumps(metadata)}

    unauthenticated = copy_client.post(
        "/api/reference-upload-requests",
        data=form_data,
        files={"file": ("guide.md", b"Approved after review.", "text/markdown")},
    )
    assert unauthenticated.status_code == 401

    unsupported_file = copy_client.post(
        "/api/reference-upload-requests",
        headers=auth(_employee_token),
        data=form_data,
        files={"file": ("guide.txt", b"Not Markdown.", "text/plain")},
    )
    assert unsupported_file.status_code == 415


def manager_headers(token: str, tenant_id: int):
    return {**auth(token), "X-Tenant-ID": str(tenant_id)}


def create_reference(
    client: TestClient,
    token: str,
    tenant_id: int,
    *,
    slug: str,
    category: str,
    content: str,
    brand: str | None = "Acme",
    approval_status: str = "approved",
    subrole: str = "copywriter",
    task_type: str | None = None,
    product_ids: list[int] | None = None,
):
    response = client.post(
        "/api/references",
        headers=manager_headers(token, tenant_id),
        json={
            "slug": slug,
            "title": slug.replace("-", " ").title(),
            "markdown_content": content,
            "subrole": subrole,
            "category": category,
            "brand": brand,
            "task_type": task_type,
            "approval_status": approval_status,
            "product_ids": product_ids or [],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_mekanic_reference_library_lists_references_across_tenants(copy_client):
    employee_token, employee, manager_token, _manager = create_employee_and_manager(copy_client)
    home_reference = create_reference(
        copy_client,
        manager_token,
        employee["tenant_id"],
        slug="home-brand-guide",
        category="brand_guidelines",
        content="Home tenant guide.",
    )
    other_token, other_user = register_and_login(copy_client, subroles=["copywriter"])
    other_reference = create_reference(
        copy_client,
        manager_token,
        other_user["tenant_id"],
        slug="other-brand-guide",
        category="brand_guidelines",
        content="Other tenant guide.",
    )

    manager_response = copy_client.get(
        "/api/references",
        headers=manager_headers(manager_token, employee["tenant_id"]),
    )
    global_response = copy_client.get(
        "/api/references?scope=global",
        headers=manager_headers(manager_token, employee["tenant_id"]),
    )
    non_mekanic_global_response = copy_client.get(
        "/api/references?scope=global",
        headers=auth(employee_token),
    )
    employee_response = copy_client.get("/api/references", headers=auth(employee_token))
    other_employee_response = copy_client.get("/api/references", headers=auth(other_token))

    assert manager_response.status_code == 200
    assert {item["id"] for item in manager_response.json()} == {
        home_reference["id"],
    }
    assert global_response.status_code == 200
    assert {item["id"] for item in global_response.json()} >= {
        home_reference["id"],
        other_reference["id"],
    }
    assert non_mekanic_global_response.status_code == 403
    with SessionLocal() as db:
        global_audit = db.query(AuditLog).filter_by(
            action="reference_list_global",
            actor_user_id=_manager["id"],
            outcome="success",
        ).one()
        assert global_audit.actor_role == RoleName.MEKANIC.value
        assert global_audit.details_json["scope"] == "global"
    assert {item["id"] for item in employee_response.json()} == {home_reference["id"]}
    assert {item["id"] for item in other_employee_response.json()} == {other_reference["id"]}


def test_reference_api_role_tenant_and_global_scope_enforcement(copy_client):
    employee_token, employee, manager_token, _manager = create_employee_and_manager(copy_client)
    tenant_id = employee["tenant_id"]
    reference = create_reference(
        copy_client,
        manager_token,
        tenant_id,
        slug="tenant-only-reference",
        category="brand_guidelines",
        content="Use clear, supported claims.",
    )
    pending_reference = create_reference(
        copy_client,
        manager_token,
        tenant_id,
        slug="pending-tenant-reference",
        category="brand_guidelines",
        content="This pending guide is not visible to users.",
        approval_status="pending",
    )
    _other_token, other_user = register_and_login(copy_client, subroles=["copywriter"])
    foreign_reference = create_reference(
        copy_client,
        manager_token,
        other_user["tenant_id"],
        slug="foreign-tenant-reference",
        category="brand_guidelines",
        content="Use clear, supported claims.",
    )
    headers = manager_headers(manager_token, tenant_id)
    new_reference = {
        "slug": "global-reference",
        "title": "Global reference",
        "markdown_content": "This must not be added globally.",
    }

    tenant_list = copy_client.get("/api/references", headers=headers)
    global_list = copy_client.get("/api/references?scope=global", headers=headers)
    assert tenant_list.status_code == 200
    assert {item["id"] for item in tenant_list.json()} == {
        reference["id"],
        pending_reference["id"],
    }
    assert global_list.status_code == 200
    assert {reference["id"], foreign_reference["id"]}.issubset(
        {item["id"] for item in global_list.json()}
    )
    assert copy_client.get(
        "/api/references?scope=global",
        headers=auth(employee_token),
    ).status_code == 403

    assert copy_client.get(
        "/api/references",
        headers=auth(employee_token),
    ).status_code == 200
    assert copy_client.post(
        "/api/references",
        headers=auth(employee_token),
        json={**new_reference, "slug": "user-created"},
    ).status_code == 403
    assert copy_client.put(
        f"/api/references/{reference['id']}",
        headers=auth(employee_token),
        json={"title": "Changed", "markdown_content": "Changed."},
    ).status_code == 403
    assert copy_client.delete(
        f"/api/references/{reference['id']}",
        headers=auth(employee_token),
    ).status_code == 403
    assert copy_client.post(
        "/api/reference-upload-requests",
        headers=auth(employee_token),
        data={"metadata_json": json.dumps({
            "slug": "user-upload-request",
            "title": "User upload request",
            "subrole": "copywriter",
            "category": "brand_guidelines",
        })},
        files={"file": ("user.md", b"User request.", "text/markdown")},
    ).status_code == 403
    employee_references = copy_client.get("/api/references", headers=auth(employee_token))
    assert {item["id"] for item in employee_references.json()} == {reference["id"]}

    admin_token, admin = register_and_login(copy_client)
    with SessionLocal() as db:
        db.query(Membership).filter_by(user_id=admin["id"]).one().role = RoleName.ADMIN.value
        db.commit()
    admin_reference = copy_client.post(
        "/api/references",
        headers=manager_headers(admin_token, admin["tenant_id"]),
        json={**new_reference, "slug": "admin-tenant-reference"},
    )
    assert admin_reference.status_code == 200
    assert copy_client.get(
        "/api/references",
        headers=manager_headers(admin_token, tenant_id),
    ).status_code == 403
    assert copy_client.post(
        "/api/references",
        headers=manager_headers(admin_token, tenant_id),
        json={**new_reference, "slug": "admin-outside-tenant"},
    ).status_code == 403

    assert copy_client.put(
        f"/api/references/{foreign_reference['id']}",
        headers=headers,
        json={"title": "Changed", "markdown_content": "Changed."},
    ).status_code == 404
    assert copy_client.delete(
        f"/api/references/{foreign_reference['id']}",
        headers=headers,
    ).status_code == 404
    assert copy_client.get(
        "/api/references",
        headers={**headers, "X-Tenant-ID": "not-an-id"},
    ).status_code == 400
    assert copy_client.get(
        "/api/references",
        headers={**headers, "X-Tenant-ID": "999999"},
    ).status_code == 404

    assert copy_client.post(
        "/api/references?scope=global",
        headers=headers,
        json=new_reference,
    ).status_code == 403
    assert copy_client.post(
        "/api/references?scope=unknown",
        headers=headers,
        json={**new_reference, "slug": "invalid-reference-scope"},
    ).status_code == 422
    upload_metadata = json.dumps({
        "slug": "global-upload",
        "title": "Global upload",
        "subrole": "all",
        "category": "brand_guidelines",
    })
    assert copy_client.post(
        "/api/reference-upload-requests?scope=global",
        headers=headers,
        data={"metadata_json": upload_metadata},
        files={"file": ("global.md", b"Tenant data only.", "text/markdown")},
    ).status_code == 403
    assert copy_client.put(
        f"/api/references/{reference['id']}?scope=global",
        headers=headers,
        json={"title": "Changed", "markdown_content": "Changed."},
    ).status_code == 403
    assert copy_client.delete(
        f"/api/references/{reference['id']}?scope=global",
        headers=headers,
    ).status_code == 403


def create_product(
    client: TestClient,
    token: str,
    tenant_id: int,
    *,
    name: str,
    brand: str = "Acme",
    attributes: dict[str, str] | None = None,
):
    response = client.post(
        "/api/products",
        headers=manager_headers(token, tenant_id),
        json={
            "name": name,
            "brand": brand,
            "attributes": attributes or {},
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_submission(client: TestClient, token: str, *, text: str = "Get 20% off this week.", **changes):
    payload = {
        "title": "Spring social copy",
        "brand": "Acme",
        "subrole": "copywriter",
        "task_type": "meta_ad",
        "platform": "Meta",
        "target_audience": "Adults shopping online",
        "task_objective": "Increase product page visits",
        "creative_brief": "Promote the current offer clearly.",
        "content_text": text,
    }
    payload.update(changes)
    response = client.post("/api/copywriting/submissions", headers=auth(token), json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def evaluate(client: TestClient, token: str, submission_id: int, provider, monkeypatch):
    monkeypatch.setattr("app.copywriting.create_provider", lambda: provider)
    return client.post(
        f"/api/copywriting/submissions/{submission_id}/evaluate",
        headers=auth(token),
    )


def test_copywriting_responsibilities_supplement_context_without_changing_rubric_outcome(
    copy_client, monkeypatch
):
    employee_token, employee = register_and_login(copy_client, subroles=["copywriter"])
    admin_token, admin = register_and_login(copy_client)
    with SessionLocal() as db:
        db.add(Membership(
            user_id=admin["id"],
            tenant_id=employee["tenant_id"],
            role=RoleName.ADMIN.value,
            subroles=["unassigned"],
        ))
        db.commit()
    admin_headers = manager_headers(admin_token, employee["tenant_id"])
    create_reference(
        copy_client,
        admin_token,
        employee["tenant_id"],
        slug="copywriter-responsibility-brand-guide",
        category="brand_guidelines",
        content="Use a warm, clear, welcoming voice. Keep the invitation direct.",
    )
    responsibility = copy_client.post(
        "/api/professional-roles/copywriter/responsibilities",
        headers=admin_headers,
        json={
            "title": "Escalate conflicting instructions",
            "description": "Ask a manager to resolve incompatible campaign directions.",
            "classification": "review",
            "priority": 85,
            "requirement_level": "advisory",
            "expected_outcomes": ["The conflict is clearly escalated."],
            "applicable_conditions": ["When instructions conflict."],
            "supporting_references": [],
        },
    )
    assert responsibility.status_code == 201, responsibility.text
    submission = create_submission(
        copy_client,
        employee_token,
        text="Welcome to the latest collection. Discover a look that feels like you.",
    )
    provider = StructuredFakeCopywritingProvider()
    response = evaluate(
        copy_client,
        employee_token,
        submission["id"],
        provider,
        monkeypatch,
    )
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert result["status"] == "pass"
    assert result["overall_score"] == 80
    assert result["responsibility_assessments"][0]["responsibility_id"] == str(
        responsibility.json()["id"]
    )
    assert result["responsibility_assessments"][0]["state"] == "conflict_detected"
    assert result["mandatory_gates"] == {
        "factual_product_accuracy": 4,
        "brief_adherence": 3,
        "critical_unsupported_claims": "block",
    }


def test_pilot_config_keeps_assigned_manager_subrole_independent(copy_client):
    _, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    response = copy_client.put(
        "/api/copywriting/pilot-config",
        headers=manager_headers(manager, tenant_id),
        json={
            "employee_name": "Karthika",
            "employee_user_id": None,
            "subrole": "copywriter",
            "assigned_manager_subrole": "ad_analyst",
            "brand": "Acme",
            "initial_task_type": "meta_ad",
            "sample_size": 10,
            "reviewer_user_id": None,
        },
    )

    assert response.status_code == 200, response.text
    config = response.json()
    assert config["subrole"] == "copywriter"
    assert config["assigned_manager_subrole"] == "ad_analyst"

    saved_config = copy_client.get(
        "/api/copywriting/pilot-config",
        headers=manager_headers(manager, tenant_id),
    )
    assert saved_config.status_code == 200, saved_config.text
    assert saved_config.json()["subrole"] == "copywriter"
    assert saved_config.json()["assigned_manager_subrole"] == "ad_analyst"


def test_weighted_score_and_mandatory_pass_gates(copy_client, monkeypatch):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    create_reference(copy_client, manager, employee_data["tenant_id"], slug="voice", category="brand_guidelines", content="Tone: warm and direct.")
    create_reference(copy_client, manager, employee_data["tenant_id"], slug="product", category="product_truth", content="Discount: 20% off this week.")
    draft = create_submission(copy_client, employee, text="Get 20% off this week.")

    provider = FakeCopywritingProvider()
    response = evaluate(copy_client, employee, draft["id"], provider, monkeypatch)
    assert response.status_code == 200, response.text
    assert response.json()["overall_score"] == 80
    assert response.json()["status"] == "pass"
    assert calculate_weighted_score([
        {"weight": 20, "score": 5},
        {"weight": 80, "score": 4},
    ]) == 84

    low_brief_provider = FakeCopywritingProvider(scores={"brief_adherence": 2})
    second = create_submission(copy_client, employee, text="A second 20% offer.")
    low_brief = evaluate(copy_client, employee, second["id"], low_brief_provider, monkeypatch)
    assert low_brief.status_code == 200
    assert low_brief.json()["status"] == "needs_revision"
    assert low_brief.json()["result"]["gates"]["brief_adherence"] is False

    low_fact_submission = create_submission(copy_client, employee, text="Another clear offer.")
    low_fact_provider = FakeCopywritingProvider(scores={"factual_product_accuracy": 3})
    low_fact = evaluate(copy_client, employee, low_fact_submission["id"], low_fact_provider, monkeypatch)
    assert low_fact.status_code == 200
    assert low_fact.json()["status"] == "needs_revision"
    assert low_fact.json()["result"]["gates"]["factual_product_accuracy"] is False


def test_critical_unsupported_claim_blocks_automatic_pass(copy_client, monkeypatch):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    create_reference(copy_client, manager, employee_data["tenant_id"], slug="voice", category="brand_guidelines", content="Tone: warm.")
    create_reference(copy_client, manager, employee_data["tenant_id"], slug="product", category="product_truth", content="Discount: 20% off this week.")
    submission = create_submission(copy_client, employee, text="Guaranteed 90% savings today.")
    provider = FakeCopywritingProvider(claim_status="unsupported", critical=True)
    response = evaluate(copy_client, employee, submission["id"], provider, monkeypatch)
    assert response.status_code == 200
    result = response.json()
    assert result["overall_score"] == 80
    assert result["status"] == "needs_revision"
    assert result["result"]["gates"]["critical_unsupported_claims"] is False


def test_missing_essential_references_returns_insufficient_evidence(copy_client, monkeypatch):
    employee, _, _, _ = create_employee_and_manager(copy_client)
    submission = create_submission(copy_client, employee)
    provider = FakeCopywritingProvider()
    response = evaluate(copy_client, employee, submission["id"], provider, monkeypatch)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "insufficient_evidence"
    assert result["overall_score"] is None
    assert result["result"]["missing_references"] == ["brand_guidelines"]
    assert result["result"]["missing_evidence"]
    assert result["result"]["retrieval_diagnostics"]["retries_used"] == 1
    assert provider.calls == 0


def test_missing_product_truth_for_claims_is_insufficient_evidence(copy_client, monkeypatch):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    create_reference(copy_client, manager, employee_data["tenant_id"], slug="voice", category="brand_guidelines", content="Tone: warm.")
    submission = create_submission(copy_client, employee, text="Get 20% off this week.")
    provider = FakeCopywritingProvider(claim_status="unsupported", critical=True)
    response = evaluate(copy_client, employee, submission["id"], provider, monkeypatch)
    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_evidence"
    assert response.json()["overall_score"] is None
    assert response.json()["result"]["missing_references"] == ["product_truth"]
    assert any("product truth" in message for message in response.json()["result"]["missing_evidence"])


def test_conflicting_product_sources_are_reported_and_block_pass(copy_client, monkeypatch):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    create_reference(copy_client, manager, employee_data["tenant_id"], slug="voice", category="brand_guidelines", content="Tone: warm.")
    create_reference(copy_client, manager, employee_data["tenant_id"], slug="product-a", category="product_truth", content="Discount: 20% off this week.")
    create_reference(copy_client, manager, employee_data["tenant_id"], slug="product-b", category="product_truth", content="Discount: 30% off this week.")
    submission = create_submission(copy_client, employee)
    provider = FakeCopywritingProvider(claim_status="conflicting")
    response = evaluate(copy_client, employee, submission["id"], provider, monkeypatch)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "needs_revision"
    assert result["result"]["reference_conflicts"][0]["attribute"] == "discount"


def test_retrieval_is_company_brand_subrole_and_approval_scoped(copy_client):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    create_reference(copy_client, manager, tenant_id, slug="right-brand", category="brand_guidelines", content="Tone: clear.", brand="Acme")
    create_reference(copy_client, manager, tenant_id, slug="wrong-brand", category="brand_guidelines", content="Tone: playful.", brand="Other")
    create_reference(copy_client, manager, tenant_id, slug="pending", category="brand_guidelines", content="Tone: pending.", approval_status="pending")
    create_reference(copy_client, manager, tenant_id, slug="wrong-subrole", category="brand_guidelines", content="Tone: different role.", subrole="media_buying")
    create_reference(copy_client, manager, tenant_id, slug="wrong-task", category="brand_guidelines", content="Tone: different task.", task_type="social_caption")
    other_token, other_data = register_and_login(copy_client)
    create_reference(copy_client, manager, other_data["tenant_id"], slug="other-company", category="brand_guidelines", content="Tone: clear.", brand="Acme")
    with SessionLocal() as db:
        refs = retrieve_copywriting_references(
            db,
            tenant_id=tenant_id,
            brand="Acme",
            subrole="copywriter",
            task_type="meta_ad",
            submission_text="clear brand tone",
            requested_versions={},
        )
    assert [item["slug"] for item in refs] == ["right-brand"]


def test_retrieval_ranks_matching_references_and_returns_source_metadata(copy_client, monkeypatch):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="relevant",
        category="brand_guidelines",
        content="Use luminous motion photography in every campaign.",
    )
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="unrelated",
        category="brand_guidelines",
        content="Shipping and returns are available on the product page.",
    )
    with SessionLocal() as db:
        refs = retrieve_copywriting_references(
            db,
            tenant_id=tenant_id,
            brand="Acme",
            subrole="copywriter",
            task_type="meta_ad",
            submission_text="luminous motion photography campaign copy",
            requested_versions={},
        )
    assert refs[0]["slug"] == "relevant"
    assert refs[0]["source_id"] == refs[0]["id"]
    assert refs[0]["version"] == 1
    assert len(refs) == 1

    def unavailable_embedding(_text):
        from app.reference_embeddings import EmbeddingUnavailable

        raise EmbeddingUnavailable("test fallback")

    monkeypatch.setattr("app.reference_retrieval.embed_query", unavailable_embedding)
    with SessionLocal() as db:
        fallback_refs = retrieve_copywriting_references(
            db,
            tenant_id=tenant_id,
            brand="Acme",
            subrole="copywriter",
            task_type="meta_ad",
            submission_text="luminous motion photography campaign copy",
            requested_versions={},
        )
    assert fallback_refs[0]["slug"] == "relevant"
    assert fallback_refs[0]["relevance_score"] > 0


def test_retrieval_returns_empty_when_no_approved_matching_documents(copy_client):
    _, employee_data, _, _ = create_employee_and_manager(copy_client)
    with SessionLocal() as db:
        refs = retrieve_copywriting_references(
            db,
            tenant_id=employee_data["tenant_id"],
            brand="Acme",
            subrole="copywriter",
            task_type="meta_ad",
            submission_text="a valid search query",
            requested_versions={},
        )
    assert refs == []


def test_retrieval_filters_low_relevance_matches(copy_client):
    _, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="weak-match",
        category="approved_copy",
        content="Luminous shipping policy.",
    )
    with SessionLocal() as db:
        refs = retrieve_copywriting_references(
            db,
            tenant_id=tenant_id,
            brand="Acme",
            subrole="copywriter",
            task_type="meta_ad",
            submission_text="luminous motion photography",
            requested_versions={},
        )
    assert refs == []


def test_general_evaluation_retrieval_excludes_unapproved_references(copy_client):
    _, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="approved-guide",
        category="brand_guidelines",
        content="Approved tone guide for clear writing.",
    )
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="pending-guide",
        category="brand_guidelines",
        content="Pending tone guide for clear writing.",
        approval_status="pending",
    )
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="other-brand-guide",
        category="brand_guidelines",
        content="Approved tone guide for clear writing.",
        brand="Other",
    )
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="other-task-guide",
        category="brand_guidelines",
        content="Approved tone guide for clear writing.",
        task_type="social_caption",
    )
    _, other_data, other_manager, _ = create_employee_and_manager(copy_client)
    create_reference(
        copy_client,
        other_manager,
        other_data["tenant_id"],
        slug="other-tenant-guide",
        category="brand_guidelines",
        content="Approved tone guide for clear writing.",
        brand="Acme",
    )
    with SessionLocal() as db:
        refs = _select_references(
            db,
            tenant_id,
            "clear writing tone guide",
            "copywriter",
            brand="Acme",
            task_type="meta_ad",
        )
    assert [reference["title"] for reference in refs] == ["Approved Guide"]


def test_retrieval_applies_category_top_k_limits(copy_client):
    _, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    for index in range(5):
        create_reference(
            copy_client,
            manager,
            tenant_id,
            slug=f"voice-{index}",
            category="brand_guidelines",
            content="Luminous motion photography for campaign copy.",
        )
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="platform-guide",
        category="platform_guidelines",
        content="Luminous motion photography for campaign copy.",
    )
    with SessionLocal() as db:
        refs = retrieve_copywriting_references(
            db,
            tenant_id=tenant_id,
            brand="Acme",
            subrole="copywriter",
            task_type="meta_ad",
            submission_text="luminous motion photography campaign copy",
            requested_versions={},
        )
    by_category = {}
    for reference in refs:
        by_category[reference["category"]] = by_category.get(reference["category"], 0) + 1
    assert by_category["brand_guidelines"] <= 3
    assert by_category["platform_guidelines"] <= 2


def test_adaptive_planner_selects_categories_from_task_and_context():
    plan = build_retrieval_plan(
        tenant_id=12,
        subrole="copywriter",
        submission_text="Use the discount claim in this example ad.",
        context={
            "brand": "Acme",
            "task_type": "meta_ad",
            "platform": "Instagram",
            "target_audience": "Small business owners",
            "task_objective": "Promote the offer",
            "creative_brief": "Lead with the current discount.",
        },
    )
    categories = {item.category for item in plan.categories}
    assert categories == {
        "brand_guidelines",
        "product_truth",
        "platform_guidelines",
        "creative_brief",
        "approved_copy",
    }
    assert {item.category: item.mandatory_minimum for item in plan.categories}[
        "brand_guidelines"
    ] == 1
    assert {item.category: item.mandatory_minimum for item in plan.categories}[
        "product_truth"
    ] == 2
    queries = {item.category: item.query for item in plan.categories}
    assert queries["brand_guidelines"] != queries["platform_guidelines"]
    assert "Instagram" in queries["platform_guidelines"]
    assert "Instagram" not in queries["brand_guidelines"]


def test_adaptive_retry_is_bounded_and_reports_missing_evidence(monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="kalai.adaptive_retrieval")
    plan = build_retrieval_plan(
        tenant_id=12,
        subrole="copywriter",
        submission_text="Promote this item.",
        context={
            "brand": "Acme",
            "task_type": "meta_ad",
            "platform": "Instagram",
            "target_audience": "Adults",
            "task_objective": "Promote the item",
            "creative_brief": "",
        },
    )
    attempts = []

    def no_matches(_db, **kwargs):
        attempts.append(kwargs)
        return []

    monkeypatch.setattr("app.adaptive_retrieval.retrieve_reference_chunks", no_matches)
    with SessionLocal() as db:
        result = retrieve_adaptively(db, plan=plan)
    assert result.matches == []
    assert result.diagnostics["retry_limit"] == MAX_RETRIEVAL_RETRIES == 1
    assert result.diagnostics["retries_used"] == 1
    assert len(attempts) == len(plan.categories) + 1
    assert attempts[0]["query_text"] != attempts[-1]["query_text"]
    assert {attempt["tenant_id"] for attempt in attempts} == {plan.tenant_id}
    assert result.diagnostics["missing_categories"]
    assert result.diagnostics["missing_evidence"]
    assert "adaptive_retrieval_decision" in caplog.text
    assert "Promote this item." not in caplog.text


def test_adaptive_retrieval_uses_keyword_fallback_with_scoped_sources(copy_client, monkeypatch):
    _, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    right = create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="adaptive-brand-guide",
        category="brand_guidelines",
        content="Use a warm, clear brand voice on Instagram.",
        brand="Acme",
    )
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="wrong-brand-guide",
        category="brand_guidelines",
        content="Use a warm, clear brand voice on Instagram.",
        brand="Other",
    )
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="wrong-task-guide",
        category="brand_guidelines",
        content="Use a warm, clear brand voice on Instagram.",
        brand="Acme",
        task_type="social_caption",
    )

    def unavailable_embedding(_text):
        from app.reference_embeddings import EmbeddingUnavailable

        raise EmbeddingUnavailable("test fallback")

    monkeypatch.setattr("app.reference_retrieval.embed_query", unavailable_embedding)
    plan = build_retrieval_plan(
        tenant_id=tenant_id,
        subrole="copywriter",
        submission_text="Use a warm, clear brand voice on Instagram.",
        context={
            "brand": "Acme",
            "task_type": "meta_ad",
            "platform": "Instagram",
            "target_audience": "Adults",
            "task_objective": "Promote the offer",
            "creative_brief": "",
        },
    )
    with SessionLocal() as db:
        result = retrieve_adaptively(
            db,
            plan=plan,
        )
    assert {item["document"].id for item in result.matches} == {right["id"]}
    assert {source["source_id"] for source in result.diagnostics["sources"]} == {right["id"]}
    assert all(source["search_type"] == "keyword" for source in result.diagnostics["sources"])


def test_reference_and_rubric_versions_are_persisted(copy_client, monkeypatch):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    create_reference(copy_client, manager, tenant_id, slug="voice", category="brand_guidelines", content="Tone: warm.")
    truth = create_reference(copy_client, manager, tenant_id, slug="product", category="product_truth", content="Discount: 20% off this week.")
    updated = copy_client.put(
        f"/api/references/{truth['id']}",
        headers=manager_headers(manager, tenant_id),
        json={
            "title": "Product",
            "markdown_content": "Discount: 20% off this week.",
            "subrole": "copywriter",
            "category": "product_truth",
            "brand": "Acme",
            "approval_status": "approved",
        },
    )
    assert updated.status_code == 200
    submission = create_submission(
        copy_client,
        employee,
    )
    response = evaluate(copy_client, employee, submission["id"], FakeCopywritingProvider(), monkeypatch)
    assert response.status_code == 200
    current_reference = next(
        item for item in response.json()["result"]["references"]
        if item["id"] == truth["id"]
    )
    assert current_reference["version"] == 2
    assert current_reference["source_id"] == truth["id"]
    assert 0 <= current_reference["relevance_score"] <= 1

    stale_submission = create_submission(
        copy_client,
        employee,
        reference_versions={truth["id"]: 1},
    )
    stale_response = evaluate(
        copy_client,
        employee,
        stale_submission["id"],
        FakeCopywritingProvider(),
        monkeypatch,
    )
    assert stale_response.status_code == 200
    assert stale_response.json()["status"] == "insufficient_evidence"
    assert f"reference_version:{truth['id']}@1" in stale_response.json()["result"]["missing_references"]

    current = copy_client.get("/api/copywriting/rubric?subrole=copywriter", headers=auth(employee)).json()
    versioned = copy_client.post(
        "/api/copywriting/rubric/versions",
        headers=manager_headers(manager, tenant_id),
        json={
            "version": "copywriting-v2",
            "subrole": "copywriter",
            "passing_threshold": 82,
            "mandatory_gates": current["mandatory_gates"],
            "criteria": current["criteria"],
        },
    )
    assert versioned.status_code == 200, versioned.text
    assert copy_client.get("/api/copywriting/rubric", headers=auth(employee)).json()["version"] == "copywriting-v2"
    with SessionLocal() as db:
        versions = db.query(RubricVersion).filter_by(
            tenant_id=tenant_id,
            evaluation_type="copywriting",
            subrole="copywriter",
        ).count()
        assert versions == 2
        document = db.query(ReferenceDocument).filter_by(id=truth["id"]).one()
        assert document.version == 2
        assert document.version_history_json[0]["version"] == 1
        chunks = db.query(ReferenceChunk).filter_by(
            reference_id=truth["id"],
            document_version=2,
        ).all()
        assert chunks
        assert all(isinstance(chunk.embedding_json, list) for chunk in chunks)
        assert db.query(ReferenceChunk).filter_by(
            reference_id=truth["id"],
            document_version=1,
        ).count() > 0


def test_changed_reference_requires_explicit_reapproval(copy_client):
    _, employee, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee["tenant_id"]
    reference = create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="voice",
        category="brand_guidelines",
        content="Tone: warm.",
    )
    updated = copy_client.put(
        f"/api/references/{reference['id']}",
        headers=manager_headers(manager, tenant_id),
        json={
            "title": "Voice",
            "markdown_content": "Tone: formal.",
            "subrole": "copywriter",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["approval_status"] == "pending"


def test_manager_overrides_are_separate_from_immutable_ai_result(copy_client, monkeypatch):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    create_reference(copy_client, manager, tenant_id, slug="voice", category="brand_guidelines", content="Tone: warm.")
    submission = create_submission(copy_client, employee)
    response = evaluate(copy_client, employee, submission["id"], FakeCopywritingProvider(), monkeypatch)
    evaluation_id = response.json()["evaluation_id"]
    review = copy_client.post(
        f"/api/copywriting/evaluations/{evaluation_id}/manager-review",
        headers=manager_headers(manager, tenant_id),
        json={
            "accept_ai_evaluation": False,
            "score_overrides": [{
                "criterion_key": "clarity_readability",
                "score": 2,
                "justification": "The opening sentence is difficult to parse.",
            }],
            "feedback_corrections": [{
                "criterion_key": "clarity_readability",
                "corrected_feedback": "Shorten the opening sentence.",
            }],
            "review_comments": "Please make the first sentence more direct.",
            "final_approval_status": "needs_revision",
        },
    )
    assert review.status_code == 200, review.text
    output = review.json()
    ai_criterion = next(item for item in output["result"]["criteria"] if item["criterion_key"] == "clarity_readability")
    assert ai_criterion["score"] == 4
    assert output["manager_review"]["score_overrides"][0]["score"] == 2
    assert output["manager_review"]["final_approval_status"] == "needs_revision"
    with SessionLocal() as db:
        assert db.query(EvaluationManagerReview).filter_by(evaluation_event_id=evaluation_id).count() == 1
        event = db.query(EvaluationEvent).filter_by(id=evaluation_id).one()
        assert event.result_json["criteria"][0]["score"] == 4


def test_malformed_provider_output_fails_without_saving_evaluation(copy_client, monkeypatch):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    create_reference(copy_client, manager, employee_data["tenant_id"], slug="voice", category="brand_guidelines", content="Tone: warm.")
    submission = create_submission(copy_client, employee)

    class MalformedProvider(FakeCopywritingProvider):
        def review_copywriting(self, *args, **kwargs):
            return {"criteria": [], "claims": []}

    response = evaluate(copy_client, employee, submission["id"], MalformedProvider(), monkeypatch)
    assert response.status_code == 502
    with SessionLocal() as db:
        assert db.query(EvaluationEvent).filter_by(submission_id=submission["id"]).count() == 0


def test_general_workflow_and_upload_restrictions_remain_unchanged(copy_client, monkeypatch):
    from app.ai_provider import ProviderError

    def fail_provider():
        raise ProviderError("private provider details")

    monkeypatch.setattr("app.evaluations.create_provider", fail_provider)
    monkeypatch.setattr("app.copywriting.create_provider", fail_provider)
    employee, employee_data, manager_token, _ = create_employee_and_manager(copy_client)
    create_reference(
        copy_client,
        manager_token,
        employee_data["tenant_id"],
        slug="general-workflow-brand-guide",
        category="brand_guidelines",
        content="# Acme brand guidelines",
    )
    submission = copy_client.post(
        "/api/submissions",
        headers=auth(employee),
        json={
            "title": "Existing workflow",
            "work_type": "text",
            "content_text": "Existing text with clear evidence.",
            "role_context": {
                "brand": "Acme",
                "task_type": "meta_ad",
                "platform": "Meta",
                "target_audience": "Adults",
                "task_objective": "Clicks",
                "creative_brief": "Clear offer.",
            },
        },
    )
    assert submission.status_code == 200
    response = copy_client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=auth(employee),
    )
    assert response.status_code == 503
    assert copy_client.post(
        "/api/copywriting/submissions",
        headers=auth(employee),
        json={
            "title": "Unsupported file",
            "brand": "Acme",
            "subrole": "copywriter",
            "task_type": "meta_ad",
            "platform": "Meta",
            "target_audience": "Adults",
            "task_objective": "Clicks",
            "creative_brief": "Clear offer.",
            "file_id": 999999,
        },
    ).status_code == 403


def test_copywriter_can_review_demo_cotton_work_in_tenant_five_with_approved_references(copy_client, monkeypatch):
    employee_token, employee, manager_token, _manager = create_employee_and_manager(copy_client)
    with SessionLocal() as db:
        db.add_all([
            Tenant(id=4, name="Tenant Four", slug="tenant-four"),
            Tenant(id=5, name="Small A's Tenant", slug="small-a-tenant"),
        ])
        db.add(Membership(
            user_id=employee["id"],
            tenant_id=5,
            role=RoleName.USER.value,
            subroles=["copywriter"],
        ))
        db.commit()

    create_reference(
        copy_client,
        manager_token,
        employee["tenant_id"],
        slug="other-brand-guidelines",
        category="brand_guidelines",
        content="# Other brand\nUse a formal tone.",
        brand="Other Brand",
    )
    create_reference(
        copy_client,
        manager_token,
        employee["tenant_id"],
        slug="other-product-truth",
        category="product_truth",
        content="# Other product\nMade of wool.",
        brand="Other Brand",
    )

    expected_references = [
        {
            "slug": "demo-cotton-brand-guidelines",
            "category": "brand_guidelines",
            "content": "# Demo Cotton Brand Guidelines\nUse a friendly, simple, conversational voice. Avoid exaggerated claims.",
            "task_type": None,
        },
        {
            "slug": "demo-cotton-product-truth",
            "category": "product_truth",
            "content": "# Demo Cotton Product Truth\nThe T-shirt is 100% cotton, soft, breathable, and made for everyday casual wear.",
            "task_type": None,
        },
        {
            "slug": "demo-cotton-instagram-guidelines",
            "category": "platform_guidelines",
            "content": (
                "# Demo Cotton Instagram Platform Guidelines\n"
                "For Instagram platform policies placement format rules, use this short readable approved ad example: "
                "\"Stay comfortable in our soft, breathable 100% cotton T-shirt. Made for everyday comfort, "
                "wherever your day takes you. Explore Demo Cotton today.\" Include verified benefits and a clear call to action."
            ),
            "task_type": "meta_ad",
        },
    ]
    for reference in expected_references:
        created = create_reference(
            copy_client,
            manager_token,
            5,
            slug=reference["slug"],
            category=reference["category"],
            content=reference["content"],
            brand="Demo Cotton",
            task_type=reference["task_type"],
        )
        assert created["approval_status"] == "approved"
    listed_references = copy_client.get(
        "/api/references?approval_status=approved",
        headers=manager_headers(manager_token, 5),
    )
    assert listed_references.status_code == 200
    assert {reference["id"] for reference in listed_references.json()} == {3, 4, 5}

    class TrackingCopywritingProvider(FakeCopywritingProvider):
        def __init__(self):
            super().__init__()
            self.reference_ids = []

        def review_copywriting(self, submission_text, context, criteria, references, reference_conflicts):
            self.reference_ids = [reference["id"] for reference in references]
            return super().review_copywriting(
                submission_text,
                context,
                criteria,
                references,
                reference_conflicts,
            )

    provider = TrackingCopywritingProvider()
    monkeypatch.setattr("app.copywriting.create_provider", lambda: provider)
    tenant_headers = {
        **auth(employee_token),
        "X-Tenant-ID": "5",
    }
    selected_me = copy_client.get("/api/me", headers=tenant_headers)
    assert selected_me.status_code == 200
    assert selected_me.json()["has_tenant_membership"] is True
    assert selected_me.json()["subroles"] == ["copywriter"]
    submission = copy_client.post(
        "/api/submissions",
        headers=tenant_headers,
        json={
            "title": "Cotton T Shirt",
            "work_type": "text",
            "content_text": (
                "Stay comfortable in our soft, breathable 100% cotton T-shirt.\n\n"
                "Made for everyday comfort, wherever your day takes you.\n\n"
                "Explore Demo Cotton today."
            ),
            "role_context": {
                "brand": "Demo Cotton",
                "task_type": "meta_ad",
                "platform": "Instagram",
                "target_audience": "People seeking comfortable everyday clothing",
                "task_objective": "Introduce the Demo Cotton T-shirt",
                "creative_brief": "",
            },
        },
    )
    assert submission.status_code == 200, submission.text
    review = copy_client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=tenant_headers,
    )
    assert review.status_code == 200, review.text
    assert set(provider.reference_ids) == {3, 4, 5}, review.json()[0]["result"]["retrieval_diagnostics"]


def test_product_context_rag_evaluation_and_frontend_independent_review_api(copy_client, monkeypatch):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    mini = create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="acme-traillite-mini-truth",
        category="product_truth",
        content=(
            "Product: TrailLite Mini\n"
            "Runtime: up to 12 hours.\n"
            "Battery capacity: 4,000 mAh."
        ),
    )
    pro = create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="acme-traillite-pro-truth",
        category="product_truth",
        content=(
            "Product: TrailLite Pro\n"
            "Runtime: up to 18 hours.\n"
            "Battery capacity: 6,000 mAh."
        ),
    )
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="acme-brand-guidelines",
        category="brand_guidelines",
        content="Use clear, factual product language.",
    )
    decoys = {
        "wrong-brand-traillite-mini": create_reference(
            copy_client,
            manager,
            tenant_id,
            slug="wrong-brand-traillite-mini",
            category="product_truth",
            content="Product: TrailLite Mini. Runtime: 30 hours.",
            brand="Other",
        ),
        "pending-traillite-mini": create_reference(
            copy_client,
            manager,
            tenant_id,
            slug="pending-traillite-mini",
            category="product_truth",
            content="Product: TrailLite Mini. Runtime: 30 hours.",
            approval_status="pending",
        ),
        "wrong-task-traillite-mini": create_reference(
            copy_client,
            manager,
            tenant_id,
            slug="wrong-task-traillite-mini",
            category="product_truth",
            content="Product: TrailLite Mini. Runtime: 30 hours.",
            task_type="social_caption",
        ),
        "wrong-subrole-traillite-mini": create_reference(
            copy_client,
            manager,
            tenant_id,
            slug="wrong-subrole-traillite-mini",
            category="product_truth",
            content="Product: TrailLite Mini. Runtime: 30 hours.",
            subrole="media_buying",
        ),
    }
    _, other_tenant = register_and_login(copy_client)
    decoys["other-tenant-traillite-mini"] = create_reference(
        copy_client,
        manager,
        other_tenant["tenant_id"],
        slug="other-tenant-traillite-mini",
        category="product_truth",
        content="Product: TrailLite Mini. Runtime: 30 hours.",
    )

    case = ProductRetrievalCase(
        case_id="trail-lite-mini-runtime",
        query="TrailLite Mini battery runtime product facts",
        tenant_id=tenant_id,
        brand="Acme",
        subrole="copywriter",
        task_type="meta_ad",
        expected_product_sources=("acme-traillite-mini-truth",),
        context={
            "platform": "Instagram",
            "target_audience": "hikers",
            "task_objective": "describe verified runtime",
            "creative_brief": "Focus on the TrailLite Mini runtime.",
        },
        required_context=("platform", "target_audience", "task_objective"),
    )
    with SessionLocal() as db:
        report = evaluate_product_retrieval(db, case)

    assert report["expected_vs_actual"]["matched_product_sources"] == [
        "acme-traillite-mini-truth"
    ]
    assert report["expected_vs_actual"]["unexpected_product_sources"] == [
        "acme-traillite-pro-truth"
    ]
    product_ranks = {
        source["slug"]: source["rank"]
        for source in report["selected_references"]
        if source["category"] == "product_truth"
    }
    assert product_ranks["acme-traillite-mini-truth"] < product_ranks[
        "acme-traillite-pro-truth"
    ]
    assert report["status"] == "fail"
    assert any(
        "Unexpected product-truth references" in reason
        for reason in report["failure_reasons"]
    )
    assert report["retrieval_latency_ms"] >= 0
    assert report["usage_metrics"]["inference_performed"] is False
    assert report["usage_metrics"]["estimated_cost"] is None

    class TrackingProvider(FakeCopywritingProvider):
        def __init__(self):
            super().__init__(claim_status="unsupported", critical=True)
            self.reference_ids = []

        def review_copywriting(self, submission_text, context, criteria, references, reference_conflicts):
            self.reference_ids = [reference["id"] for reference in references]
            return super().review_copywriting(
                submission_text,
                context,
                criteria,
                references,
                reference_conflicts,
            )

    provider = TrackingProvider()
    monkeypatch.setattr("app.copywriting.create_provider", lambda: provider)
    submission = create_submission(
        copy_client,
        employee,
        text="TrailLite Mini runs for 24 hours on a single charge.",
    )
    evaluated = evaluate(copy_client, employee, submission["id"], provider, monkeypatch)
    assert evaluated.status_code == 200, evaluated.text
    body = evaluated.json()
    assert body["status"] != "pass"
    assert body["result"]["claims"][0]["status"] == "unsupported"
    assert body["result"]["reference_conflicts"]
    assert {mini["id"], pro["id"]}.issubset(set(provider.reference_ids))
    assert not set(provider.reference_ids).intersection(
        reference["id"] for reference in decoys.values()
    )

    traced_sources = {
        (reference["source_id"], reference["version"])
        for reference in body["result"]["references"]
    }
    assert (mini["id"], mini["version"]) in traced_sources
    assert (pro["id"], pro["version"]) in traced_sources

    workflow = copy_client.get(
        f"/api/copywriting/submissions/{submission['id']}/workflow",
        headers=auth(employee),
    )
    assert workflow.status_code == 200, workflow.text
    assert workflow.json()["evaluations"][0]["evaluation_id"] == body["evaluation_id"]


@pytest.mark.parametrize("link_by_title", [False, True])
def test_product_scoped_retrieval_preserves_shared_guidance_and_excludes_other_products(
    copy_client,
    monkeypatch,
    link_by_title,
):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    mini = create_product(
        copy_client,
        manager,
        tenant_id,
        name="TrailLite Mini",
        attributes={"battery_capacity": "4000 mAh", "runtime": "12 hours"},
    )
    mini_variant = create_product(
        copy_client,
        manager,
        tenant_id,
        name="TrailLite Mini Plus",
        attributes={"battery_capacity": "5000 mAh", "runtime": "15 hours"},
    )
    pro = create_product(
        copy_client,
        manager,
        tenant_id,
        name="TrailLite Pro",
        attributes={"battery_capacity": "6000 mAh", "runtime": "18 hours"},
    )
    other_tenant_user, other_tenant = register_and_login(copy_client)
    other_tenant_product = create_product(
        copy_client,
        manager,
        other_tenant["tenant_id"],
        name="TrailLite Mini",
        attributes={"battery_capacity": "9000 mAh", "runtime": "30 hours"},
    )
    assert other_tenant_user
    listed_products = copy_client.get("/api/products", headers=auth(employee))
    assert listed_products.status_code == 200
    assert {item["id"] for item in listed_products.json()} == {
        mini["id"],
        mini_variant["id"],
        pro["id"],
    }

    mini_reference = create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="trail-lite-mini-truth",
        category="product_truth",
        content="Product: TrailLite Mini\nRuntime: up to 12 hours.\nBattery: 4000 mAh.",
        product_ids=[mini["id"]],
    )
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="trail-lite-mini-variant-truth",
        category="product_truth",
        content="Product: TrailLite Mini Plus\nRuntime: up to 15 hours.\nBattery: 5000 mAh.",
        product_ids=[mini_variant["id"]],
    )
    pro_reference = create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="trail-lite-pro-truth",
        category="product_truth",
        content="Product: TrailLite Pro\nRuntime: up to 18 hours.\nBattery: 6000 mAh.",
        product_ids=[pro["id"]],
    )
    shared = create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="acme-shared-voice",
        category="brand_guidelines",
        content="Acme voice: clear, practical, and conversational.",
    )
    legacy = create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="legacy-unassociated-product-truth",
        category="product_truth",
        content="TrailLite products may run for up to 99 hours.",
    )
    cross_tenant_reference = create_reference(
        copy_client,
        manager,
        other_tenant["tenant_id"],
        slug="other-tenant-trail-lite-mini",
        category="product_truth",
        content="Product: TrailLite Mini\nRuntime: 30 hours.",
        product_ids=[other_tenant_product["id"]],
    )

    with SessionLocal() as db:
        product_report = evaluate_product_retrieval(
            db,
            ProductRetrievalCase(
                case_id="trail-lite-mini-explicit-product",
                query="TrailLite Mini runtime and battery capacity",
                tenant_id=tenant_id,
                brand="Acme",
                subrole="copywriter",
                task_type="meta_ad",
                expected_product_sources=("trail-lite-mini-truth",),
                product_id=mini["id"],
            ),
        )
    assert product_report["status"] == "pass"
    assert product_report["cross_product_contamination"] == []
    assert product_report["correct_product_recall"] is True
    assert product_report["grounding_accuracy"] == 1.0
    assert product_report["retrieval_latency_ms"] >= 0

    class TrackingProvider(FakeCopywritingProvider):
        def __init__(self):
            super().__init__(claim_status="unsupported", critical=True)
            self.reference_ids = []
            self.product_ids = []

        def review_copywriting(self, submission_text, context, criteria, references, reference_conflicts):
            self.reference_ids = [reference["id"] for reference in references]
            self.product_ids = [reference["product_ids"] for reference in references]
            assert context["product_id"] == str(mini["id"])
            assert context["product_name"] == "TrailLite Mini"
            assert "4000 mAh" in context["product_attributes_text"]
            return super().review_copywriting(
                submission_text,
                context,
                criteria,
                references,
                reference_conflicts,
            )

    provider = TrackingProvider()
    monkeypatch.setattr("app.copywriting.create_provider", lambda: provider)
    submission = create_submission(
        copy_client,
        employee,
        text="TrailLite Mini runs for 12 hours at standard brightness.",
        product_id=mini["id"],
    )
    response = evaluate(copy_client, employee, submission["id"], provider, monkeypatch)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "needs_revision"
    assert set(provider.reference_ids) == {mini_reference["id"], shared["id"]}
    assert pro_reference["id"] not in provider.reference_ids
    assert legacy["id"] not in provider.reference_ids
    assert cross_tenant_reference["id"] not in provider.reference_ids
    assert all(
        mini["id"] in product_ids
        for reference_id, product_ids in zip(provider.reference_ids, provider.product_ids)
        if reference_id == mini_reference["id"]
    )
    assert (mini_reference["id"], mini_reference["version"]) in {
        (item["source_id"], item["version"])
        for item in result["result"]["references"]
    }

    api_submission = copy_client.post(
        "/api/submissions",
        headers=auth(employee),
        json={
            "title": "  traillite mini  " if link_by_title else "Product-aware API submission",
            "work_type": "text",
            "content_text": "TrailLite Mini runs for 12 hours.",
            **({} if link_by_title else {"product_id": mini["id"]}),
            "role_context": {
                "brand": "" if link_by_title else "Acme",
                "task_type": "meta_ad",
                "platform": "Instagram",
                "target_audience": "hikers",
                "task_objective": "describe verified runtime",
                "creative_brief": "Focus on the TrailLite Mini runtime.",
            },
        },
    )
    assert api_submission.status_code == 200, api_submission.text
    metadata = api_submission.json()["metadata_json"]
    assert metadata["product_id"] == mini["id"]
    assert metadata["role_context"]["brand"] == mini["brand"]
    api_review = copy_client.post(
        f"/api/submissions/{api_submission.json()['id']}/review",
        headers=auth(employee),
    )
    assert api_review.status_code == 200, api_review.text
    assert set(provider.reference_ids) == {mini_reference["id"], shared["id"]}

    wrong_brand = copy_client.post(
        "/api/copywriting/submissions",
        headers=auth(employee),
        json={
            "title": "Wrong product brand",
            "brand": "Other Brand",
            "product_id": mini["id"],
            "task_type": "meta_ad",
            "platform": "Instagram",
            "target_audience": "hikers",
            "task_objective": "describe runtime",
            "creative_brief": "Describe verified runtime.",
            "content_text": "TrailLite Mini runs for 12 hours.",
        },
    )
    assert wrong_brand.status_code == 422


def test_submission_title_requires_choice_for_duplicate_products_and_ignores_partial_names(copy_client):
    employee, data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = data["tenant_id"]
    first = create_product(copy_client, manager, tenant_id, name="XYZ1234")
    second = create_product(copy_client, manager, tenant_id, name="xyz1234", brand="Another brand")

    def submit(title, **options):
        return copy_client.post(
            "/api/submissions",
            headers=auth(employee),
            json={"title": title, "content_text": "Submitted work", **options},
        )

    ambiguous = submit("XYZ1234")
    assert ambiguous.status_code == 422
    assert "Select the intended product" in ambiguous.json()["detail"]
    explicit = submit("XYZ1234", product_id=second["id"])
    assert explicit.status_code == 200, explicit.text
    assert explicit.json()["metadata_json"]["product_id"] == second["id"]
    assert explicit.json()["metadata_json"]["role_context"]["brand"] == second["brand"]
    unmatched = submit(first["name"] + " draft")
    assert unmatched.status_code == 200, unmatched.text
    assert "product_id" not in unmatched.json()["metadata_json"]


def test_submission_title_supplies_configured_task_product_and_brand(copy_client):
    employee, data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = data["tenant_id"]
    product = create_product(copy_client, manager, tenant_id, name="XYZ1234")
    headers = manager_headers(manager, tenant_id)
    definition = copy_client.post(
        "/api/task-definitions", headers=headers, json={"key": "catalog-copy", "scope": "tenant"}
    )
    assert definition.status_code == 200, definition.text
    task_id = definition.json()["id"]
    task_url = f"/api/task-definitions/{task_id}/versions"
    version = copy_client.post(task_url, headers=headers, json={
        "name": "Catalog copy",
        "review_work_types": ["text"],
        "professional_role_ids": ["copywriter"],
        "input_schema": [
            {"key": "item", "label": "Item", "type": "product", "required": True},
            {"key": "label", "label": "Brand", "type": "brand", "required": True},
        ],
    })
    assert version.status_code == 200, version.text
    version_id = version.json()["id"]
    published = copy_client.post(f"{task_url}/{version_id}/publish", headers=headers)
    assert published.status_code == 200, published.text

    submission = copy_client.post("/api/submissions", headers=auth(employee), json={
        "title": "XYZ1234",
        "content_text": "Catalog copy",
        "task_definition_id": task_id,
        "task_version_id": version_id,
        "performing_role_id": "copywriter",
        "task_inputs": {},
        "save_as_draft": True,
    })
    assert submission.status_code == 200, submission.text
    assert submission.json()["task_inputs_json"] == {"item": product["id"], "label": product["brand"]}


def test_product_identity_missing_returns_insufficient_evidence_without_provider_call(
    copy_client,
    monkeypatch,
):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    create_product(
        copy_client,
        manager,
        tenant_id,
        name="TrailLite Mini",
        attributes={"runtime": "12 hours"},
    )
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="trail-lite-mini-truth",
        category="product_truth",
        content="Product: TrailLite Mini\nRuntime: up to 12 hours.",
    )
    create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="acme-shared-voice",
        category="brand_guidelines",
        content="Use clear, practical language.",
    )
    provider = FakeCopywritingProvider()
    submission = create_submission(
        copy_client,
        employee,
        text="TrailLite Mini has a 12-hour runtime.",
    )
    response = evaluate(copy_client, employee, submission["id"], provider, monkeypatch)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "insufficient_evidence"
    assert result["overall_score"] is None
    assert "context:product_id" in result["result"]["missing_references"]
    assert "context:product_id" in result["result"]["retrieval_diagnostics"]["missing_context"]
    assert result["result"]["references"] == []
    assert provider.calls == 0


def test_product_association_api_rejects_cross_tenant_product_ids(copy_client):
    _, employee_data, manager, _ = create_employee_and_manager(copy_client)
    _, other_tenant = register_and_login(copy_client)
    other_product = create_product(
        copy_client,
        manager,
        other_tenant["tenant_id"],
        name="Private Product",
        brand="Acme",
    )
    response = copy_client.post(
        "/api/references",
        headers=manager_headers(manager, employee_data["tenant_id"]),
        json={
            "slug": "cross-tenant-associated-reference",
            "title": "Private facts",
            "markdown_content": "Private product facts.",
            "subrole": "copywriter",
            "category": "product_truth",
            "brand": "Acme",
            "approval_status": "approved",
            "product_ids": [other_product["id"]],
        },
    )
    assert response.status_code == 404


def test_changing_reference_product_association_requires_reapproval(copy_client):
    _, employee_data, manager, _ = create_employee_and_manager(copy_client)
    tenant_id = employee_data["tenant_id"]
    first = create_product(copy_client, manager, tenant_id, name="Product One")
    second = create_product(copy_client, manager, tenant_id, name="Product Two")
    reference = create_reference(
        copy_client,
        manager,
        tenant_id,
        slug="product-one-facts",
        category="product_truth",
        content="Verified details for product one.",
        product_ids=[first["id"]],
    )
    updated = copy_client.put(
        f"/api/references/{reference['id']}",
        headers=manager_headers(manager, tenant_id),
        json={
            "title": "Product facts",
            "markdown_content": "Verified details now apply to product two.",
            "product_ids": [second["id"]],
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == reference["version"] + 1
    assert updated.json()["approval_status"] == "pending"
    assert updated.json()["product_ids"] == [second["id"]]


def test_product_identity_does_not_block_non_product_copywriting_tasks(copy_client, monkeypatch):
    employee, employee_data, manager, _ = create_employee_and_manager(copy_client)
    create_product(
        copy_client,
        manager,
        employee_data["tenant_id"],
        name="TrailLite Mini",
    )
    create_reference(
        copy_client,
        manager,
        employee_data["tenant_id"],
        slug="acme-shared-voice",
        category="brand_guidelines",
        content="Use a friendly, concise tone.",
    )
    create_reference(
        copy_client,
        manager,
        employee_data["tenant_id"],
        slug="legacy-product-truth",
        category="product_truth",
        content="Product: TrailLite Mini. Runtime: 12 hours.",
    )
    provider = FakeCopywritingProvider()
    submission = create_submission(
        copy_client,
        employee,
        text="Thanks for joining our community. We are glad you are here.",
        creative_brief="Welcome new community members.",
    )
    response = evaluate(copy_client, employee, submission["id"], provider, monkeypatch)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "pass"
    assert {
        reference["category"]
        for reference in response.json()["result"]["references"]
    } == {"brand_guidelines"}
    assert provider.calls == 1


def test_synthetic_retrieval_metrics_with_hundreds_of_similar_products(copy_client):
    _, employee, _, manager = create_employee_and_manager(copy_client)
    tenant_id = employee["tenant_id"]
    manager_id = manager["id"]
    product_count = 200
    with SessionLocal() as db:
        products = [
            Product(
                tenant_id=tenant_id,
                name=f"TrailLite Mini {index:03d}",
                brand="Acme",
                attributes_json={
                    "runtime": f"{10 + index % 9} hours",
                    "battery_capacity": "4000 mAh",
                },
            )
            for index in range(product_count)
        ]
        db.add_all(products)
        db.flush()
        documents = [
            ReferenceDocument(
                tenant_id=tenant_id,
                slug=f"trail-lite-mini-{index:03d}-truth",
                title=f"TrailLite Mini {index:03d} verified product facts",
                markdown_content=(
                    f"Product: TrailLite Mini {index:03d}\n"
                    f"Runtime at standard brightness: {10 + index % 9} hours.\n"
                    "Battery capacity: 4000 mAh."
                ),
                subrole="copywriter",
                category="product_truth",
                brand="Acme",
                task_type="meta_ad",
                approval_status="approved",
                created_by_user_id=manager_id,
                updated_by_user_id=manager_id,
            )
            for index in range(product_count)
        ]
        db.add_all(documents)
        db.flush()
        db.add_all([
            ReferenceProduct(
                tenant_id=tenant_id,
                reference_id=document.id,
                product_id=products[index].id,
            )
            for index, document in enumerate(documents)
        ])
        shared_documents = [
            ReferenceDocument(
                tenant_id=tenant_id,
                slug="synthetic-brand-guidelines",
                title="Acme brand guidelines",
                markdown_content="Acme voice is clear, warm, practical, and avoids exaggeration.",
                subrole="all",
                category="brand_guidelines",
                brand="Acme",
                approval_status="approved",
                created_by_user_id=manager_id,
                updated_by_user_id=manager_id,
            ),
            ReferenceDocument(
                tenant_id=tenant_id,
                slug="synthetic-audience-truth",
                title="Audience profile",
                markdown_content=(
                    "Audience truth: verified runtime matters to day hikers planning "
                    "weekend trips. Explain verified runtime for product-page visits. "
                    "Promote practical battery guidance without exaggeration."
                ),
                subrole="copywriter",
                category="creative_brief",
                brand="Acme",
                task_type="meta_ad",
                approval_status="approved",
                created_by_user_id=manager_id,
                updated_by_user_id=manager_id,
            ),
            ReferenceDocument(
                tenant_id=tenant_id,
                slug="synthetic-task-guidelines",
                title="Meta ad task guidelines",
                markdown_content=(
                    "Meta platform policies: what is a verified runtime at standard "
                    "brightness? Keep the product-page claim practical, concise, "
                    "and substantiated."
                ),
                subrole="copywriter",
                category="platform_guidelines",
                brand="Acme",
                task_type="meta_ad",
                approval_status="approved",
                created_by_user_id=manager_id,
                updated_by_user_id=manager_id,
            ),
        ]
        db.add_all(shared_documents)
        db.flush()
        for document in [*documents, *shared_documents]:
            index_reference_document(db, document)
        db.commit()

        selected_indexes = (0, 37, 89, 157, 199)
        cases = [
            ProductRetrievalCase(
                case_id=f"product-{index:03d}",
                query=(
                    f"What is the verified runtime of TrailLite Mini {index:03d} "
                    "at standard brightness?"
                ),
                tenant_id=tenant_id,
                brand="Acme",
                subrole="copywriter",
                task_type="meta_ad",
                expected_product_sources=(f"trail-lite-mini-{index:03d}-truth",),
                product_id=products[index].id,
                context={
                    "platform": "Meta",
                    "target_audience": "Day hikers planning weekend trips",
                    "task_objective": "Explain verified runtime for product-page visits",
                    "creative_brief": "Promote practical battery guidance without exaggeration.",
                },
            )
            for index in selected_indexes
        ]
        cases.append(ProductRetrievalCase(
            case_id="missing-product-identity",
            query="What is the verified runtime for this product?",
            tenant_id=tenant_id,
            brand="Acme",
            subrole="copywriter",
            task_type="meta_ad",
            expected_product_sources=(),
            require_product_identity=True,
        ))
        report = evaluate_product_retrieval_suite(db, cases, k=5)

    metrics = report["metrics"]
    assert report["dataset_type"] == "synthetic"
    assert report["case_count"] == 6
    assert metrics["mean_recall_at_5"] == 1.0
    assert metrics["mean_precision_at_5"] == 1.0
    assert metrics["cross_product_contamination_rate"] == 0.0
    assert metrics["retrieval_grounding_accuracy"] == 1.0
    assert metrics["missing_product_identity_detection"] == {
        "expected": 1,
        "detected": 1,
    }
    assert report["status_counts"] == {"pass": 5, "fail": 0, "blocked": 1}
    assert metrics["mean_retrieval_latency_ms"] >= 0
    selected_categories = {
        reference["category"]
        for reference in report["cases"][0]["selected_references"]
    }
    assert {
        "product_truth",
        "brand_guidelines",
        "creative_brief",
        "platform_guidelines",
    }.issubset(selected_categories), (
        f"planned={report['cases'][0]['planned_queries']}; "
        f"selected={selected_categories}"
    )
    print(json.dumps({
        "dataset_type": report["dataset_type"],
        "case_count": report["case_count"],
        "metrics": metrics,
        "status_counts": report["status_counts"],
    }, sort_keys=True))
