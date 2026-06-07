"""
app/services/inference_service.py

Business logic for AI inference runs.
Routes in api/v1/inference.py and api/v1/internal.py must not contain
business logic — call these functions instead.

Ticket: BE-09
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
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
from app.db.session import AsyncSessionLocal
from app.models.inference_run import InferenceRun
from app.models.upload import Upload
from app.config import settings

if TYPE_CHECKING:
    from app.models.user import User
    from app.schemas.inference import InferenceCompleteRequest, InferenceFailRequest

logger = logging.getLogger(__name__)


async def trigger(
    db: AsyncSession,
    *,
    upload: Upload,
    user: User,
    callback_base_url: str,
) -> InferenceRun:
    """
    Create an InferenceRun (status=running) and schedule a background task that
    dispatches to the AI service and watches for timeout.
    The HTTP response returns as soon as the run row is persisted — the dispatch
    itself never blocks the request.
    Reject if a pending/running run already exists for this upload.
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

    run = InferenceRun(upload_id=upload.id, status="running", started_at=datetime.now(timezone.utc))
    db.add(run)
    await db.flush()
    await audit_log(db, ACTION_INFERENCE_START, user_id=user.id, resource_id=run.id)

    # Commit now so the row is visible to callback handlers before dispatch fires.
    # get_db()'s auto-commit at route teardown will be a no-op on this session.
    await db.commit()

    callback_url = f"{callback_base_url}/v1/internal/runs/{run.id}/complete"
    callback_error_url = f"{callback_base_url}/v1/internal/runs/{run.id}/fail"

    asyncio.create_task(
        _dispatch_and_track(
            run.id,
            upload.s3_key,
            callback_url,
            callback_error_url,
            upload_id=str(upload.id),
            case_id=str(upload.case_id),
        )
    )
    return run


async def _dispatch_and_track(
    run_id: uuid.UUID,
    s3_key: str,
    callback_url: str,
    callback_error_url: str,
    upload_id: str = "",
    case_id: str = "",
) -> None:
    """
    Background task: dispatch to the AI service without blocking the request.
    If dispatch fails, open a new session and mark the run as failed.
    Otherwise, hand off to the timeout watcher.
    """
    ok = await dispatch_inference(
        run_id, s3_key, callback_url, callback_error_url,
        upload_id=upload_id, case_id=case_id,
    )
    if not ok:
        async with AsyncSessionLocal() as db:
            try:
                run = await db.get(InferenceRun, run_id)
                if run and run.status == "running":
                    run.status = "failed"
                    run.error_message = "Dispatch to AI service failed."
                    run.completed_at = datetime.now(timezone.utc)
                    await audit_log(db, ACTION_INFERENCE_FAIL, resource_id=run_id)
                    await db.commit()
            except Exception as exc:
                logger.exception("dispatch task failed to run (run_id=%s): %s", run_id, exc)
                await db.rollback()
        return

    await timeout_watcher(run_id)


async def timeout_watcher(run_id: uuid.UUID) -> None:
    """
    Wait settings.AI_INFERENCE_TIMEOUT_SECONDS seconds, then mark the run failed if still running.
    Must use its own DB session (cannot reuse the request session after response).
    """
    await asyncio.sleep(settings.AI_INFERENCE_TIMEOUT_SECONDS)
    async with AsyncSessionLocal() as db:
        try:
            run = await db.get(InferenceRun, run_id)
            if run and run.status == "running":
                run.status = "failed"
                run.error_message = "Inference timeout"
                run.completed_at = datetime.now(timezone.utc)
                await audit_log(db, ACTION_INFERENCE_FAIL, resource_id=run.id)
                await db.commit()
        except Exception as exc:
            logger.exception("timeout watcher failed to run (run_id=%s): %s", run_id, exc)
            await db.rollback()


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
    run = await db.get(InferenceRun, run_id)
    if not run:
        raise not_found("InferenceRun")
    if run.status != "running":
        return run  # already marked failed by timeout watcher or dispatch failure handler
    run.status = "completed"
    # Strict-validated callback payload (model_version, inference_time_ms,
    # image_width/height, detections[…]) is dumped into the JSONB column so
    # the existing InferenceRunOut response shape is preserved.
    run.result_json = data.model_dump(mode="json")
    run.completed_at = datetime.now(timezone.utc)
    await db.flush()
    await audit_log(db, ACTION_INFERENCE_COMPLETE, resource_id=run.id)
    return run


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
    run = await db.get(InferenceRun, run_id)
    if not run:
        raise not_found("InferenceRun")
    if run.status != "running":
        return run  # already marked failed by timeout watcher or dispatch failure handler
    run.status = "failed"
    run.error_message = data.error_message
    run.completed_at = datetime.now(timezone.utc)
    await db.flush()
    await audit_log(db, ACTION_INFERENCE_FAIL, resource_id=run.id)
    return run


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
    if run.status != "completed":
        raise bad_request(
            "Only completed runs can be accepted.",
            error_code="RUN_NOT_ACCEPTABLE",
        )
    run.status = "accepted"
    await db.flush()
    await audit_log(db, ACTION_INFERENCE_ACCEPT, user_id=user.id, resource_id=run.id)
    await _maybe_complete_case(db, run=run)
    return run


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
    if run.status != "completed":
        raise bad_request(
            "Only completed runs can be rejected.",
            error_code="RUN_NOT_REJECTABLE",
        )
    run.status = "rejected"
    await db.flush()
    await audit_log(db, ACTION_INFERENCE_REJECT, user_id=user.id, resource_id=run.id)
    await _maybe_complete_case(db, run=run)
    return run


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
    if run.status not in ("failed", "rejected"):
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

    upload = await db.get(Upload, run.upload_id)
    if not upload:
        raise not_found("Upload")

    new_run = InferenceRun(upload_id=run.upload_id, status="running", started_at=datetime.now(timezone.utc))
    db.add(new_run)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise bad_request(
            "An inference run is already in progress.",
            error_code="RUN_ALREADY_ACTIVE",
        )
    await audit_log(db, ACTION_INFERENCE_START, user_id=user.id, resource_id=new_run.id)

    callback_url = f"{callback_base_url}/v1/internal/runs/{new_run.id}/complete"
    callback_error_url = f"{callback_base_url}/v1/internal/runs/{new_run.id}/fail"

    # Commit now so the row is visible to callback handlers before dispatch fires.
    # get_db()'s auto-commit at route teardown will be a no-op on this session.
    await db.commit()

    asyncio.create_task(
        _dispatch_and_track(
            new_run.id,
            upload.s3_key,
            callback_url,
            callback_error_url,
            upload_id=str(upload.id),
            case_id=str(upload.case_id),
        )
    )
    return new_run


async def list_runs(
    db: AsyncSession,
    *,
    upload_id: uuid.UUID,
) -> list[InferenceRun]:
    """
    Return all InferenceRuns for an upload, newest first.
    """
    rows = await db.scalars(
        select(InferenceRun)
        .where(InferenceRun.upload_id == upload_id)
        .order_by(InferenceRun.created_at.desc())
    )
    return list(rows)


async def get_or_404(
    db: AsyncSession,
    *,
    run_id: uuid.UUID,
    user: User,
) -> InferenceRun:
    """
    Load a specific InferenceRun by id. Raise 404 if not found.
    """
    run = await db.get(InferenceRun, run_id)
    if not run:
        raise not_found("InferenceRun")
    return run


async def _maybe_complete_case(
    db: AsyncSession,
    *,
    run: InferenceRun,
) -> None:
    """
    Set case.status = "completed" if no InferenceRun in the case is still
    in the "completed" (un-actioned) state. Called inside accept() and reject().
    """
    from app.models.case import Case

    upload = await db.get(Upload, run.upload_id)
    if not upload:
        return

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
        case = await db.get(Case, upload.case_id)
        if case:
            case.status = "completed"
            await db.flush()
