import os
import tempfile
import uuid
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

_test_id = uuid.uuid4().hex
os.environ["DATABASE_URL"] = os.environ.get(
    "KALAI_TEST_DATABASE_URL",
    f"sqlite:///{(Path(tempfile.gettempdir()) / f'kalai-phase54-{_test_id}.db').as_posix()}",
)
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-phase54-storage-{_test_id}")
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


def provision_admin(client: TestClient, prefix: str):
    with SessionLocal() as db:
        tenant = Tenant(name=f"{prefix} Tenant", slug=f"{prefix}-{uuid.uuid4().hex[:8]}")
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
        db.add(Membership(
            user_id=user.id,
            tenant_id=tenant.id,
            role=RoleName.ADMIN.value,
            subroles=["unassigned"],
        ))
        db.commit()
        tenant_id = tenant.id
        email = user.email
    login = client.post("/api/auth/login", json={"email": email, "password": "AdminPassSecure123!"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}", "X-Tenant-ID": str(tenant_id)}
    return headers, tenant_id


def create_session(client: TestClient, headers):
    created = client.post("/api/onboarding/sessions", headers=headers, json={"scope": "initial_company"})
    assert created.status_code == 200
    session_id = created.json()["id"]
    context = {
        "company_identity": "Synthetic organization",
        "business_description": "A synthetic apparel company.",
        "intended_use": "Marketing content review",
        "industry": "Apparel",
        "products_or_services": [],
        "departments": [],
        "team_structure": [],
        "existing_professional_functions": ["Marketing"],
        "common_work_types": ["campaign review"],
        "expected_deliverables": ["approved copy"],
        "approval_structure": [],
        "available_knowledge_sources": [],
        "existing_software_applications": [],
    }
    saved = client.put(
        f"/api/onboarding/sessions/{session_id}/context",
        headers=headers,
        json={"change_summary": "Synthetic context", "context": context},
    )
    assert saved.status_code == 200
    return session_id


def generate_proposal(client: TestClient, headers, session_id, monkeypatch, knowledge_text=None):
    monkeypatch.setattr(
        "app.main.plan_configuration_proposal",
        lambda context: ({
            "roles": [{
                "entity_id": "role-marketing",
                "name": "Marketing Reviewer",
                "description": "Review approved marketing claims.",
                "organizational_purpose": "Keep campaign copy within approved product claims.",
                "department_or_scope": "Marketing",
                "match_type": "new_tenant_role",
            }],
            "responsibilities": [{
                "entity_id": "responsibility-marketing",
                "role_entity_id": "role-marketing",
                "title": "Marketing claim review",
                "description": "The product must be marketed as waterproof.",
                "classification": "quality",
                "priority": 80,
                "requirement_level": "mandatory",
                "expected_outcomes": ["Accurate product claim"],
                "applicable_conditions": [],
                "required_authoritative_knowledge": ["knowledge-product"],
                "unresolved_assumptions": ["The waterproof specification is not supplied."],
            }],
            "tasks": [{
                "entity_id": "task-marketing",
                "name": "Campaign review",
                "description": "Review waterproof product claims.",
                "eligible_role_entity_ids": ["role-marketing"],
                "responsibility_entity_ids": ["responsibility-marketing"],
                "review_work_types": ["text"],
                "input_schema": [],
                "prerequisites": [],
                "expected_deliverables": ["Review report"],
                "completion_expectations": ["Cite approved product truth"],
                "knowledge_requirement_ids": ["knowledge-product"],
                "rubric_criterion_ids": ["claim-accuracy"],
                "dependency_ids": [],
            }],
            "knowledge_requirements": [{
                "entity_id": "knowledge-product",
                "related_entity_ids": ["role-marketing", "responsibility-marketing", "task-marketing"],
                "required_information": knowledge_text or "Approved product truth for waterproof performance",
                "reason": "The proposed campaign may contain unsupported product claims.",
                "existing_reference": None,
                "missing_knowledge": True,
                "classification": "required",
                "source_scope": "tenant",
                "conflicts": [],
            }],
            "rubric_criteria": [{
                "key": "claim-accuracy",
                "title": "Claim accuracy",
                "description": "Whether marketing claims match approved product truth.",
                "provisional_weight": 100,
                "assessment_basis": "Submitted copy and approved product truth",
                "responsibility_entity_ids": ["responsibility-marketing"],
                "required_evidence": ["Approved product specification"],
            }],
            "dependencies": [],
        }, {
            "provider_available": True,
            "provider_call_count": 1,
            "input_tokens": 50,
            "output_tokens": 20,
            "duration_ms": 5,
            "provider": "groq",
            "model": "test-model",
        }),
    )
    result = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/generate",
        headers=headers,
        json={},
    )
    assert result.status_code == 200
    return result.json()


def test_markdown_upload_extract_remains_unapproved_and_grounding_history(client, monkeypatch):
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    headers, _tenant_id = provision_admin(client, "phase54-markdown")
    session_id = create_session(client, headers)
    with client:
        upload = client.post(
            f"/api/onboarding/sessions/{session_id}/documents/upload",
            headers=headers,
            files={"file": ("policy.md", b"# Policy\nThe product is made from breathable cotton.", "text/markdown")},
        )
        assert upload.status_code == 200
        document = upload.json()
        assert document["approval_status"] == "unapproved"
        assert document["modality"] == "markdown"

        extracted = client.post(
            f"/api/onboarding/sessions/{session_id}/documents/{document['id']}/extract",
            headers=headers,
        )
        assert extracted.status_code == 200
        assert extracted.json()["extraction_status"] in {"extracted", "partial"}

        claims = client.get(f"/api/onboarding/sessions/{session_id}/claims", headers=headers)
        assert claims.status_code == 200
        assert claims.json()[0]["authority_state"] == "non_authoritative"

        proposal = generate_proposal(client, headers, session_id, monkeypatch)
        grounded = client.post(
            f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/ground",
            headers=headers,
            json={},
        )
        assert grounded.status_code == 200
        assert grounded.json()["states"]
        history = client.get(
            f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/grounding/history",
            headers=headers,
        )
        assert history.status_code == 200
        assert len(history.json()) == 1


def test_breathable_cotton_locator_does_not_ground_waterproof_requirement(client, monkeypatch):
    headers, _tenant_id = provision_admin(client, "phase54-semantic")
    session_id = create_session(client, headers)
    approved = client.post(
        "/api/references",
        headers=headers,
        json={
            "slug": "breathable-cotton",
            "title": "Approved product truth",
            "markdown_content": "The product is made from breathable cotton.",
            "subrole": "all",
            "category": "product_truth",
            "brand": None,
            "task_type": None,
            "approval_status": "approved",
            "product_ids": [],
        },
    )
    assert approved.status_code in {200, 201}
    reference = approved.json()
    monkeypatch.setattr(
        "app.reference_retrieval.embed_query",
        lambda text: [1.0],
    )
    monkeypatch.setattr(
        "app.reference_retrieval.cosine_similarity",
        lambda left, right: 1.0,
    )
    with SessionLocal() as db:
        from app.reference_retrieval import retrieve_reference_chunks
        direct = retrieve_reference_chunks(
            db,
            tenant_id=_tenant_id,
            subrole="all",
            query_text="breathable cotton",
            max_results=6,
        )
        assert direct
    proposal = generate_proposal(
        client,
        headers,
        session_id,
        monkeypatch,
        knowledge_text="breathable cotton",
    )

    class MockVerifier:
        model = "mock-offline"
        calls = 0

        def verify_evidence_batch(self, findings, references):
            self.calls += 1
            return {
                "results": [{
                    "finding_id": findings[0]["finding_id"],
                    "status": "unsupported",
                    "explanation": "Cotton breathability does not establish waterproof performance.",
                    "citations": [{
                        "reference_id": reference["id"],
                        "version": reference["version"],
                        "chunk_id": references[0]["chunks"][0]["chunk_id"],
                        "quote": "The product is made from breathable cotton.",
                    }],
                }]
            }

    mock_provider = MockVerifier()
    from app.config import settings
    monkeypatch.setattr(settings, "GROQ_API_KEY", "mock-key")
    monkeypatch.setattr(settings, "SEMANTIC_EVIDENCE_VERIFICATION_ENABLED", True)
    monkeypatch.setattr(
        "app.organizational_knowledge.create_provider",
        lambda: mock_provider,
    )
    grounded = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/ground",
        headers=headers,
        json={},
    )
    assert grounded.status_code == 200
    states = grounded.json()["states"]
    assert states
    matching = [
        state for state in states
        if state["knowledge_requirement_id"] == "knowledge-product"
        or "waterproof" in state["required_information"].lower()
    ]
    assert matching
    for state in matching:
        assert state["state"] != "grounded"
        if state["retrieved_evidence"]:
            assert state["semantic_support"]["status"] == "unsupported"
            assert state["semantic_support"]["locator_validation"] == "valid"
    assert mock_provider.calls == len(matching) or mock_provider.calls >= 1


def test_image_limits_deduplication_and_cross_tenant_association(client):
    headers, tenant_id = provision_admin(client, "phase54-images")
    session_id = create_session(client, headers)
    png_buffer = io.BytesIO()
    Image.new("RGBA", (2, 2), (255, 255, 255, 255)).save(png_buffer, format="PNG")
    png = png_buffer.getvalue()
    first = client.post(
        f"/api/onboarding/sessions/{session_id}/documents/upload",
        headers=headers,
        files={"file": ("synthetic.png", png, "image/png")},
    )
    assert first.status_code == 200
    first_document = first.json()
    second = client.post(
        f"/api/onboarding/sessions/{session_id}/documents/upload",
        headers=headers,
        files={"file": ("same-name.png", png, "image/png")},
    )
    assert second.status_code == 200
    assert second.json()["id"] == first_document["id"]
    assert second.json()["extraction_status"] in {"not_applicable", "skipped"}
    extracted = client.post(
        f"/api/onboarding/sessions/{session_id}/documents/{first_document['id']}/extract",
        headers=headers,
    )
    assert extracted.status_code == 200
    assert extracted.json()["extraction"]["visual_content_evaluated"] is False

    other_headers, _other_tenant_id = provision_admin(client, "phase54-other")
    rejected = client.post(
        f"/api/onboarding/sessions/{session_id}/documents/associate",
        headers=other_headers,
        json={"file_id": first_document["file_id"]},
    )
    assert rejected.status_code == 404

    employee = User(
        email="phase54-employee@example.com",
        username="phase54-employee",
        password_hash=hash_password("EmployeePass123!"),
        tenant_id=tenant_id,
    )
    with SessionLocal() as db:
        db.add(employee)
        db.flush()
        db.add(Membership(
            user_id=employee.id,
            tenant_id=tenant_id,
            role=RoleName.USER.value,
            subroles=["unassigned"],
        ))
        db.commit()
    login = client.post(
        "/api/auth/login",
        json={"email": "phase54-employee@example.com", "password": "EmployeePass123!"},
    )
    employee_headers = {
        "Authorization": f"Bearer {login.json()['access_token']}",
        "X-Tenant-ID": str(tenant_id),
    }
    denied = client.get(
        f"/api/onboarding/sessions/{session_id}/documents",
        headers=employee_headers,
    )
    assert denied.status_code == 403


def test_reference_revocation_makes_grounding_stale_and_preserves_history(client, monkeypatch):
    headers, _tenant_id = provision_admin(client, "phase54-revoke")
    session_id = create_session(client, headers)
    reference = client.post(
        "/api/references",
        headers=headers,
        json={
            "slug": "approved-source",
            "title": "Approved source",
            "markdown_content": "The product is made from breathable cotton.",
            "subrole": "all",
            "category": "product_truth",
            "brand": None,
            "task_type": None,
            "approval_status": "approved",
            "product_ids": [],
        },
    )
    assert reference.status_code in {200, 201}
    proposal = generate_proposal(
        client,
        headers,
        session_id,
        monkeypatch,
        knowledge_text="breathable cotton product truth",
    )
    first = client.post(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/ground",
        headers=headers,
        json={},
    )
    assert first.status_code == 200

    revoked = client.put(
        f"/api/references/{reference.json()['id']}",
        headers=headers,
        json={
            "title": "Revoked source",
            "markdown_content": "The product is made from breathable cotton.",
            "subrole": "all",
            "category": "product_truth",
            "brand": None,
            "task_type": None,
            "approval_status": "rejected",
            "product_ids": [],
        },
    )
    assert revoked.status_code == 200

    stale = client.get(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/grounding",
        headers=headers,
    )
    assert stale.status_code == 200
    assert stale.json()["status"] == "stale"
    history = client.get(
        f"/api/onboarding/sessions/{session_id}/proposal/{proposal['id']}/grounding/history",
        headers=headers,
    )
    assert history.status_code == 200
    assert len(history.json()) == 1
