from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from sqlalchemy.orm import Session

from app.adaptive_retrieval import (
    AdaptiveRetrievalPlan,
    build_retrieval_plan,
    empty_retrieval_diagnostics,
    product_identity_required,
    retrieve_adaptively,
    tenant_has_products,
)
from app.ai_provider import ProviderError, ProviderOutputError, create_provider
from app.models import (
    CopywritingPilotConfig,
    EvaluationEvent,
    Membership,
    Product,
    RubricCriterion,
    RubricVersion,
    utc_now,
)
from app.responsibility_evaluation import (
    build_provider_responsibilities,
    validate_responsibility_assessments,
)
from app.reference_retrieval import CATEGORY_PRIORITY
from app.schemas import CopywritingReviewDraft

COPYWRITING_CATEGORY_PRIORITY = CATEGORY_PRIORITY

SCORING_ANCHORS = {
    0: "Fails the criterion or directly conflicts with the brief or approved requirements.",
    1: "Has major gaps that make the criterion ineffective.",
    2: "Partly meets the criterion but has significant, actionable deficiencies.",
    3: "Meets the core requirement with noticeable room for improvement.",
    4: "Meets the requirement strongly with only minor refinements needed.",
    5: "Meets the requirement exceptionally and consistently.",
}

COPYWRITING_CRITERIA = [
    {
        "key": "brand_voice_alignment",
        "name": "Brand Voice Alignment",
        "guidance": "Assess tone, style, vocabulary, and restrictions against approved brand guidelines.",
        "weight": 15,
    },
    {
        "key": "brief_adherence",
        "name": "Brief Adherence",
        "guidance": "Assess the stated audience, objective, required messages, and explicit constraints.",
        "weight": 20,
    },
    {
        "key": "factual_product_accuracy",
        "name": "Factual/Product Accuracy",
        "guidance": "Verify every factual and product claim against approved product truth; do not infer missing facts.",
        "weight": 20,
    },
    {
        "key": "clarity_readability",
        "name": "Clarity & Readability",
        "guidance": "Assess plain language, structure, comprehension, and unnecessary complexity.",
        "weight": 15,
    },
    {
        "key": "persuasiveness_cta",
        "name": "Persuasiveness & CTA",
        "guidance": "Assess relevance of the value proposition, credibility, and clarity of the call to action.",
        "weight": 10,
    },
    {
        "key": "creativity_originality",
        "name": "Creativity & Originality",
        "guidance": "Assess distinctiveness and freshness without rewarding unsupported claims or brief violations.",
        "weight": 10,
    },
    {
        "key": "platform_suitability",
        "name": "Platform Suitability",
        "guidance": "Assess fit for the stated platform, format, audience expectations, and approved platform rules.",
        "weight": 10,
    },
]

COPYWRITING_GATES = {
    "factual_product_accuracy": 4,
    "brief_adherence": 3,
    "critical_unsupported_claims": "block",
}


class CopywritingEvaluationFailure(Exception):
    def __init__(self, reason: str, *, provider_failure: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.provider_failure = provider_failure


def calculate_weighted_score(criteria: list[dict[str, Any]]) -> float:
    if not criteria:
        raise ValueError("At least one criterion is required")
    weights = [item["weight"] for item in criteria]
    if sum(weights) != 100:
        raise ValueError("Rubric criterion weights must total 100")
    if any(
        not isinstance(item["score"], int)
        or isinstance(item["score"], bool)
        or not 0 <= item["score"] <= 5
        for item in criteria
    ):
        raise ValueError("Criterion scores must be integers from 0 to 5")
    return round(sum(item["weight"] * item["score"] / 5 for item in criteria), 2)


def validate_copywriting_rubric(
    criteria: list[Any],
    passing_threshold: int,
    mandatory_gates: dict[str, Any] | None = None,
) -> None:
    expected_keys = {item["key"] for item in COPYWRITING_CRITERIA}
    actual_keys = {
        item.criterion_key
        if hasattr(item, "criterion_key")
        else item.key if hasattr(item, "key") else item["key"]
        for item in criteria
    }
    weights = [
        item.weight if hasattr(item, "weight") else item["weight"]
        for item in criteria
    ]
    if actual_keys != expected_keys:
        raise ValueError("Copywriting rubric must include each required criterion exactly once")
    if len(actual_keys) != len(criteria) or sum(weights) != 100:
        raise ValueError("Copywriting rubric criteria must be unique and weights must total 100")
    if not 0 <= passing_threshold <= 100:
        raise ValueError("Passing threshold must be between 0 and 100")
    gates = mandatory_gates or COPYWRITING_GATES
    try:
        factual_gate = int(gates.get("factual_product_accuracy", 0))
        brief_gate = int(gates.get("brief_adherence", 0))
    except (TypeError, ValueError) as exc:
        raise ValueError("Copywriting gates must include numeric factual and brief thresholds") from exc
    if factual_gate < 4 or brief_gate < 3 or gates.get("critical_unsupported_claims") != "block":
        raise ValueError("Copywriting mandatory gates cannot be weakened")
    for item in criteria:
        anchors = item.scoring_anchors if hasattr(item, "scoring_anchors") else item["scoring_anchors"]
        if set(anchors) != set(range(6)) and set(map(int, anchors)) != set(range(6)):
            raise ValueError("Every copywriting criterion must define scoring anchors from 0 through 5")


def ensure_copywriting_rubric(
    db: Session,
    tenant_id: int,
    subrole: str = "copywriter",
    *,
    commit: bool = True,
) -> RubricVersion:
    rubric = db.query(RubricVersion).filter(
        RubricVersion.tenant_id == tenant_id,
        RubricVersion.work_type == "text",
        RubricVersion.subrole == subrole,
        RubricVersion.evaluation_type == "copywriting",
        RubricVersion.is_active.is_(True),
    ).first()
    if rubric is not None:
        return rubric
    rubric = RubricVersion(
        tenant_id=tenant_id,
        version="copywriting-v1",
        work_type="text",
        subrole=subrole,
        evaluation_type="copywriting",
        passing_threshold=80,
        mandatory_gates=dict(COPYWRITING_GATES),
        is_active=True,
        criteria=[
            RubricCriterion(
                criterion_key=item["key"],
                name=item["name"],
                guidance=item["guidance"],
                weight=item["weight"],
                scoring_anchors=dict(SCORING_ANCHORS),
            )
            for item in COPYWRITING_CRITERIA
        ],
    )
    db.add(rubric)
    if commit:
        db.commit()
    else:
        db.flush()
    db.refresh(rubric)
    return rubric


def ensure_pilot_config(db: Session, tenant_id: int) -> CopywritingPilotConfig:
    config = db.query(CopywritingPilotConfig).filter(
        CopywritingPilotConfig.tenant_id == tenant_id
    ).first()
    if config is not None:
        return config
    reviewer_user_id = db.query(Membership.user_id).filter(
        Membership.tenant_id == tenant_id,
        Membership.role.in_(["admin", "mekanic"]),
    ).order_by(Membership.user_id.asc()).scalar()
    config = CopywritingPilotConfig(
        tenant_id=tenant_id,
        reviewer_user_id=reviewer_user_id,
    )
    db.add(config)
    db.commit()
    db.refresh(config)
    return config


def retrieve_copywriting_references(
    db: Session,
    *,
    tenant_id: int,
    brand: str,
    subrole: str,
    task_type: str,
    submission_text: str,
    requested_versions: dict[int, int],
    product_id: int | None = None,
) -> list[dict[str, Any]]:
    references, _ = _retrieve_copywriting_references(
        db,
        tenant_id=tenant_id,
        brand=brand,
        subrole=subrole,
        task_type=task_type,
        submission_text=submission_text,
        requested_versions=requested_versions,
        product_id=product_id,
    )
    return references


def _group_copywriting_matches(matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[int, dict[str, Any]] = {}
    for match in matches:
        document = match["document"]
        chunk = match["chunk"]
        reference = grouped.get(document.id)
        if reference is None:
            reference = {
                "id": document.id,
                "source_id": document.id,
                "slug": document.slug,
                "title": document.title,
                "markdown_content": "",
                "subrole": document.subrole,
                "category": document.category,
                "brand": document.brand,
                "task_type": document.task_type,
                "approval_status": document.approval_status,
                "version": document.version,
                "priority": COPYWRITING_CATEGORY_PRIORITY.get(document.category, 99),
                "relevance_score": match["relevance_score"],
                "chunk_ids": [],
                "search_types": [],
                "product_ids": document.product_ids,
            }
            grouped[document.id] = reference
        reference["markdown_content"] += f"\n\n{chunk.chunk_text}"
        reference["relevance_score"] = max(reference["relevance_score"], match["relevance_score"])
        reference["chunk_ids"].append(chunk.id)
        reference["search_types"].append(match["search_type"])
    return sorted(
        grouped.values(),
        key=lambda item: (
            item["priority"],
            -item["relevance_score"],
            item["slug"],
            -item["version"],
        ),
    )


def _retrieve_copywriting_references(
    db: Session,
    *,
    tenant_id: int,
    brand: str,
    subrole: str,
    task_type: str,
    submission_text: str,
    requested_versions: dict[int, int],
    context: dict[str, Any] | None = None,
    plan: AdaptiveRetrievalPlan | None = None,
    product_id: int | None = None,
    require_product_identity: bool = False,
    responsibilities: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    retrieval_context = dict(context or {})
    retrieval_context.update({"brand": brand, "task_type": task_type})
    if plan is None:
        plan = build_retrieval_plan(
            tenant_id=tenant_id,
            subrole=subrole,
            submission_text=submission_text,
            context=retrieval_context,
            work_type="text",
            product_id=product_id,
            product_identity_required=require_product_identity,
            include_product_truth=(
                product_id is not None
                or not tenant_has_products(
                    db,
                    tenant_id=tenant_id,
                )
            ),
            responsibilities=responsibilities,
        )
    adaptive_result = retrieve_adaptively(
        db,
        plan=plan,
        requested_versions=requested_versions,
    )
    return _group_copywriting_matches(adaptive_result.matches), adaptive_result.diagnostics


def _find_reference_conflicts(references: list[dict[str, Any]]) -> list[dict[str, Any]]:
    facts: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for reference in references:
        if reference["category"] != "product_truth":
            continue
        for line in reference["markdown_content"].splitlines():
            match = re.match(r"^\s*(?:[-*]\s*)?([A-Za-z][A-Za-z0-9 /_-]{1,60})\s*:\s*(\S.*)\s*$", line)
            if match is None:
                continue
            attribute = re.sub(r"\s+", " ", match.group(1).strip().casefold())
            value = match.group(2).strip()
            facts.setdefault(attribute, {}).setdefault(value.casefold(), []).append({
                "reference_id": reference["id"],
                "version": reference["version"],
                "quote": line.strip(),
            })
    conflicts = []
    for attribute, values in facts.items():
        if len(values) > 1:
            conflicts.append({
                "attribute": attribute,
                "values": [
                    {"value": entries[0]["quote"].split(":", 1)[1].strip(), "evidence": entries}
                    for entries in values.values()
                ],
            })
    return conflicts


def _validate_draft(
    draft: CopywritingReviewDraft,
    *,
    source_text: str,
    creative_brief: str,
    criteria: list[RubricCriterion],
    references: list[dict[str, Any]],
    responsibilities: list[dict[str, Any]],
) -> None:
    expected = {item.criterion_key for item in criteria}
    actual = [item.criterion_key for item in draft.criteria]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise CopywritingEvaluationFailure("invalid_provider_output")
    allowed_references = {item["id"]: item["markdown_content"] for item in references}
    for finding in draft.criteria:
        for evidence in finding.evidence:
            evidence_text = source_text if evidence.source_type == "submission" else creative_brief
            if evidence.submission_quote not in evidence_text:
                raise CopywritingEvaluationFailure("invalid_provider_evidence")
            if evidence.reference_id is not None:
                reference_text = allowed_references.get(evidence.reference_id)
                if reference_text is None or evidence.reference_quote not in reference_text:
                    raise CopywritingEvaluationFailure("invalid_provider_evidence")
    for claim in draft.claims:
        if claim.submission_quote not in source_text:
            raise CopywritingEvaluationFailure("invalid_provider_evidence")
        cited_references: set[int] = set()
        for evidence in claim.evidence:
            if evidence.submission_quote not in source_text:
                raise CopywritingEvaluationFailure("invalid_provider_evidence")
            if evidence.reference_id is not None:
                reference_text = allowed_references.get(evidence.reference_id)
                if reference_text is None or evidence.reference_quote not in reference_text:
                    raise CopywritingEvaluationFailure("invalid_provider_evidence")
                cited_references.add(evidence.reference_id)
        if claim.status == "supported" and not cited_references:
            raise CopywritingEvaluationFailure("invalid_provider_evidence")
        if claim.status == "conflicting" and len(cited_references) < 2:
            raise CopywritingEvaluationFailure("invalid_provider_evidence")
    try:
        validate_responsibility_assessments(
            draft.responsibility_assessments,
            responsibilities,
            evidence_source="submission_text",
            source_text=source_text,
        )
    except ValueError as exc:
        raise CopywritingEvaluationFailure("invalid_provider_evidence") from exc


def _event_result(
    *,
    status: str,
    overall_score: float | None,
    rubric: RubricVersion,
    references: list[dict[str, Any]],
    missing_references: list[str],
    reference_conflicts: list[dict[str, Any]],
    retrieval_diagnostics: dict[str, Any] | None = None,
    criteria_results: list[dict[str, Any]] | None = None,
    claims: list[dict[str, Any]] | None = None,
    responsibility_assessments: list[dict[str, Any]] | None = None,
    responsibility_missing_evidence: list[str] | None = None,
) -> dict[str, Any]:
    result = {
        "kind": "copywriting",
        "status": status,
        "overall_score": overall_score,
        "passing_threshold": rubric.passing_threshold,
        "mandatory_gates": dict(rubric.mandatory_gates),
        "criteria": criteria_results or [],
        "claims": claims or [],
        "reference_conflicts": reference_conflicts,
        "missing_references": missing_references,
        "missing_evidence": list((retrieval_diagnostics or {}).get("missing_evidence", [])),
        "retrieval_diagnostics": retrieval_diagnostics or {},
        "references": [
            {
                "id": item["id"],
                "title": item["title"],
                "category": item["category"],
                "brand": item["brand"],
                "task_type": item["task_type"],
                "subrole": item["subrole"],
                "version": item["version"],
                "priority": item["priority"],
                "source_id": item["source_id"],
                "relevance_score": item["relevance_score"],
                "product_ids": item["product_ids"],
            }
            for item in references
        ],
        "rubric_version": rubric.version,
    }
    if responsibility_assessments is not None:
        result["responsibility_assessments"] = responsibility_assessments
    if responsibility_missing_evidence is not None:
        result["responsibility_missing_evidence"] = responsibility_missing_evidence
    return result


def evaluate_copywriting(
    db: Session,
    *,
    tenant_id: int,
    user_id: int,
    authorization_user_id: int | None = None,
    subrole: str,
    submission_id: int,
    revision_id: int | None = None,
    source_text: str,
    context: dict[str, str],
    requested_versions: dict[int, int],
    rubric: RubricVersion,
    structured_responsibilities: list[dict[str, Any]] | None = None,
    responsibility_snapshot: dict[str, Any] | None = None,
) -> EvaluationEvent:
    if not source_text.strip():
        raise CopywritingEvaluationFailure("text_required")
    if len(source_text) > 40000:
        raise CopywritingEvaluationFailure("text_too_long")
    criteria = sorted(rubric.criteria, key=lambda criterion: criterion.criterion_key)
    try:
        validate_copywriting_rubric(criteria, rubric.passing_threshold, rubric.mandatory_gates)
    except (TypeError, ValueError) as exc:
        raise CopywritingEvaluationFailure("rubric_not_configured") from exc

    try:
        product_id = (
            int(context["product_id"])
            if context.get("product_id")
            else None
        )
    except (TypeError, ValueError) as exc:
        raise CopywritingEvaluationFailure("product_not_found") from exc

    product = None
    if product_id is not None:
        product = db.query(Product).filter(
            Product.id == product_id,
            Product.tenant_id == tenant_id,
        ).first()
        if product is None:
            raise CopywritingEvaluationFailure("product_not_found")
        if product.brand.casefold() != context.get("brand", "").casefold():
            raise CopywritingEvaluationFailure("product_brand_mismatch")

    evaluation_context = dict(context)
    retrieval_context = dict(context)
    if product is not None:
        evaluation_context["product_id"] = str(product.id)
        evaluation_context["product_name"] = product.name
        product_attributes_text = " ".join(
            f"{key} {value}" for key, value in sorted(product.attributes.items())
        )
        evaluation_context["product_attributes_text"] = product_attributes_text
        retrieval_context["product_name"] = product.name
        retrieval_context["product_attributes_text"] = product_attributes_text
    product_context_text = source_text + "\n" + context.get("creative_brief", "")
    require_product_identity = product is None and product_identity_required(
        db,
        tenant_id=tenant_id,
        text=product_context_text,
    )
    include_product_truth = (
        product_id is not None
        or not tenant_has_products(
            db,
            tenant_id=tenant_id,
        )
    )
    plan = build_retrieval_plan(
        tenant_id=tenant_id,
        subrole=subrole,
        submission_text=product_context_text,
        context=retrieval_context,
        work_type="text",
        product_id=product_id,
        product_identity_required=require_product_identity,
        include_product_truth=include_product_truth,
        responsibilities=structured_responsibilities,
        requesting_user_id=authorization_user_id or user_id,
        authorization_operation="evaluate",
    )
    initial_responsibilities, initial_responsibility_missing = build_provider_responsibilities(
        structured_responsibilities or [],
        [],
    )
    if len(json.dumps(initial_responsibilities, ensure_ascii=True)) > 24000:
        raise CopywritingEvaluationFailure("responsibility_context_too_large")
    missing_context = [
        f"context:{field}"
        for field in ("brand", "task_type", "platform", "target_audience", "task_objective")
        if not context.get(field, "").strip()
    ]
    missing_context.extend(
        field for field in plan.missing_context
        if field not in missing_context
    )
    if missing_context:
        result = _event_result(
            status="insufficient_evidence",
            overall_score=None,
            rubric=rubric,
            references=[],
            missing_references=missing_context,
            reference_conflicts=[],
            retrieval_diagnostics=empty_retrieval_diagnostics(plan),
            responsibility_missing_evidence=(
                initial_responsibility_missing if structured_responsibilities else None
            ),
        )
        return EvaluationEvent(
            tenant_id=tenant_id,
            user_id=user_id,
            submission_id=submission_id,
            revision_id=revision_id,
            rubric_version_id=rubric.id,
            subrole=subrole,
            content_sha256=hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
            provider="none",
            model="none",
            result_json=result,
            responsibility_snapshot=responsibility_snapshot,
        )

    references, retrieval_diagnostics = _retrieve_copywriting_references(
        db,
        tenant_id=tenant_id,
        brand=context["brand"],
        subrole=subrole,
        task_type=context["task_type"],
        submission_text=source_text + "\n" + context["creative_brief"],
        requested_versions=requested_versions,
        context=retrieval_context,
        plan=plan,
        product_id=product_id,
        require_product_identity=require_product_identity,
        responsibilities=structured_responsibilities,
    )
    provider_responsibilities, unretrieved_responsibility_evidence = build_provider_responsibilities(
        structured_responsibilities or [],
        references,
    )
    responsibility_missing_evidence = list(dict.fromkeys([
        *initial_responsibility_missing,
        *retrieval_diagnostics.get("responsibility_missing_evidence", []),
        *unretrieved_responsibility_evidence,
    ]))
    retrieval_diagnostics["responsibility_missing_evidence"] = responsibility_missing_evidence
    if len(json.dumps(provider_responsibilities, ensure_ascii=True)) > 24000:
        raise CopywritingEvaluationFailure("responsibility_context_too_large")
    conflicts = _find_reference_conflicts(references)
    missing_references = (
        ["brand_guidelines"]
        if not any(item["category"] == "brand_guidelines" for item in references)
        else []
    )
    selected_versions = {(item["id"], item["version"]) for item in references}
    for reference_id, version in requested_versions.items():
        if (reference_id, version) not in selected_versions:
            missing_references.append(f"reference_version:{reference_id}@{version}")
    if product_id is not None and not any(
        item["category"] == "product_truth" for item in references
    ):
        missing_references.append("product_truth")
    if missing_references:
        result = _event_result(
            status="insufficient_evidence",
            overall_score=None,
            rubric=rubric,
            references=references,
            missing_references=missing_references,
            reference_conflicts=conflicts,
            retrieval_diagnostics=retrieval_diagnostics,
            responsibility_missing_evidence=(
                responsibility_missing_evidence if structured_responsibilities else None
            ),
        )
        return EvaluationEvent(
            tenant_id=tenant_id,
            user_id=user_id,
            submission_id=submission_id,
            revision_id=revision_id,
            rubric_version_id=rubric.id,
            subrole=subrole,
            content_sha256=hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
            provider="none",
            model="none",
            result_json=result,
            responsibility_snapshot=responsibility_snapshot,
        )

    prompt_references = [
        {
            "id": item["id"],
            "title": item["title"],
            "category": item["category"],
            "brand": item["brand"],
            "task_type": item["task_type"],
            "subrole": item["subrole"],
            "version": item["version"],
            "priority": item["priority"],
            "relevance_score": item["relevance_score"],
            "markdown_content": item["markdown_content"][:8000],
            "product_ids": item["product_ids"],
        }
        for item in references
    ]
    if provider_responsibilities:
        evaluation_context["structured_responsibilities"] = json.dumps(
            provider_responsibilities,
            ensure_ascii=True,
        )
    try:
        provider = create_provider()
        draft = provider.review_copywriting(
            source_text,
            evaluation_context,
            [
                {
                    "key": item.criterion_key,
                    "name": item.name,
                    "guidance": item.guidance,
                    "weight": item.weight,
                    "scoring_anchors": item.scoring_anchors,
                }
                for item in criteria
            ],
            prompt_references,
            conflicts,
        )
        draft = CopywritingReviewDraft.model_validate(draft)
    except ProviderOutputError as exc:
        raise CopywritingEvaluationFailure("invalid_provider_output") from exc
    except ProviderError as exc:
        raise CopywritingEvaluationFailure("provider_failure", provider_failure=True) from exc
    except (TypeError, ValueError) as exc:
        raise CopywritingEvaluationFailure("invalid_provider_output") from exc
    _validate_draft(
        draft,
        source_text=source_text,
        creative_brief=context["creative_brief"],
        criteria=criteria,
        references=references,
        responsibilities=provider_responsibilities,
    )

    product_claims = draft.claims
    if product_claims and not any(item["category"] == "product_truth" for item in references):
        result = _event_result(
            status="insufficient_evidence",
            overall_score=None,
            rubric=rubric,
            references=references,
            missing_references=["product_truth"],
            reference_conflicts=conflicts,
            claims=[item.model_dump() for item in product_claims],
            retrieval_diagnostics=retrieval_diagnostics,
            responsibility_assessments=[
                item.model_dump() for item in draft.responsibility_assessments
            ] if provider_responsibilities else None,
            responsibility_missing_evidence=(
                responsibility_missing_evidence if structured_responsibilities else None
            ),
        )
    else:
        criteria_by_key = {item.criterion_key: item for item in criteria}
        criterion_results = []
        for finding in draft.criteria:
            criterion = criteria_by_key[finding.criterion_key]
            criterion_results.append({
                "criterion_key": criterion.criterion_key,
                "name": criterion.name,
                "weight": criterion.weight,
                "score": finding.score,
                "weighted_points": round(criterion.weight * finding.score / 5, 2),
                "reasoning": finding.reasoning,
                "evidence": [item.model_dump() for item in finding.evidence],
                "suggestions": finding.suggestions,
            })
        overall_score = calculate_weighted_score(criterion_results)
        scores = {item["criterion_key"]: item["score"] for item in criterion_results}
        critical_unsupported = any(
            item.critical and item.status == "unsupported" for item in draft.claims
        )
        claim_conflict = any(item.status == "conflicting" for item in draft.claims)
        reference_conflict = bool(conflicts)
        passes = (
            overall_score >= rubric.passing_threshold
            and scores.get("factual_product_accuracy", 0) >= int(
                rubric.mandatory_gates.get("factual_product_accuracy", 4)
            )
            and scores.get("brief_adherence", 0) >= int(
                rubric.mandatory_gates.get("brief_adherence", 3)
            )
            and not critical_unsupported
            and not claim_conflict
            and not reference_conflict
        )
        result = _event_result(
            status="pass" if passes else "needs_revision",
            overall_score=overall_score,
            rubric=rubric,
            references=references,
            missing_references=[],
            reference_conflicts=conflicts,
            criteria_results=criterion_results,
            claims=[item.model_dump() for item in draft.claims],
            retrieval_diagnostics=retrieval_diagnostics,
            responsibility_assessments=[
                item.model_dump() for item in draft.responsibility_assessments
            ] if provider_responsibilities else None,
            responsibility_missing_evidence=(
                responsibility_missing_evidence if structured_responsibilities else None
            ),
        )
        result["gates"] = {
            "factual_product_accuracy": scores.get("factual_product_accuracy", 0)
            >= int(rubric.mandatory_gates.get("factual_product_accuracy", 4)),
            "brief_adherence": scores.get("brief_adherence", 0)
            >= int(rubric.mandatory_gates.get("brief_adherence", 3)),
            "critical_unsupported_claims": not critical_unsupported,
            "conflicting_claims": not claim_conflict,
            "conflicting_references": not reference_conflict,
        }

    return EvaluationEvent(
        tenant_id=tenant_id,
        user_id=user_id,
        submission_id=submission_id,
        revision_id=revision_id,
        rubric_version_id=rubric.id,
        subrole=subrole,
        content_sha256=hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
        provider=provider.name,
        model=provider.model,
        result_json=result,
        responsibility_snapshot=responsibility_snapshot,
        created_at=utc_now(),
    )
