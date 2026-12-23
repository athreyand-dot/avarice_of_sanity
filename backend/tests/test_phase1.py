import hashlib
import io
import json
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import boto3
import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError
from PIL import Image
from botocore.config import Config
from fastapi.testclient import TestClient
from moto import mock_aws

_test_id = uuid.uuid4().hex
_database_file = Path(tempfile.gettempdir()) / f"kalai-test-{_test_id}.db"
os.environ["DATABASE_URL"] = os.environ.get("KALAI_TEST_DATABASE_URL", f"sqlite:///{_database_file.as_posix()}")
os.environ["STORAGE_PATH"] = str(Path(tempfile.gettempdir()) / f"kalai-storage-{_test_id}")
os.environ["SECRET_KEY"] = f"test-secret-{_test_id}"

from app.database import Base, SessionLocal, engine, get_db
from app.config import settings
from app.main import app
from app.models import AuditLog, BehavioralMemory, EvaluationEvent, Membership, OnboardingClaim, OnboardingSession, RoleName, RubricCriterion, RubricVersion, Submission, SubmissionRevision, Tenant, TenantInvitation, UploadedFile, User
from app.reports import _event_datetime
from app.schemas import EvaluationDraft, ImageEvaluationDraft
from app.security import hash_password, verify_password
from app.storage import S3CompatibleStorageService, StorageError, storage_service


@pytest.fixture
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    storage_service.base_path = Path(os.environ["STORAGE_PATH"])
    with TestClient(app) as test_client:
        yield test_client
    Base.metadata.drop_all(bind=engine)


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/api/audit-logs"),
    ("PUT", "/api/copywriting/pilot-config"),
    ("POST", "/api/copywriting/evaluations/{evaluation_id}/manager-review"),
])
def test_selected_tenant_admin_routes_use_tenant_role_policy(method, path):
    from app.deps import require_tenant_admin

    route, = [route for route in app.routes if route.path == path and method in route.methods]
    assert require_tenant_admin in {dependency.call for dependency in route.dependant.dependencies}


def register_and_login(
    client: TestClient,
    username: str | None = None,
    role: str | None = None,
    subroles: list[str] | None = None,
):
    unique = uuid.uuid4().hex[:12]
    username = username or f"user-{unique}"
    email = f"{unique}@example.com"
    payload = {"email": email, "username": username, "password": "StrongPass123!"}
    if role:
        payload["role"] = role
    registered = client.post("/api/auth/register", json=payload)
    assert registered.status_code == 200, registered.text
    login = client.post("/api/auth/login", json={"email": email, "password": "StrongPass123!"})
    assert login.status_code == 200, login.text
    with SessionLocal() as db:
        membership = db.query(Membership).filter_by(user_id=registered.json()["id"]).one()
        membership.subroles = subroles or ["media_buying"]
        if subroles is None:
            for work_type, criteria in (
                (
                    "text",
                    [
                        ("clarity", "Clarity", "Check whether the main point is easy to understand."),
                        ("goal_alignment", "Goal alignment", "Check whether the text addresses its stated goal."),
                        ("supporting_evidence", "Supporting evidence", "Check whether claims use specific details."),
                    ],
                ),
                (
                    "image",
                    [
                        ("visual_clarity", "Visual clarity", "Check whether main visible elements are easy to see."),
                        ("composition", "Composition", "Check the placement, balance, and focus of elements."),
                        ("color_contrast", "Color and contrast", "Check visible color relationships and contrast."),
                    ],
                ),
            ):
                rubric = RubricVersion(
                    tenant_id=registered.json()["tenant_id"],
                    version="test-media-buying-v1",
                    work_type=work_type,
                    subrole="media_buying",
                    evaluation_type="general",
                    is_active=True,
                    criteria=[
                        RubricCriterion(criterion_key=key, name=name, guidance=guidance)
                        for key, name, guidance in criteria
                    ],
                )
                db.add(rubric)
        db.commit()
    return login.json()["access_token"], registered.json()


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def image_bytes(image_format: str) -> bytes:
    image = Image.new("RGB", (96, 64), color="white")
    from PIL import ImageDraw

    draw = ImageDraw.Draw(image)
    draw.rectangle((8, 8, 42, 55), fill="blue")
    draw.ellipse((54, 14, 86, 46), fill="red")
    output = io.BytesIO()
    image.save(output, format=image_format)
    return output.getvalue()


def test_registration_login_and_default_role(client):
    token, user_data = register_and_login(client, subroles=["copywriter"])
    response = client.get("/api/me", headers=auth(token))
    assert response.status_code == 200
    assert response.json()["id"] == user_data["id"]
    assert response.json()["role"] == RoleName.USER.value

    with SessionLocal() as db:
        membership = db.query(Membership).filter_by(user_id=user_data["id"]).one()
        assert membership.role == RoleName.USER.value
        assert membership.subroles == ["copywriter"]


def test_new_users_are_unassigned_and_cannot_review_until_assigned(client, monkeypatch):
    unique = uuid.uuid4().hex[:12]
    email = f"{unique}@example.com"
    registered = client.post(
        "/api/auth/register",
        json={"email": email, "username": f"user-{unique}", "password": "StrongPass123!"},
    )
    assert registered.status_code == 200
    assert registered.json()["subroles"] == ["unassigned"]
    token = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPass123!"},
    ).json()["access_token"]
    submission = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Unassigned draft", "work_type": "text", "content_text": "A draft."},
    )
    assert submission.status_code == 200

    provider = FakeReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    review = client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=auth(token),
    )
    assert review.status_code == 409
    assert "Assign at least one work subrole" in review.json()["detail"]
    workflow = client.get(f"/api/submissions/{submission.json()['id']}/workflow", headers=auth(token))
    assert workflow.status_code == 200
    assert "Assign at least one work subrole" in workflow.json()["review_unavailable_reason"]
    with SessionLocal() as db:
        assert db.query(EvaluationEvent).filter_by(submission_id=submission.json()["id"]).count() == 0


def test_health_smoke(client):
    assert client.get("/health").json() == {"status": "ok"}
    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready", "database": "ok"}


def test_readiness_failure_is_sanitized_and_logged(client, caplog):
    class FailedDatabase:
        def execute(self, _statement):
            raise SQLAlchemyError("private connection details")

    def failed_db():
        yield FailedDatabase()

    app.dependency_overrides[get_db] = failed_db
    try:
        response = client.get("/ready")
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 503
    assert response.json() == {"detail": "Database is not ready"}
    assert "private connection details" not in response.text
    assert "private connection details" not in caplog.text
    assert "database readiness check failed" in caplog.text


def test_submission_listing_supports_bounded_stable_pagination(client):
    token, _ = register_and_login(client)
    created_ids = []
    for index in range(3):
        created = client.post(
            "/api/submissions",
            headers=auth(token),
            json={
                "title": f"Page {index}",
                "work_type": "text",
                "content_text": f"Submission {index} with a clear goal.",
            },
        )
        assert created.status_code == 200
        created_ids.append(created.json()["id"])

    legacy = client.get("/api/submissions", headers=auth(token))
    first_page = client.get("/api/submissions?limit=2&offset=0", headers=auth(token))
    second_page = client.get("/api/submissions?limit=2&offset=2", headers=auth(token))
    assert legacy.status_code == first_page.status_code == second_page.status_code == 200
    assert len(legacy.json()) == 3
    assert [item["id"] for item in first_page.json()] == list(reversed(created_ids[-2:]))
    assert [item["id"] for item in second_page.json()] == [created_ids[0]]
    assert client.get("/api/submissions?limit=501", headers=auth(token)).status_code == 422
    assert client.get("/api/submissions?offset=-1", headers=auth(token)).status_code == 422


def test_query_indexes_cover_report_and_retrieval_paths(client):
    expected_indexes = {
        "submissions": {"ix_submissions_tenant_created", "ix_submissions_tenant_user_created"},
        "submission_revisions": {"ix_submission_revisions_submission_created"},
        "uploaded_files": {"ix_uploaded_files_tenant_user"},
        "audit_logs": {"ix_audit_logs_tenant_created"},
        "evaluation_events": {
            "ix_evaluation_events_tenant_created",
            "ix_evaluation_events_tenant_submission_created",
        },
    }
    inspector = inspect(engine)
    for table_name, expected in expected_indexes.items():
        present = {index["name"] for index in inspector.get_indexes(table_name)}
        assert expected <= present

    if engine.dialect.name == "sqlite":
        with engine.connect() as connection:
            submission_plan = connection.exec_driver_sql(
                "EXPLAIN QUERY PLAN SELECT id FROM submissions "
                "WHERE tenant_id = 1 ORDER BY created_at DESC LIMIT 50"
            ).all()
            event_plan = connection.exec_driver_sql(
                "EXPLAIN QUERY PLAN SELECT id FROM evaluation_events "
                "WHERE tenant_id = 1 AND created_at >= '2026-01-01' AND created_at < '2027-01-01'"
            ).all()
        assert any("ix_submissions_tenant_created" in row[3] for row in submission_plan)
        assert any("ix_evaluation_events_tenant_created" in row[3] for row in event_plan)


def test_report_event_timestamps_are_normalized_to_utc():
    event = SimpleNamespace(
        created_at=datetime(2024, 3, 1, 1, 0, tzinfo=timezone(timedelta(hours=2)))
    )
    assert _event_datetime(event) == datetime(2024, 2, 29, 23, 0, tzinfo=timezone.utc)


def test_password_hashes_use_unique_salts_and_verify():
    first_hash = hash_password("StrongPass123!")
    second_hash = hash_password("StrongPass123!")
    assert first_hash != second_hash
    assert verify_password("StrongPass123!", first_hash)
    assert not verify_password("WrongPassword!", first_hash)


def test_registration_cannot_escalate_role_or_access_privileged_routes(client):
    token, user_data = register_and_login(client, role=RoleName.MEKANIC.value)
    with SessionLocal() as db:
        membership = db.query(Membership).filter_by(user_id=user_data["id"]).one()
        assert membership.role == RoleName.USER.value

    assert client.get("/api/audit-logs", headers=auth(token)).status_code == 403
    accessible_tenants = client.get("/api/tenants", headers=auth(token))
    assert accessible_tenants.status_code == 200
    assert [tenant["id"] for tenant in accessible_tenants.json()] == [user_data["tenant_id"]]
    assert client.post("/api/tenants", headers=auth(token), json={"name": "Escalated", "slug": "escalated"}).status_code == 403
    with SessionLocal() as db:
        denials = db.query(AuditLog).filter_by(action="authorization_denied", actor_user_id=user_data["id"]).count()
        assert denials == 2


def test_audit_log_records_core_mutations(client):
    token, user_data = register_and_login(client)
    wrong_login = client.post(
        "/api/auth/login",
        json={"email": user_data["email"], "password": "NeverLogThisPassword"},
    )
    assert wrong_login.status_code == 401
    submission = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Audited submission", "work_type": "text", "content_text": "content"},
    )
    assert submission.status_code == 200
    upload = client.post(
        "/api/files/upload",
        headers=auth(token),
        files={"file": ("audit.md", b"audited", "text/markdown")},
    )
    assert upload.status_code == 200
    assert client.get("/api/audit-logs", headers=auth(token)).status_code == 403

    with SessionLocal() as db:
        membership = db.query(Membership).filter_by(user_id=user_data["id"]).one()
        membership.role = RoleName.ADMIN.value
        db.commit()

    logs = client.get("/api/audit-logs", headers=auth(token))
    assert logs.status_code == 200
    actions = {entry["action"] for entry in logs.json()}
    assert {"user_registered", "login", "login_failed", "authorization_denied", "submission_created", "file_uploaded"} <= actions
    serialized_logs = str(logs.json())
    assert "NeverLogThisPassword" not in serialized_logs
    assert "StrongPass123!" not in serialized_logs
    assert "audited" not in serialized_logs
    failed_login = next(entry for entry in logs.json() if entry["action"] == "login_failed")
    assert failed_login["details_json"] == {"reason": "invalid_credentials"}


def test_admin_and_mekanic_permissions_are_independent(client):
    admin_token, admin = register_and_login(client)
    meka_token, meka = register_and_login(client)
    with SessionLocal() as db:
        admin_membership = db.query(Membership).filter_by(user_id=admin["id"]).one()
        admin_membership.role = RoleName.ADMIN.value
        meka_membership = db.query(Membership).filter_by(user_id=meka["id"]).one()
        meka_membership.role = RoleName.MEKANIC.value
        db.commit()

    assert client.get("/api/audit-logs", headers=auth(admin_token)).status_code == 200
    assert client.get("/api/me", headers=auth(admin_token)).json()["role"] == RoleName.ADMIN.value
    assert client.get("/api/me", headers=auth(meka_token)).json()["role"] == RoleName.MEKANIC.value
    assert client.post(
        "/api/tenants",
        headers=auth(admin_token),
        json={"name": "Admin Created", "slug": f"admin-{uuid.uuid4().hex[:8]}"},
    ).status_code == 403
    created_tenant = client.post(
        "/api/tenants",
        headers=auth(meka_token),
        json={"name": "Mekanic Created", "slug": f"mekanic-{uuid.uuid4().hex[:8]}"},
    )
    assert created_tenant.status_code == 200
    admin_tenants = client.get("/api/tenants", headers=auth(admin_token))
    meka_tenants = client.get("/api/tenants", headers=auth(meka_token))
    assert len(admin_tenants.json()) == 1
    assert any(tenant["id"] == created_tenant.json()["id"] for tenant in meka_tenants.json())


def test_cross_tenant_submission_and_file_access_are_denied(client, monkeypatch):
    token_a, _ = register_and_login(client)
    token_b, _ = register_and_login(client)
    created = client.post(
        "/api/submissions",
        headers=auth(token_a),
        json={"title": "Private submission", "work_type": "text", "content_text": "private"},
    )
    assert created.status_code == 200
    monkeypatch.setattr("app.evaluations.create_provider", FakeReviewProvider)
    review = client.post(
        f"/api/submissions/{created.json()['id']}/review",
        headers=auth(token_a),
    )
    assert review.status_code == 200, review.text
    assert review.json()[0]["evaluation_context_snapshot"]["tenant_id"] == (
        client.get("/api/me", headers=auth(token_a)).json()["tenant_id"]
    )
    assert client.get(f"/api/submissions/{created.json()['id']}", headers=auth(token_b)).status_code == 404
    assert client.get(
        f"/api/submissions/{created.json()['id']}/workflow",
        headers=auth(token_b),
    ).status_code == 404
    assert client.get(
        "/api/submissions",
        headers={**auth(token_b), "X-Tenant-ID": str(client.get("/api/me", headers=auth(token_a)).json()["tenant_id"])},
    ).status_code == 403

    uploaded = client.post(
        "/api/files/upload",
        headers=auth(token_a),
        files={"file": ("sample.md", b"private bytes", "text/markdown")},
    )
    assert uploaded.status_code == 200, uploaded.text
    file_id = uploaded.json()["id"]
    assert client.get(f"/api/files/{file_id}", headers=auth(token_b)).status_code == 404
    attached = client.post(
        "/api/submissions",
        headers=auth(token_b),
        json={"title": "Foreign file", "work_type": "text", "file_id": file_id},
    )
    assert attached.status_code == 403
    assert len(client.get("/api/submissions", headers=auth(token_b)).json()) == 0
    with SessionLocal() as db:
        denied_file_reads = db.query(AuditLog).filter_by(
            action="file_read",
            actor_user_id=int(client.get("/api/me", headers=auth(token_b)).json()["id"]),
            outcome="denied",
        ).count()
        assert denied_file_reads == 1


def test_tenant_switching_preserves_membership_scope_and_target_admin_permissions(client, monkeypatch):
    user_token, user_data = register_and_login(client, subroles=["unassigned"])
    admin_token, admin_data = register_and_login(client)
    with SessionLocal() as db:
        db.query(Membership).filter_by(user_id=admin_data["id"]).one().role = RoleName.ADMIN.value
        db.add(Membership(
            user_id=user_data["id"],
            tenant_id=admin_data["tenant_id"],
            role=RoleName.USER.value,
            subroles=["unassigned"],
        ))
        db.commit()

    tenants = client.get("/api/tenants", headers=auth(user_token))
    assert tenants.status_code == 200
    assert {tenant["id"] for tenant in tenants.json()} == {
        user_data["tenant_id"],
        admin_data["tenant_id"],
    }

    selected_headers = {
        **auth(user_token),
        "X-Tenant-ID": str(admin_data["tenant_id"]),
    }
    selected_me = client.get("/api/me", headers=selected_headers)
    assert selected_me.status_code == 200
    assert selected_me.json()["role"] == RoleName.USER.value
    assert selected_me.json()["subroles"] == ["unassigned"]
    assert selected_me.json()["has_tenant_membership"] is True
    assert client.get("/api/users", headers=selected_headers).status_code == 403

    admin_headers = {
        **auth(admin_token),
        "X-Tenant-ID": str(admin_data["tenant_id"]),
    }
    members = client.get("/api/users", headers=admin_headers)
    assert members.status_code == 200
    assert any(member["id"] == user_data["id"] for member in members.json())
    assigned = client.put(
        f"/api/users/{user_data['id']}/subroles",
        headers=admin_headers,
        json={"subroles": ["media_buying"]},
    )
    assert assigned.status_code == 200, assigned.text

    provider = FakeReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    submission = client.post(
        "/api/submissions",
        headers=selected_headers,
        json={
            "title": "Multi-tenant work",
            "work_type": "text",
            "content_text": "A member can submit in a tenant where they have membership.",
        },
    )
    assert submission.status_code == 200, submission.text
    review = client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=selected_headers,
    )
    assert review.status_code == 200, review.text

    outsider_token, _ = register_and_login(client)
    assert client.get(
        "/api/submissions",
        headers={**auth(outsider_token), "X-Tenant-ID": str(admin_data["tenant_id"])},
    ).status_code == 403


def test_legacy_submission_without_owner_membership_stays_unmodified_and_cannot_be_reviewed(client, monkeypatch):
    meka_token, meka_data = register_and_login(client)
    tenant_owner_token, tenant_owner = register_and_login(client)
    with SessionLocal() as db:
        db.query(Membership).filter_by(user_id=meka_data["id"]).one().role = RoleName.MEKANIC.value
        legacy = Submission(
            tenant_id=tenant_owner["tenant_id"],
            user_id=meka_data["id"],
            title="Legacy tenant mismatch",
            work_type="text",
            status="draft",
            content_text="Legacy content",
            metadata_json={"source": "test"},
        )
        db.add(legacy)
        db.commit()
        db.refresh(legacy)
        submission_id = legacy.id

    tenant_headers = {
        **auth(meka_token),
        "X-Tenant-ID": str(tenant_owner["tenant_id"]),
    }
    workflow = client.get(f"/api/submissions/{submission_id}/workflow", headers=tenant_headers)
    assert workflow.status_code == 200
    assert "not a member of this tenant" in workflow.json()["review_unavailable_reason"]

    provider = FakeReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    review = client.post(f"/api/submissions/{submission_id}/review", headers=tenant_headers)
    assert review.status_code == 409
    assert "not a member of this tenant" in review.json()["detail"]
    with SessionLocal() as db:
        unchanged = db.query(Submission).filter_by(id=submission_id).one()
        assert unchanged.tenant_id == tenant_owner["tenant_id"]
        assert unchanged.user_id == meka_data["id"]
        assert unchanged.status == "draft"
        assert db.query(EvaluationEvent).filter_by(submission_id=submission_id).count() == 0


def test_mekanic_review_handles_legacy_submission_without_owner_membership(client, monkeypatch):
    meka_token, meka_data = register_and_login(client)
    owner_token, owner_data = register_and_login(client)
    meka_home_headers = auth(meka_token)
    tenant_headers = {
        **meka_home_headers,
        "X-Tenant-ID": str(owner_data["tenant_id"]),
    }
    with SessionLocal() as db:
        meka_membership = db.query(Membership).filter_by(user_id=meka_data["id"]).one()
        meka_membership.role = RoleName.MEKANIC.value
        meka_membership.subroles = ["creative_strategy"]
        db.commit()

    tenant_reference = client.post(
        "/api/references",
        headers=tenant_headers,
        json={
            "slug": "tenant-cotton-guide",
            "title": "Tenant cotton guide",
            "markdown_content": "Cotton T Shirt campaign content with a clear message. Brand voice guidance for this tenant.",
            "subrole": "media_buying",
            "category": "brand_guidelines",
            "brand": "Tenant Cotton",
            "task_type": "social_caption",
            "approval_status": "approved",
        },
    )
    assert tenant_reference.status_code == 200, tenant_reference.text
    home_reference = client.post(
        "/api/references",
        headers=meka_home_headers,
        json={
            "slug": "home-cotton-guide",
            "title": "Mekanic home tenant guide",
            "markdown_content": "Cotton T Shirt campaign content with a clear message. Brand voice guidance for the Mekanic home tenant.",
            "subrole": "media_buying",
            "category": "brand_guidelines",
            "brand": "Tenant Cotton",
            "task_type": "social_caption",
            "approval_status": "approved",
        },
    )
    assert home_reference.status_code == 200, home_reference.text

    created = client.post(
        "/api/submissions",
        headers=auth(owner_token),
        json={
            "title": "Legacy cotton submission",
            "work_type": "text",
            "content_text": "Cotton T Shirt campaign content with a clear message.",
        },
    )
    assert created.status_code == 200, created.text
    submission_id = created.json()["id"]
    revision_text = "A revised cotton shirt campaign draft."
    with SessionLocal() as db:
        submission = db.query(Submission).filter_by(id=submission_id).one()
        submission.metadata_json = {
            "role_context": {"brand": "Tenant Cotton", "task_type": "social_caption"},
        }
        db.add(SubmissionRevision(
            submission_id=submission_id,
            revision_number=1,
            status="draft",
            content_text=revision_text,
        ))
        memory = BehavioralMemory(
            tenant_id=owner_data["tenant_id"],
            user_id=owner_data["id"],
            subrole="media_buying",
            evaluation_count=2,
            patterns_json=[{
                "criterion_key": "clarity",
                "count": 2,
                "text": "Clarity needed work in prior reviews.",
            }],
            issue_counts_json={"clarity": 2},
        )
        db.add(memory)
        db.delete(db.query(Membership).filter_by(
            user_id=owner_data["id"],
            tenant_id=owner_data["tenant_id"],
        ).one())
        db.commit()
        db.refresh(submission)
        original_submission = {
            "tenant_id": submission.tenant_id,
            "user_id": submission.user_id,
            "title": submission.title,
            "content_text": submission.content_text,
            "metadata_json": submission.metadata_json,
            "status": submission.status,
            "created_at": submission.created_at,
            "updated_at": submission.updated_at,
        }
        original_revision = db.query(SubmissionRevision).filter_by(
            submission_id=submission_id,
        ).one()
        original_revision_state = (
            original_revision.id,
            original_revision.status,
            original_revision.content_text,
            original_revision.created_at,
        )
        original_memory_state = (
            memory.evaluation_count,
            memory.patterns_json,
            memory.issue_counts_json,
            memory.updated_at,
        )
        original_submission_count = db.query(Submission).filter_by(
            tenant_id=owner_data["tenant_id"],
        ).count()
        original_audit_state = {
            entry.id: (
                entry.tenant_id,
                entry.actor_user_id,
                entry.action,
                entry.resource_id,
                entry.outcome,
                entry.created_at,
            )
            for entry in db.query(AuditLog).filter_by(tenant_id=owner_data["tenant_id"]).all()
        }

    provider = FakeReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    normal_review = client.post(
        f"/api/submissions/{submission_id}/review",
        headers=tenant_headers,
    )
    assert normal_review.status_code == 409
    assert "not a member of this tenant" in normal_review.json()["detail"]

    meka_review = client.post(
        f"/api/submissions/{submission_id}/mekanic-review",
        headers=tenant_headers,
        json={"subrole": "media_buying"},
    )
    assert meka_review.status_code == 200, meka_review.text
    assert [item["subrole"] for item in meka_review.json()] == ["media_buying"]
    assert tenant_reference.json()["id"] in {
        item["id"] for item in provider.review_calls[0]["references"]
    }
    assert home_reference.json()["id"] not in {
        item["id"] for item in provider.review_calls[0]["references"]
    }

    with SessionLocal() as db:
        submission = db.query(Submission).filter_by(id=submission_id).one()
        revision = db.query(SubmissionRevision).filter_by(submission_id=submission_id).one()
        assert {
            "tenant_id": submission.tenant_id,
            "user_id": submission.user_id,
            "title": submission.title,
            "content_text": submission.content_text,
            "metadata_json": submission.metadata_json,
            "status": submission.status,
            "created_at": submission.created_at,
            "updated_at": submission.updated_at,
        } == original_submission
        assert (
            revision.id,
            revision.status,
            revision.content_text,
            revision.created_at,
        ) == original_revision_state
        assert db.query(Submission).filter_by(
            tenant_id=owner_data["tenant_id"],
        ).count() == original_submission_count
        assert {
            entry.id: (
                entry.tenant_id,
                entry.actor_user_id,
                entry.action,
                entry.resource_id,
                entry.outcome,
                entry.created_at,
            )
            for entry in db.query(AuditLog).filter(
                AuditLog.id.in_(original_audit_state),
            ).all()
        } == original_audit_state
        assert db.query(Membership).filter_by(
            user_id=owner_data["id"],
            tenant_id=owner_data["tenant_id"],
        ).count() == 0
        memory = db.query(BehavioralMemory).filter_by(
            tenant_id=owner_data["tenant_id"],
            user_id=owner_data["id"],
        ).one()
        assert (
            memory.evaluation_count,
            memory.patterns_json,
            memory.issue_counts_json,
            memory.updated_at,
        ) == original_memory_state
        evaluation = db.query(EvaluationEvent).filter_by(submission_id=submission_id).one()
        assert evaluation.tenant_id == owner_data["tenant_id"]
        assert evaluation.user_id == owner_data["id"]
        assert evaluation.subrole == "media_buying"
        audit = db.query(AuditLog).filter_by(
            action="mekanic_ai_review_started",
            resource_id=str(submission_id),
        ).one()
        assert audit.actor_user_id == meka_data["id"]
        assert audit.tenant_id == owner_data["tenant_id"]
        assert audit.created_at is not None
        assert audit.details_json["mekanic_user_id"] == meka_data["id"]
        assert audit.details_json["initiating_role"] == RoleName.MEKANIC.value
        assert audit.details_json["submission_id"] == submission_id
        assert audit.details_json["tenant_id"] == owner_data["tenant_id"]
        assert audit.details_json["subrole"] == "media_buying"
        assert audit.details_json["initiated_at"]
        assert "without requiring the submitter's tenant membership" in audit.details_json["authorization_override_reason"]


def test_only_mekanic_can_use_privileged_submission_review(client, monkeypatch):
    meka_token, meka_data = register_and_login(client)
    owner_token, owner_data = register_and_login(client)
    user_token, user_data = register_and_login(client)
    admin_token, admin_data = register_and_login(client)
    outsider_token, _ = register_and_login(client)
    with SessionLocal() as db:
        db.query(Membership).filter_by(user_id=meka_data["id"]).one().role = RoleName.MEKANIC.value
        db.add(Membership(
            user_id=user_data["id"],
            tenant_id=owner_data["tenant_id"],
            role=RoleName.USER.value,
            subroles=["media_buying"],
        ))
        db.add(Membership(
            user_id=admin_data["id"],
            tenant_id=owner_data["tenant_id"],
            role=RoleName.ADMIN.value,
            subroles=["unassigned"],
        ))
        db.commit()
    submission = client.post(
        "/api/submissions",
        headers=auth(owner_token),
        json={
            "title": "Restricted Mekanic action",
            "work_type": "text",
            "content_text": "An existing submission.",
        },
    )
    assert submission.status_code == 200, submission.text
    submission_id = submission.json()["id"]

    for token in (owner_token, user_token, admin_token, outsider_token):
        response = client.post(
            f"/api/submissions/{submission_id}/mekanic-review",
            headers={**auth(token), "X-Tenant-ID": str(owner_data["tenant_id"])},
            json={"subrole": "media_buying"},
        )
        assert response.status_code == 403, response.text

    with SessionLocal() as db:
        assert db.query(EvaluationEvent).filter_by(submission_id=submission_id).count() == 0
        assert db.query(AuditLog).filter_by(
            action="mekanic_ai_review_started",
            resource_id=str(submission_id),
        ).count() == 0


def test_mekanic_can_review_selected_tenant_work_and_files(client, monkeypatch):
    owner_token, owner_data = register_and_login(client)
    meka_token, meka_data = register_and_login(client)
    with SessionLocal() as db:
        db.query(Membership).filter_by(user_id=meka_data["id"]).one().role = RoleName.MEKANIC.value
        db.commit()

    contents = b"# Work uploaded by another tenant\n"
    uploaded = client.post(
        "/api/files/upload",
        headers=auth(owner_token),
        files={"file": ("work.md", contents, "text/markdown")},
    )
    assert uploaded.status_code == 200, uploaded.text
    submission = client.post(
        "/api/submissions",
        headers=auth(owner_token),
        json={
            "title": "Another tenant's work",
            "work_type": "text",
            "content_text": contents.decode(),
            "file_id": uploaded.json()["id"],
        },
    )
    assert submission.status_code == 200, submission.text

    selected_tenant_headers = {
        **auth(meka_token),
        "X-Tenant-ID": str(owner_data["tenant_id"]),
    }
    submissions = client.get("/api/submissions", headers=selected_tenant_headers)
    assert submissions.status_code == 200
    assert [item["id"] for item in submissions.json()] == [submission.json()["id"]]
    workflow = client.get(
        f"/api/submissions/{submission.json()['id']}/workflow",
        headers=selected_tenant_headers,
    )
    assert workflow.status_code == 200
    rubric = client.get("/api/rubric", headers=selected_tenant_headers)
    assert rubric.status_code == 200
    reference = client.post(
        "/api/references",
        headers=selected_tenant_headers,
        json={
            "slug": "tenant-guide",
            "title": "Tenant guide",
            "markdown_content": "Work uploaded by another tenant. Mekanic can revise another tenant's work.",
            "subrole": "media_buying",
            "approval_status": "approved",
        },
    )
    assert reference.status_code == 200, reference.text
    assert [item["id"] for item in client.get(
        "/api/references",
        headers=selected_tenant_headers,
    ).json()] == [reference.json()["id"]]
    file_response = client.get(
        f"/api/files/{uploaded.json()['id']}",
        headers=selected_tenant_headers,
    )
    assert file_response.status_code == 200
    assert bytes.fromhex(file_response.json()["data"]) == contents

    meka_upload = client.post(
        "/api/files/upload",
        headers=selected_tenant_headers,
        files={"file": ("mekanic-work.md", b"# Mekanic work\n", "text/markdown")},
    )
    assert meka_upload.status_code == 200, meka_upload.text
    meka_submission = client.post(
        "/api/submissions",
        headers=selected_tenant_headers,
        json={
            "title": "Mekanic-created work",
            "work_type": "text",
            "content_text": "Mekanic-created work.",
            "file_id": meka_upload.json()["id"],
        },
    )
    assert meka_submission.status_code == 403
    assert "member of the selected tenant" in meka_submission.json()["detail"]
    with SessionLocal() as db:
        db.add(Membership(
            user_id=meka_data["id"],
            tenant_id=owner_data["tenant_id"],
            role=RoleName.MEKANIC.value,
            subroles=["media_buying"],
        ))
        db.commit()
    meka_submission = client.post(
        "/api/submissions",
        headers=selected_tenant_headers,
        json={
            "title": "Mekanic-created work",
            "work_type": "text",
            "content_text": "Mekanic-created work.",
            "file_id": meka_upload.json()["id"],
        },
    )
    assert meka_submission.status_code == 200, meka_submission.text
    assert meka_submission.json()["tenant_id"] == owner_data["tenant_id"]

    denied_scope = client.get(
        "/api/submissions",
        headers={**auth(owner_token), "X-Tenant-ID": str(meka_data["tenant_id"])},
    )
    assert denied_scope.status_code == 403
    assert client.post(
        "/api/submissions",
        headers={**auth(owner_token), "X-Tenant-ID": str(meka_data["tenant_id"])},
        json={"title": "Unauthorized tenant work", "work_type": "text", "content_text": "private"},
    ).status_code == 403
    assert client.post(
        "/api/files/upload",
        headers={**auth(owner_token), "X-Tenant-ID": str(meka_data["tenant_id"])},
        files={"file": ("unauthorized.md", b"private", "text/markdown")},
    ).status_code == 403
    revision = client.post(
        f"/api/submissions/{submission.json()['id']}/revisions",
        headers=selected_tenant_headers,
        json={"content_text": "Mekanic can revise another tenant's work."},
    )
    assert revision.status_code == 200, revision.text

    provider = FakeReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    reviewed = client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=selected_tenant_headers,
    )
    assert reviewed.status_code == 200, reviewed.text
    reviewed_revision = client.post(
        f"/api/submissions/{submission.json()['id']}/revisions/{revision.json()['id']}/review",
        headers=selected_tenant_headers,
    )
    assert reviewed_revision.status_code == 200, reviewed_revision.text
    finalized = client.post(
        f"/api/submissions/{submission.json()['id']}/finalize",
        headers=selected_tenant_headers,
        json={"revision_id": revision.json()["id"]},
    )
    assert finalized.status_code == 200, finalized.text
    assert finalized.json()["status"] == "final"
    assert [item["id"] for item in provider.references] == [reference.json()["id"]]
    with SessionLocal() as db:
        events = db.query(EvaluationEvent).filter_by(submission_id=submission.json()["id"]).all()
        assert len(events) == 2
        assert all(event.tenant_id == owner_data["tenant_id"] for event in events)
        assert all(event.user_id == owner_data["id"] for event in events)
        audits = db.query(AuditLog).filter(
            AuditLog.actor_user_id == meka_data["id"],
            AuditLog.tenant_id == owner_data["tenant_id"],
            AuditLog.action.in_(["evaluation_completed", "revision_created", "submission_finalized"]),
            AuditLog.outcome == "success",
        ).all()
        assert len(audits) == 4
        assert all(audit.actor_role == RoleName.MEKANIC.value for audit in audits)


def test_custom_professional_roles_are_tenant_scoped_and_drive_generic_review(client, monkeypatch):
        manager_one_token, manager_one = register_and_login(client)
        worker_token, worker = register_and_login(client)
        manager_two_token, manager_two = register_and_login(client)
        tenant_one_headers = {
            **auth(manager_one_token),
            "X-Tenant-ID": str(manager_one["tenant_id"]),
        }
        tenant_two_headers = {
            **auth(manager_two_token),
            "X-Tenant-ID": str(worker["tenant_id"]),
        }

        with SessionLocal() as db:
            db.query(Membership).filter_by(
                user_id=manager_one["id"],
                tenant_id=manager_one["tenant_id"],
            ).one().role = RoleName.ADMIN.value
            db.add(Membership(
                user_id=worker["id"],
                tenant_id=manager_one["tenant_id"],
                role=RoleName.USER.value,
                subroles=["unassigned"],
            ))
            db.add(Membership(
                user_id=manager_two["id"],
                tenant_id=worker["tenant_id"],
                role=RoleName.ADMIN.value,
                subroles=["unassigned"],
            ))
            db.commit()

        role_one_response = client.post(
            "/api/professional-roles",
            headers=tenant_one_headers,
            json={
                "name": "Quality Inspector",
                "description": "Inspects manufacturing work.",
                "responsibilities": "Check measurements against approved manufacturing tolerances.",
            },
        )
        role_two_response = client.post(
            "/api/professional-roles",
            headers=tenant_two_headers,
            json={
                "name": "Quality Inspector",
                "description": "Inspects a different tenant's work.",
                "responsibilities": "Check surface finish against the other company's standard.",
            },
        )
        assert role_one_response.status_code == 201, role_one_response.text
        assert role_two_response.status_code == 201, role_two_response.text
        role_one = role_one_response.json()
        role_two = role_two_response.json()
        assert role_one["id"] != role_two["id"]
        forbidden_role_create = client.post(
            "/api/professional-roles",
            headers={**auth(worker_token), "X-Tenant-ID": str(manager_one["tenant_id"])},
            json={"name": "Unauthorized role"},
        )
        assert forbidden_role_create.status_code == 403

        cross_tenant_update = client.put(
            f"/api/professional-roles/{role_two['id']}",
            headers=tenant_one_headers,
            json={"responsibilities": "should not cross tenants"},
        )
        assert cross_tenant_update.status_code == 404

        for role, manager_headers in ((role_one, tenant_one_headers), (role_two, tenant_two_headers)):
            tenant_id = int(manager_headers["X-Tenant-ID"])
            assignment = client.put(
                f"/api/users/{worker['id']}/subroles",
                headers=manager_headers,
                json={"subroles": [role["id"]]},
            )
            assert assignment.status_code == 200, assignment.text
            assert assignment.json()["subroles"] == [role["id"]]

            reference = client.post(
                "/api/references",
                headers=manager_headers,
                json={
                    "slug": f"quality-standard-{tenant_id}",
                    "title": f"Tenant {tenant_id} quality standard",
                    "markdown_content": f"Approved quality standards for tenant {tenant_id}: the accepted measurement is 12 millimeters.",
                    "subrole": role["id"],
                    "category": "quality_standards",
                    "approval_status": "approved",
                },
            )
            assert reference.status_code == 200, reference.text
            rubric = client.post(
                "/api/rubric/versions",
                headers=manager_headers,
                json={
                    "version": f"quality-v1-{tenant_id}",
                    "work_type": "text",
                    "subrole": role["id"],
                    "criteria": [{
                        "key": "measurement_check",
                        "name": "Measurement check",
                        "guidance": "Compare the measured value against the approved quality standard.",
                    }],
                },
            )
            assert rubric.status_code == 200, rubric.text

        provider = FakeReviewProvider()
        monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
        submission_ids = {}
        for tenant_id, role, tenant_headers, expected_reference_title in (
            (manager_one["tenant_id"], role_one, {**auth(worker_token), "X-Tenant-ID": str(manager_one["tenant_id"])}, f"Tenant {manager_one['tenant_id']} quality standard"),
            (worker["tenant_id"], role_two, {**auth(worker_token), "X-Tenant-ID": str(worker["tenant_id"])}, f"Tenant {worker['tenant_id']} quality standard"),
        ):
            submission = client.post(
                "/api/submissions",
                headers=tenant_headers,
                json={
                    "title": f"Quality check {tenant_id}",
                    "work_type": "text",
                    "content_text": f"Quality measurement is 12 millimeters for tenant {tenant_id}.",
                },
            )
            assert submission.status_code == 200, submission.text
            submission_ids[tenant_id] = submission.json()["id"]
            review = client.post(
                f"/api/submissions/{submission.json()['id']}/review",
                headers=tenant_headers,
            )
            assert review.status_code == 200, review.text
            workflow = client.get(
                f"/api/submissions/{submission.json()['id']}/workflow",
                headers=tenant_headers,
            )
            assert workflow.status_code == 200, workflow.text
            evaluation = workflow.json()["evaluations"][0]
            assert evaluation["subrole"] == role["id"]
            assert evaluation["professional_role_name"] == "Quality Inspector"
            assert evaluation["professional_role_responsibilities"] == role["responsibilities"]
            context = next(
                item["professional_role_context"]
                for item in provider.review_calls[-1]["history_patterns"]
                if "professional_role_context" in item
            )
            assert context["name"] == "Quality Inspector"
            assert context["responsibilities"] == role["responsibilities"]
            assert provider.references
            assert all(item["title"] == expected_reference_title for item in provider.references)

        archived = client.delete(
            f"/api/professional-roles/{role_one['id']}",
            headers=tenant_one_headers,
        )
        assert archived.status_code == 204
        historical_workflow = client.get(
            f"/api/submissions/{submission_ids[manager_one['tenant_id']]}/workflow",
            headers={**auth(worker_token), "X-Tenant-ID": str(manager_one["tenant_id"])},
        )
        assert historical_workflow.status_code == 200
        assert historical_workflow.json()["evaluations"][0]["professional_role_name"] == "Quality Inspector"
        assert historical_workflow.json()["evaluations"][0]["professional_role_responsibilities"] == role_one["responsibilities"]


def test_global_role_templates_are_mekanic_managed_and_tenant_overlays_are_independent(client):
    meka_token, meka = register_and_login(client)
    manager_one_token, manager_one = register_and_login(client)
    manager_two_token, manager_two = register_and_login(client)
    with SessionLocal() as db:
        db.query(Membership).filter_by(
            user_id=meka["id"],
            tenant_id=meka["tenant_id"],
        ).one().role = RoleName.MEKANIC.value
        db.query(Membership).filter_by(
            user_id=manager_one["id"],
            tenant_id=manager_one["tenant_id"],
        ).one().role = RoleName.ADMIN.value
        db.query(Membership).filter_by(
            user_id=manager_two["id"],
            tenant_id=manager_two["tenant_id"],
        ).one().role = RoleName.ADMIN.value
        db.commit()

    meka_headers_one = {**auth(meka_token), "X-Tenant-ID": str(manager_one["tenant_id"])}
    meka_headers_two = {**auth(meka_token), "X-Tenant-ID": str(manager_two["tenant_id"])}
    admin_headers_one = auth(manager_one_token)
    admin_headers_two = auth(manager_two_token)
    forbidden_template = client.post(
        "/api/professional-role-templates",
        headers=admin_headers_one,
        json={"name": "Process Auditor"},
    )
    assert forbidden_template.status_code == 403
    template = client.post(
        "/api/professional-role-templates",
        headers=auth(meka_token),
        json={
            "name": "Process Auditor",
            "responsibilities": "Use the shared audit template.",
        },
    )
    assert template.status_code == 201, template.text
    template_id = template.json()["id"]

    overlay = client.put(
        f"/api/professional-roles/{template_id}",
        headers=admin_headers_one,
        json={"responsibilities": "Tenant one checks its own safety procedures."},
    )
    assert overlay.status_code == 200, overlay.text
    forbidden_global_edit = client.put(
        f"/api/professional-role-templates/{template_id}",
        headers=admin_headers_one,
        json={"responsibilities": "admin must not mutate global templates"},
    )
    assert forbidden_global_edit.status_code == 403
    updated_template = client.put(
        f"/api/professional-role-templates/{template_id}",
        headers=auth(meka_token),
        json={"responsibilities": "Updated shared template."},
    )
    assert updated_template.status_code == 200, updated_template.text

    tenant_one_role = client.get("/api/professional-roles", headers=meka_headers_one)
    tenant_two_role = client.get("/api/professional-roles", headers=meka_headers_two)
    role_one = next(item for item in tenant_one_role.json() if item["id"] == template_id)
    role_two = next(item for item in tenant_two_role.json() if item["id"] == template_id)
    assert role_one["responsibilities"] == "Tenant one checks its own safety procedures."
    assert role_two["responsibilities"] == "Use the shared audit template."

    disabled = client.delete(
        f"/api/professional-roles/{template_id}",
        headers=admin_headers_two,
    )
    assert disabled.status_code == 204
    tenant_two_role = client.get("/api/professional-roles", headers=meka_headers_two)
    role_two = next(item for item in tenant_two_role.json() if item["id"] == template_id)
    assert role_two["is_enabled"] is False
    tenant_one_role = client.get("/api/professional-roles", headers=meka_headers_one)
    role_one = next(item for item in tenant_one_role.json() if item["id"] == template_id)
    assert role_one["is_enabled"] is True
    assert role_one["responsibilities"] == "Tenant one checks its own safety procedures."


def test_professional_responsibility_versions_references_and_assignment_authorization(client):
    manager_token, manager = register_and_login(client)
    worker_token, worker = register_and_login(client)
    unassigned_token, unassigned = register_and_login(client)
    with SessionLocal() as db:
        db.query(Membership).filter_by(
            user_id=manager["id"],
            tenant_id=manager["tenant_id"],
        ).one().role = RoleName.ADMIN.value
        db.add(Membership(
            user_id=worker["id"],
            tenant_id=manager["tenant_id"],
            role=RoleName.USER.value,
            subroles=["unassigned"],
        ))
        db.add(Membership(
            user_id=unassigned["id"],
            tenant_id=manager["tenant_id"],
            role=RoleName.USER.value,
            subroles=["unassigned"],
        ))
        db.commit()
    manager_headers = auth(manager_token)
    worker_headers = {**auth(worker_token), "X-Tenant-ID": str(manager["tenant_id"])}
    unassigned_headers = {**auth(unassigned_token), "X-Tenant-ID": str(manager["tenant_id"])}

    created_role = client.post(
        "/api/professional-roles",
        headers=manager_headers,
        json={"name": "Quality Inspector", "description": "Checks product quality."},
    )
    assert created_role.status_code == 201, created_role.text
    role_id = created_role.json()["id"]
    assigned = client.put(
        f"/api/users/{worker['id']}/subroles",
        headers=manager_headers,
        json={"subroles": [role_id]},
    )
    assert assigned.status_code == 200, assigned.text

    reference = client.post(
        "/api/references",
        headers=manager_headers,
        json={
            "slug": "quality-inspection-standard",
            "title": "Quality inspection standard",
            "markdown_content": "Measure the finished component against the approved tolerance.",
            "subrole": role_id,
            "category": "quality_standards",
            "approval_status": "approved",
        },
    )
    assert reference.status_code == 200, reference.text
    created = client.post(
        f"/api/professional-roles/{role_id}/responsibilities",
        headers=manager_headers,
        json={
            "title": "Verify final measurements",
            "description": "Compare the measured component to its current specification.",
            "classification": "inspection",
            "priority": 90,
            "requirement_level": "mandatory",
            "expected_outcomes": ["All measurements are within tolerance."],
            "applicable_conditions": ["A final inspection is required."],
            "supporting_references": [{
                "reference_id": reference.json()["id"],
                "version": reference.json()["version"],
            }],
        },
    )
    assert created.status_code == 201, created.text
    responsibility = created.json()
    assert responsibility["version"] == 1
    assert responsibility["supporting_references"] == [{
        "reference_id": reference.json()["id"],
        "title": "Quality inspection standard",
        "version": reference.json()["version"],
    }]

    visible_to_assigned_user = client.get(
        f"/api/professional-roles/{role_id}/responsibilities",
        headers=worker_headers,
    )
    assert visible_to_assigned_user.status_code == 200, visible_to_assigned_user.text
    assert [item["id"] for item in visible_to_assigned_user.json()] == [responsibility["id"]]
    visible_roles = client.get("/api/professional-roles", headers=unassigned_headers)
    assert visible_roles.status_code == 200
    unassigned_role = next(item for item in visible_roles.json() if item["id"] == role_id)
    assert unassigned_role["responsibilities"] == ""
    denied_unassigned_read = client.get(
        f"/api/professional-roles/{role_id}/responsibilities",
        headers=unassigned_headers,
    )
    assert denied_unassigned_read.status_code == 403
    denied_user_history = client.get(
        f"/api/professional-roles/{role_id}/responsibilities/{responsibility['id']}/versions",
        headers=worker_headers,
    )
    assert denied_user_history.status_code == 403

    edited = client.put(
        f"/api/professional-roles/{role_id}/responsibilities/{responsibility['id']}",
        headers=manager_headers,
        json={
            "title": "Verify and record final measurements",
            "description": "Compare and record each measured component.",
            "classification": "inspection",
            "priority": 95,
            "requirement_level": "mandatory",
            "expected_outcomes": ["All measurements are within tolerance.", "Results are recorded."],
            "applicable_conditions": ["A final inspection is required."],
            "supporting_references": [{
                "reference_id": reference.json()["id"],
                "version": reference.json()["version"],
            }],
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["version"] == 2
    archived = client.delete(
        f"/api/professional-roles/{role_id}/responsibilities/{responsibility['id']}",
        headers=manager_headers,
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["is_active"] is False
    assert archived.json()["version"] == 3
    active_only = client.get(
        f"/api/professional-roles/{role_id}/responsibilities",
        headers=manager_headers,
    )
    assert active_only.status_code == 200
    assert active_only.json() == []
    archived_list = client.get(
        f"/api/professional-roles/{role_id}/responsibilities?include_archived=true",
        headers=manager_headers,
    )
    assert archived_list.status_code == 200
    assert archived_list.json()[0]["is_active"] is False
    history = client.get(
        f"/api/professional-roles/{role_id}/responsibilities/{responsibility['id']}/versions",
        headers=manager_headers,
    )
    assert history.status_code == 200, history.text
    assert [item["version"] for item in history.json()] == [3, 2, 1]
    assert history.json()[0]["is_active"] is False
    assert history.json()[2]["supporting_references"][0]["title"] == "Quality inspection standard"


def test_global_responsibility_templates_are_copied_independently_for_tenants(client):
    meka_token, meka = register_and_login(client)
    manager_one_token, manager_one = register_and_login(client)
    manager_two_token, manager_two = register_and_login(client)
    with SessionLocal() as db:
        db.query(Membership).filter_by(
            user_id=meka["id"],
            tenant_id=meka["tenant_id"],
        ).one().role = RoleName.MEKANIC.value
        db.query(Membership).filter_by(
            user_id=manager_one["id"],
            tenant_id=manager_one["tenant_id"],
        ).one().role = RoleName.ADMIN.value
        db.query(Membership).filter_by(
            user_id=manager_two["id"],
            tenant_id=manager_two["tenant_id"],
        ).one().role = RoleName.ADMIN.value
        db.commit()

    global_role = client.post(
        "/api/professional-role-templates",
        headers=auth(meka_token),
        json={"name": "Independent Template Auditor"},
    )
    assert global_role.status_code == 201, global_role.text
    role_id = global_role.json()["id"]
    template = client.post(
        f"/api/professional-role-templates/{role_id}/responsibilities",
        headers=auth(meka_token),
        json={
            "title": "Check the process record",
            "description": "Verify that the current process record is complete.",
            "classification": "documentation",
            "priority": 70,
            "requirement_level": "advisory",
            "expected_outcomes": ["Required fields are present."],
        },
    )
    assert template.status_code == 201, template.text
    template_item = template.json()

    tenant_one_headers = {**auth(manager_one_token), "X-Tenant-ID": str(manager_one["tenant_id"])}
    tenant_two_headers = {**auth(manager_two_token), "X-Tenant-ID": str(manager_two["tenant_id"])}
    tenant_one = client.get(
        f"/api/professional-roles/{role_id}/responsibilities",
        headers=tenant_one_headers,
    )
    tenant_two = client.get(
        f"/api/professional-roles/{role_id}/responsibilities",
        headers=tenant_two_headers,
    )
    assert tenant_one.status_code == tenant_two.status_code == 200
    tenant_one_item = tenant_one.json()[0]
    tenant_two_item = tenant_two.json()[0]
    assert tenant_one_item["source_template_responsibility_id"] == template_item["id"]
    assert tenant_two_item["source_template_responsibility_id"] == template_item["id"]
    assert tenant_one_item["id"] != template_item["id"]
    assert tenant_two_item["id"] != template_item["id"]

    template_update = client.put(
        f"/api/professional-role-templates/{role_id}/responsibilities/{template_item['id']}",
        headers=auth(meka_token),
        json={
            "title": "Review the process record",
            "description": "Verify completeness and traceability in the current record.",
            "classification": "documentation",
            "priority": 80,
            "requirement_level": "mandatory",
        },
    )
    assert template_update.status_code == 200, template_update.text
    tenant_one_after_template_update = client.get(
        f"/api/professional-roles/{role_id}/responsibilities",
        headers=tenant_one_headers,
    )
    assert tenant_one_after_template_update.json()[0]["title"] == "Check the process record"
    assert tenant_one_after_template_update.json()[0]["version"] == 1
    tenant_override = client.put(
        f"/api/professional-roles/{role_id}/responsibilities/{tenant_one_item['id']}",
        headers=tenant_one_headers,
        json={
            "title": "Check tenant process records",
            "description": "Use the tenant's own records and procedures.",
            "classification": "tenant_documentation",
            "priority": 85,
            "requirement_level": "mandatory",
        },
    )
    assert tenant_override.status_code == 200, tenant_override.text
    assert tenant_override.json()["version"] == 2
    global_template_after_tenant_update = client.get(
        f"/api/professional-role-templates/{role_id}/responsibilities",
        headers=auth(meka_token),
    )
    assert global_template_after_tenant_update.json()[0]["title"] == "Review the process record"
    assert global_template_after_tenant_update.json()[0]["version"] == 2

    denied_global_mutation = client.put(
        f"/api/professional-role-templates/{role_id}/responsibilities/{template_item['id']}",
        headers=tenant_one_headers,
        json={
            "title": "Unauthorized edit",
            "classification": "documentation",
        },
    )
    assert denied_global_mutation.status_code == 403


def test_file_upload_preserves_bytes_and_rejects_integrity_tampering(client):
    token, _ = register_and_login(client)
    contents = b"# Integrity verified\n"
    uploaded = client.post(
        "/api/files/upload",
        headers=auth(token),
        files={"file": ("sample.md", contents, "text/markdown")},
    )
    assert uploaded.status_code == 200, uploaded.text
    metadata = uploaded.json()
    assert metadata["checksum"] == hashlib.sha256(contents).hexdigest()
    assert metadata["size_bytes"] == len(contents)

    submission = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "File-backed work", "work_type": "text", "content_text": contents.decode(), "file_id": metadata["id"]},
    )
    assert submission.status_code == 200
    assert submission.json()["file_id"] == metadata["id"]

    fetched = client.get(f"/api/files/{metadata['id']}", headers=auth(token))
    assert fetched.status_code == 200
    assert bytes.fromhex(fetched.json()["data"]) == contents
    with SessionLocal() as db:
        successful_reads = db.query(AuditLog).filter_by(
            action="file_read", resource_id=str(metadata["id"]), outcome="success"
        ).count()
        assert successful_reads == 1

    with SessionLocal() as db:
        file_record = db.query(UploadedFile).filter_by(id=metadata["id"]).one()
        stored_path = storage_service.base_path / Path(file_record.object_key)
    stored_path.write_bytes(b"tampered")
    tampered = client.get(f"/api/files/{metadata['id']}", headers=auth(token))
    assert tampered.status_code == 409
    assert "integrity" in tampered.json()["detail"].lower()
    with SessionLocal() as db:
        integrity_failures = db.query(AuditLog).filter_by(
            action="file_read", resource_id=str(metadata["id"]), outcome="failure"
        ).count()
        assert integrity_failures == 1


def test_upload_accepts_only_valid_supported_file_formats(client, monkeypatch):
    token, user_data = register_and_login(client)
    valid_files = [
        ("notes.md", b"# Valid Markdown\n", "text/markdown"),
        ("photo.jpg", image_bytes("JPEG"), "image/jpeg"),
        ("photo.jpeg", image_bytes("JPEG"), "image/jpeg"),
        ("photo.png", image_bytes("PNG"), "image/png"),
    ]
    for filename, contents, content_type in valid_files:
        uploaded = client.post(
            "/api/files/upload",
            headers=auth(token),
            files={"file": (filename, contents, content_type)},
        )
        assert uploaded.status_code == 200, uploaded.text
        assert uploaded.json()["checksum"] == hashlib.sha256(contents).hexdigest()
        downloaded = client.get(f"/api/files/{uploaded.json()['id']}", headers=auth(token))
        assert bytes.fromhex(downloaded.json()["data"]) == contents

    invalid_files = [
        ("notes.txt", b"legacy text", "text/plain"),
        ("animation.gif", b"GIF89a", "image/gif"),
        ("image.webp", b"RIFF", "image/webp"),
        ("notes.pdf", b"%PDF-1.7", "application/pdf"),
        ("spoof.png", b"# not an image\n", "image/png"),
        ("spoof.jpg", image_bytes("PNG"), "image/jpeg"),
        ("corrupt.png", b"\x89PNG\r\n\x1a\ncorrupt", "image/png"),
        ("corrupt.jpg", b"\xff\xd8\xffcorrupt", "image/jpeg"),
        ("spoof.mp4", b"not a video file", "video/mp4"),
        ("clip.mov", b"\x00\x00\x00\x18ftypqt  ", "video/quicktime"),
        ("spoof.webm", b"not a video file", "video/webm"),
        ("binary.md", b"\xff\xfe\x00", "text/markdown"),
        ("nul.md", b"# text\x00binary", "text/markdown"),
        ("wrong-mime.md", b"# markdown\n", "image/png"),
    ]
    for filename, contents, content_type in invalid_files:
        rejected = client.post(
            "/api/files/upload",
            headers=auth(token),
            files={"file": (filename, contents, content_type)},
        )
        assert rejected.status_code == 400, (filename, rejected.text)

    monkeypatch.setattr("app.main.settings.MAX_FILE_SIZE", 8)
    too_large = client.post(
        "/api/files/upload",
        headers=auth(token),
        files={"file": ("large.md", b"# too large\n", "text/markdown")},
    )
    assert too_large.status_code == 413
    with SessionLocal() as db:
        assert db.query(UploadedFile).filter_by(user_id=user_data["id"]).count() == len(valid_files)


@mock_aws
def test_s3_compatible_upload_download_tenant_isolation_and_api_auditing(client, monkeypatch):
    s3_client = boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id="test-access-key",
        aws_secret_access_key="test-secret-key",
        config=Config(s3={"addressing_style": "path"}),
    )
    bucket = f"kalai-{uuid.uuid4().hex[:12]}"
    s3_client.create_bucket(Bucket=bucket)
    s3_storage = S3CompatibleStorageService(client=s3_client, bucket=bucket)
    monkeypatch.setattr("app.main.storage_service", s3_storage)

    token_a, _ = register_and_login(client)
    token_b, _ = register_and_login(client)
    content = b"# S3-compatible object bytes\n"
    uploaded = client.post(
        "/api/files/upload",
        headers=auth(token_a),
        files={"file": ("sample.md", content, "text/markdown")},
    )
    assert uploaded.status_code == 200, uploaded.text
    file_record = uploaded.json()
    assert file_record["storage_backend"] == "s3"
    assert file_record["checksum"] == hashlib.sha256(content).hexdigest()
    assert client.get(f"/api/files/{file_record['id']}", headers=auth(token_b)).status_code == 404

    downloaded = client.get(f"/api/files/{file_record['id']}", headers=auth(token_a))
    assert downloaded.status_code == 200, downloaded.text
    assert bytes.fromhex(downloaded.json()["data"]) == content

    with SessionLocal() as db:
        stored_object_key = db.query(UploadedFile).filter_by(id=file_record["id"]).one().object_key
    s3_client.put_object(Bucket=bucket, Key=stored_object_key, Body=b"changed")
    corrupted = client.get(f"/api/files/{file_record['id']}", headers=auth(token_a))
    assert corrupted.status_code == 409
    assert "integrity" in corrupted.json()["detail"].lower()

    s3_storage.delete_object(
        uploaded.json()["tenant_id"],
        uploaded.json()["user_id"],
        stored_object_key,
    )
    missing = client.get(f"/api/files/{file_record['id']}", headers=auth(token_a))
    assert missing.status_code == 404


@mock_aws
def test_s3_storage_failures_are_explicit_and_never_report_success(client, monkeypatch):
    class FailingStorage:
        def save_bytes(self, tenant_id, user_id, file_name, content, content_type):
            raise StorageError("hidden provider details")

        def read_bytes(self, tenant_id, user_id, object_key):
            raise StorageError("hidden provider details")

        def delete_object(self, tenant_id, user_id, object_key):
            raise StorageError("hidden provider details")

        def verify_checksum(self, content, expected_checksum):
            return True

    token, _ = register_and_login(client)
    missing_bucket_storage = S3CompatibleStorageService(
        client=boto3.client(
            "s3",
            region_name="us-east-1",
            aws_access_key_id="test-access-key",
            aws_secret_access_key="test-secret-key",
        ),
        bucket=f"missing-{uuid.uuid4().hex[:12]}",
    )
    monkeypatch.setattr("app.main.storage_service", missing_bucket_storage)
    provider_error = client.post(
        "/api/files/upload",
        headers=auth(token),
        files={"file": ("unavailable.md", b"payload", "text/markdown")},
    )
    assert provider_error.status_code == 503
    assert "NoSuchBucket" not in provider_error.text

    monkeypatch.setattr("app.main.storage_service", FailingStorage())
    upload_error = client.post(
        "/api/files/upload",
        headers=auth(token),
        files={"file": ("failed.md", b"secret bytes", "text/markdown")},
    )
    assert upload_error.status_code == 503
    assert "hidden provider details" not in upload_error.text

    monkeypatch.setattr("app.main.storage_service", storage_service)
    local_upload = client.post(
        "/api/files/upload",
        headers=auth(token),
        files={"file": ("read-failure.md", b"payload", "text/markdown")},
    )
    assert local_upload.status_code == 200
    monkeypatch.setattr("app.main.storage_service", FailingStorage())
    read_error = client.get(f"/api/files/{local_upload.json()['id']}", headers=auth(token))
    assert read_error.status_code == 503
    assert "hidden provider details" not in read_error.text
    with SessionLocal() as db:
        failed_read = db.query(AuditLog).filter_by(
            action="file_read",
            resource_id=str(local_upload.json()["id"]),
            outcome="failure",
        ).one()
        assert failed_read.details_json == {"reason": "storage_unavailable"}


@pytest.mark.skipif(
    not os.getenv("KALAI_MINIO_ENDPOINT"),
    reason="Set KALAI_MINIO_ENDPOINT and credentials to run the real MinIO integration check",
)
def test_minio_s3_storage_round_trip():
    endpoint = os.environ["KALAI_MINIO_ENDPOINT"]
    access_key = os.environ["KALAI_MINIO_ACCESS_KEY"]
    secret_key = os.environ["KALAI_MINIO_SECRET_KEY"]
    s3_client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=os.getenv("KALAI_MINIO_REGION", "us-east-1"),
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        config=Config(s3={"addressing_style": "path"}),
    )
    bucket = f"kalai-integration-{uuid.uuid4().hex[:12]}"
    s3_client.create_bucket(Bucket=bucket)
    service = S3CompatibleStorageService(client=s3_client, bucket=bucket)
    content = b"MinIO end-to-end verification"
    object_key = None
    try:
        object_key, checksum, size_bytes = service.save_bytes(101, 202, "minio.txt", content, "text/plain")
        assert service.read_bytes(101, 202, object_key) == content
        assert service.verify_checksum(content, checksum)
        assert size_bytes == len(content)
        with pytest.raises(ValueError):
            service.read_bytes(999, 202, object_key)
    finally:
        if object_key is not None:
            service.delete_object(101, 202, object_key)
        s3_client.delete_bucket(Bucket=bucket)


def test_unauthorized_operations_and_revoked_sessions(client):
    token, _ = register_and_login(client)
    protected_requests = [
        client.get("/api/me"),
        client.get("/api/submissions"),
        client.post("/api/submissions", json={"title": "No auth"}),
        client.post("/api/files/upload", files={"file": ("no-auth.txt", b"x", "text/plain")}),
        client.get("/api/audit-logs"),
        client.post("/api/tenants", json={"name": "No auth", "slug": "no-auth"}),
        client.post("/api/auth/logout"),
    ]
    assert all(response.status_code == 401 for response in protected_requests)

    assert client.post("/api/auth/logout", headers=auth(token)).status_code == 200
    assert client.get("/api/me", headers=auth(token)).status_code == 401
    assert client.get("/api/me", headers=auth("malformed-token")).status_code == 401


def test_inactive_users_cannot_login(client):
    _, user_data = register_and_login(client)
    with SessionLocal() as db:
        user = db.query(User).filter_by(id=user_data["id"]).one()
        user.is_active = False
        db.commit()
        email = user.email

    response = client.post("/api/auth/login", json={"email": email, "password": "StrongPass123!"})
    assert response.status_code == 401


class FakeReviewProvider:
    name = "test-provider"
    model = "test-model"

    def __init__(self, *, invalid_evidence: bool = False):
        self.invalid_evidence = invalid_evidence
        self.clarity_assessment = "needs_work"
        self.history_patterns = []
        self.references = []
        self.review_calls = []
        self.delay_seconds = 0.0
        self.usage_records = []
        self.failure = None

    def review(self, submission_text, criteria, references, history_patterns):
        if self.delay_seconds:
            time.sleep(self.delay_seconds)
        if self.failure is not None:
            raise self.failure
        if getattr(self, "report_usage", False):
            self.usage_records.append({"input_tokens": 123, "output_tokens": 45})
        self.history_patterns = history_patterns
        self.references = references
        self.review_calls.append({
            "criteria": criteria,
            "references": references,
            "history_patterns": history_patterns,
        })
        evidence = "fabricated text" if self.invalid_evidence else submission_text[:24]
        return EvaluationDraft(
            strengths=["The main idea is present."],
            mistakes=["The goal could be clearer."],
            improvements=["State the goal more directly."],
            criteria=[
                {
                    "criterion_key": criterion["key"],
                    "assessment": self.clarity_assessment if criterion["key"] == "clarity" else "met",
                    "feedback": f"Review {criterion['name']} using the quoted text.",
                    "evidence": [evidence],
                }
                for criterion in criteria
            ],
            reference_ids=[reference["id"] for reference in references],
        )


def test_provider_timeout_failure_is_instrumented_without_context_logging(client, monkeypatch):
    from app.ai_provider import ProviderError

    token, _ = register_and_login(client)
    private_text = "Private submission text must never appear in diagnostics."
    submission = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Timeout instrumentation", "work_type": "text", "content_text": private_text},
    )
    assert submission.status_code == 200, submission.text
    provider = FakeReviewProvider()
    provider.delay_seconds = 0.02
    provider.failure = ProviderError("mock provider timeout")
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)

    response = client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=auth(token),
    )

    assert response.status_code == 503
    with SessionLocal() as db:
        failure_log = db.query(AuditLog).filter_by(
            action="evaluation_completed",
            resource_id=str(submission.json()["id"]),
            outcome="failure",
        ).one()
        details = failure_log.details_json
    instrumentation = details["instrumentation"]
    assert instrumentation["termination"] == "provider_failure"
    assert instrumentation["inference_call_count"] == 1
    assert instrumentation["primary_evaluation_calls"] == 1
    assert instrumentation["semantic_verification_calls"] == 0
    assert instrumentation["primary_provider_evaluation_ms"] >= 15
    assert instrumentation["stage_status"]["primary_provider_evaluation"]["status"] == "failed"
    assert instrumentation["stage_status"]["semantic_verification"]["status"] == "skipped"
    assert instrumentation["stage_status"]["end_to_end"]["status"] == "failed"
    assert instrumentation["input_tokens"] is None
    assert instrumentation["usage_unavailable_reason"] == "provider_usage_not_returned"
    assert private_text not in str(details)


class StructuredReviewProvider(FakeReviewProvider):
    def __init__(
        self,
        *,
        states: dict[str, str] | None = None,
        invalid_responsibility: bool = False,
        invalid_reference: bool = False,
        forged_reference: tuple[int, int] | None = None,
    ):
        super().__init__()
        self.states = states or {}
        self.invalid_responsibility = invalid_responsibility
        self.invalid_reference = invalid_reference
        self.forged_reference = forged_reference

    def review(self, submission_text, criteria, references, history_patterns):
        draft = super().review(submission_text, criteria, references, history_patterns)
        role_context = next(
            (
                item["professional_role_context"]
                for item in history_patterns
                if "professional_role_context" in item
            ),
            {},
        )
        supplied = role_context.get("structured_responsibilities", [])
        assessments = []
        for responsibility in supplied:
            title = responsibility["title"]
            state = self.states.get(title, "satisfied")
            if (
                "Only paid-social campaigns" in title
                and role_context.get("evaluation_context", {}).get("task_type") != "meta_ad"
            ):
                state = "not_applicable"
            evidence = []
            if state not in {"not_applicable", "insufficient_evidence"}:
                evidence = [{
                    "source_type": "submission_text",
                    "quote": submission_text[:24],
                }]
            citations = [
                {
                    "reference_id": reference["reference_id"],
                    "version": reference["version"],
                }
                for reference in responsibility["supporting_references"]
            ]
            if self.invalid_reference and self.forged_reference is not None:
                citations = [{
                    "reference_id": self.forged_reference[0],
                    "version": self.forged_reference[1] + 1,
                }]
            assessments.append({
                "responsibility_id": (
                    "fabricated-responsibility"
                    if self.invalid_responsibility and assessments == []
                    else responsibility["responsibility_id"]
                ),
                "responsibility_version": responsibility["responsibility_version"],
                "state": state,
                "reasoning_summary": "Assessment is based on the supplied task and evidence.",
                "evidence": evidence,
                "supporting_references": citations,
                "missing_information": (
                    ["The applicable supporting material is unavailable."]
                    if state == "insufficient_evidence"
                    else []
                ),
                "actionable_guidance": (
                    ["Provide the missing supporting material."]
                    if state == "insufficient_evidence"
                    else []
                ),
            })
        return EvaluationDraft.model_validate({
            **draft.model_dump(),
            "responsibility_assessments": assessments,
        })

    def verify_evidence_batch(self, findings, references, *, text_context=None):
        if self.delay_seconds:
            time.sleep(self.delay_seconds)
        if getattr(self, "report_usage", False):
            self.usage_records.append({"input_tokens": 17, "output_tokens": 8})
        results = []
        for finding in findings:
            reference = next(
                item for item in references
                if item["id"] in finding["reference_ids"]
            )
            chunk = reference["chunks"][0]
            results.append({
                "finding_id": finding["finding_id"],
                "status": "supported",
                "explanation": "The supplied requirement reference supports the assessment.",
                "citations": [{
                    "reference_id": reference["id"],
                    "version": reference["version"],
                    "chunk_id": chunk["chunk_id"],
                    "quote": chunk["text"][:300],
                }],
            })
        return {"results": results}


def _create_responsibility(
    client,
    headers,
    role_id,
    *,
    title,
    description=None,
    requirement_level="mandatory",
    reference=None,
    conditions=None,
):
    return client.post(
        f"/api/professional-roles/{role_id}/responsibilities",
        headers=headers,
        json={
            "title": title,
            "description": description or f"Assess the configured requirement: {title}.",
            "classification": "quality_control",
            "priority": 90,
            "requirement_level": requirement_level,
            "expected_outcomes": [f"Expected outcome for {title}."],
            "applicable_conditions": conditions or [],
            "supporting_references": (
                [{
                    "reference_id": reference["id"],
                    "version": reference["version"],
                }]
                if reference
                else []
            ),
        },
    )


def test_structured_responsibilities_are_tenant_scoped_resolved_and_snapshotted(client, monkeypatch):
    token_one, user_one = register_and_login(client)
    token_two, user_two = register_and_login(client)
    headers_one = {**auth(token_one), "X-Tenant-ID": str(user_one["tenant_id"])}
    headers_two = {**auth(token_two), "X-Tenant-ID": str(user_two["tenant_id"])}
    with SessionLocal() as db:
        db.query(Membership).filter_by(
            user_id=user_one["id"], tenant_id=user_one["tenant_id"]
        ).one().role = RoleName.ADMIN.value
        db.query(Membership).filter_by(
            user_id=user_two["id"], tenant_id=user_two["tenant_id"]
        ).one().role = RoleName.ADMIN.value
        db.commit()

    role_id = "media_buying"
    reference_one = client.post(
        "/api/references",
        headers=headers_one,
        json={
            "slug": "tenant-one-calibration",
            "title": "Tenant one calibration standard",
            "markdown_content": "Tenant one calibration standard requires measured values to match the verified tolerance.",
            "subrole": role_id,
            "category": "quality_standards",
            "approval_status": "approved",
        },
    )
    reference_two = client.post(
        "/api/references",
        headers=headers_two,
        json={
            "slug": "tenant-two-calibration",
            "title": "Tenant two calibration standard",
            "markdown_content": "Tenant two calibration standard requires measured values to match its separate verified tolerance.",
            "subrole": role_id,
            "category": "quality_standards",
            "approval_status": "approved",
        },
    )
    assert reference_one.status_code == reference_two.status_code == 200
    reference_one_data = reference_one.json()
    reference_two_data = reference_two.json()

    mandatory = _create_responsibility(
        client,
        headers_one,
        role_id,
        title="Verify the calibration record",
        reference=reference_one_data,
    )
    advisory = _create_responsibility(
        client,
        headers_one,
        role_id,
        title="Only paid-social campaigns require this check",
        requirement_level="advisory",
        conditions=["Only paid-social campaigns are in scope."],
    )
    conflict = _create_responsibility(
        client,
        headers_one,
        role_id,
        title="Reconcile conflicting requirements",
        reference=reference_one_data,
    )
    missing = _create_responsibility(
        client,
        headers_one,
        role_id,
        title="Confirm the supporting documentation",
    )
    archived = _create_responsibility(
        client,
        headers_one,
        role_id,
        title="Archived inspection guidance",
    )
    tenant_two_responsibility = _create_responsibility(
        client,
        headers_two,
        role_id,
        title="Tenant two independent requirement",
        reference=reference_two_data,
    )
    assert all(
        response.status_code == 201
        for response in (
            mandatory, advisory, conflict, missing, archived, tenant_two_responsibility
        )
    )
    archived_response = client.delete(
        f"/api/professional-roles/{role_id}/responsibilities/{archived.json()['id']}",
        headers=headers_one,
    )
    assert archived_response.status_code == 200

    provider = StructuredReviewProvider(states={
        "Reconcile conflicting requirements": "conflict_detected",
        "Confirm the supporting documentation": "insufficient_evidence",
    })
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    submission_one = client.post(
        "/api/submissions",
        headers=headers_one,
        json={
            "title": "Tenant one calibration review",
            "work_type": "text",
            "content_text": "The calibration record confirms all measured values meet the verified tolerance.",
        },
    )
    submission_two = client.post(
        "/api/submissions",
        headers=headers_two,
        json={
            "title": "Tenant two calibration review",
            "work_type": "text",
            "content_text": "Tenant two measured values follow its separate calibration requirement.",
        },
    )
    assert submission_one.status_code == submission_two.status_code == 200
    with SessionLocal() as db:
        first_submission = db.query(Submission).filter_by(id=submission_one.json()["id"]).one()
        first_submission.metadata_json = {
            **first_submission.metadata_json,
            "role_context": {"task_type": "internal_report"},
        }
        db.commit()

    reviewed_one = client.post(
        f"/api/submissions/{submission_one.json()['id']}/review",
        headers=headers_one,
    )
    reviewed_two = client.post(
        f"/api/submissions/{submission_two.json()['id']}/review",
        headers=headers_two,
    )
    assert reviewed_one.status_code == reviewed_two.status_code == 200, (
        reviewed_one.text,
        reviewed_two.text,
    )
    first_result = reviewed_one.json()[0]
    second_result = reviewed_two.json()[0]
    first_snapshot = first_result["responsibility_snapshot"]
    second_snapshot = second_result["responsibility_snapshot"]
    first_snapshot_items = first_snapshot["responsibilities"]
    second_snapshot_items = second_snapshot["responsibilities"]
    first_ids = {item["id"] for item in first_snapshot_items}
    assert first_snapshot["professional_role_id"] == second_snapshot["professional_role_id"] == role_id
    assert first_snapshot["tenant_id"] == user_one["tenant_id"]
    assert second_snapshot["tenant_id"] == user_two["tenant_id"]
    assert first_ids == {
        mandatory.json()["id"],
        advisory.json()["id"],
        conflict.json()["id"],
        missing.json()["id"],
    }
    assert [item["id"] for item in second_snapshot_items] == [
        tenant_two_responsibility.json()["id"]
    ]
    first_assessments = {
        item["responsibility_id"]: item
        for item in first_result["result"]["responsibility_assessments"]
    }
    assert first_assessments[str(mandatory.json()["id"])]["state"] == "satisfied"
    assert first_assessments[str(advisory.json()["id"])]["state"] == "not_applicable"
    assert first_assessments[str(conflict.json()["id"])]["state"] == "conflict_detected"
    assert first_assessments[str(missing.json()["id"])]["state"] == "insufficient_evidence"
    assert first_result["result"]["responsibility_missing_evidence"]
    first_provider_references = provider.review_calls[0]["references"]
    assert any(item["id"] == reference_one_data["id"] for item in first_provider_references)
    assert all(item["id"] != reference_two_data["id"] for item in first_provider_references)
    assert any(item["id"] == reference_two_data["id"] for item in provider.review_calls[1]["references"])
    assert all(item["id"] != reference_one_data["id"] for item in provider.review_calls[1]["references"])

    edited = client.put(
        f"/api/professional-roles/{role_id}/responsibilities/{mandatory.json()['id']}",
        headers=headers_one,
        json={
            "title": "Updated calibration responsibility",
            "description": "Use the newly approved calibration procedure.",
            "classification": "quality_control",
            "priority": 95,
            "requirement_level": "mandatory",
            "expected_outcomes": ["The updated tolerance is recorded."],
            "applicable_conditions": [],
            "supporting_references": [{
                "reference_id": reference_one_data["id"],
                "version": reference_one_data["version"],
            }],
        },
    )
    archived_after_review = client.delete(
        f"/api/professional-roles/{role_id}/responsibilities/{advisory.json()['id']}",
        headers=headers_one,
    )
    assert edited.status_code == 200 and archived_after_review.status_code == 200
    workflow = client.get(
        f"/api/submissions/{submission_one.json()['id']}/workflow",
        headers=headers_one,
    )
    assert workflow.status_code == 200, workflow.text
    stored_snapshot = workflow.json()["evaluations"][0]["responsibility_snapshot"]
    stored_mandatory = next(
        item for item in stored_snapshot["responsibilities"]
        if item["id"] == mandatory.json()["id"]
    )
    assert stored_mandatory["title"] == "Verify the calibration record"
    assert stored_mandatory["version"] == 1


def test_custom_professional_role_responsibilities_are_evaluated_without_adapters(client, monkeypatch):
    manager_token, manager = register_and_login(client)
    worker_token, worker = register_and_login(client)
    manager_headers = {
        **auth(manager_token),
        "X-Tenant-ID": str(manager["tenant_id"]),
    }
    worker_headers = {
        **auth(worker_token),
        "X-Tenant-ID": str(manager["tenant_id"]),
    }
    with SessionLocal() as db:
        db.query(Membership).filter_by(
            user_id=manager["id"], tenant_id=manager["tenant_id"]
        ).one().role = RoleName.ADMIN.value
        db.add(Membership(
            user_id=worker["id"],
            tenant_id=manager["tenant_id"],
            role=RoleName.USER.value,
            subroles=["unassigned"],
        ))
        db.commit()
    role = client.post(
        "/api/professional-roles",
        headers=manager_headers,
        json={"name": "Thermal Systems Reviewer", "description": "Reviews arbitrary system documentation."},
    )
    assert role.status_code == 201, role.text
    role_id = role.json()["id"]
    assignment = client.put(
        f"/api/users/{worker['id']}/subroles",
        headers=manager_headers,
        json={"subroles": [role_id]},
    )
    rubric = client.post(
        "/api/rubric/versions",
        headers=manager_headers,
        json={
            "version": "thermal-review-v1",
            "work_type": "text",
            "subrole": role_id,
            "criteria": [{
                "key": "system_review",
                "name": "System review",
                "guidance": "Check the system documentation against its stated requirements.",
            }],
        },
    )
    responsibility = _create_responsibility(
        client,
        manager_headers,
        role_id,
        title="Verify the cooling-system operating range",
    )
    assert assignment.status_code == rubric.status_code == 200, (
        assignment.text,
        rubric.text,
    )
    assert responsibility.status_code == 201, responsibility.text
    provider = StructuredReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    submission = client.post(
        "/api/submissions",
        headers=worker_headers,
        json={
            "title": "Thermal system review",
            "work_type": "text",
            "content_text": "The cooling system remains within its stated operating range.",
        },
    )
    reviewed = client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=worker_headers,
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()[0]["responsibility_snapshot"]["professional_role_id"] == role_id
    assert reviewed.json()[0]["result"]["responsibility_assessments"][0]["responsibility_id"] == (
        str(responsibility.json()["id"])
    )


@pytest.mark.parametrize("forgery", ["responsibility_id", "reference_version"])
def test_fabricated_responsibility_or_reference_citations_are_rejected(client, monkeypatch, forgery):
    token, user = register_and_login(client)
    headers = auth(token)
    with SessionLocal() as db:
        db.query(Membership).filter_by(
            user_id=user["id"], tenant_id=user["tenant_id"]
        ).one().role = RoleName.ADMIN.value
        db.commit()
    reference = client.post(
        "/api/references",
        headers=headers,
        json={
            "slug": f"forged-citation-{forgery}",
            "title": "Verified operational standard",
            "markdown_content": "Verified operational standard: check every measured operating value.",
            "subrole": "media_buying",
            "category": "quality_standards",
            "approval_status": "approved",
        },
    )
    assert reference.status_code == 200, reference.text
    responsibility = _create_responsibility(
        client,
        headers,
        "media_buying",
        title="Verify measured operating values",
        reference=reference.json(),
    )
    assert responsibility.status_code == 201, responsibility.text
    provider = StructuredReviewProvider(
        invalid_responsibility=forgery == "responsibility_id",
        invalid_reference=forgery == "reference_version",
        forged_reference=(reference.json()["id"], reference.json()["version"]),
    )
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    submission = client.post(
        "/api/submissions",
        headers=headers,
        json={
            "title": "Citation validation",
            "work_type": "text",
            "content_text": "The measured operating value is verified against the approved standard.",
        },
    )
    response = client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=headers,
    )
    assert response.status_code == 502
    assert "evidence validation" in response.json()["detail"].lower()
    with SessionLocal() as db:
        assert db.query(EvaluationEvent).filter_by(
            submission_id=submission.json()["id"]
        ).count() == 0


def test_stale_responsibility_reference_is_reported_without_version_substitution(client, monkeypatch):
    token, user = register_and_login(client)
    headers = auth(token)
    with SessionLocal() as db:
        db.query(Membership).filter_by(
            user_id=user["id"], tenant_id=user["tenant_id"]
        ).one().role = RoleName.ADMIN.value
        db.commit()
    reference = client.post(
        "/api/references",
        headers=headers,
        json={
            "slug": "stale-responsibility-reference",
            "title": "Versioned inspection standard",
            "markdown_content": "Version one inspection standard: verify the source measurement.",
            "subrole": "media_buying",
            "category": "quality_standards",
            "approval_status": "approved",
        },
    )
    assert reference.status_code == 200, reference.text
    old_reference = reference.json()
    responsibility = _create_responsibility(
        client,
        headers,
        "media_buying",
        title="Use the versioned inspection standard",
        reference=old_reference,
    )
    assert responsibility.status_code == 201, responsibility.text
    updated_reference = client.put(
        f"/api/references/{old_reference['id']}",
        headers=headers,
        json={
            "title": "Versioned inspection standard",
            "markdown_content": "Version two inspection standard has changed requirements.",
            "approval_status": "approved",
        },
    )
    assert updated_reference.status_code == 200
    assert updated_reference.json()["version"] == old_reference["version"] + 1
    provider = StructuredReviewProvider(states={
        "Use the versioned inspection standard": "insufficient_evidence",
    })
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    submission = client.post(
        "/api/submissions",
        headers=headers,
        json={
            "title": "Stale reference check",
            "work_type": "text",
            "content_text": "The available text cannot verify the historical standard.",
        },
    )
    response = client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    result = response.json()[0]["result"]
    assert any("stale" in item.lower() for item in result["responsibility_missing_evidence"])
    assert all(item["id"] != old_reference["id"] for item in provider.review_calls[0]["references"])
    supplied = next(
        item["professional_role_context"]["structured_responsibilities"][0]
        for item in provider.review_calls[0]["history_patterns"]
        if "professional_role_context" in item
    )
    assert supplied["supporting_references"] == []
    assert any("stale" in issue.lower() for issue in supplied["reference_issues"])


def test_text_review_revision_finalization_memory_and_immutable_events(client, monkeypatch):
    token, user_data = register_and_login(client)
    provider = FakeReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    original = "A clear goal guides this short draft with supporting details."
    created = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Text workflow", "work_type": "text", "content_text": original},
    )
    assert created.status_code == 200
    submission_id = created.json()["id"]

    first_review = client.post(f"/api/submissions/{submission_id}/review", headers=auth(token))
    assert first_review.status_code == 200, first_review.text
    assert first_review.json()[0]["result"]["criteria"][0]["evidence"] == [original[:24]]
    first_metrics = first_review.json()[0]["result"]["instrumentation"]
    assert first_metrics["primary_evaluation_calls"] == 1
    assert first_metrics["semantic_verification_calls"] == 0
    assert first_metrics["inference_call_count"] == 1
    assert first_metrics["stage_status"]["semantic_verification"]["status"] == "skipped"
    assert first_metrics["input_tokens"] is None
    assert first_metrics["usage_unavailable_reason"] == "provider_usage_not_returned"
    assert created.json()["status"] == "draft"
    with SessionLocal() as db:
        memory = db.query(BehavioralMemory).filter_by(
            tenant_id=user_data["tenant_id"],
            user_id=user_data["id"],
        ).one()
        assert memory.evaluation_count == 1
        assert memory.issue_counts_json == {"clarity": 1}

    revision_text = "A clearer goal guides this revised draft with supporting details."
    revision = client.post(
        f"/api/submissions/{submission_id}/revisions",
        headers=auth(token),
        json={"content_text": revision_text},
    )
    assert revision.status_code == 200
    revision_id = revision.json()["id"]
    assert revision.json()["status"] == "draft"

    premature = client.post(
        f"/api/submissions/{submission_id}/finalize",
        headers=auth(token),
        json={"revision_id": revision_id},
    )
    assert premature.status_code == 409

    second_review = client.post(
        f"/api/submissions/{submission_id}/revisions/{revision_id}/review",
        headers=auth(token),
    )
    assert second_review.status_code == 200, second_review.text
    assert second_review.json()[0]["patterns"]

    workflow = client.get(f"/api/submissions/{submission_id}/workflow", headers=auth(token))
    assert workflow.status_code == 200
    assert len(workflow.json()["evaluations"]) == 2
    assert workflow.json()["patterns"]

    finalized = client.post(
        f"/api/submissions/{submission_id}/finalize",
        headers=auth(token),
        json={"revision_id": revision_id},
    )
    assert finalized.status_code == 200
    assert finalized.json()["status"] == "final"
    assert finalized.json()["content_text"] == revision_text
    assert client.post(
        f"/api/submissions/{submission_id}/revisions",
        headers=auth(token),
        json={"content_text": "Another edit"},
    ).status_code == 409

    with SessionLocal() as db:
        memory = db.query(BehavioralMemory).filter_by(
            tenant_id=user_data["tenant_id"],
            user_id=user_data["id"],
        ).one()
        assert memory.evaluation_count == 2
        assert memory.issue_counts_json == {"clarity": 2}
        assert memory.patterns_json[0]["criterion_key"] == "clarity"
        event = db.query(EvaluationEvent).filter_by(submission_id=submission_id).first()
        event.model = "changed"
        with pytest.raises(ValueError, match="immutable"):
            db.commit()
        db.rollback()
        event = db.query(EvaluationEvent).filter_by(submission_id=submission_id).first()
        with pytest.raises(ValueError, match="immutable"):
            db.delete(event)
            db.commit()
        db.rollback()


def test_concurrent_evaluations_keep_events_and_memory_consistent(client, monkeypatch):
    token, user_data = register_and_login(client)
    initial = client.post(
        "/api/submissions",
        headers=auth(token),
        json={
            "title": "Initial memory state",
            "work_type": "text",
            "content_text": "The initial goal has clear supporting evidence.",
        },
    )
    assert initial.status_code == 200
    monkeypatch.setattr("app.evaluations.create_provider", FakeReviewProvider)
    assert client.post(f"/api/submissions/{initial.json()['id']}/review", headers=auth(token)).status_code == 200
    review_barrier = Barrier(2)

    class ConcurrentProvider(FakeReviewProvider):
        def review(self, submission_text, criteria, references, history_patterns):
            review_barrier.wait(timeout=10)
            return super().review(submission_text, criteria, references, history_patterns)

    monkeypatch.setattr("app.evaluations.create_provider", ConcurrentProvider)
    submissions = []
    for index in range(2):
        created = client.post(
            "/api/submissions",
            headers=auth(token),
            json={
                "title": f"Concurrent review {index}",
                "work_type": "text",
                "content_text": f"Concurrent review {index} contains a goal and supporting evidence.",
            },
        )
        assert created.status_code == 200
        submissions.append(created.json()["id"])

    def review(submission_id: int):
        return client.post(f"/api/submissions/{submission_id}/review", headers=auth(token))

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(review, submissions))
    assert [response.status_code for response in responses] == [200, 200], [response.text for response in responses]

    with SessionLocal() as db:
        events = db.query(EvaluationEvent).filter(
            EvaluationEvent.tenant_id == user_data["tenant_id"],
            EvaluationEvent.user_id == user_data["id"],
        ).all()
        memory = db.query(BehavioralMemory).filter_by(
            tenant_id=user_data["tenant_id"],
            user_id=user_data["id"],
        ).one()
        assert len(events) == 3
        assert memory.evaluation_count == 3
        assert memory.issue_counts_json == {"clarity": 3}


def test_invalid_evidence_never_creates_a_successful_evaluation(client, monkeypatch):
    token, user_data = register_and_login(client)
    monkeypatch.setattr(
        "app.evaluations.create_provider",
        lambda: FakeReviewProvider(invalid_evidence=True),
    )
    created = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Evidence check", "work_type": "text", "content_text": "Only real text is allowed."},
    )
    response = client.post(f"/api/submissions/{created.json()['id']}/review", headers=auth(token))
    assert response.status_code == 502
    assert "evidence validation" in response.json()["detail"].lower()
    stored = client.get(f"/api/submissions/{created.json()['id']}", headers=auth(token))
    assert stored.json()["status"] == "draft"
    with SessionLocal() as db:
        assert db.query(EvaluationEvent).filter_by(submission_id=created.json()["id"]).count() == 0
        assert db.query(BehavioralMemory).filter_by(user_id=user_data["id"]).count() == 0
        failure = db.query(AuditLog).filter_by(
            action="evaluation_completed",
            resource_id=str(created.json()["id"]),
            outcome="failure",
        ).one()
        assert failure.details_json == {"reason": "invalid_provider_evidence"}


def test_complex_provider_feedback_never_creates_a_successful_evaluation(client, monkeypatch):
    token, user_data = register_and_login(client)

    class LongFeedbackProvider(FakeReviewProvider):
        def review(self, submission_text, criteria, references, history_patterns):
            draft = super().review(submission_text, criteria, references, history_patterns)
            result = draft.model_dump()
            result["strengths"] = ["This " + "sentence " * 30]
            return EvaluationDraft.model_validate(result)

    monkeypatch.setattr("app.evaluations.create_provider", LongFeedbackProvider)
    created = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Simple feedback check", "work_type": "text", "content_text": "The feedback must use short, clear sentences."},
    )
    response = client.post(f"/api/submissions/{created.json()['id']}/review", headers=auth(token))
    assert response.status_code == 502
    assert "invalid result" in response.json()["detail"].lower()
    assert client.get(f"/api/submissions/{created.json()['id']}", headers=auth(token)).json()["status"] == "draft"
    with SessionLocal() as db:
        assert db.query(EvaluationEvent).filter_by(submission_id=created.json()["id"]).count() == 0
        assert db.query(BehavioralMemory).filter_by(user_id=user_data["id"]).count() == 0


def test_provider_failure_never_marks_submission_reviewed(client, monkeypatch, caplog):
    from app.ai_provider import ProviderError

    token, user_data = register_and_login(client)

    def fail_provider():
        raise ProviderError("private provider details")

    monkeypatch.setattr("app.evaluations.create_provider", fail_provider)
    created = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Provider error", "work_type": "text", "content_text": "An ordinary source text."},
    )
    response = client.post(f"/api/submissions/{created.json()['id']}/review", headers=auth(token))
    assert response.status_code == 503
    assert "private provider details" not in response.text
    assert "private provider details" not in caplog.text
    assert "reason=provider_failure" in caplog.text
    stored = client.get(f"/api/submissions/{created.json()['id']}", headers=auth(token))
    assert stored.json()["status"] == "draft"
    with SessionLocal() as db:
        assert db.query(EvaluationEvent).filter_by(submission_id=created.json()["id"]).count() == 0
        assert db.query(BehavioralMemory).filter_by(user_id=user_data["id"]).count() == 0


def test_rubric_and_reference_access_are_tenant_scoped_and_mekanic_only(client, monkeypatch):
    user_token, user_data = register_and_login(client)
    other_token, _ = register_and_login(client)
    rubric = client.get("/api/rubric", headers=auth(user_token))
    assert rubric.status_code == 200
    assert rubric.json()["version"] == "v1"
    assert "weight" not in str(rubric.json()).lower()
    assert client.get(
        "/api/rubric?work_type=text&subrole=ad_analyst",
        headers=auth(user_token),
    ).status_code == 409
    assert client.get(
        "/api/copywriting/rubric?subrole=media_buying",
        headers=auth(user_token),
    ).status_code == 422
    assert client.post(
        "/api/references",
        headers=auth(user_token),
        json={"slug": "guide", "title": "Guide", "markdown_content": "# Guide"},
    ).status_code == 403
    with SessionLocal() as db:
        db.query(Membership).filter_by(user_id=user_data["id"]).one().role = RoleName.ADMIN.value
        db.commit()
    assert client.post(
        "/api/references",
        headers=auth(user_token),
        json={"slug": "admin-guide", "title": "Admin guide", "markdown_content": "# Guide"},
    ).status_code == 200
    admin_list = client.get("/api/references", headers=auth(user_token))
    assert admin_list.status_code == 200
    assert {item["slug"] for item in admin_list.json()} == {"admin-guide"}

    meka_token, meka_data = register_and_login(client)
    provider = FakeReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    with SessionLocal() as db:
        db.query(Membership).filter_by(user_id=meka_data["id"]).one().role = RoleName.MEKANIC.value
        db.commit()
    created = client.post(
        "/api/references",
        headers=auth(meka_token),
        json={
            "slug": "writing-guide",
            "title": "Writing guide",
            "markdown_content": "Clear goals help readers understand the work.",
            "subrole": "media_buying",
            "approval_status": "approved",
        },
    )
    assert created.status_code == 200, created.text
    assert created.json()["version"] == 1
    configured_rubric = client.post(
        "/api/rubric/versions",
        headers=auth(meka_token),
        json={
            "version": "media-buying-v1",
            "work_type": "text",
            "subrole": "media_buying",
            "criteria": [{
                "key": "media_buying_quality",
                "name": "Media buying quality",
                "guidance": "Evaluate the submission using the media buying brief.",
            }],
        },
    )
    assert configured_rubric.status_code == 200, configured_rubric.text
    submission = client.post(
        "/api/submissions",
        headers=auth(meka_token),
        json={
            "title": "Reference retrieval",
            "work_type": "text",
            "content_text": "Clear goals help readers understand the work.",
        },
    )
    reviewed = client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=auth(meka_token),
    )
    assert reviewed.status_code == 200, reviewed.text
    assert [item["id"] for item in provider.references] == [created.json()["id"]]
    adaptive_result = reviewed.json()[0]["result"]
    assert adaptive_result["retrieved_references"][0]["source_id"] == created.json()["id"]
    assert adaptive_result["retrieved_references"][0]["version"] == 1
    assert 0 <= adaptive_result["retrieved_references"][0]["relevance_score"] <= 1
    assert "planned_categories" in adaptive_result["retrieval_diagnostics"]
    assert isinstance(adaptive_result["missing_evidence"], list)
    admin_list = client.get("/api/references", headers=auth(user_token))
    assert admin_list.status_code == 200
    assert {item["slug"] for item in admin_list.json()} == {"admin-guide"}
    assert client.get("/api/references", headers=auth(other_token)).json() == []

    weighted_rubric = client.post(
        "/api/rubric/versions",
        headers=auth(meka_token),
        json={
            "version": "weighted",
            "criteria": [{
                "key": "plain_language",
                "name": "Plain language",
                "guidance": "Use clear words.",
                "weight": 5,
            }],
        },
    )
    assert weighted_rubric.status_code == 422

    updated = client.put(
        f"/api/references/{created.json()['id']}",
        headers=auth(meka_token),
        json={"title": "Updated guide", "markdown_content": "# Updated"},
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 2
    assert client.delete(
        f"/api/references/{created.json()['id']}",
        headers=auth(user_token),
    ).status_code == 404

    rubric_change = client.post(
        "/api/rubric/versions",
        headers=auth(meka_token),
        json={
            "version": "v2",
            "criteria": [{"key": "plain_language", "name": "Plain language", "guidance": "Use clear words."}],
        },
    )
    assert rubric_change.status_code == 200, rubric_change.text
    assert rubric_change.json()["version"] == "v2"
    with SessionLocal() as db:
        versions = db.query(RubricVersion).filter_by(tenant_id=meka_data["tenant_id"]).all()
        assert sum(
            version.is_active
            for version in versions
            if version.work_type == "text" and version.subrole == "all"
        ) == 1
        assert sum(
            version.is_active
            for version in versions
            if version.work_type == "text" and version.subrole == "media_buying"
        ) == 1
        assert sum(
            version.is_active
            for version in versions
            if version.work_type == "image" and version.subrole == "all"
        ) == 1
    image_rubric = client.get("/api/rubric?work_type=image", headers=auth(meka_token))
    assert image_rubric.status_code == 200
    assert image_rubric.json()["work_type"] == "image"
    assert image_rubric.json()["version"] == "v1"
    image_rubric_change = client.post(
        "/api/rubric/versions",
        headers=auth(meka_token),
        json={
            "version": "v2",
            "work_type": "image",
            "criteria": [{"key": "balance", "name": "Balance", "guidance": "Check visible layout balance."}],
        },
    )
    assert image_rubric_change.status_code == 200, image_rubric_change.text
    assert image_rubric_change.json()["work_type"] == "image"
    assert client.get("/api/rubric", headers=auth(meka_token)).json()["version"] == "v2"
    assert client.get("/api/rubric?work_type=image", headers=auth(meka_token)).json()["version"] == "v2"


def test_mekanic_role_assignment_is_audited_and_preserves_a_tenant_mekanic(client):
    user_token, user_data = register_and_login(client)
    meka_token, meka_data = register_and_login(client)
    admin_token, admin_data = register_and_login(client)
    with SessionLocal() as db:
        db.query(Membership).filter_by(user_id=meka_data["id"]).one().role = RoleName.MEKANIC.value
        db.query(Membership).filter_by(user_id=admin_data["id"]).one().role = RoleName.ADMIN.value
        db.commit()

    tenant_headers = {
        **auth(meka_token),
        "X-Tenant-ID": str(user_data["tenant_id"]),
    }
    members = client.get("/api/users", headers=tenant_headers)
    assert members.status_code == 200
    assert any(member["id"] == user_data["id"] for member in members.json())

    role_url = f"/api/users/{user_data['id']}/role"
    denied = client.put(role_url, headers=auth(user_token), json={"role": "admin"})
    assert denied.status_code == 403
    denied_admin = client.put(role_url, headers=auth(admin_token), json={"role": "admin"})
    assert denied_admin.status_code == 403
    assert client.put(role_url, headers=tenant_headers, json={"role": "owner"}).status_code == 422

    promoted_admin = client.put(role_url, headers=tenant_headers, json={"role": "admin"})
    assert promoted_admin.status_code == 200, promoted_admin.text
    assert promoted_admin.json()["role"] == RoleName.ADMIN.value
    promoted_mekanic = client.put(role_url, headers=tenant_headers, json={"role": "mekanic"})
    assert promoted_mekanic.status_code == 200, promoted_mekanic.text
    assert promoted_mekanic.json()["role"] == RoleName.MEKANIC.value

    last_mekanic_demotion = client.put(role_url, headers=tenant_headers, json={"role": "user"})
    assert last_mekanic_demotion.status_code == 409
    listed_members = client.get("/api/users", headers=tenant_headers).json()
    assert next(member for member in listed_members if member["id"] == user_data["id"])["role"] == RoleName.MEKANIC.value

    with SessionLocal() as db:
        role_changes = db.query(AuditLog).filter_by(
            tenant_id=user_data["tenant_id"],
            action="user_role_updated",
        ).order_by(AuditLog.id.asc()).all()
        assert [change.details_json for change in role_changes] == [
            {"previous_role": "user", "role": "admin"},
            {"previous_role": "admin", "role": "mekanic"},
        ]


def test_subrole_assignments_scope_rubrics_references_and_reviews(client, monkeypatch):
    user_token, user_data = register_and_login(client)
    meka_token, meka_data = register_and_login(client)
    roles = client.get("/api/subroles", headers=auth(user_token))
    assert roles.status_code == 200
    labels = [role["label"] for role in roles.json()]
    assert labels == sorted(labels, key=str.casefold)
    copywriter_config = next(role for role in roles.json() if role["key"] == "copywriter")
    assert copywriter_config["evaluator"] == "copywriting"
    assert next(field for field in copywriter_config["submission_fields"] if field["key"] == "creative_brief")["required"] is False
    with SessionLocal() as db:
        db.query(Membership).filter_by(user_id=meka_data["id"]).one().role = RoleName.MEKANIC.value
        db.commit()
    tenant_headers = {
        **auth(meka_token),
        "X-Tenant-ID": str(user_data["tenant_id"]),
    }

    assigned = client.put(
        f"/api/users/{user_data['id']}/subroles",
        headers=tenant_headers,
        json={"subroles": ["copywriter", "media_buying"]},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["subroles"] == ["copywriter", "media_buying"]
    unassigned_role_submission = client.post(
        "/api/submissions",
        headers=auth(user_token),
        json={
            "title": "Unassigned role attempt",
            "work_type": "text",
            "content_text": "This role was not assigned.",
            "subrole": "ad_analyst",
        },
    )
    assert unassigned_role_submission.status_code == 422
    assert client.get("/api/users", headers=auth(user_token)).status_code == 403
    assert client.put(
        f"/api/users/{user_data['id']}/subroles",
        headers=tenant_headers,
        json={"subroles": ["unassigned", "copywriter"]},
    ).status_code == 422

    reference_ids = {}
    for slug, title, subrole in (
        ("copywriter-guide", "Copywriter campaign guide", "copywriter"),
        ("media-guide", "Media buying campaign guide", "media_buying"),
        ("shared-guide", "Shared campaign guide", "all"),
    ):
        response = client.post(
            "/api/references",
            headers=tenant_headers,
            json={
                "slug": slug,
                "title": title,
                "markdown_content": (
                    f"# {title}\nCopywriter media buying campaign guide."
                    if subrole == "all"
                    else f"# {title}"
                ),
                "subrole": subrole,
                "brand": "Acme" if subrole == "copywriter" else None,
                "approval_status": "approved",
            },
        )
        assert response.status_code == 200, response.text
        reference_ids[subrole] = response.json()["id"]

    for subrole, criterion_key in (
        ("copywriter", "copy_quality"),
        ("media_buying", "buying_quality"),
    ):
        rubric = client.post(
            "/api/rubric/versions",
            headers=tenant_headers,
            json={
                "version": "role-v1",
                "work_type": "text",
                "subrole": subrole,
                "criteria": [{
                    "key": criterion_key,
                    "name": criterion_key.replace("_", " ").title(),
                    "guidance": f"Evaluate {criterion_key}.",
                }],
            },
        )
        assert rubric.status_code == 200, rubric.text
        assert rubric.json()["subrole"] == subrole
        active = client.get(
            f"/api/rubric?work_type=text&subrole={subrole}",
            headers=tenant_headers,
        )
        assert [item["key"] for item in active.json()["criteria"]] == [criterion_key]

    provider = FakeReviewProvider()
    class FakeCopywritingReviewProvider:
        name = "test-copywriting-provider"
        model = "copywriting-test"

        def __init__(self):
            self.review_contexts = []

        def review_copywriting(self, submission_text, context, criteria, references, reference_conflicts):
            self.review_contexts.append(context)
            quote = submission_text.strip().splitlines()[0]
            return {
                "criteria": [
                    {
                        "criterion_key": criterion["key"],
                        "score": 4,
                        "reasoning": f"Evidence-based assessment for {criterion['name']}.",
                        "evidence": [{"source_type": "submission", "submission_quote": quote}],
                        "suggestions": ["Use a more specific call to action."],
                    }
                    for criterion in criteria
                ],
                "claims": [],
            }

    copywriting_provider = FakeCopywritingReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    monkeypatch.setattr("app.copywriting.create_provider", lambda: copywriting_provider)
    context = {
        "brand": "Acme",
        "task_type": "meta_ad",
        "platform": "Instagram",
        "target_audience": "Small business owners",
        "task_objective": "Promote the campaign",
        "creative_brief": "",
    }
    submission = client.post(
        "/api/submissions",
        headers=auth(user_token),
        json={
            "title": "Multi-role campaign",
            "work_type": "text",
            "content_text": "Copywriter media buying campaign guide.",
            "manager_role": "ad_analyst",
            "role_context": context,
        },
    )
    assert submission.status_code == 200
    review = client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=auth(user_token),
    )
    assert review.status_code == 200, review.text
    assert [item["subrole"] for item in review.json() if "subrole" in item] == ["media_buying"]
    assert len([item for item in review.json() if "evaluation_id" in item]) == 1
    assert [call["criteria"][0]["key"] for call in provider.review_calls] == ["buying_quality"]
    assert {reference["id"] for reference in provider.review_calls[0]["references"]} == {
        reference_ids["media_buying"],
        reference_ids["all"],
    }
    assert copywriting_provider.review_contexts == [context]
    with SessionLocal() as db:
        saved = db.query(Submission).filter_by(id=submission.json()["id"]).one()
        assert saved.metadata_json["manager_role"] == "ad_analyst"
        assert saved.metadata_json["role_context"]["brand"] == "Acme"
        assert db.query(EvaluationEvent).filter_by(
            submission_id=saved.id,
            subrole="copywriter",
        ).one().result_json["kind"] == "copywriting"
    assert {reference["id"] for reference in provider.review_calls[0]["references"]} == {
        reference_ids["media_buying"],
        reference_ids["all"],
    }
    workflow = client.get(
        f"/api/submissions/{submission.json()['id']}/workflow",
        headers=auth(user_token),
    )
    assert len(workflow.json()["evaluations"]) == 1
    assert len(workflow.json()["copywriting_evaluations"]) == 1
    assert workflow.json()["copywriting_evaluations"][0]["status"] == "pass"
    selected_submission = client.post(
        "/api/submissions",
        headers=auth(user_token),
        json={
            "title": "Another multi-role campaign",
            "work_type": "text",
            "content_text": "A media buying campaign guide.",
            "manager_role": "media_buying",
            "role_context": context,
        },
    )
    assert selected_submission.status_code == 200, selected_submission.text
    selected_review = client.post(
        f"/api/submissions/{selected_submission.json()['id']}/review",
        headers=auth(user_token),
    )
    assert selected_review.status_code == 200, selected_review.text
    assert [item["subrole"] for item in selected_review.json() if "subrole" in item] == ["media_buying"]
    assert len([item for item in selected_review.json() if "evaluation_id" in item]) == 1
    assert [call["criteria"][0]["key"] for call in provider.review_calls] == [
        "buying_quality",
        "buying_quality",
    ]
    assert provider.review_calls[-1]["criteria"][0]["key"] == "buying_quality"
    assert [reference["id"] for reference in provider.review_calls[1]["references"]] == [
        reference_ids["media_buying"],
        reference_ids["all"],
    ]
    second_workflow = client.get(
        f"/api/submissions/{selected_submission.json()['id']}/workflow",
        headers=auth(user_token),
    )
    assert [item["subrole"] for item in second_workflow.json()["evaluations"]] == ["media_buying"]
    assert [item["status"] for item in second_workflow.json()["copywriting_evaluations"]] == ["pass"]
    assert len(copywriting_provider.review_contexts) == 2
    daily = client.get(
        f"/api/reports/daily?date={datetime.now(timezone.utc).date().isoformat()}&subrole=media_buying",
        headers=auth(user_token),
    )
    assert daily.status_code == 200
    assert daily.json()["subrole"] == "media_buying"
    assert daily.json()["completed_reviews"] == 2


def test_copywriter_review_reports_missing_context_without_inference(client, monkeypatch):
    token, _ = register_and_login(client, subroles=["copywriter"])
    monkeypatch.setattr(
        "app.copywriting.create_provider",
        lambda: pytest.fail("The evaluator must not run without required context"),
    )
    created = client.post(
        "/api/submissions",
        headers=auth(token),
        json={
            "title": "Copy without context",
            "work_type": "text",
            "content_text": "A short draft for evaluation.",
        },
    )
    assert created.status_code == 200, created.text

    review = client.post(
        f"/api/submissions/{created.json()['id']}/review",
        headers=auth(token),
    )
    assert review.status_code == 200, review.text
    assert len(review.json()) == 1
    assert review.json()[0]["status"] == "insufficient_evidence"
    workflow = client.get(
        f"/api/submissions/{created.json()['id']}/workflow",
        headers=auth(token),
    )
    assert workflow.status_code == 200, workflow.text
    copywriting_evaluations = workflow.json()["copywriting_evaluations"]
    assert len(copywriting_evaluations) == 1
    assert copywriting_evaluations[0]["status"] == "insufficient_evidence"
    assert {
        "context:brand",
        "context:platform",
        "context:target_audience",
        "context:task_objective",
    }.issubset(set(copywriting_evaluations[0]["result"]["missing_references"]))


def test_image_evaluation_requires_a_valid_image_and_tenant_access_is_denied(client, monkeypatch):
    token, _ = register_and_login(client)
    other_token, _ = register_and_login(client)
    assert client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Missing image", "work_type": "image", "file_id": None},
    ).status_code == 422
    uploaded = upload_image(client, token)
    created = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Image", "work_type": "image", "file_id": uploaded["id"]},
    )
    assert created.status_code == 200
    provider = FakeImageReviewProvider()
    monkeypatch.setattr("app.evaluations.create_image_provider", lambda: provider)
    response = client.post(f"/api/submissions/{created.json()['id']}/review", headers=auth(token))
    assert response.status_code == 200
    assert client.get(f"/api/submissions/{created.json()['id']}/workflow", headers=auth(other_token)).status_code == 404
    with SessionLocal() as db:
        assert db.query(EvaluationEvent).filter_by(submission_id=created.json()["id"]).count() == 1


def test_submission_saves_multiple_work_type_labels_and_rejects_video_only(client):
    token, _ = register_and_login(client)
    other_token, _ = register_and_login(client)
    image = upload_image(client, token)
    video = client.post(
        "/api/files/upload",
        headers=auth(token),
        files={"file": ("sample.mp4", b"\x00\x00\x00\x18ftypisom", "video/mp4")},
    )
    assert video.status_code == 400
    created = client.post(
        "/api/submissions",
        headers=auth(token),
        json={
            "title": "Mixed work labels",
            "work_type": "text",
            "work_types": ["text", "image", "video"],
            "content_text": "A short draft for evaluation.",
            "attachment_file_ids": [image["id"]],
        },
    )
    assert created.status_code == 200, created.text
    assert created.json()["metadata_json"]["work_types"] == ["text", "image", "video"]
    attachments = created.json()["metadata_json"]["attachments"]
    assert [attachment["id"] for attachment in attachments] == [image["id"]]
    assert [attachment["content_type"] for attachment in attachments] == ["image/png"]

    unauthorized = client.post(
        "/api/submissions",
        headers=auth(other_token),
        json={
            "title": "Unauthorized attachment",
            "work_type": "text",
            "content_text": "A short draft.",
            "attachment_file_ids": [image["id"]],
        },
    )
    assert unauthorized.status_code == 403

    video_only = client.post(
        "/api/submissions",
        headers=auth(token),
        json={
            "title": "Video label only",
            "work_type": "text",
            "work_types": ["video"],
            "content_text": "A short draft for evaluation.",
        },
    )
    assert video_only.status_code == 422


class FakeImageReviewProvider:
    name = "test-vision-provider"
    model = "test-vision-model"

    def __init__(self, *, invalid_evidence: bool = False, unsupported_claim: bool = False):
        self.invalid_evidence = invalid_evidence
        self.unsupported_claim = unsupported_claim
        self.image_formats: list[str] = []

    def review_image(self, image_contents, content_type, criteria, references, history_patterns):
        self.image_formats.append(content_type)
        with Image.open(io.BytesIO(image_contents)) as image:
            detail = f"The image is {image.width} x {image.height} pixels."
        if self.unsupported_claim:
            detail = "Cotton fabric is visible."
        evidence_ids = ["D9"] if self.invalid_evidence else ["D1"]
        return ImageEvaluationDraft(
            visible_details=[{"id": "D1", "region": "center", "detail": detail}],
            strengths=[{"text": detail, "evidence_ids": ["D1"]}],
            mistakes=[],
            improvements=[{"text": "Add a clear focal point.", "evidence_ids": ["D1"]}],
            criteria=[
                {
                    "criterion_key": criterion["key"],
                    "assessment": "not_assessable" if criterion["key"] == "not_visible" else "met",
                    "feedback": "This image cannot verify this criterion." if criterion["key"] == "not_visible" else "The visible layout meets this criterion.",
                    "evidence_ids": [] if criterion["key"] == "not_visible" else evidence_ids,
                }
                for criterion in criteria
            ],
        )


class StructuredImageReviewProvider(FakeImageReviewProvider):
    def __init__(self):
        super().__init__()
        self.invalid_visual_detail = False

    def review_image(self, image_contents, content_type, criteria, references, history_patterns):
        draft = super().review_image(
            image_contents, content_type, criteria, references, history_patterns
        )
        role_context = next(
            item["professional_role_context"]
            for item in history_patterns
            if "professional_role_context" in item
        )
        assessments = [
            {
                "responsibility_id": item["responsibility_id"],
                "responsibility_version": item["responsibility_version"],
                "state": "satisfied",
                "reasoning_summary": draft.visible_details[0].detail,
                "evidence": [{
                    "source_type": "visible_detail",
                    "visual_detail_id": (
                        "D9" if self.invalid_visual_detail else "D1"
                    ),
                }],
                "supporting_references": [],
                "missing_information": [],
                "actionable_guidance": [],
            }
            for item in role_context["structured_responsibilities"]
        ]
        return ImageEvaluationDraft.model_validate({
            **draft.model_dump(exclude_unset=True),
            "responsibility_assessments": assessments,
        })


def upload_image(client: TestClient, token: str, filename: str = "art.png", image_format: str = "PNG") -> dict:
    content_type = "image/png" if image_format == "PNG" else "image/jpeg"
    uploaded = client.post(
        "/api/files/upload",
        headers=auth(token),
        files={"file": (filename, image_bytes(image_format), content_type)},
    )
    assert uploaded.status_code == 200, uploaded.text
    return uploaded.json()


def test_image_responsibility_assessments_use_only_supplied_visual_evidence(client, monkeypatch):
    token, user = register_and_login(client)
    with SessionLocal() as db:
        db.query(Membership).filter_by(
            user_id=user["id"], tenant_id=user["tenant_id"]
        ).one().role = RoleName.ADMIN.value
        db.commit()
    responsibility = _create_responsibility(
        client,
        auth(token),
        "media_buying",
        title="Assess the image dimensions",
        description="The image is 96 x 64 pixels.",
    )
    assert responsibility.status_code == 201, responsibility.text
    provider = StructuredImageReviewProvider()
    monkeypatch.setattr("app.evaluations.create_image_provider", lambda: provider)

    uploaded = upload_image(client, token, "responsibility.png")
    submission = client.post(
        "/api/submissions",
        headers=auth(token),
        json={
            "title": "Visual responsibility review",
            "work_type": "image",
            "file_id": uploaded["id"],
        },
    )
    reviewed = client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=auth(token),
    )
    assert reviewed.status_code == 200, reviewed.text
    assessment = reviewed.json()[0]["result"]["responsibility_assessments"][0]
    assert assessment["state"] == "satisfied"
    assert assessment["evidence"] == [{
        "source_type": "visible_detail",
        "quote": None,
        "visual_detail_id": "D1",
    }]

    provider.invalid_visual_detail = True
    second_upload = upload_image(client, token, "invalid-visual-responsibility.png")
    second_submission = client.post(
        "/api/submissions",
        headers=auth(token),
        json={
            "title": "Invalid visual responsibility evidence",
            "work_type": "image",
            "file_id": second_upload["id"],
        },
    )
    rejected = client.post(
        f"/api/submissions/{second_submission.json()['id']}/review",
        headers=auth(token),
    )
    assert rejected.status_code == 502
    assert "evidence validation" in rejected.json()["detail"].lower()
    with SessionLocal() as db:
        assert db.query(EvaluationEvent).filter_by(
            submission_id=second_submission.json()["id"]
        ).count() == 0


def test_image_review_revision_finalization_memory_and_integrity(client, monkeypatch):
    token, user_data = register_and_login(client)
    provider = FakeImageReviewProvider()
    monkeypatch.setattr("app.evaluations.create_image_provider", lambda: provider)
    original = upload_image(client, token)
    created = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Visual work", "work_type": "image", "file_id": original["id"]},
    )
    assert created.status_code == 200, created.text
    submission_id = created.json()["id"]

    first_review = client.post(f"/api/submissions/{submission_id}/review", headers=auth(token))
    assert first_review.status_code == 200, first_review.text
    assert first_review.json()[0]["model"] == "test-vision-model"
    assert first_review.json()[0]["visual_evidence"][0]["id"] == "D1"
    assert "D1" in first_review.json()[0]["result"]["strengths"][0]
    revision_image = upload_image(client, token, "revision.jpg", "JPEG")
    revision = client.post(
        f"/api/submissions/{submission_id}/revisions",
        headers=auth(token),
        json={"file_id": revision_image["id"]},
    )
    assert revision.status_code == 200, revision.text
    assert revision.json()["file_id"] == revision_image["id"]
    second_review = client.post(
        f"/api/submissions/{submission_id}/revisions/{revision.json()['id']}/review",
        headers=auth(token),
    )
    assert second_review.status_code == 200, second_review.text
    assert provider.image_formats == ["image/png", "image/jpeg"]
    workflow = client.get(f"/api/submissions/{submission_id}/workflow", headers=auth(token))
    assert workflow.status_code == 200
    assert [item["revision_id"] for item in workflow.json()["evaluations"]] == [None, revision.json()["id"]]
    finalized = client.post(
        f"/api/submissions/{submission_id}/finalize",
        headers=auth(token),
        json={"revision_id": revision.json()["id"]},
    )
    assert finalized.status_code == 200, finalized.text
    assert finalized.json()["file_id"] == revision_image["id"]
    with SessionLocal() as db:
        memory = db.query(BehavioralMemory).filter_by(
            tenant_id=user_data["tenant_id"],
            user_id=user_data["id"],
        ).one()
        assert memory.evaluation_count == 2
        events = db.query(EvaluationEvent).filter_by(submission_id=submission_id).order_by(EvaluationEvent.id).all()
        assert [event.content_sha256 for event in events] == [
            original["checksum"],
            revision_image["checksum"],
        ]
        assert all(event.result_json["visual_evidence"][0]["id"] == "D1" for event in events)


@pytest.mark.parametrize("failure", ["invalid_evidence", "unsupported_claim"])
def test_image_evaluation_rejects_unverifiable_evidence_without_memory_update(client, monkeypatch, failure):
    token, user_data = register_and_login(client)
    provider = FakeImageReviewProvider(
        invalid_evidence=failure == "invalid_evidence",
        unsupported_claim=failure == "unsupported_claim",
    )
    monkeypatch.setattr("app.evaluations.create_image_provider", lambda: provider)
    uploaded = upload_image(client, token)
    created = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Evidence validation", "work_type": "image", "file_id": uploaded["id"]},
    )
    response = client.post(f"/api/submissions/{created.json()['id']}/review", headers=auth(token))
    assert response.status_code == 502
    assert "evidence validation" in response.json()["detail"].lower()
    with SessionLocal() as db:
        assert db.query(EvaluationEvent).filter_by(submission_id=created.json()["id"]).count() == 0
        assert db.query(BehavioralMemory).filter_by(user_id=user_data["id"]).count() == 0


def test_corrupt_image_provider_failure_and_cross_tenant_review_are_blocked(client, monkeypatch):
    user_token, user_data = register_and_login(client)
    other_token, _ = register_and_login(client)
    provider = FakeImageReviewProvider()
    monkeypatch.setattr("app.evaluations.create_image_provider", lambda: provider)
    uploaded = upload_image(client, user_token)
    created = client.post(
        "/api/submissions",
        headers=auth(user_token),
        json={"title": "Tenant-isolated image", "work_type": "image", "file_id": uploaded["id"]},
    )
    submission_id = created.json()["id"]
    unauthorized = client.post(
        f"/api/submissions/{submission_id}/review",
        headers={**auth(other_token), "X-Tenant-ID": str(user_data["tenant_id"])},
    )
    assert unauthorized.status_code == 403
    with SessionLocal() as db:
        file_record = db.query(UploadedFile).filter_by(id=uploaded["id"]).one()
        stored_path = storage_service.base_path / Path(file_record.object_key)
    stored_path.write_bytes(b"tampered")
    corrupted = client.post(f"/api/submissions/{submission_id}/review", headers=auth(user_token))
    assert corrupted.status_code == 409
    assert not provider.image_formats
    with SessionLocal() as db:
        assert db.query(EvaluationEvent).filter_by(submission_id=submission_id).count() == 0
        assert db.query(BehavioralMemory).filter_by(user_id=user_data["id"]).count() == 0

    clean_upload = upload_image(client, user_token, "clean.png")
    clean_submission = client.post(
        "/api/submissions",
        headers=auth(user_token),
        json={"title": "Provider failure", "work_type": "image", "file_id": clean_upload["id"]},
    )

    from app.ai_provider import ProviderError

    def fail_provider():
        raise ProviderError("private vision provider details")

    monkeypatch.setattr("app.evaluations.create_image_provider", fail_provider)
    failed = client.post(
        f"/api/submissions/{clean_submission.json()['id']}/review",
        headers=auth(user_token),
    )
    assert failed.status_code == 503
    assert "private vision provider details" not in failed.text
    with SessionLocal() as db:
        assert db.query(EvaluationEvent).filter_by(submission_id=clean_submission.json()["id"]).count() == 0
        assert db.query(BehavioralMemory).filter_by(user_id=user_data["id"]).count() == 0


def test_mekanic_can_review_image_in_selected_tenant(client, monkeypatch):
    owner_token, owner_data = register_and_login(client)
    meka_token, meka_data = register_and_login(client)
    with SessionLocal() as db:
        db.query(Membership).filter_by(user_id=meka_data["id"]).one().role = RoleName.MEKANIC.value
        db.commit()
    uploaded = upload_image(client, owner_token)
    submission = client.post(
        "/api/submissions",
        headers=auth(owner_token),
        json={"title": "Cross-tenant image", "work_type": "image", "file_id": uploaded["id"]},
    )
    assert submission.status_code == 200, submission.text
    meka_headers = {**auth(meka_token), "X-Tenant-ID": str(owner_data["tenant_id"])}
    provider = FakeImageReviewProvider()
    monkeypatch.setattr("app.evaluations.create_image_provider", lambda: provider)
    reviewed = client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=meka_headers,
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()[0]["provider"] == provider.name
    with SessionLocal() as db:
        event = db.query(EvaluationEvent).filter_by(submission_id=submission.json()["id"]).one()
        assert event.tenant_id == owner_data["tenant_id"]
        memory = db.query(BehavioralMemory).filter_by(
            tenant_id=owner_data["tenant_id"],
            user_id=owner_data["id"],
        ).one()
        assert memory.evaluation_count == 1


def test_daily_report_accuracy_trends_modalities_and_empty_date(client, monkeypatch):
    token, user_data = register_and_login(client)
    text_provider = FakeReviewProvider()
    image_provider = FakeImageReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: text_provider)
    monkeypatch.setattr("app.evaluations.create_image_provider", lambda: image_provider)
    current_day = datetime.now(timezone.utc).date()

    text_one = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Report text one", "work_type": "text", "content_text": "The original text has visible evidence."},
    )
    assert text_one.status_code == 200
    first_review = client.post(f"/api/submissions/{text_one.json()['id']}/review", headers=auth(token))
    assert first_review.status_code == 200
    with SessionLocal() as db:
        source_event = db.query(EvaluationEvent).filter_by(submission_id=text_one.json()["id"]).one()
        rubric_version_id = source_event.rubric_version_id
        previous_day_event = EvaluationEvent(
            tenant_id=source_event.tenant_id,
            user_id=source_event.user_id,
            submission_id=source_event.submission_id,
            rubric_version_id=source_event.rubric_version_id,
            content_sha256=source_event.content_sha256,
            provider=source_event.provider,
            model=source_event.model,
            result_json=source_event.result_json,
            created_at=datetime.combine(current_day - timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc),
        )
        db.add(previous_day_event)
        db.commit()

    revision = client.post(
        f"/api/submissions/{text_one.json()['id']}/revisions",
        headers=auth(token),
        json={"content_text": "The revised text has clearer supporting evidence."},
    )
    assert revision.status_code == 200
    text_provider.clarity_assessment = "met"
    revision_review = client.post(
        f"/api/submissions/{text_one.json()['id']}/revisions/{revision.json()['id']}/review",
        headers=auth(token),
    )
    assert revision_review.status_code == 200

    text_two = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Report text two", "work_type": "text", "content_text": "Another text with evidence."},
    )
    assert text_two.status_code == 200
    text_provider.clarity_assessment = "needs_work"
    assert client.post(f"/api/submissions/{text_two.json()['id']}/review", headers=auth(token)).status_code == 200

    image = upload_image(client, token)
    image_submission = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "Report image", "work_type": "image", "file_id": image["id"]},
    )
    assert image_submission.status_code == 200
    assert client.post(
        f"/api/submissions/{image_submission.json()['id']}/review",
        headers=auth(token),
    ).status_code == 200

    report = client.get(
        f"/api/reports/daily?date={current_day.isoformat()}",
        headers=auth(token),
    )
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["scope"] == "user"
    assert body["tenant_id"] == user_data["tenant_id"]
    assert (body["total_submissions"], body["completed_reviews"], body["total_revisions"]) == (3, 4, 1)
    assert (body["text"]["submissions"], body["text"]["completed_reviews"], body["text"]["revisions"]) == (2, 3, 1)
    assert body["image"]["submissions"] == 1
    assert body["image"]["completed_reviews"] == 1
    assert body["image"]["revisions"] == 0
    assert body["text"]["improvement_trend"] == {
        "compared_reviews": 3,
        "improved": 1,
        "unchanged": 2,
        "declined": 0,
    }
    assert body["text"]["repeated_issues"] == [{
        "criterion_key": "clarity",
        "criterion_name": "Clarity",
        "rubric_version_id": rubric_version_id,
        "affected_submissions": 2,
        "work_type": "text",
    }]
    assert body["image"]["strengths"][0]["count"] == 1
    assert body["image"]["mistakes"] == []

    empty = client.get("/api/reports/daily?date=2000-01-01", headers=auth(token))
    assert empty.status_code == 200
    assert empty.json()["total_submissions"] == 0
    assert empty.json()["completed_reviews"] == 0
    assert empty.json()["total_revisions"] == 0
    assert empty.json()["text"]["strengths"] == []
    assert empty.json()["image"]["improvement_trend"] == {
        "compared_reviews": 0,
        "improved": 0,
        "unchanged": 0,
        "declined": 0,
    }


def test_daily_report_role_and_tenant_scopes(client, monkeypatch):
    owner_token, owner_data = register_and_login(client)
    admin_token, admin_data = register_and_login(client)
    meka_token, meka_data = register_and_login(client)
    text_provider = FakeReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: text_provider)

    with SessionLocal() as db:
        admin = db.query(User).filter_by(id=admin_data["id"]).one()
        admin.tenant_id = owner_data["tenant_id"]
        membership = db.query(Membership).filter_by(user_id=admin.id).one()
        membership.tenant_id = owner_data["tenant_id"]
        membership.role = RoleName.ADMIN.value
        meka = db.query(Membership).filter_by(user_id=meka_data["id"]).one()
        meka.role = RoleName.MEKANIC.value
        db.commit()

    admin_submission = client.post(
        "/api/submissions",
        headers=auth(admin_token),
        json={"title": "Admin tenant report", "work_type": "text", "content_text": "An admin submission."},
    )
    assert admin_submission.status_code == 200
    assert client.post(
        f"/api/submissions/{admin_submission.json()['id']}/review",
        headers=auth(admin_token),
    ).status_code == 200
    report_date = datetime.now(timezone.utc).date().isoformat()

    user_report = client.get(f"/api/reports/daily?date={report_date}", headers=auth(owner_token))
    assert user_report.status_code == 200
    assert user_report.json()["scope"] == "user"
    assert user_report.json()["total_submissions"] == 0
    admin_report = client.get(f"/api/reports/daily?date={report_date}", headers=auth(admin_token))
    assert admin_report.status_code == 200
    assert admin_report.json()["scope"] == "tenant"
    assert admin_report.json()["total_submissions"] == 1
    assert admin_report.json()["completed_reviews"] == 1

    tenant_headers = {**auth(meka_token), "X-Tenant-ID": str(owner_data["tenant_id"])}
    meka_report = client.get(f"/api/reports/daily?date={report_date}", headers=tenant_headers)
    assert meka_report.status_code == 200
    assert meka_report.json()["scope"] == "tenant"
    assert meka_report.json()["completed_reviews"] == 1

    wrong_tenant = client.get(
        f"/api/reports/daily?date={report_date}",
        headers={**auth(owner_token), "X-Tenant-ID": str(admin_data["tenant_id"])},
    )
    assert wrong_tenant.status_code == 403


def test_monthly_report_calendar_aggregation_and_daily_consistency(client, monkeypatch):
    token, _ = register_and_login(client)
    text_provider = FakeReviewProvider()
    image_provider = FakeImageReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: text_provider)
    monkeypatch.setattr("app.evaluations.create_image_provider", lambda: image_provider)

    text_one = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "February text one", "work_type": "text", "content_text": "Text with evidence for February."},
    )
    assert text_one.status_code == 200
    first_review = client.post(f"/api/submissions/{text_one.json()['id']}/review", headers=auth(token))
    assert first_review.status_code == 200
    revision = client.post(
        f"/api/submissions/{text_one.json()['id']}/revisions",
        headers=auth(token),
        json={"content_text": "A clearer February revision with evidence."},
    )
    assert revision.status_code == 200
    text_provider.clarity_assessment = "met"
    revision_review = client.post(
        f"/api/submissions/{text_one.json()['id']}/revisions/{revision.json()['id']}/review",
        headers=auth(token),
    )
    assert revision_review.status_code == 200

    text_provider.clarity_assessment = "needs_work"
    text_two = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "February text two", "work_type": "text", "content_text": "Second February text with evidence."},
    )
    assert text_two.status_code == 200
    assert client.post(f"/api/submissions/{text_two.json()['id']}/review", headers=auth(token)).status_code == 200

    text_provider.clarity_assessment = "met"
    text_three = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "February text three", "work_type": "text", "content_text": "Third February text with evidence."},
    )
    assert text_three.status_code == 200
    assert client.post(f"/api/submissions/{text_three.json()['id']}/review", headers=auth(token)).status_code == 200

    image_file = upload_image(client, token)
    image = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": "February image", "work_type": "image", "file_id": image_file["id"]},
    )
    assert image.status_code == 200
    assert client.post(f"/api/submissions/{image.json()['id']}/review", headers=auth(token)).status_code == 200

    with SessionLocal() as db:
        february_start = datetime(2024, 2, 1, tzinfo=timezone.utc)
        february_end_day = datetime(2024, 2, 29, 23, 59, 59, tzinfo=timezone.utc)
        text_one_row = db.query(Submission).filter_by(id=text_one.json()["id"]).one()
        text_two_row = db.query(Submission).filter_by(id=text_two.json()["id"]).one()
        text_three_row = db.query(Submission).filter_by(id=text_three.json()["id"]).one()
        image_row = db.query(Submission).filter_by(id=image.json()["id"]).one()
        text_one_row.created_at = february_end_day
        text_two_row.created_at = february_start
        text_three_row.created_at = february_start
        image_row.created_at = february_end_day
        revision_row = db.query(SubmissionRevision).filter_by(id=revision.json()["id"]).one()
        revision_row.created_at = february_end_day
        source_events = db.query(EvaluationEvent).filter(
            EvaluationEvent.submission_id.in_([text_one_row.id, text_two_row.id, text_three_row.id, image_row.id])
        ).all()
        initial_text_event = next(event for event in source_events if event.submission_id == text_one_row.id and event.revision_id is None)
        revised_text_event = next(event for event in source_events if event.submission_id == text_one_row.id and event.revision_id is not None)
        second_text_event = next(event for event in source_events if event.submission_id == text_two_row.id)
        third_text_event = next(event for event in source_events if event.submission_id == text_three_row.id)
        image_event = next(event for event in source_events if event.submission_id == image_row.id)

        def historical_copy(source, created_at, result_json=None):
            return EvaluationEvent(
                tenant_id=source.tenant_id,
                user_id=source.user_id,
                submission_id=source.submission_id,
                revision_id=source.revision_id,
                rubric_version_id=source.rubric_version_id,
                content_sha256=source.content_sha256,
                provider=source.provider,
                model=source.model,
                result_json=result_json if result_json is not None else source.result_json,
                created_at=created_at,
            )

        previous_result = dict(initial_text_event.result_json)
        previous_result["criteria"] = [
            {**finding, "assessment": "needs_work" if finding["criterion_key"] == "clarity" else finding["assessment"]}
            for finding in previous_result["criteria"]
        ]
        alternate_rubric = RubricVersion(
            tenant_id=initial_text_event.tenant_id,
            version="v2-monthly-test",
            work_type="text",
            is_active=False,
            created_by_user_id=initial_text_event.user_id,
        )
        db.add(alternate_rubric)
        db.flush()
        db.add_all([
            RubricCriterion(
                rubric_version_id=alternate_rubric.id,
                criterion_key=criterion.criterion_key,
                name=criterion.name,
                guidance=criterion.guidance,
            )
            for criterion in initial_text_event.rubric_version.criteria
        ])
        alternate_result = dict(third_text_event.result_json)
        alternate_result["criteria"] = [
            {**finding, "assessment": "needs_work" if finding["criterion_key"] == "clarity" else finding["assessment"]}
            for finding in alternate_result["criteria"]
        ]
        db.add_all([
            historical_copy(initial_text_event, datetime(2024, 1, 31, 23, 59, 59, tzinfo=timezone.utc), previous_result),
            historical_copy(initial_text_event, datetime(2024, 2, 1, 0, 0, tzinfo=timezone.utc)),
            historical_copy(revised_text_event, february_end_day),
            historical_copy(second_text_event, datetime(2024, 2, 1, 0, 0, tzinfo=timezone.utc)),
            historical_copy(third_text_event, datetime(2024, 2, 1, 0, 0, tzinfo=timezone.utc)),
            EvaluationEvent(
                tenant_id=third_text_event.tenant_id,
                user_id=third_text_event.user_id,
                submission_id=third_text_event.submission_id,
                rubric_version_id=alternate_rubric.id,
                content_sha256=third_text_event.content_sha256,
                provider=third_text_event.provider,
                model=third_text_event.model,
                result_json=alternate_result,
                created_at=february_end_day,
            ),
            historical_copy(image_event, february_end_day),
            historical_copy(image_event, datetime(2024, 3, 1, 0, 0, tzinfo=timezone.utc)),
        ])
        db.commit()
        text_rubric_version_id = initial_text_event.rubric_version_id

    monthly = client.get("/api/reports/monthly?month=2024-02", headers=auth(token))
    assert monthly.status_code == 200, monthly.text
    body = monthly.json()
    assert body["month"] == "2024-02"
    assert body["scope"] == "user"
    assert (body["total_submissions"], body["completed_reviews"], body["total_revisions"]) == (4, 6, 1)
    assert (body["text"]["submissions"], body["text"]["completed_reviews"], body["text"]["revisions"]) == (3, 5, 1)
    assert (body["image"]["submissions"], body["image"]["completed_reviews"], body["image"]["revisions"]) == (1, 1, 0)
    assert body["text"]["improvement_trend"] == {
        "compared_reviews": 3,
        "improved": 1,
        "unchanged": 2,
        "declined": 0,
    }
    assert body["text"]["repeated_issues"] == [{
        "criterion_key": "clarity",
        "criterion_name": "Clarity",
        "rubric_version_id": text_rubric_version_id,
        "affected_submissions": 2,
        "work_type": "text",
    }]
    assert body["text"]["strengths"][0]["count"] == 5
    assert body["image"]["strengths"][0]["count"] == 1

    daily = client.get("/api/reports/daily?date=2024-02-29", headers=auth(token))
    assert daily.status_code == 200, daily.text
    daily_body = daily.json()
    assert daily_body["completed_reviews"] == 3
    assert daily_body["total_revisions"] == 1
    assert body["completed_reviews"] >= daily_body["completed_reviews"]
    assert body["total_revisions"] >= daily_body["total_revisions"]

    empty = client.get("/api/reports/monthly?month=2024-04", headers=auth(token))
    assert empty.status_code == 200
    assert empty.json()["total_submissions"] == 0
    assert empty.json()["completed_reviews"] == 0
    assert empty.json()["text"]["repeated_issues"] == []
    earliest = client.get("/api/reports/monthly?month=0001-01", headers=auth(token))
    assert earliest.status_code == 200
    assert earliest.json()["text"]["improvement_trend"]["compared_reviews"] == 0
    assert client.get("/api/reports/monthly?month=2024-13", headers=auth(token)).status_code == 422


def test_monthly_report_role_and_tenant_scopes(client, monkeypatch):
    owner_token, owner_data = register_and_login(client)
    admin_token, admin_data = register_and_login(client)
    meka_token, meka_data = register_and_login(client)
    text_provider = FakeReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: text_provider)

    with SessionLocal() as db:
        admin = db.query(User).filter_by(id=admin_data["id"]).one()
        admin.tenant_id = owner_data["tenant_id"]
        admin_membership = db.query(Membership).filter_by(user_id=admin.id).one()
        admin_membership.tenant_id = owner_data["tenant_id"]
        admin_membership.role = RoleName.ADMIN.value
        meka_membership = db.query(Membership).filter_by(user_id=meka_data["id"]).one()
        meka_membership.role = RoleName.MEKANIC.value
        db.commit()

    submission = client.post(
        "/api/submissions",
        headers=auth(admin_token),
        json={"title": "Tenant monthly work", "work_type": "text", "content_text": "Authorized tenant monthly work."},
    )
    assert submission.status_code == 200
    assert client.post(f"/api/submissions/{submission.json()['id']}/review", headers=auth(admin_token)).status_code == 200
    selected_month = datetime.now(timezone.utc).strftime("%Y-%m")

    user_report = client.get(f"/api/reports/monthly?month={selected_month}", headers=auth(owner_token))
    assert user_report.status_code == 200
    assert user_report.json()["scope"] == "user"
    assert user_report.json()["total_submissions"] == 0
    admin_report = client.get(f"/api/reports/monthly?month={selected_month}", headers=auth(admin_token))
    assert admin_report.status_code == 200
    assert admin_report.json()["scope"] == "tenant"
    assert (admin_report.json()["total_submissions"], admin_report.json()["completed_reviews"]) == (1, 1)

    tenant_headers = {**auth(meka_token), "X-Tenant-ID": str(owner_data["tenant_id"])}
    meka_report = client.get(f"/api/reports/monthly?month={selected_month}", headers=tenant_headers)
    assert meka_report.status_code == 200
    assert meka_report.json()["scope"] == "tenant"
    assert meka_report.json()["completed_reviews"] == 1

    wrong_tenant = client.get(
        f"/api/reports/monthly?month={selected_month}",
        headers={**auth(owner_token), "X-Tenant-ID": str(admin_data["tenant_id"])},
    )
    assert wrong_tenant.status_code == 403
    assert client.get("/api/reports/monthly?month=2024-02").status_code == 401


def test_live_groq_image_inference_accepts_jpeg_and_png(client):
    if not settings.GROQ_API_KEY or os.getenv("KALAI_LIVE_VISION_TEST") != "1":
        pytest.skip("Set KALAI_LIVE_VISION_TEST=1 and configure a Groq API key for live inference")
    token, _ = register_and_login(client)
    image_format = os.getenv("KALAI_LIVE_VISION_FORMAT", "PNG").upper()
    assert image_format in {"JPEG", "PNG"}
    filename, content_type = ("live.jpg", "image/jpeg") if image_format == "JPEG" else ("live.png", "image/png")
    content = image_bytes(image_format)
    uploaded = client.post(
        "/api/files/upload",
        headers=auth(token),
        files={"file": (filename, content, content_type)},
    )
    assert uploaded.status_code == 200, uploaded.text
    created = client.post(
        "/api/submissions",
        headers=auth(token),
        json={"title": f"Live {image_format} visual check", "work_type": "image", "file_id": uploaded.json()["id"]},
    )
    assert created.status_code == 200, created.text
    reviewed = client.post(
        f"/api/submissions/{created.json()['id']}/review",
        headers=auth(token),
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()[0]["model"] == settings.GROQ_VISION_MODEL
    assert reviewed.json()[0]["visual_evidence"]


def test_groq_provider_requires_a_key_uses_timeout_and_returns_sanitized_errors(monkeypatch):
    from app.ai_provider import GroqProvider, ProviderError

    with pytest.raises(ProviderError, match="not configured"):
        GroqProvider("", "test-model", 2)

    text = "A short source sentence."
    content = json.dumps({
        "strengths": ["It has a clear subject."],
        "mistakes": [],
        "improvements": ["Add one more detail."],
        "criteria": [{
            "criterion_key": "clarity",
            "assessment": "met",
            "feedback": "The meaning is clear.",
            "evidence": [text],
        }],
        "reference_ids": [],
    })
    captured = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 29, "completion_tokens": 11},
            }

    class Client:
        def __init__(self, *, timeout):
            captured["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def post(self, url, *, headers, json):
            captured.update({"url": url, "headers": headers, "payload": json})
            return Response()

    monkeypatch.setattr("app.ai_provider.httpx.Client", Client)
    provider = GroqProvider("private-test-key", "test-model", 2.5)
    result = provider.review(text, [{"key": "clarity", "name": "Clarity", "guidance": "Be clear."}], [], [])
    assert result.criteria[0].evidence == [text]
    assert provider.usage_records == [{"input_tokens": 29, "output_tokens": 11}]
    assert provider.call_counts["primary_evaluation"] == 1
    assert captured["timeout"] == 2.5
    assert captured["headers"]["Authorization"] == "Bearer private-test-key"
    assert captured["payload"]["response_format"] == {"type": "json_object"}
    assert "private-test-key" not in str(result.model_dump())

    class TimeoutClient(Client):
        def post(self, *_args, **_kwargs):
            import httpx

            captured["timeout_calls"] = captured.get("timeout_calls", 0) + 1
            raise httpx.TimeoutException("provider secret details")

    monkeypatch.setattr("app.ai_provider.httpx.Client", TimeoutClient)
    with pytest.raises(ProviderError) as error:
        provider.review(text, [{"key": "clarity", "name": "Clarity", "guidance": "Be clear."}], [], [])
    assert "provider secret details" not in str(error.value)
    assert captured["timeout_calls"] == 1
    assert provider.call_counts["primary_evaluation"] == 2


def test_groq_vision_provider_uses_validated_json_object_response(monkeypatch):
    from app.ai_provider import GroqVisionProvider

    content = json.dumps({
        "visible_details": [
            {"id": "D1", "region": "center", "detail": "A blue square is visible."},
        ],
        "strengths": [{"text": "The blue square is easy to see.", "evidence_ids": ["D1"]}],
        "mistakes": [],
        "improvements": [{"text": "Move the blue square toward the center.", "evidence_ids": ["D1"]}],
        "criteria": [{
            "criterion_key": "visual",
            "assessment": "met",
            "feedback": "The blue square is easy to see.",
            "evidence_ids": ["D1"],
        }],
    })
    captured = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": content}}]}

    class Client:
        def __init__(self, *, timeout):
            captured["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def post(self, url, *, headers, json):
            captured.update({"url": url, "headers": headers, "payload": json})
            return Response()

    monkeypatch.setattr("app.ai_provider.httpx.Client", Client)
    provider = GroqVisionProvider("private-test-key", "vision-model", 3.5)
    result = provider.review_image(
        b"test-image-bytes",
        "image/png",
        [{"key": "visual", "name": "Visual", "guidance": "Assess visible details."}],
        [],
        [],
    )
    assert result.visible_details[0].detail == "A blue square is visible."
    assert captured["timeout"] == 3.5
    assert captured["payload"]["response_format"] == {"type": "json_object"}
    assert captured["payload"]["messages"][1]["content"][1]["image_url"]["url"].startswith(
        "data:image/png;base64,"
    )


def test_dynamic_task_version_validation_submission_and_evaluation_snapshot(client, monkeypatch):
    token, user_data = register_and_login(client)
    other_token, other_user_data = register_and_login(client)
    with SessionLocal() as db:
        membership = db.query(Membership).filter_by(
            user_id=user_data["id"],
            tenant_id=user_data["tenant_id"],
        ).one()
        membership.role = RoleName.ADMIN.value
        membership.subroles = ["media_buying", "ad_analyst"]
        db.add(Membership(
            user_id=other_user_data["id"],
            tenant_id=user_data["tenant_id"],
            role=RoleName.USER.value,
            subroles=["media_buying"],
        ))
        db.commit()
    headers = auth(token)
    unauthorized = client.post(
        "/api/task-definitions",
        headers=auth(other_token),
        json={"key": "unauthorized-task", "scope": "tenant"},
    )
    assert unauthorized.status_code == 403
    definition_response = client.post(
        "/api/task-definitions",
        headers=headers,
        json={"key": "bug-investigation", "scope": "tenant"},
    )
    assert definition_response.status_code == 200, definition_response.text
    definition = definition_response.json()
    foreign_archive = client.post(
        f"/api/task-definitions/{definition['id']}/archive",
        headers=auth(other_token),
    )
    assert foreign_archive.status_code == 404
    version_payload = {
        "name": "Bug Investigation",
        "description": "Collect reproducible evidence for a software defect.",
        "review_work_types": ["text"],
        "professional_role_ids": ["media_buying"],
        "input_schema": [
            {"key": "application_name", "label": "Application name", "type": "short_text", "required": True},
            {"key": "version", "label": "Version", "type": "short_text", "required": True},
            {"key": "reproduction_steps", "label": "Reproduction steps", "type": "long_text", "required": True},
            {"key": "evidence_file", "label": "Evidence file", "type": "file", "required": True},
        ],
        "prerequisites": [
            {
                "kind": "required_field",
                "field_key": "reproduction_steps",
                "reason": "Reproduction steps are needed to investigate the report.",
                "next_action": "Describe the steps that reproduce the issue.",
            },
        ],
        "expected_deliverables": ["A clear investigation summary."],
        "completion_expectations": ["Explain the observed behavior and evidence."],
    }
    version_response = client.post(
        f"/api/task-definitions/{definition['id']}/versions",
        headers=headers,
        json=version_payload,
    )
    assert version_response.status_code == 200, version_response.text
    draft_version = version_response.json()
    published = client.post(
        f"/api/task-definitions/{definition['id']}/versions/{draft_version['id']}/publish",
        headers=headers,
    )
    assert published.status_code == 200, published.text
    validation = client.post(
        f"/api/task-definitions/{definition['id']}/validate",
        headers=headers,
        json={
            "task_version_id": draft_version["id"],
            "professional_role_id": "media_buying",
            "work_type": "text",
            "input_values": {"application_name": "Kalai"},
        },
    )
    assert validation.status_code == 200, validation.text
    assert not validation.json()["valid"]
    assert any(item["key"] == "version" and item["kind"] == "missing_field" for item in validation.json()["errors"])
    reproduction_errors = [
        item for item in validation.json()["errors"]
        if item["key"] == "reproduction_steps"
    ]
    assert len(reproduction_errors) == 1
    assert reproduction_errors[0]["kind"] == "missing_field"

    incomplete_draft = client.post(
        "/api/submissions",
        headers=headers,
        json={
            "title": "Incomplete issue report",
            "work_type": "text",
            "content_text": "The application does not load.",
            "task_definition_id": definition["id"],
            "task_version_id": draft_version["id"],
            "performing_role_id": "media_buying",
            "task_inputs": {"application_name": "Kalai", "version": "2.2"},
            "save_as_draft": True,
        },
    )
    assert incomplete_draft.status_code == 200, incomplete_draft.text
    assert not incomplete_draft.json()["task_validation"]["valid"]
    review_blocked = client.post(
        f"/api/submissions/{incomplete_draft.json()['id']}/review",
        headers=headers,
    )
    assert review_blocked.status_code == 409
    assert review_blocked.json()["detail"]["code"] == "task_prerequisites_unmet"

    submission_id = incomplete_draft.json()["id"]
    draft_context = client.get(
        f"/api/submissions/{submission_id}/task-inputs",
        headers=headers,
    )
    assert draft_context.status_code == 200, draft_context.text
    assert draft_context.json()["task_version_id"] == draft_version["id"]
    assert draft_context.json()["task_inputs"]["application_name"] == "Kalai"
    assert draft_context.json()["task_inputs"]["version"] == "2.2"
    assert draft_context.json()["task_name"] == "Bug Investigation"

    non_owner_headers = {**auth(other_token), "X-Tenant-ID": str(user_data["tenant_id"])}
    assert client.get(
        f"/api/submissions/{submission_id}/task-inputs",
        headers=non_owner_headers,
    ).status_code == 403
    assert client.put(
        f"/api/submissions/{submission_id}/task-inputs",
        headers=non_owner_headers,
        json={"task_inputs": {"application_name": "Unauthorized"}},
    ).status_code == 403
    assert client.get(
        f"/api/submissions/{submission_id}/task-inputs",
        headers={**headers, "X-Tenant-ID": str(other_user_data["tenant_id"])},
    ).status_code == 403

    updated_payload = {**version_payload, "name": "Bug Investigation v2"}
    next_version = client.post(
        f"/api/task-definitions/{definition['id']}/versions",
        headers=headers,
        json=updated_payload,
    )
    assert next_version.status_code == 200, next_version.text
    assert next_version.json()["id"] != draft_version["id"]
    assert client.post(
        f"/api/task-definitions/{definition['id']}/versions/{next_version.json()['id']}/publish",
        headers=headers,
    ).status_code == 200
    assert client.post(
        f"/api/task-definitions/{definition['id']}/archive",
        headers=headers,
    ).status_code == 200

    partial_update = client.put(
        f"/api/submissions/{submission_id}/task-inputs",
        headers=headers,
        json={"task_inputs": {"application_name": "Kalai Desktop"}},
    )
    assert partial_update.status_code == 200, partial_update.text
    assert partial_update.json()["task_version_id"] == draft_version["id"]
    assert partial_update.json()["task_inputs"] == {
        "application_name": "Kalai Desktop",
        "version": "2.2",
    }
    assert not partial_update.json()["validation"]["valid"]

    foreign_artifact = client.post(
        "/api/files/upload",
        headers=auth(other_token),
        files={"file": ("foreign-evidence.md", b"# Foreign evidence", "text/markdown")},
    )
    assert foreign_artifact.status_code == 200, foreign_artifact.text
    rejected_artifact = client.put(
        f"/api/submissions/{submission_id}/task-inputs",
        headers=headers,
        json={
            "task_inputs": {
                "application_name": "Kalai Desktop",
                "version": "2.4",
                "reproduction_steps": "Open the form, enter a value, then select Save.",
                "evidence_file": foreign_artifact.json()["id"],
            },
        },
    )
    assert rejected_artifact.status_code == 422
    assert rejected_artifact.json()["detail"]["validation"]["blocking_errors"]

    evidence_file = client.post(
        "/api/files/upload",
        headers=headers,
        files={"file": ("investigation.md", b"# Reproduction evidence", "text/markdown")},
    )
    assert evidence_file.status_code == 200, evidence_file.text
    completed_draft = client.put(
        f"/api/submissions/{submission_id}/task-inputs",
        headers=headers,
        json={
            "task_inputs": {
                "application_name": "Kalai Desktop",
                "version": "2.4",
                "reproduction_steps": "Open the form, enter a value, then select Save.",
                "evidence_file": evidence_file.json()["id"],
            },
        },
    )
    assert completed_draft.status_code == 200, completed_draft.text
    assert completed_draft.json()["validation"]["valid"]
    assert completed_draft.json()["task_version_id"] == draft_version["id"]
    assert completed_draft.json()["task_name"] == "Bug Investigation"

    provider = FakeReviewProvider()
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    reviewed = client.post(
        f"/api/submissions/{submission_id}/review",
        headers=headers,
    )
    assert reviewed.status_code == 200, reviewed.text
    assert len(reviewed.json()) == 1
    role_context = next(
        item["professional_role_context"]
        for item in provider.history_patterns
        if "professional_role_context" in item
    )
    assert role_context["evaluation_context"]["task_name"] == "Bug Investigation"
    workflow = client.get(
        f"/api/submissions/{submission_id}/workflow",
        headers=headers,
    )
    assert workflow.status_code == 200, workflow.text
    event = workflow.json()["evaluations"][0]
    assert event["task_snapshot"]["task_version_id"] == draft_version["id"]
    assert event["task_snapshot"]["name"] == "Bug Investigation"
    assert event["task_input_snapshot"]["application_name"] == "Kalai Desktop"
    assert event["task_input_snapshot"]["evidence_file"] == evidence_file.json()["id"]
    assert event["rubric_version"] == "test-media-buying-v1"

    old_history = client.get(
        f"/api/submissions/{submission_id}/workflow",
        headers=headers,
    ).json()["evaluations"][0]
    assert old_history["task_snapshot"]["name"] == "Bug Investigation"
    assert old_history["task_snapshot"]["task_version_id"] == draft_version["id"]
    assert client.put(
        f"/api/task-definitions/{definition['id']}/versions/{draft_version['id']}",
        headers=headers,
        json=version_payload,
    ).status_code == 409
    finalized = client.post(
        f"/api/submissions/{submission_id}/finalize",
        headers=headers,
        json={"revision_id": None},
    )
    assert finalized.status_code == 200, finalized.text
    assert client.put(
        f"/api/submissions/{submission_id}/task-inputs",
        headers=headers,
        json={"task_inputs": {"application_name": "Mutated after finalization"}},
    ).status_code == 409
    finalized_event = client.get(
        f"/api/submissions/{submission_id}/workflow",
        headers=headers,
    ).json()["evaluations"][0]
    assert finalized_event["task_input_snapshot"] == event["task_input_snapshot"]


def test_dynamic_copywriter_task_uses_generic_evaluator(client, monkeypatch):
    token, user_data = register_and_login(client)
    with SessionLocal() as db:
        membership = db.query(Membership).filter_by(
            user_id=user_data["id"],
            tenant_id=user_data["tenant_id"],
        ).one()
        membership.role = RoleName.ADMIN.value
        membership.subroles = ["copywriter"]
        db.add(RubricVersion(
            tenant_id=user_data["tenant_id"],
            version="waterproof-claim-test",
            work_type="text",
            subrole="copywriter",
            evaluation_type="general",
            is_active=True,
            criteria=[
                RubricCriterion(
                    criterion_key="product_claim",
                    name="Product waterproof claim accuracy",
                    guidance="Verify factual product claims against authoritative references.",
                ),
            ],
        ))
        db.commit()
    headers = auth(token)
    product = client.post(
        "/api/products",
        headers=headers,
        json={"name": "Trail Pack", "brand": "North Peak", "attributes": {"use": "hiking"}},
    )
    assert product.status_code == 200, product.text
    approved_reference = client.post(
        "/api/references",
        headers=headers,
        json={
            "slug": "dynamic-task-brand-guidance",
            "title": "Dynamic task brand guidance",
            "markdown_content": "The product is made from breathable cotton.",
            "subrole": "copywriter",
            "category": "campaign_compliance",
            "brand": "North Peak",
            "approval_status": "approved",
        },
    )
    assert approved_reference.status_code == 200, approved_reference.text
    definition = client.post(
        "/api/task-definitions",
        headers=headers,
        json={"key": "dynamic-advertisement-copy", "scope": "tenant"},
    )
    assert definition.status_code == 200, definition.text
    version = client.post(
        f"/api/task-definitions/{definition.json()['id']}/versions",
        headers=headers,
        json={
            "name": "Advertisement Copy",
            "description": "Write advertisement copy for the configured campaign.",
            "review_work_types": ["text"],
            "professional_role_ids": ["copywriter"],
            "expected_deliverables": ["A concise advertisement copy."],
            "completion_expectations": [
                "State the intended audience and support factual claims.",
            ],
            "input_schema": [
                {
                    "key": "target_audience",
                    "label": "Target audience",
                    "description": "Describe the intended people who will read the campaign.",
                    "type": "short_text",
                    "required": True,
                },
                {
                    "key": "brand",
                    "label": "Brand",
                    "description": "Choose a brand owned by this tenant.",
                    "type": "brand",
                    "required": True,
                },
                {
                    "key": "task_type",
                    "label": "Task type",
                    "description": "Identify the dynamic copywriting format.",
                    "type": "short_text",
                },
                {
                    "key": "platform",
                    "label": "Platform",
                    "description": "Name the intended publication platform.",
                    "type": "short_text",
                },
                {
                    "key": "task_objective",
                    "label": "Objective",
                    "description": "State the campaign objective.",
                    "type": "short_text",
                },
                {
                    "key": "campaign_reference",
                    "label": "Campaign reference",
                    "description": "An unrelated dynamic field that must remain available.",
                    "type": "short_text",
                },
                {
                    "key": "supporting_document",
                    "label": "Supporting document",
                    "description": "Optional authorized Markdown supporting material.",
                    "type": "file",
                },
                {
                    "key": "large_attachment",
                    "label": "Large attachment",
                    "description": "Oversized Markdown remains metadata-only.",
                    "type": "file",
                },
                {
                    "key": "supporting_image",
                    "label": "Supporting image",
                    "description": "Visual content is not inferred from attachment metadata.",
                    "type": "file",
                },
            ],
            "references": [{
                "reference_id": approved_reference.json()["id"],
                "reference_version": approved_reference.json()["version"],
                "is_required": True,
            }],
        },
    )
    assert version.status_code == 200, version.text
    published = client.post(
        f"/api/task-definitions/{definition.json()['id']}/versions/{version.json()['id']}/publish",
        headers=headers,
    )
    assert published.status_code == 200, published.text

    provider = FakeReviewProvider()
    provider.delay_seconds = 0.02
    provider.report_usage = True
    verification_calls = []

    def verify_evidence_batch(findings, references, *, text_context=None):
        time.sleep(provider.delay_seconds)
        provider.usage_records.append({"input_tokens": 17, "output_tokens": 8})
        verification_calls.append({"findings": findings, "references": references, "text_context": text_context})
        reference = references[0]
        chunk = reference["chunks"][0]
        return {
            "results": [{
                "finding_id": findings[0]["finding_id"],
                "status": "unsupported",
                "explanation": "Breathable cotton does not establish waterproofing.",
                "citations": [{
                    "reference_id": reference["id"],
                    "version": reference["version"],
                    "chunk_id": chunk["chunk_id"],
                    "quote": "The product is made from breathable cotton.",
                }],
            }],
        }

    provider.verify_evidence_batch = verify_evidence_batch
    monkeypatch.setattr("app.evaluations.create_provider", lambda: provider)
    monkeypatch.setattr(settings, "SEMANTIC_EVIDENCE_VERIFICATION_ENABLED", True)
    from app.reference_retrieval import retrieve_reference_chunks as real_retrieve_reference_chunks

    retrieval_queries = []

    def capture_retrieval(*args, **kwargs):
        retrieval_queries.append(kwargs["query_text"])
        return real_retrieve_reference_chunks(*args, **kwargs)

    monkeypatch.setattr("app.adaptive_retrieval.retrieve_reference_chunks", capture_retrieval)
    monkeypatch.setattr(
        "app.intelligence.evaluate_copywriting",
        lambda *args, **kwargs: pytest.fail("Dynamic tasks must use the generic evaluator."),
    )
    supporting_file = client.post(
        "/api/files/upload",
        headers=headers,
        files={
            "file": (
                "campaign-notes.md",
                b"Keep the message practical for outdoor audiences.",
                "text/markdown",
            ),
        },
    )
    assert supporting_file.status_code == 200, supporting_file.text
    oversized_file = client.post(
        "/api/files/upload",
        headers=headers,
        files={
            "file": (
                "oversized-notes.md",
                b"# Large reference\n" + b"x" * 40001,
                "text/markdown",
            ),
        },
    )
    assert oversized_file.status_code == 200, oversized_file.text
    supporting_image = upload_image(client, token, "supporting-image.png")
    submission = client.post(
        "/api/submissions",
        headers=headers,
        json={
            "title": "Summer campaign advertisement",
            "work_type": "text",
            "content_text": "The product is waterproof.",
            "task_definition_id": definition.json()["id"],
            "task_version_id": version.json()["id"],
            "performing_role_id": "copywriter",
            "task_inputs": {
                "target_audience": "Outdoor enthusiasts",
                "brand": "North Peak",
                "task_type": "social_caption",
                "platform": "Instagram",
                "task_objective": "Introduce the Trail Pack to outdoor audiences.",
                "campaign_reference": "campaign-204",
                "supporting_document": supporting_file.json()["id"],
                "large_attachment": oversized_file.json()["id"],
                "supporting_image": supporting_image["id"],
            },
        },
    )
    assert submission.status_code == 200, submission.text
    assert submission.json()["metadata_json"].get("role_context") is None
    reviewed = client.post(
        f"/api/submissions/{submission.json()['id']}/review",
        headers=headers,
    )
    assert reviewed.status_code == 200, reviewed.text
    assert len(provider.review_calls) == 1
    assert len(verification_calls) == 1
    semantic_context = verification_calls[0]["text_context"]
    assert semantic_context["submission_text"] == "The product is waterproof."
    assert semantic_context["employee_citation_requirement"] is None
    assert semantic_context["deliverables"] and semantic_context["completion_expectations"]
    assert verification_calls[0]["findings"][0]["finding"] and "waterproof" in (
        verification_calls[0]["findings"][0]["finding"].lower()
    )
    assert "The product is made from breathable cotton." in (
        verification_calls[0]["references"][0]["chunks"][0]["text"]
    )
    assert retrieval_queries
    assert any(
        "campaign_reference" in query
        and "unrelated dynamic field" in query
        and "campaign-204" in query
        for query in retrieval_queries
    )
    assert any(
        "Keep the message practical for outdoor audiences." in query
        for query in retrieval_queries
    )
    assert any("campaign compliance" in query for query in retrieval_queries)
    assert not any("supporting-image.png" in query for query in retrieval_queries)
    provider_role_context = next(
        item["professional_role_context"]
        for item in provider.review_calls[0]["history_patterns"]
        if "professional_role_context" in item
    )
    evaluation_context = provider_role_context["evaluation_context"]
    assert evaluation_context["task_schema"][0]["description"] == (
        "Describe the intended people who will read the campaign."
    )
    needs_by_id = {
        item["id"]: item for item in evaluation_context["evidence_needs"]
    }
    deliverable_coverage = [
        item for item in evaluation_context["evidence_need_coverage"]
        if needs_by_id[item["need_id"]]["source_type"] in {
            "expected_deliverable",
            "completion_expectation",
        }
    ]
    assert len(deliverable_coverage) == 2
    assert all(
        needs_by_id[item["need_id"]]["submission_information_provided"]
        and item["coverage_status"] != "missing_submission_information"
        for item in deliverable_coverage
    )
    assert evaluation_context["typed_inputs"] == {
        "target_audience": "Outdoor enthusiasts",
        "brand": "North Peak",
        "task_type": "social_caption",
        "platform": "Instagram",
        "task_objective": "Introduce the Trail Pack to outdoor audiences.",
        "campaign_reference": "campaign-204",
        "supporting_document": supporting_file.json()["id"],
        "large_attachment": oversized_file.json()["id"],
        "supporting_image": supporting_image["id"],
    }
    assert evaluation_context["performing_role_id"] == "copywriter"
    assert evaluation_context["brand_context"]["brand"] == "North Peak"
    assert evaluation_context["rubric"]["criteria"] == provider.review_calls[0]["criteria"]
    assert evaluation_context["primary_artifact"]["modality"] == "text"
    assert evaluation_context["primary_artifact"]["sha256"] == hashlib.sha256(
        b"The product is waterproof."
    ).hexdigest()
    supporting_context = evaluation_context["supporting_artifacts"][0]
    assert supporting_context["content"] == "Keep the message practical for outdoor audiences."
    oversized_context = evaluation_context["supporting_artifacts"][1]
    assert oversized_context["content"] is None
    assert oversized_context["content_truncated"] is True
    supporting_image_context = evaluation_context["supporting_artifacts"][2]
    assert supporting_image_context["modality"] == "image"
    assert supporting_image_context["visual_content_evaluated"] is False
    assert supporting_image_context["filename"] == "supporting-image.png"
    assert evaluation_context["evidence_needs"]
    assert len({
        item["id"] for item in evaluation_context["evidence_needs"]
    }) == len(evaluation_context["evidence_needs"])
    image_need = next(
        item for item in evaluation_context["evidence_needs"]
        if item["source_type"] == "supporting_image"
    )
    assert image_need["retrieval_query"] == ""
    image_coverage = next(
        item for item in evaluation_context["evidence_need_coverage"]
        if item["need_id"] == image_need["id"]
    )
    assert image_coverage["coverage_status"] == "not_required"
    assert evaluation_context["evidence_need_query_limit"] == 12
    assert evaluation_context["evidence_need_queries_used"] <= 12
    assert evaluation_context["evidence_need_query_calls"] <= 13
    criterion_coverage = next(
        item for item in evaluation_context["evidence_need_coverage"]
        if "product_claim" in item["rubric_criterion_ids"]
    )
    assert criterion_coverage["coverage_status"] in {
        "retrieved",
        "missing_authoritative_knowledge",
    }
    assert evaluation_context["context_budget"]["provider_supporting_content_chars"] == len(
        supporting_context["content"]
    )
    assert evaluation_context["context_budget"]["provider_primary_text_chars"] == len(
        "The product is waterproof."
    )
    assert evaluation_context["context_budget"]["provider_supporting_content_truncated"] is True
    assert evaluation_context["context_budget"]["retrieval_task_context_chars"] <= (
        evaluation_context["context_budget"]["retrieval_task_context_max_chars"]
    )
    assert evaluation_context["context_budget"]["retrieval_task_context_truncated"] is False
    assert provider.review_calls[0]["references"]
    supplied_reference = provider.review_calls[0]["references"][0]
    assert supplied_reference["id"] == approved_reference.json()["id"]
    retrieved_locator = evaluation_context["retrieved_evidence"][0]
    assert retrieved_locator["reference_id"] == supplied_reference["id"]
    assert retrieved_locator["version"] == approved_reference.json()["version"]
    assert retrieved_locator["category"] == "campaign_compliance"
    assert retrieved_locator["chunk_ids"]
    assert retrieved_locator["excerpts"] == []
    assert all(
        not reference["excerpts"]
        for coverage in evaluation_context["evidence_need_coverage"]
        for reference in coverage["retrieved_references"]
    )
    workflow = client.get(
        f"/api/submissions/{submission.json()['id']}/workflow",
        headers=headers,
    )
    assert workflow.status_code == 200, workflow.text
    evaluation_result = workflow.json()["evaluations"][0]["result"]
    assert evaluation_result["criteria"][0]["assessment"] == "not_assessable"
    assert evaluation_result["sufficiency"]["state"] != "sufficient"
    unsupported_guidance = next(
        item for item in evaluation_result["guidance"]
        if item["rubric_criterion_ids"] == ["product_claim"]
    )
    assert unsupported_guidance["finding_type"] == "unresolved"
    assert unsupported_guidance["locator_validation_state"] == "valid"
    assert unsupported_guidance["semantic_support_state"] == "unsupported"
    assert unsupported_guidance["supporting_reference_evidence"] == [
        "The product is made from breathable cotton."
    ]
    citation = unsupported_guidance["supporting_reference_locators"][0]
    assert citation["reference_id"] == approved_reference.json()["id"]
    assert citation["version"] == approved_reference.json()["version"]
    assert citation["chunk_id"] == verification_calls[0]["references"][0]["chunks"][0]["chunk_id"]
    metrics = evaluation_result["instrumentation"]
    assert metrics["inference_call_count"] == 2
    assert metrics["primary_evaluation_calls"] == 1
    assert metrics["semantic_verification_calls"] == 1
    assert metrics["primary_provider_evaluation_ms"] >= 15
    assert metrics["semantic_verification_ms"] >= 15
    assert metrics["end_to_end_ms"] > 0
    assert metrics["input_tokens"] == 140
    assert metrics["output_tokens"] == 53
    assert metrics["estimated_cost"] is None
    assert metrics["estimated_cost_unavailable_reason"] == "reliable_model_pricing_unavailable"
    assert metrics["stage_status"]["primary_provider_evaluation"]["status"] == "executed"
    assert metrics["stage_status"]["semantic_verification"]["status"] == "executed"
    assert metrics["stage_status"]["context_resolution"]["status"] == "executed"
    assert metrics["stage_status"]["prerequisite_validation"]["status"] == "executed"
    assert metrics["stage_status"]["supporting_artifact_processing"]["status"] == "executed"
    assert metrics["stage_status"]["evidence_plan_generation"]["status"] == "executed"
    assert metrics["stage_status"]["adaptive_retrieval"]["status"] == "executed"
    assert metrics["stage_status"]["deterministic_evidence_validation"]["status"] == "executed"
    assert metrics["stage_status"]["final_guidance_assembly"]["status"] == "executed"
    snapshot = workflow.json()["evaluations"][0]["evaluation_context_snapshot"]
    assert snapshot["contract_version"] == "phase4-evaluation-context-v2"
    assert snapshot["model"] == {"provider": "test-provider", "model": "test-model"}
    assert snapshot["context_budget"]["semantic_verification_findings_limit"] == 10
    assert snapshot["context_budget"]["semantic_verification_reference_limit"] == 5
    assert snapshot["context_budget"]["retrieval_termination"] in {
        "all_planned_queries_attempted",
        "retry_limit_reached",
    }
    assert snapshot["typed_inputs"] == evaluation_context["typed_inputs"]
    assert snapshot["task_schema"] == evaluation_context["task_schema"]
    assert snapshot["supporting_artifacts"] == evaluation_context["supporting_artifacts"]
    assert snapshot["retrieved_evidence"][0]["reference_id"] == retrieved_locator["reference_id"]
    assert snapshot["retrieved_evidence"][0]["excerpts"] == [
        supplied_reference["markdown_excerpt"]
    ]
    assert snapshot["semantic_verification_snapshot"]["input"] == {"findings": [
        {key: item[key] for key in ("finding_id", "reference_ids", "allowed_chunks", "source_evidence_valid") if key in item}
        for item in verification_calls[0]["findings"]
    ]}
    assert snapshot["semantic_verification_snapshot"]["results"]["criterion:product_claim"][
        "semantic_support_state"
    ] == "unsupported"
    assert snapshot["evidence_validation_results"]["findings"][0][
        "locator_validation_state"
    ] == "valid"
    assert snapshot["supporting_artifacts"][0]["artifact_id"] == supporting_file.json()["id"]
    assert snapshot["supporting_artifacts"][0]["sha256"] == hashlib.sha256(
        b"Keep the message practical for outdoor audiences."
    ).hexdigest()
    assert snapshot["supporting_artifacts"][0]["evaluated_content_status"] == "evaluated"
    assert snapshot["supporting_artifacts"][1]["evaluated_content_status"] == "truncated"
    assert snapshot["supporting_artifacts"][1]["content"] is None
    assert snapshot["supporting_artifacts"][2]["evaluated_content_status"] == "not_evaluated"
    assert snapshot["supporting_artifacts"][2]["visual_content_evaluated"] is False
    assert snapshot["primary_artifact"]["evaluated_content_status"] == "evaluated"
    assert workflow.json()["evaluations"][0]["instrumentation_snapshot"] == metrics
    assert snapshot["retrieved_evidence"][0]["excerpts"] == [
        provider.review_calls[0]["references"][0]["markdown_excerpt"]
    ]

    original_response = workflow.json()["evaluations"][0]
    revision = client.post(
        f"/api/submissions/{submission.json()['id']}/revisions",
        headers=headers,
        json={"content_text": "A later, distinct revision."},
    )
    assert revision.status_code == 200, revision.text
    from app.models import (
        ProfessionalResponsibilityVersion,
        ProfessionalRole,
        ReferenceDocument,
        TaskDefinitionVersion,
    )

    with SessionLocal() as db:
        role = db.query(ProfessionalRole).filter_by(
            id=snapshot["performing_role_id"],
        ).one()
        role.name = "Changed role name"
        role.responsibilities = "Changed role responsibilities"
        task_version = db.query(TaskDefinitionVersion).filter_by(
            id=snapshot["task_version_id"],
        ).one()
        task_version.name = "Changed task name"
        task_version.description = "Changed task description"
        rubric_id = snapshot["rubric"]["rubric_version_id"]
        rubric = db.query(RubricVersion).filter_by(id=rubric_id).one()
        rubric.version = "changed-rubric-version"
        rubric.criteria[0].guidance = "Changed rubric guidance"
        reference_id = snapshot["retrieved_evidence"][0]["reference_id"]
        reference_document = db.query(ReferenceDocument).filter_by(id=reference_id).one()
        reference_document.title = "Changed reference title"
        reference_document.version += 1
        reference_document.markdown_content = "Changed private reference body"
        for responsibility in snapshot["responsibilities"]:
            responsibility_version = db.query(ProfessionalResponsibilityVersion).filter_by(
                responsibility_id=responsibility["id"],
                version=responsibility["version"],
            ).first()
            if responsibility_version is not None:
                responsibility_version.title = "Changed responsibility title"
        db.commit()

    historical_workflow = client.get(
        f"/api/submissions/{submission.json()['id']}/workflow",
        headers=headers,
    )
    assert historical_workflow.status_code == 200
    historical_evaluation = historical_workflow.json()["evaluations"][0]
    assert historical_evaluation["evaluation_context_snapshot"] == snapshot
    assert historical_evaluation["result"] == original_response["result"]
    assert historical_evaluation["task_snapshot"] == original_response["task_snapshot"]
    assert historical_evaluation["responsibility_snapshot"] == original_response["responsibility_snapshot"]
    assert historical_evaluation["reference_snapshot"] == original_response["reference_snapshot"]
    assert historical_evaluation["rubric_version"] == original_response["rubric_version"]
    assert historical_evaluation["revision_id"] is None


def test_dynamic_task_context_pins_exact_references_in_retrieval_plan():
    from app.adaptive_retrieval import build_retrieval_plan

    plan = build_retrieval_plan(
        tenant_id=51,
        subrole="media_buying",
        submission_text="Review the packaging seal.",
        context={
            "dynamic_task_context": {
                "name": "Packaging Inspection",
                "description": "Check the seal and packaging condition.",
                "inputs": {"batch_number": "LOT-5531"},
                "expected_deliverables": ["Inspection report"],
                "references": [
                    {"reference_id": 41, "version": 3, "required": True, "available": True},
                    {"reference_id": 42, "version": 2, "required": True, "available": False, "status": "stale"},
                ],
            },
        },
    )

    assert [(item.reference_id, item.version, item.required) for item in plan.task_references] == [
        (41, 3, True),
    ]
    assert plan.unavailable_task_references == ((42, 2, "stale", True),)
    assert "Packaging Inspection" in plan.task_reference_query
    assert "LOT-5531" in plan.task_reference_query
