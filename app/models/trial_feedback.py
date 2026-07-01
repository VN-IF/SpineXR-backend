"""
app/models/trial_feedback.py

Anonymous feedback collected during Trial (Phase 1). This is the ONLY table
GĐ1 is allowed to persist to (see PHASE1_BACKEND.md §1/§6).

Deliberately has NO user_id / patient_id / case_id / upload_id / run_id column
of any kind — a row can never be traced back to who submitted it or which
image/case it was about. `comment` is redacted (app.core.redaction.redact)
before it reaches this model.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class TrialFeedback(Base):
    __tablename__ = "trial_feedback"
    __table_args__ = (CheckConstraint("rating >= 1 AND rating <= 5", name="ck_trial_feedback_rating_range"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
