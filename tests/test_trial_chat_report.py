"""
tests/test_trial_chat_report.py

Covers BE-P1-05: POST /v1/trial/chat (SSE) and POST /v1/trial/report.

Contract under test:
  • chat input is redacted BEFORE it reaches the agent (BE-P1-02 applied).
  • the route proxies the agent's SSE bytes verbatim.
  • language defaults to "vi"; an out-of-set value is rejected 422 before
    ever reaching the agent (backend validates, per PHASE1_BACKEND.md §4).
  • report failures from the agent surface as 502, not 500.
"""

from __future__ import annotations

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import agent_client
from app.schemas.trial import ChatMessage
from app.services import trial_agent_service

SAMPLE_RESULT_JSON = {"model_version": "yolo11s", "detections": []}


async def _fake_stream_chat(**kwargs):
    yield b'event: token\ndata: {"text":"Hello"}\n\n'
    yield b"event: done\ndata: {}\n\n"


# ── chat ──────────────────────────────────────────────────────────────────────


async def test_chat_redacts_message_before_forwarding(db_session: AsyncSession, monkeypatch) -> None:
    captured = {}

    async def _capturing_stream_chat(**kwargs):
        captured.update(kwargs)
        yield b"event: done\ndata: {}\n\n"

    monkeypatch.setattr(agent_client, "stream_chat", _capturing_stream_chat)

    stream = await trial_agent_service.chat(
        db_session,
        result_json=SAMPLE_RESULT_JSON,
        history=[],
        message="BN Nguyễn Văn A, SĐT 0912345678",
        language="vi",
    )
    async for _ in stream:
        pass

    assert "0912345678" not in captured["message"]
    assert "[SĐT]" in captured["message"]


async def test_chat_redacts_user_history_content(db_session: AsyncSession, monkeypatch) -> None:
    """Prior user turns (kept unredacted by the frontend) must be redacted before
    they reach the agent — otherwise PII leaks on every multi-turn chat."""
    captured = {}

    async def _capturing_stream_chat(**kwargs):
        captured.update(kwargs)
        yield b"event: done\ndata: {}\n\n"

    monkeypatch.setattr(agent_client, "stream_chat", _capturing_stream_chat)

    stream = await trial_agent_service.chat(
        db_session,
        result_json=SAMPLE_RESULT_JSON,
        history=[
            ChatMessage(role="user", content="BN Nguyễn Văn A, SĐT 0912345678"),
            ChatMessage(role="assistant", content="Tôi đã xem, đây là mô tả."),
        ],
        message="câu hỏi mới",
        language="vi",
    )
    async for _ in stream:
        pass

    fwd = captured["history"]
    assert "0912345678" not in fwd[0]["content"]
    assert "[SĐT]" in fwd[0]["content"]
    # assistant turns are agent-generated, left untouched
    assert fwd[1]["content"] == "Tôi đã xem, đây là mô tả."


async def test_chat_route_proxies_sse_bytes(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(agent_client, "stream_chat", lambda **kwargs: _fake_stream_chat(**kwargs))

    resp = await client.post(
        "/v1/trial/chat",
        json={"result_json": SAMPLE_RESULT_JSON, "history": [], "message": "what is this?", "language": "en"},
    )

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert b"event: token" in resp.content
    assert b"event: done" in resp.content


async def test_chat_route_works_without_authentication(anon_client: AsyncClient, monkeypatch) -> None:
    """The trial is public — chat must stream with no session at all."""
    monkeypatch.setattr(agent_client, "stream_chat", _fake_stream_chat)

    resp = await anon_client.post(
        "/v1/trial/chat",
        json={"result_json": SAMPLE_RESULT_JSON, "history": [], "message": "hi", "language": "vi"},
    )
    assert resp.status_code == 200
    assert b"event: token" in resp.content


async def test_chat_route_rejects_invalid_language(client: AsyncClient) -> None:
    resp = await client.post(
        "/v1/trial/chat",
        json={"result_json": SAMPLE_RESULT_JSON, "history": [], "message": "hi", "language": "de"},
    )
    assert resp.status_code == 422


async def test_chat_route_defaults_language_to_vi(client: AsyncClient, monkeypatch) -> None:
    captured = {}

    async def _capturing_stream_chat(**kwargs):
        captured.update(kwargs)
        yield b"event: done\ndata: {}\n\n"

    monkeypatch.setattr(agent_client, "stream_chat", _capturing_stream_chat)

    resp = await client.post(
        "/v1/trial/chat",
        json={"result_json": SAMPLE_RESULT_JSON, "history": [], "message": "hi"},
    )
    assert resp.status_code == 200
    assert captured["language"] == "vi"


# ── report ────────────────────────────────────────────────────────────────────


async def test_report_route_returns_agent_response(client: AsyncClient, monkeypatch) -> None:
    async def _fake_generate_report(**kwargs):
        return {"text": "Draft report", "verdict": {"severity": "low"}}

    monkeypatch.setattr(agent_client, "generate_report", _fake_generate_report)

    resp = await client.post(
        "/v1/trial/report",
        json={"result_json": SAMPLE_RESULT_JSON, "language": "fr"},
    )

    assert resp.status_code == 200
    assert resp.json() == {"text": "Draft report", "verdict": {"severity": "low"}}


async def test_report_route_returns_502_on_agent_failure(client: AsyncClient, monkeypatch) -> None:
    async def _failing_generate_report(**kwargs):
        raise agent_client.AgentServiceError("agent is down")

    monkeypatch.setattr(agent_client, "generate_report", _failing_generate_report)

    resp = await client.post(
        "/v1/trial/report",
        json={"result_json": SAMPLE_RESULT_JSON, "language": "vi"},
    )

    assert resp.status_code == 502
