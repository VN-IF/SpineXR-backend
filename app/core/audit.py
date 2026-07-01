"""
app/core/audit.py

Audit logging service.  All writes are fire-and-forget: errors are swallowed
so that a logging failure can NEVER crash business logic.

Usage:
    from app.core.audit import log, ACTION_CASE_CREATE

    await log(db, ACTION_CASE_CREATE, user_id=current_user.id, resource_id=case.id)
"""

import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

# ── Action constants ──────────────────────────────────────────────────────────
ACTION_CASE_CREATE = "case.create"
ACTION_UPLOAD_CREATE = "upload.create"
ACTION_UPLOAD_DELETE = "upload.delete"
ACTION_INFERENCE_START = "inference.start"
ACTION_INFERENCE_COMPLETE = "inference.complete"
ACTION_INFERENCE_FAIL = "inference.fail"
ACTION_INFERENCE_ACCEPT = "inference.accept"
ACTION_INFERENCE_REJECT = "inference.reject"
ACTION_RESULT_VIEW = "result.view"
ACTION_NOTE_UPDATE = "note.update"
ACTION_USER_INVITE = "user.invite"
ACTION_USER_ROLE_UPDATE = "user.role_update"
ACTION_USER_DEACTIVATE = "user.deactivate"
ACTION_USER_ACTIVATE = "user.activate"

# Trial (Phase 1) — see PHASE1_BACKEND.md. Metadata on these entries must
# NEVER contain PII content, only counts/categories (BE-P1-06 AC).
ACTION_TRIAL_INFER = "trial.infer"
ACTION_TRIAL_CHAT = "trial.chat"
ACTION_TRIAL_REPORT = "trial.report"
ACTION_TRIAL_FEEDBACK = "trial.feedback"
ACTION_DEID_INCIDENT = "deid.incident"


async def log(
    db: AsyncSession,
    action: str,
    *,
    user_id: uuid.UUID | None = None,
    resource_id: uuid.UUID | None = None,
    metadata: dict | None = None,
) -> None:
    """
    Insert an AuditLog row.  Silent-fail: never raises, never propagates.

    Args:
        db:          AsyncSession from the current request.
        action:      One of the ACTION_* constants above.
        user_id:     UUID of the acting user (nullable for system actions).
        resource_id: UUID of the primary resource being acted on.
        metadata:    Arbitrary JSON-serialisable dict for extra context.
    """
    try:
        # Import here to avoid circular imports at module load time.
        from app.models.audit_log import AuditLog

        entry = AuditLog(
            user_id=user_id,
            action=action,
            resource_id=resource_id,
            metadata_=metadata,
        )
        db.add(entry)
        await db.flush()  # persist within the caller's transaction
    except Exception as exc:  # noqa: BLE001
        # Log the failure but DO NOT re-raise – audit must never break the app.
        logger.exception("Audit log write failed (action=%s): %s", action, exc)
