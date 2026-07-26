"""
app/core/deid_detector.py

Supervisory de-identification detector for Trial (Phase 1).

De-identification of X-ray images is the FRONTEND's job: the doctor manually
redacts (draws over) any visible patient text before upload.  This module is the
backend's *safety net* for the one thing manual pixel-redaction CANNOT cover —
residual identifying information in the image METADATA (EXIF tags / PNG text
chunks), which is invisible to the doctor.  A "flagged" result means such
metadata leaked through: the caller must discard the image and log a
`deid.incident` (never forward it).

Note: automatic burned-in-text OCR was removed on 2026-07-02.  De-id is now
purely manual redaction on the frontend, so the backend no longer OCRs image
pixels — only their metadata.

Design notes
------------
  • Pure, synchronous, CPU-bound — like `app/core/dicom.py`.  Async callers must
    wrap `detect(...)` in `asyncio.to_thread(...)`.
  • The result carries only category reasons (e.g. "metadata_pii_pattern"),
    NEVER the detected PII content, and this module never logs PII content.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Literal

from PIL import Image

from app.core.redaction import contains_pii

# ── Reason categories (safe to log / return — never contain PII content) ──────
REASON_METADATA_TAG = "metadata_identifying_tag"
REASON_METADATA_PII = "metadata_pii_pattern"

# EXIF tag ids that carry person/free-text identifying info (not device specs).
_IDENTIFYING_EXIF_TAGS: frozenset[int] = frozenset(
    {
        0x010E,  # ImageDescription
        0x013B,  # Artist
        0x8298,  # Copyright
        0x9286,  # UserComment
        0x9C9B,  # XPTitle
        0x9C9C,  # XPComment
        0x9C9D,  # XPAuthor
        0x9C9E,  # XPKeywords
        0x9C9F,  # XPSubject
        0xA430,  # CameraOwnerName
        0xA431,  # BodySerialNumber
    }
)

# PNG/info text keys treated as identifying when present and non-empty.
_IDENTIFYING_INFO_KEYS: frozenset[str] = frozenset(
    {"author", "artist", "comment", "description", "title", "copyright", "owner", "name", "patient", "email", "creator"}
)


@dataclass(frozen=True)
class DeidResult:
    """Outcome of a de-id inspection. `reasons` holds categories only, no PII."""

    status: Literal["clean", "flagged"]
    reasons: tuple[str, ...]


def _is_nonempty(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, bytes):
        return bool(value.strip(b"\x00 "))
    return bool(str(value).strip())


def _open_image(image_bytes: bytes) -> Image.Image | None:
    """Best-effort open. Returns None for bytes Pillow cannot identify."""
    try:
        return Image.open(BytesIO(image_bytes))
    except Exception:
        # Format validation is the endpoint's concern; an unreadable image
        # simply yields no metadata signal here.
        return None


def _scan_metadata(img: Image.Image) -> set[str]:
    reasons: set[str] = set()

    try:
        exif = img.getexif()
    except Exception:
        exif = {}
    for tag_id, value in exif.items():
        if tag_id in _IDENTIFYING_EXIF_TAGS and _is_nonempty(value):
            reasons.add(REASON_METADATA_TAG)
        if isinstance(value, str) and contains_pii(value):
            reasons.add(REASON_METADATA_PII)

    for key, value in img.info.items():
        if not isinstance(value, str):
            continue
        if key.lower() in _IDENTIFYING_INFO_KEYS and value.strip():
            reasons.add(REASON_METADATA_TAG)
        if contains_pii(value):
            reasons.add(REASON_METADATA_PII)

    return reasons


def detect(image_bytes: bytes) -> DeidResult:
    """
    Inspect an image's METADATA for residual patient-identifying information.

    Parameters
    ----------
    image_bytes : bytes
        Raw JPEG/PNG bytes received from the frontend (already de-identified
        client-side by manual redaction).

    Returns
    -------
    DeidResult
        status "flagged" if any identifying metadata signal fired, else "clean".
        `reasons` contains only category strings — never the detected PII content.
    """
    reasons: set[str] = set()

    img = _open_image(image_bytes)
    if img is not None:
        reasons |= _scan_metadata(img)

    status: Literal["clean", "flagged"] = "flagged" if reasons else "clean"
    return DeidResult(status=status, reasons=tuple(sorted(reasons)))
