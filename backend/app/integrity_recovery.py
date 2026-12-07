from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.engine import make_url


CURRENT_RECOVERY_REVISION = "0033_phase8_host_feedback"
SUPPORTED_RECOVERY_REVISIONS = {
    "0024_integrity_recovery_preservation",
    "0025_phase5a5_department_authorization",
    "0026_phase5a6_department_handoffs",
    "0027_phase62_integrations",
    "0028_phase63_ingestion",
    "0029_phase66_passive",
    "0030_phase71_discovery",
    "0031_phase7_clarification",
    "0032_phase8_learning",
    CURRENT_RECOVERY_REVISION,
}
RECOVERY_TABLES = {
    "integrity_recovery_runs",
    "integrity_recovery_items",
    "archived_orphaned_rubric_versions",
    "archived_orphaned_rubric_criteria",
}
EXPECTED_NEW_TABLES = RECOVERY_TABLES | {
    "organizational_relationships",
    "departments",
    "department_memberships",
    "department_resource_grants",
    "department_handoffs",
    "handoff_notifications",
    "external_applications",
    "external_application_credentials",
    "external_identity_mappings",
    "external_work_operations",
    "external_work_receipts",
    "passive_guidance_states",
    "passive_guidance_budgets",
    "workflow_discovery_policies",
    "workflow_discovery_checkpoints",
    "workflow_clarifications",
    "learning_policies",
    "feedback_events",
    "feedback_validations",
    "learning_candidates",
    "learning_candidate_sources",
    "learning_shadow_runs",
    "learning_shadow_sources",
    "learning_versions",
    "host_feedback_events",
}
SNAPSHOT_COLUMNS = {"tenant_id_snapshot", "actor_user_id_snapshot"}
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class IntegrityRecoveryError(RuntimeError):
    pass


def _quote(name: str) -> str:
    if not _IDENTIFIER.fullmatch(name):
        raise IntegrityRecoveryError(f"Unexpected SQLite identifier: {name!r}")
    return f'"{name}"'


def _has_link_component(path: Path) -> bool:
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


def _same_file(first: Path, second: Path) -> bool:
    try:
        return os.path.samefile(first, second)
    except OSError:
        return first.resolve() == second.resolve()


def validate_database_target(
    *,
    database_url: str,
    declared_path: str | Path,
    disposable_root: str | Path,
    protected_paths: list[str | Path],
) -> Path:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or not url.database or url.query:
        raise IntegrityRecoveryError("Recovery requires a file-backed SQLite URL without URL options.")

    url_path = Path(url.database)
    declared = Path(declared_path)
    root = Path(disposable_root)
    if not url_path.is_absolute() or not declared.is_absolute() or not root.is_absolute():
        raise IntegrityRecoveryError("Database URL, declared path, and disposable root must be absolute.")
    if _has_link_component(url_path) or _has_link_component(declared) or _has_link_component(root):
        raise IntegrityRecoveryError("Symlinked or junction database paths are not allowed.")

    target = url_path.resolve(strict=True)
    declared_resolved = declared.resolve(strict=True)
    root_resolved = root.resolve(strict=True)
    if not target.is_file() or target != declared_resolved:
        raise IntegrityRecoveryError("Resolved SQLAlchemy URL does not match the existing declared database file.")

    temp_root = Path(tempfile.gettempdir()).resolve()
    try:
        root_resolved.relative_to(temp_root)
        target.relative_to(root_resolved)
    except ValueError as exc:
        raise IntegrityRecoveryError(
            "The database must be inside the explicitly designated disposable directory under system temp."
        ) from exc
    if not root_resolved.name.lower().startswith("kalai-recovery-disposable-"):
        raise IntegrityRecoveryError("Disposable directory must use the kalai-recovery-disposable- prefix.")
    if not target.name.lower().startswith("kalai-disposable-"):
        raise IntegrityRecoveryError("Disposable database filename must use the kalai-disposable- prefix.")

    for protected in protected_paths:
        protected_path = Path(protected)
        if protected_path.exists() and _same_file(target, protected_path):
            raise IntegrityRecoveryError("The target aliases a protected development or backup database.")
    return target


def verify_engine_database_path(engine, target: Path, *, require_foreign_keys: bool) -> None:
    with engine.connect() as connection:
        database_rows = connection.exec_driver_sql("PRAGMA database_list").fetchall()
        main_database = next((row[2] for row in database_rows if row[1] == "main"), None)
        if not main_database or Path(main_database).resolve() != target.resolve():
            raise IntegrityRecoveryError("SQLite database_list does not match the verified target path.")
        if require_foreign_keys:
            enabled = connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one()
            connection.commit()
            if enabled != 1:
                raise IntegrityRecoveryError("SQLite foreign-key enforcement is required for recovery.")
        else:
            connection.commit()


def _readonly_connection(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    actual = connection.execute("PRAGMA database_list").fetchone()["file"]
    if not actual or Path(actual).resolve() != path.resolve():
        connection.close()
        raise IntegrityRecoveryError("Read-only SQLite connection opened an unexpected database path.")
    return connection


def _sqlite_table_names(connection: sqlite3.Connection) -> set[str]:
    return {
        row["name"]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def _table_columns(connection: sqlite3.Connection, table: str) -> list[str]:
    return [
        row["name"]
        for row in connection.execute(f"PRAGMA table_info({_quote(table)})")
    ]


def _primary_key_columns(connection: sqlite3.Connection, table: str) -> list[str]:
    rows = list(connection.execute(f"PRAGMA table_info({_quote(table)})"))
    return [row["name"] for row in sorted(rows, key=lambda row: row["pk"]) if row["pk"]]


def _normalize_value(value: Any) -> Any:
    if isinstance(value, bytes):
        return {"blob_hex": value.hex()}
    return value


def _canonical_row(row: dict[str, Any], columns: list[str]) -> list[Any]:
    return [_normalize_value(row[column]) for column in columns]


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _table_data(
    connection: sqlite3.Connection,
    table: str,
    columns: list[str],
) -> list[dict[str, Any]]:
    selected = ", ".join(_quote(column) for column in columns)
    order_columns = _primary_key_columns(connection, table) or columns
    order_by = ", ".join(_quote(column) for column in order_columns)
    return [
        dict(row)
        for row in connection.execute(
            f"SELECT {selected} FROM {_quote(table)} ORDER BY {order_by}"
        )
    ]


def _logical_fingerprint(
    connection: sqlite3.Connection,
    table_names: set[str],
    columns_by_table: dict[str, list[str]],
) -> str:
    values = []
    for table in sorted(table_names - {"alembic_version"}):
        columns = columns_by_table[table]
        rows = _table_data(connection, table, columns)
        canonical_rows = [_canonical_row(row, columns) for row in rows]
        canonical_rows.sort(
            key=lambda row: json.dumps(row, sort_keys=True, separators=(",", ":"), default=str)
        )
        values.append({"table": table, "columns": columns, "rows": canonical_rows})
    return _canonical_hash(values)


def _whole_database_fingerprint(connection: sqlite3.Connection) -> str:
    tables = _sqlite_table_names(connection)
    schema = [
        tuple(row)
        for row in connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
        )
    ]
    table_data = {
        table: _table_data(connection, table, _table_columns(connection, table))
        for table in sorted(tables)
    }
    sequence_rows = []
    if connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'"
    ).fetchone():
        sequence_rows = [
            tuple(row)
            for row in connection.execute(
                "SELECT name, seq FROM sqlite_sequence ORDER BY name"
            )
        ]
    return _canonical_hash(
        {
            "schema": schema,
            "table_data": table_data,
            "sqlite_sequence": sequence_rows,
        }
    )


def _source_table_columns(connection: sqlite3.Connection) -> dict[str, list[str]]:
    return {
        table: _table_columns(connection, table)
        for table in sorted(_sqlite_table_names(connection) - {"alembic_version"})
    }


def _target_original_rows(
    connection: sqlite3.Connection,
    table: str,
    source_columns: list[str],
) -> list[dict[str, Any]]:
    if table == "audit_logs":
        rows = _table_data(connection, table, source_columns + sorted(SNAPSHOT_COLUMNS))
        normalized = []
        for row in rows:
            if row["actor_user_id"] is None and row["actor_user_id_snapshot"] is not None:
                row["actor_user_id"] = row["actor_user_id_snapshot"]
            if row["tenant_id"] is None and row["tenant_id_snapshot"] is not None:
                row["tenant_id"] = row["tenant_id_snapshot"]
            normalized.append({column: row[column] for column in source_columns})
        return normalized

    if table == "rubric_versions":
        live_rows = _table_data(connection, table, source_columns)
        archived_rows = []
        for row in _table_data(
            connection,
            "archived_orphaned_rubric_versions",
            [
                "id",
                "original_tenant_id",
                "version",
                "work_type",
                "subrole",
                "evaluation_type",
                "passing_threshold",
                "mandatory_gates",
                "original_is_active",
                "original_created_by_user_id",
                "created_at",
            ],
        ):
            archived_rows.append(
                {
                    "id": row["id"],
                    "tenant_id": row["original_tenant_id"],
                    "version": row["version"],
                    "work_type": row["work_type"],
                    "subrole": row["subrole"],
                    "evaluation_type": row["evaluation_type"],
                    "passing_threshold": row["passing_threshold"],
                    "mandatory_gates": row["mandatory_gates"],
                    "is_active": row["original_is_active"],
                    "created_by_user_id": row["original_created_by_user_id"],
                    "created_at": row["created_at"],
                }
            )
        return live_rows + archived_rows

    if table == "rubric_criteria":
        return _table_data(connection, table, source_columns) + _table_data(
            connection,
            "archived_orphaned_rubric_criteria",
            source_columns,
        )
    return _table_data(connection, table, source_columns)


def _fingerprint_rows_by_table(
    table_rows: dict[str, list[dict[str, Any]]],
    columns_by_table: dict[str, list[str]],
) -> str:
    values = []
    for table in sorted(columns_by_table):
        columns = columns_by_table[table]
        canonical_rows = [
            _canonical_row(row, columns)
            for row in table_rows[table]
        ]
        canonical_rows.sort(
            key=lambda row: json.dumps(row, sort_keys=True, separators=(",", ":"), default=str)
        )
        values.append({"table": table, "columns": columns, "rows": canonical_rows})
    return _canonical_hash(values)


def _integrity_check(connection: sqlite3.Connection) -> list[str]:
    return [row[0] for row in connection.execute("PRAGMA integrity_check")]


def _foreign_key_violations(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    violations = []
    for table, rowid, parent_table, foreign_key_id in connection.execute(
        "PRAGMA foreign_key_check"
    ):
        if table not in _sqlite_table_names(connection):
            raise IntegrityRecoveryError(f"Foreign-key check returned unknown table {table!r}.")
        fk_rows = [
            row
            for row in connection.execute(f"PRAGMA foreign_key_list({_quote(table)})")
            if row["id"] == foreign_key_id
        ]
        if not fk_rows:
            raise IntegrityRecoveryError("Foreign-key check could not be resolved against foreign_key_list.")
        fk_rows.sort(key=lambda row: row["seq"])
        if len(fk_rows) != 1:
            violations.append(
                {
                    "child_table": table,
                    "rowid": rowid,
                    "foreign_key_id": foreign_key_id,
                    "parent_table": parent_table,
                    "classification": "unresolved_composite_foreign_key",
                }
            )
            continue
        fk = fk_rows[0]
        child_column = fk["from"]
        parent_column = fk["to"]
        record_rows = list(
            connection.execute(
                f"SELECT * FROM {_quote(table)} WHERE rowid=?",
                (rowid,),
            )
        )
        if len(record_rows) != 1:
            raise IntegrityRecoveryError("Could not resolve foreign-key violation to exactly one child row.")
        record = dict(record_rows[0])
        primary_keys = _primary_key_columns(connection, table)
        child_id = {column: record[column] for column in primary_keys}
        if parent_column is None:
            parent_column = _primary_key_columns(connection, parent_table)
            if len(parent_column) != 1:
                raise IntegrityRecoveryError("Referenced parent column could not be resolved.")
            parent_column = parent_column[0]
        missing_parent_id = record[child_column]
        parent_exists = connection.execute(
            f"SELECT 1 FROM {_quote(parent_table)} WHERE {_quote(parent_column)}=?",
            (missing_parent_id,),
        ).fetchone()
        if parent_exists:
            classification = "unresolved_parent_lookup_conflict"
        elif (
            table == "audit_logs"
            and child_column == "actor_user_id"
            and parent_table == "users"
            and parent_column == "id"
        ):
            classification = "historical_audit_actor_snapshot"
        elif (
            table == "audit_logs"
            and child_column == "tenant_id"
            and parent_table == "tenants"
            and parent_column == "id"
        ):
            classification = "historical_audit_tenant_snapshot"
        elif (
            table == "rubric_versions"
            and child_column == "tenant_id"
            and parent_table == "tenants"
            and parent_column == "id"
        ):
            classification = "orphaned_rubric_archive"
        else:
            classification = "unresolved_foreign_key"
        violations.append(
            {
                "child_table": table,
                "child_row_id": child_id,
                "rowid": rowid,
                "foreign_key_id": foreign_key_id,
                "child_column": child_column,
                "parent_table": parent_table,
                "parent_column": parent_column,
                "missing_parent_id": missing_parent_id,
                "classification": classification,
                "record": record,
            }
        )
    return violations


def _incoming_references(
    connection: sqlite3.Connection,
    parent_table: str,
    parent_id: int,
    *,
    allow_rubric_criteria: bool = False,
) -> list[dict[str, Any]]:
    results = []
    for child_table in _sqlite_table_names(connection):
        for fk_id in {
            row["id"]
            for row in connection.execute(f"PRAGMA foreign_key_list({_quote(child_table)})")
            if row["table"] == parent_table
        }:
            fk_rows = [
                row
                for row in connection.execute(f"PRAGMA foreign_key_list({_quote(child_table)})")
                if row["id"] == fk_id
            ]
            fk_rows.sort(key=lambda row: row["seq"])
            if (
                allow_rubric_criteria
                and parent_table == "rubric_versions"
                and child_table == "rubric_criteria"
            ):
                continue
            if len(fk_rows) != 1:
                results.append(
                    {
                        "child_table": child_table,
                        "reason": "unresolved_composite_incoming_reference",
                    }
                )
                continue
            fk = fk_rows[0]
            child_column = fk["from"]
            matches = [
                dict(row)
                for row in connection.execute(
                    f"SELECT * FROM {_quote(child_table)} WHERE {_quote(child_column)}=?",
                    (parent_id,),
                )
            ]
            if matches:
                results.append(
                    {
                        "child_table": child_table,
                        "child_column": child_column,
                        "rows": matches,
                    }
                )
    return results


def _validate_baseline_match(
    backup: sqlite3.Connection,
    target: sqlite3.Connection,
) -> tuple[dict[str, list[str]], str]:
    backup_tables = _sqlite_table_names(backup)
    target_tables = _sqlite_table_names(target)
    missing_tables = backup_tables - target_tables
    unexpected_tables = target_tables - backup_tables - EXPECTED_NEW_TABLES - {"alembic_version"}
    if missing_tables or unexpected_tables:
        raise IntegrityRecoveryError(
            f"Target schema differs from the verified backup; missing={sorted(missing_tables)}, "
            f"unexpected={sorted(unexpected_tables)}."
        )

    columns_by_table = _source_table_columns(backup)
    original_rows = {}
    for table, source_columns in columns_by_table.items():
        target_columns = _table_columns(target, table)
        extra_columns = set(target_columns) - set(source_columns)
        if table == "audit_logs":
            expected_extra = SNAPSHOT_COLUMNS
        elif table == "reference_documents" and {
            "department_id",
            "permission_revision",
        }.issubset(target_columns):
            expected_extra = {"department_id", "permission_revision"}
        else:
            expected_extra = set()
        if not set(source_columns).issubset(target_columns) or extra_columns != expected_extra:
            raise IntegrityRecoveryError(
                f"Unexpected schema change in {table}: extra columns={sorted(extra_columns)}."
            )
        if table in {"rubric_versions", "rubric_criteria"}:
            original_rows[table] = _target_original_rows(target, table, source_columns)
        elif table == "audit_logs":
            original_rows[table] = _target_original_rows(target, table, source_columns)
        else:
            original_rows[table] = _table_data(target, table, source_columns)

    for table in EXPECTED_NEW_TABLES - {"integrity_recovery_runs", "integrity_recovery_items"}:
        if table in target_tables and table == "organizational_relationships":
            if target.execute("SELECT COUNT(*) FROM organizational_relationships").fetchone()[0]:
                raise IntegrityRecoveryError("Unexpected organizational relationship rows in the recovery target.")

    backup_fingerprint = _logical_fingerprint(backup, backup_tables, columns_by_table)
    target_fingerprint = _fingerprint_rows_by_table(original_rows, columns_by_table)
    if backup_fingerprint != target_fingerprint:
        raise IntegrityRecoveryError("Target source fingerprint differs from the verified backup.")

    if "audit_logs" in columns_by_table:
        snapshot_values = target.execute(
            "SELECT COUNT(*) FROM audit_logs "
            "WHERE tenant_id_snapshot IS NOT NULL OR actor_user_id_snapshot IS NOT NULL"
        ).fetchone()[0]
        if snapshot_values and not target.execute(
            "SELECT 1 FROM integrity_recovery_runs LIMIT 1"
        ).fetchone():
            raise IntegrityRecoveryError("Unproven audit snapshots already exist in the target.")
    return columns_by_table, backup_fingerprint


def _validate_backup(
    backup_path: Path,
    manifest_path: Path,
    expected_backup_sha256: str,
) -> tuple[sqlite3.Connection, dict[str, Any], str]:
    if not backup_path.is_file() or not manifest_path.is_file():
        raise IntegrityRecoveryError("Verified safety backup and manifest must both exist.")
    actual_backup_sha256 = hashlib.sha256(backup_path.read_bytes()).hexdigest()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    manifest_backup = Path(manifest["backup_database"]).resolve(strict=True)
    if manifest_backup != backup_path.resolve(strict=True):
        raise IntegrityRecoveryError("Backup path does not match the supplied verification manifest.")
    if (
        actual_backup_sha256 != expected_backup_sha256
        or actual_backup_sha256 != manifest["backup_sha256"]
    ):
        raise IntegrityRecoveryError("Safety backup fingerprint does not match the verified manifest.")

    connection = _readonly_connection(backup_path.resolve(strict=True))
    integrity = _integrity_check(connection)
    violations = _foreign_key_violations(connection)
    if integrity != ["ok"]:
        connection.close()
        raise IntegrityRecoveryError(f"Safety backup integrity check failed: {integrity!r}")
    expected_violation_count = manifest["backup_foreign_key_violation_count"]
    if len(violations) != expected_violation_count:
        connection.close()
        raise IntegrityRecoveryError("Safety backup foreign-key count differs from the manifest.")
    revision = connection.execute("SELECT version_num FROM alembic_version").fetchall()
    if len(revision) != 1 or revision[0][0] != manifest["alembic_revision"]:
        connection.close()
        raise IntegrityRecoveryError("Safety backup Alembic revision differs from the manifest.")
    return connection, manifest, actual_backup_sha256


def inspect_recovery(
    *,
    database_url: str,
    declared_path: str | Path,
    disposable_root: str | Path,
    backup_path: str | Path,
    manifest_path: str | Path,
    expected_backup_sha256: str,
    protected_paths: list[str | Path],
    engine_factory,
) -> dict[str, Any]:
    target_path = validate_database_target(
        database_url=database_url,
        declared_path=declared_path,
        disposable_root=disposable_root,
        protected_paths=protected_paths,
    )
    engine = engine_factory(database_url)
    try:
        verify_engine_database_path(engine, target_path, require_foreign_keys=True)
    finally:
        engine.dispose()

    backup_connection, manifest, backup_sha256 = _validate_backup(
        Path(backup_path).resolve(),
        Path(manifest_path).resolve(),
        expected_backup_sha256,
    )
    target_connection = _readonly_connection(target_path)
    try:
        revision_rows = target_connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchall()
        if len(revision_rows) != 1 or revision_rows[0][0] not in SUPPORTED_RECOVERY_REVISIONS:
            raise IntegrityRecoveryError(
                f"Target must be at a supported recovery revision; got {revision_rows!r}."
            )
        target_revision = revision_rows[0][0]
        if _integrity_check(target_connection) != ["ok"]:
            raise IntegrityRecoveryError("Target failed PRAGMA integrity_check.")
        columns_by_table, source_fingerprint = _validate_baseline_match(
            backup_connection,
            target_connection,
        )
        violations = _foreign_key_violations(target_connection)
        runs = list(
            target_connection.execute(
                "SELECT id, verified_backup_sha256, source_fingerprint "
                "FROM integrity_recovery_runs ORDER BY started_at, id"
            )
        )
        if runs:
            if (
                len(runs) != 1
                or runs[0]["verified_backup_sha256"] != backup_sha256
                or runs[0]["source_fingerprint"] != source_fingerprint
                or violations
            ):
                raise IntegrityRecoveryError("Existing recovery provenance is inconsistent with this baseline.")
            return {
                "status": "already_recovered",
                "can_apply": False,
                "target_path": str(target_path),
                "target_revision": target_revision,
                "verified_backup_sha256": backup_sha256,
                "source_fingerprint": source_fingerprint,
                "foreign_key_violation_count": 0,
                "integrity_check": "ok",
                "recovery_run_id": runs[0]["id"],
                "planned_changes": [],
                "unresolved": [],
            }

        if len(violations) != manifest["backup_foreign_key_violation_count"]:
            raise IntegrityRecoveryError(
                "Target violation count differs from the verified backup; refusing unexpected or missing violations."
            )

        audit_changes: dict[int, dict[str, int]] = {}
        rubric_ids: set[int] = set()
        unresolved = []
        for violation in violations:
            category = violation["classification"]
            if category in {
                "historical_audit_actor_snapshot",
                "historical_audit_tenant_snapshot",
            }:
                row_id = violation["child_row_id"].get("id")
                if row_id is None:
                    unresolved.append({key: value for key, value in violation.items() if key != "record"})
                    continue
                snapshot_column = (
                    "actor_user_id_snapshot"
                    if category == "historical_audit_actor_snapshot"
                    else "tenant_id_snapshot"
                )
                if violation["record"].get(snapshot_column) is not None:
                    unresolved.append(
                        {
                            "child_table": "audit_logs",
                            "child_row_id": row_id,
                            "reason": "snapshot_column_already_contains_unverified_value",
                        }
                    )
                    continue
                audit_changes.setdefault(row_id, {})[
                    violation["child_column"]
                ] = violation["missing_parent_id"]
            elif category == "orphaned_rubric_archive":
                row_id = violation["child_row_id"].get("id")
                if row_id is None:
                    unresolved.append({key: value for key, value in violation.items() if key != "record"})
                    continue
                rubric_ids.add(row_id)
            else:
                unresolved.append({key: value for key, value in violation.items() if key != "record"})

        rubric_dependencies = []
        for rubric_id in sorted(rubric_ids):
            rubric_dependencies.extend(
                {"rubric_id": rubric_id, **dependency}
                for dependency in _incoming_references(
                    target_connection,
                    "rubric_versions",
                    rubric_id,
                    allow_rubric_criteria=True,
                )
            )
            for criterion in target_connection.execute(
                "SELECT id FROM rubric_criteria WHERE rubric_version_id=?",
                (rubric_id,),
            ):
                rubric_dependencies.extend(
                    {"rubric_id": rubric_id, "criterion_id": criterion["id"], **dependency}
                    for dependency in _incoming_references(
                        target_connection,
                        "rubric_criteria",
                        criterion["id"],
                    )
                )
        unresolved.extend(rubric_dependencies)

        planned_changes = [
            {
                "table": "audit_logs",
                "row_id": row_id,
                "operation": "snapshot_missing_foreign_keys",
                "original_missing_ids": missing_ids,
            }
            for row_id, missing_ids in sorted(audit_changes.items())
        ]
        for rubric_id in sorted(rubric_ids):
            rubric = target_connection.execute(
                "SELECT * FROM rubric_versions WHERE id=?",
                (rubric_id,),
            ).fetchone()
            criteria = list(
                target_connection.execute(
                    "SELECT * FROM rubric_criteria WHERE rubric_version_id=? ORDER BY id",
                    (rubric_id,),
                )
            )
            if rubric is None:
                unresolved.append(
                    {"table": "rubric_versions", "row_id": rubric_id, "reason": "rubric_disappeared"}
                )
                continue
            planned_changes.append(
                {
                    "table": "rubric_versions",
                    "row_id": rubric_id,
                    "operation": "archive_orphaned_rubric",
                    "original_tenant_id": rubric["tenant_id"],
                    "original_is_active": rubric["is_active"],
                    "criterion_ids": [criterion["id"] for criterion in criteria],
                    "criterion_count": len(criteria),
                }
            )

        return {
            "status": "ready" if not unresolved else "blocked",
            "can_apply": not unresolved,
            "target_path": str(target_path),
            "target_revision": target_revision,
            "verified_backup_sha256": backup_sha256,
            "source_fingerprint": source_fingerprint,
            "foreign_key_violation_count": len(violations),
            "integrity_check": "ok",
            "violations": [
                {key: value for key, value in violation.items() if key != "record"}
                for violation in violations
            ],
            "planned_changes": planned_changes,
            "unresolved": unresolved,
            "source_table_fingerprints": {
                table: _canonical_hash(
                    [_canonical_row(row, columns) for row in _table_data(backup_connection, table, columns)]
                )
                for table, columns in sorted(columns_by_table.items())
            },
        }
    finally:
        target_connection.close()
        backup_connection.close()


def _verify_sqlite_path(connection: sqlite3.Connection, target_path: Path) -> None:
    actual = connection.execute("PRAGMA database_list").fetchone()["file"]
    if not actual or Path(actual).resolve() != target_path.resolve():
        raise IntegrityRecoveryError("Write connection database_list differs from the verified target.")


def create_fresh_sqlite_backup(
    *,
    source_path: str | Path,
    target_path: str | Path,
    disposable_root: str | Path,
    protected_paths: list[str | Path],
    engine_factory,
    allowed_source_paths: list[str | Path] | None = None,
) -> dict[str, Any]:
    source = Path(source_path).resolve(strict=True)
    destination = Path(target_path)
    root = Path(disposable_root)
    if not destination.is_absolute() or not root.is_absolute():
        raise IntegrityRecoveryError("Backup destination and disposable root must be absolute.")
    if _has_link_component(Path(source_path)) or _has_link_component(destination) or _has_link_component(root):
        raise IntegrityRecoveryError("Symlinked or junction backup paths are not allowed.")
    root = root.resolve(strict=True)
    if not root.name.lower().startswith("kalai-recovery-disposable-"):
        raise IntegrityRecoveryError("Disposable directory must use the kalai-recovery-disposable- prefix.")
    destination_parent = destination.parent.resolve(strict=True)
    try:
        destination_parent.relative_to(root)
        root.relative_to(Path(tempfile.gettempdir()).resolve())
    except ValueError as exc:
        raise IntegrityRecoveryError("New backup must be inside the explicitly designated temp directory.") from exc
    destination = destination_parent / destination.name
    if destination.exists():
        raise IntegrityRecoveryError("Refusing to overwrite an existing disposable backup.")
    if not destination.name.lower().startswith("kalai-disposable-"):
        raise IntegrityRecoveryError("New SQLite backup must use the kalai-disposable- filename prefix.")
    destination_url = f"sqlite:///{destination.as_posix()}"
    parsed_destination = make_url(destination_url)
    if (
        parsed_destination.get_backend_name() != "sqlite"
        or parsed_destination.query
        or Path(parsed_destination.database).resolve() != destination.resolve()
    ):
        raise IntegrityRecoveryError("Derived SQLAlchemy backup URL does not resolve to the requested target.")
    if source.resolve() == destination.resolve():
        raise IntegrityRecoveryError("Backup source and destination must be different files.")
    permitted_sources = [Path(item).resolve() for item in (allowed_source_paths or [])]
    for protected in protected_paths:
        protected_path = Path(protected)
        if protected_path.exists() and _same_file(source, protected_path):
            if source.resolve() not in permitted_sources:
                raise IntegrityRecoveryError("Refusing to create a copy from a protected database source.")
        if protected_path.exists() and (
            _same_file(destination, protected_path)
            if destination.exists()
            else destination.resolve() == protected_path.resolve()
        ):
            raise IntegrityRecoveryError("New backup destination aliases a protected database.")

    source_connection = _readonly_connection(source)
    created_destination = False
    destination_connection = None
    try:
        if _integrity_check(source_connection) != ["ok"]:
            raise IntegrityRecoveryError("Backup source failed PRAGMA integrity_check.")
        source_fingerprint = _whole_database_fingerprint(source_connection)
        descriptor = os.open(
            str(destination),
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        )
        os.close(descriptor)
        created_destination = True
        destination_engine = engine_factory(destination_url)
        try:
            verify_engine_database_path(
                destination_engine,
                destination,
                require_foreign_keys=True,
            )
        finally:
            destination_engine.dispose()
        destination_connection = sqlite3.connect(destination)
        destination_connection.row_factory = sqlite3.Row
        _verify_sqlite_path(destination_connection, destination)
        destination_connection.execute("PRAGMA foreign_keys=ON")
        if destination_connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise IntegrityRecoveryError("Foreign-key enforcement could not be enabled on backup destination.")
        source_connection.backup(destination_connection)
        destination_connection.commit()
        if _integrity_check(destination_connection) != ["ok"]:
            raise IntegrityRecoveryError("SQLite backup destination failed integrity verification.")
        if _whole_database_fingerprint(destination_connection) != source_fingerprint:
            raise IntegrityRecoveryError("SQLite backup logical contents differ from its read-only source.")
    except BaseException:
        if destination_connection is not None:
            destination_connection.close()
            destination_connection = None
        if created_destination:
            destination.unlink(missing_ok=True)
        raise
    finally:
        source_connection.close()
        if destination_connection is not None:
            destination_connection.close()
    copied_connection = _readonly_connection(destination)
    copied_violations = len(_foreign_key_violations(copied_connection))
    copied_connection.close()
    return {
        "path": str(destination),
        "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
        "logical_sha256": source_fingerprint,
        "integrity_check": "ok",
        "foreign_key_violation_count": copied_violations,
    }


def _archive_rubric(
    connection: sqlite3.Connection,
    *,
    run_id: str,
    rubric: dict[str, Any],
    criteria: list[dict[str, Any]],
    timestamp: str,
) -> None:
    original_version = {key: rubric[key] for key in rubric}
    original_criteria = [
        {key: criterion[key] for key in criterion}
        for criterion in criteria
    ]
    _insert_recovery_item(
        connection,
        run_id=run_id,
        source_table="rubric_versions",
        source_row_id=rubric["id"],
        operation="archive_orphaned_rubric",
        original_row_sha256=_canonical_hash(original_version),
        original_values={
            "original_tenant_id": rubric["tenant_id"],
            "original_is_active": rubric["is_active"],
            "criterion_hashes": [
                {"id": criterion["id"], "sha256": _canonical_hash(criterion)}
                for criterion in criteria
            ],
        },
    )
    connection.execute(
        """
        INSERT INTO archived_orphaned_rubric_versions (
            id, original_tenant_id, version, work_type, subrole, evaluation_type,
            passing_threshold, mandatory_gates, original_is_active,
            original_created_by_user_id, created_at, recovery_run_id,
            original_row_sha256, archived_at, archive_reason
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            rubric["id"],
            rubric["tenant_id"],
            rubric["version"],
            rubric["work_type"],
            rubric["subrole"],
            rubric["evaluation_type"],
            rubric["passing_threshold"],
            rubric["mandatory_gates"],
            rubric["is_active"],
            rubric["created_by_user_id"],
            rubric["created_at"],
            run_id,
            _canonical_hash(original_version),
            timestamp,
            "Missing tenant parent; retained outside active rubric configuration.",
        ),
    )
    for criterion in criteria:
        connection.execute(
            """
            INSERT INTO archived_orphaned_rubric_criteria (
                id, rubric_version_id, criterion_key, name, guidance, weight, scoring_anchors
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                criterion["id"],
                criterion["rubric_version_id"],
                criterion["criterion_key"],
                criterion["name"],
                criterion["guidance"],
                criterion["weight"],
                criterion["scoring_anchors"],
            ),
        )
    inserted_version = dict(
        connection.execute(
            "SELECT * FROM archived_orphaned_rubric_versions WHERE id=?",
            (rubric["id"],),
        ).fetchone()
    )
    reconstructed_version = {
        "id": inserted_version["id"],
        "tenant_id": inserted_version["original_tenant_id"],
        "version": inserted_version["version"],
        "work_type": inserted_version["work_type"],
        "subrole": inserted_version["subrole"],
        "evaluation_type": inserted_version["evaluation_type"],
        "passing_threshold": inserted_version["passing_threshold"],
        "mandatory_gates": inserted_version["mandatory_gates"],
        "is_active": inserted_version["original_is_active"],
        "created_by_user_id": inserted_version["original_created_by_user_id"],
        "created_at": inserted_version["created_at"],
    }
    if _canonical_hash(reconstructed_version) != _canonical_hash(original_version):
        raise IntegrityRecoveryError("Archived rubric version differs from its original row.")
    inserted_criteria = [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM archived_orphaned_rubric_criteria WHERE rubric_version_id=? ORDER BY id",
            (rubric["id"],),
        )
    ]
    if _canonical_hash(inserted_criteria) != _canonical_hash(original_criteria):
        raise IntegrityRecoveryError("Archived rubric criteria differ from their original rows.")


def _insert_recovery_item(
    connection: sqlite3.Connection,
    *,
    run_id: str,
    source_table: str,
    source_row_id: int,
    operation: str,
    original_row_sha256: str,
    original_values: dict[str, Any],
) -> None:
    connection.execute(
        """
        INSERT INTO integrity_recovery_items (
            recovery_run_id, source_table, source_row_id, operation,
            original_row_sha256, original_values_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """,
        (
            run_id,
            source_table,
            source_row_id,
            operation,
            original_row_sha256,
            json.dumps(original_values, sort_keys=True, separators=(",", ":")),
        ),
    )


def apply_recovery(
    *,
    database_url: str,
    declared_path: str | Path,
    disposable_root: str | Path,
    backup_path: str | Path,
    manifest_path: str | Path,
    expected_backup_sha256: str,
    expected_source_fingerprint: str,
    rollback_backup_path: str | Path,
    protected_paths: list[str | Path],
    operator_identity: str,
    authorized: bool = False,
    engine_factory,
    failure_point: str | None = None,
) -> dict[str, Any]:
    if not authorized:
        raise IntegrityRecoveryError("Explicit recovery authorization is required.")
    if not operator_identity.strip():
        raise IntegrityRecoveryError("An operator identity is required.")
    target_path = validate_database_target(
        database_url=database_url,
        declared_path=declared_path,
        disposable_root=disposable_root,
        protected_paths=protected_paths,
    )
    engine = engine_factory(database_url)
    try:
        verify_engine_database_path(engine, target_path, require_foreign_keys=True)
    finally:
        engine.dispose()

    inspection = inspect_recovery(
        database_url=database_url,
        declared_path=declared_path,
        disposable_root=disposable_root,
        backup_path=backup_path,
        manifest_path=manifest_path,
        expected_backup_sha256=expected_backup_sha256,
        protected_paths=protected_paths,
        engine_factory=engine_factory,
    )
    if inspection["source_fingerprint"] != expected_source_fingerprint:
        raise IntegrityRecoveryError("Expected source fingerprint changed since dry-run.")
    if inspection["status"] == "already_recovered":
        return inspection
    if not inspection["can_apply"]:
        raise IntegrityRecoveryError(
            f"Recovery is blocked by unresolved rows: {inspection['unresolved']!r}"
        )

    rollback_path = Path(rollback_backup_path)
    rollback_backup = create_fresh_sqlite_backup(
        source_path=target_path,
        target_path=rollback_path,
        disposable_root=disposable_root,
        protected_paths=[*protected_paths, backup_path],
        engine_factory=engine_factory,
    )

    backup_connection, manifest, backup_sha256 = _validate_backup(
        Path(backup_path).resolve(),
        Path(manifest_path).resolve(),
        expected_backup_sha256,
    )
    connection = sqlite3.connect(target_path, timeout=30, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        _verify_sqlite_path(connection, target_path)
        connection.execute("PRAGMA foreign_keys=ON")
        if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise IntegrityRecoveryError("SQLite foreign-key enforcement is required for recovery.")
        connection.execute("BEGIN IMMEDIATE")

        revision_rows = connection.execute("SELECT version_num FROM alembic_version").fetchall()
        if len(revision_rows) != 1 or revision_rows[0][0] not in SUPPORTED_RECOVERY_REVISIONS:
            raise IntegrityRecoveryError("Target Alembic revision is unsupported for recovery.")
        target_revision = revision_rows[0][0]
        _columns, source_fingerprint = _validate_baseline_match(backup_connection, connection)
        if source_fingerprint != expected_source_fingerprint:
            raise IntegrityRecoveryError("Target source fingerprint changed after the dry-run.")
        violations = _foreign_key_violations(connection)
        if len(violations) != inspection["foreign_key_violation_count"]:
            raise IntegrityRecoveryError("Foreign-key violation inventory changed after the dry-run.")
        current_plan = inspect_recovery(
            database_url=database_url,
            declared_path=declared_path,
            disposable_root=disposable_root,
            backup_path=backup_path,
            manifest_path=manifest_path,
            expected_backup_sha256=expected_backup_sha256,
            protected_paths=protected_paths,
            engine_factory=engine_factory,
        )
        if current_plan["source_fingerprint"] != expected_source_fingerprint:
            raise IntegrityRecoveryError("Source fingerprint changed during recovery preflight.")
        if not current_plan["can_apply"]:
            raise IntegrityRecoveryError("Recovery preflight found unresolved dependencies.")

        run_id = str(uuid.uuid4())
        timestamp = datetime.now(timezone.utc).isoformat()
        connection.execute(
            """
            INSERT INTO integrity_recovery_runs (
                id, verified_backup_sha256, source_fingerprint, source_revision,
                operator_identity, before_violation_count, after_violation_count,
                started_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                run_id,
                backup_sha256,
                source_fingerprint,
                target_revision,
                operator_identity.strip(),
                len(violations),
                timestamp,
                timestamp,
            ),
        )

        audit_changes: dict[int, dict[str, int]] = {}
        rubric_ids: set[int] = set()
        for violation in violations:
            category = violation["classification"]
            row_id = violation["child_row_id"].get("id")
            if category in {
                "historical_audit_actor_snapshot",
                "historical_audit_tenant_snapshot",
            } and row_id is not None:
                audit_changes.setdefault(row_id, {})[
                    violation["child_column"]
                ] = violation["missing_parent_id"]
            elif category == "orphaned_rubric_archive" and row_id is not None:
                rubric_ids.add(row_id)
            else:
                safe_violation = {
                    key: value for key, value in violation.items() if key != "record"
                }
                raise IntegrityRecoveryError(
                    f"Unsupported foreign-key violation appeared during recovery: {safe_violation!r}"
                )

        for row_id, missing_values in sorted(audit_changes.items()):
            original = dict(
                connection.execute(
                    "SELECT * FROM audit_logs WHERE id=?",
                    (row_id,),
                ).fetchone()
            )
            snapshot_values = {}
            for column, original_value in missing_values.items():
                snapshot_column = (
                    "actor_user_id_snapshot"
                    if column == "actor_user_id"
                    else "tenant_id_snapshot"
                )
                if original[snapshot_column] is not None or original[column] != original_value:
                    raise IntegrityRecoveryError("Audit row changed or already has an unverified snapshot.")
                snapshot_values[column] = original_value
                cursor = connection.execute(
                    f"UPDATE audit_logs SET {_quote(snapshot_column)}=?, {_quote(column)}=NULL "
                    f"WHERE id=? AND {_quote(column)}=? AND {_quote(snapshot_column)} IS NULL",
                    (original_value, row_id, original_value),
                )
                if cursor.rowcount != 1:
                    raise IntegrityRecoveryError("Audit snapshot update did not affect exactly one row.")
            _insert_recovery_item(
                connection,
                run_id=run_id,
                source_table="audit_logs",
                source_row_id=row_id,
                operation="snapshot_missing_foreign_keys",
                original_row_sha256=_canonical_hash(original),
                original_values={"missing_foreign_key_ids": snapshot_values},
            )

        if failure_point == "after_audit_snapshots":
            raise IntegrityRecoveryError("Injected failure after audit preservation.")

        for rubric_id in sorted(rubric_ids):
            rubric = dict(
                connection.execute(
                    "SELECT * FROM rubric_versions WHERE id=?",
                    (rubric_id,),
                ).fetchone()
            )
            criteria = [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM rubric_criteria WHERE rubric_version_id=? ORDER BY id",
                    (rubric_id,),
                )
            ]
            if _incoming_references(
                connection,
                "rubric_versions",
                rubric_id,
                allow_rubric_criteria=True,
            ):
                raise IntegrityRecoveryError(f"Rubric {rubric_id} has unresolved incoming dependencies.")
            for criterion in criteria:
                if _incoming_references(connection, "rubric_criteria", criterion["id"]):
                    raise IntegrityRecoveryError(
                        f"Rubric criterion {criterion['id']} has unresolved incoming dependencies."
                    )
            _archive_rubric(
                connection,
                run_id=run_id,
                rubric=rubric,
                criteria=criteria,
                timestamp=timestamp,
            )
            if failure_point == "after_rubric_archive_insert":
                raise IntegrityRecoveryError("Injected failure after archive insertion.")
            deleted_criteria = connection.execute(
                "DELETE FROM rubric_criteria WHERE rubric_version_id=?",
                (rubric_id,),
            ).rowcount
            if deleted_criteria != len(criteria):
                raise IntegrityRecoveryError("Rubric criteria removal count did not match the archived count.")
            deleted_rubric = connection.execute(
                "DELETE FROM rubric_versions WHERE id=? AND tenant_id=?",
                (rubric_id, rubric["tenant_id"]),
            ).rowcount
            if deleted_rubric != 1:
                raise IntegrityRecoveryError("Rubric removal did not affect exactly one row.")

        if _integrity_check(connection) != ["ok"]:
            raise IntegrityRecoveryError("Recovery target failed PRAGMA integrity_check.")
        if _foreign_key_violations(connection):
            raise IntegrityRecoveryError("Recovery target still contains foreign-key violations.")

        final_columns = _source_table_columns(backup_connection)
        final_rows = {
            table: _target_original_rows(connection, table, columns)
            for table, columns in final_columns.items()
        }
        final_fingerprint = _fingerprint_rows_by_table(final_rows, final_columns)
        if final_fingerprint != expected_source_fingerprint:
            raise IntegrityRecoveryError("Historical row-level preservation assertion failed.")

        backup_triggers = [
            tuple(row)
            for row in backup_connection.execute(
                "SELECT name, tbl_name, sql FROM sqlite_master "
                "WHERE type='trigger' ORDER BY name"
            )
        ]
        final_triggers = [
            tuple(row)
            for row in connection.execute(
                "SELECT name, tbl_name, sql FROM sqlite_master "
                "WHERE type='trigger' ORDER BY name"
            )
        ]
        feedback_guard = (
            "feedback_events_no_update",
            "feedback_events",
            "CREATE TRIGGER feedback_events_no_update BEFORE UPDATE ON feedback_events "
            "BEGIN SELECT RAISE(ABORT, 'feedback events are immutable'); END",
        )
        host_feedback_guard = (
            "host_feedback_events_no_update",
            "host_feedback_events",
            "CREATE TRIGGER host_feedback_events_no_update BEFORE UPDATE ON host_feedback_events "
            "BEGIN SELECT RAISE(ABORT, 'host feedback events are immutable'); END",
        )
        existing_triggers = [
            trigger for trigger in final_triggers
            if trigger in backup_triggers or trigger not in {feedback_guard, host_feedback_guard}
        ]
        if backup_triggers != existing_triggers:
            raise IntegrityRecoveryError("Existing triggers changed during recovery.")
        if failure_point == "keyboard_interrupt_before_commit":
            raise KeyboardInterrupt("Injected interruption before recovery commit.")
        if failure_point == "before_commit":
            raise IntegrityRecoveryError("Injected failure before recovery commit.")

        connection.execute(
            "UPDATE integrity_recovery_runs SET after_violation_count=0, completed_at=? WHERE id=?",
            (datetime.now(timezone.utc).isoformat(), run_id),
        )
        connection.commit()
        return {
            "status": "recovered",
            "can_apply": False,
            "target_path": str(target_path),
            "target_revision": target_revision,
            "verified_backup_sha256": backup_sha256,
            "source_fingerprint": source_fingerprint,
            "foreign_key_violation_count_before": len(violations),
            "foreign_key_violation_count_after": 0,
            "integrity_check": "ok",
            "audit_rows_preserved": len(audit_changes),
            "rubric_versions_archived": len(rubric_ids),
            "rubric_criteria_archived": sum(
                connection.execute(
                    "SELECT COUNT(*) FROM archived_orphaned_rubric_criteria "
                    "WHERE rubric_version_id=?",
                    (rubric_id,),
                ).fetchone()[0]
                for rubric_id in rubric_ids
            ),
            "evaluation_events_unchanged": True,
            "triggers_unchanged": True,
            "rollback_backup": rollback_backup,
            "recovery_run_id": run_id,
        }
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()
        backup_connection.close()
