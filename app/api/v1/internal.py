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

from fastapi import APIRouter

router = APIRouter(prefix="/internal", tags=["internal"])

# TODO: implement endpoints (ticket BE-INTERNAL)
