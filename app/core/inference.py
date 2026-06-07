"""
app/core/inference.py

Thin client for dispatching inference jobs to the AI service (Modal.com).

The function is fire-and-forget-safe: it returns True/False and never raises,
so callers can handle failures gracefully without try/except boilerplate.

Contract (per AI team spec):
    POST {SPINEXR_AI_URL}                 — full Modal URL is the endpoint
    Auth: Authorization: Bearer {BACKEND_SERVICE_TOKEN}
    Body: {run_id, s3_key, callback_url, callback_error_url, upload_id, case_id}

    Modal endpoint runs SYNCHRONOUSLY — it returns AFTER firing the callback.
    Response: HTTP 200 with {"status": "ok"|"error", "run_id": "..."}
        - status=ok    → success callback already fired at callback_url
        - status=error → error callback already fired at callback_error_url
    Auth fail → HTTP 401 (no callback fires)
    5xx / timeout → infra issue, retry with backoff
"""

import asyncio
import logging
import uuid

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# Match Modal's /predict timeout. Cold start can take ~10-15s, so a short
# timeout here would cause spurious retries.
_DISPATCH_TIMEOUT = 60.0

# Retry only transient failures (5xx, timeout, network). Auth/4xx are
# persistent — no point retrying.
_RETRY_BACKOFFS = (2, 4, 8)  # seconds; len = max retries after first attempt


async def dispatch_inference(
    run_id: uuid.UUID,
    s3_key: str,
    callback_url: str,
    callback_error_url: str,
    upload_id: str = "",
    case_id: str = "",
) -> bool:
    """
    Send an inference job to the AI service.

    Returns:
        True  – Modal accepted the request (HTTP 200, regardless of
                whether the body status is "ok" or "error" — in both cases
                a callback has already been delivered to the backend).
        False – HTTP 401 (auth), persistent 5xx after retries, or
                persistent network failure. Caller should mark the run
                as failed since no callback will ever fire.
    """
    payload = {
        "run_id": str(run_id),
        "s3_key": s3_key,
        "callback_url": callback_url,
        "callback_error_url": callback_error_url,
        "upload_id": upload_id,
        "case_id": case_id,
    }
    headers = {"Authorization": f"Bearer {settings.BACKEND_SERVICE_TOKEN}"}

    # Attempts = 1 initial + len(_RETRY_BACKOFFS) retries.
    for attempt in range(len(_RETRY_BACKOFFS) + 1):
        try:
            async with httpx.AsyncClient(timeout=_DISPATCH_TIMEOUT) as client:
                response = await client.post(
                    settings.SPINEXR_AI_URL,
                    json=payload,
                    headers=headers,
                )

            if response.status_code == 200:
                try:
                    body = response.json()
                    body_status = body.get("status")
                except Exception:
                    body_status = "unknown"
                logger.info(
                    "Inference dispatched run_id=%s body_status=%s attempt=%d",
                    run_id,
                    body_status,
                    attempt + 1,
                )
                return True

            if response.status_code == 401:
                logger.error(
                    "Inference dispatch unauthorized run_id=%s — check BACKEND_SERVICE_TOKEN",
                    run_id,
                )
                return False

            if 500 <= response.status_code < 600:
                logger.warning(
                    "Inference dispatch HTTP %s run_id=%s attempt=%d body=%s",
                    response.status_code,
                    run_id,
                    attempt + 1,
                    response.text[:200],
                )
                if attempt < len(_RETRY_BACKOFFS):
                    await asyncio.sleep(_RETRY_BACKOFFS[attempt])
                    continue
                return False

            # Other 4xx — persistent client-side error, don't retry.
            logger.error(
                "Inference dispatch HTTP %s run_id=%s body=%s",
                response.status_code,
                run_id,
                response.text[:200],
            )
            return False

        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            logger.warning(
                "Inference dispatch %s run_id=%s attempt=%d",
                type(exc).__name__,
                run_id,
                attempt + 1,
            )
            if attempt < len(_RETRY_BACKOFFS):
                await asyncio.sleep(_RETRY_BACKOFFS[attempt])
                continue
            logger.error("Inference dispatch exhausted retries run_id=%s", run_id)
            return False

        except Exception as exc:  # noqa: BLE001
            logger.exception("Inference dispatch unexpected error run_id=%s: %s", run_id, exc)
            return False

    return False
