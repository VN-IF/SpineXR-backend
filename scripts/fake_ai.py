"""
scripts/fake_ai.py — Simulates the AI inference service for manual smoke-testing.

Modes:
    python scripts/fake_ai.py                  # success callback after 5s  (AC1 async dispatch)
    python scripts/fake_ai.py --fail-callback  # error callback after 5s    (POST /internal/runs/{id}/fail)
    python scripts/fake_ai.py --no-callback    # never calls back            (AC5 timeout watcher)
    python scripts/fake_ai.py --delay 10       # change callback delay

One-time .env setup (then make stop && make dev):
    AI_SERVICE_URL=http://host.docker.internal:8001
    AI_SERVICE_TOKEN=test-token

For AC5, also set:
    AI_INFERENCE_TIMEOUT_SECONDS=5
"""

import argparse
import asyncio
import logging

import httpx
import uvicorn
from fastapi import FastAPI, Header, Request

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

app = FastAPI(title="Fake AI")


@app.post("/infer")
async def infer(request: Request, x_service_token: str = Header(...)):
    body = await request.json()
    run_id = body["run_id"]
    callback_url = body["callback_url"]
    callback_error_url = body["callback_error_url"]

    log.info("Job accepted   run_id=%s", run_id)

    if args.no_callback:
        log.info("  no-callback mode — will NOT call back (AC5)")
    elif args.fail_callback:
        log.info("  fail-callback mode — will call back via error URL")
        asyncio.create_task(_fire_fail_callback(run_id, callback_error_url, x_service_token))
    else:
        asyncio.create_task(_fire_success_callback(run_id, callback_url, x_service_token))

    return {"accepted": True}


async def _fire_success_callback(run_id: str, callback_url: str, token: str) -> None:
    log.info("Waiting %ds then calling back (success)  run_id=%s", args.delay, run_id)
    await asyncio.sleep(args.delay)

    # Shape matches the FE-06 contract:
    #   - detections (not bounding_boxes)
    #   - bbox uses {x1,y1,x2,y2} (not {x,y,w,h})
    #   - per-detection confidence and label
    #   - top-level metadata: model_version, inference_time_ms,
    #     image_width, image_height (used to scale bboxes to displayed pixels)
    #   - labels MUST be one of the 7 VinDr-SpineXR strings; anything else
    #     falls back to a literal display in the FE.
    payload = {
        "result_json": {
            "model_version": "yolov8m-spinexr-v0.1",
            "inference_time_ms": args.delay * 1000 + 240,
            "image_width": 512,
            "image_height": 768,
            "detections": [
                {
                    "label": "Disc space narrowing",
                    "confidence": 0.92,
                    "bbox": {"x1": 180, "y1": 280, "x2": 320, "y2": 330},
                },
                {
                    "label": "Disc space narrowing",
                    "confidence": 0.84,
                    "bbox": {"x1": 178, "y1": 360, "x2": 322, "y2": 408},
                },
                {
                    "label": "Osteophytes",
                    "confidence": 0.61,
                    "bbox": {"x1": 160, "y1": 220, "x2": 200, "y2": 268},
                },
                {
                    "label": "Spondylolysthesis",
                    "confidence": 0.43,
                    "bbox": {"x1": 190, "y1": 440, "x2": 330, "y2": 510},
                },
            ],
        }
    }
    await _post_callback(run_id, callback_url, payload, token)


async def _fire_fail_callback(run_id: str, callback_error_url: str, token: str) -> None:
    log.info("Waiting %ds then calling back (fail)  run_id=%s", args.delay, run_id)
    await asyncio.sleep(args.delay)

    payload = {"error_message": "AI inference failed: model returned invalid output"}
    await _post_callback(run_id, callback_error_url, payload, token)


async def _post_callback(run_id: str, url: str, payload: dict, token: str) -> None:
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                url,
                json=payload,
                headers={"X-Service-Token": token},
            )
            log.info("Callback done  run_id=%s  →  HTTP %d", run_id, r.status_code)
    except Exception as exc:
        log.error("Callback failed  run_id=%s  %s", run_id, exc)


if __name__ == "__main__":
    if args.no_callback:
        mode = "no-callback (AC5 timeout)"
    elif args.fail_callback:
        mode = f"fail-callback after {args.delay}s (test /fail endpoint)"
    else:
        mode = f"success-callback after {args.delay}s (AC1 async)"
    log.info("=== Fake AI service | mode: %s ===", mode)
    log.info("Listening on :8001 — backend must point AI_SERVICE_URL=http://host.docker.internal:8001")
    uvicorn.run(app, host="0.0.0.0", port=8001, log_level="warning")
