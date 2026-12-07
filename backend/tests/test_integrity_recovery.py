import json
import hashlib
import os
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["ENVIRONMENT"] = "test"
os.environ["GROQ_API_KEY"] = ""
_TEST_DB = Path(tempfile.gettempdir()) / f"kalai-recovery-tests-{uuid.uuid4().hex}.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB.as_posix()}"
os.environ["STORAGE_PATH"] = str(_TEST_DB.with_suffix(".storage"))
os.environ["SECRET_KEY"] = f"recovery-test-secret-{uuid.uuid4().hex}"

from app.integrity_recovery import (  # noqa: E402
    CURRENT_RECOVERY_REVISION,
    IntegrityRecoveryError,
    _logical_fingerprint,
    _sqlite_table_names,
    _table_columns,
    _validate_backup,
    _whole_database_fingerprint,
    apply_recovery,
    create_fresh_sqlite_backup,
    inspect_recovery,
    validate_database_target,
)


BACKEND_ROOT = Path(__file__).resolve().parents[1]
BACKUP_PATH = BACKEND_ROOT / "recovery_backups" / "kalai-known-violations-20261203T140011Z.db"
MANIFEST_PATH = BACKUP_PATH.with_suffix(".json")
DEVELOPMENT_PATH = BACKEND_ROOT / "kalai.db"
EXPECTED_BACKUP_SHA256 = "213892a5ee337ceb222aa0ff33a2cd1d5f8c3a9417f588c16e3581ecb3c7587a"


def _engine_factory(database_url):
    from app.database import create_database_engine

    return create_database_engine(database_url, pool_pre_ping=True)


def _protected_paths():
    return [DEVELOPMENT_PATH, BACKUP_PATH]


def _run_alembic(database_url, database_path, *arguments):
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": database_url,
            "PYTHON_DOTENV_DISABLED": "1",
            "ENVIRONMENT": "test",
            "GROQ_API_KEY": "",
            "KALAI_ALLOW_DISPOSABLE_MIGRATION": "1",
            "KALAI_DISPOSABLE_DATABASE_PATH": str(database_path.resolve()),
        }
    )
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout + result.stderr


def _run_recovery_cli(arguments, *, database_url=None):
    env = os.environ.copy()
    env.update(
        {
            "PYTHON_DOTENV_DISABLED": "1",
            "ENVIRONMENT": "test",
            "GROQ_API_KEY": "",
        }
    )
    if database_url is not None:
        env["DATABASE_URL"] = database_url
    result = subprocess.run(
        [sys.executable, "scripts/recover_database_integrity.py", *map(str, arguments)],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout)


def _new_disposable_root(tmp_path):
    root = tmp_path / f"kalai-recovery-disposable-{uuid.uuid4().hex}"
    root.mkdir()
    return root


def test_recovery_cli_clones_inspects_and_applies_only_to_disposable_copy(tmp_path):
    root = _new_disposable_root(tmp_path)
    target = root / f"kalai-disposable-cli-{uuid.uuid4().hex}.db"
    clone_report = _run_recovery_cli(
        [
            "clone",
            "--verified-backup",
            BACKUP_PATH,
            "--backup-manifest",
            MANIFEST_PATH,
            "--expected-backup-sha256",
            EXPECTED_BACKUP_SHA256,
            "--disposable-root",
            root,
            "--target-path",
            target,
        ]
    )
    assert clone_report["foreign_key_violation_count"] == 21
    assert Path(clone_report["path"]) == target

    url = _database_url(target)
    _run_alembic(url, target, "upgrade", "head")
    shared_arguments = [
        "--verified-backup",
        BACKUP_PATH,
        "--backup-manifest",
        MANIFEST_PATH,
        "--expected-backup-sha256",
        EXPECTED_BACKUP_SHA256,
        "--database-url",
        url,
        "--database-path",
        target,
        "--disposable-root",
        root,
    ]
    inspection = _run_recovery_cli(["inspect", *shared_arguments], database_url=url)
    assert inspection["status"] == "ready"
    assert inspection["foreign_key_violation_count"] == 21
    apply_report = _run_recovery_cli(
        [
            "apply",
            *shared_arguments,
            "--expected-source-fingerprint",
            inspection["source_fingerprint"],
            "--rollback-backup-path",
            root / f"kalai-disposable-cli-rollback-{uuid.uuid4().hex}.db",
            "--operator-identity",
            "disposable-cli-acceptance-test",
            "--authorize-recovery",
        ],
        database_url=url,
    )
    assert apply_report["status"] == "recovered"
    assert apply_report["foreign_key_violation_count_after"] == 0
    assert Path(apply_report["rollback_backup"]["path"]).is_file()
    with sqlite3.connect(target) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def _database_url(path):
    return f"sqlite:///{path.resolve().as_posix()}"


def _migrated_backup_copy(tmp_path, revision="head"):
    root = _new_disposable_root(tmp_path)
    target = root / f"kalai-disposable-recovery-{uuid.uuid4().hex}.db"
    backup_connection, _manifest, backup_hash = _validate_backup(
        BACKUP_PATH.resolve(),
        MANIFEST_PATH.resolve(),
        EXPECTED_BACKUP_SHA256,
    )
    backup_connection.close()
    copied = create_fresh_sqlite_backup(
        source_path=BACKUP_PATH,
        target_path=target,
        disposable_root=root,
        protected_paths=_protected_paths(),
        engine_factory=_engine_factory,
        allowed_source_paths=[BACKUP_PATH],
    )
    assert copied["foreign_key_violation_count"] == 21
    url = _database_url(target)
    _run_alembic(url, target, "upgrade", revision)
    return root, target, url, backup_hash


def test_phase5a5_migration_preserves_reference_chunks_through_round_trip(tmp_path):
    source = sqlite3.connect(f"file:{BACKUP_PATH.as_posix()}?mode=ro", uri=True)
    expected_chunks = source.execute(
        "SELECT * FROM reference_chunks ORDER BY id"
    ).fetchall()
    source.close()
    assert expected_chunks

    _root, target, url, _backup_hash = _migrated_backup_copy(tmp_path)

    def reference_chunks():
        connection = sqlite3.connect(f"file:{target.as_posix()}?mode=ro", uri=True)
        try:
            return connection.execute(
                "SELECT * FROM reference_chunks ORDER BY id"
            ).fetchall()
        finally:
            connection.close()

    assert reference_chunks() == expected_chunks
    _run_alembic(url, target, "downgrade", "0024_integrity_recovery_preservation")
    assert reference_chunks() == expected_chunks
    _run_alembic(url, target, "upgrade", "head")
    assert reference_chunks() == expected_chunks


def _inspect(root, target, url, backup=BACKUP_PATH, manifest=MANIFEST_PATH):
    return inspect_recovery(
        database_url=url,
        declared_path=target,
        disposable_root=root,
        backup_path=backup,
        manifest_path=manifest,
        expected_backup_sha256=EXPECTED_BACKUP_SHA256,
        protected_paths=_protected_paths(),
        engine_factory=_engine_factory,
    )


def _apply(root, target, url, fingerprint, *, failure_point=None, authorized=True):
    rollback_path = root / f"kalai-disposable-rollback-{uuid.uuid4().hex}.db"
    return apply_recovery(
        database_url=url,
        declared_path=target,
        disposable_root=root,
        backup_path=BACKUP_PATH,
        manifest_path=MANIFEST_PATH,
        expected_backup_sha256=EXPECTED_BACKUP_SHA256,
        expected_source_fingerprint=fingerprint,
        rollback_backup_path=rollback_path,
        protected_paths=_protected_paths(),
        operator_identity="isolated-acceptance-test",
        authorized=authorized,
        engine_factory=_engine_factory,
        failure_point=failure_point,
    )


def test_recovery_preserves_full_history_is_idempotent_and_migration_is_drift_free(tmp_path):
    root, target, url, backup_hash = _migrated_backup_copy(tmp_path, "0027_phase62_integrations")
    before_backup_hash = hashlib.sha256(BACKUP_PATH.read_bytes()).hexdigest()
    before_connection = sqlite3.connect(f"file:{target.as_posix()}?mode=ro", uri=True)
    before_connection.row_factory = sqlite3.Row
    before_fingerprint = _whole_database_fingerprint(before_connection)
    before_connection.close()

    dry_run = _inspect(root, target, url)
    assert dry_run["status"] == "ready"
    assert dry_run["can_apply"] is True
    assert dry_run["foreign_key_violation_count"] == 21
    assert sum(item["table"] == "audit_logs" for item in dry_run["planned_changes"]) == 9
    assert sum(item["table"] == "rubric_versions" for item in dry_run["planned_changes"]) == 4
    assert dry_run["source_fingerprint"]

    result = _apply(root, target, url, dry_run["source_fingerprint"])
    assert result["status"] == "recovered"
    assert result["foreign_key_violation_count_before"] == 21
    assert result["foreign_key_violation_count_after"] == 0
    assert result["audit_rows_preserved"] == 9
    assert result["rubric_versions_archived"] == 4
    assert result["rubric_criteria_archived"] == 12
    assert result["evaluation_events_unchanged"] is True
    assert result["triggers_unchanged"] is True
    assert result["rollback_backup"]["integrity_check"] == "ok"
    assert result["rollback_backup"]["foreign_key_violation_count"] == 21
    rollback_connection = sqlite3.connect(
        f"file:{Path(result['rollback_backup']['path']).as_posix()}?mode=ro",
        uri=True,
    )
    rollback_connection.row_factory = sqlite3.Row
    assert _whole_database_fingerprint(rollback_connection) == before_fingerprint
    rollback_connection.close()

    repeated = _inspect(root, target, url)
    assert repeated["status"] == "already_recovered"
    assert repeated["recovery_run_id"] == result["recovery_run_id"]
    assert _apply(root, target, url, dry_run["source_fingerprint"])["status"] == "already_recovered"

    _run_alembic(url, target, "upgrade", "0028_phase63_ingestion")
    with sqlite3.connect(target) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        employee, tenant = connection.execute("SELECT user_id, tenant_id FROM memberships ORDER BY id").fetchone()
        app_id, key_id, mapping_id = (str(uuid.uuid4()) for _ in range(3))
        connection.execute(
            """INSERT INTO external_applications
               (id, tenant_id, name, name_key, description, scopes, authorization_revision,
                created_by_user_id, created_at, updated_at)
               VALUES (?, ?, 'Migration fixture', 'migration fixture', '', '["capabilities:read"]',
                       1, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)""",
            (app_id, tenant, employee),
        )
        connection.execute(
            """INSERT INTO external_application_credentials
               (id, application_id, tenant_id, secret_digest, created_by_user_id, created_at, expires_at)
               VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, datetime('now', '+1 day'))""",
            (key_id, app_id, tenant, "0" * 64, employee),
        )
        connection.execute(
            """INSERT INTO external_identity_mappings
               (id, application_id, tenant_id, subject, user_id, created_by_user_id, created_at)
               VALUES (?, ?, ?, 'migration-subject', ?, ?, CURRENT_TIMESTAMP)""",
            (mapping_id, app_id, tenant, employee, employee),
        )
        connection.execute(
            """INSERT INTO external_work_receipts
               (id, tenant_id, application_id, mapping_id, employee_id, operation_id, work_id,
                work_revision, payload_fingerprint, created_at, initial_status, initial_context)
               VALUES (?, ?, ?, ?, ?, 'inspection', 'fixture', 'r1', ?, CURRENT_TIMESTAMP, 'ready', '{}')""",
            (str(uuid.uuid4()), tenant, app_id, mapping_id, employee, "1" * 64),
        )
        connection.commit()
        previous_tables = _sqlite_table_names(connection)
        columns = {table: _table_columns(connection, table) for table in previous_tables}
        previous_records = _logical_fingerprint(connection, previous_tables, columns)
        previous_schema = [tuple(row) for row in connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name"
        ) if row["tbl_name"] in previous_tables]
    _run_alembic(url, target, "upgrade", "0029_phase66_passive")

    with sqlite3.connect(target) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0029_phase66_passive"
        assert _logical_fingerprint(connection, previous_tables, columns) == previous_records
        current_schema = [tuple(row) for row in connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name"
        ) if row["tbl_name"] in previous_tables]
        assert current_schema == previous_schema
        for table in ("passive_guidance_states", "passive_guidance_budgets"):
            assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0] == 178
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE actor_user_id_snapshot IS NOT NULL"
        ).fetchone()[0] == 9
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE tenant_id_snapshot IS NOT NULL"
        ).fetchone()[0] == 8
        assert connection.execute("SELECT COUNT(*) FROM rubric_versions").fetchone()[0] == 29
        assert connection.execute("SELECT COUNT(*) FROM rubric_criteria").fetchone()[0] == 131
        assert connection.execute(
            "SELECT COUNT(*) FROM archived_orphaned_rubric_versions"
        ).fetchone()[0] == 4
        assert connection.execute(
            "SELECT COUNT(*) FROM archived_orphaned_rubric_criteria"
        ).fetchone()[0] == 12
        assert connection.execute(
            "SELECT COUNT(*) FROM evaluation_events"
        ).fetchone()[0] == 3
        assert connection.execute(
            "SELECT COUNT(*) FROM task_definitions"
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM archived_orphaned_rubric_versions WHERE original_is_active=1"
        ).fetchone()[0] == 4
        assert connection.execute(
            "SELECT COUNT(*) FROM integrity_recovery_runs"
        ).fetchone()[0] == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM integrity_recovery_items"
        ).fetchone()[0] == 13
        trigger_rows = connection.execute(
            "SELECT name, tbl_name, sql FROM sqlite_master WHERE type='trigger' ORDER BY name"
        ).fetchall()
        assert len(trigger_rows) == 4
        for statement in (
            "UPDATE evaluation_events SET provider='changed' WHERE id=1",
            "DELETE FROM evaluation_events WHERE id=1",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="evaluation events are immutable"):
                connection.execute(statement)
                connection.commit()

    with sqlite3.connect(target) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute(
            """INSERT INTO passive_guidance_states (stream_key, application_id, tenant_id, expires_at, state)
               VALUES (?, ?, ?, 2147483647, '{"sequence":1}')""",
            ("a" * 64, app_id, tenant),
        )
        connection.execute(
            "INSERT INTO passive_guidance_budgets (application_id, tenant_id, window, claimed) VALUES (?, ?, 1, 1)",
            (app_id, tenant),
        )
        observation_id, inference_id = str(uuid.uuid4()), str(uuid.uuid4())
        connection.execute(
            """INSERT INTO organizational_observations
               (id, tenant_id, source_type, stable_source_id, source_version, source_locator, observed_value_json,
                extraction_method, origin, verification_state, currentness, source_fingerprint, created_at)
               VALUES (?, ?, 'membership', 'fixture', '1', 'memberships/fixture', '{}', 'structured_record',
                       'structured_record', 'confirmed', 'current', ?, CURRENT_TIMESTAMP)""",
            (observation_id, tenant, "b" * 64),
        )
        connection.execute(
            """INSERT INTO organizational_inferences
               (id, tenant_id, entity_type, canonical_entity_key, display_name, interpretation_json, origin,
                verification_state, currentness, operational_authority, applicability, source_fingerprint,
                inference_revision, created_at, updated_at)
               VALUES (?, ?, 'professional_role', 'fixture', 'Preserved role', '{}', 'structured_record',
                       'supported', 'current', 'contextual_understanding_only', 'tenant', ?, 1,
                       CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)""",
            (inference_id, tenant, "c" * 64),
        )
        connection.execute(
            """INSERT INTO organizational_inference_sources
               (inference_id, observation_id, role, rationale, created_at)
               VALUES (?, ?, 'supporting', '', CURRENT_TIMESTAMP)""",
            (inference_id, observation_id),
        )
        connection.commit()
        phase6_tables = _sqlite_table_names(connection)
        phase6_columns = {table: _table_columns(connection, table) for table in phase6_tables}
        phase6_records = _logical_fingerprint(connection, phase6_tables, phase6_columns)
        phase6_triggers = [tuple(row) for row in connection.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='trigger' ORDER BY name"
        )]
    _run_alembic(url, target, "upgrade", "0030_phase71_discovery")
    with sqlite3.connect(target) as connection:
        connection.execute(
            "INSERT INTO workflow_discovery_policies VALUES (?, 2, '{}', ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
            (tenant, employee),
        )
        connection.executemany(
            """INSERT INTO workflow_discovery_checkpoints VALUES
               (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)""",
            [
                (tenant, "submitted_work", "tenant", 1, "obsolete", '{"cursor":[41],"fence":[43]}'),
                (tenant, "submitted_work", "administrator", 2, "current", '{"stage":"complete","cursor":null}'),
                (tenant, "tasks", "tenant", 1, "retained", '{"stage":"complete","cursor":null}'),
            ],
        )
    _run_alembic(url, target, "upgrade", "head")
    with sqlite3.connect(target) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == CURRENT_RECOVERY_REVISION
        assert _logical_fingerprint(connection, phase6_tables, phase6_columns) == phase6_records
        assert connection.execute("SELECT version FROM workflow_discovery_policies").fetchone()[0] == 2
        assert [tuple(row) for row in connection.execute(
            "SELECT family, operation_id FROM workflow_discovery_checkpoints ORDER BY family"
        )] == [("submitted_work", "current"), ("tasks", "retained")]
        assert connection.execute("SELECT COUNT(*) FROM workflow_clarifications").fetchone()[0] == 0
        assert [tuple(row) for row in connection.execute(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type='trigger' AND name NOT IN ('feedback_events_no_update', 'host_feedback_events_no_update') "
            "ORDER BY name"
        )] == phase6_triggers
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND name='feedback_events_no_update'"
        ).fetchone()
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []

    assert _run_alembic(url, target, "check")
    assert hashlib.sha256(BACKUP_PATH.read_bytes()).hexdigest() == before_backup_hash
    assert backup_hash == EXPECTED_BACKUP_SHA256


@pytest.mark.parametrize(
    "failure_point",
    [
        "after_audit_snapshots",
        "after_rubric_archive_insert",
        "before_commit",
        "keyboard_interrupt_before_commit",
    ],
)
def test_failed_recovery_rolls_back_every_phase_and_keeps_rollback_copy(
    tmp_path,
    failure_point,
):
    root, target, url, _backup_hash = _migrated_backup_copy(tmp_path)
    dry_run = _inspect(root, target, url)

    expected_error = (
        KeyboardInterrupt
        if failure_point == "keyboard_interrupt_before_commit"
        else IntegrityRecoveryError
    )
    with pytest.raises(expected_error):
        _apply(
            root,
            target,
            url,
            dry_run["source_fingerprint"],
            failure_point=failure_point,
        )

    rollback_copies = list(root.glob("kalai-disposable-rollback-*.db"))
    assert len(rollback_copies) == 1
    with sqlite3.connect(rollback_copies[0]) as rollback_connection:
        assert rollback_connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert len(rollback_connection.execute("PRAGMA foreign_key_check").fetchall()) == 21

    with sqlite3.connect(target) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        assert len(connection.execute("PRAGMA foreign_key_check").fetchall()) == 21
        assert connection.execute("SELECT COUNT(*) FROM integrity_recovery_runs").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM integrity_recovery_items").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM rubric_versions").fetchone()[0] == 33
        assert connection.execute("SELECT COUNT(*) FROM rubric_criteria").fetchone()[0] == 143
        assert connection.execute(
            "SELECT COUNT(*) FROM archived_orphaned_rubric_versions"
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM archived_orphaned_rubric_criteria"
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_logs "
            "WHERE tenant_id_snapshot IS NOT NULL OR actor_user_id_snapshot IS NOT NULL"
        ).fetchone()[0] == 0


def test_additional_violation_and_changed_source_fingerprint_fail_closed(tmp_path):
    root, target, url, _backup_hash = _migrated_backup_copy(tmp_path)
    dry_run = _inspect(root, target, url)
    with pytest.raises(IntegrityRecoveryError, match="Explicit recovery authorization"):
        _apply(root, target, url, dry_run["source_fingerprint"], authorized=False)
    assert _inspect(root, target, url)["status"] == "ready"

    with sqlite3.connect(target) as connection:
        connection.execute("UPDATE tenants SET name=name || ' changed' WHERE id=1")
    with pytest.raises(IntegrityRecoveryError, match="fingerprint"):
        _apply(root, target, url, dry_run["source_fingerprint"])

    root, target, url, _backup_hash = _migrated_backup_copy(tmp_path)
    with sqlite3.connect(target) as connection:
        connection.execute("PRAGMA foreign_keys=OFF")
        connection.execute(
            "UPDATE audit_logs SET actor_user_id=999999 "
            "WHERE id=(SELECT MIN(id) FROM audit_logs WHERE actor_user_id IN (SELECT id FROM users))"
        )
    with pytest.raises(IntegrityRecoveryError, match="fingerprint"):
        _inspect(root, target, url)


def test_missing_backup_and_protected_database_paths_are_rejected(tmp_path):
    root, target, url, _backup_hash = _migrated_backup_copy(tmp_path)
    with pytest.raises(IntegrityRecoveryError, match="must both exist"):
        inspect_recovery(
            database_url=url,
            declared_path=target,
            disposable_root=root,
            backup_path=root / "missing.db",
            manifest_path=MANIFEST_PATH,
            expected_backup_sha256=EXPECTED_BACKUP_SHA256,
            protected_paths=_protected_paths(),
            engine_factory=_engine_factory,
        )

    with pytest.raises(IntegrityRecoveryError):
        validate_database_target(
            database_url=_database_url(DEVELOPMENT_PATH),
            declared_path=DEVELOPMENT_PATH,
            disposable_root=root,
            protected_paths=_protected_paths(),
        )


def test_foreign_keys_are_enforced_on_application_sqlite_engines(tmp_path):
    import sqlalchemy
    from app.database import create_database_engine

    root = _new_disposable_root(tmp_path)
    target = root / f"kalai-disposable-fk-{uuid.uuid4().hex}.db"
    engine = create_database_engine(_database_url(target))
    try:
        with engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
            connection.commit()
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE parent (id INTEGER PRIMARY KEY)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER NOT NULL "
                "REFERENCES parent(id))"
            )
        with engine.connect() as connection:
            with pytest.raises(sqlalchemy.exc.IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO child (id, parent_id) VALUES (1, 999)"
                )
            connection.rollback()
        with engine.begin() as connection:
            connection.exec_driver_sql("INSERT INTO parent (id) VALUES (1)")
            connection.exec_driver_sql(
                "INSERT INTO child (id, parent_id) VALUES (1, 1)"
            )
        with engine.connect() as connection:
            with pytest.raises(sqlalchemy.exc.IntegrityError):
                connection.exec_driver_sql("DELETE FROM parent WHERE id=1")
            connection.rollback()
    finally:
        engine.dispose()


def test_fresh_migration_reaches_head_and_has_no_alembic_drift(tmp_path):
    root = _new_disposable_root(tmp_path)
    target = root / f"kalai-disposable-fresh-{uuid.uuid4().hex}.db"
    target.touch(exist_ok=False)
    url = _database_url(target)
    _run_alembic(url, target, "upgrade", "head")
    assert _run_alembic(url, target, "check")
    with sqlite3.connect(target) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == CURRENT_RECOVERY_REVISION
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        triggers = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
            ).fetchall()
        }
        assert "feedback_events_no_update" in triggers
        assert "host_feedback_events_no_update" in triggers


def test_empty_recovery_schema_can_be_downgraded_without_losing_data(tmp_path):
    root = _new_disposable_root(tmp_path)
    target = root / f"kalai-disposable-empty-downgrade-{uuid.uuid4().hex}.db"
    target.touch(exist_ok=False)
    url = _database_url(target)
    _run_alembic(url, target, "upgrade", "head")
    _run_alembic(url, target, "downgrade", "0023_phase5a3_organizational_relationships")
    with sqlite3.connect(target) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == (
            "0023_phase5a3_organizational_relationships"
        )
        table_names = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert "integrity_recovery_runs" not in table_names
        assert "archived_orphaned_rubric_versions" not in table_names
        audit_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(audit_logs)")
        }
        assert "actor_user_id_snapshot" not in audit_columns
        assert "tenant_id_snapshot" not in audit_columns
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_recovery_upgrade_downgrade_refuses_to_drop_preserved_history(tmp_path):
    root, target, url, _backup_hash = _migrated_backup_copy(tmp_path)
    dry_run = _inspect(root, target, url)
    result = _apply(root, target, url, dry_run["source_fingerprint"])
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": url,
            "PYTHON_DOTENV_DISABLED": "1",
            "ENVIRONMENT": "test",
            "GROQ_API_KEY": "",
            "KALAI_ALLOW_DISPOSABLE_MIGRATION": "1",
            "KALAI_DISPOSABLE_DATABASE_PATH": str(target.resolve()),
        }
    )
    downgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0023_phase5a3_organizational_relationships"],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert downgrade.returncode != 0
    assert "Cannot downgrade recovery preservation schema after a recovery run" in downgrade.stderr
    with sqlite3.connect(target) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == CURRENT_RECOVERY_REVISION
        assert connection.execute(
            "SELECT COUNT(*) FROM archived_orphaned_rubric_versions"
        ).fetchone()[0] == 4
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert result["status"] == "recovered"


def test_recovery_archives_are_not_api_visible_and_unresolved_audit_rows_stay_private(tmp_path):
    root, target, url, _backup_hash = _migrated_backup_copy(tmp_path)
    dry_run = _inspect(root, target, url)
    _apply(root, target, url, dry_run["source_fingerprint"])

    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from app.database import Base, engine as application_test_engine
    from app.deps import get_db
    from app.main import app
    from app.models import (
        AuditLog,
        ArchivedOrphanedRubricVersion,
        Membership,
        RoleName,
        RubricVersion,
        Tenant,
        User,
    )
    from app.security import create_access_token, hash_password

    Base.metadata.create_all(bind=application_test_engine)
    target_engine = _engine_factory(url)
    target_sessions = sessionmaker(bind=target_engine, expire_on_commit=False)

    def override_get_db():
        with target_sessions() as session:
            yield session

    original_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = override_get_db
    try:
        with target_sessions() as session:
            tenant_a = Tenant(name="Recovery API Tenant A", slug=f"recovery-a-{uuid.uuid4().hex}")
            tenant_b = Tenant(name="Recovery API Tenant B", slug=f"recovery-b-{uuid.uuid4().hex}")
            session.add_all([tenant_a, tenant_b])
            session.flush()

            users = {}
            login_emails = {}
            for name, tenant, role in (
                ("admin-a", tenant_a, RoleName.ADMIN.value),
                ("mekanic-a", tenant_a, RoleName.MEKANIC.value),
                ("employee-a", tenant_a, RoleName.USER.value),
            ):
                user = User(
                    email=f"{name}-{uuid.uuid4().hex}@example.com",
                    username=f"{name}-{uuid.uuid4().hex}",
                    password_hash=hash_password("RecoveryTestPass123!"),
                    tenant_id=tenant.id,
                )
                session.add(user)
                session.flush()
                session.add(
                    Membership(
                        user_id=user.id,
                        tenant_id=tenant.id,
                        role=role,
                        subroles=["unassigned"],
                    )
                )
                users[name] = user
                login_emails[name] = user.email
            user_b = User(
                email=f"admin-b-{uuid.uuid4().hex}@example.com",
                username=f"admin-b-{uuid.uuid4().hex}",
                password_hash=hash_password("RecoveryTestPass123!"),
                tenant_id=tenant_b.id,
            )
            session.add(user_b)
            session.flush()
            login_emails["admin-b"] = user_b.email
            session.add(
                Membership(
                    user_id=user_b.id,
                    tenant_id=tenant_b.id,
                    role=RoleName.ADMIN.value,
                    subroles=["unassigned"],
                )
            )
            audit_a = AuditLog(
                tenant_id=tenant_a.id,
                actor_user_id=users["admin-a"].id,
                actor_role=RoleName.ADMIN.value,
                action="recovery_api_fixture",
                resource_type="fixture",
                resource_id="tenant-a",
            )
            audit_b = AuditLog(
                tenant_id=tenant_b.id,
                actor_user_id=user_b.id,
                actor_role=RoleName.ADMIN.value,
                action="recovery_api_fixture",
                resource_type="fixture",
                resource_id="tenant-b",
            )
            session.add_all([audit_a, audit_b])
            session.commit()
            tenant_a_id = tenant_a.id
            tenant_b_id = tenant_b.id
            audit_a_id = audit_a.id
            audit_b_id = audit_b.id
            orphaned_audit_ids = {
                row[0]
                for row in session.connection().exec_driver_sql(
                    "SELECT id FROM audit_logs "
                    "WHERE tenant_id_snapshot IS NOT NULL OR actor_user_id_snapshot IS NOT NULL"
                )
            }
            archived_rubric_ids = {
                row[0]
                for row in session.query(ArchivedOrphanedRubricVersion.id).all()
            }
            actor_snapshot = session.query(AuditLog.actor_user_id_snapshot).filter(
                AuditLog.actor_user_id_snapshot.isnot(None)
            ).first()[0]

        with TestClient(app) as client:
            def login(email):
                response = client.post(
                    "/api/auth/login",
                    json={"email": email, "password": "RecoveryTestPass123!"},
                )
                assert response.status_code == 200
                return {"Authorization": f"Bearer {response.json()['access_token']}"}

            admin_headers = login(login_emails["admin-a"])
            employee_headers = login(login_emails["employee-a"])
            meka_headers = login(login_emails["mekanic-a"])

            admin_a_logs = client.get(
                "/api/audit-logs",
                headers={**admin_headers, "X-Tenant-ID": str(tenant_a_id)},
            )
            assert admin_a_logs.status_code == 200
            assert audit_a_id in {row["id"] for row in admin_a_logs.json()}
            assert audit_b_id not in {row["id"] for row in admin_a_logs.json()}
            assert orphaned_audit_ids.isdisjoint(
                {row["id"] for row in admin_a_logs.json()}
            )
            assert all(row["tenant_id"] == tenant_a_id for row in admin_a_logs.json())
            assert all("tenant_id_snapshot" not in row for row in admin_a_logs.json())

            admin_cross_tenant = client.get(
                "/api/audit-logs",
                headers={**admin_headers, "X-Tenant-ID": str(tenant_b_id)},
            )
            assert admin_cross_tenant.status_code == 403

            meka_tenant_b = client.get(
                "/api/audit-logs",
                headers={**meka_headers, "X-Tenant-ID": str(tenant_b_id)},
            )
            assert meka_tenant_b.status_code == 200
            assert audit_b_id in {row["id"] for row in meka_tenant_b.json()}
            assert orphaned_audit_ids.isdisjoint(
                {row["id"] for row in meka_tenant_b.json()}
            )

            employee_audit = client.get(
                "/api/audit-logs",
                headers={**employee_headers, "X-Tenant-ID": str(tenant_a_id)},
            )
            assert employee_audit.status_code == 403
            for role_headers in (employee_headers, admin_headers, meka_headers):
                assert client.get(
                    "/api/integrity-recovery/archive",
                    headers=role_headers,
                ).status_code == 404

            rubric_response = client.get(
                "/api/rubric?work_type=text&subrole=all",
                headers={**employee_headers, "X-Tenant-ID": str(tenant_a_id)},
            )
            assert rubric_response.status_code == 200
            assert rubric_response.json()["tenant_id"] == tenant_a_id
            with target_sessions() as session:
                live_rubric = session.query(RubricVersion).filter_by(
                    id=rubric_response.json()["id"],
                    tenant_id=tenant_a_id,
                    is_active=True,
                ).first()
                assert live_rubric is not None
                assert session.query(ArchivedOrphanedRubricVersion).count() == 4
                assert {
                    item.id for item in session.query(ArchivedOrphanedRubricVersion).all()
                } == archived_rubric_ids

            untrusted_snapshot_token = create_access_token(
                str(actor_snapshot),
                jti=f"snapshot-not-credential-{uuid.uuid4().hex}",
            )
            snapshot_auth = client.get(
                "/api/audit-logs",
                headers={
                    "Authorization": f"Bearer {untrusted_snapshot_token}",
                    "X-Tenant-ID": str(tenant_a_id),
                },
            )
            assert snapshot_auth.status_code == 401
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original_overrides)
        target_engine.dispose()
