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

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log as audit_log
from app.core.audit import ACTION_UPLOAD_CREATE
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

MAX_BYTES = 52_428_800  # 50 MB


def _validate_filename(filename: str) -> str:
    """
    Return the lowercase extension or raise 400.

    TODO (BE-UPLOADS):
        import os
        ext = os.path.splitext(filename)[-1].lower()
        if ext not in ALLOWED_FILE_TYPES:
            raise bad_request(
                f"File type '{ext}' is not allowed. Accepted: {list(ALLOWED_FILE_TYPES)}",
                error_code="INVALID_FILE_TYPE",
            )
        return ext
    """
    raise NotImplementedError


async def presign(
    *,
    case: Case,
    filename: str,
    content_type: str,
) -> dict:
    """
    Generate a presigned POST form for direct browser-to-S3 upload.

    Returns the dict from storage.generate_presigned_put() which contains
    'url' and 'fields' keys that the frontend will POST to directly.

    Note: this function does NOT write to the database. The Upload row is
    created in confirm() after the client confirms the file was uploaded.

    TODO (BE-UPLOADS):
        _validate_filename(filename)
        upload_id = uuid.uuid4()
        s3_key = storage.build_upload_s3_key(case.id, upload_id, filename)
        presigned = storage.generate_presigned_put(
            s3_key, content_type, max_bytes=MAX_BYTES
        )
        # Return upload_id to the client so it can pass it back in /confirm.
        return {"upload_id": upload_id, "s3_key": s3_key, **presigned}
    """
    raise NotImplementedError


async def confirm(
    db: AsyncSession,
    *,
    case: Case,
    user: User,
    upload_id: uuid.UUID,
    s3_key: str,
    filename: str,
    file_type: str,
) -> Upload:
    """
    Confirm that the client successfully uploaded the file to S3.

    Steps:
      1. Verify the object exists in S3 (check_object_exists).
      2. Create the Upload row in the database.
      3. Write an audit log entry.

    TODO (BE-UPLOADS):
        if not storage.check_object_exists(s3_key):
            raise bad_request("File was not found in S3. Upload may have failed.",
                              error_code="S3_OBJECT_MISSING")
        upload = Upload(
            id=upload_id,
            case_id=case.id,
            s3_key=s3_key,
            filename=filename,
            file_type=file_type,
        )
        db.add(upload)
        await db.flush()
        await audit_log(db, ACTION_UPLOAD_CREATE, user_id=user.id, resource_id=upload.id)
        return upload
    """
    raise NotImplementedError


async def list_uploads(
    db: AsyncSession,
    *,
    case_id: uuid.UUID,
) -> list[Upload]:
    """
    Return all uploads for a case (not deleted).

    TODO (BE-UPLOADS):
        rows = await db.scalars(
            select(Upload)
            .where(Upload.case_id == case_id)
            .order_by(Upload.uploaded_at.desc())
        )
        return list(rows)
    """
    raise NotImplementedError


async def get_or_404(
    db: AsyncSession,
    *,
    upload_id: uuid.UUID,
    case_id: uuid.UUID,
) -> Upload:
    """
    Load an Upload by id within a case.  Raise 404 if not found.

    TODO (BE-UPLOADS):
        upload = await db.scalar(
            select(Upload).where(Upload.id == upload_id, Upload.case_id == case_id)
        )
        if not upload:
            raise not_found("Upload")
        return upload
    """
    raise NotImplementedError


async def delete(
    db: AsyncSession,
    *,
    upload: Upload,
) -> None:
    """
    Delete the upload from both S3 and the database.

    TODO (BE-UPLOADS):
        storage.delete_object(upload.s3_key)
        if upload.preview_s3_key:
            storage.delete_object(upload.preview_s3_key)
        await db.delete(upload)
        await db.flush()
    """
    raise NotImplementedError


PREVIEW_TTL = 900  # 15 minutes


def resolve_preview_url(upload: Upload) -> str | None:
    """
    Return a presigned GET URL for viewing the upload, or None if not available.

    Rules:
      - JPEG/PNG: presigned GET of the original s3_key (no conversion needed).
      - DICOM with preview: presigned GET of preview_s3_key (PNG converted by AI).
      - DICOM without preview yet: None.
    """
    if upload.file_type in (".jpg", ".jpeg", ".png"):
        return storage.generate_presigned_get(upload.s3_key, expire_seconds=PREVIEW_TTL)
    if upload.preview_s3_key:
        return storage.generate_presigned_get(upload.preview_s3_key, expire_seconds=PREVIEW_TTL)
    return None


async def get_by_id_or_404(
    db: AsyncSession,
    *,
    upload_id: uuid.UUID,
) -> Upload:
    """
    Load an Upload by id only (no case_id check).  Raise 404 if not found.
    Used by direct-access endpoints such as GET /v1/uploads/{id}.
    """
    upload = await db.get(Upload, upload_id)
    if not upload:
        raise not_found("Upload")
    return upload
