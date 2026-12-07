from __future__ import annotations

import os
import tempfile
from pathlib import Path

from sqlalchemy.engine import make_url


_TRUE_VALUES = {"1", "true", "yes", "on"}


def _contains_link_component(path: Path) -> bool:
    probe = path
    while True:
        if probe.is_symlink():
            return True
        is_junction = getattr(probe, "is_junction", None)
        if callable(is_junction) and is_junction():
            return True
        if probe.parent == probe:
            return False
        probe = probe.parent


def _protected_database_paths() -> list[Path]:
    backend_root = Path(__file__).resolve().parents[1]
    paths = [backend_root / "kalai.db"]
    backup_directory = backend_root / "recovery_backups"
    if backup_directory.is_dir():
        paths.extend(backup_directory.glob("*.db"))
    return paths


def _aliases_protected_database(path: Path) -> bool:
    for protected_path in _protected_database_paths():
        if not protected_path.exists():
            continue
        try:
            if os.path.samefile(path, protected_path):
                return True
        except OSError:
            if path.resolve() == protected_path.resolve():
                return True
    return False


def validate_isolated_sqlite_database_url(database_url: str) -> Path:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.query:
        raise RuntimeError("Only a file-backed SQLite database without URL options is allowed.")

    actual_path = Path(url.database)
    if not actual_path.is_absolute():
        raise RuntimeError("The resolved SQLite database URL must use an absolute path.")
    if _contains_link_component(actual_path):
        raise RuntimeError("Symlinked or junction database paths are not allowed.")
    actual_path = actual_path.resolve()
    if actual_path.name.lower() in {"kalai.db", "production.db", "development.db"}:
        raise RuntimeError("Development and production database filenames are denied.")
    if _aliases_protected_database(actual_path):
        raise RuntimeError("Protected development and recovery-backup database aliases are denied.")

    temp_root = Path(tempfile.gettempdir()).resolve()
    try:
        actual_path.relative_to(temp_root)
    except ValueError as exc:
        raise RuntimeError("The disposable database must be under the system temp directory.") from exc
    if not actual_path.name.lower().startswith("kalai-"):
        raise RuntimeError("Disposable database filename must start with 'kalai-'.")
    if actual_path.suffix.lower() not in {".db", ".sqlite", ".sqlite3"}:
        raise RuntimeError("The disposable database must use a recognized SQLite extension.")
    return actual_path


def validate_disposable_migration_target(
    *,
    database_url: str,
    declared_path: str | None,
    allow_disposable_migration: str | None,
    dotenv_disabled: str | None,
    environment: str,
) -> Path:
    if allow_disposable_migration != "1":
        raise RuntimeError("Set KALAI_ALLOW_DISPOSABLE_MIGRATION=1 to run migrations.")
    if (dotenv_disabled or "").strip().lower() not in _TRUE_VALUES:
        raise RuntimeError("PYTHON_DOTENV_DISABLED must be enabled for migrations.")
    if environment.strip().lower() != "test":
        raise RuntimeError("Migrations are allowed only with ENVIRONMENT=test.")
    if not declared_path:
        raise RuntimeError("KALAI_DISPOSABLE_DATABASE_PATH must explicitly name the target.")

    actual_path = validate_isolated_sqlite_database_url(database_url)
    expected_path = Path(declared_path)
    if not expected_path.is_absolute():
        raise RuntimeError("KALAI_DISPOSABLE_DATABASE_PATH must be absolute.")
    if _contains_link_component(expected_path):
        raise RuntimeError("Symlinked or junction disposable paths are not allowed for migrations.")
    expected_path = expected_path.resolve()
    if actual_path != expected_path:
        raise RuntimeError("The resolved database URL does not match the declared disposable path.")
    if not actual_path.name.lower().startswith("kalai-disposable-"):
        raise RuntimeError("The disposable migration database filename must start with 'kalai-disposable-'.")
    if not actual_path.parent.is_dir():
        raise RuntimeError("The disposable migration database parent directory must already exist.")
    return actual_path


def validate_disposable_postgres_migration_target(
    *,
    database_url: str,
    allow_disposable_migration: str | None,
    dotenv_disabled: str | None,
    environment: str,
) -> str:
    if allow_disposable_migration != "1":
        raise RuntimeError("Set KALAI_ALLOW_DISPOSABLE_MIGRATION=1 to run migrations.")
    if (dotenv_disabled or "").strip().lower() not in _TRUE_VALUES:
        raise RuntimeError("PYTHON_DOTENV_DISABLED must be enabled for migrations.")
    if environment.strip().lower() != "test":
        raise RuntimeError("Migrations are allowed only with ENVIRONMENT=test.")

    url = make_url(database_url)
    if url.get_backend_name() not in {"postgresql", "postgresql+psycopg"}:
        raise RuntimeError("PostgreSQL migration target must use a PostgreSQL URL.")
    host = (url.host or "").strip().lower()
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("Disposable PostgreSQL migrations require a loopback host.")
    database = (url.database or "").strip().lower()
    if not database.startswith(("kalai_phase8", "kalai_test", "kalai_disposable")):
        raise RuntimeError("Disposable PostgreSQL database name must start with a Kalai test prefix.")
    return database_url
