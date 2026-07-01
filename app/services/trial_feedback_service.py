"""
app/services/trial_feedback_service.py

Business logic for BE-P1-04: anonymous trial feedback.
Routes in api/v1/trial.py must not contain business logic — call this instead.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import ACTION_TRIAL_FEEDBACK
from app.core.audit import log as audit_log
from app.core.redaction import redact
from app.models.trial_feedback import TrialFeedback

if TYPE_CHECKING:
    from app.models.user import User


async def submit_feedback(
    db: AsyncSession,
    *,
    user: User,
    rating: int,
    comment: str | None,
) -> TrialFeedback:
    """
    Redact `comment` and persist an anonymous TrialFeedback row.

    The audit log entry references `user` (forensics: who submitted feedback,
    for abuse tracking) — but the TrialFeedback row itself never stores a
    user/case/patient reference, so the feedback content stays untraceable.
    """
    feedback = TrialFeedback(rating=rating, comment=redact(comment) if comment else comment)
    db.add(feedback)
    await db.flush()
    await audit_log(db, ACTION_TRIAL_FEEDBACK, user_id=user.id, resource_id=feedback.id)
    return feedback
