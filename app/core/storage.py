"""
app/core/storage.py

S3 service layer.  All S3 operations go through here — team members must NOT
import boto3 directly in route or business logic files.

Key design decisions:
  • Presigned POST (not PUT) is used for uploads so we can enforce
    content-length-range, preventing clients from uploading oversized files.
  • get_object_bytes / put_object are used server-side only (DICOM conversion,
    preview PNG storage).  Normal uploads/downloads bypass the backend via
    presigned URLs.
"""

import logging
import uuid

import boto3
from botocore.exceptions import ClientError

from app.config import settings

logger = logging.getLogger(__name__)

# ── S3 client (module-level singleton) ────────────────────────────────────────
_s3_client = None


def _get_client():
    """Lazily create the boto3 S3 client so tests can monkeypatch before import."""
    global _s3_client
    if _s3_client is None:
        _s3_client = boto3.client(
            "s3",
            region_name=settings.AWS_REGION,
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        )
    return _s3_client


# ── Key builders ──────────────────────────────────────────────────────────────

def build_upload_s3_key(case_id: uuid.UUID, upload_id: uuid.UUID, filename: str) -> str:
    """Return the canonical S3 key for a raw upload."""
    return f"cases/{case_id}/uploads/{upload_id}/{filename}"


def build_preview_s3_key(case_id: uuid.UUID, upload_id: uuid.UUID) -> str:
    """Return the canonical S3 key for a DICOM preview PNG."""
    return f"cases/{case_id}/uploads/{upload_id}/preview.png"


# ── Presigned URLs ────────────────────────────────────────────────────────────

def generate_presigned_put(
    s3_key: str,
    content_type: str,
    max_bytes: int = 52_428_800,  # 50 MB default
    expire_seconds: int | None = None,
) -> dict:
    """
    Generate a presigned POST form for direct browser-to-S3 upload.

    Returns a dict with keys 'url' and 'fields' that the frontend posts to.
    The content-length-range condition blocks files larger than max_bytes.
    """
    if expire_seconds is None:
        expire_seconds = settings.S3_PRESIGN_EXPIRE_SECONDS

    return _get_client().generate_presigned_post(
        Bucket=settings.S3_BUCKET_NAME,
        Key=s3_key,
        Fields={"Content-Type": content_type},
        Conditions=[
            {"Content-Type": content_type},
            ["content-length-range", 1, max_bytes],
        ],
        ExpiresIn=expire_seconds,
    )


def generate_presigned_get(
    s3_key: str,
    expire_seconds: int | None = None,
) -> str:
    """Return a presigned GET URL for downloading / displaying an object."""
    if expire_seconds is None:
        expire_seconds = settings.S3_PRESIGN_EXPIRE_SECONDS

    return _get_client().generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.S3_BUCKET_NAME, "Key": s3_key},
        ExpiresIn=expire_seconds,
    )


# ── Object operations ─────────────────────────────────────────────────────────

def check_object_exists(s3_key: str) -> bool:
    """Return True if the object exists in S3, False otherwise."""
    try:
        _get_client().head_object(Bucket=settings.S3_BUCKET_NAME, Key=s3_key)
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return False
        logger.exception("S3 head_object error for key=%s", s3_key)
        raise


def delete_object(s3_key: str) -> None:
    """Delete an object from S3.  No-op if the key does not exist."""
    _get_client().delete_object(Bucket=settings.S3_BUCKET_NAME, Key=s3_key)


def get_object_bytes(s3_key: str) -> bytes:
    """
    Download and return the raw bytes of an S3 object.
    Intended for server-side use only (e.g. DICOM → PNG conversion).
    """
    response = _get_client().get_object(Bucket=settings.S3_BUCKET_NAME, Key=s3_key)
    return response["Body"].read()


def put_object(s3_key: str, data: bytes, content_type: str) -> None:
    """
    Upload raw bytes to S3.
    Intended for server-side use only (e.g. storing a generated preview PNG).
    """
    _get_client().put_object(
        Bucket=settings.S3_BUCKET_NAME,
        Key=s3_key,
        Body=data,
        ContentType=content_type,
    )
