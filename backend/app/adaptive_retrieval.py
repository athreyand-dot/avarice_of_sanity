from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.models import Product
from app.evaluation_context import (
    MAX_DYNAMIC_TASK_CONTEXT_CHARS,
    EvidenceNeed,
    EvidenceNeedCoverage,
    EvidenceNeedReference,
    ReferenceLocator,
)
from app.reference_retrieval import (
    CATEGORY_LIMITS,
    CATEGORY_PRIORITY,
    MIN_VECTOR_RELEVANCE,
    retrieve_reference_chunks,
)

logger = logging.getLogger("kalai.adaptive_retrieval")

MAX_RETRIEVAL_RETRIES = 1
MAX_ADAPTIVE_RESULTS = 12
MAX_QUERY_SOURCE_CHARS = 1400
MAX_EVIDENCE_NEED_QUERIES = 12
MAX_EVIDENCE_NEED_QUERY_CHARS = 4000

_AUTHORITATIVE_CUES = re.compile(
    r"\b(?:fact(?:ual)?|claim|verify|evidence|source|standard|specification|"
    r"compliance|safety|regulat(?:ion|ory)|accurac(?:y|ate)|mandatory|"
    r"measurement|test result|performance|product|technical|legal)\b",
    re.IGNORECASE,
)

_PRODUCT_CUES = re.compile(
    r"\b(?:product|feature|claim|price|pricing|discount|offer|sale|warranty|"
    r"return|refund|shipping|delivery|guarantee|specification|material|battery|"
    r"runtime|capacity|weight|dimensions|variant|size|colour|color)\b",
    re.IGNORECASE,
)
_CREATIVE_CUES = re.compile(
    r"\b(?:campaign|creative brief|objective|audience|key message|creative direction)\b",
    re.IGNORECASE,
)
_EXAMPLE_CUES = re.compile(
    r"\b(?:example|sample|template|approved copy|caption|ad copy|script)\b",
    re.IGNORECASE,
)
_PLATFORM_CUES = re.compile(
    r"\b(?:platform|placement|feed|story|reel|meta|instagram|tiktok|youtube)\b",
    re.IGNORECASE,
)

_CATEGORY_QUERY_FRAMES = {
    "brand_guidelines": (
        "brand voice",
        "brand style",
    ),
    "product_truth": (
        "product facts claims",
        "verified product details",
    ),
    "creative_brief": (
        "campaign brief",
        "audience key messages",
    ),
    "platform_guidelines": (
        "platform policies",
        "placement format rules",
    ),
    "approved_copy": (
        "approved copy examples",
        "approved templates",
    ),
    "manager_feedback": (
        "manager review guidance",
        "approved reviewer feedback",
    ),
}

_CATEGORY_CONTEXT_KEYS = {
    "brand_guidelines": (),
    "product_truth": ("product_name", "product_attributes_text", "creative_brief"),
    "creative_brief": ("target_audience", "task_objective", "creative_brief"),
    "platform_guidelines": ("platform",),
    "approved_copy": ("platform",),
    "manager_feedback": (),
}

_SUBROLE_FALLBACK_CATEGORY = {
    "influencer_reachout": "approved_copy",
    "media_buying": "platform_guidelines",
    "creative_generation": "approved_copy",
    "creative_strategy": "creative_brief",
    "ad_analyst": "product_truth",
}


@dataclass(frozen=True)
class PlannedCategory:
    category: str
    reason: str
    query: str
    retry_query: str
    mandatory_minimum: int = 0


@dataclass(frozen=True)
class PlannedResponsibilityQuery:
    requirement_level: str
    query: str
    retry_query: str
    reference_versions: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class PlannedTaskReference:
    reference_id: int
    version: int
    required: bool


@dataclass(frozen=True)
class AdaptiveRetrievalPlan:
    tenant_id: int
    brand: str | None
    product_id: int | None
    subrole: str
    task_type: str | None
    work_type: str
    categories: tuple[PlannedCategory, ...]
    missing_context: tuple[str, ...]
    product_identity_required: bool = False
    responsibility_queries: tuple[PlannedResponsibilityQuery, ...] = ()
    task_references: tuple[PlannedTaskReference, ...] = ()
    unavailable_task_references: tuple[tuple[int, int, str, bool], ...] = ()
    task_reference_query: str = ""
    task_reference_retry_query: str = ""
    evidence_needs: tuple[EvidenceNeed, ...] = ()
    evidence_need_query_limit: int = MAX_EVIDENCE_NEED_QUERIES
    excluded_reference_ids: tuple[int, ...] = ()
    dynamic_task_context_chars: int = 0
    dynamic_task_context_truncated: bool = False
    requesting_user_id: int | None = None
    authorization_operation: str = "retrieve"


@dataclass
class AdaptiveRetrievalResult:
    matches: list[dict[str, Any]]
    diagnostics: dict[str, Any]


def _context_text(context: dict[str, Any], key: str) -> str:
    value = context.get(key)
    return value.strip() if isinstance(value, str) else ""


def _has_submission_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return any(_has_submission_value(item) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return any(_has_submission_value(item) for item in value)
    return True


def _has_submission_content(primary_submission_text: str, inputs: dict[str, Any]) -> bool:
    return _has_submission_value(primary_submission_text) or any(
        _has_submission_value(value) for value in inputs.values()
    )


def _dynamic_task_text(context: dict[str, Any]) -> str:
    return _dynamic_task_text_info(context)[0]


def _dynamic_task_text_info(context: dict[str, Any]) -> tuple[str, int, bool]:
    task = context.get("dynamic_task_context")
    if not isinstance(task, dict):
        return "", 0, False
    parts = [task.get("name", ""), task.get("description", "")]
    inputs = task.get("inputs")
    schema = task.get("input_schema")
    schema_by_key = {
        item["key"]: item
        for item in (schema if isinstance(schema, list) else [])
        if isinstance(item, dict)
        and isinstance(item.get("key"), str)
    } if isinstance(schema, list) else {}
    if isinstance(inputs, dict):
        for key, value in inputs.items():
            field = schema_by_key.get(key, {})
            field_context = " ".join(
                str(field.get(name) or "")
                for name in ("label", "description", "type")
            )
            parts.append(
                f"{key} {field_context} "
                f"{json.dumps(value, ensure_ascii=True, default=str)}"
            )
    for field in schema_by_key.values():
        parts.append(" ".join(
            str(field.get(name) or "")
            for name in ("key", "label", "description", "type")
        ))
    for key in ("expected_deliverables", "completion_expectations"):
        values = task.get(key)
        if isinstance(values, list):
            parts.extend(str(value) for value in values if isinstance(value, str))
    rubric = task.get("rubric")
    if isinstance(rubric, dict) and isinstance(rubric.get("criteria"), list):
        parts.extend(
            " ".join(str(item.get(key) or "") for key in ("key", "name", "guidance"))
            for item in rubric["criteria"]
            if isinstance(item, dict)
        )
    supporting = task.get("supporting_artifacts")
    if isinstance(supporting, list):
        parts.extend(
            str(item.get("content", item.get("text", "")))[:4000]
            for item in supporting
            if isinstance(item, dict)
            and isinstance(item.get("content", item.get("text")), str)
        )
    text = " ".join(
        part.strip() for part in parts if isinstance(part, str) and part.strip()
    )
    return (
        text[:MAX_DYNAMIC_TASK_CONTEXT_CHARS],
        len(text),
        len(text) > MAX_DYNAMIC_TASK_CONTEXT_CHARS,
    )


def has_product_cues(text: str) -> bool:
    return _PRODUCT_CUES.search(text) is not None


def product_identity_required(
    db: Session,
    *,
    tenant_id: int,
    text: str,
) -> bool:
    products = db.query(Product.name).filter(
        Product.tenant_id == tenant_id,
    ).all()
    if not products:
        return False
    lowered_text = text.casefold()
    return has_product_cues(text) or any(
        product_name.casefold() in lowered_text
        for (product_name,) in products
    )


def tenant_has_products(db: Session, *, tenant_id: int) -> bool:
    return db.query(Product.id).filter(Product.tenant_id == tenant_id).first() is not None


def _query_text(
    category: str,
    source_text: str,
    context: dict[str, Any],
    *,
    retry: bool,
) -> str:
    frames = _CATEGORY_QUERY_FRAMES.get(category)
    frame = frames[int(retry)] if frames else (
        f"reference standards requirements {category.replace('_', ' ')}"
        if retry
        else f"approved role-specific guidance {category.replace('_', ' ')}"
    )
    context_parts = [
        _context_text(context, key)[:300]
        for key in _CATEGORY_CONTEXT_KEYS.get(category, ())
    ]
    task_context = _dynamic_task_text(context)
    excerpt = " ".join(source_text.split())[:MAX_QUERY_SOURCE_CHARS]
    query = " ".join(part for part in (excerpt, *context_parts, task_context, frame) if part)
    return query[:4000]


def _responsibility_query_text(
    responsibilities: list[dict[str, Any]],
    context: dict[str, Any],
    *,
    retry: bool,
) -> str:
    responsibility_text = " ".join(
        " ".join(
            str(value)
            for value in (
                item.get("title", ""),
                item.get("description", ""),
                *item.get("expected_outcomes", []),
                *item.get("applicable_conditions", []),
            )
            if value
        )
        for item in responsibilities
    )
    context_text = " ".join(
        _context_text(context, key)[:300]
        for key in ("brand", "product_name", "task_type", "platform", "task_objective")
    )
    frame = (
        "authoritative approved evidence supporting responsibility requirements"
        if retry
        else "approved evidence to assess professional responsibilities"
    )
    return " ".join((responsibility_text, context_text, frame))[:4000]


def _evidence_need_id(task_version_id: Any, source_type: str, source_key: str) -> str:
    identity = f"{task_version_id or 'unversioned'}:{source_type}:{source_key}"
    return f"evn_{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:16]}"


def _evidence_need_query(requirement: str, primary_text: str = "") -> str:
    return " ".join(
        part
        for part in (
            requirement.strip(),
            " ".join(primary_text.split())[:MAX_QUERY_SOURCE_CHARS],
            "authoritative evidence requirements",
        )
        if part
    )[:MAX_EVIDENCE_NEED_QUERY_CHARS]


def _reference_constraints(items: list[dict[str, Any]]) -> list[EvidenceNeedReference]:
    constraints: dict[tuple[int, int], EvidenceNeedReference] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            reference_id = int(item["reference_id"])
            version = int(item["version"])
        except (KeyError, TypeError, ValueError):
            continue
        status = item.get("status", "available")
        if status not in {"available", "stale", "unavailable", "unapproved", "context_mismatch"}:
            status = "unavailable"
        constraints[(reference_id, version)] = EvidenceNeedReference(
            reference_id=reference_id,
            version=version,
            status=status,
        )
    return list(constraints.values())


def _build_evidence_needs(
    *,
    task: dict[str, Any],
    task_version_id: Any,
    responsibilities: list[dict[str, Any]],
    primary_submission_text: str,
    work_type: str,
) -> tuple[EvidenceNeed, ...]:
    task_references = [
        item for item in task.get("references", [])
        if isinstance(item, dict)
    ] if isinstance(task.get("references"), list) else []
    task_constraints = _reference_constraints(task_references)
    needs: list[EvidenceNeed] = []

    def add(
        source_type: str,
        source_key: str,
        requirement: str,
        *,
        authoritative: bool | None = None,
        submission_required: bool = False,
        submission_provided: bool = False,
        responsibility_ids: list[str] | None = None,
        criterion_ids: list[str] | None = None,
        reference_constraints: list[EvidenceNeedReference] | None = None,
    ) -> None:
        requirement = " ".join(requirement.split())
        if not requirement:
            return
        needs.append(EvidenceNeed(
            id=_evidence_need_id(task_version_id, source_type, source_key),
            source_type=source_type,
            source_key=source_key,
            requirement=requirement[:2000],
            retrieval_query=_evidence_need_query(requirement, primary_submission_text),
            authoritative_required=(
                bool(_AUTHORITATIVE_CUES.search(requirement))
                if authoritative is None else authoritative
            ),
            submission_information_required=submission_required,
            submission_information_provided=submission_provided,
            responsibility_ids=responsibility_ids or [],
            rubric_criterion_ids=criterion_ids or [],
            reference_constraints=reference_constraints or task_constraints,
        ))

    task_name = str(task.get("name") or "").strip()
    task_description = str(task.get("description") or "").strip()
    if task_description:
        add("task_description", "description", f"{task_name}: {task_description}")

    schema = task.get("input_schema")
    inputs = task.get("inputs")
    schema_items = schema if isinstance(schema, list) else []
    input_values = inputs if isinstance(inputs, dict) else {}
    submission_content_provided = _has_submission_content(
        primary_submission_text,
        input_values,
    )
    for field in schema_items:
        if not isinstance(field, dict) or not isinstance(field.get("key"), str):
            continue
        key = field["key"]
        label = str(field.get("label") or key)
        details = " ".join(
            str(field.get(name) or "").strip()
            for name in ("description", "type")
            if field.get(name)
        )
        value = input_values.get(key)
        value_text = json.dumps(value, ensure_ascii=True, default=str) if key in input_values else "not supplied"
        requirement = f"{label} ({key}) {details}; typed input value: {value_text}"
        # A selected catalog identity scopes retrieval. The criterion or task supplies
        # the product claim that needs authoritative evidence.
        authoritative = False if field.get("type") == "product" else None
        add(
            "input_field",
            key,
            requirement,
            authoritative=authoritative,
            submission_required=bool(field.get("required")),
            submission_provided=_has_submission_value(value),
        )
        if key in input_values:
            add("typed_input", key, f"{label} supplied value: {value_text}", authoritative=authoritative)
    for key, value in input_values.items():
        if key not in {item.get("key") for item in schema_items if isinstance(item, dict)}:
            add(
                "typed_input",
                str(key),
                f"Task input {key}: {json.dumps(value, ensure_ascii=True, default=str)}",
            )

    for index, value in enumerate(task.get("expected_deliverables", []) or []):
        if isinstance(value, str):
            add(
                "expected_deliverable",
                str(index),
                value,
                submission_required=True,
                submission_provided=submission_content_provided,
            )
    for index, value in enumerate(task.get("completion_expectations", []) or []):
        if isinstance(value, str):
            add(
                "completion_expectation",
                str(index),
                value,
                submission_required=True,
                submission_provided=submission_content_provided,
            )

    for item in responsibilities:
        if not isinstance(item, dict):
            continue
        responsibility_id = str(item.get("responsibility_id", item.get("id", "")))
        version = item.get("responsibility_version", item.get("version", ""))
        requirement = " ".join(
            str(value)
            for value in (
                item.get("title"),
                item.get("description"),
                *(item.get("expected_outcomes") or []),
                *(item.get("applicable_conditions") or []),
            )
            if isinstance(value, str) and value.strip()
        )
        own_constraints = _reference_constraints(
            item.get("supporting_references", [])
            if isinstance(item.get("supporting_references"), list) else []
        )
        add(
            "responsibility",
            f"{responsibility_id}:v{version}",
            requirement,
            authoritative=item.get("requirement_level") == "mandatory" or None,
            responsibility_ids=[responsibility_id] if responsibility_id else [],
            reference_constraints=[*task_constraints, *own_constraints],
        )

    rubric = task.get("rubric")
    criteria = rubric.get("criteria", []) if isinstance(rubric, dict) else []
    for item in criteria if isinstance(criteria, list) else []:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or item.get("criterion_key") or "")
        requirement = " ".join(
            str(item.get(name) or "")
            for name in ("name", "guidance", "description")
            if item.get(name)
        )
        add(
            "rubric_criterion",
            key or str(len(needs)),
            requirement or key,
            authoritative=None,
            criterion_ids=[key] if key else [],
        )

    if primary_submission_text.strip():
        sentences = [
            sentence.strip()
            for sentence in re.split(r"(?<=[.!?])\s+", primary_submission_text)
            if sentence.strip()
        ]
        for index, sentence in enumerate(sentences[:20]):
            add(
                "primary_submission",
                f"{index}:{hashlib.sha256(sentence.encode('utf-8')).hexdigest()[:8]}",
                f"Primary submission evidence: {sentence}",
            )
    elif work_type == "image":
        image_criteria = " ".join(
            str(item.get(name) or "")
            for item in criteria if isinstance(item, dict)
            for name in ("name", "guidance")
            if item.get(name)
        )
        add(
            "primary_submission",
            "primary-image-review",
            f"Evaluate the visible primary image against the supplied criteria. {image_criteria}",
            authoritative=False,
        )

    for artifact in task.get("supporting_artifacts", []) or []:
        if not isinstance(artifact, dict):
            continue
        artifact_id = str(artifact.get("artifact_id", artifact.get("id", "unknown")))
        content_type = str(artifact.get("content_type") or "")
        content = artifact.get("content", artifact.get("text"))
        if isinstance(content, str) and content.strip() and content_type in {
            "text/plain", "text/markdown", "text/x-markdown", ""
        }:
            add(
                "supporting_markdown",
                artifact_id,
                f"Authorized supporting Markdown evidence: {content[:4000]}",
                authoritative=False,
            )
        elif content_type in {"image/jpeg", "image/png"}:
            needs.append(EvidenceNeed(
                id=_evidence_need_id(task_version_id, "supporting_image", artifact_id),
                source_type="supporting_image",
                source_key=artifact_id,
                requirement="Supporting image attached; visual content was not supplied to the evaluator.",
                authoritative_required=False,
                retrieval_query="",
                reference_constraints=task_constraints,
            ))
    return tuple(needs)


def build_retrieval_plan(
    *,
    tenant_id: int,
    subrole: str,
    submission_text: str,
    context: dict[str, Any] | None = None,
    work_type: str = "text",
    product_id: int | None = None,
    product_identity_required: bool = False,
    include_product_truth: bool = True,
    available_categories: set[str] | None = None,
    responsibilities: list[dict[str, Any]] | None = None,
    primary_submission_text: str | None = None,
    requesting_user_id: int | None = None,
    authorization_operation: str = "retrieve",
) -> AdaptiveRetrievalPlan:
    context_values = context or {}
    _, dynamic_task_context_chars, dynamic_task_context_truncated = _dynamic_task_text_info(
        context_values
    )
    brand = _context_text(context_values, "brand") or None
    task_type = _context_text(context_values, "task_type") or None
    creative_brief = _context_text(context_values, "creative_brief")
    platform = _context_text(context_values, "platform")
    task_text = " ".join((task_type or "", platform, _context_text(context_values, "task_objective")))
    content = submission_text.casefold()
    reasons: dict[str, str] = {}

    if brand or subrole == "copywriter" or re.search(r"\b(?:brand|voice|tone)\b", content):
        reasons["brand_guidelines"] = "Brand or voice context is present; brand guidance is mandatory for copywriting."
    product_context_requested = (
        product_id is not None
        or subrole == "copywriter"
        or bool(_PRODUCT_CUES.search(submission_text))
    )
    if (
        product_context_requested
        and include_product_truth
        and not product_identity_required
    ):
        reasons["product_truth"] = "Copywriting or product/claim language requires verified factual evidence."
    if platform or task_type or _PLATFORM_CUES.search(task_text) or _PLATFORM_CUES.search(submission_text):
        reasons["platform_guidelines"] = "A platform or channel-specific task/context is present."
    if creative_brief or _CREATIVE_CUES.search(task_text) or _CREATIVE_CUES.search(submission_text):
        reasons["creative_brief"] = "Brief, audience, campaign, or objective context is present."
    if (
        task_type in {"meta_ad", "social_caption", "video_script"}
        or _EXAMPLE_CUES.search(submission_text)
    ):
        reasons["approved_copy"] = "Task type or submission requests task-specific approved examples."
    for category in available_categories or set():
        if category not in reasons:
            reasons[category] = "Approved references are configured for this tenant and professional role."
    if not reasons:
        reasons["brand_guidelines"] = "Shared brand guidance is the default when no stronger cue is available."
        fallback_category = _SUBROLE_FALLBACK_CATEGORY.get(subrole)
        if fallback_category is not None:
            reasons[fallback_category] = "Subrole fallback category selected because no stronger cue was found."

    mandatory_minimums = (
        {
            "brand_guidelines": 1,
            "product_truth": 1 if product_id is not None else 2,
        }
        if subrole == "copywriter"
        else {}
    )
    category_order = sorted(
        reasons,
        key=lambda category: (CATEGORY_PRIORITY.get(category, 99), category),
    )
    planned_categories = tuple(
        PlannedCategory(
            category=category,
            reason=reasons[category],
            query=_query_text(category, submission_text, context_values, retry=False),
            retry_query=_query_text(category, submission_text, context_values, retry=True),
            mandatory_minimum=mandatory_minimums.get(category, 0),
        )
        for category in category_order
    )
    responsibility_queries: list[PlannedResponsibilityQuery] = []
    task_references: list[PlannedTaskReference] = []
    unavailable_task_references: list[tuple[int, int, str]] = []
    task_context = context_values.get("dynamic_task_context")
    evidence_needs = _build_evidence_needs(
        task=task_context,
        task_version_id=task_context.get("task_version_id"),
        responsibilities=responsibilities or [],
        primary_submission_text=primary_submission_text or (
            submission_text if work_type == "text" else ""
        ),
        work_type=work_type,
    ) if isinstance(task_context, dict) else ()
    if isinstance(task_context, dict) and isinstance(task_context.get("references"), list):
        for item in task_context["references"]:
            if not isinstance(item, dict):
                continue
            try:
                reference_id = int(item["reference_id"])
                reference_version = int(item["version"])
            except (KeyError, TypeError, ValueError):
                continue
            if item.get("available") is True:
                task_references.append(PlannedTaskReference(
                    reference_id=reference_id,
                    version=reference_version,
                    required=bool(item.get("required")),
                ))
            else:
                unavailable_task_references.append((
                    reference_id,
                    reference_version,
                    str(item.get("status") or "unavailable"),
                    bool(item.get("required")),
                ))
    available_reference_ids: set[int] = set()
    unavailable_reference_ids: set[int] = set()
    for requirement_level in ("mandatory", "advisory"):
        level_responsibilities = [
            item
            for item in responsibilities or []
            if item.get("requirement_level") == requirement_level
        ]
        reference_versions: dict[int, int] = {}
        for item in level_responsibilities:
            for reference in item.get("supporting_references", []):
                if reference.get("status") == "available":
                    reference_id = int(reference["reference_id"])
                    reference_versions[reference_id] = int(reference["version"])
                    available_reference_ids.add(reference_id)
                else:
                    unavailable_reference_ids.add(int(reference["reference_id"]))
        if not reference_versions:
            continue
        responsibility_queries.append(
            PlannedResponsibilityQuery(
                requirement_level=requirement_level,
                query=_responsibility_query_text(level_responsibilities, context_values, retry=False),
                retry_query=_responsibility_query_text(level_responsibilities, context_values, retry=True),
                reference_versions=tuple(sorted(reference_versions.items())),
            )
        )
    dynamic_context_present = isinstance(task_context, dict)
    missing_context = tuple(
        f"context:{field}"
        for field in ("brand", "task_type", "platform", "target_audience", "task_objective")
        if subrole == "copywriter"
        and not dynamic_context_present
        and not _context_text(context_values, field)
    )
    if product_identity_required and product_id is None:
        missing_context += ("context:product_id",)
    task_reference_context = " ".join(
        part
        for part in (
            _dynamic_task_text(context_values),
            brand or "",
            _context_text(context_values, "product_name"),
            "approved supporting evidence for this task",
        )
        if part
    )[:4000]
    return AdaptiveRetrievalPlan(
        tenant_id=tenant_id,
        brand=brand,
        product_id=product_id,
        subrole=subrole,
        task_type=task_type,
        work_type=work_type,
        categories=planned_categories,
        missing_context=missing_context,
        product_identity_required=product_identity_required,
        responsibility_queries=tuple(responsibility_queries),
        task_references=tuple(task_references),
        unavailable_task_references=tuple(unavailable_task_references),
        task_reference_query=task_reference_context,
        task_reference_retry_query=f"{task_reference_context} exact authoritative task reference requirements"[:4000],
        evidence_needs=evidence_needs,
        excluded_reference_ids=tuple(sorted(unavailable_reference_ids - available_reference_ids)),
        dynamic_task_context_chars=dynamic_task_context_chars,
        dynamic_task_context_truncated=dynamic_task_context_truncated,
        requesting_user_id=requesting_user_id,
        authorization_operation=authorization_operation,
    )


def _query_fingerprint(query: str) -> str:
    return hashlib.sha256(query.encode("utf-8")).hexdigest()[:12]


def empty_retrieval_diagnostics(plan: AdaptiveRetrievalPlan) -> dict[str, Any]:
    logger.info(
        "adaptive_retrieval_decision tenant_id=%s subrole=%s work_type=%s categories=%s "
        "covered=[] sources=0 retries=0 outcome=skipped_missing_context",
        plan.tenant_id,
        plan.subrole,
        plan.work_type,
        [planned.category for planned in plan.categories],
    )
    diagnostics = {
        "product_id": plan.product_id,
        "planned_categories": [
            {
                "category": planned.category,
                "reason": planned.reason,
                "mandatory_minimum": planned.mandatory_minimum,
            }
            for planned in plan.categories
        ],
        "covered_categories": [],
        "missing_categories": [planned.category for planned in plan.categories],
        "missing_context": list(plan.missing_context),
        "dynamic_task_context_max_chars": MAX_DYNAMIC_TASK_CONTEXT_CHARS,
        "dynamic_task_context_chars": plan.dynamic_task_context_chars,
        "dynamic_task_context_truncated": plan.dynamic_task_context_truncated,
        "missing_evidence": [
            f"Retrieval skipped because required {field.removeprefix('context:')} context is missing."
            for field in plan.missing_context
        ],
        "coverage_ratio": 0.0 if plan.categories else 1.0,
        "relevance": {
            "threshold": MIN_VECTOR_RELEVANCE,
            "selected_count": 0,
            "mean_score": None,
            "best_score": None,
        },
        "retry_limit": MAX_RETRIEVAL_RETRIES,
        "retries_used": 0,
        "retrieval_termination": "skipped_missing_context",
        "evidence_need_query_budget_termination": "not_started",
        "attempts": [],
        "sources": [],
        "evidence_needs": [need.model_dump(mode="json") for need in plan.evidence_needs],
        "evidence_need_coverage": [
            EvidenceNeedCoverage(
                need_id=need.id,
                requirement=need.requirement,
                authoritative_required=need.authoritative_required,
                submission_information_required=need.submission_information_required,
                submission_information_provided=need.submission_information_provided,
                retrieval_queries=[need.retrieval_query] if need.retrieval_query else [],
                reference_constraints=need.reference_constraints,
                coverage_status=(
                    "missing_submission_information"
                    if (
                        need.submission_information_required
                        and not need.submission_information_provided
                    )
                    else "not_attempted_budget"
                    if need.retrieval_query
                    else "not_required"
                ),
                missing_evidence=(
                    f"Required task information is missing: {need.requirement}"
                    if (
                        need.submission_information_required
                        and not need.submission_information_provided
                    ) else None
                ),
                responsibility_ids=need.responsibility_ids,
                rubric_criterion_ids=need.rubric_criterion_ids,
            ).model_dump(mode="json")
            for need in plan.evidence_needs
        ],
        "evidence_need_query_limit": plan.evidence_need_query_limit,
        "evidence_need_queries_used": 0,
        "evidence_need_query_calls": 0,
        "embedding_query_calls": 0,
        "embedding_unavailable_calls": 0,
    }
    if plan.responsibility_queries:
        diagnostics["responsibility_references"] = []
        diagnostics["responsibility_missing_evidence"] = []
    if plan.task_references or plan.unavailable_task_references:
        diagnostics["task_references"] = [
            {
                "reference_id": item.reference_id,
                "version": item.version,
                "required": item.required,
                "retrieved": False,
                "status": "retrieval_skipped",
            }
            for item in plan.task_references
        ] + [
            {
                "reference_id": reference_id,
                "version": version,
                "required": required,
                "retrieved": False,
                "status": reference_status,
            }
            for reference_id, version, reference_status, required in plan.unavailable_task_references
        ]
    return diagnostics


def _source_records(matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[int, dict[str, Any]] = {}
    for match in matches:
        document = match["document"]
        record = grouped.setdefault(
            document.id,
            {
                "source_id": document.id,
                "version": document.version,
                "category": document.category,
                "relevance_score": match["relevance_score"],
                "search_type": match["search_type"],
                "chunk_ids": [],
                "product_ids": document.product_ids,
            },
        )
        record["relevance_score"] = max(record["relevance_score"], match["relevance_score"])
        record["chunk_ids"].append(match["chunk"].id)
        if match["search_type"] == "vector":
            record["search_type"] = "vector"
    return sorted(
        grouped.values(),
        key=lambda record: (CATEGORY_PRIORITY.get(record["category"], 99), -record["relevance_score"], record["source_id"]),
    )


def retrieve_adaptively(
    db: Session,
    *,
    plan: AdaptiveRetrievalPlan,
    requested_versions: dict[int, int] | None = None,
    max_results: int = MAX_ADAPTIVE_RESULTS,
    preferred_reference_id: int | None = None,
) -> AdaptiveRetrievalResult:
    attempts: list[dict[str, Any]] = []
    matches_by_chunk: dict[int, dict[str, Any]] = {}
    category_counts: dict[str, int] = {}
    matches_by_need: dict[str, list[dict[str, Any]]] = {}
    queried_need_ids: set[str] = set()
    coverage_retries: dict[str, tuple[str, str]] = {}
    evidence_need_query_calls = 0
    embedding_stats = {"query_calls": 0, "unavailable_calls": 0}

    def run_query(planned: PlannedCategory, query: str, attempt_number: int) -> None:
        minimum = planned.mandatory_minimum
        query_matches = retrieve_reference_chunks(
            db,
            tenant_id=plan.tenant_id,
            brand=plan.brand,
            subrole=plan.subrole,
            task_type=plan.task_type,
            query_text=query,
            categories={planned.category},
            excluded_reference_ids=set(plan.excluded_reference_ids),
            product_id=plan.product_id,
            requested_versions=requested_versions,
            required_categories={planned.category} if minimum else None,
            required_category_minimums={planned.category: minimum} if minimum else None,
            max_results=max(CATEGORY_LIMITS.get(planned.category, 2), minimum, 1),
            embedding_stats=embedding_stats,
            requesting_user_id=plan.requesting_user_id,
            authorization_operation=plan.authorization_operation,
            requested_subrole=plan.subrole,
            preferred_reference_id=preferred_reference_id,
        )
        for match in query_matches:
            matches_by_chunk[match["chunk"].id] = match
        category_counts[planned.category] = len({
            match["chunk"].id
            for match in matches_by_chunk.values()
            if match["document"].category == planned.category
        })
        attempts.append({
            "category": planned.category,
            "attempt": attempt_number,
            "query_fingerprint": _query_fingerprint(query),
            "result_count": len(query_matches),
            "best_relevance": max(
                (match["relevance_score"] for match in query_matches),
                default=None,
            ),
            "search_types": sorted({match["search_type"] for match in query_matches}),
        })

    def run_responsibility_query(
        planned: PlannedResponsibilityQuery,
        query: str,
        attempt_number: int,
    ) -> None:
        versions = dict(planned.reference_versions)
        reference_ids = set(versions)
        query_matches = retrieve_reference_chunks(
            db,
            tenant_id=plan.tenant_id,
            brand=plan.brand,
            subrole=plan.subrole,
            task_type=plan.task_type,
            query_text=query,
            reference_ids=reference_ids,
            requested_versions=versions,
            required_reference_ids=reference_ids,
            product_id=plan.product_id,
            max_results=max(MAX_ADAPTIVE_RESULTS, len(reference_ids)),
            embedding_stats=embedding_stats,
            requesting_user_id=plan.requesting_user_id,
            authorization_operation=plan.authorization_operation,
            requested_subrole=plan.subrole,
        )
        for match in query_matches:
            matches_by_chunk[match["chunk"].id] = match
        attempts.append({
            "category": f"responsibility_{planned.requirement_level}",
            "attempt": attempt_number,
            "query_fingerprint": _query_fingerprint(query),
            "result_count": len(query_matches),
            "best_relevance": max(
                (match["relevance_score"] for match in query_matches),
                default=None,
            ),
            "search_types": sorted({match["search_type"] for match in query_matches}),
        })

    def run_task_reference_query(query: str, attempt_number: int) -> None:
        versions = {item.reference_id: item.version for item in plan.task_references}
        reference_ids = set(versions)
        if not reference_ids:
            return
        query_matches = retrieve_reference_chunks(
            db,
            tenant_id=plan.tenant_id,
            brand=plan.brand,
            subrole=plan.subrole,
            task_type=plan.task_type,
            query_text=query,
            reference_ids=reference_ids,
            requested_versions=versions,
            required_reference_ids={
                item.reference_id for item in plan.task_references if item.required
            },
            product_id=plan.product_id,
            max_results=max(MAX_ADAPTIVE_RESULTS, len(reference_ids)),
            embedding_stats=embedding_stats,
            requesting_user_id=plan.requesting_user_id,
            authorization_operation=plan.authorization_operation,
            requested_subrole=plan.subrole,
        )
        for match in query_matches:
            matches_by_chunk[match["chunk"].id] = match
        attempts.append({
            "category": "task_references",
            "attempt": attempt_number,
            "query_fingerprint": _query_fingerprint(query),
            "result_count": len(query_matches),
            "best_relevance": max(
                (match["relevance_score"] for match in query_matches),
                default=None,
            ),
            "search_types": sorted({match["search_type"] for match in query_matches}),
        })

    def run_evidence_need_query(
        need: EvidenceNeed,
        query: str,
        attempt_number: int,
    ) -> list[dict[str, Any]]:
        nonlocal evidence_need_query_calls
        versions_by_reference: dict[int, set[int]] = {}
        for item in need.reference_constraints:
            versions_by_reference.setdefault(item.reference_id, set()).add(item.version)
        conflicting_reference_ids = {
            reference_id for reference_id, versions in versions_by_reference.items()
            if len(versions) > 1
        }
        available_constraints = [
            item for item in need.reference_constraints
            if item.status == "available"
            and item.reference_id not in conflicting_reference_ids
        ]
        reference_ids = {item.reference_id for item in available_constraints}
        versions = {item.reference_id: item.version for item in available_constraints}
        if need.reference_constraints and not available_constraints:
            return []
        evidence_need_query_calls += 1
        query_matches = retrieve_reference_chunks(
            db,
            tenant_id=plan.tenant_id,
            brand=plan.brand,
            subrole=plan.subrole,
            task_type=plan.task_type,
            query_text=query,
            reference_ids=reference_ids or None,
            excluded_reference_ids=set(plan.excluded_reference_ids),
            requested_versions=versions or requested_versions,
            product_id=plan.product_id,
            max_results=2,
            embedding_stats=embedding_stats,
            requesting_user_id=plan.requesting_user_id,
            authorization_operation=plan.authorization_operation,
            requested_subrole=plan.subrole,
        )
        matches_by_need.setdefault(need.id, [])
        for match in query_matches:
            matches_by_chunk[match["chunk"].id] = match
            matches_by_need[need.id].append(match)
        attempts.append({
            "category": "evidence_need",
            "evidence_need_id": need.id,
            "attempt": attempt_number,
            "query_fingerprint": _query_fingerprint(query),
            "result_count": len(query_matches),
            "best_relevance": max(
                (match["relevance_score"] for match in query_matches),
                default=None,
            ),
            "search_types": sorted({match["search_type"] for match in query_matches}),
        })
        return query_matches

    for planned in plan.categories:
        run_query(planned, planned.query, 1)
    for planned in plan.responsibility_queries:
        run_responsibility_query(planned, planned.query, 1)
    if plan.task_references:
        run_task_reference_query(plan.task_reference_query, 1)

    prioritized_needs = sorted(
        plan.evidence_needs,
        key=lambda item: (
            0 if item.authoritative_required else 1,
            0 if item.responsibility_ids else 1,
            0 if item.rubric_criterion_ids else 1,
            item.source_type,
            item.id,
        ),
    )
    scheduled_needs = [
        item for item in prioritized_needs
        if item.retrieval_query and not (
            item.submission_information_required
            and not item.submission_information_provided
        )
    ][:plan.evidence_need_query_limit]
    for need in scheduled_needs:
        queried_need_ids.add(need.id)
        run_evidence_need_query(need, need.retrieval_query, 1)

    retries_used = 0
    mandatory_query = next(
        (planned for planned in plan.responsibility_queries if planned.requirement_level == "mandatory"),
        None,
    )
    missing_mandatory_refs = set(dict(mandatory_query.reference_versions)) - {
        match["document"].id for match in matches_by_chunk.values()
    } if mandatory_query is not None else set()
    retrieved_task_reference_ids = {
        (match["document"].id, match["document"].version)
        for match in matches_by_chunk.values()
    }
    missing_required_task_refs = {
        (item.reference_id, item.version) for item in plan.task_references if item.required
    } - retrieved_task_reference_ids
    evidence_retry_target = next(
        (
            need for need in scheduled_needs
            if need.authoritative_required and not matches_by_need.get(need.id)
        ),
        None,
    )
    retry_target = next(
        (
            planned
            for planned in plan.categories
            if category_counts.get(planned.category, 0) < max(planned.mandatory_minimum, 1)
        ),
        None,
    )
    if missing_mandatory_refs and mandatory_query is not None and retries_used < MAX_RETRIEVAL_RETRIES:
        run_responsibility_query(mandatory_query, mandatory_query.retry_query, 2)
        retries_used += 1
    elif missing_required_task_refs and retries_used < MAX_RETRIEVAL_RETRIES:
        run_task_reference_query(plan.task_reference_retry_query, 2)
        retries_used += 1
    elif evidence_retry_target is not None and retries_used < MAX_RETRIEVAL_RETRIES:
        retry_query = (
            f"authoritative evidence for requirement: "
            f"{evidence_retry_target.requirement[:1800]}"
        )[:MAX_EVIDENCE_NEED_QUERY_CHARS]
        retry_matches = run_evidence_need_query(evidence_retry_target, retry_query, 2)
        coverage_retries[evidence_retry_target.id] = (
            "no relevant passage matched the requirement query",
            "relevant evidence retrieved" if retry_matches else "still missing",
        )
        retries_used += 1
    elif retry_target is not None and retries_used < MAX_RETRIEVAL_RETRIES:
        run_query(retry_target, retry_target.retry_query, 2)
        retries_used += 1

    mandatory_reference_ids = {
        reference_id
        for planned in plan.responsibility_queries
        if planned.requirement_level == "mandatory"
        for reference_id, _ in planned.reference_versions
    }
    mandatory_reference_ids.update(
        item.reference_id for item in plan.task_references if item.required
    )
    matches = sorted(
        matches_by_chunk.values(),
        key=lambda match: (
            0 if match["document"].id in mandatory_reference_ids else 1,
            CATEGORY_PRIORITY.get(match["document"].category, 99),
            -match["relevance_score"],
            0 if match["document"].id == preferred_reference_id else 1,
            match["document"].id,
            match["chunk"].chunk_index,
        ),
    )[:max(
        max_results,
        len({item.reference_id for item in plan.task_references if item.required}),
    )]
    covered_categories = sorted({match["document"].category for match in matches})
    selected_category_counts = {
        category: sum(1 for match in matches if match["document"].category == category)
        for category in covered_categories
    }
    missing_categories = [
        planned.category
        for planned in plan.categories
        if selected_category_counts.get(planned.category, 0) < max(planned.mandatory_minimum, 1)
    ]
    missing_evidence = []
    for planned in plan.categories:
        count = selected_category_counts.get(planned.category, 0)
        minimum = max(planned.mandatory_minimum, 1)
        if count < minimum:
            label = planned.category.replace("_", " ")
            if count:
                missing_evidence.append(
                    f"Only {count} relevant approved {label} passage(s) matched; {minimum} required."
                )
            else:
                missing_evidence.append(
                    f"No relevant approved current-version {label} evidence matched the tenant, brand, subrole, and task filters."
                )
    for reference_id, version, reference_status, required in plan.unavailable_task_references:
        if required:
            missing_evidence.append(
                f"Required task reference {reference_id} v{version} is {reference_status}."
            )
    for item in plan.task_references:
        if item.required and (item.reference_id, item.version) not in {
            (match["document"].id, match["document"].version)
            for match in matches
        }:
            missing_evidence.append(
                f"Required approved task reference {item.reference_id} v{item.version} was not retrievable under the tenant, role, brand, product, and task filters."
            )
    if plan.missing_context:
        missing_evidence.extend(
            f"Missing {field.removeprefix('context:')} context required for this copywriting evaluation."
            for field in plan.missing_context
        )

    evidence_need_coverage: list[EvidenceNeedCoverage] = []
    provider_chunk_ids = {int(match["chunk"].id) for match in matches}
    for need in plan.evidence_needs:
        need_matches = matches_by_need.get(need.id, [])
        supplied_need_matches = [
            match for match in need_matches
            if int(match["chunk"].id) in provider_chunk_ids
        ]
        retrieved_locators: dict[tuple[int, int], ReferenceLocator] = {}
        for match in supplied_need_matches:
            document = match["document"]
            chunk = match["chunk"]
            pair = (int(document.id), int(document.version))
            locator = retrieved_locators.get(pair)
            if locator is None:
                locator = ReferenceLocator(
                    reference_id=int(document.id),
                    version=int(document.version),
                    title=str(document.title),
                    category=str(document.category),
                    status="available",
                )
                retrieved_locators[pair] = locator
            locator.chunk_ids.append(int(chunk.id))
            locator.excerpts.append(str(chunk.chunk_text))

        constraint_statuses = {item.status for item in need.reference_constraints}
        versions_by_reference: dict[int, set[int]] = {}
        for item in need.reference_constraints:
            versions_by_reference.setdefault(item.reference_id, set()).add(item.version)
        conflicting_reference_ids = {
            reference_id for reference_id, versions in versions_by_reference.items()
            if len(versions) > 1
        }
        if (
            need.submission_information_required
            and not need.submission_information_provided
        ):
            coverage_status = "missing_submission_information"
            missing_message = f"Required task information is missing: {need.requirement}"
        elif conflicting_reference_ids:
            coverage_status = "conflicting_requirements"
            missing_message = (
                "Pinned evidence associations require conflicting versions for reference(s): "
                + ", ".join(str(item) for item in sorted(conflicting_reference_ids))
            )
        elif not need.retrieval_query:
            coverage_status = "not_required"
            missing_message = None
        elif need.id not in queried_need_ids:
            coverage_status = "not_attempted_budget"
            missing_message = (
                f"Evidence retrieval budget was exhausted before checking: {need.requirement}"
                if need.authoritative_required else None
            )
        elif retrieved_locators:
            coverage_status = "retrieved"
            missing_message = None
        elif need_matches:
            coverage_status = "not_supplied_context_budget"
            missing_message = (
                "Relevant evidence was retrieved but did not fit the references supplied to the evaluator."
            )
        elif "stale" in constraint_statuses:
            coverage_status = "stale_reference"
            missing_message = f"Pinned evidence for this requirement is stale: {need.requirement}"
        elif constraint_statuses.intersection({"unavailable", "unapproved", "context_mismatch"}):
            coverage_status = "unavailable_reference"
            missing_message = f"Pinned evidence for this requirement is unavailable: {need.requirement}"
        elif need.authoritative_required:
            coverage_status = "missing_authoritative_knowledge"
            missing_message = f"No relevant authoritative evidence was retrieved for: {need.requirement}"
        else:
            coverage_status = "not_retrieved"
            missing_message = None

        retry_reason, retry_outcome = coverage_retries.get(need.id, (None, None))
        if need.authoritative_required and need.id in queried_need_ids and not retry_reason and not need_matches:
            if retries_used:
                retry_reason = "bounded retry was used for another required retrieval"
                retry_outcome = "not_attempted"
            else:
                retry_reason = "initial requirement query returned no relevant passage"
                retry_outcome = "retry budget unused"
        if retry_reason is None:
            if coverage_status == "retrieved":
                retry_reason = "no retry needed"
                retry_outcome = "initial requirement query was supplied to the evaluator"
            elif coverage_status in {"stale_reference", "unavailable_reference"}:
                retry_reason = "the pinned reference was not current or available"
                retry_outcome = "retrieval skipped for unavailable pinned evidence"
            elif coverage_status in {"not_attempted_budget", "not_supplied_context_budget"}:
                retry_reason = "the bounded query or provider-context budget was exhausted"
                retry_outcome = "not attempted for this requirement"
            elif coverage_status == "not_required":
                retry_reason = "no retrieval query applies to this artifact"
                retry_outcome = "not applicable"
            else:
                retry_reason = "no retry was scheduled for this non-mandatory need"
                retry_outcome = "initial retrieval result retained"
        coverage = EvidenceNeedCoverage(
            need_id=need.id,
            requirement=need.requirement,
            authoritative_required=need.authoritative_required,
            submission_information_required=need.submission_information_required,
            submission_information_provided=need.submission_information_provided,
            retrieval_queries=(
                [need.retrieval_query]
                + ([f"authoritative evidence for requirement: {need.requirement[:1800]}"]
                   if need.id in coverage_retries else [])
            ) if need.retrieval_query else [],
            reference_constraints=need.reference_constraints,
            retrieved_references=list(retrieved_locators.values()),
            coverage_status=coverage_status,
            missing_evidence=missing_message,
            retry_reason=retry_reason,
            retry_outcome=retry_outcome,
            responsibility_ids=need.responsibility_ids,
            rubric_criterion_ids=need.rubric_criterion_ids,
        )
        evidence_need_coverage.append(coverage)
        if missing_message and need.authoritative_required:
            missing_evidence.append(missing_message)
        if (
            need.submission_information_required
            and not need.submission_information_provided
            and missing_message
        ):
            missing_evidence.append(missing_message)

    relevance_scores = [match["relevance_score"] for match in matches]
    diagnostics = {
        "planned_categories": [
            {
                "category": planned.category,
                "reason": planned.reason,
                "mandatory_minimum": planned.mandatory_minimum,
            }
            for planned in plan.categories
        ],
        "covered_categories": covered_categories,
        "missing_categories": missing_categories,
        "missing_context": list(plan.missing_context),
        "dynamic_task_context_max_chars": MAX_DYNAMIC_TASK_CONTEXT_CHARS,
        "dynamic_task_context_chars": plan.dynamic_task_context_chars,
        "dynamic_task_context_truncated": plan.dynamic_task_context_truncated,
        "missing_evidence": missing_evidence,
        "coverage_ratio": round(
            len(covered_categories) / len(plan.categories),
            3,
        ) if plan.categories else 1.0,
        "relevance": {
            "threshold": MIN_VECTOR_RELEVANCE,
            "selected_count": len(matches),
            "mean_score": round(sum(relevance_scores) / len(relevance_scores), 6) if relevance_scores else None,
            "best_score": max(relevance_scores, default=None),
        },
        "retry_limit": MAX_RETRIEVAL_RETRIES,
        "retries_used": retries_used,
        "retrieval_termination": (
            "retry_limit_reached"
            if retries_used >= MAX_RETRIEVAL_RETRIES
            else "all_planned_queries_attempted"
        ),
        "evidence_need_query_budget_termination": (
            "evidence_need_query_limit_reached"
            if len(scheduled_needs) < sum(
                1 for item in prioritized_needs
                if item.retrieval_query and not (
                    item.submission_information_required
                    and not item.submission_information_provided
                )
            )
            else "all_scheduled_evidence_needs_attempted"
        ),
        "attempts": attempts,
        "sources": _source_records(matches),
        "product_id": plan.product_id,
        "evidence_needs": [need.model_dump(mode="json") for need in plan.evidence_needs],
        "evidence_need_coverage": [
            item.model_dump(mode="json") for item in evidence_need_coverage
        ],
        "evidence_need_query_limit": plan.evidence_need_query_limit,
        "evidence_need_queries_used": len(queried_need_ids),
        "evidence_need_query_calls": evidence_need_query_calls,
        "embedding_query_calls": embedding_stats["query_calls"],
        "embedding_unavailable_calls": embedding_stats["unavailable_calls"],
    }
    if plan.responsibility_queries:
        diagnostics["responsibility_references"] = [
            {
                "reference_id": reference_id,
                "version": version,
                "requirement_level": planned.requirement_level,
                "retrieved": any(
                    match["document"].id == reference_id
                    and match["document"].version == version
                    for match in matches
                ),
            }
            for planned in plan.responsibility_queries
            for reference_id, version in planned.reference_versions
        ]
    if plan.task_references or plan.unavailable_task_references:
        diagnostics["task_references"] = [
            {
                "reference_id": item.reference_id,
                "version": item.version,
                "required": item.required,
                "retrieved": any(
                    match["document"].id == item.reference_id
                    and match["document"].version == item.version
                    for match in matches
                ),
                "status": "available",
            }
            for item in plan.task_references
        ] + [
            {
                "reference_id": reference_id,
                "version": version,
                "required": required,
                "retrieved": False,
                "status": reference_status,
            }
            for reference_id, version, reference_status, required in plan.unavailable_task_references
        ]
    logger.info(
        "adaptive_retrieval_decision tenant_id=%s subrole=%s work_type=%s categories=%s "
        "covered=%s sources=%s retries=%s missing=%s",
        plan.tenant_id,
        plan.subrole,
        plan.work_type,
        [planned.category for planned in plan.categories],
        covered_categories,
        len(matches),
        retries_used,
        missing_categories,
    )
    return AdaptiveRetrievalResult(matches=matches, diagnostics=diagnostics)
