"""
app/core/agent_client.py

Thin httpx client for the Trial (Phase 1) LLM agent service — BE-P1-05.
See PHASE1_BACKEND.md §4 for the exact wire contract.

    POST {AGENT_SERVICE_URL}/v1/chat/respond     -> text/event-stream (proxy verbatim)
    POST {AGENT_SERVICE_URL}/v1/report/generate  -> {"text": ..., "verdict": {...}}

Both send `Authorization: Bearer {AGENT_SERVICE_TOKEN}`.

Design notes
------------
  • `transport=` is accepted by both functions purely for testing (injects an
    httpx.MockTransport instead of hitting the network). Production callers
    never pass it — `None` means "use httpx's real transport".
  • stream_chat() does NOT retry — retrying a partially-streamed LLM response
    would duplicate tokens already sent to the frontend. A connection failure
    yields ONE synthesized SSE `event: error` chunk (matching the doc's error
    event shape) instead of raising, so the caller can proxy the iterator
    uniformly whether it came from the agent or was synthesized here.
  • generate_report() retries transient failures (5xx / timeout / network)
    with manual backoff, mirroring core/inference.py's existing pattern in
    this codebase (not tenacity — that library isn't a project dependency and
    core/inference.py, the pattern this ticket points to, uses a manual loop).
"""

from __future__ import annotations

import asyncio
import json
import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

_CHAT_URL_PATH = "/v1/chat/respond"
_REPORT_URL_PATH = "/v1/report/generate"

# Retry only transient failures (5xx, timeout, network) for report generation.
# len() = max retries after the first attempt.
_REPORT_RETRY_BACKOFFS: tuple[float, ...] = (2, 4)


class AgentServiceError(Exception):
    """Raised when the agent service is unreachable or returns a non-2xx status."""


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.AGENT_SERVICE_TOKEN}"}


def _sse_error_event(message: str) -> bytes:
    payload = json.dumps({"code": "agent_error", "message": message})
    return f"event: error\ndata: {payload}\n\n".encode()


async def stream_chat(
    *,
    result_json: dict,
    history: list[dict],
    message: str,
    language: str,
    transport: httpx.AsyncBaseTransport | None = None,
):
    """
    Proxy the agent's chat SSE stream verbatim, chunk by chunk.

    `message` must already be redacted by the caller (BE-P1-02) — this
    function does not touch the content, only forwards it.
    """
    payload = {
        "result_json": result_json,
        "history": history,
        "message": message,
        "language": language,
    }
    try:
        async with httpx.AsyncClient(timeout=settings.AGENT_CHAT_TIMEOUT_SECONDS, transport=transport) as client:
            async with client.stream(
                "POST",
                f"{settings.AGENT_SERVICE_URL}{_CHAT_URL_PATH}",
                json=payload,
                headers=_headers(),
            ) as response:
                if response.status_code != 200:
                    # Non-2xx bodies are error payloads, not SSE — don't proxy
                    # them verbatim (the frontend would render them as tokens).
                    await response.aread()
                    logger.warning("Agent chat returned HTTP %s", response.status_code)
                    yield _sse_error_event(f"Agent service returned HTTP {response.status_code}")
                    return
                async for chunk in response.aiter_bytes():
                    yield chunk
    except httpx.HTTPError as exc:
        logger.warning("Agent chat stream failed: %s: %s", type(exc).__name__, exc)
        yield _sse_error_event(f"Agent service unreachable: {exc}")


async def generate_report(
    *,
    result_json: dict,
    language: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict:
    """POST /v1/report/generate and return the parsed {"text", "verdict"} body."""
    payload = {"result_json": result_json, "language": language}
    url = f"{settings.AGENT_SERVICE_URL}{_REPORT_URL_PATH}"

    last_exc: Exception | None = None
    for attempt in range(len(_REPORT_RETRY_BACKOFFS) + 1):
        try:
            async with httpx.AsyncClient(timeout=settings.AGENT_REPORT_TIMEOUT_SECONDS, transport=transport) as client:
                response = await client.post(url, json=payload, headers=_headers())
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            last_exc = exc
            if attempt < len(_REPORT_RETRY_BACKOFFS):
                await asyncio.sleep(_REPORT_RETRY_BACKOFFS[attempt])
                continue
            raise AgentServiceError(f"Agent report request failed: {exc}") from exc

        if response.status_code == 200:
            return response.json()

        if 500 <= response.status_code < 600 and attempt < len(_REPORT_RETRY_BACKOFFS):
            await asyncio.sleep(_REPORT_RETRY_BACKOFFS[attempt])
            continue

        raise AgentServiceError(f"Agent report request failed: HTTP {response.status_code}")

    raise AgentServiceError(f"Agent report request failed after retries: {last_exc}")
