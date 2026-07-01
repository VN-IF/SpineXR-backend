"""
app/services/trial_agent_service.py

Business logic for BE-P1-05: chat (SSE) + report generation via the LLM agent.
Route in api/v1/trial.py must not contain business logic — call this instead.

Architecture note on chat() and DB sessions
--------------------------------------------
StreamingResponse iterates its generator AFTER the route handler returns —
by then FastAPI has already torn down the `get_db()` dependency for this
request. So chat() does its DB work (redact is pure, audit is a real write)
SYNCHRONOUSLY here and returns a plain async generator (agent_client.stream_chat)
that touches no DB session at all. This also means the audit records that a
chat was ATTEMPTED, not that it completed — the agent's response isn't
persisted anywhere in GĐ1 regardless (stateless agent, no chat history table).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from app.core import agent_client
from app.core.audit import ACTION_TRIAL_CHAT, ACTION_TRIAL_REPORT
from app.core.audit import log as audit_log
from app.core.exceptions import bad_gateway
from app.core.redaction import redact

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.models.user import User
    from app.schemas.trial import ChatMessage


async def chat(
    db: AsyncSession,
    *,
    user: User,
    result_json: dict,
    history: list[ChatMessage],
    message: str,
    language: str,
) -> AsyncIterator[bytes]:
    """Redact `message` + prior user turns, audit the attempt, and return the agent's proxied SSE stream."""
    redacted_message = redact(message)
    await audit_log(db, ACTION_TRIAL_CHAT, user_id=user.id)

    return agent_client.stream_chat(
        result_json=result_json,
        history=_redact_history(history),
        message=redacted_message,
        language=language,
    )


def _redact_history(history: list[ChatMessage]) -> list[dict]:
    """
    Redact the content of every `user` turn before it reaches the agent.

    The frontend keeps history in its ORIGINAL (unredacted) form and re-sends it
    every turn (GĐ1 is stateless — no chat history table), so without this the
    PII redaction on `message` would be defeated on turn 2+. Assistant turns are
    agent-generated and left untouched.
    """
    out: list[dict] = []
    for item in history:
        data = item.model_dump()
        if data.get("role") == "user":
            data["content"] = redact(data["content"])
        out.append(data)
    return out


async def report(
    db: AsyncSession,
    *,
    user: User,
    result_json: dict,
    language: str,
) -> dict:
    """Generate a draft report via the agent. Raises 502 if the agent is unreachable/errors."""
    try:
        result = await agent_client.generate_report(result_json=result_json, language=language)
    except agent_client.AgentServiceError as exc:
        raise bad_gateway(str(exc), error_code="AGENT_UNAVAILABLE") from exc

    await audit_log(db, ACTION_TRIAL_REPORT, user_id=user.id)
    return result
