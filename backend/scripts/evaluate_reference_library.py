from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["GROQ_API_KEY"] = ""

from app.models import ReferenceDocument
from app.reference_embeddings import (
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL_ID,
    EMBEDDING_MODEL_VERSION,
    index_reference_document,
)
from tests.rag_eval import evaluate_reference_library_suite
from tests.real_reference_dataset import create_disposable_database, load_real_reference_dataset


def build_report(dataset: dict[str, Any], db, *, indexed_chunks: int, k: int) -> dict[str, Any]:
    report = evaluate_reference_library_suite(
        db,
        dataset["normalized_cases"],
        dataset["documents_by_id"],
        k=k,
    )
    report["dataset_id"] = dataset["dataset_id"]
    report["status"] = (
        "fail"
        if report["status_counts"]["fail"]
        else "blocked"
        if report["status_counts"]["blocked"] or not report["evaluated_case_count"]
        else "pass"
    )
    report["library"] = {
        "document_count": len(dataset["documents_by_id"]),
        "approved_document_count": sum(
            document["approval_status"] == "approved"
            for document in dataset["documents_by_id"].values()
        ),
        "indexed_chunks": indexed_chunks,
        "sources": [
            {
                "source_id": document["source_id"],
                "slug": document["slug"],
                "version": document["version"],
                "approval_status": document["approval_status"],
                "category": document["category"],
                "source_path": document["source_path"],
                "content_sha256": document["content_sha256"],
            }
            for document in sorted(
                dataset["documents_by_id"].values(),
                key=lambda item: item["source_id"],
            )
        ],
    }
    search_types = [
        source["search_type"]
        for case in report["cases"]
        if case["status"] != "blocked"
        for source in case["selected_references"]
    ]
    report["embedding"] = {
        "model": EMBEDDING_MODEL_ID,
        "version": EMBEDDING_MODEL_VERSION,
        "dimensions": EMBEDDING_DIMENSIONS,
        "selected_vector_sources": search_types.count("vector"),
        "selected_keyword_sources": search_types.count("keyword"),
        "groq_inference_enabled": False,
    }
    return report


def readiness_blockers(dataset: dict[str, Any]) -> list[str]:
    blockers = []
    approved_count = sum(
        document["approval_status"] == "approved"
        for document in dataset["documents_by_id"].values()
    )
    reviewed_count = sum(
        case["label_status"] == "reviewed"
        for case in dataset["normalized_cases"]
    )
    if approved_count == 0:
        blockers.append("No approved Markdown reference documents are available.")
    if reviewed_count != len(dataset["normalized_cases"]):
        blockers.append(
            f"{len(dataset['normalized_cases']) - reviewed_count} evaluation cases still have draft labels."
        )
    if _contains_template_placeholder(dataset):
        blockers.append("Template placeholder metadata, questions, or Markdown content remains.")
    for case in dataset["normalized_cases"]:
        if case["label_status"] != "reviewed":
            continue
        if case["scenario"] == "positive" and not case["expected_references"]:
            blockers.append(
                f"Reviewed positive case {case['case_id']} has no expected references."
            )
        for expected in case["expected_references"]:
            document = dataset["documents_by_id"][expected["source_id"]]
            if document["approval_status"] != "approved":
                blockers.append(
                    f"Reviewed case {case['case_id']} expects non-approved source "
                    f"{expected['source_id']}."
                )
            if document["version"] != expected["version"]:
                blockers.append(
                    f"Reviewed case {case['case_id']} expects stale version "
                    f"{expected['source_id']}:{expected['version']}."
                )
            if (
                document["category"] == "product_truth"
                and case.get("product_id") is not None
                and case["product_id"] not in document["product_ids"]
            ):
                blockers.append(
                    f"Reviewed case {case['case_id']} expects product source "
                    f"{expected['source_id']} not associated with its selected product."
                )
    return blockers


def _contains_template_placeholder(value: Any) -> bool:
    if isinstance(value, str):
        lowered = value.casefold()
        return (
            "replace_with_" in lowered
            or "template placeholder" in lowered
            or "replace this file" in lowered
        )
    if isinstance(value, dict):
        return any(_contains_template_placeholder(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_template_placeholder(item) for item in value)
    return False


def build_blocked_report(
    dataset: dict[str, Any],
    *,
    k: int,
    blocking_reasons: list[str],
) -> dict[str, Any]:
    documents = sorted(
        dataset["documents_by_id"].values(),
        key=lambda item: item["source_id"],
    )
    cases = [
        {
            "case_id": case["case_id"],
            "scenario": case["scenario"],
            "label_status": case["label_status"],
            "status": "blocked",
            "blocking_reason": (
                "Ground-truth labels require human review."
                if case["label_status"] != "reviewed"
                else "; ".join(blocking_reasons)
            ),
        }
        for case in dataset["normalized_cases"]
    ]
    return {
        "dataset_type": "real",
        "dataset_id": dataset["dataset_id"],
        "status": "blocked",
        "case_count": len(cases),
        "evaluated_case_count": 0,
        "k": k,
        "blocking_reasons": blocking_reasons,
        "metrics": {
            "mean_recall_at_k": None,
            "mean_precision_at_k": None,
            "retrieval_grounding_accuracy": None,
            "cross_product_contamination_rate": None,
            "incorrect_context_rate": None,
            "missing_context_detection": {"expected": 0, "detected": 0},
            "missing_information_detection": {"expected": 0, "detected": 0},
            "mean_retrieval_latency_ms": None,
        },
        "status_counts": {"pass": 0, "fail": 0, "blocked": len(cases)},
        "cases": cases,
        "library": {
            "document_count": len(documents),
            "approved_document_count": sum(
                document["approval_status"] == "approved"
                for document in documents
            ),
            "indexed_chunks": 0,
            "sources": [
                {
                    "source_id": document["source_id"],
                    "slug": document["slug"],
                    "version": document["version"],
                    "approval_status": document["approval_status"],
                    "category": document["category"],
                    "source_path": document["source_path"],
                    "content_sha256": document["content_sha256"],
                }
                for document in documents
            ],
        },
        "embedding": {
            "model": EMBEDDING_MODEL_ID,
            "version": EMBEDDING_MODEL_VERSION,
            "dimensions": EMBEDDING_DIMENSIONS,
            "selected_vector_sources": 0,
            "selected_keyword_sources": 0,
            "groq_inference_enabled": False,
        },
        "usage_metrics": {
            "inference_performed": False,
            "input_tokens": None,
            "output_tokens": None,
            "estimated_cost": None,
        },
    }


def _emit_report(report: dict[str, Any], output: Path | None) -> None:
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if output is not None:
        output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate human-labeled real reference documents in disposable SQLite."
    )
    parser.add_argument("--dataset", required=True, type=Path, help="Real-reference dataset JSON manifest.")
    parser.add_argument("--output", type=Path, help="Optional path for the JSON report.")
    parser.add_argument("--k", type=int, default=5, help="Number of references to score (default: 5).")
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate manifest, Markdown, IDs, scope, and draft labels without indexing or retrieval.",
    )
    args = parser.parse_args()
    if args.k <= 0:
        parser.error("--k must be positive.")

    try:
        dataset = load_real_reference_dataset(args.dataset)
        engine, db = create_disposable_database(dataset)
    except ValueError as exc:
        parser.error(str(exc))

    try:
        blockers = readiness_blockers(dataset)
        if args.validate_only:
            _emit_report({
                "dataset_type": "real",
                "dataset_id": dataset["dataset_id"],
                "validation": {
                    "manifest_valid": True,
                    "document_count": len(dataset["documents_by_id"]),
                    "approved_document_count": sum(
                        document["approval_status"] == "approved"
                        for document in dataset["documents_by_id"].values()
                    ),
                    "case_count": len(dataset["normalized_cases"]),
                    "draft_case_count": sum(
                        case["label_status"] == "draft"
                        for case in dataset["normalized_cases"]
                    ),
                    "reviewed_case_count": sum(
                        case["label_status"] == "reviewed"
                        for case in dataset["normalized_cases"]
                    ),
                    "ready_to_evaluate": not blockers,
                    "blocking_reasons": blockers,
                    "indexing_performed": False,
                    "retrieval_performed": False,
                    "groq_inference_enabled": False,
                },
            }, args.output)
            return 0

        if blockers:
            _emit_report(
                build_blocked_report(
                    dataset,
                    k=args.k,
                    blocking_reasons=blockers,
                ),
                args.output,
            )
            return 0

        indexed_chunks = 0
        approved_documents = db.query(ReferenceDocument).filter(
            ReferenceDocument.approval_status == "approved",
        ).order_by(ReferenceDocument.id.asc()).all()
        for document in approved_documents:
            indexed_chunks += index_reference_document(
                db,
                document,
                allow_keyword_fallback=True,
            )
        db.commit()
        report = build_report(dataset, db, indexed_chunks=indexed_chunks, k=args.k)
        _emit_report(report, args.output)
        return 1 if report["status"] == "fail" else 0
    finally:
        db.close()
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
