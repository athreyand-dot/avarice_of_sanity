import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from jose import jwt

from app.config import settings


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    iterations = 200_000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, hashed_password: str) -> bool:
    try:
        algorithm, iterations, salt, digest = hashed_password.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        calculated = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(calculated.hex(), digest)
    except ValueError:
        # Support credentials created by the original Phase 1 password format.
        legacy_salt = settings.SECRET_KEY.encode("utf-8")[:16]
        legacy_digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), legacy_salt, 200_000).hex()
        return hmac.compare_digest(legacy_digest, hashed_password)


def create_access_token(subject: str, expires_delta: timedelta | None = None, *, jti: str | None = None) -> str:
    if expires_delta is None:
        expires_delta = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    now = datetime.now(timezone.utc)
    token_jti = jti or str(uuid.uuid4())
    payload = {"sub": subject, "exp": now + expires_delta, "iat": now, "jti": token_jti}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])


def create_token_jti() -> str:
    return str(uuid.uuid4())
