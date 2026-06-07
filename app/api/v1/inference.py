"""
app/api/v1/inference.py

Ticket: BE-09
─────────────────────────────────────────────────────────────────────────────
Endpoints to implement:
    GET   /v1/uploads/{upload_id}/runs          – list all runs for an upload
    GET   /v1/runs/{run_id}                     – get run detail + result_json
    POST  /v1/runs/{run_id}/retry               – re-dispatch (only if failed/rejected)
    POST  /v1/runs/{run_id}/accept              – doctor accepts result (completed → accepted)
    POST  /v1/runs/{run_id}/reject              – doctor rejects result (completed → rejected)

Route responsibilities (do NOT put business logic here):
    1. Parse and validate request (FastAPI handles this via schemas).
    2. Call the appropriate service function.
    3. Return the response schema.

Service functions to call (app/services/inference_service.py):
    inference_service.list_runs(db, upload_id=upload_id)
    inference_service.get_or_404(db, run_id=run_id, user=current_user)
    inference_service.retry(db, run=run, user=current_user, callback_base_url=...)
    inference_service.accept(db, run=run, user=current_user)
    inference_service.reject(db, run=run, user=current_user)

    # Also needed to authorize the parent upload + case:
    upload_service.get_or_404(db, upload_id=upload_id)
    case_service.get_or_404(db, case_id=upload.case_id, user=current_user)

Schemas (app/schemas/inference.py):
    InferenceRunOut – id, upload_id, status, result_json, error_message,
                      started_at, completed_at, created_at

callback_base_url for retry/trigger:
    Pull from settings.BACKEND_BASE_URL or reconstruct from the Request object.

Dependencies to import:
    from app.api.deps   import get_current_active_user
    from app.db.session import get_db
"""

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.config import settings
from app.core.audit import ACTION_RESULT_VIEW
from app.core.audit import log as audit_log
from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.user import User
from app.schemas.inference import InferenceRunOut
from app.services import case_service, inference_service, upload_service

router = APIRouter(tags=["inference"])

# Authorization order across routes below: run → upload → case ownership.
# Forced by data dependency (need run.upload_id to load upload, upload.case_id
# to check case). All writes/side-effects must happen after the case check.


@router.get("/uploads/{upload_id}/runs", response_model=list[InferenceRunOut])
async def list_runs_for_upload(
    upload_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    upload = await upload_service.get_or_404(db, upload_id=upload_id)
    await case_service.get_or_404(db, case_id=upload.case_id, user=current_user)
    return await inference_service.list_runs(db, upload_id=upload_id)


@router.get("/runs/{run_id}", response_model=InferenceRunOut)
async def get_run(
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    run = await inference_service.get_or_404(db, run_id=run_id, user=current_user)
    upload = await upload_service.get_or_404(db, upload_id=run.upload_id)
    await case_service.get_or_404(db, case_id=upload.case_id, user=current_user)

    # Log result.view only on the first view per user per run (BE-10).
    if run.status == "completed":
        already_viewed = await db.scalar(
            select(AuditLog.id)
            .where(
                AuditLog.action == ACTION_RESULT_VIEW,
                AuditLog.resource_id == run.id,
                AuditLog.user_id == current_user.id,
            )
            .limit(1)
        )
        if not already_viewed:
            await audit_log(db, ACTION_RESULT_VIEW, user_id=current_user.id, resource_id=run.id)

    return run


@router.post("/runs/{run_id}/retry", response_model=InferenceRunOut, status_code=202)
async def retry_run(
    request: Request,
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    run = await inference_service.get_or_404(db, run_id=run_id, user=current_user)
    upload = await upload_service.get_or_404(db, upload_id=run.upload_id)
    await case_service.get_or_404(db, case_id=upload.case_id, user=current_user)
    callback_base_url = (
        settings.BACKEND_PUBLIC_URL or str(request.base_url)
    ).rstrip("/")
    return await inference_service.retry(
        db, run=run, user=current_user, callback_base_url=callback_base_url
    )


@router.post("/runs/{run_id}/accept", response_model=InferenceRunOut)
async def accept_run(
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    run = await inference_service.get_or_404(db, run_id=run_id, user=current_user)
    upload = await upload_service.get_or_404(db, upload_id=run.upload_id)
    await case_service.get_or_404(db, case_id=upload.case_id, user=current_user)
    return await inference_service.accept(db, run=run, user=current_user)


@router.post("/runs/{run_id}/reject", response_model=InferenceRunOut)
async def reject_run(
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    run = await inference_service.get_or_404(db, run_id=run_id, user=current_user)
    upload = await upload_service.get_or_404(db, upload_id=run.upload_id)
    await case_service.get_or_404(db, case_id=upload.case_id, user=current_user)
    return await inference_service.reject(db, run=run, user=current_user)
