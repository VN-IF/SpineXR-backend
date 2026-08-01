"""
app/services/trial_inference_service.py

Business logic for BE-P1-03: ephemeral trial inference.
Route in api/v1/trial.py must not contain business logic — call this instead.

Flow (see PHASE1_BACKEND.md §2/§3/§6):
    1. Run the de-id detector (supervisory) over the raw image bytes.
       Flagged -> discard immediately, audit deid.incident, 4xx. Never touches
       S3 or the AI service.
    2. Clean -> put the image to S3 under a `trial/` key (temporary — deviates
       from the ticket's literal "ảnh không tới S3" wording; product decision
       2026-07-01 accepts a brief S3 touch so trial can reuse the existing
       Modal dispatch contract, which only accepts an s3_key. The object is
       ALWAYS deleted in a finally block).
    3. Dispatch via the existing core.inference.dispatch_inference() (same
       Modal contract as the persistent flow), pointed at a trial-specific
       callback pair that resolves core.trial_registry instead of writing to
       inference_runs.
    4. Wait briefly on the in-memory registry (dispatch_inference() already
       blocks until Modal's callback fired, per the Modal contract — this is
       a defensive grace window, not the real inference wait).
    5. NOTHING is persisted: no Case/Upload/InferenceRun row is created.

The trial is public (no login), so there is no acting user — audit entries are
written with user_id=None and abuse is bounded by the per-IP rate limit on the
route.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import TYPE_CHECKING

from pydantic import ValidationError

from app.config import settings
from app.core import inference as inference_core
from app.core import storage, trial_registry
from app.core.audit import ACTION_DEID_INCIDENT, ACTION_TRIAL_INFER
from app.core.audit import log as audit_log
from app.core.deid_detector import detect as deid_detect
from app.core.exceptions import bad_gateway, bad_request
from app.schemas.inference import InferenceCompleteRequest

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

MAX_BYTES = 52_428_800  # 50 MB, matches upload_service.MAX_BYTES


async def run_inference(
    db: AsyncSession,
    *,
    image_bytes: bytes,
    filename: str,
    content_type: str,
    callback_base_url: str,
) -> dict:
    if len(image_bytes) > MAX_BYTES:
        raise bad_request("Image exceeds the 50 MB limit.", error_code="FILE_TOO_LARGE")

    detector_result = await asyncio.to_thread(deid_detect, image_bytes)
    if detector_result.status == "flagged":
        await audit_log(
            db,
            ACTION_DEID_INCIDENT,
            metadata={"reasons": list(detector_result.reasons)},
        )
        raise bad_request(
            "Image was rejected by the de-identification check.",
            error_code="DEID_INCIDENT",
        )

    run_id = uuid.uuid4()
    s3_key = f"trial/{run_id}/{filename}"
    await asyncio.to_thread(storage.put_object, s3_key, image_bytes, content_type)
    trial_registry.register(str(run_id))

    callback_url = f"{callback_base_url}/v1/internal/trial/runs/{run_id}/complete"
    callback_error_url = f"{callback_base_url}/v1/internal/trial/runs/{run_id}/fail"

    dispatched = await inference_core.dispatch_inference(run_id, s3_key, callback_url, callback_error_url)
    if not dispatched:
        trial_registry.discard(str(run_id))
        await asyncio.to_thread(storage.delete_object, s3_key)
        raise bad_gateway("AI service dispatch failed.", error_code="AI_DISPATCH_FAILED")

    try:
        result, error = await trial_registry.wait_for(str(run_id), timeout=settings.TRIAL_SYNC_WAIT_SECONDS)
    except TimeoutError:
        raise bad_gateway("AI inference timed out.", error_code="AI_TIMEOUT") from None
    finally:
        await asyncio.to_thread(storage.delete_object, s3_key)

    if error is not None:
        raise bad_gateway(error, error_code="AI_INFERENCE_FAILED")

    if not isinstance(result, dict):
        raise bad_gateway("AI service returned no result.", error_code="AI_INVALID_RESPONSE")

    try:
        validated = InferenceCompleteRequest(**result)
    except ValidationError as exc:
        raise bad_gateway("AI service returned an invalid response.", error_code="AI_INVALID_RESPONSE") from exc

    await audit_log(db, ACTION_TRIAL_INFER, resource_id=run_id)
    return validated.model_dump(mode="json")
