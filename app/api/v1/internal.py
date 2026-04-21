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

from fastapi import APIRouter

router = APIRouter(prefix="/internal", tags=["internal"])

# TODO: implement endpoints (ticket BE-09)
