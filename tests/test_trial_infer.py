"""
tests/test_trial_infer.py

Covers BE-P1-03: ephemeral trial inference.

Contract under test:
  • POST /v1/trial/infer never persists a Case/Upload/InferenceRun row.
  • A clean image is put to S3 temporarily, dispatched to the AI service
    (reusing dispatch_inference/InferenceCompleteRequest), and the S3 object
    is ALWAYS deleted afterward (success, AI failure, or timeout).
  • A flagged (de-id incident) image is rejected 4xx BEFORE ever touching S3
    or the AI service, and logs a deid.incident audit entry.
  • The internal trial callback routes resolve the in-memory registry instead
    of writing to inference_runs.
"""

from __future__ import annotations

import io
import uuid
from unittest.mock import AsyncMock

from httpx import AsyncClient
from PIL import Image
from PIL.PngImagePlugin import PngInfo
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core import trial_registry
from app.models.inference_run import InferenceRun
from app.models.upload import Upload

SAMPLE_RESULT = {
    "model_version": "yolo11s-p2-2026-05-18",
    "inference_time_ms": 142.0,
    "image_width": 512,
    "image_height": 768,
    "detections": [
        {
            "label": "Disc space narrowing",
            "label_vn": "Hẹp khoang gian đốt",
            "label_fr": "Pincement discal",
            "confidence": 0.87,
            "bbox": {"x1": 120.0, "y1": 880.0, "x2": 410.0, "y2": 980.0},
            "vertebra": "Lumbar",
        }
    ],
}


def _clean_png_bytes() -> bytes:
    img = Image.new("L", (16, 16))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _flagged_png_bytes() -> bytes:
    img = Image.new("L", (16, 16))
    buf = io.BytesIO()
    meta = PngInfo()
    meta.add_text("Author", "Nguyen Van A")
    img.save(buf, "PNG", pnginfo=meta)
    return buf.getvalue()


def _resolve_on_dispatch(**_result_kwargs):
    """Build a mock_dispatch side_effect that resolves trial_registry synchronously,
    mirroring Modal's real contract: the callback fires BEFORE dispatch returns."""

    async def _side_effect(run_id, s3_key, callback_url, callback_error_url, **kwargs):
        trial_registry.resolve(str(run_id), result=SAMPLE_RESULT, error=None)
        return True

    return _side_effect


# ── Happy path ──────────────────────────────────────────────────────────────────


async def test_infer_returns_result_and_touches_no_persistent_tables(
    client: AsyncClient, db_session: AsyncSession, mock_dispatch: AsyncMock, mock_s3
) -> None:
    mock_dispatch.side_effect = _resolve_on_dispatch()

    before = await db_session.scalar(select(func.count()).select_from(InferenceRun))
    before_uploads = await db_session.scalar(select(func.count()).select_from(Upload))

    resp = await client.post(
        "/v1/trial/infer",
        files={"file": ("xray.png", _clean_png_bytes(), "image/png")},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["model_version"] == SAMPLE_RESULT["model_version"]
    assert len(body["detections"]) == 1

    after = await db_session.scalar(select(func.count()).select_from(InferenceRun))
    after_uploads = await db_session.scalar(select(func.count()).select_from(Upload))
    assert after == before
    assert after_uploads == before_uploads

    mock_s3["put_object"].assert_called_once()
    mock_s3["delete_object"].assert_called_once()


async def test_infer_works_without_authentication(
    anon_client: AsyncClient, mock_dispatch: AsyncMock, mock_s3
) -> None:
    """The trial is public — inference must run with no session at all."""
    mock_dispatch.side_effect = _resolve_on_dispatch()

    resp = await anon_client.post(
        "/v1/trial/infer",
        files={"file": ("xray.png", _clean_png_bytes(), "image/png")},
    )

    assert resp.status_code == 200
    assert resp.json()["model_version"] == SAMPLE_RESULT["model_version"]


# ── De-id detector fires ──────────────────────────────────────────────────────


async def test_infer_rejects_flagged_image_before_touching_ai_or_s3(
    client: AsyncClient, mock_dispatch: AsyncMock, mock_s3
) -> None:
    resp = await client.post(
        "/v1/trial/infer",
        files={"file": ("xray.png", _flagged_png_bytes(), "image/png")},
    )

    assert 400 <= resp.status_code < 500
    mock_dispatch.assert_not_called()
    mock_s3["put_object"].assert_not_called()


# ── AI dispatch failure ────────────────────────────────────────────────────────


async def test_infer_returns_502_when_dispatch_fails(client: AsyncClient, mock_dispatch: AsyncMock, mock_s3) -> None:
    mock_dispatch.return_value = False

    resp = await client.post(
        "/v1/trial/infer",
        files={"file": ("xray.png", _clean_png_bytes(), "image/png")},
    )

    assert resp.status_code == 502
    mock_s3["delete_object"].assert_called_once()


# ── Callback never arrives (timeout) ──────────────────────────────────────────


async def test_infer_returns_502_on_callback_timeout(
    client: AsyncClient, mock_dispatch: AsyncMock, mock_s3, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "TRIAL_SYNC_WAIT_SECONDS", 0.05)
    mock_dispatch.return_value = True  # "accepted" but never actually resolves the registry

    resp = await client.post(
        "/v1/trial/infer",
        files={"file": ("xray.png", _clean_png_bytes(), "image/png")},
    )

    assert resp.status_code == 502
    mock_s3["delete_object"].assert_called_once()


# ── Oversized upload rejected before reading ──────────────────────────────────


async def test_infer_rejects_oversized_file_before_delegating(
    client: AsyncClient, mock_dispatch: AsyncMock, mock_s3, monkeypatch
) -> None:
    from app.api.v1 import trial as trial_routes
    from app.services import trial_inference_service as svc

    monkeypatch.setattr(svc, "MAX_BYTES", 10)
    spy = AsyncMock()
    monkeypatch.setattr(trial_routes.trial_inference_service, "run_inference", spy)

    resp = await client.post(
        "/v1/trial/infer",
        files={"file": ("xray.png", _clean_png_bytes(), "image/png")},
    )

    assert resp.status_code == 400
    spy.assert_not_called()  # route rejected on file.size before reading/delegating


# ── Registry resolves with null result (defensive) ────────────────────────────


async def test_infer_returns_502_when_result_is_null(
    client: AsyncClient, mock_dispatch: AsyncMock, mock_s3, monkeypatch
) -> None:
    from app.core import trial_registry

    async def _wait_for_null(run_id, *, timeout):
        return None, None

    monkeypatch.setattr(trial_registry, "wait_for", _wait_for_null)
    mock_dispatch.return_value = True

    resp = await client.post(
        "/v1/trial/infer",
        files={"file": ("xray.png", _clean_png_bytes(), "image/png")},
    )

    assert resp.status_code == 502
    mock_s3["delete_object"].assert_called_once()


# ── Internal trial callback routes ────────────────────────────────────────────


async def test_internal_trial_complete_requires_callback_token(client: AsyncClient) -> None:
    run_id = uuid.uuid4()
    resp = await client.post(
        f"/v1/internal/trial/runs/{run_id}/complete",
        json=SAMPLE_RESULT,
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert resp.status_code == 401


async def test_internal_trial_complete_resolves_registry(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(settings, "BACKEND_CALLBACK_TOKEN", "test-callback-token")
    run_id = uuid.uuid4()
    trial_registry.register(str(run_id))

    resp = await client.post(
        f"/v1/internal/trial/runs/{run_id}/complete",
        json=SAMPLE_RESULT,
        headers={"Authorization": "Bearer test-callback-token"},
    )
    assert resp.status_code == 200

    result, error = await trial_registry.wait_for(str(run_id), timeout=1)
    assert error is None
    assert result["model_version"] == SAMPLE_RESULT["model_version"]


async def test_internal_trial_fail_resolves_registry_with_error(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(settings, "BACKEND_CALLBACK_TOKEN", "test-callback-token")
    run_id = uuid.uuid4()
    trial_registry.register(str(run_id))

    resp = await client.post(
        f"/v1/internal/trial/runs/{run_id}/fail",
        json={"error_message": "model exploded"},
        headers={"Authorization": "Bearer test-callback-token"},
    )
    assert resp.status_code == 200

    result, error = await trial_registry.wait_for(str(run_id), timeout=1)
    assert result is None
    assert error == "model exploded"
