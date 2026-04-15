from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class UploadOut(BaseModel):
    id: uuid.UUID
    case_id: uuid.UUID
    s3_key: str
    filename: str
    file_type: str
    status: str
    uploaded_at: datetime
    preview_url: str | None = None


class PreviewUrlResponse(BaseModel):
    preview_url: str
    expires_in: int
