"""Object storage: S3-compatible (MinIO, R2, S3) or a local folder for development."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import re
import shutil
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from app.config import settings

logger = logging.getLogger(__name__)

_client_lock = threading.Lock()


def _client() -> Any:
    """The one S3 client. It is safe to share between threads, but not to build in two at once."""
    with _client_lock:
        return _build_client()


@lru_cache(maxsize=1)
def _build_client() -> Any:
    # Building it takes about a second of CPU, and local development never needs it.
    import boto3
    from botocore.client import Config

    return boto3.client(
        "s3",
        endpoint_url=settings.AWS_ENDPOINT_URL_S3 or None,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name=settings.AWS_REGION,
        config=Config(
            signature_version="s3v4", connect_timeout=5, read_timeout=20,
            retries={"mode": "standard", "max_attempts": 2},
        ),
    )


def _ensure_bucket() -> None:
    """Create the bucket on a fresh MinIO. In production it already exists."""
    c = _client()
    try:
        c.head_bucket(Bucket=settings.AWS_S3_BUCKET)
    except Exception:
        try:
            c.create_bucket(Bucket=settings.AWS_S3_BUCKET)
            logger.info("Created bucket %s", settings.AWS_S3_BUCKET)
        except Exception as exc:
            logger.warning("Bucket create skipped: %s", exc)


def local_path(key: str) -> Path:
    """Resolve a key inside the local storage folder, refusing to leave it."""
    root = Path(settings.LOCAL_STORAGE_DIR).resolve()
    path = (root / key).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Invalid storage key")
    return path


def sign_local(key: str, expires: int, name: str = "") -> str:
    """Sign a local link. `name` is what the file is saved as, when the link carries one."""
    # The name is quoted and goes first, so no key can be made to read like another key plus a name.
    message = f"named-file:{quote(name, safe='')}:{expires}:{key}" if name else f"file:{key}:{expires}"
    return hmac.new(settings.JWT_SECRET_KEY.encode(), message.encode(), hashlib.sha256).hexdigest()


def _download_name(filename: str) -> str:
    """A name that cannot break out of the quotes in a Content-Disposition header."""
    return re.sub(r"[^A-Za-z0-9._ -]+", "_", filename).strip(" .") or "file"


def _put(key: str, body: bytes, content_type: str | None) -> None:
    if settings.STORAGE_BACKEND == "local":
        path = local_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return
    if settings.ENVIRONMENT != "production":
        _ensure_bucket()
    put_kwargs: dict[str, Any] = {"Bucket": settings.AWS_S3_BUCKET, "Key": key, "Body": body}
    if content_type:
        put_kwargs["ContentType"] = content_type
    if settings.DEPLOYMENT_PROFILE == "production":
        put_kwargs["ServerSideEncryption"] = "AES256"
    _client().put_object(**put_kwargs)


async def upload_bytes(
    body: bytes,
    filename: str,
    workspace_id: uuid.UUID,
    *,
    prefix: str = "datasets",
    content_type: str | None = None,
) -> str:
    """Upload bytes and return the object key.

    Layout: workspaces/{workspace_id}/{prefix}/{uuid4}/{filename}
    Use prefix='reports' for PDF artifacts, default 'datasets' for source files.
    """
    # Only the last path segment is kept: a browser-supplied name is untrusted.
    safe_name = filename.replace("\\", "/").rsplit("/", 1)[-1] or "file"
    key = f"workspaces/{workspace_id}/{prefix}/{uuid.uuid4()}/{safe_name}"
    await asyncio.to_thread(_put, key, body, content_type)
    return key


async def download_to(key: str, path: str) -> None:
    """Copy an object to a file, without holding all of it in memory."""

    def _copy() -> None:
        if settings.STORAGE_BACKEND == "local":
            shutil.copyfile(local_path(key), path)
            return
        body = _client().get_object(Bucket=settings.AWS_S3_BUCKET, Key=key)["Body"]
        with open(path, "wb") as f:
            for chunk in body.iter_chunks(1 << 20):
                f.write(chunk)

    await asyncio.to_thread(_copy)


async def delete_object(key: str) -> None:
    if settings.STORAGE_BACKEND == "local":
        await asyncio.to_thread(local_path(key).unlink, missing_ok=True)
        return
    await asyncio.to_thread(
        lambda: _client().delete_object(Bucket=settings.AWS_S3_BUCKET, Key=key)
    )


async def presigned_url(key: str, expires_in: int = 3600, filename: str | None = None) -> str:
    """A link to the object. With `filename`, opening it saves a file of that name."""
    name = _download_name(filename) if filename else ""
    if settings.STORAGE_BACKEND == "local":
        expires = int(time.time()) + expires_in
        query = {"expires": expires, "sig": sign_local(key, expires, name)} | ({"name": name} if name else {})
        return f"{settings.API_PUBLIC_URL.rstrip('/')}/local-files/{quote(key)}?{urlencode(query)}"
    params = {"Bucket": settings.AWS_S3_BUCKET, "Key": key}
    if name:
        params["ResponseContentDisposition"] = f'attachment; filename="{name}"'

    def _sign() -> str:
        return _client().generate_presigned_url("get_object", Params=params, ExpiresIn=expires_in)

    return await asyncio.to_thread(_sign)
