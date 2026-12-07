import hashlib
import math
import os
import re
import tempfile
import uuid
from pathlib import Path

import pytest


os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["ENVIRONMENT"] = "test"
os.environ["GROQ_API_KEY"] = ""
if "KALAI_TEST_DATABASE_URL" in os.environ:
    os.environ["DATABASE_URL"] = os.environ["KALAI_TEST_DATABASE_URL"]
else:
    default_database = Path(tempfile.gettempdir()) / f"kalai-pytest-{uuid.uuid4().hex}.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{default_database.as_posix()}"
os.environ["STORAGE_PATH"] = str(
    Path(tempfile.gettempdir()) / f"kalai-pytest-storage-{uuid.uuid4().hex}"
)


def pytest_collection_finish(session):
    from app.database import engine
    from app.migration_safety import (
        validate_disposable_postgres_migration_target,
        validate_isolated_sqlite_database_url,
    )

    try:
        if engine.url.get_backend_name() in {"postgresql", "postgresql+psycopg"}:
            validate_disposable_postgres_migration_target(
                database_url=str(engine.url),
                allow_disposable_migration=os.getenv("KALAI_ALLOW_DISPOSABLE_MIGRATION"),
                dotenv_disabled=os.getenv("PYTHON_DOTENV_DISABLED"),
                environment=os.getenv("ENVIRONMENT", ""),
            )
        else:
            validate_isolated_sqlite_database_url(str(engine.url))
    except RuntimeError as exc:
        raise pytest.UsageError(f"Unsafe backend test database: {exc}") from exc


def _test_embedding(text: str) -> list[float]:
    vector = [0.0] * 384
    for token in set(re.findall(r"[a-z0-9]{2,}", text.casefold())):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        vector[int.from_bytes(digest[:2], "big") % len(vector)] += 1.0
    magnitude = math.sqrt(sum(value * value for value in vector))
    if magnitude == 0:
        return vector
    return [value / magnitude for value in vector]


@pytest.fixture(autouse=True)
def deterministic_reference_embeddings(monkeypatch):
    monkeypatch.setattr(
        "app.reference_embeddings.embed_passages",
        lambda passages: [_test_embedding(passage) for passage in passages],
    )
    monkeypatch.setattr(
        "app.reference_retrieval.embed_query",
        _test_embedding,
    )
