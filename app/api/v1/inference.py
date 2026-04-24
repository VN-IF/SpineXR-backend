"""
app/api/v1/inference.py

Ticket: BE-INFERENCE  (assigned to: TBD)
─────────────────────────────────────────────────────────────────────────────
Endpoints to implement:
    POST  /v1/uploads/{upload_id}/infer         – manually trigger inference run
    GET   /v1/uploads/{upload_id}/infer/latest  – poll latest run status + result
    GET   /v1/inference/{run_id}                – get specific run detail

Route responsibilities (do NOT put business logic here):
    1. Parse and validate request (FastAPI handles this via schemas)
    2. Call the appropriate service function
    3. Return the response schema

Service functions to call (app/services/inference_service.py):
    inference_service.trigger(db, upload=upload, user=current_user)
    inference_service.get_latest(db, upload_id=upload_id, user=current_user)
    inference_service.get_or_404(db, run_id=run_id, user=current_user)

    # Also needed to load and authorise the parent upload + case first:
    upload_service.get_or_404(db, upload_id=upload_id, case_id=...)
    case_service.get_or_404(db, case_id=upload.case_id, user=current_user)

Polling pattern (frontend uses this):
    Frontend polls GET .../infer/latest every 2 s.
    Return: {id, status, result_json, started_at, completed_at}
    status values: pending | running | completed | failed

Schemas to create in app/schemas/inference.py:
    InferenceRunOut – id, upload_id, status, result_json, error_message,
                      started_at, completed_at, created_at

Dependencies to import:
    from app.api.deps   import get_current_active_user
    from app.db.session import get_db
"""

from fastapi import APIRouter, Depends
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_active_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.inference import InferenceRunOut
from app.services import case_service, upload_service, inference_service

router = APIRouter(tags=["inference"])

@router.get("/inference/{run_id}", response_model=InferenceRunOut)
async def get_inference_run(
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    run = await inference_service.get_or_404(db, run_id=run_id, user=current_user)
    upload = await upload_service.get_or_404(db, upload_id=run.upload_id)
    await case_service.get_or_404(db, case_id=upload.case_id, user=current_user)
    return run

@router.post("/runs/{run_id}/retry", response_model=InferenceRunOut, status_code=202)
async def retry_inference_run(
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Retry a failed or rejected inference run by creating a new run and dispatching again.
    """
    run = await inference_service.get_or_404(db, run_id=run_id, user=current_user)
    upload = await upload_service.get_or_404(db, upload_id=run.upload_id)
    await case_service.get_or_404(db, case_id=upload.case_id, user=current_user)
    new_run = await inference_service.retry(db, run=run, upload=upload, user=current_user)
    return new_run

@router.post("/runs/{run_id}/accept", response_model=InferenceRunOut)
async def accept_inference_run(
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Mark a completed inference run as accepted, indicating the result is correct and can be used.
    Only runs with status "completed" can be accepted.  This is a soft state change that does not affect the actual data.
    """
    run = await inference_service.get_or_404(db, run_id=run_id, user=current_user)
    upload = await upload_service.get_or_404(db, upload_id=run.upload_id)
    await case_service.get_or_404(db, case_id=upload.case_id, user=current_user)
    return await inference_service.accept(db, run=run, upload=upload, user=current_user)

@router.post("/runs/{run_id}/reject", response_model=InferenceRunOut)
async def reject_inference_run(
    run_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Mark a completed inference run as rejected, indicating the result is incorrect and should not be used.
    Only runs with status "completed" can be rejected.  This is a soft state change that does not affect the actual data.
    """
    run = await inference_service.get_or_404(db, run_id=run_id, user=current_user)
    upload = await upload_service.get_or_404(db, upload_id=run.upload_id)
    await case_service.get_or_404(db, case_id=upload.case_id, user=current_user)
    return await inference_service.reject(db, run=run, user=current_user)