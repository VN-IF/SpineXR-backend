from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class InferenceRunOut(BaseModel):
    id: uuid.UUID
    upload_id: uuid.UUID
    status: str
    result_json: dict | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class InferenceRunSummary(BaseModel):
    """
    Lightweight projection of InferenceRun used as `latest_run` on UploadOut.
    Intentionally omits `result_json` so list-upload responses stay small;
    the full result is fetched via GET /v1/runs/{run_id}.
    """

    id: uuid.UUID
    status: str
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None

    model_config = {"from_attributes": True}


class InferenceCompleteRequest(BaseModel):
    result_json: dict


class InferenceFailRequest(BaseModel):
    error_message: str
