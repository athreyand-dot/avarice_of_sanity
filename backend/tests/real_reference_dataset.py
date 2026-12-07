from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, create_database_engine
from app.models import Product, ReferenceDocument, ReferenceProduct, Tenant, User

REFERENCE_CATEGORIES = {
    "product_truth",
    "creative_brief",
    "brand_guidelines",
    "platform_guidelines",
    "approved_copy",
    "manager_feedback",
}
APPROVAL_STATUSES = {"approved", "pending", "rejected"}
SCENARIOS = {"positive", "negative", "ambiguous", "missing_information"}


def _positive_id(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{label} must be a positive integer")
    return value


def _required_string(record: dict[str, Any], key: str, label: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}.{key} must be a non-empty string")
    return value


def _id_list(value: Any, label: str) -> list[int]:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list")
    return [_positive_id(item, label) for item in value]


def load_real_reference_dataset(manifest_path: Path) -> dict[str, Any]:
    manifest_path = manifest_path.resolve()
    if manifest_path.name == ".env" or manifest_path.name.startswith(".env."):
        raise ValueError("Environment files cannot be used as evaluation manifests.")
    try:
        dataset = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Unable to read evaluation manifest: {manifest_path}") from exc
    if not isinstance(dataset, dict) or dataset.get("dataset_type") != "real":
        raise ValueError("Manifest dataset_type must be 'real'; synthetic data is not accepted.")

    dataset_id = _required_string(dataset, "dataset_id", "dataset")
    tenants = dataset.get("tenants")
    products = dataset.get("products")
    documents = dataset.get("documents")
    cases = dataset.get("cases")
    if not all(isinstance(value, list) and value for value in (tenants, documents, cases)):
        raise ValueError("Manifest requires non-empty tenants, documents, and cases lists.")
    if not isinstance(products, list):
        raise ValueError("Manifest products must be a list; use an empty list when not applicable.")

    tenant_ids: set[int] = set()
    for tenant in tenants:
        if not isinstance(tenant, dict):
            raise ValueError("Each tenant entry must be an object.")
        tenant_id = _positive_id(tenant.get("tenant_id"), "tenant_id")
        _required_string(tenant, "name", f"tenant {tenant_id}")
        _required_string(tenant, "slug", f"tenant {tenant_id}")
        if tenant_id in tenant_ids:
            raise ValueError(f"Duplicate tenant_id: {tenant_id}")
        tenant_ids.add(tenant_id)

    product_ids: set[int] = set()
    for product in products:
        if not isinstance(product, dict):
            raise ValueError("Each product entry must be an object.")
        product_id = _positive_id(product.get("product_id"), "product_id")
        tenant_id = _positive_id(product.get("tenant_id"), f"product {product_id}.tenant_id")
        if tenant_id not in tenant_ids:
            raise ValueError(f"Product {product_id} references unknown tenant {tenant_id}.")
        _required_string(product, "name", f"product {product_id}")
        _required_string(product, "brand", f"product {product_id}")
        attributes = product.get("attributes", {})
        if not isinstance(attributes, dict) or any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in attributes.items()
        ):
            raise ValueError(f"Product {product_id}.attributes must map strings to strings.")
        if product_id in product_ids:
            raise ValueError(f"Duplicate product_id: {product_id}")
        product_ids.add(product_id)

    root = manifest_path.parent.resolve()
    document_ids: set[int] = set()
    document_keys: set[tuple[int, str]] = set()
    documents_by_id: dict[int, dict[str, Any]] = {}
    for document in documents:
        if not isinstance(document, dict):
            raise ValueError("Each document entry must be an object.")
        source_id = _positive_id(document.get("source_id"), "source_id")
        tenant_id = _positive_id(document.get("tenant_id"), f"document {source_id}.tenant_id")
        if tenant_id not in tenant_ids:
            raise ValueError(f"Document {source_id} references unknown tenant {tenant_id}.")
        slug = _required_string(document, "slug", f"document {source_id}")
        title = _required_string(document, "title", f"document {source_id}")
        version = _positive_id(document.get("version"), f"document {source_id}.version")
        category = _required_string(document, "category", f"document {source_id}")
        if category not in REFERENCE_CATEGORIES:
            raise ValueError(f"Document {source_id} has unsupported category {category!r}.")
        approval_status = document.get("approval_status")
        if not isinstance(approval_status, str) or approval_status not in APPROVAL_STATUSES:
            raise ValueError(
                f"Document {source_id} must declare approval_status as approved, pending, or rejected."
            )
        subrole = _required_string(document, "subrole", f"document {source_id}")
        brand = document.get("brand")
        task_type = document.get("task_type")
        if brand is not None and not isinstance(brand, str):
            raise ValueError(f"Document {source_id}.brand must be a string or null.")
        if task_type is not None and not isinstance(task_type, str):
            raise ValueError(f"Document {source_id}.task_type must be a string or null.")
        path_value = _required_string(document, "path", f"document {source_id}")
        relative_path = Path(path_value)
        if relative_path.is_absolute() or relative_path.suffix.casefold() != ".md":
            raise ValueError(f"Document {source_id}.path must be a relative Markdown (.md) path.")
        source_path = (root / relative_path).resolve()
        if not source_path.is_relative_to(root):
            raise ValueError(f"Document {source_id}.path escapes the manifest directory.")
        if source_path.name == ".env" or source_path.name.startswith(".env."):
            raise ValueError(f"Document {source_id}.path cannot reference an environment file.")
        try:
            raw_content = source_path.read_bytes()
            markdown_content = raw_content.decode("utf-8")
        except (OSError, UnicodeError) as exc:
            raise ValueError(f"Unable to read UTF-8 Markdown for source {source_id}: {path_value}") from exc

        product_associations = _id_list(
            document.get("product_ids", []),
            f"document {source_id}.product_ids",
        )
        if len(set(product_associations)) != len(product_associations):
            raise ValueError(f"Document {source_id}.product_ids contains duplicates.")
        for product_id in product_associations:
            product = next((item for item in products if item["product_id"] == product_id), None)
            if product is None or product["tenant_id"] != tenant_id:
                raise ValueError(
                    f"Document {source_id} associates unknown or cross-tenant product {product_id}."
                )
        key = (tenant_id, slug)
        if source_id in document_ids or key in document_keys:
            raise ValueError(f"Duplicate source_id or tenant-scoped slug for document {source_id}.")
        document_ids.add(source_id)
        document_keys.add(key)
        documents_by_id[source_id] = {
            **document,
            "source_id": source_id,
            "tenant_id": tenant_id,
            "slug": slug,
            "title": title,
            "version": version,
            "category": category,
            "approval_status": approval_status,
            "subrole": subrole,
            "brand": brand,
            "task_type": task_type,
            "product_ids": product_associations,
            "markdown_content": markdown_content,
            "source_path": relative_path.as_posix(),
            "content_sha256": hashlib.sha256(raw_content).hexdigest(),
        }

    normalized_cases = []
    case_ids: set[str] = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Each case entry must be an object.")
        case_id = _required_string(case, "case_id", "case")
        if case_id in case_ids:
            raise ValueError(f"Duplicate case_id: {case_id}")
        case_ids.add(case_id)
        tenant_id = _positive_id(case.get("tenant_id"), f"case {case_id}.tenant_id")
        if tenant_id not in tenant_ids:
            raise ValueError(f"Case {case_id} references unknown tenant {tenant_id}.")
        scenario = case.get("scenario")
        if not isinstance(scenario, str) or scenario not in SCENARIOS:
            raise ValueError(f"Case {case_id} has an unsupported scenario.")
        label_status = case.get("label_status")
        if not isinstance(label_status, str) or label_status not in {"draft", "reviewed"}:
            raise ValueError(f"Case {case_id}.label_status must be 'draft' or 'reviewed'.")
        query = _required_string(case, "query", f"case {case_id}")
        brand = case.get("brand")
        if not isinstance(brand, str):
            raise ValueError(f"Case {case_id}.brand must be a string; use '' when unknown.")
        subrole = _required_string(case, "subrole", f"case {case_id}")
        task_type = case.get("task_type")
        if task_type is not None and not isinstance(task_type, str):
            raise ValueError(f"Case {case_id}.task_type must be a string or null.")
        context = case.get("context", {})
        if not isinstance(context, dict) or any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in context.items()
        ):
            raise ValueError(f"Case {case_id}.context must map strings to strings.")

        product_id = case.get("product_id")
        if product_id is not None:
            product_id = _positive_id(product_id, f"case {case_id}.product_id")
            product = next((item for item in products if item["product_id"] == product_id), None)
            if product is None or product["tenant_id"] != tenant_id:
                raise ValueError(f"Case {case_id} references unknown or cross-tenant product.")

        expected_references = case.get("expected_references", [])
        forbidden_references = case.get("forbidden_references", [])
        for field_name, references in (
            ("expected_references", expected_references),
            ("forbidden_references", forbidden_references),
        ):
            if not isinstance(references, list):
                raise ValueError(f"Case {case_id}.{field_name} must be a list.")
            for reference in references:
                if not isinstance(reference, dict):
                    raise ValueError(f"Case {case_id}.{field_name} entries must be objects.")
                source_id = _positive_id(reference.get("source_id"), f"case {case_id} source_id")
                if source_id not in documents_by_id:
                    raise ValueError(f"Case {case_id} labels unknown source_id {source_id}.")
                if (
                    field_name == "expected_references"
                    and documents_by_id[source_id]["tenant_id"] != tenant_id
                ):
                    raise ValueError(
                        f"Case {case_id} expects a reference from another tenant."
                    )
                _positive_id(reference.get("version"), f"case {case_id} reference version")
                if field_name == "expected_references":
                    evidence = reference.get("acceptable_evidence", [])
                    if not isinstance(evidence, list) or any(
                        not isinstance(item, str) or not item.strip() for item in evidence
                    ):
                        raise ValueError(
                            f"Case {case_id} acceptable_evidence must be a list of non-empty strings."
                        )
                elif not isinstance(reference.get("reason"), str):
                    raise ValueError(f"Case {case_id} forbidden references require a reason.")

        conflict_groups = case.get("conflict_groups", [])
        if not isinstance(conflict_groups, list):
            raise ValueError(f"Case {case_id}.conflict_groups must be a list.")
        for group in conflict_groups:
            ids = _id_list(group, f"case {case_id} conflict group")
            if len(set(ids)) < 2 or any(source_id not in documents_by_id for source_id in ids):
                raise ValueError(f"Case {case_id} conflict groups need at least two known source IDs.")

        expected_insufficient = case.get("expected_insufficient_evidence")
        if not isinstance(expected_insufficient, bool):
            raise ValueError(f"Case {case_id}.expected_insufficient_evidence must be boolean.")
        required_context = case.get("required_context", [])
        expected_missing_context = case.get("expected_missing_context", [])
        for field_name, values in (
            ("required_context", required_context),
            ("expected_missing_context", expected_missing_context),
        ):
            if not isinstance(values, list) or any(
                not isinstance(item, str) or not item for item in values
            ):
                raise ValueError(f"Case {case_id}.{field_name} must be a list of strings.")
        require_product_identity = case.get("require_product_identity", False)
        if not isinstance(require_product_identity, bool):
            raise ValueError(f"Case {case_id}.require_product_identity must be boolean.")
        normalized_cases.append({
            **case,
            "case_id": case_id,
            "tenant_id": tenant_id,
            "query": query,
            "brand": brand,
            "subrole": subrole,
            "task_type": task_type,
            "product_id": product_id,
            "require_product_identity": require_product_identity,
            "context": context,
            "expected_references": expected_references,
            "forbidden_references": forbidden_references,
            "conflict_groups": conflict_groups,
            "expected_insufficient_evidence": expected_insufficient,
            "required_context": required_context,
            "expected_missing_context": expected_missing_context,
        })

    dataset["dataset_id"] = dataset_id
    dataset["documents_by_id"] = documents_by_id
    dataset["normalized_cases"] = normalized_cases
    return dataset


def create_disposable_database(dataset: dict[str, Any]) -> tuple[Any, Session]:
    engine = create_database_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = session_factory()
    tenants_by_id = {
        tenant["tenant_id"]: Tenant(
            id=tenant["tenant_id"],
            name=tenant["name"],
            slug=tenant["slug"],
        )
        for tenant in dataset["tenants"]
    }
    db.add_all(tenants_by_id.values())
    db.flush()
    for user_id, tenant_id in enumerate(sorted(tenants_by_id), start=1):
        db.add(User(
            id=user_id,
            email=f"reference-eval-{user_id}@example.invalid",
            username=f"reference-eval-{user_id}",
            password_hash="evaluation-only",
            tenant_id=tenant_id,
        ))
    db.flush()

    for item in dataset["products"]:
        db.add(Product(
            id=item["product_id"],
            tenant_id=item["tenant_id"],
            name=item["name"],
            brand=item["brand"],
            attributes_json=item.get("attributes", {}),
        ))
    db.flush()

    source_users = {
        tenant_id: user_id
        for user_id, tenant_id in enumerate(sorted(tenants_by_id), start=1)
    }
    for item in dataset["documents_by_id"].values():
        db.add(ReferenceDocument(
            id=item["source_id"],
            tenant_id=item["tenant_id"],
            slug=item["slug"],
            title=item["title"],
            markdown_content=item["markdown_content"],
            subrole=item["subrole"],
            category=item["category"],
            brand=item.get("brand"),
            task_type=item.get("task_type"),
            approval_status=item["approval_status"],
            version=item["version"],
            created_by_user_id=source_users[item["tenant_id"]],
            updated_by_user_id=source_users[item["tenant_id"]],
        ))
    db.flush()
    db.add_all([
        ReferenceProduct(
            tenant_id=item["tenant_id"],
            reference_id=item["source_id"],
            product_id=product_id,
        )
        for item in dataset["documents_by_id"].values()
        for product_id in item["product_ids"]
    ])
    db.commit()
    return engine, db
