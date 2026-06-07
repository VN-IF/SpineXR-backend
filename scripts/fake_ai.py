"""
scripts/fake_ai.py — Simulates the Modal AI inference service for manual smoke-testing.

Mirrors the real Modal contract:
  - POST / with Authorization: Bearer {BACKEND_SERVICE_TOKEN}
  - Runs synchronously: awaits the callback before returning {"status": "ok"|"error", "run_id": "..."}
  - Callback POSTs use Authorization: Bearer {BACKEND_CALLBACK_TOKEN}
  - Success body has top-level model_version/inference_time_ms/image_{width,height}/detections[]

Modes:
    python scripts/fake_ai.py                  # success callback after 5s  (AC1 async dispatch)
    python scripts/fake_ai.py --fail-callback  # error callback after 5s    (POST /internal/runs/{id}/fail)
    python scripts/fake_ai.py --no-callback    # never calls back            (AC5 timeout watcher)
    python scripts/fake_ai.py --delay 10       # change callback delay

One-time .env setup (then make stop && make dev):
    SPINEXR_AI_URL=http://host.docker.internal:8001
    BACKEND_SERVICE_TOKEN=test-service-token
    BACKEND_CALLBACK_TOKEN=test-callback-token

For AC5, also set:
    AI_INFERENCE_TIMEOUT_SECONDS=5
"""

import argparse
import asyncio
import logging
import os

import httpx
import uvicorn
from fastapi import FastAPI, Header, HTTPException, Request

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("fake_ai")

parser = argparse.ArgumentParser()
parser.add_argument(
    "--no-callback",
    action="store_true",
    help="Never call back — for AC5 timeout test",
)
parser.add_argument(
    "--fail-callback",
    action="store_true",
    help="Call back via callback_error_url — tests POST /v1/internal/runs/{id}/fail",
)
parser.add_argument(
    "--delay",
    type=int,
    default=5,
    metavar="SECS",
    help="Seconds before calling back (default: 5)",
)
args = parser.parse_args()

# Tokens shared with the backend. In real Modal these come from the
# `spinexr-auth-{env}` secret; here they come from env so dev can override.
SERVICE_TOKEN = os.environ.get("BACKEND_SERVICE_TOKEN", "test-service-token")
CALLBACK_TOKEN = os.environ.get("BACKEND_CALLBACK_TOKEN", "test-callback-token")

app = FastAPI(title="Fake AI")


@app.post("/")
async def predict(request: Request, authorization: str = Header(...)):
    expected = f"Bearer {SERVICE_TOKEN}"
    if authorization != expected:
        raise HTTPException(status_code=401, detail="Unauthorized")

    body = await request.json()
    run_id = body["run_id"]
    callback_url = body["callback_url"]
    callback_error_url = body["callback_error_url"]

    log.info("Job accepted   run_id=%s", run_id)

    # Real Modal runs synchronously — we await the callback then return.
    if args.no_callback:
        log.info("  no-callback mode — sleeping %ds then returning without callback (AC5)", args.delay)
        await asyncio.sleep(args.delay)
        return {"status": "ok", "run_id": run_id}

    if args.fail_callback:
        log.info("  fail-callback mode — will call back via error URL")
        await _fire_fail_callback(run_id, callback_error_url)
        return {"status": "error", "run_id": run_id}

    await _fire_success_callback(run_id, callback_url)
    return {"status": "ok", "run_id": run_id}


async def _fire_success_callback(run_id: str, callback_url: str) -> None:
    log.info("Waiting %ds then calling back (success)  run_id=%s", args.delay, run_id)
    await asyncio.sleep(args.delay)

    # Top-level fields per Modal contract (NOT wrapped in result_json).
    # Labels must be one of the 7 VinDr-SpineXR classes; label_vn/label_fr/vertebra
    # are optional and may be null.
    payload = {
        "model_version": "yolo11s-p2-2026-05-18",
        "inference_time_ms": float(args.delay * 1000 + 240),
        "image_width": 512,
        "image_height": 768,
        "detections": [
            {
                "label": "Disc space narrowing",
                "label_vn": "Hẹp khoang đĩa đệm",
                "label_fr": "Pincement discal",
                "confidence": 0.92,
                "bbox": {"x1": 180, "y1": 280, "x2": 320, "y2": 330},
                "vertebra": "Lumbar",
            },
            {
                "label": "Disc space narrowing",
                "label_vn": "Hẹp khoang đĩa đệm",
                "label_fr": "Pincement discal",
                "confidence": 0.84,
                "bbox": {"x1": 178, "y1": 360, "x2": 322, "y2": 408},
                "vertebra": "Lumbar",
            },
            {
                "label": "Osteophytes",
                "label_vn": "Gai xương cột sống",
                "label_fr": "Ostéophytes",
                "confidence": 0.61,
                "bbox": {"x1": 160, "y1": 220, "x2": 200, "y2": 268},
                "vertebra": "Thoracic",
            },
            {
                "label": "Spondylolysthesis",
                "label_vn": "Trượt đốt sống",
                "label_fr": "Spondylolisthésis",
                "confidence": 0.43,
                "bbox": {"x1": 190, "y1": 440, "x2": 330, "y2": 510},
                "vertebra": None,
            },
        ],
    }
    await _post_callback(run_id, callback_url, payload)


async def _fire_fail_callback(run_id: str, callback_error_url: str) -> None:
    log.info("Waiting %ds then calling back (fail)  run_id=%s", args.delay, run_id)
    await asyncio.sleep(args.delay)

    payload = {"error_message": "AI inference failed: model returned invalid output"}
    await _post_callback(run_id, callback_error_url, payload)


async def _post_callback(run_id: str, url: str, payload: dict) -> None:
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                url,
                json=payload,
                headers={"Authorization": f"Bearer {CALLBACK_TOKEN}"},
            )
            log.info("Callback done  run_id=%s  →  HTTP %d", run_id, r.status_code)
    except Exception as exc:
        log.error("Callback failed  run_id=%s  %s", run_id, exc)


if __name__ == "__main__":
    if args.no_callback:
        mode = f"no-callback (AC5 timeout) — will sleep {args.delay}s then return ok"
    elif args.fail_callback:
        mode = f"fail-callback after {args.delay}s (test /fail endpoint)"
    else:
        mode = f"success-callback after {args.delay}s (AC1 async)"
    log.info("=== Fake AI service | mode: %s ===", mode)
    log.info("Listening on :8001 — backend must point SPINEXR_AI_URL=http://host.docker.internal:8001")
    log.info("Service token: %s…  Callback token: %s…", SERVICE_TOKEN[:6], CALLBACK_TOKEN[:6])
    uvicorn.run(app, host="0.0.0.0", port=8001, log_level="warning")
