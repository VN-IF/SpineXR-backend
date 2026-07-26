"""
tests/test_deid_detector.py

Pure unit tests for app.core.deid_detector — no OCR engine, no DB, no S3.

The detector is a *supervisory* metadata check: client-side de-identification
(manual redaction) already ran, so a "flagged" result means identifying
information leaked through the image's METADATA (EXIF tags / PNG text chunks) —
the one channel manual pixel-redaction cannot cover.  Tests cover the metadata
signals, resilience to garbage bytes, and — critically — that the result never
carries the PII content it detected.
"""

from __future__ import annotations

from io import BytesIO

import numpy as np
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from app.core import deid_detector

# EXIF tag ids used in tests.
_IMAGE_DESCRIPTION = 0x010E
_ARTIST = 0x013B


def _make_jpeg(*, exif_tags: dict[int, str] | None = None) -> bytes:
    arr = np.random.randint(0, 256, (16, 16, 3), dtype=np.uint8)
    img = Image.fromarray(arr, "RGB")
    buf = BytesIO()
    if exif_tags:
        exif = Image.Exif()
        for tag_id, value in exif_tags.items():
            exif[tag_id] = value
        img.save(buf, "JPEG", exif=exif.tobytes())
    else:
        img.save(buf, "JPEG")
    return buf.getvalue()


def _make_png(*, text: dict[str, str] | None = None) -> bytes:
    arr = np.random.randint(0, 256, (16, 16), dtype=np.uint8)
    img = Image.fromarray(arr, "L")
    buf = BytesIO()
    if text:
        meta = PngInfo()
        for key, value in text.items():
            meta.add_text(key, value)
        img.save(buf, "PNG", pnginfo=meta)
    else:
        img.save(buf, "PNG")
    return buf.getvalue()


# ── clean inputs ──────────────────────────────────────────────────────────────


def test_clean_jpeg_is_clean() -> None:
    res = deid_detector.detect(_make_jpeg())
    assert res.status == "clean"
    assert res.reasons == ()


def test_clean_png_is_clean() -> None:
    res = deid_detector.detect(_make_png())
    assert res.status == "clean"


# ── residual metadata ─────────────────────────────────────────────────────────


def test_exif_identifying_tag_flags() -> None:
    img = _make_jpeg(exif_tags={_ARTIST: "Nguyen Van A"})
    res = deid_detector.detect(img)
    assert res.status == "flagged"
    assert "metadata_identifying_tag" in res.reasons


def test_exif_pii_pattern_flags_phone() -> None:
    img = _make_jpeg(exif_tags={_IMAGE_DESCRIPTION: "lien he 0912345678"})
    res = deid_detector.detect(img)
    assert res.status == "flagged"


def test_png_text_identifying_flags() -> None:
    img = _make_png(text={"Author": "Tran Thi B"})
    res = deid_detector.detect(img)
    assert res.status == "flagged"
    assert "metadata_identifying_tag" in res.reasons


# ── robustness ────────────────────────────────────────────────────────────────


def test_garbage_bytes_do_not_crash() -> None:
    res = deid_detector.detect(b"this is not an image")
    assert res.status in {"clean", "flagged"}


def test_reasons_never_contain_pii_content() -> None:
    img = _make_jpeg(exif_tags={_ARTIST: "Nguyen Van A"})
    res = deid_detector.detect(img)
    blob = repr(res)
    assert "Nguyen Van A" not in blob
