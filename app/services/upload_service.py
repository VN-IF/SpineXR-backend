"""
app/services/upload_service.py

Business logic for file uploads (presign → S3 → confirm flow).
Routes in api/v1/uploads.py must not contain business logic — call these
functions instead.

Ticket: BE-UPLOADS
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log as audit_log
from app.core.audit import ACTION_UPLOAD_CREATE, ACTION_UPLOAD_DELETE
from app.core.exceptions import bad_request, not_found
from app.core import storage
from app.models.upload import Upload

if TYPE_CHECKING:
    from app.models.case import Case
    from app.models.user import User
    from app.schemas.upload import PresignRequest, PresignResponse, UploadConfirmRequest


# Allowed file extensions and their MIME types
ALLOWED_FILE_TYPES: dict[str, str] = {
    ".dcm": "application/dicom",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}

EXT_TO_FILE_TYPE: dict[str, str] = {
    ".dcm": "dicom",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".png": "png",
}

MAX_BYTES = 52_428_800  # 50 MB


def _validate_filename(filename: str) -> str:
    """
    Return the lowercase extension or raise 400.
    """
    import os
    ext = os.path.splitext(filename)[-1].lower()
    if ext not in ALLOWED_FILE_TYPES:
        raise bad_request(
            f"File type '{ext}' is not allowed. Accepted: {list(ALLOWED_FILE_TYPES)}",
            error_code="INVALID_FILE_TYPE",
        )
    return ext


async def presign(
    db: AsyncSession,
    *,
    case: Case,
    user: User,
    filename: str,
) -> dict:
    """
    Validate the file type, create an Upload row with status=pending, generate
    a presigned POST form for direct browser-to-S3 upload, and return the
    upload metadata.

    Returns upload_id, presigned_url, fields, s3_key, expires_in.
    """
    MAX_UPLOADS_PER_CASE = 5
    count = await db.scalar(
        select(func.count()).select_from(Upload).where(
            Upload.case_id == case.id, Upload.deleted_at.is_(None)
        )
    )
    if count >= MAX_UPLOADS_PER_CASE:
        raise bad_request(
            f"Case already has {MAX_UPLOADS_PER_CASE} uploads. Delete one before adding more.",
            error_code="UPLOAD_LIMIT_REACHED",
        )

    ext = _validate_filename(filename)
    content_type = ALLOWED_FILE_TYPES[ext]
    file_type = EXT_TO_FILE_TYPE[ext]
    upload_id = uuid.uuid4()
    s3_key = storage.build_upload_s3_key(case.id, upload_id, filename)
    presigned = storage.generate_presigned_put(s3_key, content_type, max_bytes=MAX_BYTES)

    upload = Upload(
        id=upload_id,
        case_id=case.id,
        s3_key=s3_key,
        filename=filename,
        file_type=file_type,
        status="pending",
    )
    db.add(upload)
    await db.flush()
    await audit_log(db, ACTION_UPLOAD_CREATE, user_id=user.id, resource_id=upload.id)

    from app.config import settings
    return {
        "upload_id": upload_id,
        "presigned_url": presigned["url"],
        "fields": presigned["fields"],
        "s3_key": s3_key,
        "expires_in": settings.S3_PRESIGN_EXPIRE_SECONDS,
    }


async def confirm(
    db: AsyncSession,
    *,
    case: Case,
    user: User,
    upload_id: uuid.UUID,
) -> Upload:
    """
    Confirm that the client successfully uploaded the file to S3.

    Steps:
      1. Load the existing Upload row (created at presign time).
      2. Verify the object exists in S3.
      3. Set status to 'ready'.
    """
    upload = await db.scalar(
        select(Upload).where(
            Upload.id == upload_id, Upload.case_id == case.id, Upload.deleted_at.is_(None)
        )
    )
    if not upload:
        raise not_found("Upload")
    if not storage.check_object_exists(upload.s3_key):
        raise bad_request(
            "File was not found in S3. Upload may have failed.",
            error_code="S3_OBJECT_MISSING",
        )
    upload.status = "ready"
    await db.flush()
    return upload


async def list_uploads(
    db: AsyncSession,
    *,
    case_id: uuid.UUID,
) -> list[Upload]:
    """
    Return all uploads for a case (not deleted).
    """
    rows = await db.scalars(
        select(Upload)
        .where(Upload.case_id == case_id, Upload.deleted_at.is_(None))
        .order_by(Upload.uploaded_at.desc())
    )
    return list(rows)


async def get_or_404(
    db: AsyncSession,
    *,
    upload_id: uuid.UUID,
    case_id: uuid.UUID | None = None,
) -> Upload:
    """
    Load an Upload by id.  Optionally filter by case_id.  Raise 404 if not found.
    """
    q = select(Upload).where(Upload.id == upload_id, Upload.deleted_at.is_(None))
    if case_id is not None:
        q = q.where(Upload.case_id == case_id)
    upload = await db.scalar(q)
    if not upload:
        raise not_found("Upload")
    upload.preview_url = resolve_preview_url(upload)
    return upload


async def delete(
    db: AsyncSession,
    *,
    upload: Upload,
    user: User,
) -> None:
    """
    Soft-delete the upload (cascades to children via SoftDeleteMixin).
    """
    await upload.soft_delete(db)
    await db.flush()
    await audit_log(db, ACTION_UPLOAD_DELETE, user_id=user.id, resource_id=upload.id)


PREVIEW_TTL = 900  # 15 minutes


def resolve_preview_url(upload: Upload) -> str | None:
    """
    Return a presigned GET URL for viewing the upload, or None if not available.

    Rules:
      - jpeg/png: presigned GET of the original s3_key (no conversion needed).
      - dicom with preview: presigned GET of preview_s3_key (PNG converted by AI).
      - dicom without preview yet: None.
    """
    if upload.file_type in ("jpeg", "png"):
        return storage.generate_presigned_get(upload.s3_key, expire_seconds=PREVIEW_TTL)
    if upload.preview_s3_key:
        return storage.generate_presigned_get(upload.preview_s3_key, expire_seconds=PREVIEW_TTL)
    return None


async def get_preview_url(
    *,
    upload: Upload,
) -> str:
    """
    Return the presigned preview URL for an upload.
    Raises 404 if the preview is not available (dicom without preview_s3_key).
    """
    url = resolve_preview_url(upload)
    if url is None:
        raise not_found("Preview not available")
    return url
