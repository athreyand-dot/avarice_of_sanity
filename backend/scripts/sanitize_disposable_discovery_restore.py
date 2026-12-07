"""Disable restored employee discovery on a verified disposable SQLite copy before startup."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.migration_safety import validate_disposable_migration_target


def main() -> int:
    url = os.environ["DATABASE_URL"]
    target = validate_disposable_migration_target(
        database_url=url, declared_path=os.environ.get("KALAI_DISPOSABLE_DATABASE_PATH"),
        allow_disposable_migration=os.environ.get("KALAI_ALLOW_DISPOSABLE_MIGRATION"),
        dotenv_disabled=os.environ.get("PYTHON_DOTENV_DISABLED"),
        environment=os.environ.get("ENVIRONMENT", ""),
    )
    if not target.is_file():
        raise RuntimeError("The declared restore copy must exist.")
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.database import create_database_engine
    from app.integrity_recovery import CURRENT_RECOVERY_REVISION
    from app.learning import reset_restored_learning
    from app.workflow_discovery import reset_restored_work_discovery

    engine = create_database_engine(url)
    try:
        with Session(engine) as db:
            if db.execute(text("SELECT version_num FROM alembic_version")).scalar_one() != CURRENT_RECOVERY_REVISION:
                raise RuntimeError("Upgrade the disposable restore copy to the supported head before sanitation.")
            print({**reset_restored_work_discovery(db), **reset_restored_learning(db)})
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
