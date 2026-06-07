from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class InferenceRunOut(BaseModel):
    id: uuid.UUID
    upload_id: uuid.UUID
    status: str
    result_json: dict | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class InferenceRunSummary(BaseModel):
    """
    Lightweight projection of InferenceRun used as `latest_run` on UploadOut.
    Intentionally omits `result_json` so list-upload responses stay small;
    the full result is fetched via GET /v1/runs/{run_id}.
    """

    id: uuid.UUID
    status: str
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None

    model_config = {"from_attributes": True}


class DetectionBbox(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float


class Detection(BaseModel):
    label: str
    label_vn: str | None = None
    label_fr: str | None = None
    confidence: float
    bbox: DetectionBbox
    vertebra: str | None = None  # "Cervical"|"Thoracic"|"Lumbar"|"Sacrum"|None


class InferenceCompleteRequest(BaseModel):
    """
    Modal AI success callback body. Fields are top-level (NOT nested in
    `result_json`) — backend dumps the validated model into the JSONB column.
    """

    # `model_version` collides with Pydantic V2's reserved `model_` namespace —
    # disable the warning since this name is part of the wire contract.
    model_config = {"protected_namespaces": ()}

    model_version: str
    inference_time_ms: float
    image_width: int
    image_height: int
    detections: list[Detection]


class InferenceFailRequest(BaseModel):
    error_message: str
