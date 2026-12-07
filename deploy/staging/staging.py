"""Start or prepare only the dedicated Compose staging database."""

import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.request import ProxyHandler, build_opener

import psycopg
from psycopg import sql
from sqlalchemy import URL, text

DB_NAME = "kalai_phase8_staging"
HEAD = "0033_phase8_host_feedback"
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
    admin.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(
        sql.Identifier(DB_NAME), sql.Identifier(RUNTIME), sql.Identifier(BACKUP),
    ))
    admin.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    for role in passwords:
        with database_connection(role) as connection:
            connection.execute("SELECT 1")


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


def assert_head(connection):
    if connection.execute("SELECT version_num FROM alembic_version").fetchall() != [(HEAD,)]:
        raise RuntimeError("Unexpected staging schema revision")


def app_environment(host):
    email = os.environ.get("MEKANIC_EMAIL", "")
    if not email.lower().endswith("@example.com") or not email.split("@", 1)[0]:
        raise RuntimeError("Use a synthetic example.com Mekanic identity")
    os.environ["DATABASE_URL"] = database_url(RUNTIME, host)
    os.environ["SECRET_KEY"] = read_secret("signing_key", minimum=32)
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


def setup(mode):
    if os.environ.get("KALAI_ALLOW_DISPOSABLE_MIGRATION") != "1":
        raise RuntimeError("Require the dedicated staging setup service")
    with database_connection("postgres") as admin:
        admin.execute("SELECT pg_advisory_lock(804533)")
        if mode == "prepare-restore":
            if admin.execute(
                "SELECT count(*) FROM pg_tables WHERE schemaname='public'"
            ).fetchone()[0]:
                raise RuntimeError("A restore requires an empty staging database")
            configure_roles(admin)
            return
        if mode == "init":
            configure_roles(admin)
            migration_env = {**os.environ, "DATABASE_URL": database_url(MIGRATOR, "127.0.0.1")}
            subprocess.run(["alembic", "upgrade", HEAD], env=migration_env, check=True)
            assert_head(admin)
            grant_access(admin)
            app_environment("127.0.0.1")
            from app.database import SessionLocal
            from app.main import ensure_default_tenant_and_mekanic
            with SessionLocal() as db:
                ensure_default_tenant_and_mekanic(db)
            return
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
        grant_access(admin)


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Expected init, prepare-restore, sanitize, serve, or health")
    mode = sys.argv[1]
    require_staging()
    if mode in {"init", "prepare-restore", "sanitize"}:
        setup(mode)
    elif mode == "serve":
        app_environment("db")
        with database_connection(RUNTIME, host="db") as connection:
            assert_head(connection)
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
