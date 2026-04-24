"""
app/api/v1/internal.py

Ticket: BE-INTERNAL  (assigned to: TBD)
─────────────────────────────────────────────────────────────────────────────
Internal endpoints called by the AI service (Modal) — NOT exposed to doctors.

Endpoints to implement:
    POST  /v1/internal/inference/callback  – AI posts results back here

Route responsibilities (do NOT put business logic here):
    1. Validate the Bearer token (AI_SERVICE_TOKEN) — reject 401 if invalid
    2. Call the service function
    3. Return 200 OK

Service function to call (app/services/inference_service.py):
    inference_service.handle_callback(db, data=body)

Token validation pattern (implement directly in the route, not in a service):
    from fastapi import Header
    from app.config import settings
    from app.core.exceptions import forbidden

    async def verify_ai_token(authorization: str = Header(...)):
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or token != settings.AI_SERVICE_TOKEN:
            raise forbidden("Invalid AI service token.")

Callback body schema to create in app/schemas/inference.py:
    InferenceCallbackRequest – run_id (UUID), status ("completed"|"failed"),
                               result_json (dict|None), error_message (str|None)

Dependencies to import:
    from app.db.session import get_db
    from app.config     import settings
"""
import uuid
from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.session import get_db
from app.core.exceptions import forbidden
from app.config import settings
from app.schemas.inference import InferenceCallbackRequest, InferenceFailCallbackRequest
from app.services import inference_service

router = APIRouter(prefix="/internal", tags=["internal"])

async def verify_ai_token(x_service_token: str = Header(...)):
    if x_service_token != settings.AI_SERVICE_TOKEN:
        raise forbidden("Invalid AI service token.")
    
@router.post("/runs/{run_id}/complete", status_code=200)
async def inference_callback(
    run_id: uuid.UUID,
    body: InferenceCallbackRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_ai_token),
):
    """AI service calls this endpoint to post inference results."""
    await inference_service.handle_callback(db, data=body)
    return {"ok": True}

@router.post("/runs/{run_id}/fail", status_code=200)
async def inference_fail_callback(
    run_id: uuid.UUID,
    body: InferenceFailCallbackRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(verify_ai_token),
):
    """AI service calls this endpoint to report inference failure."""
    # We can reuse the same handler since it checks the status field
    data = InferenceCallbackRequest(
        run_id=run_id,
        s3_key="",  # Not needed for failure case
        status="failed",
        result_json=None,
        error_message=body.error_message,
    )
    await inference_service.handle_callback(db, data=data)
    return {"ok": True}
