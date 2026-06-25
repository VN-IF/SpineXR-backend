"""
app/core/deid_detector.py

Supervisory de-identification detector for Trial (Phase 1).

De-identification of X-ray images is the FRONTEND's job (client-side, before
upload).  This module is the backend's *safety net*: it inspects an incoming
image and reports whether residual patient-identifying information slipped
through.  A "flagged" result means client de-id failed for this image — the
caller must discard the image and log a `deid.incident` (never forward it).

Two signal sources
------------------
  1. Residual metadata — EXIF tags / PNG text chunks that either are known
     identifying fields (Artist, ImageDescription, XPAuthor, ...) or whose text
     value matches a PII pattern (phone, email, national ID, ...).
  2. Burned-in text — characters rendered into the pixels (a name banner, a
     patient-ID strip).  Detected by running OCR over the image and matching the
     extracted text against the same PII pattern set.

Design notes
------------
  • Pure, synchronous, CPU-bound — like `app/core/dicom.py`.  Async callers must
    wrap `detect(...)` in `asyncio.to_thread(...)`.
  • OCR is injected as a callable (`ocr: bytes -> str`) so tests run without a
    Tesseract binary.  The default backend lazily imports pytesseract and
    DEGRADES GRACEFULLY: if the binary/library is missing it returns "" and the
    metadata check still runs.  OCR is supervisory, not the primary de-id gate.
  • The result carries only category reasons (e.g. "burned_in_pii"), NEVER the
    detected PII content, and this module never logs PII content.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from typing import Literal

from PIL import Image

from app.core.redaction import contains_pii

logger = logging.getLogger(__name__)

OcrFn = Callable[[bytes], str]

# ── Reason categories (safe to log / return — never contain PII content) ──────
REASON_METADATA_TAG = "metadata_identifying_tag"
REASON_METADATA_PII = "metadata_pii_pattern"
REASON_BURNED_IN_PII = "burned_in_pii"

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

_tesseract_warned = False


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


def _default_ocr(image_bytes: bytes) -> str:
    """
    Extract text via pytesseract. Returns "" (and warns once) if the library or
    the Tesseract binary is unavailable, so detection degrades to metadata-only.
    """
    global _tesseract_warned
    try:
        import pytesseract  # noqa: PLC0415  (lazy: optional/heavy dependency)

        with Image.open(BytesIO(image_bytes)) as img:
            return pytesseract.image_to_string(img)
    except Exception as exc:  # noqa: BLE001
        if not _tesseract_warned:
            _tesseract_warned = True
            logger.warning("OCR unavailable, de-id detector running metadata-only: %s", type(exc).__name__)
        return ""


def detect(image_bytes: bytes, *, ocr: OcrFn | None = None) -> DeidResult:
    """
    Inspect an image for residual patient-identifying information.

    Parameters
    ----------
    image_bytes : bytes
        Raw JPEG/PNG bytes received from the frontend (already de-identified).
    ocr : OcrFn | None
        Optional OCR backend (`bytes -> str`). Defaults to a pytesseract-backed
        callable that degrades to "" when no engine is installed.

    Returns
    -------
    DeidResult
        status "flagged" if any signal fired, else "clean". `reasons` contains
        only category strings — never the detected PII content.
    """
    reasons: set[str] = set()

    img = _open_image(image_bytes)
    if img is not None:
        reasons |= _scan_metadata(img)

    ocr_fn = ocr if ocr is not None else _default_ocr
    try:
        text = ocr_fn(image_bytes)
    except Exception:  # noqa: BLE001
        text = ""
    if text and contains_pii(text):
        reasons.add(REASON_BURNED_IN_PII)

    status: Literal["clean", "flagged"] = "flagged" if reasons else "clean"
    return DeidResult(status=status, reasons=tuple(sorted(reasons)))
