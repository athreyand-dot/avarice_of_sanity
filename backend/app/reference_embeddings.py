from __future__ import annotations

import hashlib
import logging
import math
import re
from functools import lru_cache
from typing import Iterable

import httpx
from huggingface_hub.errors import HfHubHTTPError

from app.config import settings
from app.models import ReferenceChunk, ReferenceDocument

logger = logging.getLogger("kalai.references")

EMBEDDING_MODEL_ID = "BAAI/bge-small-en-v1.5"
EMBEDDING_MODEL_VERSION = "fastembed-0.9.1"
EMBEDDING_DIMENSIONS = 384
MAX_CHUNK_WORDS = 220
CHUNK_OVERLAP_WORDS = 35
_WORD_PATTERN = re.compile(r"\S+")
_TOKEN_PATTERN = re.compile(r"[a-z0-9]{2,}")


class EmbeddingUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _embedding_model():
    try:
        from fastembed import TextEmbedding

        model = TextEmbedding(
            model_name=EMBEDDING_MODEL_ID,
            cache_dir=settings.EMBEDDING_CACHE_DIR,
            threads=2,
            providers=["CPUExecutionProvider"],
        )
    except (ImportError, OSError, RuntimeError, ValueError, httpx.HTTPError, HfHubHTTPError) as exc:
        raise EmbeddingUnavailable("Local reference embedding model is unavailable") from exc
    return model


def _normalize(vector: Iterable[float]) -> list[float]:
    values = [float(value) for value in vector]
    if len(values) != EMBEDDING_DIMENSIONS:
        raise EmbeddingUnavailable("Local reference embedding has an unexpected dimension")
    magnitude = math.sqrt(sum(value * value for value in values))
    if not magnitude:
        raise EmbeddingUnavailable("Local reference embedding is empty")
    return [value / magnitude for value in values]


def embed_passages(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    try:
        vectors = list(_embedding_model().passage_embed(texts))
    except (ImportError, OSError, RuntimeError, ValueError, httpx.HTTPError, HfHubHTTPError) as exc:
        raise EmbeddingUnavailable("Local reference passage embedding failed") from exc
    if len(vectors) != len(texts):
        raise EmbeddingUnavailable("Local reference passage embedding returned an incomplete batch")
    return [_normalize(vector) for vector in vectors]


def embed_query(text: str) -> list[float]:
    try:
        vectors = list(_embedding_model().query_embed([text]))
    except (ImportError, OSError, RuntimeError, ValueError, httpx.HTTPError, HfHubHTTPError) as exc:
        raise EmbeddingUnavailable("Local reference query embedding failed") from exc
    if len(vectors) != 1:
        raise EmbeddingUnavailable("Local reference query embedding returned an invalid result")
    return _normalize(vectors[0])


def cosine_similarity(left: object, right: object) -> float | None:
    if (
        not isinstance(left, list)
        or not isinstance(right, list)
        or len(left) != EMBEDDING_DIMENSIONS
        or len(right) != EMBEDDING_DIMENSIONS
    ):
        return None
    if any(
        isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
        for value in (*left, *right)
    ):
        return None
    score = sum(float(a) * float(b) for a, b in zip(left, right))
    return round(max(0.0, min(1.0, score)), 6)


def keyword_relevance(query: str, text: str) -> float:
    query_terms = set(_TOKEN_PATTERN.findall(query.casefold()))
    if not query_terms:
        return 0.0
    document_terms = set(_TOKEN_PATTERN.findall(text.casefold()))
    return round(len(query_terms & document_terms) / len(query_terms), 6)


def chunk_reference_text(title: str, markdown_content: str) -> list[tuple[int, str, str]]:
    words = list(_WORD_PATTERN.finditer(markdown_content))
    if not words:
        return []
    chunks: list[tuple[int, str, str]] = []
    start = 0
    while start < len(words):
        end = min(start + MAX_CHUNK_WORDS, len(words))
        passage = markdown_content[words[start].start():words[end - 1].end()]
        chunk_text = f"{title}\n\n{passage}"
        chunks.append((
            len(chunks),
            chunk_text,
            hashlib.sha256(chunk_text.encode("utf-8")).hexdigest(),
        ))
        if end == len(words):
            break
        start = end - CHUNK_OVERLAP_WORDS
    return chunks


def index_reference_document(
    db,
    document: ReferenceDocument,
    *,
    allow_keyword_fallback: bool = True,
) -> int:
    passages = chunk_reference_text(document.title, document.markdown_content)
    if not passages:
        raise ValueError(f"Reference document {document.id} has no indexable content")

    try:
        vectors = embed_passages([passage for _, passage, _ in passages])
    except EmbeddingUnavailable:
        if not allow_keyword_fallback:
            raise
        logger.warning(
            "reference embedding unavailable; storing keyword-searchable chunks reference_id=%s",
            document.id,
        )
        vectors = [None] * len(passages)

    db.query(ReferenceChunk).filter(
        ReferenceChunk.reference_id == document.id,
        ReferenceChunk.document_version == document.version,
    ).delete(synchronize_session=False)
    db.add_all([
        ReferenceChunk(
            tenant_id=document.tenant_id,
            reference_id=document.id,
            document_version=document.version,
            chunk_index=chunk_index,
            chunk_text=passage,
            content_sha256=content_sha256,
            embedding_model=EMBEDDING_MODEL_ID if vector is not None else None,
            embedding_version=EMBEDDING_MODEL_VERSION if vector is not None else None,
            embedding_dimensions=EMBEDDING_DIMENSIONS if vector is not None else None,
            embedding_json=vector,
        )
        for (chunk_index, passage, content_sha256), vector in zip(passages, vectors)
    ])
    db.flush()
    return len(passages)
