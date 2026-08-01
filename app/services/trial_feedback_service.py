"""
app/services/trial_feedback_service.py

Business logic for BE-P1-04: anonymous trial feedback.
Routes in api/v1/trial.py must not contain business logic — call this instead.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import ACTION_TRIAL_FEEDBACK
from app.core.audit import log as audit_log
from app.core.redaction import redact
from app.models.trial_feedback import TrialFeedback


async def submit_feedback(
    db: AsyncSession,
    *,
    rating: int,
    comment: str | None,
) -> TrialFeedback:
    """
    Redact `comment` and persist an anonymous TrialFeedback row.

    The trial is public (no login), so there is no acting user: the audit entry
    is written with user_id=None. The TrialFeedback row itself never stored a
    user/case/patient reference anyway, so feedback content stays untraceable.
    """
    feedback = TrialFeedback(rating=rating, comment=redact(comment) if comment else comment)
    db.add(feedback)
    await db.flush()
    await audit_log(db, ACTION_TRIAL_FEEDBACK, resource_id=feedback.id)
    return feedback
