"""
app/services/inference_service.py

Business logic for AI inference runs.
Routes in api/v1/inference.py and api/v1/internal.py must not contain
business logic — call these functions instead.

Ticket: BE-INFERENCE / BE-INTERNAL
"""

from __future__ import annotations

import asyncio
import uuid
from typing import TYPE_CHECKING
from datetime import datetime, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal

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
from app.models.upload import Upload

if TYPE_CHECKING:
    from app.models.user import User
    from app.schemas.inference import InferenceCallbackRequest, InferenceFailCallbackRequest


async def trigger(
    db: AsyncSession,
    *,
    upload: Upload,
    user: User,
) -> InferenceRun:
    """
    Create an InferenceRun row and dispatch the job to the AI service.

    Rules:
      - Reject if there is already a pending or running run for this upload.
      - Create the run row BEFORE dispatching (so we have an id to pass).
      - If dispatch_inference() returns False, mark the run as failed immediately.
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

    asyncio.create_task(dispatch_inference(run.id, upload.s3_key))
    asyncio.create_task(_timeout_run(run.id))  # Safety timeout in case callback is not called
    return run


async def get_latest(
    db: AsyncSession,
    *,
    upload_id: uuid.UUID,
    user: User,
) -> InferenceRun:
    """
    Return the most recent InferenceRun for an upload.  Raise 404 if none.

    Write an audit entry when result is completed (result_view event).

    TODO (BE-INFERENCE):
        run = await db.scalar(
            select(InferenceRun)
            .where(InferenceRun.upload_id == upload_id)
            .order_by(InferenceRun.created_at.desc())
        )
        if not run:
            raise not_found("InferenceRun")
        if run.status == "completed":
            await audit_log(db, ACTION_RESULT_VIEW, user_id=user.id, resource_id=run.id)
        return run
    """
    raise NotImplementedError


async def get_or_404(
    db: AsyncSession,
    *,
    run_id: uuid.UUID,
    user: User,
) -> InferenceRun:
    """
    Load a specific InferenceRun by id.  Raise 404 if not found.
    """
    run = await db.get(InferenceRun, run_id)
    if not run:
        raise not_found("InferenceRun")
    if run.status == "completed":
        await audit_log(db, ACTION_RESULT_VIEW, user_id=user.id, resource_id=run.id)
    return run


async def handle_callback(
    db: AsyncSession,
    *,
    data: InferenceCallbackRequest,
) -> InferenceRun:
    """
    Process the AI service callback: update run status and persist result_json.

    Called from api/v1/internal.py — NOT a user-facing operation.*
    """
    run = await db.get(InferenceRun, data.run_id)
    if not run:
        raise not_found("InferenceRun")

    run.status = data.status           # "completed" or "failed"
    run.result_json = data.result_json
    run.error_message = data.error_message
    run.completed_at = datetime.now(timezone.utc)
    await db.flush()

    action = ACTION_INFERENCE_COMPLETE if data.status == "completed" else ACTION_INFERENCE_FAIL
    await audit_log(db, action, resource_id=run.id)
    return run

async def _timeout_run(run_id: uuid.UUID):
    """
    Mark a run as failed if it hasn't completed within the expected time.

    This is a safety mechanism in case the AI service fails to call the callback.
    """
    await asyncio.sleep(90)  # Wait 90 seconds before timing out (adjust as needed)
    async with AsyncSessionLocal() as db:
        try:
            run = await db.get(InferenceRun, run_id)
            if run and run.status == "running":
                run.status = "failed"
                run.error_message = "Inference timed out."
                run.completed_at = datetime.now(timezone.utc)
                await db.commit()
        except Exception:
            await db.rollback()

async def list_runs(
    db: AsyncSession,
    *,
    upload_id: uuid.UUID,
) -> list[InferenceRun]:
    """
    Return all InferenceRuns for an upload, ordered by created_at desc.

    """
    rows = await db.scalars(
        select(InferenceRun)
        .where(InferenceRun.upload_id == upload_id)
        .order_by(InferenceRun.created_at.desc())
    )
    return list(rows)

async def retry(
    db: AsyncSession,
    *,
    run: InferenceRun,
    upload: Upload,
    user: User,
) -> InferenceRun:
    """
    Create a new InferenceRun for the same upload, and dispatch again (only in case current run is "rejected" or "failed").

    This allows retrying a failed run without having to trigger from the frontend again.
    """
    if run.status not in ["failed", "rejected"]:
        raise bad_request(
            "Only failed or rejected runs can be retried.",
            error_code="RUN_NOT_RETRYABLE",
        )
    existing = await db.scalar(
        select(InferenceRun)
        .where(
            InferenceRun.upload_id == run.upload_id,
            InferenceRun.status.in_(["pending", "running"]),
        )
    )
    if existing:
        raise bad_request(
            "An inference run is already in progress.",
            error_code="RUN_ALREADY_ACTIVE",
        )
    new_run = InferenceRun(upload_id=run.upload_id, status="running")
    db.add(new_run)
    await db.flush()
    await audit_log(db, ACTION_INFERENCE_START, user_id=user.id, resource_id=new_run.id)
    asyncio.create_task(dispatch_inference(new_run.id, upload.s3_key))
    asyncio.create_task(_timeout_run(new_run.id))
    return new_run

async def accept(
    db: AsyncSession,
    *,
    run: InferenceRun,
    user: User,
    upload: Upload,
) -> InferenceRun:
    """
    Mark a completed run as accepted.  This is a no-op if already accepted.

    Write an audit entry for result_view when accepting.
    """
    if run.status != "completed":
        raise bad_request(
            "Only completed runs can be accepted.",
            error_code="RUN_NOT_ACCEPTABLE",
        )
    run.status = "accepted"
    await db.flush()
    await audit_log(db, ACTION_INFERENCE_ACCEPT, user_id=user.id, resource_id=run.id)

    # Check if any completed runs remain in this case 
    remaining = await db.scalar(
        select(func.count())
        .select_from(InferenceRun)
        .join(Upload, InferenceRun.upload_id == Upload.id)
        .where(
            Upload.case_id == upload.case_id,
            InferenceRun.status == "completed",
        )
    )
    if remaining == 0:
        from app.models.case import Case
        case = await db.get(Case, upload.case_id)
        if case:
            case.status = "completed"
            await db.flush()
    return run

async def reject(
    db: AsyncSession,
    *,
    run: InferenceRun,
    user: User,
) -> InferenceRun:
    """
    Mark a completed run as rejected.  This is a no-op if already rejected.

    Write an audit entry for result_view when rejecting.
    """
    if run.status != "completed":
        raise bad_request(
            "Only completed runs can be rejected.",
            error_code="RUN_NOT_REJECTABLE",
        )
    run.status = "rejected"
    await db.flush()
    await audit_log(db, ACTION_INFERENCE_REJECT, user_id=user.id, resource_id=run.id)
    return run