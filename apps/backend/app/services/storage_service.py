"""S3/MinIO/R2 — all S3-compatible via boto3 endpoint_url."""
from __future__ import annotations

import logging
import uuid
from typing import Any

import boto3
from botocore.client import Config

from app.config import settings

logger = logging.getLogger(__name__)


def _client() -> Any:
    return boto3.client(
        "s3",
        endpoint_url=settings.AWS_ENDPOINT_URL_S3 or None,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name=settings.AWS_REGION,
        config=Config(signature_version="s3v4"),
    )


def _ensure_bucket() -> None:
    c = _client()
    try:
        c.head_bucket(Bucket=settings.AWS_S3_BUCKET)
    except Exception:
        try:
            c.create_bucket(Bucket=settings.AWS_S3_BUCKET)
            logger.info("Created bucket %s", settings.AWS_S3_BUCKET)
        except Exception as exc:
            logger.warning("Bucket create skipped: %s", exc)


async def upload_bytes(
    body: bytes,
    filename: str,
    workspace_id: uuid.UUID,
    *,
    prefix: str = "datasets",
    content_type: str | None = None,
) -> str:
    """Upload bytes to object storage. Returns the S3 object key.

    Layout: workspaces/{workspace_id}/{prefix}/{uuid4}/{filename}
    Use prefix='reports' for PDF artifacts, default 'datasets' for source files.
    """
    _ensure_bucket()
    key = f"workspaces/{workspace_id}/{prefix}/{uuid.uuid4()}/{filename}"
    put_kwargs: dict[str, Any] = {
        "Bucket": settings.AWS_S3_BUCKET,
        "Key": key,
        "Body": body,
    }
    if content_type:
        put_kwargs["ContentType"] = content_type
    if settings.DEPLOYMENT_PROFILE == "production":
        put_kwargs["ServerSideEncryption"] = "AES256"
    _client().put_object(**put_kwargs)
    return key


async def download_bytes(key: str) -> bytes:
    res = _client().get_object(Bucket=settings.AWS_S3_BUCKET, Key=key)
    return res["Body"].read()


async def delete_object(key: str) -> None:
    _client().delete_object(Bucket=settings.AWS_S3_BUCKET, Key=key)


async def presigned_url(key: str, expires_in: int = 3600) -> str:
    return _client().generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.AWS_S3_BUCKET, "Key": key},
        ExpiresIn=expires_in,
    )
