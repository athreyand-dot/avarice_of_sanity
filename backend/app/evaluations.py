from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Any

from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.adaptive_retrieval import (
    build_retrieval_plan,
    product_identity_required,
    retrieve_adaptively,
    tenant_has_products,
)
from app.ai_provider import ProviderError, create_image_provider, create_provider
from app.config import settings
from app.department_authorization import authorize_reference_document
from app.models import (
    BehavioralMemory,
    EvaluationEvent,
    Product,
    ReferenceDocument,
    RubricCriterion,
    RubricVersion,
    User,
    utc_now,
)
from app.responsibility_evaluation import (
    build_provider_responsibilities,
    validate_responsibility_assessments,
)
from app.schemas import (
    EvaluationCriterionFeedback,
    EvaluationDraft,
    ImageEvaluationDraft,
    RetrievedReferenceMetadata,
)
from app.evidence_validation import (
    SemanticVerificationBatch,
    build_guidance_items,
    is_mandatory_compliance_requirement,
    is_support_sensitive,
    validate_primary_artifact,
    validate_semantic_citation,
)
from app.evaluation_context import (
    CONTEXT_CONTRACT_VERSION,
    EvidenceNeed,
    EvidenceNeedCoverage,
    EvaluationContext,
    ReferenceLocator,
    SufficiencyResult,
    resolve_evaluation_context,
)
from app.evaluation_instrumentation import (
    empty_evaluation_metrics,
    mark_stage,
    record_provider_usage,
    timed_phase,
)

STARTER_CRITERIA = [
    {
        "key": "clarity",
        "name": "Clarity",
        "guidance": "Check whether the main point is easy to understand.",
    },
    {
        "key": "goal_alignment",
        "name": "Goal alignment",
        "guidance": "Check whether the text addresses its stated goal.",
    },
    {
        "key": "supporting_evidence",
        "name": "Supporting evidence",
        "guidance": "Check whether claims are supported by specific details in the text.",
    },
]

IMAGE_STARTER_CRITERIA = [
    {
        "key": "visual_clarity",
        "name": "Visual clarity",
        "guidance": "Check whether the main visible elements are easy to see.",
    },
    {
        "key": "composition",
        "name": "Composition",
        "guidance": "Check the visible placement, balance, and focus of elements.",
    },
    {
        "key": "color_contrast",
        "name": "Color and contrast",
        "guidance": "Check visible color relationships and whether important areas stand out.",
    },
]

_UNSUPPORTED_VISUAL_CLAIM = re.compile(
    r"\b(?:"
    r"fabric|textile|cotton|wool|silk|linen|leather|polyester|nylon|denim|"
    r"material|materials|stitch(?:ing)?|seam(?:s)?|lining|hem(?:ming)?|"
    r"construction|durab(?:le|ility)|comfort|wash(?:ing)?|care instructions|"
    r"size|dimensions|weight|model number|specifications?|waterproof|"
    r"breathable|brand|price|manufactur(?:e|ed|ing)"
    r")\b",
    re.IGNORECASE,
)
_DEFINITIVE_EVIDENCE_LANGUAGE = re.compile(
    r"\b(?:compliant|compliance|regulatory|safety|specification|technical|"
    r"verified|confirmed|accurate|waterproof|breathable|certified|meets? "
    r"(?:the|all|applicable)|satisf(?:y|ies|ied))\b",
    re.IGNORECASE,
)
_REFERENCE_CONFLICT_LANGUAGE = re.compile(
    r"\b(?:conflict(?:s|ing)?|contradict(?:s|ory|ing)?|disagree(?:s|ing)?)\b",
    re.IGNORECASE,
)


class EvaluationFailure(Exception):
    def __init__(
        self,
        reason: str,
        *,
        provider_failure: bool = False,
        instrumentation: dict[str, object] | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.provider_failure = provider_failure
        self.instrumentation = instrumentation


def ensure_starter_rubric(db: Session, tenant_id: int, work_type: str = "text", *, commit: bool = True) -> None:
    if work_type not in {"text", "image"}:
        raise ValueError("Unsupported rubric work type")
    active = db.query(RubricVersion).filter(
        RubricVersion.tenant_id == tenant_id,
        RubricVersion.work_type == work_type,
        RubricVersion.evaluation_type == "general",
        RubricVersion.is_active.is_(True),
    ).first()
    if active is not None:
        return

    starter_criteria = IMAGE_STARTER_CRITERIA if work_type == "image" else STARTER_CRITERIA
    version = RubricVersion(tenant_id=tenant_id, version="v1", work_type=work_type, is_active=True)
    version.criteria = [
        RubricCriterion(criterion_key=item["key"], name=item["name"], guidance=item["guidance"])
        for item in starter_criteria
    ]
    db.add(version)
    if commit:
        db.commit()
    else:
        db.flush()


def _select_references(
    db: Session,
    tenant_id: int,
    submission_text: str,
    subrole: str,
    *,
    brand: str | None = None,
    task_type: str | None = None,
    context: dict[str, Any] | None = None,
    responsibilities: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    references, _ = _select_references_with_diagnostics(
        db,
        tenant_id=tenant_id,
        subrole=subrole,
        submission_text=submission_text,
        brand=brand,
        task_type=task_type,
        context=context,
        responsibilities=responsibilities,
    )
    return references


def _select_references_with_diagnostics(
    db: Session,
    *,
    tenant_id: int,
    submission_text: str,
    subrole: str,
    brand: str | None = None,
    task_type: str | None = None,
    context: dict[str, Any] | None = None,
    responsibilities: list[dict[str, Any]] | None = None,
    primary_submission_text: str | None = None,
    requesting_user_id: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    retrieval_context = dict(context or {})
    retrieval_context.update({"brand": brand or "", "task_type": task_type or ""})
    product_id_value = retrieval_context.get("product_id")
    try:
        product_id = int(product_id_value) if product_id_value is not None else None
    except (TypeError, ValueError):
        product_id = None
    selected_product = None
    if product_id is not None:
        selected_product = db.query(Product).filter(
            Product.id == product_id,
            Product.tenant_id == tenant_id,
        ).first()
        if selected_product is None or (
            brand is not None
            and selected_product.brand.casefold() != brand.casefold()
        ):
            selected_product = None
            product_id = None
    if selected_product is not None:
        retrieval_context["product_name"] = selected_product.name
        retrieval_context["product_attributes_text"] = " ".join(
            f"{key} {value}"
            for key, value in sorted(selected_product.attributes.items())
        )
    requires_product_identity = product_id is None and product_identity_required(
        db,
        tenant_id=tenant_id,
        text=submission_text,
    )
    plan_started = time.perf_counter()
    requesting_user = db.get(User, requesting_user_id) if requesting_user_id is not None else None
    available_categories = set()
    available_documents = db.query(ReferenceDocument).filter(
        ReferenceDocument.tenant_id == tenant_id,
        ReferenceDocument.subrole.in_([subrole, "all"]),
        ReferenceDocument.approval_status == "approved",
    ).all()
    for document in available_documents:
        decision = authorize_reference_document(
            db,
            user=requesting_user,
            tenant_id=tenant_id,
            document=document,
            operation="evaluate",
            requested_subrole=subrole,
        )
        if decision.allowed and isinstance(document.category, str) and document.category:
            available_categories.add(document.category)
    plan = build_retrieval_plan(
        tenant_id=tenant_id,
        subrole=subrole,
        submission_text=submission_text,
        context=retrieval_context,
        work_type="image" if context and context.get("work_type") == "image" else "text",
        product_id=product_id,
        product_identity_required=requires_product_identity,
        include_product_truth=(
            product_id is not None
            or not tenant_has_products(
                db,
                tenant_id=tenant_id,
            )
        ),
        available_categories=available_categories,
        responsibilities=responsibilities,
        primary_submission_text=primary_submission_text,
        requesting_user_id=requesting_user_id,
        authorization_operation="evaluate",
    )
    evidence_plan_ms = (time.perf_counter() - plan_started) * 1000.0
    retrieval_started = time.perf_counter()
    adaptive_result = retrieve_adaptively(
        db,
        plan=plan,
        max_results=12 if responsibilities else 5,
    )
    adaptive_result.diagnostics["evidence_plan_generation_ms"] = round(evidence_plan_ms, 3)
    adaptive_result.diagnostics["adaptive_retrieval_ms"] = round(
        (time.perf_counter() - retrieval_started) * 1000.0,
        3,
    )
    grouped: dict[int, dict[str, Any]] = {}
    for match in adaptive_result.matches:
        document = match["document"]
        chunk = match["chunk"]
        reference = grouped.get(document.id)
        if reference is None:
            reference = {
                "id": document.id,
                "title": document.title,
                "version": document.version,
                "category": document.category,
                "relevance_score": match["relevance_score"],
                "search_type": match["search_type"],
                "markdown_excerpt": "",
                "chunks": [],
            }
            grouped[document.id] = reference
        reference["markdown_excerpt"] += f"\n\n{chunk.chunk_text}"
        reference["chunks"].append({
            "chunk_id": chunk.id,
            "text": chunk.chunk_text,
        })
        reference["relevance_score"] = max(reference["relevance_score"], match["relevance_score"])
        if match["search_type"] == "vector":
            reference["search_type"] = "vector"
    retrieved_pairs = {
        (int(reference["id"]), int(reference["version"]))
        for reference in grouped.values()
    }
    if responsibilities:
        responsibility_missing_evidence = []
        for responsibility in responsibilities:
            references_for_responsibility = responsibility["supporting_references"]
            if responsibility["requirement_level"] == "mandatory" and not references_for_responsibility:
                responsibility_missing_evidence.append(
                    f"Mandatory responsibility '{responsibility['title']}' has no supporting reference association."
                )
            for reference in references_for_responsibility:
                pair = (int(reference["reference_id"]), int(reference["version"]))
                if reference["status"] != "available":
                    responsibility_missing_evidence.append(
                        f"Supporting reference {pair[0]} v{pair[1]} for "
                        f"'{responsibility['title']}' is {reference['status']}."
                    )
                elif pair not in retrieved_pairs:
                    responsibility_missing_evidence.append(
                        f"Approved reference {pair[0]} v{pair[1]} for "
                        f"'{responsibility['title']}' was not retrieved."
                    )
        adaptive_result.diagnostics["responsibility_missing_evidence"] = list(dict.fromkeys(
            responsibility_missing_evidence
        ))
    return list(grouped.values()), adaptive_result.diagnostics


def _retrieved_reference_locators(
    references: list[dict[str, Any]],
    diagnostics: dict[str, Any],
) -> list[ReferenceLocator]:
    sources = {
        int(item["source_id"]): item
        for item in diagnostics.get("sources", [])
        if isinstance(item, dict) and item.get("source_id") is not None
    }
    locators: list[ReferenceLocator] = []
    for reference in references:
        reference_id = int(reference["id"])
        source = sources.get(reference_id, {})
        locators.append(ReferenceLocator(
            reference_id=reference_id,
            version=int(reference["version"]),
            title=reference.get("title"),
            category=reference.get("category"),
            chunk_ids=[int(item) for item in source.get("chunk_ids", [])],
            excerpts=[str(reference.get("markdown_excerpt") or "")],
            status="available",
        ))
    return locators


def resolve_context_sufficiency(
    diagnostics: dict[str, Any],
    *,
    draft: EvaluationDraft | None = None,
    verification_results: dict[str, dict[str, Any]] | None = None,
) -> SufficiencyResult:
    issues: dict[str, dict[str, Any]] = {}

    def add_issue(
        state: str,
        reason: str,
        next_action: str,
        *,
        need_id: str | None = None,
        responsibility_ids: list[str] | None = None,
        rubric_criterion_ids: list[str] | None = None,
    ) -> None:
        issue = issues.setdefault(state, {
            "reasons": [],
            "actions": [],
            "evidence_need_ids": [],
            "responsibility_ids": [],
            "rubric_criterion_ids": [],
        })
        if reason and reason not in issue["reasons"]:
            issue["reasons"].append(reason)
        if next_action and next_action not in issue["actions"]:
            issue["actions"].append(next_action)
        for key, values in (
            ("evidence_need_ids", [need_id] if need_id else []),
            ("responsibility_ids", responsibility_ids or []),
            ("rubric_criterion_ids", rubric_criterion_ids or []),
        ):
            issue[key].extend(value for value in values if value not in issue[key])

    coverage_rows = [
        item for item in diagnostics.get("evidence_need_coverage", [])
        if isinstance(item, dict)
    ]
    for coverage in coverage_rows:
        status = coverage.get("coverage_status")
        if status in {"not_attempted_budget", "not_supplied_context_budget"}:
            state = (
                "missing_authoritative_knowledge"
                if coverage.get("authoritative_required")
                else "ambiguous"
                if (
                    coverage.get("submission_information_required")
                    and not coverage.get("submission_information_provided")
                )
                else None
            )
            if state is not None:
                add_issue(
                    state,
                    f"Retrieval budget did not reach this requirement: "
                    f"{coverage.get('requirement') or status}.",
                    (
                        "Provide an applicable source or retry after reviewing the retrieval limit."
                        if state == "missing_authoritative_knowledge"
                        else "Clarify the requirement and provide evidence that resolves the uncertainty."
                    ),
                    need_id=str(coverage.get("need_id") or ""),
                    responsibility_ids=[
                        str(value) for value in coverage.get("responsibility_ids", [])
                    ],
                    rubric_criterion_ids=[
                        str(value) for value in coverage.get("rubric_criterion_ids", [])
                    ],
                )
        if status in {"missing_submission_information", "missing_authoritative_knowledge",
                      "ambiguous", "conflicting_requirements", "stale_reference",
                      "unavailable_reference"}:
            add_issue(
                str(status),
                str(coverage.get("missing_evidence") or coverage.get("requirement") or status),
                (
                    "Provide the missing task information."
                    if status == "missing_submission_information"
                    else "Resolve the conflicting requirements before evaluating this item."
                    if status == "conflicting_requirements"
                    else "Confirm the current authoritative reference and retry the review."
                    if status in {"stale_reference", "unavailable_reference"}
                    else "Provide an applicable authoritative source or clarify the requirement."
                    if status == "missing_authoritative_knowledge"
                    else "Clarify the requirement or supply evidence that resolves the uncertainty."
                ),
                need_id=str(coverage.get("need_id") or ""),
                responsibility_ids=[
                    str(value) for value in coverage.get("responsibility_ids", [])
                ],
                rubric_criterion_ids=[
                    str(value) for value in coverage.get("rubric_criterion_ids", [])
                ],
            )
            if (
                status in {"stale_reference", "unavailable_reference"}
                and coverage.get("authoritative_required")
            ):
                add_issue(
                    "missing_authoritative_knowledge",
                    str(coverage.get("missing_evidence") or coverage.get("requirement") or status),
                    "Provide an applicable current authoritative source.",
                    need_id=str(coverage.get("need_id") or ""),
                    responsibility_ids=[
                        str(value) for value in coverage.get("responsibility_ids", [])
                    ],
                    rubric_criterion_ids=[
                        str(value) for value in coverage.get("rubric_criterion_ids", [])
                    ],
                )

    task_reference_rows = [
        item for item in diagnostics.get("task_references", [])
        if isinstance(item, dict) and item.get("required")
    ]
    for item in task_reference_rows:
        status = item.get("status")
        if status == "stale":
            add_issue(
                "stale_reference",
                f"Required task reference {item.get('reference_id')} v{item.get('version')} is stale.",
                "Pin an approved current version of this reference.",
            )
        elif status in {"unavailable", "unapproved", "context_mismatch", "retrieval_skipped"}:
            add_issue(
                "unavailable_reference",
                f"Required task reference {item.get('reference_id')} v{item.get('version')} is {status}.",
                "Restore or replace this authorized reference.",
            )
        elif not item.get("retrieved"):
            add_issue(
                "missing_authoritative_knowledge",
                f"Required task reference {item.get('reference_id')} v{item.get('version')} was not retrieved.",
                "Confirm the reference is current and retrievable for this task.",
            )

    if not coverage_rows:
        for item in diagnostics.get("missing_evidence", []):
            if isinstance(item, str) and item:
                add_issue(
                    "missing_authoritative_knowledge",
                    item,
                    "Provide an applicable authoritative source or clarify the requirement.",
                )

    for field in diagnostics.get("missing_context", []):
        if isinstance(field, str) and field:
            add_issue(
                "missing_submission_information",
                f"Required evaluation context is missing: {field.removeprefix('context:')}.",
                f"Provide {field.removeprefix('context:')} before reviewing this work.",
            )

    if draft is not None:
        for finding in draft.criteria:
            if not _REFERENCE_CONFLICT_LANGUAGE.search(finding.feedback):
                continue
            related = [
                item for item in coverage_rows
                if finding.criterion_key in item.get("rubric_criterion_ids", [])
                and len(item.get("retrieved_references", [])) > 1
            ]
            if related:
                add_issue(
                    "conflicting_requirements",
                    finding.feedback,
                    "Resolve the conflict between the applicable authoritative references.",
                    rubric_criterion_ids=[finding.criterion_key],
                    need_id=str(related[0].get("need_id") or ""),
                )
        for assessment in draft.responsibility_assessments:
            if assessment.state == "conflict_detected":
                add_issue(
                    "conflicting_requirements",
                    assessment.reasoning_summary,
                    "Resolve the conflicting authoritative requirements.",
                    responsibility_ids=[assessment.responsibility_id],
                )
            elif assessment.state == "insufficient_evidence":
                state = (
                    "missing_submission_information"
                    if assessment.missing_information else "ambiguous"
                )
                add_issue(
                    state,
                    assessment.missing_information[0] if assessment.missing_information
                    else assessment.reasoning_summary,
                    assessment.actionable_guidance[0] if assessment.actionable_guidance
                    else "Supply the missing information or evidence for this responsibility.",
                    responsibility_ids=[assessment.responsibility_id],
                )

    for finding_id, result in (verification_results or {}).items():
        if result.get("semantic_support_state") in {"inconclusive", "not_verified"}:
            responsibility_ids = []
            criterion_ids = []
            if finding_id.startswith("responsibility:"):
                responsibility_ids = [finding_id.split(":", 1)[1]]
            elif finding_id.startswith("criterion:"):
                criterion_ids = [finding_id.split(":", 1)[1]]
            add_issue(
                "ambiguous",
                str(result.get("explanation") or "Semantic support was not established."),
                "Provide relevant authoritative evidence or keep the conclusion unresolved.",
                responsibility_ids=responsibility_ids,
                rubric_criterion_ids=criterion_ids,
            )

    state_priority = (
        "unavailable_reference",
        "stale_reference",
        "conflicting_requirements",
        "missing_submission_information",
        "missing_authoritative_knowledge",
        "ambiguous",
    )
    serialized_issues = [
        {
            "state": state,
            "reason": " ".join(issues[state]["reasons"])[:1000],
            "next_action": " ".join(issues[state]["actions"])[:500],
            "evidence_need_ids": issues[state]["evidence_need_ids"],
            "responsibility_ids": issues[state]["responsibility_ids"],
            "rubric_criterion_ids": issues[state]["rubric_criterion_ids"],
        }
        for state in state_priority if state in issues
    ]
    return SufficiencyResult(
        state=serialized_issues[0]["state"] if serialized_issues else "sufficient",
        deterministic_checks=list(diagnostics.get("missing_context", [])),
        inference_dependent_checks=(
            ["provider_claim_support"] if draft is not None and draft.criteria else []
        ) + [
            f"{finding_id}:{result.get('semantic_support_state')}"
            for finding_id, result in (verification_results or {}).items()
        ],
        next_actions=list(dict.fromkeys(
            item["next_action"] for item in serialized_issues
        )),
        issues=serialized_issues,
    )


def _apply_context_coverage_downgrades(
    draft: EvaluationDraft,
    diagnostics: dict[str, Any],
) -> EvaluationDraft:
    needs_by_id = {
        str(item.get("id")): item
        for item in diagnostics.get("evidence_needs", [])
        if isinstance(item, dict) and item.get("id")
    }
    coverage_by_need = {
        str(item.get("need_id")): item
        for item in diagnostics.get("evidence_need_coverage", [])
        if isinstance(item, dict) and item.get("need_id")
    }
    affected_criteria: dict[str, str] = {}
    affected_responsibilities: dict[str, str] = {}
    unresolved_authoritative_requirement = False
    unresolved_statuses = {
        "missing_submission_information",
        "missing_authoritative_knowledge",
        "ambiguous",
        "conflicting_requirements",
        "stale_reference",
        "unavailable_reference",
        "not_supplied_context_budget",
        "not_attempted_budget",
    }
    for need_id, coverage in coverage_by_need.items():
        need = needs_by_id.get(need_id, {})
        submission_information_missing = (
            coverage.get("coverage_status") == "missing_submission_information"
            or (
                need.get("submission_information_required")
                and not need.get("submission_information_provided")
            )
        )
        if (
            coverage.get("coverage_status") not in unresolved_statuses
            or not (
                need.get("authoritative_required")
                or submission_information_missing
            )
        ):
            continue
        explanation = str(
            coverage.get("missing_evidence")
            or "Required evidence for this assessment was not available."
        )
        unresolved_authoritative_requirement = unresolved_authoritative_requirement or bool(
            need.get("authoritative_required")
        )
        for criterion_id in need.get("rubric_criterion_ids", []):
            affected_criteria[str(criterion_id)] = explanation
        for responsibility_id in need.get("responsibility_ids", []):
            affected_responsibilities[str(responsibility_id)] = explanation
    for finding in draft.criteria:
        if not _REFERENCE_CONFLICT_LANGUAGE.search(finding.feedback):
            continue
        matching = [
            item for item in coverage_by_need.values()
            if finding.criterion_key in item.get("rubric_criterion_ids", [])
            and len(item.get("retrieved_references", [])) > 1
        ]
        if matching:
            unresolved_authoritative_requirement = True
            affected_criteria[finding.criterion_key] = (
                "Applicable authoritative references conflict; no definitive conclusion is available."
            )
    if any(item.state == "conflict_detected" for item in draft.responsibility_assessments):
        unresolved_authoritative_requirement = True

    updated_criteria = []
    for finding in draft.criteria:
        explanation = affected_criteria.get(finding.criterion_key)
        if explanation:
            finding = finding.model_copy(update={
                "assessment": "not_assessable",
                "feedback": (
                    f"Cannot determine this requirement because evidence is insufficient. "
                    f"Next: {explanation}"
                )[:500],
            })
        updated_criteria.append(finding)

    updated_responsibilities = []
    for assessment in draft.responsibility_assessments:
        explanation = affected_responsibilities.get(assessment.responsibility_id)
        if explanation:
            missing = list(dict.fromkeys([
                *assessment.missing_information,
                explanation,
            ]))[:10]
            guidance = list(dict.fromkeys([
                *assessment.actionable_guidance,
                "Provide the missing task information or current authoritative evidence.",
            ]))[:10]
            assessment = assessment.model_copy(update={
                "state": "insufficient_evidence",
                "reasoning_summary": (
                    f"Definitive assessment withheld: {explanation}"
                )[:1000],
                "missing_information": missing,
                "actionable_guidance": guidance,
            })
        updated_responsibilities.append(assessment)
    updates: dict[str, Any] = {
        "criteria": updated_criteria,
        "responsibility_assessments": updated_responsibilities,
    }
    if unresolved_authoritative_requirement:
        for field in ("strengths", "mistakes", "improvements"):
            values = getattr(draft, field)
            updates[field] = [
                (
                    "This conclusion remains unresolved because required evidence was unavailable."
                    if _DEFINITIVE_EVIDENCE_LANGUAGE.search(value)
                    else value
                )
                for value in values
            ]
    return draft.model_copy(update=updates)


def _context_for_provider(
    evaluation_context: EvaluationContext | None,
    *,
    references: list[dict[str, Any]],
    diagnostics: dict[str, Any],
    responsibilities: list[dict[str, Any]],
    provider,
) -> EvaluationContext | None:
    if evaluation_context is None:
        return None
    evidence_needs = [
        EvidenceNeed.model_validate(item)
        for item in diagnostics.get("evidence_needs", [])
        if isinstance(item, dict)
    ]
    evidence_need_coverage = [
        EvidenceNeedCoverage.model_validate(item)
        for item in diagnostics.get("evidence_need_coverage", [])
        if isinstance(item, dict)
    ]
    provider_coverage = [
        coverage.model_copy(update={
            "retrieved_references": [
                reference.model_copy(update={"excerpts": []})
                for reference in coverage.retrieved_references
            ],
        })
        for coverage in evidence_need_coverage
    ]
    return evaluation_context.model_copy(update={
        "responsibilities": responsibilities,
        "retrieved_evidence": [
            locator.model_copy(update={"excerpts": []})
            for locator in _retrieved_reference_locators(references, diagnostics)
        ],
        "evidence_needs": evidence_needs,
        "evidence_need_coverage": provider_coverage,
        "evidence_need_query_limit": diagnostics.get("evidence_need_query_limit", 12),
        "evidence_need_queries_used": diagnostics.get("evidence_need_queries_used", 0),
        "evidence_need_query_calls": diagnostics.get("evidence_need_query_calls", 0),
        "sufficiency": resolve_context_sufficiency(diagnostics),
        "context_budget": {
            **evaluation_context.context_budget,
            "retrieval_task_context_max_chars": diagnostics.get(
                "dynamic_task_context_max_chars",
                evaluation_context.context_budget.get("retrieval_task_context_max_chars"),
            ),
            "retrieval_task_context_chars": diagnostics.get("dynamic_task_context_chars", 0),
            "retrieval_task_context_truncated": diagnostics.get(
                "dynamic_task_context_truncated",
                False,
            ),
            "retrieval_task_context_omission_reason": (
                "retrieval_task_context_character_limit"
                if diagnostics.get("dynamic_task_context_truncated")
                else None
            ),
            "provider_reference_count": len(references),
            "provider_chunk_count": sum(
                len(reference.get("chunks", []))
                for reference in references
                if isinstance(reference.get("chunks"), list)
            ),
            "provider_reference_limit": 12 if responsibilities else 5,
            "provider_reference_limit_exception": len(references) > (12 if responsibilities else 5),
            "per_retrieval_query_chunks_per_reference_limit": 2,
            "retrieval_retry_limit": diagnostics.get("retry_limit", 1),
            "retrieval_termination": diagnostics.get("retrieval_termination"),
            "evidence_need_query_limit": diagnostics.get("evidence_need_query_limit", 12),
            "evidence_need_query_calls": diagnostics.get("evidence_need_query_calls", 0),
            "evidence_need_query_budget_termination": diagnostics.get(
                "evidence_need_query_budget_termination",
            ),
            "semantic_verification_findings_limit": 10,
            "semantic_verification_reference_limit": 5,
            "semantic_verification_chunks_per_reference_limit": 2,
            "semantic_verification_excerpt_max_chars": 700,
            "semantic_verification_termination": (
                "one_bounded_batch_or_skipped_without_valid_candidates"
            ),
            "omitted_evidence_needs": [
                {
                    "need_id": item.get("need_id"),
                    "reason": item.get("coverage_status"),
                }
                for item in diagnostics.get("evidence_need_coverage", [])
                if isinstance(item, dict)
                and item.get("coverage_status") in {
                    "not_attempted_budget",
                    "not_supplied_context_budget",
                }
            ],
        },
        "model": {"provider": provider.name, "model": provider.model},
    })


def _attach_retrieval_metadata(
    draft: EvaluationDraft,
    diagnostics: dict[str, Any],
) -> EvaluationDraft:
    sources = [
        RetrievedReferenceMetadata(
            **{
                key: source[key]
                for key in ("source_id", "version", "category", "relevance_score", "search_type")
            }
        )
        for source in diagnostics["sources"]
    ]
    return draft.model_copy(update={
        "retrieved_references": sources,
        "missing_evidence": diagnostics["missing_evidence"],
        "responsibility_missing_evidence": diagnostics.get("responsibility_missing_evidence", []),
        "retrieval_diagnostics": diagnostics,
    })


def _phase4_outputs(
    draft: EvaluationDraft,
    *,
    tenant_id: int,
    user_id: int,
    role_name: str | None,
    role_id: str | None,
    retrieval_context: dict[str, Any] | None,
    structured_responsibilities: list[dict[str, Any]] | None,
    rubric: RubricVersion,
    diagnostics: dict[str, Any],
    provider,
    primary_artifact: dict[str, Any] | None = None,
    evaluation_context: EvaluationContext | None = None,
    references: list[dict[str, Any]] | None = None,
    verification_results: dict[str, dict[str, Any]] | None = None,
    inference_call_count: int = 1,
    provider_ms: float = 0.0,
    metrics: dict[str, object] | None = None,
    semantic_verification_snapshot: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, object]]:
    sufficiency_model = resolve_context_sufficiency(
        diagnostics,
        draft=draft,
        verification_results=verification_results,
    )
    missing = list(dict.fromkeys([
        *draft.missing_evidence,
        *draft.responsibility_missing_evidence,
    ]))
    sufficiency = sufficiency_model.model_dump(mode="json")

    if evaluation_context is None:
        dynamic_context = (retrieval_context or {}).get("dynamic_task_context")
        task = dynamic_context if isinstance(dynamic_context, dict) else {}
        supporting = []
        for item in task.get("supporting_artifacts", []) or []:
            if not isinstance(item, dict):
                continue
            supporting.append({
                "artifact_id": int(item["id"]) if item.get("id") is not None else 0,
                "filename": item.get("filename"),
                "content_type": item.get("content_type"),
                "sha256": item.get("sha256"),
                "content": item.get("text"),
            })
        retrieved = _retrieved_reference_locators(references or [], diagnostics)
        context = resolve_evaluation_context(
            tenant_id=tenant_id,
            submission_owner_id=user_id,
            performing_role_id=role_id,
            performing_role_name=role_name,
            task={
                "task_definition_id": task.get("task_id"),
                "task_version_id": task.get("task_version_id"),
                "version": task.get("version"),
            },
            task_schema=task.get("input_schema", []),
            typed_inputs=task.get("inputs", {}),
            responsibilities=structured_responsibilities or [],
            rubric={
                "rubric_version_id": rubric.id,
                "version": rubric.version,
                "criteria": [
                    {"key": item.criterion_key, "name": item.name, "guidance": item.guidance}
                    for item in rubric.criteria
                ],
            },
            brand_context={
                key: value
                for key, value in (retrieval_context or {}).items()
                if key in {
                    "brand", "product_id", "product_name", "product_attributes_text",
                    "task_type", "platform", "target_audience", "task_objective", "creative_brief",
                }
            },
            primary_artifact=primary_artifact,
            supporting_artifacts=supporting,
            retrieved_evidence=[item.model_dump() for item in retrieved],
            sufficiency=sufficiency,
            model={"provider": provider.name, "model": provider.model},
        )
    else:
        context = evaluation_context.model_copy(update={
            "evidence_needs": [
                EvidenceNeed.model_validate(item)
                for item in diagnostics.get("evidence_needs", [])
                if isinstance(item, dict)
            ],
            "evidence_need_coverage": [
                EvidenceNeedCoverage.model_validate(item)
                for item in diagnostics.get("evidence_need_coverage", [])
                if isinstance(item, dict)
            ],
            "evidence_need_query_limit": diagnostics.get("evidence_need_query_limit", 12),
            "evidence_need_queries_used": diagnostics.get("evidence_need_queries_used", 0),
            "evidence_need_query_calls": diagnostics.get("evidence_need_query_calls", 0),
            "sufficiency": sufficiency_model,
            "model": {"provider": provider.name, "model": provider.model},
        })
    guidance = build_guidance_items(
        draft=draft.model_dump(),
        missing_evidence=missing,
        verification_results=verification_results,
        evidence_need_coverage=diagnostics.get("evidence_need_coverage", []),
    )
    context = context.model_copy(update={
        "evidence_validation_results": {
            "findings": [
            {
                "finding": item.get("finding"),
                "applicable_requirement": item.get("applicable_requirement"),
                "evidence_validation_state": item.get("evidence_validation_state"),
                "locator_validation_state": item.get("locator_validation_state"),
                "semantic_support_state": item.get("semantic_support_state"),
            }
            for item in guidance
            if isinstance(item, dict)
            ],
        },
        "semantic_verification_snapshot": semantic_verification_snapshot or {},
    })
    evaluated_metrics = metrics if metrics is not None else empty_evaluation_metrics()
    retrieval_ms = diagnostics.get("adaptive_retrieval_ms")
    if isinstance(retrieval_ms, (int, float)):
        evaluated_metrics["retrieval_ms"] = round(float(retrieval_ms), 3)
    if evaluated_metrics.get("inference_call_count") == 0:
        evaluated_metrics["inference_call_count"] = inference_call_count
    if evaluated_metrics.get("provider_ms") is None:
        evaluated_metrics["provider_ms"] = round(provider_ms, 3) if provider_ms else None
    context_snapshot = context.model_dump()
    if references is not None:
        context_snapshot["retrieved_evidence"] = [
            item.model_dump(mode="json")
            for item in _retrieved_reference_locators(references, diagnostics)
        ]
    return context_snapshot, sufficiency, {
        **evaluated_metrics,
        "guidance": guidance,
    }


def _pattern_context(memory: BehavioralMemory | None) -> list[dict[str, object]]:
    if memory is None:
        return []
    return [
        {
            "criterion_key": item["criterion_key"],
            "count": item["count"],
            "history": item["text"],
        }
        for item in memory.patterns_json
    ]


def _provider_context(
    memory: BehavioralMemory | None,
    *,
    role_name: str | None,
    role_responsibilities: str,
    structured_responsibilities: list[dict[str, Any]] | None = None,
    task_context: dict[str, Any] | None = None,
    evaluation_context: EvaluationContext | None = None,
) -> list[dict[str, object]]:
    context = _pattern_context(memory)
    if evaluation_context is not None:
        context.append({
            "professional_role_context": {
                "evaluation_context": evaluation_context.model_dump(mode="json"),
            },
        })
        return context
    if role_name or role_responsibilities:
        role_context: dict[str, object] = {
            "name": role_name or "",
            "responsibilities": role_responsibilities,
        }
        if structured_responsibilities:
            role_context["structured_responsibilities"] = structured_responsibilities
            role_context["evaluation_context"] = {
                key: str(value)[:500]
                for key, value in (task_context or {}).items()
                if key in {
                    "brand",
                    "product_id",
                    "product_name",
                    "task_type",
                    "platform",
                    "target_audience",
                    "task_objective",
                    "creative_brief",
                } and value is not None and str(value).strip()
            }
        if task_context and task_context.get("dynamic_task_context") is not None:
            role_context["task_context"] = task_context["dynamic_task_context"]
        context.append({"professional_role_context": role_context})
    return context


def _validate_draft(
    draft: EvaluationDraft,
    *,
    source_text: str,
    criteria: list[RubricCriterion],
    reference_ids: set[int],
    responsibilities: list[dict[str, Any]],
) -> None:
    expected_keys = {criterion.criterion_key for criterion in criteria}
    actual_keys = [item.criterion_key for item in draft.criteria]
    if len(actual_keys) != len(set(actual_keys)) or set(actual_keys) != expected_keys:
        raise EvaluationFailure("invalid_provider_output")
    if any(
        item.assessment not in {"met", "partial", "needs_work", "not_assessable"}
        for item in draft.criteria
    ):
        raise EvaluationFailure("invalid_provider_output")
    if len(draft.reference_ids) != len(set(draft.reference_ids)):
        raise EvaluationFailure("invalid_provider_output")
    if not set(draft.reference_ids).issubset(reference_ids):
        raise EvaluationFailure("invalid_provider_output")
    feedback_items = [*draft.strengths, *draft.mistakes, *draft.improvements]
    feedback_items.extend(finding.feedback for finding in draft.criteria)
    if any(
        len(re.findall(r"\b[\w'-]+\b", sentence)) > 24
        for feedback in feedback_items
        for sentence in re.split(r"(?<=[.!?])\s+", feedback.strip())
    ):
        raise EvaluationFailure("invalid_provider_output")
    for finding in draft.criteria:
        if (
            (not finding.evidence and finding.assessment != "not_assessable")
            or len(finding.evidence) > 5
            or any(not quote.strip() or quote not in source_text for quote in finding.evidence)
        ):
            raise EvaluationFailure("invalid_provider_evidence")
    try:
        validate_responsibility_assessments(
            draft.responsibility_assessments,
            responsibilities,
            evidence_source="submission_text",
            source_text=source_text,
        )
    except ValueError as exc:
        raise EvaluationFailure("invalid_provider_evidence") from exc


def _validate_image_draft(
    draft: ImageEvaluationDraft,
    criteria: list[RubricCriterion],
    reference_ids: set[int],
    responsibilities: list[dict[str, Any]],
) -> tuple[EvaluationDraft, list[dict[str, str]]]:
    expected_keys = {criterion.criterion_key for criterion in criteria}
    actual_keys = [item.criterion_key for item in draft.criteria]
    evidence_by_id = {item.id: item for item in draft.visible_details}
    if (
        len(actual_keys) != len(set(actual_keys))
        or set(actual_keys) != expected_keys
        or len(evidence_by_id) != len(draft.visible_details)
        or not evidence_by_id
        or len(draft.reference_ids) != len(set(draft.reference_ids))
        or not set(draft.reference_ids).issubset(reference_ids)
    ):
        raise EvaluationFailure("invalid_provider_output")

    all_text = [
        item.detail for item in draft.visible_details
    ] + [
        item.text for item in (*draft.strengths, *draft.mistakes, *draft.improvements)
    ] + [
        item.feedback for item in draft.criteria
    ]
    if any(_UNSUPPORTED_VISUAL_CLAIM.search(text) for text in all_text):
        raise EvaluationFailure("invalid_provider_evidence")
    if any(
        len(re.findall(r"\b[\w'-]+\b", sentence)) > 24
        for feedback in all_text
        for sentence in re.split(r"(?<=[.!?])\s+", feedback.strip())
    ):
        raise EvaluationFailure("invalid_provider_output")

    for feedback in (*draft.strengths, *draft.mistakes, *draft.improvements):
        if (
            len(feedback.evidence_ids) != len(set(feedback.evidence_ids))
            or not set(feedback.evidence_ids).issubset(evidence_by_id)
        ):
            raise EvaluationFailure("invalid_provider_evidence")
    for finding in draft.criteria:
        if len(finding.evidence_ids) != len(set(finding.evidence_ids)):
            raise EvaluationFailure("invalid_provider_evidence")
        if finding.assessment == "not_assessable":
            if finding.evidence_ids:
                raise EvaluationFailure("invalid_provider_evidence")
        elif not finding.evidence_ids or not set(finding.evidence_ids).issubset(evidence_by_id):
            raise EvaluationFailure("invalid_provider_evidence")
    try:
        validate_responsibility_assessments(
            draft.responsibility_assessments,
            responsibilities,
            evidence_source="visible_detail",
            visible_detail_ids=set(evidence_by_id),
        )
    except ValueError as exc:
        raise EvaluationFailure("invalid_provider_evidence") from exc

    visible_evidence = [item.model_dump() for item in draft.visible_details]

    def feedback_with_evidence(items) -> list[str]:
        return [
            f"{item.text} (Visible details: {', '.join(item.evidence_ids)})"
            for item in items
        ]

    result = EvaluationDraft(
        strengths=feedback_with_evidence(draft.strengths),
        mistakes=feedback_with_evidence(draft.mistakes),
        improvements=feedback_with_evidence(draft.improvements),
        criteria=[
            EvaluationCriterionFeedback(
                criterion_key=item.criterion_key,
                assessment=item.assessment,
                feedback=item.feedback,
                evidence=[evidence_by_id[evidence_id].detail for evidence_id in item.evidence_ids],
            )
            for item in draft.criteria
        ],
        reference_ids=draft.reference_ids,
        responsibility_assessments=draft.responsibility_assessments,
    )
    return result, visible_evidence


def _semantic_verification_candidates(
    draft: EvaluationDraft,
    *,
    criteria: list[RubricCriterion],
    responsibilities: list[dict[str, Any]],
    references: list[dict[str, Any]],
    source_text: str,
    visible_evidence: list[dict[str, Any]] | None = None,
    evidence_need_coverage: list[dict[str, Any]] | None = None,
    task_reference_ids: set[int] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    reference_ids = {int(reference["id"]) for reference in references}
    criterion_by_key = {criterion.criterion_key: criterion for criterion in criteria}
    candidates: list[dict[str, Any]] = []

    for finding in draft.criteria:
        criterion = criterion_by_key.get(finding.criterion_key)
        descriptor = " ".join(
            value for value in (
                finding.criterion_key,
                criterion.name if criterion else "",
                criterion.guidance if criterion else "",
                finding.feedback,
            ) if value
        )
        if not is_support_sensitive(descriptor):
            continue
        related_coverage = [
            item for item in (evidence_need_coverage or [])
            if isinstance(item, dict)
            and finding.criterion_key in item.get("rubric_criterion_ids", [])
        ]
        allowed_reference_ids = (
            {
                int(reference["reference_id"])
                for item in related_coverage
                for reference in item.get("retrieved_references", [])
                if isinstance(reference, dict) and reference.get("reference_id") is not None
            }
            | (task_reference_ids or set())
            if related_coverage else reference_ids
        )
        evidence_valid = bool(finding.evidence) and all(
            quote and (
                quote in source_text
                if source_text
                else any(
                    item.get("detail") == quote
                    for item in (visible_evidence or [])
                )
            )
            for quote in finding.evidence
        )
        candidates.append({
            "finding_id": f"criterion:{finding.criterion_key}",
            "finding": descriptor[:500],
            "submission_evidence": [quote[:300] for quote in finding.evidence[:2]],
            "reference_ids": sorted(allowed_reference_ids)[:5],
            "source_evidence_valid": evidence_valid,
        })

    responsibility_by_id = {
        str(item.get("responsibility_id")): item
        for item in responsibilities
        if isinstance(item, dict)
    }
    for assessment in draft.responsibility_assessments:
        responsibility_id = assessment.responsibility_id
        if assessment.state in {
            "not_applicable",
            "insufficient_evidence",
            "conflict_detected",
        }:
            continue
        responsibility = responsibility_by_id.get(responsibility_id, {})
        descriptor = " ".join(
            value for value in (
                str(responsibility.get("title") or ""),
                str(responsibility.get("description") or ""),
                assessment.reasoning_summary,
            ) if value
        )
        mandatory = (
            responsibility.get("requirement_level") == "mandatory"
            and is_mandatory_compliance_requirement(descriptor)
        )
        if not is_support_sensitive(descriptor, mandatory=mandatory):
            continue
        allowed_pairs = {
            (int(item["reference_id"]), int(item["version"]))
            for item in responsibility.get("supporting_references", [])
            if isinstance(item, dict)
            and item.get("reference_id") is not None
            and item.get("version") is not None
        }
        eligible_reference_ids = sorted(
            reference_id for reference_id, version in allowed_pairs
            if any(
                int(reference["id"]) == reference_id
                and int(reference["version"]) == version
                for reference in references
            )
        )
        evidence_quotes = [
            item.quote for item in assessment.evidence if item.quote
        ]
        evidence_valid = bool(assessment.evidence) and all(
            (item.quote in source_text if item.quote and source_text else False)
            or (
                item.visual_detail_id is not None
                and any(
                    detail.get("id") == item.visual_detail_id
                    for detail in (visible_evidence or [])
                )
            )
            for item in assessment.evidence
        )
        candidates.append({
            "finding_id": f"responsibility:{responsibility_id}",
            "finding": descriptor[:500],
            "submission_evidence": [quote[:300] for quote in evidence_quotes[:2]],
            "reference_ids": eligible_reference_ids[:5],
            "source_evidence_valid": evidence_valid,
        })

    candidates = candidates[:10]
    relevant_ids: list[int] = []
    for candidate in candidates:
        for reference_id in candidate["reference_ids"]:
            if reference_id not in relevant_ids:
                relevant_ids.append(reference_id)
    selected_ids = set(relevant_ids[:5])
    verification_references = []
    for reference in references:
        reference_id = int(reference["id"])
        if reference_id not in selected_ids:
            continue
        chunks = [
            {
                "chunk_id": int(chunk["chunk_id"]),
                "text": str(chunk["text"])[:1000],
            }
            for chunk in reference.get("chunks", [])[:2]
            if isinstance(chunk, dict)
            and chunk.get("chunk_id") is not None
            and isinstance(chunk.get("text"), str)
        ]
        chunks = [
            {"chunk_id": chunk["chunk_id"], "text": chunk["text"][:700]}
            for chunk in chunks
        ]
        verification_references.append({
            "id": reference_id,
            "version": int(reference["version"]),
            "title": str(reference.get("title") or "")[:200],
            "chunks": chunks,
        })
    for candidate in candidates:
        candidate["reference_ids"] = [
            reference_id for reference_id in candidate["reference_ids"]
            if reference_id in selected_ids
        ]
    return candidates, verification_references


def _apply_semantic_verification(
    draft: EvaluationDraft,
    *,
    candidates: list[dict[str, Any]],
    references: list[dict[str, Any]],
    provider,
    verification_enabled: bool,
    evaluation_context: EvaluationContext | None,
    submission_id: int,
    revision_id: int | None,
    content_sha256: str,
    verification_snapshot: dict[str, Any] | None = None,
) -> tuple[EvaluationDraft, dict[str, dict[str, Any]], int]:
    if not candidates:
        if verification_snapshot is not None:
            verification_snapshot.update({
                "status": "skipped",
                "reason": "no_support_sensitive_findings",
                "input": None,
                "results": {},
            })
        return draft, {}, 0

    primary_artifact = (
        evaluation_context.primary_artifact.model_dump()
        if evaluation_context is not None and evaluation_context.primary_artifact is not None
        else None
    )
    artifact_state = validate_primary_artifact(
        primary_artifact,
        submission_id=submission_id,
        revision_id=revision_id,
        content_sha256=content_sha256,
    )
    result_by_id: dict[str, dict[str, Any]] = {}
    candidates_to_verify = []
    for candidate in candidates:
        if not candidate["source_evidence_valid"]:
            result_by_id[candidate["finding_id"]] = {
                "semantic_support_state": "not_verified",
                "locator_validation_state": "quote_not_contained",
                "explanation": "The cited submission evidence does not match the evaluated primary work.",
                "supporting_reference_evidence": [],
            }
        elif artifact_state != "valid":
            result_by_id[candidate["finding_id"]] = {
                "semantic_support_state": "not_verified",
                "locator_validation_state": artifact_state,
                "explanation": "The primary artifact identity or content hash does not match this evaluation.",
                "supporting_reference_evidence": [],
            }
        elif not candidate["reference_ids"]:
            result_by_id[candidate["finding_id"]] = {
                "semantic_support_state": "not_verified",
                "locator_validation_state": "valid",
                "explanation": "No authorized, retrieved reference was available to verify this finding.",
                "supporting_reference_evidence": [],
            }
        else:
            candidates_to_verify.append(candidate)

    call_count = 0
    response_by_id: dict[str, Any] = {}
    verification_failed = False
    verifier = getattr(provider, "verify_evidence_batch", None)
    if verification_snapshot is not None:
        verification_snapshot.update({
            "status": "skipped",
            "reason": None,
            "input": None,
        })
    if verification_enabled and candidates_to_verify and callable(verifier):
        call_count = 1
        if verification_snapshot is not None:
            verification_snapshot.update({
                "status": "executed",
                "reason": None,
                "input": {
                    "findings": candidates_to_verify[:10],
                    "references": references[:5],
                },
            })
        provider_call_started = time.perf_counter()
        try:
            response = verifier(candidates_to_verify, references)
            batch = SemanticVerificationBatch.model_validate(response)
            result_ids = [item.finding_id for item in batch.results]
            if len(result_ids) == len(set(result_ids)):
                response_by_id = {item.finding_id: item for item in batch.results}
        except (ProviderError, TypeError, ValueError, TimeoutError):
            verification_failed = True
            if verification_snapshot is not None:
                verification_snapshot.update({
                    "status": "failed",
                    "reason": "provider_failure_or_invalid_response",
                })
        finally:
            if verification_snapshot is not None:
                verification_snapshot["provider_elapsed_ms"] = round(
                    (time.perf_counter() - provider_call_started) * 1000.0,
                    3,
                )
    elif not verification_enabled:
        if verification_snapshot is not None:
            verification_snapshot["reason"] = "semantic_verification_disabled"
    elif not callable(verifier):
        if verification_snapshot is not None:
            verification_snapshot["reason"] = "provider_verifier_unavailable"
    elif not candidates_to_verify:
        if verification_snapshot is not None:
            verification_snapshot["reason"] = "no_valid_candidate_inputs"

    for candidate in candidates_to_verify:
        finding_id = candidate["finding_id"]
        if verification_failed:
            result_by_id[finding_id] = {
                "semantic_support_state": "not_verified",
                "locator_validation_state": "valid",
                "explanation": "Semantic verification was unavailable or failed.",
                "supporting_reference_evidence": [],
            }
            continue
        response = response_by_id.get(finding_id)
        if not verification_enabled or not callable(verifier):
            result_by_id[finding_id] = {
                "semantic_support_state": "not_verified",
                "locator_validation_state": "valid",
                "explanation": "Semantic verification is disabled or unavailable.",
                "supporting_reference_evidence": [],
            }
            continue
        if response is None:
            result_by_id[finding_id] = {
                "semantic_support_state": "not_verified",
                "locator_validation_state": "not_provided",
                "explanation": "The verifier returned no result for this finding.",
                "supporting_reference_evidence": [],
            }
            continue
        allowed_reference_ids = set(candidate["reference_ids"])
        locator_states = [
            validate_semantic_citation(
                citation,
                references=references,
                authorized_reference_ids=allowed_reference_ids,
            )
            for citation in response.citations
        ]
        locators_valid = bool(locator_states) and all(
            state == "valid" for state in locator_states
        )
        semantic_state = (
            response.status
            if locators_valid or response.status == "inconclusive"
            else "not_verified"
        )
        valid_citations = [
            citation for citation in response.citations
            if validate_semantic_citation(
                citation,
                references=references,
                authorized_reference_ids=allowed_reference_ids,
            ) == "valid"
        ]
        result_by_id[finding_id] = {
            "semantic_support_state": semantic_state,
            "locator_validation_state": (
                "valid" if locators_valid else (
                    locator_states[0] if locator_states else "not_provided"
                )
            ),
            "explanation": response.explanation or (
                "The evidence is insufficient to establish this finding."
                if semantic_state == "inconclusive"
                else ""
            ),
            "supporting_reference_evidence": [citation.quote for citation in valid_citations],
            "supporting_reference_locators": [
                citation.model_dump() for citation in valid_citations
            ],
        }

    updated_criteria = []
    updated_responsibilities = []
    for finding in draft.criteria:
        result = result_by_id.get(f"criterion:{finding.criterion_key}")
        if result and result["semantic_support_state"] != "supported":
            explanation = (
                "The supplied references do not support this conclusion."
                if result["semantic_support_state"] == "unsupported"
                else "This conclusion remains unverified against the supplied references."
            )
            finding = finding.model_copy(update={
                "assessment": "not_assessable",
                "feedback": f"{finding.feedback} {explanation}"[:500],
            })
        updated_criteria.append(finding)
    for assessment in draft.responsibility_assessments:
        result = result_by_id.get(f"responsibility:{assessment.responsibility_id}")
        if result and result["semantic_support_state"] != "supported":
            explanation = (
                "The supplied references do not support this conclusion."
                if result["semantic_support_state"] == "unsupported"
                else "This conclusion remains unverified against the supplied references."
            )
            missing = list(assessment.missing_information)
            missing.append(explanation)
            assessment = assessment.model_copy(update={
                "state": "insufficient_evidence",
                "reasoning_summary": f"{assessment.reasoning_summary} {explanation}"[:1000],
                "missing_information": list(dict.fromkeys(missing))[:10],
            })
        updated_responsibilities.append(assessment)
    if verification_snapshot is not None:
        verification_snapshot["results"] = result_by_id
        verification_snapshot["locator_validation_results"] = {
            finding_id: result.get("locator_validation_state", "not_provided")
            for finding_id, result in result_by_id.items()
        }
    return draft.model_copy(update={
        "criteria": updated_criteria,
        "responsibility_assessments": updated_responsibilities,
    }), result_by_id, call_count


def _update_behavioral_memory(
    db: Session,
    *,
    tenant_id: int,
    user_id: int,
    subrole: str,
    criteria: list[RubricCriterion],
    draft: EvaluationDraft,
) -> list[dict[str, object]]:
    memory_values = {
        "tenant_id": tenant_id,
        "user_id": user_id,
        "subrole": subrole,
        "evaluation_count": 0,
        "patterns_json": [],
        "issue_counts_json": {},
        "updated_at": utc_now(),
    }
    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        insert_memory = sqlite_insert(BehavioralMemory)
    elif dialect == "postgresql":
        insert_memory = postgresql_insert(BehavioralMemory)
    else:
        raise RuntimeError("Behavioral memory upsert is unsupported for this database")
    db.execute(
        insert_memory.values(**memory_values).on_conflict_do_nothing(
            index_elements=["tenant_id", "user_id", "subrole"]
        )
    )
    memory = db.query(BehavioralMemory).filter(
        BehavioralMemory.tenant_id == tenant_id,
        BehavioralMemory.user_id == user_id,
        BehavioralMemory.subrole == subrole,
    ).populate_existing().with_for_update().one()
    issue_counts = memory.issue_counts_json
    if not isinstance(issue_counts, dict) or any(
        not isinstance(key, str) or not isinstance(count, int) or count < 0
        for key, count in issue_counts.items()
    ):
        raise RuntimeError("Stored behavioral issue counts are invalid")
    issue_counts = dict(issue_counts)
    for finding in draft.criteria:
        if finding.assessment in {"partial", "needs_work"}:
            issue_counts[finding.criterion_key] = issue_counts.get(finding.criterion_key, 0) + 1

    names = {criterion.criterion_key: criterion.name for criterion in criteria}
    total_reviews = memory.evaluation_count + 1
    current_assessments = {finding.criterion_key: finding.assessment for finding in draft.criteria}
    patterns = []
    for key, count in sorted(issue_counts.items()):
        if count < 2:
            continue
        name = names.get(key, key.replace("_", " "))
        current_note = (
            " It is met in this review."
            if current_assessments.get(key) == "met"
            else ""
        )
        patterns.append(
            {
                "criterion_key": key,
                "count": count,
                "text": f"{name} needed work in {count} of your {total_reviews} reviews.{current_note}",
            }
        )

    memory.evaluation_count = total_reviews
    memory.patterns_json = patterns
    memory.issue_counts_json = issue_counts
    db.flush()
    return patterns


def evaluate_text(
    db: Session,
    *,
    tenant_id: int,
    user_id: int,
    authorization_user_id: int | None = None,
    subrole: str,
    submission_id: int | None,
    revision_id: int | None,
    source_text: str,
    rubric: RubricVersion,
    role_name: str | None = None,
    role_responsibilities: str = "",
    brand: str | None = None,
    task_type: str | None = None,
    retrieval_context: dict[str, Any] | None = None,
    update_behavioral_memory: bool = True,
    persist_event: bool = True,
    structured_responsibilities: list[dict[str, Any]] | None = None,
    responsibility_snapshot: dict[str, Any] | None = None,
    evaluation_context: EvaluationContext | None = None,
    instrumentation_metrics: dict[str, object] | None = None,
    evaluation_started_at: float | None = None,
    release_read_context: bool = False,
) -> tuple[EvaluationEvent, list[dict[str, object]]]:
    if not source_text.strip():
        raise EvaluationFailure("text_required")
    if len(source_text) > 40000:
        raise EvaluationFailure("text_too_long")
    criteria = sorted(rubric.criteria, key=lambda criterion: criterion.criterion_key)
    if not criteria:
        raise EvaluationFailure("rubric_not_configured")
    metrics = (
        instrumentation_metrics
        if instrumentation_metrics is not None
        else empty_evaluation_metrics()
    )
    end_to_end_started = evaluation_started_at or time.perf_counter()

    effective_retrieval_context = retrieval_context
    if evaluation_context is not None:
        content_count = sum(
            1 for artifact in evaluation_context.supporting_artifacts
            if artifact.content
        )
        content_budget = max(0, 40000 - len(source_text) - 2 * max(content_count - 1, 0))
        evaluation_context = evaluation_context.with_supporting_content_budget(
            content_budget,
            primary_text_chars=len(source_text),
        )
        effective_retrieval_context = evaluation_context.to_retrieval_context()
        context_brand = evaluation_context.brand_context.get("brand")
        context_task_type = evaluation_context.brand_context.get("task_type")
        brand = context_brand if isinstance(context_brand, str) else None
        task_type = context_task_type if isinstance(context_task_type, str) else None
        evaluation_responsibilities = evaluation_context.responsibilities
    else:
        evaluation_responsibilities = structured_responsibilities or []
    supporting_text = ""
    dynamic_context = (effective_retrieval_context or {}).get("dynamic_task_context")
    if isinstance(dynamic_context, dict):
        supporting_text = "\n\n".join(
            content
            for item in dynamic_context.get("supporting_artifacts", [])
            if isinstance(item, dict)
            for content in [item.get("content", item.get("text"))]
            if isinstance(content, str) and content.strip()
        )
    inference_text = "\n\n".join(part for part in (source_text, supporting_text) if part)
    if len(inference_text) > 40000:
        inference_text = inference_text[:40000]

    references, retrieval_diagnostics = _select_references_with_diagnostics(
        db,
        tenant_id=tenant_id,
        submission_text=inference_text,
        primary_submission_text=source_text,
        subrole=subrole,
        brand=brand,
        task_type=task_type,
        context=effective_retrieval_context,
        responsibilities=evaluation_responsibilities,
        requesting_user_id=authorization_user_id or user_id,
    )
    evidence_plan_ms = retrieval_diagnostics.get("evidence_plan_generation_ms")
    adaptive_retrieval_ms = retrieval_diagnostics.get("adaptive_retrieval_ms")
    if isinstance(evidence_plan_ms, (int, float)):
        mark_stage(metrics, "evidence_plan_generation", "executed", elapsed_ms=float(evidence_plan_ms))
    else:
        mark_stage(metrics, "evidence_plan_generation", "not_measured")
    if isinstance(adaptive_retrieval_ms, (int, float)):
        mark_stage(metrics, "adaptive_retrieval", "executed", elapsed_ms=float(adaptive_retrieval_ms))
        metrics["retrieval_ms"] = round(float(adaptive_retrieval_ms), 3)
    else:
        mark_stage(metrics, "adaptive_retrieval", "not_measured")
    metrics["retrieval_calls"] = len(retrieval_diagnostics.get("attempts", []))
    metrics["embedding_query_calls"] = retrieval_diagnostics.get("embedding_query_calls")
    metrics["embedding_unavailable_calls"] = retrieval_diagnostics.get("embedding_unavailable_calls")
    metrics["embedding_unavailable_reason"] = (
        "embedding_model_unavailable"
        if retrieval_diagnostics.get("embedding_unavailable_calls", 0)
        else None
    )
    provider_responsibilities, unretrieved_evidence = build_provider_responsibilities(
        evaluation_responsibilities,
        references,
    )
    retrieval_diagnostics["responsibility_missing_evidence"] = list(dict.fromkeys([
        *(retrieval_diagnostics.get("responsibility_missing_evidence", [])),
        *unretrieved_evidence,
    ]))
    if len(json.dumps(provider_responsibilities, ensure_ascii=True)) > 24000:
        raise EvaluationFailure("responsibility_context_too_large")
    memory = db.query(BehavioralMemory).filter(
        BehavioralMemory.tenant_id == tenant_id,
        BehavioralMemory.user_id == user_id,
        BehavioralMemory.subrole == subrole,
    ).first()
    try:
        provider = create_provider()
        provider_evaluation_context = _context_for_provider(
            evaluation_context,
            references=references,
            diagnostics=retrieval_diagnostics,
            responsibilities=provider_responsibilities,
            provider=provider,
        )
        metrics["primary_evaluation_calls"] = 1
        with timed_phase(metrics, "primary_provider_evaluation"):
            provider_args = (
                source_text if evaluation_context is not None else inference_text,
                [
                    {"key": item.criterion_key, "name": item.name, "guidance": item.guidance}
                    for item in criteria
                ],
                [
                    {
                        "id": reference["id"],
                        "title": reference["title"],
                        "markdown_excerpt": reference["markdown_excerpt"],
                    }
                    for reference in references
                ],
                _provider_context(
                    memory,
                    role_name=role_name,
                    role_responsibilities=role_responsibilities,
                    structured_responsibilities=provider_responsibilities,
                    task_context=effective_retrieval_context,
                    evaluation_context=provider_evaluation_context,
                ),
            )
            if release_read_context:
                # The external adapter reauthorizes the result after inference.
                db.commit()
            draft = provider.review(*provider_args)
        draft = EvaluationDraft.model_validate(draft)
    except ProviderError as exc:
        mark_stage(
            metrics,
            "primary_provider_evaluation",
            "failed",
            reason="provider_failure_or_timeout",
        )
        for stage in (
            "deterministic_evidence_validation",
            "semantic_verification",
            "final_guidance_assembly",
        ):
            mark_stage(metrics, stage, "skipped", reason="primary_provider_failure")
        metrics["termination"] = "provider_failure"
        mark_stage(
            metrics,
            "end_to_end",
            "failed",
            elapsed_ms=(time.perf_counter() - end_to_end_started) * 1000.0,
            reason="provider_failure_or_timeout",
        )
        provider_call_counts = getattr(locals().get("provider"), "call_counts", None)
        if isinstance(provider_call_counts, dict):
            metrics["primary_evaluation_calls"] = provider_call_counts.get("primary_evaluation", 0)
        metrics["inference_call_count"] = int(metrics.get("primary_evaluation_calls", 0) or 0)
        provider_ms = metrics.get("primary_provider_evaluation_ms")
        metrics["provider_ms"] = provider_ms
        record_provider_usage(
            metrics,
            getattr(locals().get("provider"), "usage_records", None),
            expected_calls=int(metrics["inference_call_count"]),
        )
        raise EvaluationFailure(
            "provider_failure",
            provider_failure=True,
            instrumentation=metrics,
        ) from exc
    except (TypeError, ValueError) as exc:
        raise EvaluationFailure("invalid_provider_output") from exc

    with timed_phase(metrics, "deterministic_evidence_validation"):
        _validate_draft(
            draft,
            source_text=source_text,
            criteria=criteria,
            reference_ids={document["id"] for document in references},
            responsibilities=provider_responsibilities,
        )
        semantic_candidates, semantic_references = _semantic_verification_candidates(
            draft,
            criteria=criteria,
            responsibilities=provider_responsibilities,
            references=references,
            source_text=source_text,
            evidence_need_coverage=retrieval_diagnostics.get("evidence_need_coverage", []),
            task_reference_ids={
                int(item["reference_id"])
                for item in retrieval_diagnostics.get("task_references", [])
                if isinstance(item, dict)
                and item.get("status") == "available"
                and item.get("retrieved")
            },
        )
    semantic_snapshot: dict[str, Any] = {}
    semantic_started = time.perf_counter()
    if release_read_context:
        db.commit()
    draft, verification_results, verification_call_count = _apply_semantic_verification(
        draft,
        candidates=semantic_candidates,
        references=semantic_references,
        provider=provider,
        verification_enabled=settings.SEMANTIC_EVIDENCE_VERIFICATION_ENABLED,
        evaluation_context=provider_evaluation_context,
        submission_id=submission_id,
        revision_id=revision_id,
        content_sha256=hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
        verification_snapshot=semantic_snapshot,
    )
    semantic_elapsed = (time.perf_counter() - semantic_started) * 1000.0
    if semantic_snapshot.get("status") in {"executed", "failed"}:
        mark_stage(
            metrics,
            "semantic_verification",
            str(semantic_snapshot["status"]),
            elapsed_ms=semantic_elapsed,
        )
    else:
        mark_stage(
            metrics,
            "semantic_verification",
            "skipped",
            reason=str(semantic_snapshot.get("reason") or "no_verification_call"),
        )
    provider_call_counts = getattr(provider, "call_counts", None)
    if isinstance(provider_call_counts, dict):
        metrics["primary_evaluation_calls"] = provider_call_counts.get("primary_evaluation", 0)
        verification_call_count = provider_call_counts.get(
            "semantic_verification",
            verification_call_count,
        )
    metrics["semantic_verification_calls"] = verification_call_count
    metrics["inference_call_count"] = (
        int(metrics.get("primary_evaluation_calls", 0) or 0) + verification_call_count
    )
    primary_ms = metrics.get("primary_provider_evaluation_ms")
    measured_provider_ms = float(primary_ms) if isinstance(primary_ms, (int, float)) else 0.0
    if verification_call_count:
        semantic_provider_ms = semantic_snapshot.get("provider_elapsed_ms")
        if isinstance(semantic_provider_ms, (int, float)):
            measured_provider_ms += float(semantic_provider_ms)
    metrics["provider_ms"] = round(measured_provider_ms, 3) if measured_provider_ms else None
    if semantic_snapshot.get("status") == "failed":
        metrics["termination"] = "semantic_verification_failed"
    record_provider_usage(
        metrics,
        getattr(provider, "usage_records", None),
        expected_calls=int(metrics["inference_call_count"]),
    )
    draft = _apply_context_coverage_downgrades(draft, retrieval_diagnostics)
    draft = _attach_retrieval_metadata(draft, retrieval_diagnostics)
    with timed_phase(metrics, "final_guidance_assembly"):
        context_snapshot, sufficiency, instrumented = _phase4_outputs(
            draft,
            tenant_id=tenant_id,
            user_id=user_id,
            role_name=role_name,
            role_id=subrole,
            retrieval_context=effective_retrieval_context,
            structured_responsibilities=evaluation_responsibilities,
            rubric=rubric,
            diagnostics=retrieval_diagnostics,
            provider=provider,
            evaluation_context=provider_evaluation_context,
            references=references,
            verification_results=verification_results,
            inference_call_count=int(metrics["inference_call_count"]),
            provider_ms=float(metrics["provider_ms"] or 0.0),
            metrics=metrics,
            semantic_verification_snapshot=semantic_snapshot,
        )
    end_to_end_ms = (time.perf_counter() - end_to_end_started) * 1000.0
    mark_stage(metrics, "end_to_end", "executed", elapsed_ms=end_to_end_ms)
    guidance = instrumented.pop("guidance")
    instrumented.update(metrics)
    draft = draft.model_copy(update={
        "guidance": guidance,
        "context_contract_version": CONTEXT_CONTRACT_VERSION,
        "sufficiency": sufficiency,
        "instrumentation": instrumented,
    })
    event = EvaluationEvent(
        tenant_id=tenant_id,
        user_id=user_id,
        submission_id=submission_id,
        revision_id=revision_id,
        rubric_version_id=rubric.id,
        subrole=subrole,
        professional_role_name=role_name or subrole,
        professional_role_responsibilities=role_responsibilities,
        responsibility_snapshot=responsibility_snapshot,
        evaluation_context_snapshot=context_snapshot,
        sufficiency_snapshot=sufficiency,
        instrumentation_snapshot=instrumented,
        content_sha256=hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
        provider=provider.name,
        model=provider.model,
        result_json=draft.model_dump(),
    )
    patterns = (
        _update_behavioral_memory(
            db,
            tenant_id=tenant_id,
            user_id=user_id,
            subrole=subrole,
            criteria=criteria,
            draft=draft,
        )
        if submission_id is not None and update_behavioral_memory
        else []
    )
    if submission_id is not None and persist_event:
        db.add(event)
    return event, patterns


def evaluate_image(
    db: Session,
    *,
    tenant_id: int,
    user_id: int,
    authorization_user_id: int | None = None,
    subrole: str,
    submission_id: int | None,
    revision_id: int | None,
    image_bytes: bytes,
    content_type: str,
    rubric: RubricVersion,
    role_name: str | None = None,
    role_responsibilities: str = "",
    brand: str | None = None,
    task_type: str | None = None,
    retrieval_context: dict[str, Any] | None = None,
    update_behavioral_memory: bool = True,
    persist_event: bool = True,
    structured_responsibilities: list[dict[str, Any]] | None = None,
    responsibility_snapshot: dict[str, Any] | None = None,
    evaluation_context: EvaluationContext | None = None,
    instrumentation_metrics: dict[str, object] | None = None,
    evaluation_started_at: float | None = None,
    release_read_context: bool = False,
) -> tuple[EvaluationEvent, list[dict[str, object]]]:
    if not image_bytes:
        raise EvaluationFailure("image_required")
    if content_type not in {"image/jpeg", "image/png"}:
        raise EvaluationFailure("unsupported_image")
    criteria = sorted(rubric.criteria, key=lambda criterion: criterion.criterion_key)
    if not criteria:
        raise EvaluationFailure("rubric_not_configured")
    metrics = (
        instrumentation_metrics
        if instrumentation_metrics is not None
        else empty_evaluation_metrics()
    )
    end_to_end_started = evaluation_started_at or time.perf_counter()

    if evaluation_context is not None:
        evaluation_context = evaluation_context.with_supporting_content_budget(
            40000,
            primary_text_chars=0,
        )
        if evaluation_context.primary_artifact is not None:
            evaluation_context = evaluation_context.model_copy(update={
                "primary_artifact": evaluation_context.primary_artifact.model_copy(update={
                    "visual_content_evaluated": True,
                }),
            })
        effective_retrieval_context = evaluation_context.to_retrieval_context()
        context_brand = evaluation_context.brand_context.get("brand")
        context_task_type = evaluation_context.brand_context.get("task_type")
        brand = context_brand if isinstance(context_brand, str) else None
        task_type = context_task_type if isinstance(context_task_type, str) else None
        evaluation_responsibilities = evaluation_context.responsibilities
    else:
        effective_retrieval_context = dict(retrieval_context or {})
        evaluation_responsibilities = structured_responsibilities or []
    effective_retrieval_context["work_type"] = "image"
    references, retrieval_diagnostics = _select_references_with_diagnostics(
        db,
        tenant_id=tenant_id,
        submission_text="\n".join(f"{criterion.name}\n{criterion.guidance}" for criterion in criteria),
        subrole=subrole,
        brand=brand,
        task_type=task_type,
        context=effective_retrieval_context,
        responsibilities=evaluation_responsibilities,
        requesting_user_id=authorization_user_id or user_id,
    )
    evidence_plan_ms = retrieval_diagnostics.get("evidence_plan_generation_ms")
    adaptive_retrieval_ms = retrieval_diagnostics.get("adaptive_retrieval_ms")
    if isinstance(evidence_plan_ms, (int, float)):
        mark_stage(metrics, "evidence_plan_generation", "executed", elapsed_ms=float(evidence_plan_ms))
    else:
        mark_stage(metrics, "evidence_plan_generation", "not_measured")
    if isinstance(adaptive_retrieval_ms, (int, float)):
        mark_stage(metrics, "adaptive_retrieval", "executed", elapsed_ms=float(adaptive_retrieval_ms))
        metrics["retrieval_ms"] = round(float(adaptive_retrieval_ms), 3)
    else:
        mark_stage(metrics, "adaptive_retrieval", "not_measured")
    metrics["retrieval_calls"] = len(retrieval_diagnostics.get("attempts", []))
    metrics["embedding_query_calls"] = retrieval_diagnostics.get("embedding_query_calls")
    metrics["embedding_unavailable_calls"] = retrieval_diagnostics.get("embedding_unavailable_calls")
    metrics["embedding_unavailable_reason"] = (
        "embedding_model_unavailable"
        if retrieval_diagnostics.get("embedding_unavailable_calls", 0)
        else None
    )
    provider_responsibilities, unretrieved_evidence = build_provider_responsibilities(
        evaluation_responsibilities,
        references,
    )
    retrieval_diagnostics["responsibility_missing_evidence"] = list(dict.fromkeys([
        *(retrieval_diagnostics.get("responsibility_missing_evidence", [])),
        *unretrieved_evidence,
    ]))
    if len(json.dumps(provider_responsibilities, ensure_ascii=True)) > 24000:
        raise EvaluationFailure("responsibility_context_too_large")
    memory = db.query(BehavioralMemory).filter(
        BehavioralMemory.tenant_id == tenant_id,
        BehavioralMemory.user_id == user_id,
        BehavioralMemory.subrole == subrole,
    ).first()
    try:
        provider = create_image_provider()
        provider_evaluation_context = _context_for_provider(
            evaluation_context,
            references=references,
            diagnostics=retrieval_diagnostics,
            responsibilities=provider_responsibilities,
            provider=provider,
        )
        metrics["primary_evaluation_calls"] = 1
        with timed_phase(metrics, "primary_provider_evaluation"):
            provider_args = (
                image_bytes,
                content_type,
                [
                    {"key": item.criterion_key, "name": item.name, "guidance": item.guidance}
                    for item in criteria
                ],
                [
                    {
                        "id": reference["id"],
                        "title": reference["title"],
                        "markdown_excerpt": reference["markdown_excerpt"],
                    }
                    for reference in references
                ],
                _provider_context(
                    memory,
                    role_name=role_name,
                    role_responsibilities=role_responsibilities,
                    structured_responsibilities=provider_responsibilities,
                    task_context=effective_retrieval_context,
                    evaluation_context=provider_evaluation_context,
                ),
            )
            if release_read_context:
                db.commit()
            provider_draft = provider.review_image(*provider_args)
        provider_draft = ImageEvaluationDraft.model_validate(provider_draft)
    except ProviderError as exc:
        mark_stage(
            metrics,
            "primary_provider_evaluation",
            "failed",
            reason="provider_failure_or_timeout",
        )
        for stage in (
            "deterministic_evidence_validation",
            "semantic_verification",
            "final_guidance_assembly",
        ):
            mark_stage(metrics, stage, "skipped", reason="primary_provider_failure")
        metrics["termination"] = "provider_failure"
        mark_stage(
            metrics,
            "end_to_end",
            "failed",
            elapsed_ms=(time.perf_counter() - end_to_end_started) * 1000.0,
            reason="provider_failure_or_timeout",
        )
        provider_call_counts = getattr(locals().get("provider"), "call_counts", None)
        if isinstance(provider_call_counts, dict):
            metrics["primary_evaluation_calls"] = provider_call_counts.get("primary_evaluation", 0)
        metrics["inference_call_count"] = int(metrics.get("primary_evaluation_calls", 0) or 0)
        metrics["provider_ms"] = metrics.get("primary_provider_evaluation_ms")
        record_provider_usage(
            metrics,
            getattr(locals().get("provider"), "usage_records", None),
            expected_calls=int(metrics["inference_call_count"]),
        )
        raise EvaluationFailure(
            "provider_failure",
            provider_failure=True,
            instrumentation=metrics,
        ) from exc
    except (TypeError, ValueError) as exc:
        raise EvaluationFailure("invalid_provider_output", provider_failure=True) from exc

    with timed_phase(metrics, "deterministic_evidence_validation"):
        draft, visual_evidence = _validate_image_draft(
            provider_draft,
            criteria,
            {document["id"] for document in references},
            provider_responsibilities,
        )
        semantic_candidates, semantic_references = _semantic_verification_candidates(
            draft,
            criteria=criteria,
            responsibilities=provider_responsibilities,
            references=references,
            source_text="",
            visible_evidence=visual_evidence,
            evidence_need_coverage=retrieval_diagnostics.get("evidence_need_coverage", []),
            task_reference_ids={
                int(item["reference_id"])
                for item in retrieval_diagnostics.get("task_references", [])
                if isinstance(item, dict)
                and item.get("status") == "available"
                and item.get("retrieved")
            },
        )
    semantic_snapshot: dict[str, Any] = {}
    semantic_started = time.perf_counter()
    if release_read_context:
        db.commit()
    draft, verification_results, verification_call_count = _apply_semantic_verification(
        draft,
        candidates=semantic_candidates,
        references=semantic_references,
        provider=provider,
        verification_enabled=settings.SEMANTIC_EVIDENCE_VERIFICATION_ENABLED,
        evaluation_context=provider_evaluation_context,
        submission_id=submission_id,
        revision_id=revision_id,
        content_sha256=hashlib.sha256(image_bytes).hexdigest(),
        verification_snapshot=semantic_snapshot,
    )
    semantic_elapsed = (time.perf_counter() - semantic_started) * 1000.0
    if semantic_snapshot.get("status") in {"executed", "failed"}:
        mark_stage(
            metrics,
            "semantic_verification",
            str(semantic_snapshot["status"]),
            elapsed_ms=semantic_elapsed,
        )
    else:
        mark_stage(
            metrics,
            "semantic_verification",
            "skipped",
            reason=str(semantic_snapshot.get("reason") or "no_verification_call"),
        )
    provider_call_counts = getattr(provider, "call_counts", None)
    if isinstance(provider_call_counts, dict):
        metrics["primary_evaluation_calls"] = provider_call_counts.get("primary_evaluation", 0)
        verification_call_count = provider_call_counts.get(
            "semantic_verification",
            verification_call_count,
        )
    metrics["semantic_verification_calls"] = verification_call_count
    metrics["inference_call_count"] = (
        int(metrics.get("primary_evaluation_calls", 0) or 0) + verification_call_count
    )
    primary_ms = metrics.get("primary_provider_evaluation_ms")
    measured_provider_ms = float(primary_ms) if isinstance(primary_ms, (int, float)) else 0.0
    if verification_call_count:
        semantic_provider_ms = semantic_snapshot.get("provider_elapsed_ms")
        if isinstance(semantic_provider_ms, (int, float)):
            measured_provider_ms += float(semantic_provider_ms)
    metrics["provider_ms"] = round(measured_provider_ms, 3) if measured_provider_ms else None
    if semantic_snapshot.get("status") == "failed":
        metrics["termination"] = "semantic_verification_failed"
    record_provider_usage(
        metrics,
        getattr(provider, "usage_records", None),
        expected_calls=int(metrics["inference_call_count"]),
    )
    draft = _apply_context_coverage_downgrades(draft, retrieval_diagnostics)
    draft = _attach_retrieval_metadata(draft, retrieval_diagnostics)
    with timed_phase(metrics, "final_guidance_assembly"):
        context_snapshot, sufficiency, instrumented = _phase4_outputs(
            draft,
            tenant_id=tenant_id,
            user_id=user_id,
            role_name=role_name,
            role_id=subrole,
            retrieval_context=effective_retrieval_context,
            structured_responsibilities=evaluation_responsibilities,
            rubric=rubric,
            diagnostics=retrieval_diagnostics,
            provider=provider,
            evaluation_context=provider_evaluation_context,
            references=references,
            verification_results=verification_results,
            inference_call_count=int(metrics["inference_call_count"]),
            provider_ms=float(metrics["provider_ms"] or 0.0),
            metrics=metrics,
            semantic_verification_snapshot=semantic_snapshot,
        )
    end_to_end_ms = (time.perf_counter() - end_to_end_started) * 1000.0
    mark_stage(metrics, "end_to_end", "executed", elapsed_ms=end_to_end_ms)
    guidance = instrumented.pop("guidance")
    instrumented.update(metrics)
    draft = draft.model_copy(update={
        "guidance": guidance,
        "context_contract_version": CONTEXT_CONTRACT_VERSION,
        "sufficiency": sufficiency,
        "instrumentation": instrumented,
    })
    event = EvaluationEvent(
        tenant_id=tenant_id,
        user_id=user_id,
        submission_id=submission_id,
        revision_id=revision_id,
        rubric_version_id=rubric.id,
        subrole=subrole,
        professional_role_name=role_name or subrole,
        professional_role_responsibilities=role_responsibilities,
        responsibility_snapshot=responsibility_snapshot,
        evaluation_context_snapshot=context_snapshot,
        sufficiency_snapshot=sufficiency,
        instrumentation_snapshot=instrumented,
        content_sha256=hashlib.sha256(image_bytes).hexdigest(),
        provider=provider.name,
        model=provider.model,
        result_json={**draft.model_dump(), "visual_evidence": visual_evidence},
    )
    patterns = (
        _update_behavioral_memory(
            db,
            tenant_id=tenant_id,
            user_id=user_id,
            subrole=subrole,
            criteria=criteria,
            draft=draft,
        )
        if submission_id is not None and update_behavioral_memory
        else []
    )
    if submission_id is not None and persist_event:
        db.add(event)
    return event, patterns
