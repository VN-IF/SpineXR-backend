from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class PresignRequest(BaseModel):
    filename: str
    file_type: str  # extension without dot: dcm, jpg, jpeg, png


class PresignResponse(BaseModel):
    upload_id: uuid.UUID
    presigned_url: str
    fields: dict
    s3_key: str
    expires_in: int


class UploadConfirmRequest(BaseModel):
    upload_id: uuid.UUID


class UploadOut(BaseModel):
    id: uuid.UUID
    case_id: uuid.UUID
    s3_key: str
    filename: str
    file_type: str
    status: str
    uploaded_at: datetime

    model_config = {"from_attributes": True}
