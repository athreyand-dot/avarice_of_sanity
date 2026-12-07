import json

import pytest

from app.models import ReferenceDocument
from tests.rag_eval import evaluate_reference_library_suite
from tests.real_reference_dataset import create_disposable_database, load_real_reference_dataset


def _write_manifest(tmp_path, *, cases=None):
    source = (
        "# TrailLite Mini\n"
        "\n"
        "Runtime at standard brightness: up to 12 hours.\r\n"
    )
    (tmp_path / "mini.md").write_bytes(source.encode("utf-8"))
    (tmp_path / "brand.md").write_text(
        "Acme brand voice is clear and practical.", encoding="utf-8"
    )
    (tmp_path / "task.md").write_text(
        "For a Meta ad, what is the TrailLite Mini runtime at standard brightness? "
        "Meta platform policies placement format rules.",
        encoding="utf-8",
    )
    (tmp_path / "copy.md").write_text(
        "For a Meta ad, what is the TrailLite Mini runtime at standard brightness? "
        "Approved copy examples approved templates.",
        encoding="utf-8",
    )
    (tmp_path / "similar-product.md").write_text(
        "# TrailLite Mini Green\n"
        "Color: green. Material: aluminum. Size: mini.\n"
        "Runtime at standard brightness: up to 8 hours.",
        encoding="utf-8",
    )
    manifest = {
        "dataset_id": "reviewed-library-test",
        "dataset_type": "real",
        "tenants": [
            {"tenant_id": 1, "name": "Acme", "slug": "acme"},
            {"tenant_id": 2, "name": "Other", "slug": "other"},
        ],
        "products": [
            {"product_id": 101, "tenant_id": 1, "name": "TrailLite Mini", "brand": "Acme"},
            {"product_id": 102, "tenant_id": 2, "name": "TrailLite Mini", "brand": "Acme"},
            {
                "product_id": 103,
                "tenant_id": 1,
                "name": "TrailLite Mini Green",
                "brand": "Acme",
                "attributes": {"color": "green", "material": "aluminum", "size": "mini"},
            },
        ],
        "documents": [
            {
                "source_id": 201,
                "tenant_id": 1,
                "slug": "traillite-mini-truth",
                "title": "TrailLite Mini",
                "path": "mini.md",
                "version": 4,
                "category": "product_truth",
                "subrole": "copywriter",
                "brand": "Acme",
                "task_type": "meta_ad",
                "approval_status": "approved",
                "product_ids": [101],
            },
            {
                "source_id": 202,
                "tenant_id": 1,
                "slug": "acme-brand-guidance",
                "title": "Acme brand guidance",
                "path": "brand.md",
                "version": 2,
                "category": "brand_guidelines",
                "subrole": "all",
                "brand": "Acme",
                "task_type": None,
                "approval_status": "approved",
                "product_ids": [],
            },
            {
                "source_id": 203,
                "tenant_id": 2,
                "slug": "other-tenant-truth",
                "title": "Other tenant TrailLite Mini",
                "path": "mini.md",
                "version": 9,
                "category": "product_truth",
                "subrole": "copywriter",
                "brand": "Acme",
                "task_type": "meta_ad",
                "approval_status": "approved",
                "product_ids": [102],
            },
            {
                "source_id": 204,
                "tenant_id": 1,
                "slug": "pending-truth",
                "title": "Pending TrailLite Mini",
                "path": "mini.md",
                "version": 7,
                "category": "product_truth",
                "subrole": "copywriter",
                "brand": "Acme",
                "task_type": "meta_ad",
                "approval_status": "pending",
                "product_ids": [101],
            },
            {
                "source_id": 205,
                "tenant_id": 1,
                "slug": "approved-copy-example",
                "title": "Approved copy example",
                "path": "copy.md",
                "version": 1,
                "category": "approved_copy",
                "subrole": "copywriter",
                "brand": "Acme",
                "task_type": "meta_ad",
                "approval_status": "approved",
                "product_ids": [],
            },
            {
                "source_id": 206,
                "tenant_id": 1,
                "slug": "meta-task-guidance",
                "title": "Meta task guidance",
                "path": "task.md",
                "version": 1,
                "category": "platform_guidelines",
                "subrole": "copywriter",
                "brand": "Acme",
                "task_type": "meta_ad",
                "approval_status": "approved",
                "product_ids": [],
            },
            {
                "source_id": 207,
                "tenant_id": 1,
                "slug": "traillite-mini-green-truth",
                "title": "TrailLite Mini Green",
                "path": "similar-product.md",
                "version": 1,
                "category": "product_truth",
                "subrole": "copywriter",
                "brand": "Acme",
                "task_type": "meta_ad",
                "approval_status": "approved",
                "product_ids": [103],
            },
        ],
        "cases": cases or [
            {
                "case_id": "mini-runtime",
                "label_status": "reviewed",
                "scenario": "positive",
                "tenant_id": 1,
                "brand": "Acme",
                "subrole": "copywriter",
                "task_type": "meta_ad",
                "query": "For a Meta ad, what is the TrailLite Mini runtime at standard brightness?",
                "product_id": 101,
                "context": {
                    "platform": "Meta",
                    "target_audience": "Hikers",
                    "task_objective": "State verified runtime",
                },
                "expected_references": [
                    {
                        "source_id": 201,
                        "version": 4,
                        "acceptable_evidence": [
                            "Runtime at standard brightness: up to 12 hours."
                        ],
                    },
                    {"source_id": 202, "version": 2},
                    {"source_id": 205, "version": 1},
                    {"source_id": 206, "version": 1},
                ],
                "forbidden_references": [
                    {"source_id": 204, "version": 7, "reason": "Not approved"}
                ],
                "conflict_groups": [],
                "expected_insufficient_evidence": False,
            },
        ],
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_path, source


def test_real_reference_dataset_preserves_text_ids_versions_and_scope(tmp_path):
    manifest_path, source = _write_manifest(tmp_path)
    dataset = load_real_reference_dataset(manifest_path)
    engine, db = create_disposable_database(dataset)
    try:
        stored = db.query(ReferenceDocument).filter_by(id=201).one()
        assert stored.markdown_content == source
        assert stored.version == 4
        assert stored.approval_status == "approved"
        assert dataset["documents_by_id"][201]["content_sha256"]

        report = evaluate_reference_library_suite(
            db,
            dataset["normalized_cases"],
            dataset["documents_by_id"],
            k=5,
        )
        case = report["cases"][0]
        assert report["dataset_type"] == "real"
        assert case["status"] == "pass", case["failure_reasons"]
        assert case["recall_at_k"] == 1.0
        assert case["acceptable_evidence_checks"][0]["found"] is True
        assert case["forbidden_references_retrieved"] == []
        assert case["scope_violations"] == []
        actual_ids = {source["source_id"] for source in case["selected_references"]}
        assert 203 not in actual_ids
        assert 204 not in actual_ids
        assert 207 not in actual_ids
        assert case["cross_product_contamination_rate"] == 0.0
    finally:
        db.close()
        engine.dispose()


def test_missing_product_identity_is_reported_as_insufficient_evidence(tmp_path):
    case = {
        "case_id": "ambiguous-runtime",
        "label_status": "reviewed",
        "scenario": "ambiguous",
        "tenant_id": 1,
        "brand": "Acme",
        "subrole": "copywriter",
        "task_type": "meta_ad",
        "query": "What is the runtime for this product?",
        "require_product_identity": True,
        "expected_references": [],
        "forbidden_references": [],
        "conflict_groups": [],
        "expected_missing_context": ["context:product_id"],
        "expected_insufficient_evidence": True,
    }
    manifest_path, _ = _write_manifest(tmp_path, cases=[case])
    dataset = load_real_reference_dataset(manifest_path)
    engine, db = create_disposable_database(dataset)
    try:
        report = evaluate_reference_library_suite(
            db,
            dataset["normalized_cases"],
            dataset["documents_by_id"],
        )
        result = report["cases"][0]
        assert result["status"] == "pass", result["failure_reasons"]
        assert result["missing_context"]["passed"] is True
        assert result["insufficient_evidence"]["detected"] is True
        assert report["metrics"]["missing_context_detection"] == {
            "expected": 1,
            "detected": 1,
        }
    finally:
        db.close()
        engine.dispose()


def test_outdated_version_and_conflicting_references_are_reported(tmp_path):
    manifest_path, _ = _write_manifest(tmp_path)
    (tmp_path / "conflict.md").write_text(
        "For a Meta ad, what is the TrailLite Mini runtime at standard brightness?\n"
        "Runtime at standard brightness: up to 30 hours.",
        encoding="utf-8",
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["documents"].append({
        "source_id": 208,
        "tenant_id": 1,
        "slug": "conflicting-runtime-truth",
        "title": "TrailLite Mini runtime",
        "path": "conflict.md",
        "version": 1,
        "category": "product_truth",
        "subrole": "copywriter",
        "brand": "Acme",
        "task_type": "meta_ad",
        "approval_status": "approved",
        "product_ids": [101],
    })
    manifest["documents"].append({
        "source_id": 209,
        "tenant_id": 1,
        "slug": "second-conflicting-runtime-truth",
        "title": "TrailLite Mini runtime",
        "path": "conflict.md",
        "version": 1,
        "category": "product_truth",
        "subrole": "copywriter",
        "brand": "Acme",
        "task_type": "meta_ad",
        "approval_status": "approved",
        "product_ids": [101],
    })
    case = manifest["cases"][0]
    case["expected_references"][0]["version"] = 3
    case["expected_references"].append({
        "source_id": 208,
        "version": 2,
        "acceptable_evidence": ["up to 30 hours"],
    })
    case["forbidden_references"].append({
        "source_id": 209,
        "version": 1,
        "reason": "Conflicts with the reviewed current product truth.",
    })
    case["conflict_groups"] = [[208, 209]]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    dataset = load_real_reference_dataset(manifest_path)
    engine, db = create_disposable_database(dataset)
    try:
        report = evaluate_reference_library_suite(
            db,
            dataset["normalized_cases"],
            dataset["documents_by_id"],
        )
        result = report["cases"][0]
        assert result["status"] == "fail"
        assert {
            (item["source_id"], item["expected_version"], item["retrieved_version"])
            for item in result["version_mismatches"]
        } == {(208, 2, 1)}
        assert result["forbidden_references_retrieved"] == [
            {"source_id": 209, "version": 1}
        ]
        assert result["conflicting_references_retrieved"] == [[208, 209]]
    finally:
        db.close()
        engine.dispose()


def test_real_dataset_rejects_source_paths_outside_manifest_directory(tmp_path):
    manifest_path, _ = _write_manifest(tmp_path)
    outside = tmp_path.parent / "outside.md"
    outside.write_text("not in bundle", encoding="utf-8")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["documents"][0]["path"] = "../outside.md"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ValueError, match="escapes"):
        load_real_reference_dataset(manifest_path)


def test_unreviewed_labels_are_blocked_without_scoring(tmp_path):
    case = {
        "case_id": "draft",
        "label_status": "draft",
        "scenario": "positive",
        "tenant_id": 1,
        "brand": "Acme",
        "subrole": "copywriter",
        "task_type": "meta_ad",
        "query": "What is the TrailLite Mini runtime?",
        "product_id": 101,
        "expected_references": [
            {
                "source_id": 201,
                "version": 4,
                "acceptable_evidence": ["Runtime at standard brightness: up to 12 hours."],
            }
        ],
        "forbidden_references": [],
        "expected_insufficient_evidence": False,
    }
    manifest_path, _ = _write_manifest(tmp_path, cases=[case])
    dataset = load_real_reference_dataset(manifest_path)
    engine, db = create_disposable_database(dataset)
    try:
        report = evaluate_reference_library_suite(
            db,
            dataset["normalized_cases"],
            dataset["documents_by_id"],
        )
        assert report["cases"][0]["status"] == "blocked"
        assert report["cases"][0]["blocking_reason"].startswith("Evaluation labels")
    finally:
        db.close()
        engine.dispose()
