"""
app/services/inference_service.py

Business logic for AI inference runs.
Routes in api/v1/inference.py and api/v1/internal.py must not contain
business logic — call these functions instead.

Ticket: BE-INFERENCE / BE-INTERNAL
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log as audit_log
from app.core.audit import (
    ACTION_INFERENCE_START,
    ACTION_INFERENCE_COMPLETE,
    ACTION_INFERENCE_FAIL,
    ACTION_RESULT_VIEW,
)
from app.core.exceptions import bad_request, not_found
from app.core.inference import dispatch_inference
from app.models.inference_run import InferenceRun

if TYPE_CHECKING:
    from app.models.upload import Upload
    from app.models.user import User
    from app.schemas.inference import InferenceCallbackRequest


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

    TODO (BE-INFERENCE):
        existing = await db.scalar(
            select(InferenceRun)
            .where(
                InferenceRun.upload_id == upload.id,
                InferenceRun.status.in_(["pending", "running"]),
            )
        )
        if existing:
            raise bad_request("An inference run is already in progress.",
                              error_code="RUN_ALREADY_ACTIVE")

        run = InferenceRun(upload_id=upload.id, status="pending")
        db.add(run)
        await db.flush()
        await audit_log(db, ACTION_INFERENCE_START, user_id=user.id, resource_id=run.id)

        ok = await dispatch_inference(str(run.id), upload.s3_key)
        if not ok:
            run.status = "failed"
            await audit_log(db, ACTION_INFERENCE_FAIL, user_id=user.id, resource_id=run.id)

        return run
    """
    raise NotImplementedError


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

    TODO (BE-INFERENCE):
        run = await db.get(InferenceRun, run_id)
        if not run:
            raise not_found("InferenceRun")
        if run.status == "completed":
            await audit_log(db, ACTION_RESULT_VIEW, user_id=user.id, resource_id=run.id)
        return run
    """
    raise NotImplementedError


async def handle_callback(
    db: AsyncSession,
    *,
    data: InferenceCallbackRequest,
) -> InferenceRun:
    """
    Process the AI service callback: update run status and persist result_json.

    Called from api/v1/internal.py — NOT a user-facing operation.

    TODO (BE-INTERNAL):
        from datetime import datetime, timezone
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
    """
    raise NotImplementedError
