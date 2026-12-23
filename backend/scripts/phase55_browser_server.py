from __future__ import annotations

import argparse
import ipaddress
import os
import socket
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_original_connect = socket.socket.connect
_original_connect_ex = socket.socket.connect_ex
_original_sendto = socket.socket.sendto


def _is_loopback(address: Any) -> bool:
    if not isinstance(address, tuple) or not address:
        return False
    try:
        return ipaddress.ip_address(address[0]).is_loopback
    except ValueError:
        return False


def _guarded_connect(sock: socket.socket, address: Any) -> None:
    if not _is_loopback(address):
        raise OSError("Phase 5.5 browser acceptance blocks non-loopback network access")
    _original_connect(sock, address)


def _guarded_connect_ex(sock: socket.socket, address: Any) -> int:
    if not _is_loopback(address):
        raise OSError("Phase 5.5 browser acceptance blocks non-loopback network access")
    return _original_connect_ex(sock, address)


def _guarded_sendto(sock: socket.socket, *args: Any) -> int:
    if not args or not _is_loopback(args[-1]):
        raise OSError("Phase 5.5 browser acceptance blocks non-loopback network access")
    return _original_sendto(sock, *args)


socket.socket.connect = _guarded_connect
socket.socket.connect_ex = _guarded_connect_ex
socket.socket.sendto = _guarded_sendto

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy.engine import make_url

from app import reference_embeddings, reference_retrieval
from app.config import settings
from app.database import SessionLocal, engine
from app.main import app
from app.models import (
    EvaluationEvent,
    Membership,
    OnboardingSession,
    ProfessionalResponsibility,
    ProfessionalResponsibilityReference,
    ProfessionalResponsibilityVersion,
    ProfessionalRole,
    PublicationOperation,
    ReferenceDocument,
    RubricVersion,
    Submission,
    TaskDefinition,
    TaskDefinitionVersion,
    TaskVersionRole,
    TaskVersionReference,
    Tenant,
    User,
)
from app.security import hash_password
from app.reference_embeddings import index_reference_document


def _assert_isolated_database() -> Path:
    expected_value = os.environ.get("PHASE55_EXPECTED_DB_PATH")
    acceptance_root = os.environ.get("PHASE55_ACCEPTANCE_ROOT")
    if not expected_value or not acceptance_root:
        raise RuntimeError("Phase 5.5 acceptance database guards are not configured")
    url = make_url(settings.DATABASE_URL)
    if url.get_backend_name() != "sqlite" or not url.database:
        raise RuntimeError("Phase 5.5 browser acceptance requires its isolated SQLite database")
    actual = Path(url.database).resolve()
    expected = Path(expected_value).resolve()
    root = Path(acceptance_root).resolve()
    if actual != expected or root not in actual.parents:
        raise RuntimeError(
            f"Refusing acceptance database access: effective={actual}, expected={expected}"
        )
    if engine.url.get_backend_name() != "sqlite" or Path(
        str(engine.url.database)
    ).resolve() != expected:
        raise RuntimeError("SQLAlchemy engine does not match the isolated acceptance database")
    return expected


def _disable_browser_embeddings() -> None:
    def embedding_disabled(*_args: Any, **_kwargs: Any):
        raise reference_embeddings.EmbeddingUnavailable(
            "Embedding model disabled for isolated browser acceptance"
        )

    reference_embeddings.embed_passages = embedding_disabled
    reference_embeddings.embed_query = embedding_disabled
    reference_retrieval.embed_query = embedding_disabled


def _bootstrap() -> None:
    _assert_isolated_database()
    _disable_browser_embeddings()
    tenant_email = "phase55-admin@example.com"
    with SessionLocal() as db:
        if db.query(Tenant).count() or db.query(User).count():
            raise RuntimeError("Refusing to seed a non-empty acceptance database")
        tenant = Tenant(
            name="Phase 5.5 Browser Acceptance",
            slug="phase55-operations-review",
        )
        db.add(tenant)
        db.flush()
        admin = User(
            email=tenant_email,
            username="phase55-admin",
            password_hash=hash_password("Phase55AcceptanceAdmin!2026"),
            tenant_id=tenant.id,
        )
        db.add(admin)
        db.flush()
        admin_membership = Membership(
            user_id=admin.id,
            tenant_id=tenant.id,
            role="admin",
            subroles=["unassigned"],
        )
        db.add(admin_membership)
        quality_role = ProfessionalRole(
            id=str(__import__("uuid").uuid4()),
            tenant_id=tenant.id,
            name="Quality Inspector",
            description="Inspect manufactured work against approved quality standards.",
            responsibilities="Quality inspection",
            scope="tenant",
            evaluator_type="general",
            is_active=True,
            created_by_user_id=admin.id,
        )
        db.add(quality_role)
        db.flush()
        if os.environ.get("KALAI_PHASE8_ONLY") == "1":
            admin_membership.subroles = [quality_role.id]
            for username, email, password, role in (
                ("phase8-employee-a", "phase8-employee-a@example.com", "Phase8EmployeeA!2026", "user"),
                ("phase8-employee-b", "phase8-employee-b@example.com", "Phase8EmployeeB!2026", "user"),
                ("phase8-holdout", "phase8-holdout@example.com", "Phase8Holdout!2026", "user"),
                ("phase8-operator", "phase8-operator@example.com", "Phase8Operator!2026", "admin"),
                ("phase8-approver", "phase8-approver@example.com", "Phase8Approver!2026", "admin"),
            ):
                employee = User(
                    email=email,
                    username=username,
                    password_hash=hash_password(password),
                    tenant_id=tenant.id,
                )
                db.add(employee)
                db.flush()
                db.add(Membership(
                    user_id=employee.id,
                    tenant_id=tenant.id,
                    role=role,
                    subroles=[quality_role.id],
                ))
        if any(os.environ.get(flag) == "1" for flag in (
            "KALAI_PHASE63_ONLY", "KALAI_PHASE65_ONLY", "KALAI_PHASE66_ONLY", "KALAI_PHASE67_ONLY",
        )):
            admin_membership.subroles = [quality_role.id]
        if os.environ.get("KALAI_PHASE71_ONLY") == "1":
            admin_membership.subroles = [quality_role.id]
            discovery_task = TaskDefinition(
                id=str(__import__("uuid").uuid4()), tenant_id=tenant.id, scope="tenant", key="synthetic-discovery",
            )
            db.add(discovery_task)
            db.flush()
            discovery_version = TaskDefinitionVersion(
                task_definition_id=discovery_task.id, version=1, name="Synthetic discovery task",
                is_published=True, is_current=True,
                input_schema_json=[{"key": "note", "label": "Note", "type": "short_text", "required": False}],
            )
            db.add(discovery_version)
            db.flush()
            db.add(TaskVersionRole(task_version_id=discovery_version.id, professional_role_id=quality_role.id))
            db.add_all(Submission(
                tenant_id=tenant.id, user_id=admin.id, title="Synthetic recorded work", work_type="text",
                status="final", task_definition_id=discovery_task.id, task_version_id=discovery_version.id,
                performing_role_id=quality_role.id,
            ) for _ in range(2))
        reference = ReferenceDocument(
            tenant_id=tenant.id,
            slug="approved-quality-standard",
            title="Approved Quality Inspection Standard",
            markdown_content="Inspect packaging and stitching against the approved tenant quality standard.",
            subrole="all",
            category="quality_standard",
            approval_status="approved",
            version=1,
            created_by_user_id=admin.id,
            updated_by_user_id=admin.id,
        )
        db.add(reference)
        db.flush()
        index_reference_document(db, reference)
        phase57_admin_credentials: list[dict[str, Any]] = [
            {"name": "Synthetic Marketing Agency", "slug": "phase57-marketing", "email": "phase57-marketing-admin@example.com", "intended_use": "Advertisement copy review"},
            {"name": "Synthetic Garment Manufacturer", "slug": "phase57-manufacturing", "email": "phase57-manufacturing-admin@example.com", "intended_use": "Packaging and stitching inspection"},
            {"name": "Synthetic Accounting Firm", "slug": "phase57-accounting", "email": "phase57-accounting-admin@example.com", "intended_use": "Expense and invoice verification"},
        ]
        for credential in phase57_admin_credentials:
            synthetic_tenant = Tenant(name=credential["name"], slug=credential["slug"])
            db.add(synthetic_tenant)
            db.flush()
            synthetic_admin = User(
                email=credential["email"],
                username=credential["slug"],
                password_hash=hash_password("Phase57AcceptanceAdmin!2026"),
                tenant_id=synthetic_tenant.id,
            )
            db.add(synthetic_admin)
            db.flush()
            db.add(Membership(
                user_id=synthetic_admin.id,
                tenant_id=synthetic_tenant.id,
                role="admin",
                subroles=["unassigned"],
            ))
        db.commit()
        print({
            "database": str(_assert_isolated_database()),
            "tenant_id": tenant.id,
            "admin_id": admin.id,
            "admin_email": tenant_email,
        })


_METRICS: dict[str, Any] = {
    "proposal_generation_calls": 0,
    "grounding_semantic_calls": 0,
    "evaluation_review_calls": 0,
    "evaluation_semantic_calls": 0,
    "evaluation_inputs": [],
    "semantic_inputs": [],
}


def _proposal_for_context(context: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    references = context.get("approved_references")
    if not isinstance(references, list) or not references:
        raise RuntimeError("The mock proposal requires the approved operations reference")
    reference = references[0]
    reference_id = reference.get("reference_id", reference.get("id"))
    reference_version = reference.get("version")
    if not isinstance(reference_id, int) or not isinstance(reference_version, int):
        raise RuntimeError("The approved reference snapshot is malformed")

    _METRICS["proposal_generation_calls"] += 1
    expansion = context.get("expansion_request")
    if isinstance(expansion, dict):
        existing_roles = context.get("existing_tenant_roles")
        quality_role = next(
            (item for item in existing_roles if str(item.get("name")) == "Quality Inspector"),
            None,
        ) if isinstance(existing_roles, list) else None
        if quality_role is None:
            raise RuntimeError("The Quality Inspector expansion requires the existing tenant role")
        quality_role_id = str(quality_role["role_id"])
        raw = {
            "roles": [{
                "entity_id": "role-quality-inspector",
                "name": "Quality Inspector",
                "description": "Inspect manufactured work against approved quality standards.",
                "organizational_purpose": "Reuse the existing Quality Inspector role.",
                "department_or_scope": "Quality",
                "match_type": "existing_tenant_role",
                "existing_id": quality_role_id,
            }],
            "responsibilities": [{
                "entity_id": "responsibility-stitching-inspection",
                "role_entity_id": "role-quality-inspector",
                "title": "Inspect stitching quality",
                "description": "Inspect stitching integrity and document findings.",
                "classification": "quality",
                "priority": 90,
                "requirement_level": "mandatory",
                "expected_outcomes": ["Record stitching defects", "Retain evidence"],
                "applicable_conditions": [],
                "required_authoritative_knowledge": ["knowledge-stitching-standard"],
                "supporting_references": [{"reference_id": reference_id, "version": reference_version}],
            }],
            "tasks": [{
                "entity_id": "task-stitching-inspection",
                "name": "Stitching Inspection",
                "description": "Inspect stitched work for defects.",
                "eligible_role_entity_ids": ["role-quality-inspector"],
                "responsibility_entity_ids": ["responsibility-stitching-inspection"],
                "review_work_types": ["text"],
                "input_schema": [{
                    "key": "stitching_inspection_report",
                    "label": "Stitching inspection report",
                    "description": "Record stitching findings.",
                    "type": "long_text",
                    "required": True,
                    "multiple": False,
                    "options": [],
                }],
                "prerequisites": [],
                "expected_deliverables": ["Stitching inspection report"],
                "completion_expectations": ["Identify defects and retain evidence"],
                "knowledge_requirement_ids": ["knowledge-stitching-standard"],
                "rubric_criterion_ids": ["stitching-accuracy"],
            }],
            "knowledge_requirements": [{
                "entity_id": "knowledge-stitching-standard",
                "related_entity_ids": ["role-quality-inspector", "responsibility-stitching-inspection", "task-stitching-inspection"],
                "required_information": "Approved technical stitching specification and accuracy standard",
                "reason": "Required for stitching-specific inspection.",
                "classification": "required",
                "missing_knowledge": False,
                "existing_reference": {"reference_id": reference_id, "version": reference_version},
            }],
            "rubric_criteria": [{
                "key": "stitching-accuracy",
                "title": "Stitching inspection accuracy",
                "description": "Matches the approved stitching quality standard.",
                "provisional_weight": 100,
                "assessment_basis": "Submitted stitching report",
                "passing_threshold": 70,
                "work_type": "text",
                "subrole": quality_role_id,
                "responsibility_entity_ids": ["responsibility-stitching-inspection"],
            }],
            "dependencies": [],
        }
        return raw, {
            "provider_available": True,
            "provider_call_count": 1,
            "input_tokens": 100,
            "output_tokens": 100,
            "duration_ms": 1,
            "provider": "phase56-local-mock",
            "model": "deterministic-offline",
        }
    report_text = (
        "Review every submitted operations record against its source entry. Record the total "
        "number checked, the number reconciled, and each discrepancy with the affected record "
        "identifier. Do not mark an unverified record as compliant. Escalate unresolved "
        "discrepancies to the operations manager."
    )
    raw = {
        "roles": [{
            "entity_id": "role-operations-reviewer",
            "name": "Operations Reviewer",
            "description": "Review operations records against approved source evidence.",
            "organizational_purpose": "Accurate, traceable operations review.",
            "department_or_scope": "Operations",
            "match_type": "new_tenant_role",
        }],
        "responsibilities": [{
            "entity_id": "responsibility-operations-review",
            "role_entity_id": "role-operations-reviewer",
            "title": "Reconcile operations records",
            "description": (
                "Review every submitted operations record against its source entry, record "
                "reconciled totals, identify discrepancies by record, and escalate unresolved "
                "discrepancies to the operations manager."
            ),
            "classification": "quality",
            "priority": 90,
            "requirement_level": "mandatory",
            "expected_outcomes": [
                "Record checked and reconciled totals.",
                "Identify discrepancies with affected record identifiers.",
                "Escalate unresolved discrepancies to the operations manager.",
            ],
            "applicable_conditions": [],
            "required_authoritative_knowledge": ["operations-standard"],
            "supporting_references": [{
                "reference_id": reference_id,
                "version": reference_version,
            }],
        }],
        "tasks": [{
            "entity_id": "task-operations-review",
            "name": "Operations Review",
            "description": (
                "Review every submitted operations record against its source entry and "
                "document the reconciliation results."
            ),
            "eligible_role_entity_ids": ["role-operations-reviewer"],
            "responsibility_entity_ids": ["responsibility-operations-review"],
            "review_work_types": ["text"],
            "input_schema": [{
                "key": "operations_review_report",
                "label": "Operations review report",
                "description": "Record totals checked, reconciliation outcomes, and discrepancies.",
                "type": "long_text",
                "required": True,
            }],
            "prerequisites": [],
            "expected_deliverables": ["Operations review report"],
            "completion_expectations": [
                "State scope, reconcile outcomes, and explain any discrepancy."
            ],
            "knowledge_requirement_ids": ["knowledge-operations-standard"],
            "rubric_criterion_ids": ["operations-review-accuracy"],
        }],
        "knowledge_requirements": [{
            "entity_id": "knowledge-operations-standard",
            "related_entity_ids": [
                "role-operations-reviewer",
                "responsibility-operations-review",
                "task-operations-review",
            ],
            "required_information": report_text,
            "reason": "Mandatory operations reconciliation standard.",
            "existing_reference": {
                "reference_id": reference_id,
                "version": reference_version,
            },
            "missing_knowledge": False,
            "classification": "required",
        }],
        "rubric_criteria": [{
            "key": "operations-review-accuracy",
            "title": "Accuracy and traceability",
            "description": "Reconcile submitted records and identify discrepancies accurately.",
            "provisional_weight": 100,
            "work_type": "text",
            "subrole": "role-operations-reviewer",
            "passing_threshold": 80,
            "assessment_basis": "Submitted operations review report",
            "responsibility_entity_ids": ["responsibility-operations-review"],
            "required_evidence": ["Checked totals", "Reconciliation outcomes", "Discrepancy identifiers"],
        }],
        "dependencies": [],
    }
    return raw, {
        "provider_available": True,
        "provider_call_count": 1,
        "input_tokens": 0,
        "output_tokens": 0,
        "duration_ms": 0,
        "estimated_cost": 0,
        "provider": "phase55-local-mock",
        "model": "deterministic-offline",
    }


class _MockOperationsProvider:
    name = "phase55-local-mock"
    model = "deterministic-offline"

    def review(self, submission_text, criteria, references, context):
        from app.schemas import EvaluationDraft

        _METRICS["evaluation_review_calls"] += 1
        _METRICS["evaluation_inputs"].append({
            "submission_text": submission_text,
            "criteria": criteria,
            "references": references,
            "context": context,
        })
        evaluation_context = {}
        for item in context:
            role_context = item.get("professional_role_context")
            if isinstance(role_context, dict):
                candidate = role_context.get("evaluation_context")
                if isinstance(candidate, dict):
                    evaluation_context = candidate
                    break
        responsibilities = evaluation_context.get("responsibilities", [])
        responsibility_assessments = [{
            "responsibility_id": item["responsibility_id"],
            "responsibility_version": item["responsibility_version"],
            "state": "insufficient_evidence",
            "reasoning_summary": "The report does not identify an escalation owner.",
            "evidence": [{
                "source_type": "submission_text",
                "quote": submission_text[:180],
            }],
            "supporting_references": [
                {"reference_id": reference["reference_id"], "version": reference["version"]}
                for reference in item.get("supporting_references", [])
            ],
            "missing_information": ["Escalation owner for the unresolved discrepancy"],
            "actionable_guidance": [
                "Identify the operations manager responsible for escalation."
            ],
        } for item in responsibilities]
        evidence_quote = submission_text[:180]
        return EvaluationDraft(
            strengths=["The report records checked totals and identifies a discrepancy."],
            mistakes=[],
            improvements=["Keep the source references with the variance follow-up record."],
            criteria=[{
                "criterion_key": criterion["key"],
                "assessment": "partial",
                "feedback": "The report contains reconciliation evidence; independently verify its source support.",
                "evidence": [evidence_quote],
            } for criterion in criteria],
            reference_ids=[reference["id"] for reference in references],
            responsibility_assessments=responsibility_assessments,
        )

    def verify_evidence_batch(self, findings, references, *, text_context=None):
        from app.evidence_validation import SemanticVerificationBatch

        _METRICS["semantic_inputs"].append({
            "findings": findings,
            "references": references,
            **({"text_context": text_context} if text_context is not None else {}),
        })
        grounding = all(
            str(item.get("finding_id", "")).startswith("requirement:")
            for item in findings
        )
        if grounding:
            _METRICS["grounding_semantic_calls"] += 1
        else:
            _METRICS["evaluation_semantic_calls"] += 1
        results = []
        for finding in findings:
            if grounding and references and references[0].get("chunks"):
                reference = references[0]
                chunk = reference["chunks"][0]
                results.append({
                    "finding_id": finding["finding_id"],
                    "status": "supported",
                    "explanation": "Deterministic acceptance mock cites the approved source excerpt.",
                    "citations": [{
                        "reference_id": reference["id"],
                        "version": reference["version"],
                        "chunk_id": chunk["chunk_id"],
                        "quote": chunk["text"][:1200],
                    }],
                })
            else:
                results.append({
                    "finding_id": finding["finding_id"],
                    "status": "inconclusive",
                    "explanation": "Offline acceptance mock does not assert independent semantic support.",
                    "citations": [],
                })
        return SemanticVerificationBatch.model_validate({"results": results})


def _audit_snapshot() -> dict[str, Any]:
    _assert_isolated_database()
    with SessionLocal() as db:
        tenant = db.query(Tenant).filter_by(slug="phase55-operations-review").one()
        admin = db.query(User).filter_by(email="phase55-admin@example.com").one()
        employee = db.query(User).filter_by(
            email="phase55-employee-test@gmail.com"
        ).one_or_none()
        admin_membership = db.query(Membership).filter_by(
            tenant_id=tenant.id,
            user_id=admin.id,
        ).one()
        employee_membership = None
        if employee is not None:
            employee_membership = db.query(Membership).filter_by(
                tenant_id=tenant.id,
                user_id=employee.id,
            ).one()
        operation = db.query(PublicationOperation).filter_by(
            tenant_id=tenant.id,
            status="succeeded",
        ).one_or_none()
        operation_data = None
        role = None
        responsibility = None
        responsibility_version = None
        rubric = None
        task = None
        task_version = None
        reference_rows: list[dict[str, Any]] = []
        if operation is not None:
            operation_data = {
                "id": operation.id,
                "proposal_id": operation.proposal_id,
                "proposal_version": operation.proposal_version,
                "status": operation.status,
                "selected_group": operation.selected_group_json,
                "entity_mappings": operation.entity_mappings_json,
                "exact_versions": operation.exact_versions_json,
            }
            mappings = operation.entity_mappings_json or {}
            role_map = mappings.get("role-operations-reviewer")
            responsibility_map = mappings.get("responsibility-operations-review")
            task_map = mappings.get("task-operations-review")
            rubric_map = mappings.get("operations-review-accuracy")
            if role_map:
                role = db.query(ProfessionalRole).filter_by(
                    id=role_map["target_entity_id"],
                    tenant_id=tenant.id,
                ).one()
            if responsibility_map:
                responsibility = db.query(ProfessionalResponsibility).filter_by(
                    id=responsibility_map["target_entity_id"],
                    tenant_id=tenant.id,
                ).one()
                responsibility_version = db.query(
                    ProfessionalResponsibilityVersion
                ).filter_by(
                    responsibility_id=responsibility.id,
                    version=responsibility_map["target_version"],
                ).one()
                reference_rows.extend({
                    "kind": "responsibility",
                    "reference_id": item.reference_id,
                    "version": item.reference_version,
                } for item in db.query(ProfessionalResponsibilityReference).filter_by(
                    tenant_id=tenant.id,
                    version_id=responsibility_version.id,
                ).all())
            if task_map:
                task = db.query(TaskDefinition).filter_by(
                    id=task_map["target_entity_id"],
                    tenant_id=tenant.id,
                ).one()
                task_version = db.query(TaskDefinitionVersion).filter_by(
                    task_definition_id=task.id,
                    version=task_map["target_version"],
                ).one()
                reference_rows.extend({
                    "kind": "task",
                    "reference_id": item.reference_id,
                    "version": item.reference_version,
                    "required": item.is_required,
                } for item in db.query(TaskVersionReference).filter_by(
                    task_version_id=task_version.id,
                ).all())
            if rubric_map:
                rubric = db.query(RubricVersion).filter_by(
                    id=int(rubric_map["target_entity_id"]),
                    tenant_id=tenant.id,
                ).one_or_none()

        submission = None
        evaluation = None
        if employee is not None and task is not None:
            submission = db.query(Submission).filter_by(
                tenant_id=tenant.id,
                user_id=employee.id,
                task_definition_id=task.id,
            ).one_or_none()
            if submission is not None:
                evaluation = db.query(EvaluationEvent).filter_by(
                    tenant_id=tenant.id,
                    submission_id=submission.id,
                ).one_or_none()

        sessions = db.query(OnboardingSession).filter_by(tenant_id=tenant.id).all()
        result = {
            "tenant_count": db.query(Tenant).filter(
                Tenant.id == tenant.id
            ).count(),
            "tenant": {"id": tenant.id, "name": tenant.name, "slug": tenant.slug},
            "admin": {"id": admin.id, "email": admin.email, "role": admin_membership.role},
            "employee": ({
                "id": employee.id,
                "email": employee.email,
                "role": employee_membership.role,
                "subroles": employee_membership.subroles,
            } if employee is not None and employee_membership is not None else None),
            "onboarding_sessions": [{
                "id": item.id,
                "context_version": item.context_version,
                "status": item.status,
            } for item in sessions],
            "publication": operation_data,
            "role": ({
                "id": role.id,
                "name": role.name,
                "is_active": role.is_active,
            } if role is not None else None),
            "responsibility": ({
                "id": responsibility.id,
                "version_id": responsibility_version.id,
                "version": responsibility_version.version,
                "title": responsibility_version.title,
                "references": reference_rows,
            } if responsibility is not None and responsibility_version is not None else None),
            "rubric": ({
                "id": rubric.id,
                "version": rubric.version,
                "work_type": rubric.work_type,
                "subrole": rubric.subrole,
            } if rubric is not None else None),
            "task": ({
                "id": task.id,
                "version_id": task_version.id,
                "version": task_version.version,
                "name": task_version.name,
                "input_schema": task_version.input_schema_json,
                "expected_deliverables": task_version.expected_deliverables_json,
                "completion_expectations": task_version.completion_expectations_json,
            } if task is not None and task_version is not None else None),
            "references": reference_rows,
            "submission": ({
                "id": submission.id,
                "tenant_id": submission.tenant_id,
                "user_id": submission.user_id,
                "task_definition_id": submission.task_definition_id,
                "task_version_id": submission.task_version_id,
                "performing_role_id": submission.performing_role_id,
                "content_text": submission.content_text,
                "task_inputs": submission.task_inputs_json,
                "status": submission.status,
            } if submission is not None else None),
            "evaluation": ({
                "id": evaluation.id,
                "submission_id": evaluation.submission_id,
                "rubric_version_id": evaluation.rubric_version_id,
                "task_snapshot": evaluation.task_snapshot,
                "task_input_snapshot": evaluation.task_input_snapshot,
                "reference_snapshot": evaluation.reference_snapshot,
                "evaluation_context_snapshot": evaluation.evaluation_context_snapshot,
                "sufficiency_snapshot": evaluation.sufficiency_snapshot,
                "result": evaluation.result_json,
            } if evaluation is not None else None),
            "provider_metrics": _METRICS,
        }
        return result


def _install_acceptance_server() -> None:
    _assert_isolated_database()
    from app import evaluations
    from app import main as main_module
    from app import organizational_knowledge
    settings.GROQ_API_KEY = "phase55-local-mock-only"
    settings.SEMANTIC_EVIDENCE_VERIFICATION_ENABLED = True
    main_module.plan_configuration_proposal = _proposal_for_context
    def _phase5a4_clarification_mock(*, context, requirements):
        del context
        questions = []
        for requirement in requirements[:12]:
            if requirement["requirement_identifier"] == "operational:approval_structure":
                question_text = "Who authorizes the final synthetic quality budget?"
            else:
                question_text = requirement["description"]
            questions.append({
                "requirement_identifier": requirement["requirement_identifier"],
                "question_text": question_text,
                "explanation": requirement["reason"],
                "affected_work": requirement["affected_work"],
                "classification": requirement["classification"],
                "response_type": requirement["expected_type"],
                "response_options": [],
                "evidence": [],
            })
        return questions, {
            "provider_available": True,
            "provider_call_count": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "duration_ms": 0,
            "provider": "phase55-local-mock",
            "model": "deterministic-offline",
        }
    main_module.plan_clarification_questions = _phase5a4_clarification_mock
    evaluations.create_provider = _MockOperationsProvider
    organizational_knowledge.create_provider = _MockOperationsProvider

    _disable_browser_embeddings()

    @app.middleware("http")
    async def verify_acceptance_write_target(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            _assert_isolated_database()
        return await call_next(request)

    @app.get("/__acceptance__/ready")
    def acceptance_ready():
        return {"ready": True, "database": str(_assert_isolated_database())}

    @app.get("/__acceptance__/snapshot")
    def acceptance_snapshot(request: Request):
        expected_token = os.environ.get("PHASE55_AUDIT_TOKEN", "")
        supplied_token = request.headers.get("x-phase55-test-token", "")
        client_host = request.client.host if request.client else ""
        if (
            not expected_token
            or supplied_token != expected_token
            or not ipaddress.ip_address(client_host).is_loopback
        ):
            return JSONResponse(status_code=403, content={"detail": "Acceptance audit is local-only"})
        return _audit_snapshot()

    @asynccontextmanager
    async def no_external_startup(_app):
        yield

    app.router.lifespan_context = no_external_startup


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-db", action="store_true")
    parser.add_argument("--bootstrap", action="store_true")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()

    if args.check_db:
        print({"database": str(_assert_isolated_database())})
        return
    if args.bootstrap:
        _bootstrap()
        return
    if args.serve:
        if not args.port or args.host != "127.0.0.1":
            raise RuntimeError("The acceptance server must bind to an explicit loopback port")
        _install_acceptance_server()
        import uvicorn

        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
        return
    parser.error("Choose --check-db, --bootstrap, or --serve")


if __name__ == "__main__":
    main()
