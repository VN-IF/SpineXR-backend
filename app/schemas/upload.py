from __future__ import annotations

import uuid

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
