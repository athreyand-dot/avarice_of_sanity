"""Drive Kalai's authenticated submission, upload and formal review endpoints."""

from __future__ import annotations

import hashlib
import io
import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from .quota import GroqTransport, QuotaStop, RequestTooLarge


def render_image(spec: dict) -> bytes:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (spec["width"], spec["height"]), spec["background"])
    draw = ImageDraw.Draw(image)
    x, y = {"top_left": (60, 60), "center": (150, 150), "bottom_right": (240, 240)}[spec["region"]]
    box = (x - 34, y - 34, x + 34, y + 34)
    color = spec["color"]
    if spec["shape"] == "circle":
        draw.ellipse(box, fill=color)
    elif spec["shape"] == "square":
        draw.rectangle(box, fill=color)
    else:
        draw.polygon([(x, y - 34), (x - 34, y + 34), (x + 34, y + 34)], fill=color)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def seed_case(db, case: dict, manifest: dict) -> dict:
    from app.models import (
        AuthSession, BehavioralMemory, Membership, Product, ProfessionalRole, ReferenceDocument,
        ReferenceProduct, RubricCriterion, RubricVersion, TaskDefinition, TaskDefinitionVersion,
        TaskVersionRole, TaskVersionRubric, Tenant, User,
    )
    from app.reference_embeddings import index_reference_document
    from app.security import create_access_token

    db.add_all([
        Tenant(id=1, slug=case["tenant"], name="Kalai Synthetic Review"),
        Tenant(id=2, slug="foreign-fixture", name="Separate Synthetic Tenant"),
    ])
    db.flush()
    for id in (1, 2):
        db.add(User(id=id, tenant_id=id, email=f"review-{id}@example.invalid",
                    username=f"review-case-{id}", password_hash="local-test-no-login"))
    db.add_all([
        Product(id=1, tenant_id=1, name=case["product"], brand=case["brand"]),
        Product(id=2, tenant_id=1, name=f"Alternate {case['product']}", brand=case["brand"]),
        Product(id=3, tenant_id=2, name=case["product"], brand=case["brand"]),
        Product(id=4, tenant_id=1, name="Alternate brand specimen", brand="Alternate Fixture Brand"),
    ])
    role_id = "eval-" + case["subrole"].lower().replace(" ", "-")
    db.add(ProfessionalRole(
        id=role_id, tenant_id=1, name=case["subrole"], scope="tenant", evaluator_type="general",
        responsibilities=f"Review {case['deliverable']} using approved references and concrete evidence.",
    ))
    db.flush()
    db.add_all([
        Membership(user_id=1, tenant_id=1, role="user", subroles=[role_id]),
        Membership(user_id=2, tenant_id=2, role="user", subroles=["unassigned"]),
    ])
    headers = {}
    for id in (1, 2):
        jti = secrets.token_hex(16)
        duration = timedelta(hours=2)
        db.add(AuthSession(user_id=id, jti=jti, expires_at=datetime.now(timezone.utc) + duration))
        headers[id] = {"Authorization": f"Bearer {create_access_token(str(id), duration, jti=jti)}"}

    task_id = f"eval-{case['task']}"
    db.add(TaskDefinition(id=task_id, tenant_id=1, key=case["task"], scope="tenant"))
    rubric = RubricVersion(
        tenant_id=1, version=manifest["rubric_version"], work_type=case["work_type"], subrole=role_id,
        criteria=[RubricCriterion(
            criterion_key=manifest["criterion"], name="Review focus", guidance=case["objective"], weight=100,
        )],
    )
    old_rubric = RubricVersion(
        tenant_id=1, version="evaluation-v1", work_type=case["work_type"], subrole=role_id, is_active=False,
        criteria=[RubricCriterion(criterion_key="old_focus", name="Archived focus", guidance="Archived")],
    )
    db.add_all([old_rubric, rubric])
    db.flush()
    version = TaskDefinitionVersion(
        task_definition_id=task_id, version=1, name=case["task"].replace("-", " ").title(),
        description=f"Review {case['deliverable']}. {case['objective']}",
        expected_deliverables_json=[case["deliverable"]],
        input_schema_json=[
            {"key": "brand", "label": "Brand", "type": "brand", "required": True},
            {"key": "product_id", "label": "Product", "type": "product", "required": True},
            {"key": "task_type", "label": "Task type", "type": "short_text", "required": True},
        ],
        review_work_types_json=[case["work_type"]], is_current=True, is_published=True,
    )
    db.add(version)
    db.flush()
    db.add_all([
        TaskVersionRole(task_version_id=version.id, professional_role_id=role_id),
        TaskVersionRubric(task_version_id=version.id, professional_role_id=role_id,
                          work_type=case["work_type"], selection_mode="pinned", rubric_version_id=rubric.id),
    ])

    for ref in case["references"]:
        tenant = 2 if ref["scope"] == "foreign" else 1
        ref_id = ref["id"]
        document = ReferenceDocument(
            id=ref_id, tenant_id=tenant, slug=f"review-fixture-{ref_id}",
            title=ref["title"], markdown_content=ref["previous"] or ref["text"],
            category=ref["category"], brand=case["brand"], subrole="all",
            approval_status=ref["status"], version=ref["version"] - bool(ref["previous"]),
            created_by_user_id=tenant, updated_by_user_id=tenant,
        )
        db.add(document)
        db.flush()
        if ref["category"] == "product_truth":
            product = 3 if tenant == 2 else (2 if ref["scope"] == "other-product" else 1)
            db.add(ReferenceProduct(tenant_id=tenant, reference_id=ref_id, product_id=product))
        if ref["status"] == "approved":
            index_reference_document(db, document)
        if ref["previous"]:
            document.version_history_json = [{
                "version": document.version, "markdown_content": ref["previous"],
                "approval_status": ref["status"], "title": ref["title"],
            }]
            document.version = ref["version"]
            document.markdown_content = ref["text"]
            index_reference_document(db, document)

    if case.get("history"):
        db.add(BehavioralMemory(
            tenant_id=1, user_id=1, subrole=role_id, evaluation_count=4,
            patterns_json=[{"criterion_key": manifest["criterion"], "count": 3, "text": case["history"]}],
        ))
    db.commit()
    return {"headers": headers, "task_id": task_id, "task_version_id": version.id, "role_id": role_id}


def offline_response(request: httpx.Request) -> httpx.Response:
    """Exercise provider parsing without asserting or simulating review quality."""
    payload = json.loads(request.content)
    user_content = payload["messages"][-1]["content"]
    visual = isinstance(user_content, list)
    if visual:
        user_content = next(item["text"] for item in user_content if item["type"] == "text")
    supplied = json.loads(user_content)
    if "findings" in supplied:
        results = []
        for finding in supplied["findings"]:
            reference = next((item for item in supplied["references"] if item["id"] in finding["reference_ids"]), None)
            citations = []
            if reference and reference["chunks"]:
                chunk = reference["chunks"][0]
                citations.append({"reference_id": reference["id"], "version": reference["version"],
                                  "chunk_id": chunk["chunk_id"], "quote": chunk["text"].splitlines()[0]})
            results.append({
                "finding_id": finding["finding_id"], "status": "supported" if citations else "inconclusive",
                "explanation": "This is an offline response fixture.", "citations": citations,
            })
        response = {"results": results}
    else:
        evidence = [{"id": "detail", "region": "whole_image", "detail": "Offline image fixture."}]
        item = {"text": "Review the associated fixture.", "evidence_ids": ["detail"]}
        quote = supplied.get("submission_text", "").split(".")[0] if supplied["references"] and not visual else ""
        response = {
            "strengths": [item] if visual else ["The draft is present."],
            "mistakes": [],
            "improvements": [item] if visual else ["Review the associated fixture."],
            "reference_ids": [reference["id"] for reference in supplied["references"][:1]],
            "criteria": [{
                "criterion_key": criterion["key"], "assessment": "partial" if quote else "not_assessable",
                "feedback": "Check the product evidence in the fixture.",
                "evidence_ids" if visual else "evidence": [quote] if quote else [],
            } for criterion in supplied["criteria"]],
        }
        if visual:
            response["visible_details"] = evidence
    return httpx.Response(200, json={
        "choices": [{"message": {"content": json.dumps(response)}, "finish_reason": "stop"}],
    })


def summarize_trace(trace: dict, total_ms: float, retrieval: dict, live: bool) -> dict:
    sent = [attempt for call in trace["calls"] for attempt in call["attempts"]]
    usage = [attempt["usage"] for attempt in sent if attempt.get("usage") is not None]
    complete_usage = live and all(attempt.get("usage") is not None for attempt in sent)
    provider_ms = sum(row["duration_ms"] for row in sent)
    throttling_ms = trace["throttling_ms"]
    quota_wait_ms = trace.get("quota_wait_ms", 0)
    return {
        "total_ms": round(total_ms, 3),
        "application_ms": round(max(0, total_ms - throttling_ms), 3),
        "application_only_ms": round(max(0, total_ms - throttling_ms - provider_ms), 3),
        "retrieval_ms": retrieval.get("adaptive_retrieval_ms"),
        "inference_ms": round(provider_ms, 3) if live and sent else None,
        "throttling_ms": round(throttling_ms, 3),
        "quota_wait_ms": round(quota_wait_ms, 3),
        "retry_backoff_ms": round(max(0, throttling_ms - quota_wait_ms), 3),
        "queue_ms": 0,
        "retrieval_attempts": len(retrieval["attempts"]) if "attempts" in retrieval else None,
        "api_calls": len(sent) if live else 0,
        "mock_calls": len(sent) if not live else 0,
        "input_tokens": sum(item["input_tokens"] for item in usage) if complete_usage else None,
        "output_tokens": sum(item["output_tokens"] for item in usage) if complete_usage else None,
        "total_tokens": sum(item["input_tokens"] + item["output_tokens"] for item in usage) if complete_usage else None,
        "observed_input_tokens": sum(item["input_tokens"] for item in usage),
        "observed_output_tokens": sum(item["output_tokens"] for item in usage),
        "usage_attempts_reported": len(usage),
        "rate_limit_errors": sum(attempt["status"] == 429 for attempt in sent),
        "retries": sum(attempt["retry"] > 0 for attempt in sent),
        "remaining_quota": next((attempt["rate_headers"] for attempt in reversed(sent) if attempt.get("rate_headers")), {}),
        "models": sorted({call["model"] for call in trace["calls"]}),
    }


def execute_case(case: dict, manifest: dict, scratch: Path, quota: dict, ledger=None, *,
                 fixture_response=None, seed=seed_case, drive=None, validation_transport=None) -> dict:
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.exc import SQLAlchemyError
    from app import ai_provider, evaluations
    from app.database import Base, create_database_engine, get_db
    from app.main import app
    from app.models import EvaluationEvent
    from app.visual_grounding import AUDIT_KEY

    live = ledger is not None
    if live and fixture_response is not None:
        raise ValueError("Fixture transport is only available offline.")
    if validation_transport is not None and fixture_response is not None:
        raise ValueError("Select one validation transport.")
    engine = create_database_engine(f"sqlite:///{(scratch / 'case.db').as_posix()}")
    session = sessionmaker(bind=engine, autoflush=False)
    trace = {"calls": [], "throttling_ms": 0.0}
    captured = {"retrieved_references": [], "retrieval": {}}
    original_select = evaluations._select_references_with_diagnostics

    def select_with_observation(*args, **kwargs):
        refs, diagnostics = original_select(*args, **kwargs)
        captured.update(retrieved_references=[
            {key: item[key] for key in (
                "id", "version", "title", "category", "relevance_score", "search_type", "chunks",
            )}
            for item in refs
        ], retrieval=diagnostics)
        return refs, diagnostics

    def db_dependency():
        with session() as db:
            yield db

    def provider_client(**kwargs):
        if validation_transport is not None:
            transport = validation_transport(ledger, quota, trace)
        else:
            delegate = (httpx.HTTPTransport(trust_env=False, retries=0) if live
                        else httpx.MockTransport(fixture_response or offline_response))
            transport = GroqTransport(delegate, ledger, quota, trace)
        return httpx.Client(
            transport=transport,
            trust_env=False,
            follow_redirects=False,
            **kwargs,
        )

    actual = {"http": {}, "review": None, "submission": None, "checks": {}}
    started = None
    try:
        Base.metadata.create_all(engine)
        with session() as db:
            setup = seed(db, case, manifest)

        # TestClient without lifespan uses the disposable schema above and avoids
        # normal startup provisioning. All route dependencies still run.
        with (
            patch.dict(app.dependency_overrides, {get_db: db_dependency}),
            patch.object(ai_provider, "httpx", SimpleNamespace(Client=provider_client, HTTPError=httpx.HTTPError)),
            patch.object(evaluations, "_select_references_with_diagnostics", select_with_observation),
        ):
            client = TestClient(app)
            try:
                started = time.perf_counter()
                (drive or drive_endpoints)(client, case, setup, manifest, actual)
            except RequestTooLarge as exc:
                actual["interrupted"] = str(exc)
                actual["quota_status"] = "request_exceeds_model_limit"
            except QuotaStop as exc:
                actual["interrupted"] = str(exc)
            except SQLAlchemyError:
                if not actual["http"].get("submission") or not trace["calls"]:
                    raise
                actual["application_error"] = "persistence_failure"
                actual["http"]["review"] = 500
            except KeyboardInterrupt:
                actual["interrupted"] = "Execution was interrupted. Resume to retry the unfinished case."
            finally:
                client.close()
        if actual.get("submission"):
            with session() as db:
                events = {item.id: item for item in db.query(EvaluationEvent).filter_by(
                    submission_id=actual["submission"]["id"], tenant_id=actual["submission"]["tenant_id"],
                )}
                delivered_ids = {item["id"] for item in actual.get("review") or []}
                actual["persistence"] = {"stored_evaluations": len(events),
                                         "delivered_reviews_persisted": bool(delivered_ids) and delivered_ids <= events.keys()}
                for event_id in delivered_ids & events.keys():
                    from app.text_grounding import AUDIT_KEY as TEXT_AUDIT_KEY

                    text_audit = events[event_id].result_json.get(TEXT_AUDIT_KEY)
                    if isinstance(text_audit, dict):
                        actual["text_grounding"] = {
                            "finding_decisions": text_audit["finding_decisions"],
                            "semantic_input": text_audit["semantic_verification"].get("input"),
                            "raw_provider_response_recorded": bool(text_audit["raw_provider_response"]),
                            "raw_semantic_response_recorded": bool(text_audit["raw_semantic_response"]),
                        }
                    audit = events[event_id].result_json.get(AUDIT_KEY)
                    if isinstance(audit, dict):
                        actual["visual_grounding"] = {
                            key: value for key, value in audit.items() if key != "raw_provider_response"
                        }
                        with_raw = json.dumps(audit, ensure_ascii=False, separators=(",", ":"))
                        actual["visual_grounding"]["private_audit_bytes"] = len(with_raw.encode("utf-8"))
                        actual["visual_grounding"]["raw_provider_response_sha256"] = hashlib.sha256(
                            audit["raw_provider_response"].encode("utf-8")
                        ).hexdigest()
                if actual["http"].get("review") == 200 and not actual["persistence"]["delivered_reviews_persisted"]:
                    actual["application_error"] = "persistence_failure"
    finally:
        engine.dispose()
    elapsed = (time.perf_counter() - started) * 1000 if started is not None else 0
    return {
        **actual, **captured, "provider_trace": trace["calls"],
        "performance": summarize_trace(trace, elapsed, captured["retrieval"], live),
    }


def drive_endpoints(client, case: dict, setup: dict, manifest: dict, actual: dict) -> None:
    headers = setup["headers"][1]
    product_id = setup.get("product_id", 1)

    def record(stage, response):
        actual["http"][stage] = response.status_code
        if response.status_code >= 400:
            actual.setdefault("http_errors", {})[stage] = response.json().get("detail")
        return response.is_success

    payload = {
        "title": case["product"], "work_type": case["work_type"], "content_text": case["submission"],
        "task_definition_id": setup["task_id"], "task_version_id": setup["task_version_id"],
        "performing_role_id": setup["role_id"], "task_inputs": {"task_type": case["task_type"]},
    }
    if "work_brief" in case:
        payload["task_inputs"]["task_objective"] = case["work_brief"]
    if case["matching"] == "explicit":
        payload["task_inputs"].update(brand=case["brand"], product_id=product_id)
    if case["image"]:
        name, data = setup["image_upload"] if "image_upload" in setup else ("fixture.png", render_image(case["image"]))
        upload = client.post("/api/files/upload", headers=headers, files={
            "file": (name, data, "image/png"),
        })
        if not record("upload", upload):
            return
        payload["file_id"] = upload.json()["id"]

    if case["category"] in {"product-accuracy", "reference-conflict"}:
        wrong_brand = {**payload, "task_inputs": {
            **payload["task_inputs"], "brand": setup.get("other_brand", "Alternate Fixture Brand"),
            "product_id": product_id,
        }}
        check = client.post("/api/submissions", headers=headers, json=wrong_brand)
        record("brand_mismatch", check)
        actual["checks"]["brand_mismatch_rejected"] = check.status_code == 422

    submission = client.post("/api/submissions", headers=headers, json=payload)
    if not record("submission", submission):
        return
    actual["submission"] = submission.json()
    identifier = actual["submission"]["id"]
    inputs = actual["submission"].get("task_inputs_json") or {}
    actual["checks"].update(
        tenant=actual["submission"]["tenant_id"] == 1,
        brand=inputs.get("brand") == case["brand"],
        product=inputs.get("product_id") == product_id,
        task=actual["submission"]["task_definition_id"] == setup["task_id"]
        and actual["submission"]["task_version_id"] == setup["task_version_id"]
        and inputs.get("task_type") == case["task_type"],
        subrole=actual["submission"]["performing_role_id"] == setup["role_id"],
    )
    if case["cross_tenant_read_check"]:
        other = setup["headers"][2]
        attempts = {
            "foreign_read": client.get(f"/api/submissions/{identifier}", headers=other),
            "foreign_review": client.post(f"/api/submissions/{identifier}/review", headers=other),
        }
        for stage, response in attempts.items():
            actual["http"][stage] = response.status_code
            actual["checks"][f"{stage}_denied"] = response.status_code in (403, 404)

    review = client.post(f"/api/submissions/{identifier}/review", headers=headers)
    if record("review", review):
        reviews = review.json()
        actual["review"] = reviews
        if len(reviews) == 1:
            result = reviews[0]
            snapshot = result.get("evaluation_context_snapshot") or {}
            brand_context = snapshot.get("brand_context") or {}
            task = result.get("task_snapshot") or {}
            actual["checks"].update(
                review_tenant=snapshot.get("tenant_id") == 1,
                review_product=str(brand_context.get("product_id")) == str(product_id)
                and brand_context.get("product_name") == case["product"],
                review_brand=brand_context.get("brand") == case["brand"],
                review_task=task.get("task_definition_id") == setup["task_id"]
                and task.get("task_version_id") == setup["task_version_id"],
                review_subrole=result["subrole"] == setup["role_id"],
                rubric=result.get("rubric_version") == manifest["rubric_version"],
            )
