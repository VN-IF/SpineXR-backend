"""
app/api/v1/uploads.py

Ticket: BE-UPLOADS  (assigned to: TBD)
─────────────────────────────────────────────────────────────────────────────
Endpoints to implement:
    POST  /v1/cases/{case_id}/uploads/presign   – get presigned POST URL for S3
    POST  /v1/cases/{case_id}/uploads/confirm   – confirm upload completed, create DB row
    GET   /v1/cases/{case_id}/uploads           – list uploads for a case
    GET   /v1/cases/{case_id}/uploads/{id}      – get single upload + presigned GET URL
    DELETE /v1/cases/{case_id}/uploads/{id}     – delete upload (S3 + DB)

Route responsibilities (do NOT put business logic here):
    1. Parse and validate request (FastAPI handles this via schemas)
    2. Call the appropriate service function
    3. Return the response schema

Service functions to call (app/services/upload_service.py):
    upload_service.presign(case=case, filename=body.filename, content_type=body.content_type)
    upload_service.confirm(db, case=case, user=current_user, upload_id=..., s3_key=..., ...)
    upload_service.list_uploads(db, case_id=case_id)
    upload_service.get_or_404(db, upload_id=id, case_id=case_id)
    upload_service.delete(db, upload=upload)

    # Also needed to load and authorise the parent case first:
    case_service.get_or_404(db, case_id=case_id, user=current_user)

Schemas to create in app/schemas/upload.py:
    PresignRequest   – filename, content_type
    PresignResponse  – upload_id, url, fields (presigned POST form data)
    UploadConfirmRequest – upload_id, s3_key, filename, file_type
    UploadOut        – id, case_id, s3_key, filename, file_type, status, uploaded_at
                       + presigned_get_url (generated on the fly, not stored)

Rate limiting:
    Apply @limiter.limit(UPLOAD_LIMIT) on /presign.
    The route must accept `request: Request` as first param when using the decorator.

Dependencies to import:
    from app.api.deps          import get_current_active_user
    from app.db.session        import get_db
    from app.core.ratelimit    import limiter, UPLOAD_LIMIT
    from app.core.storage      import generate_presigned_get
"""

from fastapi import APIRouter

router = APIRouter(prefix="/cases", tags=["uploads"])

# TODO: implement endpoints (ticket BE-UPLOADS)
