"""
app/schemas/trial.py

Pydantic schemas for the Trial (Phase 1) endpoints — BE-P1-03/04/05.
See PHASE1_BACKEND.md for the full product spec and wire contracts.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

TrialLanguage = Literal["vi", "en", "fr"]


# ── BE-P1-04: feedback ─────────────────────────────────────────────────────────


class TrialFeedbackRequest(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str | None = None


class TrialFeedbackOut(BaseModel):
    id: uuid.UUID
    rating: int
    created_at: datetime

    model_config = {"from_attributes": True}


# ── BE-P1-05: chat / report ────────────────────────────────────────────────────


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class TrialChatRequest(BaseModel):
    result_json: dict
    history: list[ChatMessage] = Field(default_factory=list)
    message: str
    language: TrialLanguage = "vi"


class TrialReportRequest(BaseModel):
    result_json: dict
    language: TrialLanguage = "vi"


class TrialReportResponse(BaseModel):
    text: str
    verdict: dict
