import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, event, pool

if os.getenv("PYTHON_DOTENV_DISABLED", "").strip().lower() not in {"1", "true", "yes", "on"}:
    raise RuntimeError("Dotenv loading must be disabled before migrations.")

from app import learning_models, models
from app.config import settings
from app.database import Base
from app.migration_safety import (
    validate_disposable_migration_target,
    validate_disposable_postgres_migration_target,
)

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

database_url = settings.DATABASE_URL
if database_url.startswith(("postgresql://", "postgresql+psycopg://")):
    validate_disposable_postgres_migration_target(
        database_url=database_url,
        allow_disposable_migration=os.getenv("KALAI_ALLOW_DISPOSABLE_MIGRATION"),
        dotenv_disabled=os.getenv("PYTHON_DOTENV_DISABLED"),
        environment=settings.ENVIRONMENT,
    )
else:
    validate_disposable_migration_target(
        database_url=database_url,
        declared_path=os.getenv("KALAI_DISPOSABLE_DATABASE_PATH"),
        allow_disposable_migration=os.getenv("KALAI_ALLOW_DISPOSABLE_MIGRATION"),
        dotenv_disabled=os.getenv("PYTHON_DOTENV_DISABLED"),
        environment=settings.ENVIRONMENT,
    )
if database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    if connectable.dialect.name == "sqlite":
        @event.listens_for(connectable, "connect")
        def enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
            finally:
                cursor.close()

    with connectable.connect() as connection:
        if connection.dialect.name == "postgresql":
            connection.exec_driver_sql(
                "CREATE TABLE IF NOT EXISTS alembic_version "
                "(version_num VARCHAR(255) NOT NULL, "
                "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))"
            )
            connection.exec_driver_sql(
                "ALTER TABLE alembic_version "
                "ALTER COLUMN version_num TYPE VARCHAR(255)"
            )
            connection.commit()
        if (
            connection.dialect.name == "sqlite"
            and connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() != 1
        ):
            raise RuntimeError("SQLite foreign-key enforcement is required for migrations.")
        if connection.dialect.name == "sqlite":
            connection.commit()
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
