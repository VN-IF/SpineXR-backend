from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class CaseCreate(BaseModel):
    patient_code: str | None = None
    notes: str | None = None


class CaseUpdateNotes(BaseModel):
    notes: str | None = None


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
