"""
app/services/inference_service.py

Business logic for AI inference runs.
Routes in api/v1/inference.py and api/v1/internal.py must not contain
business logic — call these functions instead.

Ticket: BE-09
"""

from __future__ import annotations

import asyncio
import uuid
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log as audit_log
from app.core.audit import (
    ACTION_INFERENCE_START,
    ACTION_INFERENCE_COMPLETE,
    ACTION_INFERENCE_FAIL,
    ACTION_INFERENCE_ACCEPT,
    ACTION_INFERENCE_REJECT,
    ACTION_RESULT_VIEW,
)
from app.core.exceptions import bad_request, not_found
from app.core.inference import dispatch_inference
from app.models.inference_run import InferenceRun

if TYPE_CHECKING:
    from app.models.upload import Upload
    from app.models.user import User
    from app.schemas.inference import InferenceCompleteRequest, InferenceFailRequest


INFERENCE_TIMEOUT_SECONDS = 90


async def trigger(
    db: AsyncSession,
    *,
    upload: Upload,
    user: User,
    callback_base_url: str,
) -> InferenceRun:
    """
    Create an InferenceRun (status=running), dispatch to AI service with callback URLs.
    Reject if a pending/running run already exists for this upload.
    If dispatch fails, mark run as failed immediately.
    On successful dispatch, schedule timeout_watcher as a background task.
    """
    existing = await db.scalar(
        select(InferenceRun)
        .where(
            InferenceRun.upload_id == upload.id,
            InferenceRun.status.in_(["pending", "running"]),
        )
    )
    if existing:
        raise bad_request(
            "An inference run is already in progress.",
            error_code="RUN_ALREADY_ACTIVE",
        )

    run = InferenceRun(upload_id=upload.id, status="running")
    db.add(run)
    await db.flush()
    await audit_log(db, ACTION_INFERENCE_START, user_id=user.id, resource_id=run.id)

    callback_url = f"{callback_base_url}/v1/internal/runs/{run.id}/complete"
    callback_error_url = f"{callback_base_url}/v1/internal/runs/{run.id}/fail"

    ok = await dispatch_inference(
        run.id,
        upload.s3_key,
        callback_url,
        callback_error_url,
    )
    if not ok:
        run.status = "failed"
        run.error_message = "Dispatch to AI service failed."
        await audit_log(db, ACTION_INFERENCE_FAIL, user_id=user.id, resource_id=run.id)
        return run

    asyncio.create_task(timeout_watcher(run.id))
    return run


async def timeout_watcher(run_id: uuid.UUID) -> None:
    """
    Wait INFERENCE_TIMEOUT_SECONDS then mark the run failed if still running.
    Must use its own DB session (cannot reuse the request session after response).
    """
    raise NotImplementedError


async def handle_complete(
    db: AsyncSession,
    *,
    run_id: uuid.UUID,
    data: InferenceCompleteRequest,
) -> InferenceRun:
    """
    AI service success callback: set status=completed, persist result_json, set completed_at.
    Raise 404 if run not found.
    """
    raise NotImplementedError


async def handle_fail(
    db: AsyncSession,
    *,
    run_id: uuid.UUID,
    data: InferenceFailRequest,
) -> InferenceRun:
    """
    AI service failure callback: set status=failed, persist error_message, set completed_at.
    Raise 404 if run not found.
    """
    raise NotImplementedError


async def accept(
    db: AsyncSession,
    *,
    run: InferenceRun,
    user: User,
) -> InferenceRun:
    """
    Doctor accepts result: status completed → accepted.
    Raise 400 if run is not completed.
    Call _maybe_complete_case() after updating status.
    """
    raise NotImplementedError


async def reject(
    db: AsyncSession,
    *,
    run: InferenceRun,
    user: User,
) -> InferenceRun:
    """
    Doctor rejects result: status completed → rejected.
    Raise 400 if run is not completed.
    Call _maybe_complete_case() after updating status.
    """
    raise NotImplementedError


async def retry(
    db: AsyncSession,
    *,
    run: InferenceRun,
    user: User,
    callback_base_url: str,
) -> InferenceRun:
    """
    Create a new InferenceRun for the same upload and re-dispatch.
    Only allowed when run is failed or rejected. Raise 400 otherwise.
    """
    raise NotImplementedError


async def list_runs(
    db: AsyncSession,
    *,
    upload_id: uuid.UUID,
) -> list[InferenceRun]:
    """
    Return all InferenceRuns for an upload, newest first.
    """
    raise NotImplementedError


async def get_or_404(
    db: AsyncSession,
    *,
    run_id: uuid.UUID,
    user: User,
) -> InferenceRun:
    """
    Load a specific InferenceRun by id. Raise 404 if not found.
    Write result.view audit entry when completed — once per user per run.
    """
    raise NotImplementedError


async def _maybe_complete_case(
    db: AsyncSession,
    *,
    run: InferenceRun,
) -> None:
    """
    Set case.status = "completed" if every upload in the case has a terminal
    run (accepted or rejected). Called inside accept() and reject().
    """
    pass
