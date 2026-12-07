"""Run the SDK acceptance against temporary local resources and guarded networking."""

import argparse
import ipaddress
import os
from pathlib import Path
import secrets
import socket
import sys
import tempfile


def _loopback_only(method):
    def guard(sock, address, *args):
        if isinstance(address, tuple) and not ipaddress.ip_address(address[0]).is_loopback:
            raise OSError("SDK acceptance blocks outbound connections")
        return method(sock, address, *args)
    return guard


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase67-only", action="store_true")
    args = parser.parse_args()
    backend = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(backend))
    os.chdir(backend)
    with tempfile.TemporaryDirectory(prefix="kalai-phase64-acceptance-") as directory:
        root = Path(directory).resolve()
        target = root / "kalai-phase64-test.db"
        url = f"sqlite:///{target.as_posix()}"
        os.environ.update(
            PYTHON_DOTENV_DISABLED="1", ENVIRONMENT="test", DATABASE_URL=url, KALAI_TEST_DATABASE_URL=url,
            SECRET_KEY=secrets.token_hex(32), STORAGE_BACKEND="local", STORAGE_PATH=str(root / "storage"),
            EMBEDDING_CACHE_DIR=str(root / "embeddings"), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
            GROQ_API_KEY="", MEKANIC_EMAIL="", MEKANIC_PASSWORD="",
        )
        socket.socket.connect = _loopback_only(socket.socket.connect)
        socket.socket.connect_ex = _loopback_only(socket.socket.connect_ex)
        from app.database import engine
        from app.migration_safety import validate_isolated_sqlite_database_url

        if validate_isolated_sqlite_database_url(str(engine.url)) != target:
            raise RuntimeError("Isolated SDK database target mismatch")
        print(f"Verified disposable SDK database {target}", flush=True)
        import pytest

        scenarios = ["scripts/phase67_sdk_acceptance.py"] if args.phase67_only else [
            "scripts/phase64_sdk_acceptance.py", "scripts/phase67_sdk_acceptance.py",
        ]
        code = pytest.main([
            "-q", "-s", "-p", "no:cacheprovider", "-p", "tests.conftest",
            "--basetemp", str(root / "pytest"), "--tb=short",
            *scenarios,
        ])
        if code:
            reports = list((root / "pytest").rglob("phase64-host-failure.txt"))
            if reports:
                retained = Path(tempfile.mkdtemp(prefix="kalai-phase64-redacted-failure-")) / "summary.txt"
                retained.write_text(reports[0].read_text(encoding="utf-8"), encoding="utf-8")
                print(f"Retained redacted failure report at {retained}")
        engine.dispose()
        return int(code)


if __name__ == "__main__":
    raise SystemExit(main())
