"""
app/api/v1/internal.py

Ticket: BE-09
─────────────────────────────────────────────────────────────────────────────
Internal endpoints called by the AI service (Modal) — NOT exposed to doctors.

Endpoints to implement:
    POST  /v1/internal/runs/{run_id}/complete  – AI posts success result here
    POST  /v1/internal/runs/{run_id}/fail      – AI posts failure reason here

Route responsibilities (do NOT put business logic here):
    1. Validate the X-Service-Token header — reject 401 if invalid.
    2. Call the service function.
    3. Return 200 OK.

Token validation pattern (implement directly in the route, not in a service):
    from fastapi import Header
    from app.config import settings
    from app.core.exceptions import unauthorized

    async def verify_service_token(x_service_token: str = Header(...)):
        if x_service_token != settings.AI_SERVICE_TOKEN:
            raise unauthorized("Invalid service token.")

Schemas (app/schemas/inference.py):
    InferenceCompleteRequest – result_json (dict)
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


async def verify_service_token(x_service_token: str = Header(...)) -> None:
    if x_service_token != settings.AI_SERVICE_TOKEN:
        raise unauthorized("Invalid service token.")


@router.post("/runs/{run_id}/complete", status_code=200)
async def inference_complete(
    run_id: uuid.UUID,
    body: InferenceCompleteRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_service_token),
):
    await inference_service.handle_complete(db, run_id=run_id, data=body)
    return {"ok": True}


@router.post("/runs/{run_id}/fail", status_code=200)
async def inference_fail(
    run_id: uuid.UUID,
    body: InferenceFailRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_service_token),
):
    await inference_service.handle_fail(db, run_id=run_id, data=body)
    return {"ok": True}
