"""
app/api/v1/internal.py

Ticket: BE-09
─────────────────────────────────────────────────────────────────────────────
Internal endpoints called by the AI service (Modal) — NOT exposed to doctors.

Endpoints:
    POST  /v1/internal/runs/{run_id}/complete  – AI posts success result here
    POST  /v1/internal/runs/{run_id}/fail      – AI posts failure reason here

Auth contract (per AI team spec):
    Authorization: Bearer {BACKEND_CALLBACK_TOKEN}
    Reject 401 if missing or wrong. The callback token is distinct from
    BACKEND_SERVICE_TOKEN (the outbound dispatch token) so the two
    directions can be rotated independently.

Route responsibilities (do NOT put business logic here):
    1. Validate the Authorization header — reject 401 if invalid.
    2. Call the service function.
    3. Return 200 OK.

Schemas (app/schemas/inference.py):
    InferenceCompleteRequest – top-level model_version, inference_time_ms,
                               image_width, image_height, detections[]
    InferenceFailRequest     – error_message (str)

Service functions to call (app/services/inference_service.py):
    inference_service.handle_complete(db, run_id=run_id, data=body)
    inference_service.handle_fail(db, run_id=run_id, data=body)

Dependencies to import:
    from app.db.session import get_db
    from app.config     import settings
"""

import uuid

from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import unauthorized
from app.db.session import get_db
from app.schemas.inference import InferenceCompleteRequest, InferenceFailRequest
from app.services import inference_service

router = APIRouter(prefix="/internal", tags=["internal"])


async def verify_callback_token(authorization: str = Header(...)) -> None:
    expected = f"Bearer {settings.BACKEND_CALLBACK_TOKEN}"
    if authorization != expected:
        raise unauthorized("Invalid callback token.")


@router.post("/runs/{run_id}/complete", status_code=200)
async def inference_complete(
    run_id: uuid.UUID,
    body: InferenceCompleteRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_callback_token),
):
    await inference_service.handle_complete(db, run_id=run_id, data=body)
    return {"ok": True}


@router.post("/runs/{run_id}/fail", status_code=200)
async def inference_fail(
    run_id: uuid.UUID,
    body: InferenceFailRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_callback_token),
):
    await inference_service.handle_fail(db, run_id=run_id, data=body)
    return {"ok": True}
