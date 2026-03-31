"""
app/api/v1/inference.py

Ticket: BE-INFERENCE  (assigned to: TBD)
─────────────────────────────────────────────────────────────────────────────
Endpoints to implement:
    POST  /v1/uploads/{upload_id}/infer         – manually trigger inference run
    GET   /v1/uploads/{upload_id}/infer/latest  – poll latest run status + result
    GET   /v1/inference/{run_id}                – get specific run detail

Route responsibilities (do NOT put business logic here):
    1. Parse and validate request (FastAPI handles this via schemas)
    2. Call the appropriate service function
    3. Return the response schema

Service functions to call (app/services/inference_service.py):
    inference_service.trigger(db, upload=upload, user=current_user)
    inference_service.get_latest(db, upload_id=upload_id, user=current_user)
    inference_service.get_or_404(db, run_id=run_id, user=current_user)

    # Also needed to load and authorise the parent upload + case first:
    upload_service.get_or_404(db, upload_id=upload_id, case_id=...)
    case_service.get_or_404(db, case_id=upload.case_id, user=current_user)

Polling pattern (frontend uses this):
    Frontend polls GET .../infer/latest every 2 s.
    Return: {id, status, result_json, started_at, completed_at}
    status values: pending | running | completed | failed

Schemas to create in app/schemas/inference.py:
    InferenceRunOut – id, upload_id, status, result_json, error_message,
                      started_at, completed_at, created_at

Dependencies to import:
    from app.api.deps   import get_current_active_user
    from app.db.session import get_db
"""

from fastapi import APIRouter

router = APIRouter(tags=["inference"])

# TODO: implement endpoints (ticket BE-INFERENCE)
