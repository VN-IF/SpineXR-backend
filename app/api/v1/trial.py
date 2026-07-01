"""
app/api/v1/trial.py

Trial (Phase 1) endpoints — ephemeral orchestrator, no case/upload persistence.
See PHASE1_BACKEND.md for the full product spec.

Endpoints implemented:
    POST /v1/trial/infer     – BE-P1-03, ephemeral inference (no persistence)
    POST /v1/trial/chat      – BE-P1-05, SSE proxy to the LLM agent
    POST /v1/trial/report    – BE-P1-05, draft report via the LLM agent
    POST /v1/trial/feedback  – BE-P1-04, anonymous product feedback

Route responsibilities (do NOT put business logic here):
    1. Parse and validate request (FastAPI handles this via schemas).
    2. Call the appropriate service function.
    3. Return the response schema.
"""

from fastapi import APIRouter, Depends, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.config import settings
from app.core.exceptions import bad_request
from app.core.ratelimit import (
    TRIAL_CHAT_LIMIT,
    TRIAL_FEEDBACK_LIMIT,
    TRIAL_INFER_LIMIT,
    TRIAL_REPORT_LIMIT,
    get_upload_rate_limit_key,
    limiter,
)
from app.db.session import get_db
from app.models.user import User
from app.schemas.inference import InferenceCompleteRequest
from app.schemas.trial import (
    TrialChatRequest,
    TrialFeedbackOut,
    TrialFeedbackRequest,
    TrialReportRequest,
    TrialReportResponse,
)
from app.services import trial_agent_service, trial_feedback_service, trial_inference_service

router = APIRouter(prefix="/trial", tags=["trial"])


@router.post("/infer", response_model=InferenceCompleteRequest, status_code=status.HTTP_200_OK)
@limiter.limit(TRIAL_INFER_LIMIT, key_func=get_upload_rate_limit_key)
async def trial_infer(
    request: Request,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    # Reject oversized uploads before pulling the whole spooled file into memory.
    # (run_inference re-checks len(image_bytes) as a backstop for when file.size
    # is unavailable.)
    if file.size is not None and file.size > trial_inference_service.MAX_BYTES:
        raise bad_request("Image exceeds the 50 MB limit.", error_code="FILE_TOO_LARGE")
    image_bytes = await file.read()
    callback_base_url = (settings.BACKEND_PUBLIC_URL or str(request.base_url)).rstrip("/")
    return await trial_inference_service.run_inference(
        db,
        user=current_user,
        image_bytes=image_bytes,
        filename=file.filename or "upload",
        content_type=file.content_type or "application/octet-stream",
        callback_base_url=callback_base_url,
    )


@router.post("/chat")
@limiter.limit(TRIAL_CHAT_LIMIT, key_func=get_upload_rate_limit_key)
async def trial_chat(
    request: Request,
    body: TrialChatRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    stream = await trial_agent_service.chat(
        db,
        user=current_user,
        result_json=body.result_json,
        history=body.history,
        message=body.message,
        language=body.language,
    )
    return StreamingResponse(stream, media_type="text/event-stream")


@router.post("/report", response_model=TrialReportResponse, status_code=status.HTTP_200_OK)
@limiter.limit(TRIAL_REPORT_LIMIT, key_func=get_upload_rate_limit_key)
async def trial_report(
    request: Request,
    body: TrialReportRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return await trial_agent_service.report(db, user=current_user, result_json=body.result_json, language=body.language)


@router.post("/feedback", response_model=TrialFeedbackOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(TRIAL_FEEDBACK_LIMIT, key_func=get_upload_rate_limit_key)
async def submit_trial_feedback(
    request: Request,
    body: TrialFeedbackRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    return await trial_feedback_service.submit_feedback(db, user=current_user, rating=body.rating, comment=body.comment)
