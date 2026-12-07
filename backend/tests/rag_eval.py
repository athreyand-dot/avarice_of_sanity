from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

from sqlalchemy.orm import Session

from app.adaptive_retrieval import build_retrieval_plan, retrieve_adaptively
from app.models import ReferenceChunk, ReferenceDocument
from app.reference_retrieval import CATEGORY_PRIORITY


@dataclass(frozen=True)
class ProductRetrievalCase:
    case_id: str
    query: str
    tenant_id: int
    brand: str
    subrole: str
    task_type: str
    expected_product_sources: tuple[str, ...]
    product_id: int | None = None
    require_product_identity: bool = False
    context: dict[str, str] = field(default_factory=dict)
    required_context: tuple[str, ...] = ()


def evaluate_product_retrieval(
    db: Session,
    case: ProductRetrievalCase,
    *,
    k: int = 5,
) -> dict[str, Any]:
    if k <= 0:
        raise ValueError("k must be positive")

    context = {
        **case.context,
        "brand": case.brand,
        "task_type": case.task_type,
    }
    plan = build_retrieval_plan(
        tenant_id=case.tenant_id,
        subrole=case.subrole,
        submission_text=case.query,
        context=context,
        product_id=case.product_id,
        product_identity_required=case.require_product_identity,
    )

    started = perf_counter()
    retrieval = retrieve_adaptively(db, plan=plan)
    latency_ms = (perf_counter() - started) * 1000

    sources_by_id: dict[int, dict[str, Any]] = {}
    for match in retrieval.matches:
        document = match["document"]
        source = sources_by_id.setdefault(
            document.id,
            {
                "source_id": document.id,
                "slug": document.slug,
                "title": document.title,
                "version": document.version,
                "category": document.category,
                "brand": document.brand,
                "task_type": document.task_type,
                "subrole": document.subrole,
                "approval_status": document.approval_status,
                "product_ids": document.product_ids,
                "relevance_score": match["relevance_score"],
                "search_type": match["search_type"],
                "chunk_ids": [],
            },
        )
        source["relevance_score"] = max(
            source["relevance_score"],
            match["relevance_score"],
        )
        source["chunk_ids"].append(match["chunk"].id)

    selected_sources = sorted(
        sources_by_id.values(),
        key=lambda source: (
            CATEGORY_PRIORITY.get(source["category"], 99),
            -source["relevance_score"],
            source["source_id"],
        ),
    )
    for rank, source in enumerate(selected_sources, start=1):
        source["rank"] = rank
    product_sources = [
        source for source in selected_sources
        if source["category"] == "product_truth"
    ]
    expected = set(case.expected_product_sources)
    actual = {source["slug"] for source in product_sources}
    evaluation_missing_context = [
        field_name for field_name in case.required_context
        if not context.get(field_name, "").strip()
    ]
    missing_context = sorted(set(plan.missing_context) | set(evaluation_missing_context))
    missing_product_identity = (
        case.require_product_identity
        and case.product_id is None
        and "context:product_id" in plan.missing_context
    )
    failure_reasons = []
    if evaluation_missing_context:
        failure_reasons.append(
            "Required evaluation context is missing: " + ", ".join(evaluation_missing_context)
        )
    if missing_product_identity:
        failure_reasons.append(
            "Product identity is required; retrieval cannot safely select product-specific evidence."
        )
    if not expected.intersection(actual):
        failure_reasons.append("No expected product reference was selected.")
    unexpected = actual - expected
    if unexpected:
        failure_reasons.append(
            "Unexpected product-truth references were selected: " + ", ".join(sorted(unexpected))
        )
    contaminated_sources = [
        source for source in product_sources
        if case.product_id is not None and case.product_id not in source["product_ids"]
    ]
    top_k_product_sources = product_sources[:k]
    top_k_actual = {source["slug"] for source in top_k_product_sources}
    top_k_hits = expected.intersection(top_k_actual)
    recall_at_k = len(top_k_hits) / len(expected) if expected else None
    precision_at_k = (
        len(top_k_hits) / len(top_k_product_sources)
        if top_k_product_sources
        else 0.0
    )
    contamination_rate = (
        len(contaminated_sources) / len(product_sources)
        if product_sources
        else 0.0
    )

    return {
        "case_id": case.case_id,
        "query": case.query,
        "filters": {
            "tenant_id": case.tenant_id,
            "brand": case.brand,
            "subrole": case.subrole,
            "task_type": case.task_type,
            "product_id": case.product_id,
        },
        "planned_queries": [
            {
                "category": item.category,
                "query": item.query,
                "retry_query": item.retry_query,
            }
            for item in plan.categories
        ],
        "selected_references": selected_sources,
        "expected_vs_actual": {
            "expected_product_sources": sorted(expected),
            "actual_product_sources": sorted(actual),
            "matched_product_sources": sorted(expected.intersection(actual)),
            "unexpected_product_sources": sorted(unexpected),
        },
        "missing_context": {
            "retrieval_plan": list(plan.missing_context),
            "evaluation_case": evaluation_missing_context,
            "all_missing": missing_context,
        },
        "missing_evidence": retrieval.diagnostics["missing_evidence"],
        "failure_reasons": failure_reasons,
        "status": (
            "blocked"
            if evaluation_missing_context or missing_product_identity
            else "fail" if failure_reasons else "pass"
        ),
        "cross_product_contamination": sorted(
            source["slug"] for source in contaminated_sources
        ),
        "cross_product_contamination_rate": round(contamination_rate, 6),
        "correct_product_recall": bool(expected.intersection(actual)),
        f"recall_at_{k}": round(recall_at_k, 6) if recall_at_k is not None else None,
        f"precision_at_{k}": round(precision_at_k, 6),
        "retrieval_grounding_accuracy_at_k": round(precision_at_k, 6),
        "grounding_accuracy": (
            1.0 if expected.intersection(actual) and not unexpected else 0.0
        ),
        "k": k,
        "precision_denominator": len(top_k_product_sources),
        "retrieval_latency_ms": round(latency_ms, 3),
        "usage_metrics": {
            "inference_performed": False,
            "input_tokens": None,
            "output_tokens": None,
            "estimated_cost": None,
            "note": "The retrieval path has no token or cost accounting; no AI inference was called.",
        },
    }


def evaluate_product_retrieval_suite(
    db: Session,
    cases: list[ProductRetrievalCase],
    *,
    k: int = 5,
    dataset_type: str = "synthetic",
) -> dict[str, Any]:
    if not cases:
        raise ValueError("At least one retrieval case is required")
    if dataset_type not in {"synthetic", "real"}:
        raise ValueError("dataset_type must be 'synthetic' or 'real'")

    results = [
        evaluate_product_retrieval(db, case, k=k)
        for case in cases
    ]
    scored = [result for result in results if result[f"recall_at_{k}"] is not None]
    missing_identity_cases = [
        result for result in results
        if result["filters"]["product_id"] is None
        and "context:product_id" in result["missing_context"]["retrieval_plan"]
    ]

    def mean_metric(key: str) -> float | None:
        values = [result[key] for result in scored if result[key] is not None]
        if not values:
            return None
        return round(sum(values) / len(values), 6)

    return {
        "dataset_type": dataset_type,
        "case_count": len(results),
        "metric_definitions": {
            "recall_at_k": "Expected product-truth source slugs retrieved in the top K, divided by the expected source count.",
            "precision_at_k": "Relevant product-truth sources in the returned top K, divided by the number of product-truth sources returned (at most K).",
            "cross_product_contamination_rate": "Selected product-truth sources not associated with the explicitly selected product, divided by selected product-truth sources.",
            "retrieval_grounding_accuracy": "Macro-average product-truth Precision@K; it measures retrieval relevance, not semantic correctness of generated feedback.",
            "mean_retrieval_latency_ms": "Mean time spent in adaptive retrieval for each case; excludes dataset setup and review inference.",
        },
        "metrics": {
            f"mean_recall_at_{k}": mean_metric(f"recall_at_{k}"),
            f"mean_precision_at_{k}": mean_metric(f"precision_at_{k}"),
            "cross_product_contamination_rate": mean_metric(
                "cross_product_contamination_rate"
            ),
            "retrieval_grounding_accuracy": mean_metric(
                "retrieval_grounding_accuracy_at_k"
            ),
            "mean_retrieval_latency_ms": round(
                sum(result["retrieval_latency_ms"] for result in results)
                / len(results),
                3,
            ),
            "missing_product_identity_detection": {
                "expected": len(missing_identity_cases),
                "detected": sum(
                    "context:product_id" in result["missing_context"]["all_missing"]
                    for result in missing_identity_cases
                ),
            },
        },
        "status_counts": {
            status: sum(result["status"] == status for result in results)
            for status in ("pass", "fail", "blocked")
        },
        "cases": results,
        "usage_metrics": {
            "inference_performed": False,
            "input_tokens": None,
            "output_tokens": None,
            "estimated_cost": None,
        },
    }


def evaluate_reference_library_case(
    db: Session,
    case: dict[str, Any],
    documents_by_id: dict[int, dict[str, Any]],
    *,
    k: int = 5,
) -> dict[str, Any]:
    if k <= 0:
        raise ValueError("k must be positive")
    if case["label_status"] != "reviewed":
        return {
            "case_id": case["case_id"],
            "scenario": case["scenario"],
            "label_status": case["label_status"],
            "status": "blocked",
            "blocking_reason": "Evaluation labels must be human-reviewed before scoring.",
        }

    expected_references = case["expected_references"]
    expected_product_slugs = tuple(
        documents_by_id[item["source_id"]]["slug"]
        for item in expected_references
        if documents_by_id[item["source_id"]]["category"] == "product_truth"
    )
    product_case = ProductRetrievalCase(
        case_id=case["case_id"],
        query=case["query"],
        tenant_id=case["tenant_id"],
        brand=case["brand"],
        subrole=case["subrole"],
        task_type=case["task_type"],
        expected_product_sources=expected_product_slugs,
        product_id=case.get("product_id"),
        require_product_identity=case.get("require_product_identity", False),
        context=case.get("context", {}),
        required_context=tuple(case.get("required_context", ())),
    )
    base = evaluate_product_retrieval(db, product_case, k=k)

    actual_sources = base["selected_references"]
    top_k_sources = actual_sources[:k]
    expected_pairs = {
        (item["source_id"], item["version"])
        for item in expected_references
    }
    actual_pairs = {
        (source["source_id"], source["version"])
        for source in top_k_sources
    }
    matched_pairs = expected_pairs & actual_pairs
    recall_at_k = len(matched_pairs) / len(expected_pairs) if expected_pairs else None
    precision_at_k = len(matched_pairs) / len(top_k_sources) if top_k_sources else 0.0
    source_by_id = {source["source_id"]: source for source in top_k_sources}

    selected_chunk_ids = [
        chunk_id
        for source in actual_sources
        for chunk_id in source["chunk_ids"]
    ]
    chunks_by_id = {
        chunk.id: chunk
        for chunk in db.query(ReferenceChunk).filter(
            ReferenceChunk.id.in_(selected_chunk_ids or [-1])
        ).all()
    }

    evidence_checks = []
    for expected in expected_references:
        source = source_by_id.get(expected["source_id"])
        for evidence in expected.get("acceptable_evidence", []):
            normalized_evidence = " ".join(evidence.split()).casefold()
            matching_chunks = []
            if source and source["version"] == expected["version"]:
                matching_chunks = [
                    chunks_by_id[chunk_id]
                    for chunk_id in source["chunk_ids"]
                    if chunk_id in chunks_by_id
                    and chunks_by_id[chunk_id].document_version == expected["version"]
                    and normalized_evidence
                    in " ".join(chunks_by_id[chunk_id].chunk_text.split()).casefold()
                ]
            evidence_checks.append({
                "source_id": expected["source_id"],
                "version": expected["version"],
                "evidence_sha256": hashlib.sha256(evidence.encode("utf-8")).hexdigest(),
                "found": bool(matching_chunks),
                "chunk_ids": [chunk.id for chunk in matching_chunks],
            })

    forbidden_pairs = {
        (item["source_id"], item["version"])
        for item in case.get("forbidden_references", [])
    }
    forbidden_selected = sorted(forbidden_pairs & {
        (source["source_id"], source["version"])
        for source in actual_sources
    })
    version_mismatches = [
        {
            "source_id": expected["source_id"],
            "expected_version": expected["version"],
            "retrieved_version": source_by_id[expected["source_id"]]["version"],
        }
        for expected in expected_references
        if expected["source_id"] in source_by_id
        and source_by_id[expected["source_id"]]["version"] != expected["version"]
    ]
    actual_product_pairs = {
        (source["source_id"], source["version"])
        for source in actual_sources
        if source["category"] == "product_truth"
    }
    expected_product_pairs = {
        (item["source_id"], item["version"])
        for item in expected_references
        if documents_by_id[item["source_id"]]["category"] == "product_truth"
    }
    unexpected_product_pairs = sorted(actual_product_pairs - expected_product_pairs)
    selected_ids = {source["source_id"] for source in actual_sources}
    conflicting_groups = [
        sorted(source_ids & selected_ids)
        for source_ids in (
            set(group) for group in case.get("conflict_groups", [])
        )
        if len(source_ids & selected_ids) > 1
    ]

    scope_violations = []
    for source in actual_sources:
        document = db.query(ReferenceDocument).filter(
            ReferenceDocument.id == source["source_id"],
        ).one()
        violations = []
        if document.tenant_id != case["tenant_id"]:
            violations.append("tenant")
        if document.approval_status != "approved":
            violations.append("approval_status")
        if document.version != source["version"]:
            violations.append("current_version")
        if document.brand and document.brand not in {"", "*"} and (
            not case["brand"] or document.brand.casefold() != case["brand"].casefold()
        ):
            violations.append("brand")
        if document.subrole not in {"all", case["subrole"]}:
            violations.append("subrole")
        if document.task_type and document.task_type != case["task_type"]:
            violations.append("task_type")
        if (
            document.category == "product_truth"
            and case.get("product_id") is not None
            and case["product_id"] not in document.product_ids
        ):
            violations.append("product_association")
        if violations:
            scope_violations.append({
                "source_id": source["source_id"],
                "version": source["version"],
                "violations": violations,
            })

    product_sources = [
        source for source in actual_sources
        if source["category"] == "product_truth"
    ]
    contamination_count = sum(
        case.get("product_id") is not None
        and case["product_id"] not in source["product_ids"]
        for source in product_sources
    )
    contamination_denominator = (
        len(product_sources) if case.get("product_id") is not None else 0
    )
    actual_missing_context = set(base["missing_context"]["all_missing"])
    expected_missing_context = set(case.get("expected_missing_context", []))
    missing_context_detected = expected_missing_context.issubset(actual_missing_context)
    insufficient_evidence_detected = bool(
        base["missing_context"]["all_missing"] or base["missing_evidence"]
    )
    expected_insufficient = case["expected_insufficient_evidence"]
    evidence_failures = [check for check in evidence_checks if not check["found"]]
    failures = []
    if expected_references and not expected_pairs.issubset(actual_pairs):
        failures.append("One or more expected source IDs and versions were not retrieved in top K.")
    if evidence_failures:
        failures.append("One or more acceptable evidence spans were not found in retrieved chunks.")
    if forbidden_selected:
        failures.append("Forbidden or outdated references were retrieved.")
    if version_mismatches:
        failures.append("A retrieved source ID has a version different from its reviewed label.")
    if unexpected_product_pairs:
        failures.append("Unlabeled product-truth sources were retrieved.")
    if conflicting_groups:
        failures.append("Conflicting reference sources were retrieved together.")
    if scope_violations:
        failures.append("A selected reference violated the expected tenant or reference scope.")
    if expected_missing_context and not missing_context_detected:
        failures.append("Expected missing context was not detected.")
    if expected_insufficient and not insufficient_evidence_detected:
        failures.append("Insufficient evidence was expected but not reported.")
    if not expected_insufficient and insufficient_evidence_detected and expected_references:
        failures.append("Retrieval reported missing evidence despite labeled expected references.")

    return {
        "case_id": case["case_id"],
        "scenario": case["scenario"],
        "label_status": case["label_status"],
        "query": case["query"],
        "selected_references": actual_sources,
        "expected_references": expected_references,
        "matched_references_at_k": [
            {"source_id": source_id, "version": version}
            for source_id, version in sorted(matched_pairs)
        ],
        "unexpected_product_references": [
            {"source_id": source_id, "version": version}
            for source_id, version in unexpected_product_pairs
        ],
        "forbidden_references_retrieved": [
            {"source_id": source_id, "version": version}
            for source_id, version in forbidden_selected
        ],
        "version_mismatches": version_mismatches,
        "conflicting_references_retrieved": conflicting_groups,
        "scope_violations": scope_violations,
        "acceptable_evidence_checks": evidence_checks,
        "missing_context": {
            "expected": sorted(expected_missing_context),
            "detected": sorted(actual_missing_context),
            "passed": missing_context_detected,
        },
        "insufficient_evidence": {
            "expected": expected_insufficient,
            "detected": insufficient_evidence_detected,
            "passed": expected_insufficient == insufficient_evidence_detected,
        },
        "recall_at_k": round(recall_at_k, 6) if recall_at_k is not None else None,
        "precision_at_k": round(precision_at_k, 6),
        "cross_product_contamination_rate": (
            round(contamination_count / contamination_denominator, 6)
            if contamination_denominator
            else None
        ),
        "cross_product_contamination_count": contamination_count,
        "product_truth_source_count": contamination_denominator,
        "retrieval_latency_ms": base["retrieval_latency_ms"],
        "failure_reasons": failures,
        "status": "fail" if failures else "pass",
        "k": k,
        "usage_metrics": base["usage_metrics"],
    }


def evaluate_reference_library_suite(
    db: Session,
    cases: list[dict[str, Any]],
    documents_by_id: dict[int, dict[str, Any]],
    *,
    k: int = 5,
) -> dict[str, Any]:
    if not cases:
        raise ValueError("At least one reference evaluation case is required")
    results = [
        evaluate_reference_library_case(db, case, documents_by_id, k=k)
        for case in cases
    ]
    evaluated = [result for result in results if result["status"] != "blocked"]

    def mean_metric(key: str) -> float | None:
        values = [result[key] for result in evaluated if result[key] is not None]
        return round(sum(values) / len(values), 6) if values else None

    missing_context_cases = [
        result for result in evaluated if result["missing_context"]["expected"]
    ]
    insufficient_cases = [
        result for result in evaluated if result["insufficient_evidence"]["expected"]
    ]
    return {
        "dataset_type": "real",
        "case_count": len(cases),
        "evaluated_case_count": len(evaluated),
        "metric_definitions": {
            "recall_at_k": "Expected source ID and version pairs retrieved in top K divided by the expected pair count.",
            "precision_at_k": "Expected source ID and version pairs in top K divided by the number of sources returned in top K.",
            "retrieval_grounding_accuracy": "Macro-average Precision@K for expected source ID and version pairs; it measures retrieval grounding, not semantic correctness of generated answers.",
            "cross_product_contamination_rate": "Selected product-truth sources not associated with the selected product, averaged per case.",
            "incorrect_context_rate": "Evaluated cases with forbidden, unexpected product, conflicting, or out-of-scope references divided by evaluated cases.",
            "missing_context_detection": "Expected missing-context cases where every manually labeled missing field appears in retrieval/evaluation diagnostics.",
            "missing_information_detection": "Expected insufficient-evidence cases where retrieval reports missing evidence or context.",
            "mean_retrieval_latency_ms": "Mean adaptive retrieval duration; excludes manifest loading, indexing setup, and any generation.",
        },
        "metrics": {
            "mean_recall_at_k": mean_metric("recall_at_k"),
            "mean_precision_at_k": mean_metric("precision_at_k"),
            "retrieval_grounding_accuracy": mean_metric("precision_at_k"),
            "cross_product_contamination_rate": mean_metric(
                "cross_product_contamination_rate"
            ),
            "incorrect_context_rate": round(
                sum(bool(
                    result["forbidden_references_retrieved"]
                    or result["version_mismatches"]
                    or result["unexpected_product_references"]
                    or result["conflicting_references_retrieved"]
                    or result["scope_violations"]
                ) for result in evaluated) / len(evaluated),
                6,
            ) if evaluated else None,
            "missing_context_detection": {
                "expected": len(missing_context_cases),
                "detected": sum(
                    result["missing_context"]["passed"]
                    for result in missing_context_cases
                ),
            },
            "missing_information_detection": {
                "expected": len(insufficient_cases),
                "detected": sum(
                    result["insufficient_evidence"]["detected"]
                    for result in insufficient_cases
                ),
            },
            "mean_retrieval_latency_ms": mean_metric("retrieval_latency_ms"),
        },
        "status_counts": {
            status: sum(result["status"] == status for result in results)
            for status in ("pass", "fail", "blocked")
        },
        "cases": results,
        "usage_metrics": {
            "inference_performed": False,
            "input_tokens": None,
            "output_tokens": None,
            "estimated_cost": None,
        },
    }
