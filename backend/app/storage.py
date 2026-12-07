from __future__ import annotations

import hashlib
import hmac
import uuid
from pathlib import Path, PurePosixPath
from typing import Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings


class StorageError(RuntimeError):
    pass


class StorageService(Protocol):
    backend: str

    def save_bytes(
        self, tenant_id: int, user_id: int, file_name: str, content: bytes, content_type: str
    ) -> tuple[str, str, int]: ...

    def read_bytes(self, tenant_id: int, user_id: int, object_key: str) -> bytes: ...

    def delete_object(self, tenant_id: int, user_id: int, object_key: str) -> None: ...

    def verify_checksum(self, content: bytes, expected_checksum: str) -> bool: ...


def _object_key(tenant_id: int, user_id: int, object_key: str) -> PurePosixPath:
    key = PurePosixPath(object_key.replace("\\", "/"))
    if key.is_absolute() or ".." in key.parts or len(key.parts) < 3:
        raise ValueError("Invalid object key")
    if key.parts[:2] != (f"tenant_{tenant_id}", f"user_{user_id}"):
        raise ValueError("Object key does not match its owner")
    return key


def _stored_name(file_name: str, content: bytes) -> tuple[str, str]:
    checksum = hashlib.sha256(content).hexdigest()
    safe_name = Path(file_name.replace("\\", "/")).name or "upload"
    return f"{checksum}_{uuid.uuid4().hex}_{safe_name}", checksum


class LocalStorageService:
    backend = "local"

    def __init__(self, base_path: str | None = None):
        self.base_path = Path(base_path or settings.STORAGE_PATH)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def save_bytes(
        self, tenant_id: int, user_id: int, file_name: str, content: bytes, content_type: str
    ) -> tuple[str, str, int]:
        name, checksum = _stored_name(file_name, content)
        target = self.base_path / f"tenant_{tenant_id}" / f"user_{user_id}" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return target.relative_to(self.base_path).as_posix(), checksum, len(content)

    def read_bytes(self, tenant_id: int, user_id: int, object_key: str) -> bytes:
        key = _object_key(tenant_id, user_id, object_key)
        base_path = self.base_path.resolve()
        file_path = base_path.joinpath(*key.parts).resolve()
        if not file_path.is_relative_to(base_path):
            raise ValueError("Invalid object key")
        if not file_path.exists():
            raise FileNotFoundError("File not found")
        if not file_path.is_file():
            raise ValueError("Target is not a file")
        return file_path.read_bytes()

    def delete_object(self, tenant_id: int, user_id: int, object_key: str) -> None:
        key = _object_key(tenant_id, user_id, object_key)
        base_path = self.base_path.resolve()
        file_path = base_path.joinpath(*key.parts).resolve()
        if not file_path.is_relative_to(base_path):
            raise ValueError("Invalid object key")
        if file_path.exists():
            file_path.unlink()

    def verify_checksum(self, content: bytes, expected_checksum: str) -> bool:
        digest = hashlib.sha256(content).hexdigest()
        return hmac.compare_digest(digest, expected_checksum)


class S3CompatibleStorageService:
    backend = "s3"

    def __init__(
        self,
        *,
        bucket: str | None = None,
        endpoint_url: str | None = None,
        region_name: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        client=None,
    ):
        self.bucket = bucket or settings.S3_BUCKET
        self.client = client if client is not None else boto3.client(
            "s3",
            endpoint_url=endpoint_url if endpoint_url is not None else settings.S3_ENDPOINT_URL,
            region_name=region_name or settings.S3_REGION,
            aws_access_key_id=access_key_id if access_key_id is not None else settings.S3_ACCESS_KEY_ID,
            aws_secret_access_key=(
                secret_access_key if secret_access_key is not None else settings.S3_SECRET_ACCESS_KEY
            ),
            config=Config(s3={"addressing_style": "path"}),
        )

    def save_bytes(
        self, tenant_id: int, user_id: int, file_name: str, content: bytes, content_type: str
    ) -> tuple[str, str, int]:
        name, checksum = _stored_name(file_name, content)
        key = f"tenant_{tenant_id}/user_{user_id}/{name}"
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=content,
                ContentType=content_type,
                Metadata={"sha256": checksum},
            )
        except (BotoCoreError, ClientError) as exc:
            raise StorageError("Object storage upload failed") from exc
        return key, checksum, len(content)

    def read_bytes(self, tenant_id: int, user_id: int, object_key: str) -> bytes:
        key = _object_key(tenant_id, user_id, object_key).as_posix()
        try:
            result = self.client.get_object(Bucket=self.bucket, Key=key)
            return result["Body"].read()
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code in {"NoSuchKey", "NotFound", "404"}:
                raise FileNotFoundError("File not found") from exc
            raise StorageError("Object storage download failed") from exc
        except BotoCoreError as exc:
            raise StorageError("Object storage download failed") from exc

    def delete_object(self, tenant_id: int, user_id: int, object_key: str) -> None:
        key = _object_key(tenant_id, user_id, object_key).as_posix()
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except (BotoCoreError, ClientError) as exc:
            raise StorageError("Object storage delete failed") from exc

    def verify_checksum(self, content: bytes, expected_checksum: str) -> bool:
        digest = hashlib.sha256(content).hexdigest()
        return hmac.compare_digest(digest, expected_checksum)


def create_storage_service(backend: str | None = None) -> StorageService:
    selected_backend = (backend or settings.STORAGE_BACKEND).lower()
    if selected_backend == "local":
        return LocalStorageService()
    if selected_backend in {"s3", "s3-compatible"}:
        return S3CompatibleStorageService()
    raise ValueError(f"Unsupported storage backend: {selected_backend}")


storage_service = create_storage_service()
