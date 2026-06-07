"""
app/api/v1/uploads.py

─────────────────────────────────────────────────────────────────────────────
Endpoints implemented:
    POST   /v1/cases/{case_id}/uploads/presign          – get presigned POST URL for S3
    POST   /v1/cases/{case_id}/uploads/confirm          – confirm upload completed, trigger inference
    GET    /v1/cases/{case_id}/uploads                  – list uploads for a case
    GET    /v1/uploads/{upload_id}                      – get single upload detail + resolved preview_url
    GET    /v1/uploads/{upload_id}/preview-url          – refresh presigned preview URL
    DELETE /v1/cases/{case_id}/uploads/{upload_id}      – delete upload (S3 + DB)

Route responsibilities (do NOT put business logic here):
    1. Parse and validate request (FastAPI handles this via schemas)
    2. Call the appropriate service function
    3. Return the response schema

Service functions called (app/services/upload_service.py):
    upload_service.presign(db, case=case, user=current_user, filename=body.filename)
    upload_service.confirm(db, case=case, user=current_user, upload_id=body.upload_id)
    upload_service.list_uploads(db, case_id=case.id)
    upload_service.get_or_404(db, upload_id=upload_id)
    upload_service.get_or_404(db, upload_id=upload_id, case_id=case.id)  # used in delete
    upload_service.resolve_preview_url(upload)                            # sets upload.preview_url in-place
    upload_service.get_preview_url(upload=upload)                         # returns fresh presigned URL string
    upload_service.delete(db, upload=upload, user=current_user)

    # Load and authorise the parent case first:
    case_service.get_or_404(db, case_id=case_id, user=current_user)

    # Dispatch AI inference after confirm:
    inference_service.trigger(db, upload=upload, user=current_user, callback_base_url=callback_base_url)

Schemas in app/schemas/upload.py:
    PresignRequest       – filename
    PresignResponse      – upload_id, url, fields (presigned POST form data)
    UploadConfirmRequest – upload_id
    UploadOut            – id, case_id, s3_key, filename, file_type, status, uploaded_at, preview_url
    PreviewUrlResponse   – preview_url, expires_in

Rate limiting:
    @limiter.limit(UPLOAD_LIMIT) applied on /presign.
    The route must accept `request: Request` as first param when using the decorator.

Dependencies imported:
    from app.api.deps          import get_current_active_user
    from app.db.session        import get_db
    from app.core.ratelimit    import limiter, UPLOAD_LIMIT
"""

import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.config import settings
from app.core.ratelimit import UPLOAD_LIMIT, get_upload_rate_limit_key, limiter
from app.db.session import get_db
from app.models.user import User
from app.schemas.upload import (
    PresignRequest,
    PresignResponse,
    PreviewUrlResponse,
    UploadConfirmRequest,
    UploadOut,
)
from app.services import case_service, inference_service, upload_service

router = APIRouter(prefix="/cases", tags=["uploads"])
uploads_router = APIRouter(prefix="/uploads", tags=["uploads"])


@router.post(
    "/{case_id}/uploads/presign",
    response_model=PresignResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(UPLOAD_LIMIT, key_func=get_upload_rate_limit_key)
async def presign_upload(
    request: Request,
    case_id: uuid.UUID,
    body: PresignRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    case = await case_service.get_or_404(db, case_id=case_id, user=current_user)
    result = await upload_service.presign(
        db,
        case=case,
        user=current_user,
        filename=body.filename,
    )
    return result


@router.post(
    "/{case_id}/uploads/confirm",
    response_model=UploadOut,
    status_code=status.HTTP_200_OK,
)
async def confirm_upload(
    request: Request,
    case_id: uuid.UUID,
    body: UploadConfirmRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    case = await case_service.get_or_404(db, case_id=case_id, user=current_user)
    upload = await upload_service.confirm(
        db,
        case=case,
        user=current_user,
        upload_id=body.upload_id,
    )
    callback_base_url = (
        settings.BACKEND_PUBLIC_URL or str(request.base_url)
    ).rstrip("/")
    run = await inference_service.trigger(
        db, upload=upload, user=current_user, callback_base_url=callback_base_url
    )
    upload.latest_run = run
    return upload


@router.get("/{case_id}/uploads", response_model=list[UploadOut])
async def list_uploads(
    case_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    case = await case_service.get_or_404(db, case_id=case_id, user=current_user)
    uploads = await upload_service.list_uploads(db, case_id=case.id)
    return uploads


@uploads_router.get("/{upload_id}", response_model=UploadOut)
async def get_upload(
    upload_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    upload = await upload_service.get_or_404(db, upload_id=upload_id)
    await case_service.get_or_404(db, case_id=upload.case_id, user=current_user)
    return upload


@uploads_router.get("/{upload_id}/preview-url", response_model=PreviewUrlResponse)
async def refresh_preview_url(
    upload_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    upload = await upload_service.get_or_404(db, upload_id=upload_id)
    await case_service.get_or_404(db, case_id=upload.case_id, user=current_user)
    preview_url = await upload_service.get_preview_url(upload=upload)
    return PreviewUrlResponse(preview_url=preview_url, expires_in=upload_service.PREVIEW_TTL)


@router.delete(
    "/{case_id}/uploads/{upload_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_upload(
    case_id: uuid.UUID,
    upload_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    case = await case_service.get_or_404(db, case_id=case_id, user=current_user)
    upload = await upload_service.get_or_404(db, upload_id=upload_id, case_id=case.id)
    await upload_service.delete(db, upload=upload, user=current_user)
