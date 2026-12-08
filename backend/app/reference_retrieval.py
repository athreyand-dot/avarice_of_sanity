from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.department_authorization import authorize_reference_documents
from app.models import Product, ReferenceChunk, ReferenceDocument, ReferenceProduct, User
from app.reference_embeddings import (
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL_ID,
    EMBEDDING_MODEL_VERSION,
    EmbeddingUnavailable,
    cosine_similarity,
    embed_query,
    index_reference_document,
    keyword_relevance,
)

logger = logging.getLogger("kalai.references")

CATEGORY_PRIORITY = {
    "product_truth": 0,
    "creative_brief": 0,
    "brand_guidelines": 1,
    "platform_guidelines": 2,
    "approved_copy": 3,
    "manager_feedback": 4,
}
CATEGORY_LIMITS = {
    "product_truth": 4,
    "creative_brief": 3,
    "brand_guidelines": 3,
    "platform_guidelines": 2,
    "approved_copy": 2,
    "manager_feedback": 2,
}
MIN_VECTOR_RELEVANCE = 0.58
MAX_CHUNKS_PER_DOCUMENT = 2


def retrieve_reference_chunks(
    db: Session,
    *,
    tenant_id: int,
    subrole: str,
    query_text: str,
    brand: str | None = None,
    task_type: str | None = None,
    product_id: int | None = None,
    categories: set[str] | None = None,
    reference_ids: set[int] | None = None,
    excluded_reference_ids: set[int] | None = None,
    requested_versions: dict[int, int] | None = None,
    required_categories: set[str] | None = None,
    required_category_minimums: dict[str, int] | None = None,
    required_reference_ids: set[int] | None = None,
    max_results: int = 12,
    embedding_stats: dict[str, int] | None = None,
    requesting_user_id: int | None = None,
    authorization_operation: str = "retrieve",
    requested_subrole: str | None = None,
    preferred_reference_id: int | None = None,
) -> list[dict[str, Any]]:
    if not query_text.strip() or max_results <= 0:
        return []

    product = None
    if product_id is not None:
        product = db.query(Product).filter(
            Product.id == product_id,
            Product.tenant_id == tenant_id,
        ).first()
        if product is None or (
            brand is not None and product.brand.casefold() != brand.casefold()
        ):
            return []

    documents_query = db.query(ReferenceDocument).filter(
        ReferenceDocument.tenant_id == tenant_id,
        ReferenceDocument.approval_status == "approved",
        ReferenceDocument.subrole.in_(["all", subrole]),
    )
    if categories is not None:
        if not categories:
            return []
        documents_query = documents_query.filter(ReferenceDocument.category.in_(categories))
    if reference_ids is not None:
        if not reference_ids:
            return []
        documents_query = documents_query.filter(ReferenceDocument.id.in_(reference_ids))
    if excluded_reference_ids:
        documents_query = documents_query.filter(
            ~ReferenceDocument.id.in_(excluded_reference_ids)
        )
    documents_query = documents_query.filter(
        or_(
            ReferenceDocument.brand.is_(None),
            ReferenceDocument.brand == "",
            ReferenceDocument.brand == "*",
            func.lower(ReferenceDocument.brand) == brand.casefold(),
        )
        if brand
        else or_(
            ReferenceDocument.brand.is_(None),
            ReferenceDocument.brand == "",
            ReferenceDocument.brand == "*",
        )
    )
    documents_query = documents_query.filter(
        or_(
            ReferenceDocument.task_type.is_(None),
            ReferenceDocument.task_type == "",
            ReferenceDocument.task_type == task_type,
        )
        if task_type
        else or_(
            ReferenceDocument.task_type.is_(None),
            ReferenceDocument.task_type == "",
        )
    )
    documents = documents_query.order_by(ReferenceDocument.id.asc()).populate_existing().all()
    actor = db.get(User, requesting_user_id) if requesting_user_id else None
    decisions = authorize_reference_documents(
        db, user=actor, tenant_id=tenant_id, documents=documents,
        operation=authorization_operation, requested_subrole=requested_subrole or subrole,
    )
    documents = [
        document for document, decision in zip(documents, decisions) if decision.allowed
    ]
    if not documents:
        return []
    associations = db.query(ReferenceProduct).filter(
        ReferenceProduct.tenant_id == tenant_id,
        ReferenceProduct.reference_id.in_([document.id for document in documents]),
    ).all()
    associations_by_reference: dict[int, list[ReferenceProduct]] = defaultdict(list)
    for association in associations:
        associations_by_reference[association.reference_id].append(association)

    product_scoped_documents = []
    for document in documents:
        document_associations = associations_by_reference[document.id]
        if product_id is None:
            if not document_associations:
                product_scoped_documents.append(document)
        elif any(
            association.tenant_id == tenant_id
            and association.product_id == product_id
            for association in document_associations
        ):
            product_scoped_documents.append(document)
        elif not document_associations and document.category != "product_truth":
            product_scoped_documents.append(document)

    versions = requested_versions or {}
    eligible_documents = {
        document.id: document for document in product_scoped_documents
        if versions.get(document.id, document.version) == document.version
    }
    if not eligible_documents:
        return []

    authorized_versions = {
        identifier: (document.version, document.permission_revision)
        for identifier, document in eligible_documents.items()
    }
    current_documents = (
        ReferenceDocument.tenant_id == tenant_id,
        ReferenceDocument.approval_status == "approved",
    )
    current_chunks = db.query(ReferenceChunk, ReferenceDocument.permission_revision).join(
        ReferenceDocument, ReferenceDocument.id == ReferenceChunk.reference_id,
    ).filter(
        *current_documents, ReferenceChunk.tenant_id == tenant_id,
        ReferenceDocument.id.in_(authorized_versions),
        ReferenceChunk.document_version == ReferenceDocument.version,
    )

    def load_authorized_chunks():
        return [
            chunk for chunk, revision in current_chunks
            if authorized_versions[chunk.reference_id] == (chunk.document_version, revision)
        ]

    chunks = load_authorized_chunks()
    missing = eligible_documents.keys() - {chunk.reference_id for chunk in chunks}
    if missing:
        # Lock only legacy documents with no current chunks. Recheck after waiting for any other indexer.
        lock_query = db.query(ReferenceDocument).filter(
            *current_documents, ReferenceDocument.id.in_(missing),
        ).order_by(ReferenceDocument.id).with_for_update().populate_existing()
        indexable = [
            document for document in lock_query
            if authorized_versions[document.id] == (document.version, document.permission_revision)
        ]
        if indexable:
            indexed_ids = {
                identifier for (identifier,) in current_chunks.with_entities(ReferenceChunk.reference_id).filter(
                    ReferenceChunk.reference_id.in_(missing),
                ).distinct()
            }
            for document in indexable:
                if document.id not in indexed_ids:
                    index_reference_document(db, document, allow_keyword_fallback=True)
            chunks = load_authorized_chunks()

    vector_chunk_ids = {
        chunk.id for chunk in chunks
        if chunk.embedding_model == EMBEDDING_MODEL_ID
        and chunk.embedding_version == EMBEDDING_MODEL_VERSION
        and chunk.embedding_dimensions == EMBEDDING_DIMENSIONS
        and chunk.embedding_json is not None
    }
    query_vector = None
    if vector_chunk_ids:
        try:
            if embedding_stats is not None:
                embedding_stats["query_calls"] = embedding_stats.get("query_calls", 0) + 1
            query_vector = embed_query(query_text)
        except EmbeddingUnavailable:
            if embedding_stats is not None:
                embedding_stats["unavailable_calls"] = embedding_stats.get("unavailable_calls", 0) + 1
            logger.warning("reference query embedding unavailable; using keyword retrieval")

    ranked: list[dict[str, Any]] = []
    below_threshold: list[dict[str, Any]] = []
    for chunk in chunks:
        document = eligible_documents[chunk.reference_id]
        score = None
        search_type = "keyword"
        if query_vector is not None and chunk.id in vector_chunk_ids:
            score = cosine_similarity(query_vector, chunk.embedding_json)
            if score is not None:
                search_type = "vector"
        if score is None:
            score = keyword_relevance(query_text, chunk.chunk_text)
        item = {
            "document": document,
            "chunk": chunk,
            "relevance_score": score,
            "search_type": search_type,
            "priority": CATEGORY_PRIORITY.get(document.category, 99),
        }
        if search_type == "vector" and score < MIN_VECTOR_RELEVANCE:
            below_threshold.append(item)
            continue
        if search_type == "keyword" and score <= 0:
            below_threshold.append(item)
            continue
        ranked.append(item)

    required_ids = required_reference_ids or set()
    ranked.sort(
        key=lambda item: (
            0 if item["document"].id in required_ids else 1,
            item["priority"],
            -item["relevance_score"],
            0 if item["document"].id == preferred_reference_id else 1,
            item["document"].id,
            item["chunk"].chunk_index,
        )
    )
    category_counts: dict[str, int] = defaultdict(int)
    document_counts: dict[int, int] = defaultdict(int)
    selected: list[dict[str, Any]] = []
    for item in ranked:
        category = item["document"].category
        document_id = item["document"].id
        category_limit = CATEGORY_LIMITS.get(category, 2)
        if (
            category_counts[category] >= category_limit
            or document_counts[document_id] >= MAX_CHUNKS_PER_DOCUMENT
        ):
            continue
        selected.append(item)
        category_counts[category] += 1
        document_counts[document_id] += 1
        if len(selected) >= max_results:
            break
    category_minimums = {
        category: 1 for category in (required_categories or set())
    }
    category_minimums.update(required_category_minimums or {})
    for category, minimum in category_minimums.items():
        if minimum <= category_counts[category]:
            continue
        fallbacks = [
            item
            for item in below_threshold
            if item["document"].category == category
            and item not in selected
        ]
        for fallback in fallbacks:
            if category_counts[category] >= minimum or len(selected) >= max_results:
                break
            if document_counts[fallback["document"].id] >= MAX_CHUNKS_PER_DOCUMENT:
                continue
            selected.append(fallback)
            category_counts[category] += 1
            document_counts[fallback["document"].id] += 1
    for reference_id in sorted(required_ids):
        if any(item["document"].id == reference_id for item in selected):
            continue
        if len(selected) >= max_results:
            break
        fallbacks = [
            item
            for item in (*ranked, *below_threshold)
            if item["document"].id == reference_id and item not in selected
        ]
        if fallbacks:
            selected.append(fallbacks[0])
    return selected
