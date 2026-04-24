from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class InferenceCallbackRequest(BaseModel):
    run_id: uuid.UUID
    s3_key: str
    status: str
    result_json: dict | None = None
    error_message: str | None = None
    completed_at: datetime | None = None

class InferenceFailCallbackRequest(BaseModel):
    error_message: str

class InferenceRunOut(BaseModel):
    id: uuid.UUID
    upload_id: uuid.UUID
    status: str
    result_json: dict | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    model_config = {"from_attributes": True}