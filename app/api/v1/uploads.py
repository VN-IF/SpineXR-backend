"""
app/api/v1/uploads.py

Ticket: BE-UPLOADS  (assigned to: TBD)
─────────────────────────────────────────────────────────────────────────────
Endpoints implemented:
    POST  /v1/cases/{case_id}/uploads/presign   – get presigned POST URL for S3
    POST  /v1/cases/{case_id}/uploads/confirm   – confirm upload completed, create DB row
    GET   /v1/cases/{case_id}/uploads           – list uploads for a case
    GET   /v1/uploads/{id}                      – get single upload detail + status
    DELETE /v1/cases/{case_id}/uploads/{id}     – delete upload (S3 + DB)

Route responsibilities (do NOT put business logic here):
    1. Parse and validate request (FastAPI handles this via schemas)
    2. Call the appropriate service function
    3. Return the response schema

Service functions to call (app/services/upload_service.py):
    upload_service.presign(case=case, filename=body.filename, content_type=body.content_type)
    upload_service.confirm(db, case=case, user=current_user, upload_id=...)
    upload_service.list_uploads(db, case_id=case_id)
    upload_service.get_or_404(db, upload_id=id)
    upload_service.delete(db, upload=upload)

    # Also needed to load and authorise the parent case first:
    case_service.get_or_404(db, case_id=case_id, user=current_user)

Schemas to create in app/schemas/upload.py:
    PresignRequest   – filename, content_type
    PresignResponse  – upload_id, url, fields (presigned POST form data)
    UploadConfirmRequest – upload_id, s3_key, filename, file_type
    UploadOut        – id, case_id, s3_key, filename, file_type, status, uploaded_at, preview_url

Rate limiting:
    Apply @limiter.limit(UPLOAD_LIMIT) on /presign.
    The route must accept `request: Request` as first param when using the decorator.

Dependencies to import:
    from app.api.deps          import get_current_active_user
    from app.db.session        import get_db
    from app.core.ratelimit    import limiter, UPLOAD_LIMIT
    from app.core.storage      import generate_presigned_get
"""

import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.ratelimit import limiter, UPLOAD_LIMIT
from app.db.session import get_db
from app.models.user import User
from app.schemas.upload import PresignRequest, PresignResponse, UploadConfirmRequest, UploadOut, PreviewUrlResponse
from app.schemas.inference import InferenceRunOut
from app.services import case_service, inference_service, upload_service

router = APIRouter(prefix="/cases", tags=["uploads"])
uploads_router = APIRouter(prefix="/uploads", tags=["uploads"])


@router.post(
    "/{case_id}/uploads/presign",
    response_model=PresignResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(UPLOAD_LIMIT)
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
    await inference_service.trigger(db, upload=upload, user=current_user)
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
    upload.preview_url = upload_service.resolve_preview_url(upload)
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

@uploads_router.get("/{upload_id}/runs", response_model=list[InferenceRunOut])
async def list_inference_runs_for_upload(
    upload_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    upload = await upload_service.get_or_404(db, upload_id=upload_id)
    await case_service.get_or_404(db, case_id=upload.case_id, user=current_user)
    runs = await inference_service.list_runs(db, upload_id=upload.id)
    return runs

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
