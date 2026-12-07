from pathlib import Path
import os
import tempfile
import uuid

import pytest

from app.migration_safety import (
    validate_disposable_migration_target,
    validate_disposable_postgres_migration_target,
)


def _arguments(path: Path) -> dict[str, str]:
    return {
        "database_url": f"sqlite:///{path.as_posix()}",
        "declared_path": str(path),
        "allow_disposable_migration": "1",
        "dotenv_disabled": "1",
        "environment": "test",
    }


def test_accepts_exact_disposable_sqlite_target_under_temp():
    path = Path(tempfile.gettempdir()).resolve() / "kalai-disposable-check.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    assert validate_disposable_migration_target(**_arguments(path)) == path


def test_accepts_only_explicit_loopback_postgresql_test_target():
    args = {
        "database_url": "postgresql+psycopg://postgres@127.0.0.1:55432/kalai_phase8",
        "allow_disposable_migration": "1",
        "dotenv_disabled": "1",
        "environment": "test",
    }
    assert validate_disposable_postgres_migration_target(**args) == args["database_url"]

    with pytest.raises(RuntimeError, match="loopback host"):
        validate_disposable_postgres_migration_target(
            **{**args, "database_url": "postgresql+psycopg://postgres@db.example.test/kalai_phase8"}
        )
    with pytest.raises(RuntimeError, match="test prefix"):
        validate_disposable_postgres_migration_target(
            **{**args, "database_url": "postgresql+psycopg://postgres@127.0.0.1:55432/production"}
        )


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"allow_disposable_migration": None}, "KALAI_ALLOW_DISPOSABLE_MIGRATION"),
        ({"dotenv_disabled": "0"}, "PYTHON_DOTENV_DISABLED"),
        ({"environment": "development"}, "ENVIRONMENT=test"),
        ({"database_url": "sqlite:///./kalai.db"}, "absolute path"),
        ({"database_url": "postgresql://localhost/app"}, "Only a file-backed SQLite"),
    ],
)
def test_rejects_non_isolated_migration_targets(override, message):
    args = _arguments(Path(tempfile.gettempdir()).resolve() / "kalai-disposable-check.db")
    args.update(override)
    with pytest.raises(RuntimeError, match=message):
        validate_disposable_migration_target(**args)


def test_rejects_mismatched_target_and_development_location():
    path = Path(tempfile.gettempdir()).resolve() / "kalai-disposable-one.db"
    args = _arguments(path)
    args["declared_path"] = str(path.with_name("kalai-disposable-two.db"))
    with pytest.raises(RuntimeError, match="does not match"):
        validate_disposable_migration_target(**args)

    args = _arguments(Path(__file__).resolve().parents[1] / "kalai.db")
    with pytest.raises(RuntimeError, match="filenames are denied"):
        validate_disposable_migration_target(**args)


def test_rejects_hard_link_alias_to_protected_backup(tmp_path):
    backup = (
        Path(__file__).resolve().parents[1]
        / "recovery_backups"
        / "kalai-known-violations-20261203T140011Z.db"
    )
    hard_link = tmp_path / f"kalai-disposable-hardlink-{uuid.uuid4().hex}.db"
    try:
        os.link(backup, hard_link)
    except OSError as exc:
        pytest.skip(f"Hard links are unavailable in this environment: {exc}")
    try:
        with pytest.raises(RuntimeError, match="aliases are denied"):
            validate_disposable_migration_target(**_arguments(hard_link))
    finally:
        hard_link.unlink()


def test_rejects_symlink_to_protected_backup(tmp_path):
    backup = (
        Path(__file__).resolve().parents[1]
        / "recovery_backups"
        / "kalai-known-violations-20261203T140011Z.db"
    )
    symbolic_link = tmp_path / f"kalai-disposable-symlink-{uuid.uuid4().hex}.db"
    try:
        symbolic_link.symlink_to(backup)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symbolic links are unavailable in this environment: {exc}")
    try:
        with pytest.raises(RuntimeError, match="Symlinked or junction"):
            validate_disposable_migration_target(**_arguments(symbolic_link))
    finally:
        symbolic_link.unlink()
