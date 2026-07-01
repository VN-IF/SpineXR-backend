"""
tests/test_agent_client.py

Pure unit tests for app.core.agent_client — httpx client for the LLM agent
service (BE-P1-05). No real network: httpx.MockTransport stands in for the
agent server, injected via the `transport=` parameter both functions accept.

Contract (PHASE1_BACKEND.md §4):
  • stream_chat()      POST {AGENT_SERVICE_URL}/v1/chat/respond, proxies the
                        raw SSE byte stream verbatim. NO retry. A connection
                        failure yields one synthesized `event: error` chunk
                        instead of raising, so the route can proxy uniformly.
  • generate_report()  POST {AGENT_SERVICE_URL}/v1/report/generate, returns
                        the parsed {"text", "verdict"} JSON. Transient
                        failures (5xx / timeout) retry with backoff; 4xx does
                        not retry.
"""

from __future__ import annotations

import json

import httpx
import pytest

from app.config import settings
from app.core import agent_client

SAMPLE_RESULT_JSON = {"model_version": "yolo11s", "detections": []}


def _sse_transport(chunks: list[bytes], *, captured: list[httpx.Request] | None = None) -> httpx.MockTransport:
    async def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        return httpx.Response(200, content=b"".join(chunks), headers={"content-type": "text/event-stream"})

    return httpx.MockTransport(handler)


# ── stream_chat ────────────────────────────────────────────────────────────────


async def test_stream_chat_proxies_raw_sse_bytes() -> None:
    chunks = [b'event: token\ndata: {"text":"Hello"}\n\n', b"event: done\ndata: {}\n\n"]
    transport = _sse_transport(chunks)

    received = b""
    async for chunk in agent_client.stream_chat(
        result_json=SAMPLE_RESULT_JSON,
        history=[],
        message="what does this mean?",
        language="en",
        transport=transport,
    ):
        received += chunk

    assert received == b"".join(chunks)


async def test_stream_chat_sends_expected_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "AGENT_SERVICE_TOKEN", "svc-token")
    monkeypatch.setattr(settings, "AGENT_SERVICE_URL", "http://agent.test")
    captured: list[httpx.Request] = []
    transport = _sse_transport([b"event: done\ndata: {}\n\n"], captured=captured)

    async for _ in agent_client.stream_chat(
        result_json=SAMPLE_RESULT_JSON,
        history=[{"role": "user", "content": "hi"}],
        message="redacted message",
        language="vi",
        transport=transport,
    ):
        pass

    assert len(captured) == 1
    req = captured[0]
    assert req.url == "http://agent.test/v1/chat/respond"
    assert req.headers["authorization"] == "Bearer svc-token"
    body = json.loads(req.content)
    assert body["result_json"] == SAMPLE_RESULT_JSON
    assert body["history"] == [{"role": "user", "content": "hi"}]
    assert body["message"] == "redacted message"
    assert body["language"] == "vi"


async def test_stream_chat_yields_error_event_on_connection_failure() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    transport = httpx.MockTransport(handler)

    received = b""
    async for chunk in agent_client.stream_chat(
        result_json=SAMPLE_RESULT_JSON,
        history=[],
        message="hi",
        language="vi",
        transport=transport,
    ):
        received += chunk

    assert received.startswith(b"event: error\n")
    assert b'"code": "agent_error"' in received or b'"code":"agent_error"' in received


async def test_stream_chat_yields_error_event_on_non_2xx_status() -> None:
    """A non-2xx agent response must NOT be proxied verbatim as SSE token data;
    it becomes a synthesized error event instead."""

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"detail": "internal boom"})

    transport = httpx.MockTransport(handler)

    received = b""
    async for chunk in agent_client.stream_chat(
        result_json=SAMPLE_RESULT_JSON,
        history=[],
        message="hi",
        language="vi",
        transport=transport,
    ):
        received += chunk

    assert received.startswith(b"event: error\n")
    assert b"internal boom" not in received  # raw error body is not leaked as SSE tokens


# ── generate_report ────────────────────────────────────────────────────────────


async def test_generate_report_returns_parsed_json() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"text": "Draft report", "verdict": {"severity": "low"}})

    transport = httpx.MockTransport(handler)

    result = await agent_client.generate_report(result_json=SAMPLE_RESULT_JSON, language="vi", transport=transport)

    assert result == {"text": "Draft report", "verdict": {"severity": "low"}}


async def test_generate_report_sends_expected_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "AGENT_SERVICE_TOKEN", "svc-token")
    monkeypatch.setattr(settings, "AGENT_SERVICE_URL", "http://agent.test")
    captured: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"text": "x", "verdict": {}})

    transport = httpx.MockTransport(handler)

    await agent_client.generate_report(result_json=SAMPLE_RESULT_JSON, language="fr", transport=transport)

    assert len(captured) == 1
    req = captured[0]
    assert req.url == "http://agent.test/v1/report/generate"
    assert req.headers["authorization"] == "Bearer svc-token"
    body = json.loads(req.content)
    assert body["result_json"] == SAMPLE_RESULT_JSON
    assert body["language"] == "fr"


async def test_generate_report_retries_transient_5xx_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_client, "_REPORT_RETRY_BACKOFFS", (0, 0))
    attempts = {"n": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] < 2:
            return httpx.Response(503)
        return httpx.Response(200, json={"text": "ok", "verdict": {}})

    transport = httpx.MockTransport(handler)

    result = await agent_client.generate_report(result_json=SAMPLE_RESULT_JSON, language="vi", transport=transport)

    assert result == {"text": "ok", "verdict": {}}
    assert attempts["n"] == 2


async def test_generate_report_raises_after_exhausting_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_client, "_REPORT_RETRY_BACKOFFS", (0, 0))

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    transport = httpx.MockTransport(handler)

    with pytest.raises(agent_client.AgentServiceError):
        await agent_client.generate_report(result_json=SAMPLE_RESULT_JSON, language="vi", transport=transport)


async def test_generate_report_does_not_retry_on_4xx() -> None:
    attempts = {"n": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        return httpx.Response(422, json={"detail": "bad language"})

    transport = httpx.MockTransport(handler)

    with pytest.raises(agent_client.AgentServiceError):
        await agent_client.generate_report(result_json=SAMPLE_RESULT_JSON, language="vi", transport=transport)

    assert attempts["n"] == 1
