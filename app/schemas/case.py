from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CaseCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    patient_code: str = Field(..., max_length=50)
    notes: str | None = Field(None, max_length=5000)


class CaseUpdateNotes(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    notes: str | None = Field(None, max_length=5000)


class CaseOut(BaseModel):
    id: uuid.UUID
    created_by: uuid.UUID
    patient_code: str | None
    notes: str | None
    status: str
    upload_count: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CaseListResponse(BaseModel):
    items: list[CaseOut]
    total: int
    page: int
    page_size: int
