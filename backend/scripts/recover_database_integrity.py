from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


def _protected_paths(manifest_path: Path | None) -> list[Path]:
    protected = [BACKEND_ROOT / "kalai.db"]
    backup_directory = BACKEND_ROOT / "recovery_backups"
    if backup_directory.is_dir():
        protected.extend(backup_directory.glob("*.db"))
    if manifest_path is not None and manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        protected.extend(
            [
                Path(manifest["source_database"]),
                Path(manifest["backup_database"]),
            ]
        )
    return protected


def _engine_factory(database_url: str):
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    os.environ["ENVIRONMENT"] = "test"
    os.environ["DATABASE_URL"] = database_url
    os.environ["GROQ_API_KEY"] = ""
    from app.database import create_database_engine

    return create_database_engine(database_url, pool_pre_ping=True)


def _add_backup_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--verified-backup", required=True, type=Path)
    parser.add_argument("--backup-manifest", required=True, type=Path)
    parser.add_argument("--expected-backup-sha256", required=True)


def _add_target_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--database-path", required=True, type=Path)
    parser.add_argument("--disposable-root", required=True, type=Path)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Inspect or recover known SQLite integrity violations on a verified disposable copy."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    clone = commands.add_parser("clone", help="Create a new SQLite-backup-API copy of the verified backup.")
    _add_backup_arguments(clone)
    clone.add_argument("--disposable-root", required=True, type=Path)
    clone.add_argument("--target-path", required=True, type=Path)

    inspect = commands.add_parser("inspect", help="Read-only recovery preflight and dry-run report.")
    _add_backup_arguments(inspect)
    _add_target_arguments(inspect)

    apply = commands.add_parser("apply", help="Apply a reviewed recovery plan transactionally.")
    _add_backup_arguments(apply)
    _add_target_arguments(apply)
    apply.add_argument("--expected-source-fingerprint", required=True)
    apply.add_argument("--rollback-backup-path", required=True, type=Path)
    apply.add_argument("--operator-identity", required=True)
    apply.add_argument(
        "--authorize-recovery",
        action="store_true",
        required=True,
        help="Explicitly authorize recovery on this disposable database only.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    os.environ["ENVIRONMENT"] = "test"
    os.environ["GROQ_API_KEY"] = ""

    try:
        from app.integrity_recovery import (
            IntegrityRecoveryError,
            _validate_backup,
            apply_recovery,
            create_fresh_sqlite_backup,
            inspect_recovery,
        )

        protected_paths = _protected_paths(
            getattr(args, "backup_manifest", None)
        )
        backup = getattr(args, "verified_backup", None)
        manifest = getattr(args, "backup_manifest", None)
        expected_sha256 = getattr(args, "expected_backup_sha256", None)

        if args.command == "clone":
            backup_connection, _manifest, actual_sha256 = _validate_backup(
                args.verified_backup.resolve(strict=True),
                args.backup_manifest.resolve(strict=True),
                args.expected_backup_sha256,
            )
            backup_connection.close()
            report = create_fresh_sqlite_backup(
                source_path=args.verified_backup,
                target_path=args.target_path,
                disposable_root=args.disposable_root,
                protected_paths=protected_paths,
                engine_factory=_engine_factory,
                allowed_source_paths=[args.verified_backup],
            )
            report["verified_source_backup_sha256"] = actual_sha256
        elif args.command == "inspect":
            report = inspect_recovery(
                database_url=args.database_url,
                declared_path=args.database_path,
                disposable_root=args.disposable_root,
                backup_path=backup,
                manifest_path=manifest,
                expected_backup_sha256=expected_sha256,
                protected_paths=protected_paths,
                engine_factory=_engine_factory,
            )
        else:
            if not args.authorize_recovery:
                raise IntegrityRecoveryError("Explicit --authorize-recovery is required.")
            report = apply_recovery(
                database_url=args.database_url,
                declared_path=args.database_path,
                disposable_root=args.disposable_root,
                backup_path=backup,
                manifest_path=manifest,
                expected_backup_sha256=expected_sha256,
                expected_source_fingerprint=args.expected_source_fingerprint,
                rollback_backup_path=args.rollback_backup_path,
                protected_paths=protected_paths,
                operator_identity=args.operator_identity,
                authorized=args.authorize_recovery,
                engine_factory=_engine_factory,
            )

        print(json.dumps(report, indent=2, sort_keys=True, default=str))
        return 0
    except Exception as exc:
        print(
            json.dumps(
                {
                    "status": "error",
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
