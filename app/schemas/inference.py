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


class InferenceCompleteRequest(BaseModel):
    result_json: dict


class InferenceFailRequest(BaseModel):
    error_message: str
