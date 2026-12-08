"""Start or prepare only the dedicated Compose staging database."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.request import ProxyHandler, build_opener

import psycopg
from psycopg import sql
from sqlalchemy import URL, text

DB_NAME = "kalai_phase8_staging"
HEAD = "0033_phase8_host_feedback"
DATABASE_STATE = "kalai_staging.gate"
MIGRATOR = "kalai_migrator"
RUNTIME = "kalai_runtime"
BACKUP = "kalai_backup"
ROLE_FILES = {MIGRATOR: "db_migrator", RUNTIME: "db_runtime", BACKUP: "db_backup"}
PROTECTED_HISTORY = (
    "evaluation_events", "evaluation_manager_reviews", "submissions",
    "external_work_receipts", "uploaded_files", "audit_logs",
)
LEARNING_HISTORY = (
    "feedback_events", "host_feedback_events", "feedback_validations", "learning_candidates",
    "learning_versions", "learning_shadow_runs", "learning_candidate_sources", "learning_shadow_sources",
)


def read_secret(name, *, minimum=24):
    value = (Path("/run/secrets") / name).read_text(encoding="utf-8").rstrip("\r\n")
    if len(value) < minimum or any(char in value for char in "\r\n\0"):
        raise RuntimeError(f"Invalid staging secret file: {name}")
    return value


def require_staging():
    if (
        os.environ.get("ENVIRONMENT") != "test"
        or os.environ.get("PYTHON_DOTENV_DISABLED") != "1"
        or os.environ.get("STORAGE_BACKEND") != "local"
        or os.environ.get("GROQ_API_KEY", "") != ""
    ):
        raise RuntimeError("Require offline staging settings")


def database_url(role, host):
    return URL.create(
        "postgresql+psycopg", username=role, password=read_secret(ROLE_FILES[role]),
        host=host, port=5432, database=DB_NAME,
    ).render_as_string(hide_password=False)


def database_connection(role, *, host="127.0.0.1"):
    filename = "db_admin" if role == "postgres" else ROLE_FILES[role]
    return psycopg.connect(
        host=host, port=5432, dbname=DB_NAME, user=role,
        password=read_secret(filename), autocommit=True, connect_timeout=5,
    )


def configure_roles(admin):
    passwords = {role: read_secret(filename) for role, filename in ROLE_FILES.items()}
    if len({*passwords.values(), read_secret("db_admin")}) != 4:
        raise RuntimeError("Use distinct staging database credentials")
    for role, password in passwords.items():
        flags = admin.execute(
            "SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname=%s", (role,),
        ).fetchone()
        if flags is None:
            admin.execute(sql.SQL(
                "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}"
            ).format(sql.Identifier(role), sql.Literal(password)))
        elif flags != (True, False, False, False, False, False):
            raise RuntimeError("Unexpected privilege flags on an existing staging role")
    admin.execute(sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
        sql.Identifier(DB_NAME), sql.Identifier(MIGRATOR),
    ))
    admin.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(DB_NAME)))
    admin.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
        sql.Identifier(DB_NAME), sql.Identifier(BACKUP),
    ))
    admin.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")


def grant_access(admin):
    for command in (
        "GRANT USAGE ON SCHEMA public TO kalai_runtime, kalai_backup",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO kalai_runtime",
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO kalai_runtime",
        "REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM kalai_runtime",
        "GRANT SELECT ON ALL TABLES IN SCHEMA public TO kalai_backup",
        "GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO kalai_backup",
    ):
        admin.execute(command)
    admin.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
        sql.Identifier(DB_NAME), sql.Identifier(RUNTIME),
    ))


def database_state(connection):
    # Read the database owner's persistent setting, independent of client/session overrides.
    return connection.execute("""
        SELECT split_part(setting, '=', 2)
        FROM pg_db_role_setting s
        JOIN pg_database d ON d.oid = s.setdatabase
        CROSS JOIN LATERAL unnest(s.setconfig) AS setting
        WHERE d.datname = current_database() AND s.setrole = 0
          AND split_part(setting, '=', 1) = %s
    """, (DATABASE_STATE,)).fetchone()


def set_database_state(admin, value):
    admin.execute(sql.SQL("ALTER DATABASE {} SET {} TO {}").format(
        sql.Identifier(DB_NAME), sql.Identifier(*DATABASE_STATE.split(".")), sql.Literal(value),
    ))


def assert_serve_authorized(connection, signing_key):
    if database_state(connection) == ("initialized",):
        return False
    if database_state(connection) == ("recovered:" + sha256(signing_key.encode()),):
        return True
    raise RuntimeError("Staging database has no valid startup authorization")


def sha256(value):
    return hashlib.sha256(value).hexdigest()


def assert_head(connection):
    if connection.execute("SELECT version_num FROM alembic_version").fetchall() != [(HEAD,)]:
        raise RuntimeError("Unexpected staging schema revision")


def app_environment(host, signing_key, *, recovered=False):
    os.environ["DATABASE_URL"] = database_url(RUNTIME, host)
    os.environ["SECRET_KEY"] = signing_key
    if recovered:
        os.environ.pop("MEKANIC_EMAIL", None)
        os.environ.pop("MEKANIC_PASSWORD", None)
        return
    email = os.environ.get("MEKANIC_EMAIL", "")
    if not email.lower().endswith("@example.com") or not email.split("@", 1)[0]:
        raise RuntimeError("Use a synthetic example.com Mekanic identity")
    os.environ["MEKANIC_PASSWORD"] = read_secret("mek_password")


def verify_and_sanitize():
    os.environ["DATABASE_URL"] = database_url(MIGRATOR, "127.0.0.1")
    # Use the existing reset routines and their transaction behavior while API and ingress are stopped.
    from app.database import SessionLocal
    from app.learning import reset_restored_learning
    from app.migration_safety import validate_disposable_postgres_migration_target
    from app.workflow_discovery import reset_restored_work_discovery
    from app.workflow_evidence import SOURCE_PREFIX, WORK

    validate_disposable_postgres_migration_target(
        database_url=os.environ["DATABASE_URL"],
        allow_disposable_migration=os.environ.get("KALAI_ALLOW_DISPOSABLE_MIGRATION"),
        dotenv_disabled=os.environ.get("PYTHON_DOTENV_DISABLED"),
        environment=os.environ["ENVIRONMENT"],
    )

    def history_digest(db, table):
        return db.execute(text(
            f"SELECT count(*), md5(coalesce(string_agg(row_to_json(t)::text, ',' ORDER BY id), '')) FROM {table} t"
        )).one()

    with SessionLocal() as db:
        before = {table: history_digest(db, table) for table in PROTECTED_HISTORY}
        results = {**reset_restored_work_discovery(db), **reset_restored_learning(db)}

    with SessionLocal() as db:
        protected = {table: history_digest(db, table) for table in PROTECTED_HISTORY}
        if protected != before:
            raise RuntimeError("Protected history changed during sanitization")
        for table in LEARNING_HISTORY:
            if db.execute(text(f"SELECT EXISTS(SELECT 1 FROM {table})")).scalar_one():
                raise RuntimeError(f"Restore retained derived rows in {table}")
        if db.execute(text("SELECT EXISTS(SELECT 1 FROM learning_policies WHERE enabled)")).scalar_one():
            raise RuntimeError("Restore retained an enabled learning policy")
        if db.execute(text(
            "SELECT EXISTS(SELECT 1 FROM workflow_discovery_policies "
            "WHERE settings_json->>'submitted_work_enabled' = 'true')"
        )).scalar_one():
            raise RuntimeError("Restore retained enabled submitted-work discovery")
        if db.execute(text(
            "SELECT EXISTS(SELECT 1 FROM organizational_observations WHERE source_type = :work)"
        ), {"work": SOURCE_PREFIX + WORK}).scalar_one():
            raise RuntimeError("Restore retained submitted-work observations")

    print(json.dumps(results))


def reconcile_recovery(admin, approval, password, signing_key):
    # The operator supplies a digest from the authorized decision independently of the file.
    fingerprint = sha256(approval)
    if fingerprint != os.environ.get("KALAI_RECOVERY_DECISION_SHA256"):
        raise RuntimeError("Recovery decision digest is missing or does not match")
    decision = json.loads(approval)
    if (
        set(decision) != {"decision_id", "source_signing_key_sha256", "identity"}
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", decision["decision_id"])
        or not re.fullmatch(r"[0-9a-f]{64}", decision["source_signing_key_sha256"])
        or sha256(signing_key.encode()) == decision["source_signing_key_sha256"]
        or signing_key == password
    ):
        raise RuntimeError("Invalid recovery decision or recovery secrets were not rotated")
    identity = decision["identity"]
    if (
        set(identity) != {"id", "email", "tenant_id", "memberships"}
        or not re.fullmatch(r"[^@\s]+@example\.com", identity["email"])
        or type(identity["id"]) is not int
        or type(identity["tenant_id"]) is not int
    ):
        raise RuntimeError("Recovery requires an exact synthetic identity")

    from app.security import hash_password, verify_password

    with admin.transaction():
        user = admin.execute(
            "SELECT email, tenant_id, is_active, password_hash FROM users WHERE id=%s FOR UPDATE",
            (identity["id"],),
        ).fetchone()
        if not user or user[:3] != (identity["email"], identity["tenant_id"], True):
            raise RuntimeError("Approved recovery identity is absent, inactive, or mismatched")
        memberships = [
            {"tenant_id": tenant_id, "role": role, "subroles": subroles}
            for tenant_id, role, subroles in admin.execute(
                "SELECT tenant_id, role, subroles FROM memberships WHERE user_id=%s ORDER BY tenant_id FOR UPDATE",
                (identity["id"],),
            )
        ]
        if memberships != identity["memberships"] or not any(
            entry["tenant_id"] == identity["tenant_id"] for entry in memberships
        ):
            raise RuntimeError("Approved memberships differ from the restored membership set")
        if not user[3].startswith("pbkdf2_sha256$") or verify_password(password, user[3]):
            raise RuntimeError("Use a new recovery password")

        admin.execute("UPDATE users SET is_active=false, password_hash='!recovered', updated_at=now() WHERE id<>%s",
                      (identity["id"],))
        admin.execute("UPDATE users SET password_hash=%s, updated_at=now() WHERE id=%s",
                      (hash_password(password), identity["id"]))
        for table in ("auth_sessions", "external_application_credentials", "external_identity_mappings"):
            admin.execute(sql.SQL("UPDATE {} SET revoked_at=now() WHERE revoked_at IS NULL").format(
                sql.Identifier(table),
            ))
        admin.execute("UPDATE tenant_invitations SET revoked_at=now() WHERE revoked_at IS NULL AND redeemed_at IS NULL")
        admin.execute("""
            UPDATE external_applications SET disabled_at=now(), updated_at=now(),
                authorization_revision=authorization_revision+1 WHERE disabled_at IS NULL
        """)
        for table in ("department_memberships", "department_resource_grants"):
            admin.execute(sql.SQL("""
                UPDATE {} SET is_active=false, revoked_at=coalesce(revoked_at, now()), revision=revision+1
                WHERE is_active
            """).format(sql.Identifier(table)))
        admin.execute("""
            INSERT INTO audit_logs (tenant_id, tenant_id_snapshot, actor_role, action, resource_type, resource_id,
                                    outcome, details_json, created_at)
            VALUES (%s, %s, 'recovery_operator', 'staging_recovery_authorized', 'database_recovery',
                    %s, 'success', json_build_object('decision_sha256', %s::text, 'approved_user_id', %s::int), now())
        """, (identity["tenant_id"], identity["tenant_id"], decision["decision_id"], fingerprint, identity["id"]))
        set_database_state(admin, "recovered:" + sha256(signing_key.encode()))
        grant_access(admin)
    print(json.dumps({"recovery_decision_id": decision["decision_id"], "decision_sha256": fingerprint}))


def setup(mode):
    if os.environ.get("KALAI_ALLOW_DISPOSABLE_MIGRATION") != "1":
        raise RuntimeError("Require the dedicated staging setup service")
    with database_connection("postgres") as admin:
        admin.execute("SELECT pg_advisory_lock(804533)")
        state = database_state(admin)
        empty = not admin.execute(
            "SELECT EXISTS(SELECT 1 FROM pg_tables WHERE schemaname='public')"
        ).fetchone()[0]
        if mode == "prepare-restore":
            if not empty or state not in (None, ("restore_pending",)):
                raise RuntimeError("A restore requires an empty staging database")
            with admin.transaction():
                configure_roles(admin)
                admin.execute(sql.SQL("REVOKE CONNECT ON DATABASE {} FROM {}").format(
                    sql.Identifier(DB_NAME), sql.Identifier(RUNTIME),
                ))
                set_database_state(admin, "restore_pending")
            return
        if mode == "init":
            if state is not None and state[0].startswith("recovered:"):
                assert_head(admin)
                assert_serve_authorized(admin, read_secret("signing_key", minimum=32))
                return
            if state not in (None, ("initializing",), ("initialized",)) or (state is None and not empty):
                raise RuntimeError("Staging init requires an empty or initialized database")
            if state != ("initialized",):
                set_database_state(admin, "initializing")
            configure_roles(admin)
            migration_env = {**os.environ, "DATABASE_URL": database_url(MIGRATOR, "127.0.0.1")}
            subprocess.run(["alembic", "upgrade", HEAD], env=migration_env, check=True)
            assert_head(admin)
            grant_access(admin)
            app_environment("127.0.0.1", read_secret("signing_key", minimum=32))
            from app.database import SessionLocal
            from app.main import ensure_default_tenant_and_mekanic
            with SessionLocal() as db:
                ensure_default_tenant_and_mekanic(db)
            set_database_state(admin, "initialized")
            return
        if state != ("restore_pending",):
            raise RuntimeError("Recovery requires a quarantined restore")
        assert_head(admin)
        if admin.execute(
            "SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE datname=current_database() AND usename=%s)",
            (RUNTIME,),
        ).fetchone()[0]:
            raise RuntimeError("Stop the staging API before restore sanitization")
        if admin.execute(
            "SELECT EXISTS(SELECT 1 FROM pg_constraint WHERE contype='f' AND NOT convalidated)"
        ).fetchone()[0]:
            raise RuntimeError("Restore contains an unvalidated foreign key")
        verify_and_sanitize()
        reconcile_recovery(
            admin,
            Path("/run/secrets/recovery_decision").read_bytes(),
            read_secret("mek_password"),
            read_secret("signing_key", minimum=32),
        )


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Expected init, prepare-restore, sanitize, serve, or health")
    mode = sys.argv[1]
    require_staging()
    if mode in {"init", "prepare-restore", "sanitize"}:
        setup(mode)
    elif mode == "serve":
        signing_key = read_secret("signing_key", minimum=32)
        with database_connection(RUNTIME, host="db") as connection:
            assert_head(connection)
            recovered = assert_serve_authorized(connection, signing_key)
        app_environment("db", signing_key, recovered=recovered)
        os.execv(sys.executable, [
            sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0",
            "--port", "8000", "--workers", "2", "--no-proxy-headers", "--no-access-log",
            "--timeout-graceful-shutdown", "30",
        ])
    elif mode == "health":
        opener = build_opener(ProxyHandler({}))
        with opener.open("http://127.0.0.1:8000/ready", timeout=3) as response:
            if json.load(response) != {"status": "ready", "database": "ok"}:
                raise RuntimeError("Unexpected readiness response")
    else:
        raise SystemExit("Unknown staging command")


if __name__ == "__main__":
    main()
