"""
app/api/v1/inference.py

Ticket: BE-09
─────────────────────────────────────────────────────────────────────────────
Endpoints to implement:
    GET   /v1/uploads/{upload_id}/runs          – list all runs for an upload
    GET   /v1/runs/{run_id}                     – get run detail + result_json
    POST  /v1/runs/{run_id}/retry               – re-dispatch (only if failed/rejected)
    POST  /v1/runs/{run_id}/accept              – doctor accepts result (completed → accepted)
    POST  /v1/runs/{run_id}/reject              – doctor rejects result (completed → rejected)

Route responsibilities (do NOT put business logic here):
    1. Parse and validate request (FastAPI handles this via schemas).
    2. Call the appropriate service function.
    3. Return the response schema.

Service functions to call (app/services/inference_service.py):
    inference_service.list_runs(db, upload_id=upload_id)
    inference_service.get_or_404(db, run_id=run_id, user=current_user)
    inference_service.retry(db, run=run, user=current_user, callback_base_url=...)
    inference_service.accept(db, run=run, user=current_user)
    inference_service.reject(db, run=run, user=current_user)

    # Also needed to authorize the parent upload + case:
    upload_service.get_or_404(db, upload_id=upload_id)
    case_service.get_or_404(db, case_id=upload.case_id, user=current_user)

Schemas (app/schemas/inference.py):
    InferenceRunOut – id, upload_id, status, result_json, error_message,
                      started_at, completed_at, created_at

callback_base_url for retry/trigger:
    Pull from settings.BACKEND_BASE_URL or reconstruct from the Request object.

Dependencies to import:
    from app.api.deps   import get_current_active_user
    from app.db.session import get_db
"""

from fastapi import APIRouter

router = APIRouter(tags=["inference"])

# TODO: implement endpoints (ticket BE-09)
