"""Minimal object-storage adapter supporting local filesystem (default) and one S3-compatible provider.

Uses server-generated storage keys, strict traversal validation, atomic local writes,
and private-only object storage with zero credentials or public URLs exposed.
"""

from __future__ import annotations

import os
import re
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOCAL_DIR = PROJECT_ROOT / "data" / "library_files"

_SAFE_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


def get_storage_backend() -> str:
    """Resolve and validate configured storage backend ('local' or 's3')."""
    raw = (os.getenv("CONTEXT_WAR_STORAGE_BACKEND") or "local").strip().lower()
    if raw not in {"local", "s3"}:
        raise ValueError(
            f"Unsupported CONTEXT_WAR_STORAGE_BACKEND={raw!r}. Use 'local' or 's3'."
        )
    return raw


def validate_storage_key(key: str) -> str:
    """Reject empty, absolute, backslash, null-byte, or path-traversal keys."""
    if not key or "\x00" in key or "\\" in key or key.startswith("/"):
        raise ValueError("Invalid storage key.")
    parts = key.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("Storage key contains unsafe path segment.")
    if not _SAFE_KEY_RE.match(key):
        raise ValueError("Storage key contains disallowed characters.")
    return key


def generate_storage_key(owner_id: int, extension: str) -> str:
    """Generate a server-controlled object key isolated by owner ID."""
    ext = extension.strip().lower()
    if ext and not ext.startswith("."):
        ext = f".{ext}"
    if ext and not re.match(r"^\.[a-z0-9]{1,8}$", ext):
        raise ValueError("Invalid file extension.")
    return validate_storage_key(f"user_{int(owner_id)}/{uuid.uuid4().hex}{ext}")


class ObjectStorageAdapter(ABC):
    backend_name: str

    @abstractmethod
    def put_object(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        """Persist raw bytes under validated key and return the stored key."""

    @abstractmethod
    def get_object(self, key: str) -> bytes:
        """Read raw bytes for key; raise FileNotFoundError if absent."""

    @abstractmethod
    def delete_object(self, key: str) -> None:
        """Remove object if present (idempotent)."""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Return True if object exists."""


class LocalDiskStorageAdapter(ObjectStorageAdapter):
    """Atomic local filesystem storage preserving existing data/library_files layout."""

    backend_name = "local"

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        env_dir = (os.getenv("CONTEXT_WAR_LIBRARY_DIR") or "").strip()
        if base_dir is not None:
            resolved = Path(base_dir).resolve()
        elif env_dir:
            p = Path(env_dir).expanduser()
            resolved = p.resolve() if p.is_absolute() else (PROJECT_ROOT / p).resolve()
        else:
            resolved = DEFAULT_LOCAL_DIR.resolve()
        self._base_dir = resolved

    def _resolve_safe_path(self, key: str) -> Path:
        clean = validate_storage_key(key)
        target = (self._base_dir / clean).resolve()
        if not str(target).startswith(str(self._base_dir) + os.sep):
            raise ValueError("Storage path escapes configured root directory.")
        return target

    def put_object(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        del content_type
        target = self._resolve_safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.tmp")
        try:
            tmp.write_bytes(data)
            os.replace(str(tmp), str(target))
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        return key

    def get_object(self, key: str) -> bytes:
        target = self._resolve_safe_path(key)
        if not target.is_file():
            raise FileNotFoundError("Stored document not found.")
        return target.read_bytes()

    def delete_object(self, key: str) -> None:
        target = self._resolve_safe_path(key)
        target.unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self._resolve_safe_path(key).is_file()


class S3ObjectStorageAdapter(ObjectStorageAdapter):
    """Single S3-compatible private object-storage adapter (R2 / S3 / B2 / MinIO)."""

    backend_name = "s3"

    def __init__(
        self,
        bucket: Optional[str] = None,
        endpoint_url: Optional[str] = None,
        region: Optional[str] = None,
        access_key_id: Optional[str] = None,
        secret_access_key: Optional[str] = None,
        client: Any = None,
    ) -> None:
        resolved_bucket = (bucket if bucket is not None else os.getenv("S3_BUCKET") or "").strip()
        if not resolved_bucket:
            raise ValueError("S3_BUCKET is required when CONTEXT_WAR_STORAGE_BACKEND=s3.")
        self._bucket = resolved_bucket
        self._endpoint_url = (endpoint_url if endpoint_url is not None else os.getenv("S3_ENDPOINT_URL") or "").strip() or None
        self._region = (region if region is not None else os.getenv("S3_REGION") or "auto").strip()
        self._access_key_id = (access_key_id if access_key_id is not None else os.getenv("S3_ACCESS_KEY_ID") or "").strip() or None
        self._secret_access_key = (secret_access_key if secret_access_key is not None else os.getenv("S3_SECRET_ACCESS_KEY") or "").strip() or None
        self._client = client

    def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            import boto3
        except ImportError as exc:
            raise RuntimeError("S3 storage backend requires boto3 to be installed.") from exc
        kwargs: dict[str, Any] = {"region_name": self._region}
        if self._endpoint_url:
            kwargs["endpoint_url"] = self._endpoint_url
        if self._access_key_id and self._secret_access_key:
            kwargs["aws_access_key_id"] = self._access_key_id
            kwargs["aws_secret_access_key"] = self._secret_access_key
        self._client = boto3.client("s3", **kwargs)
        return self._client

    def put_object(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        clean = validate_storage_key(key)
        self._ensure_client().put_object(
            Bucket=self._bucket,
            Key=clean,
            Body=data,
            ContentType=content_type,
        )
        return clean

    def get_object(self, key: str) -> bytes:
        clean = validate_storage_key(key)
        resp = self._ensure_client().get_object(Bucket=self._bucket, Key=clean)
        body = resp["Body"].read()
        return bytes(body)

    def delete_object(self, key: str) -> None:
        clean = validate_storage_key(key)
        self._ensure_client().delete_object(Bucket=self._bucket, Key=clean)

    def exists(self, key: str) -> bool:
        clean = validate_storage_key(key)
        try:
            self._ensure_client().head_object(Bucket=self._bucket, Key=clean)
            return True
        except Exception:
            return False


def get_object_storage_adapter() -> ObjectStorageAdapter:
    """Instantiate the configured ObjectStorageAdapter based on environment variables."""
    backend = get_storage_backend()
    if backend == "s3":
        return S3ObjectStorageAdapter()
    return LocalDiskStorageAdapter()
