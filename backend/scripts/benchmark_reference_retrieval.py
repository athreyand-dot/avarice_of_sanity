import json
from time import perf_counter

from app.reference_embeddings import (
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL_ID,
    EMBEDDING_MODEL_VERSION,
    cosine_similarity,
    embed_passages,
    embed_query,
    keyword_relevance,
)
from app.reference_retrieval import MIN_VECTOR_RELEVANCE


DOCUMENTS = [
    {
        "slug": "acme-traillite-mini-product-truth",
        "category": "product_truth",
        "text": (
            "Acme TrailLite Mini. At standard brightness, runtime is up to 12 hours. "
            "Battery capacity is 4,000 mAh."
        ),
    },
    {
        "slug": "acme-traillite-pro-product-truth",
        "category": "product_truth",
        "text": (
            "Acme TrailLite Pro. At standard brightness, runtime is up to 18 hours. "
            "Battery capacity is 6,000 mAh."
        ),
    },
    {
        "slug": "acme-traillite-max-product-truth",
        "category": "product_truth",
        "text": (
            "Acme TrailLite Max. At standard brightness, runtime is up to 24 hours. "
            "Battery capacity is 8,000 mAh."
        ),
    },
    {
        "slug": "acme-packlite-product-truth",
        "category": "product_truth",
        "text": (
            "Acme PackLite. A compact travel light with 6,000 mAh battery capacity "
            "and runtime up to 18 hours."
        ),
    },
    {
        "slug": "acme-trail-lite-return-policy",
        "category": "product_truth",
        "text": (
            "Acme TrailLite products can be returned within 30 days of purchase "
            "for a refund when eligible."
        ),
    },
    {
        "slug": "acme-brand-voice",
        "category": "brand_guidelines",
        "text": (
            "Acme brand voice is clear, warm, practical, and conversational. "
            "Avoid exaggerated product claims."
        ),
    },
]

CASES = [
    {
        "case_id": "mini-runtime",
        "query": "How many hours does the TrailLite Mini run at standard brightness?",
        "expected_slug": "acme-traillite-mini-product-truth",
    },
    {
        "case_id": "pro-runtime",
        "query": "What is the TrailLite Pro runtime at standard brightness?",
        "expected_slug": "acme-traillite-pro-product-truth",
    },
    {
        "case_id": "max-battery-capacity",
        "query": "What is the battery capacity of the TrailLite Max?",
        "expected_slug": "acme-traillite-max-product-truth",
    },
    {
        "case_id": "trail-lite-return-window",
        "query": "What is the refund window for Acme TrailLite products?",
        "expected_slug": "acme-trail-lite-return-policy",
    },
    {
        "case_id": "brand-voice",
        "query": "What tone should Acme use in its social ad?",
        "expected_slug": "acme-brand-voice",
    },
    {
        "case_id": "ambiguous-runtime",
        "query": "How long does it run?",
        "expected_slug": None,
        "missing_context": ["product"],
    },
]


def main() -> None:
    passage_started = perf_counter()
    passage_vectors = embed_passages([document["text"] for document in DOCUMENTS])
    passage_embedding_ms = (perf_counter() - passage_started) * 1000

    results = []
    for case in CASES:
        started = perf_counter()
        query_vector = embed_query(case["query"])
        query_latency_ms = (perf_counter() - started) * 1000
        ranked = []
        for document, vector in zip(DOCUMENTS, passage_vectors):
            vector_score = cosine_similarity(query_vector, vector)
            if vector_score is None:
                raise RuntimeError(f"Invalid embedding vector for {document['slug']}")
            ranked.append({
                "slug": document["slug"],
                "category": document["category"],
                "vector_score": vector_score,
                "keyword_score": keyword_relevance(case["query"], document["text"]),
                "above_vector_threshold": vector_score >= MIN_VECTOR_RELEVANCE,
            })
        ranked.sort(key=lambda item: (-item["vector_score"], item["slug"]))
        expected_slug = case["expected_slug"]
        missing_context = case.get("missing_context", [])
        results.append({
            "case_id": case["case_id"],
            "query": case["query"],
            "expected_slug": expected_slug,
            "actual_top1_slug": (
                None if missing_context else ranked[0]["slug"] if ranked else None
            ),
            "unscoped_candidate_top1_slug": ranked[0]["slug"] if ranked else None,
            "selection_suppressed": bool(missing_context),
            "top1_correct": (
                None if expected_slug is None
                else bool(ranked and ranked[0]["slug"] == expected_slug)
            ),
            "missing_context": missing_context,
            "failure_reason": (
                "Product identity is absent; do not make a product-specific claim."
                if missing_context else None
            ),
            "retrieval_latency_ms": round(query_latency_ms, 3),
            "ranked_candidates": ranked,
        })

    scored = [result for result in results if result["top1_correct"] is not None]
    report = {
        "embedding": {
            "model": EMBEDDING_MODEL_ID,
            "version": EMBEDDING_MODEL_VERSION,
            "dimensions": EMBEDDING_DIMENSIONS,
            "minimum_vector_relevance": MIN_VECTOR_RELEVANCE,
            "passage_count": len(DOCUMENTS),
            "passage_embedding_ms": round(passage_embedding_ms, 3),
        },
        "scope": (
            "Synthetic local BGE candidate-ranking diagnostic only; candidates are not "
            "product-scoped final evidence. Tenant, brand, task, subrole, approval, "
            "and product filtering are covered by database integration tests."
        ),
        "cases": results,
        "summary": {
            "scored_cases": len(scored),
            "top1_correct": sum(result["top1_correct"] for result in scored),
            "mean_query_latency_ms": round(
                sum(result["retrieval_latency_ms"] for result in results) / len(results),
                3,
            ),
        },
        "usage_metrics": {
            "inference_performed": False,
            "input_tokens": None,
            "output_tokens": None,
            "estimated_cost": None,
            "note": "The local embedding benchmark has no token/cost accounting and calls no AI provider.",
        },
    }
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
