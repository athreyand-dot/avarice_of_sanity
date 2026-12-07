"""Read the development SQLite source and rehearse Phase 6 on disposable copies."""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.migration_safety import validate_disposable_migration_target

REVISIONS = ("0027_phase62_integrations", "0028_phase63_ingestion", "0029_phase66_passive")
SOURCE_REVISION = "0026_phase5a6_department_handoffs"


def readonly(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.execute("PRAGMA query_only=ON")
    assert Path(db.execute("PRAGMA database_list").fetchone()[2]).resolve() == path
    return db


def snapshot(path):
    with closing(readonly(path)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        revision = db.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        objects = db.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        tables = {}
        for kind, name, _, _ in objects:
            if kind == "table" and name != "alembic_version":
                identifier = '"' + name.replace('"', '""') + '"'
                values = sorted(map(repr, db.execute(f"SELECT * FROM {identifier}")))
                tables[name] = (len(values), hashlib.sha256("\n".join(values).encode()).hexdigest())
        return revision, tables, objects


def migrate(target, *actions):
    url = f"sqlite:///{target.as_posix()}"
    assert validate_disposable_migration_target(
        database_url=url, declared_path=str(target), allow_disposable_migration="1",
        dotenv_disabled="1", environment="test",
    ) == target
    env = {
        **os.environ, "DATABASE_URL": url, "KALAI_DISPOSABLE_DATABASE_PATH": str(target),
        "KALAI_ALLOW_DISPOSABLE_MIGRATION": "1", "PYTHON_DOTENV_DISABLED": "1",
        "ENVIRONMENT": "test", "GROQ_API_KEY": "", "OPENAI_API_KEY": "", "ANTHROPIC_API_KEY": "",
    }
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *actions], cwd=BACKEND, env=env,
        capture_output=True, text=True, timeout=90,
    )
    if result.returncode:
        raise RuntimeError(f"Disposable migration command failed: {' '.join(actions)}")


def assert_preserved(before, after):
    _, tables, objects = before
    _, result, observed_objects = after
    assert all(result.get(name) == value for name, value in tables.items())
    assert set(objects).issubset(observed_objects)


def seed_integration(target, app_id, credential_id, mapping_id, credential, receipt_id=None):
    with closing(sqlite3.connect(target)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        user, tenant = db.execute(
            "SELECT membership.user_id, membership.tenant_id FROM memberships AS membership "
            "JOIN users ON users.id=membership.user_id WHERE users.is_active=1 ORDER BY membership.id LIMIT 1"
        ).fetchone()
        if receipt_id is None:
            db.execute(
                "INSERT INTO external_applications VALUES (?, ?, 'Phase 6.7 rehearsal', 'phase 6.7 rehearsal', "
                "'', '[\"work:ingest\"]', NULL, 1, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                (app_id, tenant, user),
            )
            db.execute(
                "INSERT INTO external_application_credentials VALUES "
                "(?, ?, ?, ?, ?, CURRENT_TIMESTAMP, datetime('now', '+1 day'), NULL)",
                (credential_id, app_id, tenant, hashlib.sha256(credential.encode()).hexdigest(), user),
            )
            db.execute(
                "INSERT INTO external_identity_mappings VALUES "
                "(?, ?, ?, 'synthetic-subject', ?, ?, CURRENT_TIMESTAMP, NULL)",
                (mapping_id, app_id, tenant, user, user),
            )
        else:
            db.execute(
                "INSERT INTO external_work_receipts VALUES "
                "(?, ?, ?, ?, ?, 'review', 'rehearsal', 'r1', NULL, ?, NULL, CURRENT_TIMESTAMP, 'ready', '{}')",
                (receipt_id, tenant, app_id, mapping_id, user, "1" * 64),
            )


def verify_migrated_identity(candidate, smoke, credential, mapping_id):
    from datetime import timedelta

    shutil.copyfile(candidate, smoke)
    os.environ.update(
        DATABASE_URL=f"sqlite:///{smoke.as_posix()}", PYTHON_DOTENV_DISABLED="1",
        ENVIRONMENT="test", GROQ_API_KEY="", SECRET_KEY=secrets.token_hex(32),
    )
    from app.database import SessionLocal, engine
    from app.external_authorization import IntegrationScope, authorize_external_request, issue_employee_delegation
    from app.migration_safety import validate_isolated_sqlite_database_url
    from app.models import AuthSession, ExternalIdentityMapping, User, utc_now

    assert validate_isolated_sqlite_database_url(str(engine.url)) == smoke
    try:
        with SessionLocal() as db:
            mapping = db.get(ExternalIdentityMapping, mapping_id)
            user = db.get(User, mapping.user_id)
            session = AuthSession(user_id=user.id, jti=uuid4().hex, expires_at=utc_now() + timedelta(minutes=5))
            db.add(session)
            db.flush()
            delegation, _ = issue_employee_delegation(
                db, tenant_id=mapping.tenant_id, application_id=mapping.application_id,
                mapping_id=mapping.id, user=user, session_jti=session.jti,
            )
            result = authorize_external_request(
                db, token=credential, scope=IntegrationScope.INGESTION, delegation=delegation,
            )
            assert (result.application_id, result.mapping_id, result.user.id) == (
                mapping.application_id, mapping.id, mapping.user_id,
            )
    finally:
        engine.dispose()


def replace(source, destination, rollback):
    assert source.parent == destination.parent == rollback.parent
    assert all(path.name.startswith("kalai-disposable-") for path in (source, destination, rollback))
    assert not rollback.exists()
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "[IO.File]::Replace($env:KALAI_PHASE67_STAGE, $env:KALAI_PHASE67_LIVE, $env:KALAI_PHASE67_ROLLBACK)"],
        env={**os.environ, "KALAI_PHASE67_STAGE": str(source), "KALAI_PHASE67_LIVE": str(destination),
             "KALAI_PHASE67_ROLLBACK": str(rollback)},
        check=True, capture_output=True, timeout=30,
    )


def main():
    source = (BACKEND / "kalai.db").resolve(strict=True)
    with TemporaryDirectory(prefix="kalai-phase67-rehearsal-") as directory:
        root = Path(directory).resolve()
        original, candidate, fresh, stage, rollback, failed, smoke = (
            root / f"kalai-disposable-{name}.db"
            for name in ("original", "candidate", "fresh", "stage", "rollback", "quarantine", "smoke")
        )
        with closing(readonly(source)) as live, closing(sqlite3.connect(original)) as copied:
            live.backup(copied)
        source_snapshot = snapshot(original)
        assert source_snapshot[0] == SOURCE_REVISION
        shutil.copyfile(original, candidate)
        app_id, credential_id, mapping_id, receipt_id = (str(uuid4()) for _ in range(4))
        credential = f"kalai_app_{credential_id}.{secrets.token_urlsafe(32)}"
        for step, revision in enumerate(REVISIONS):
            before = snapshot(candidate)
            migrate(candidate, "upgrade", revision)
            after = snapshot(candidate)
            assert after[0] == revision
            assert_preserved(before, after)
            if step == 0:
                seed_integration(candidate, app_id, credential_id, mapping_id, credential)
            elif step == 1:
                seed_integration(candidate, app_id, credential_id, mapping_id, credential, receipt_id)
            print(f"{revision} preserved {len(before[1])} pre-existing tables row-for-row")
        migrate(candidate, "check")
        migrate(fresh, "upgrade", "head")
        migrate(fresh, "check")
        assert snapshot(fresh)[0] == REVISIONS[-1]
        target_snapshot = snapshot(candidate)
        assert_preserved(source_snapshot, target_snapshot)
        for table in ("passive_guidance_states", "passive_guidance_budgets"):
            assert target_snapshot[1][table][0] == 0
        verify_migrated_identity(candidate, smoke, credential, mapping_id)
        shutil.copyfile(candidate, stage)
        replace(stage, original, rollback)
        assert snapshot(original) == target_snapshot
        replace(rollback, original, failed)
        assert snapshot(original) == source_snapshot
        assert snapshot(failed) == target_snapshot
        print(json.dumps({
            "fresh_head": REVISIONS[-1], "source_tables": len(source_snapshot[1]),
            "integrity": "ok", "foreign_key_violations": 0, "drift": "none",
            "atomic_replace_and_reverse": "passed", "source_access": "read-only",
            "migrated_credential_and_mapping": "passed",
        }))


if __name__ == "__main__":
    main()
