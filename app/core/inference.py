"""
app/core/inference.py

Thin client for dispatching inference jobs to the AI service (Modal.com).

The function is fire-and-forget-safe: it returns True/False and never raises,
so callers can handle failures gracefully without try/except boilerplate.
"""

import logging
import uuid

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# Dispatch timeout is intentionally short (10 s) — we're only waiting for the
# AI service to acknowledge the job, not for the inference result itself.
_DISPATCH_TIMEOUT = 10.0


async def dispatch_inference(
    run_id: uuid.UUID,
    s3_key: str,
    callback_url: str,
    callback_error_url: str,
) -> bool:
    """
    Send an inference job to the AI service.

    POST {AI_SERVICE_URL}/infer
    Body: {"run_id": "<uuid>", "s3_key": "<key>",
           "callback_url": "<url>", "callback_error_url": "<url>"}
    Auth: X-Service-Token header from AI_SERVICE_TOKEN

    Returns:
        True  – AI service accepted the job (2xx response).
        False – Any network error, timeout, or non-2xx response.
    """
    payload = {
        "run_id": str(run_id),
        "s3_key": s3_key,
        "callback_url": callback_url,
        "callback_error_url": callback_error_url,
    }
    headers = {"X-Service-Token": settings.AI_SERVICE_TOKEN}

    try:
        async with httpx.AsyncClient(timeout=_DISPATCH_TIMEOUT) as client:
            response = await client.post(
                f"{settings.AI_SERVICE_URL}/infer",
                json=payload,
                headers=headers,
            )
            response.raise_for_status()
            logger.info("Inference dispatched run_id=%s status=%s", run_id, response.status_code)
            return True

    except httpx.TimeoutException:
        logger.error("Inference dispatch timed out run_id=%s", run_id)
    except httpx.HTTPStatusError as exc:
        logger.error(
            "Inference dispatch HTTP error run_id=%s status=%s body=%s",
            run_id,
            exc.response.status_code,
            exc.response.text[:200],
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Inference dispatch unexpected error run_id=%s: %s", run_id, exc)

    return False
