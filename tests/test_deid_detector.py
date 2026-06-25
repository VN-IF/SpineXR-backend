"""
tests/test_deid_detector.py

Pure unit tests for app.core.deid_detector — no real OCR engine, no DB, no S3.

The detector is a *supervisory* check: client-side de-identification already
ran, so a "flagged" result means something leaked.  Tests cover the two signal
sources (residual image metadata, burned-in text via an injected OCR callable)
plus the hard guarantees: graceful degradation when no OCR engine is available,
resilience to garbage bytes, and — critically — that the result never carries
the PII content it detected.
"""

from __future__ import annotations

from collections.abc import Callable
from io import BytesIO

import numpy as np
import pytest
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


def _fake_ocr(text: str) -> Callable[[bytes], str]:
    return lambda _image_bytes: text


# ── clean inputs ──────────────────────────────────────────────────────────────


def test_clean_jpeg_is_clean() -> None:
    res = deid_detector.detect(_make_jpeg(), ocr=_fake_ocr(""))
    assert res.status == "clean"
    assert res.reasons == ()


def test_clean_png_is_clean() -> None:
    res = deid_detector.detect(_make_png(), ocr=_fake_ocr(""))
    assert res.status == "clean"


def test_clean_ocr_text_stays_clean() -> None:
    res = deid_detector.detect(_make_jpeg(), ocr=_fake_ocr("spine x-ray lumbar view"))
    assert res.status == "clean"


# ── residual metadata ─────────────────────────────────────────────────────────


def test_exif_identifying_tag_flags() -> None:
    img = _make_jpeg(exif_tags={_ARTIST: "Nguyen Van A"})
    res = deid_detector.detect(img, ocr=_fake_ocr(""))
    assert res.status == "flagged"
    assert "metadata_identifying_tag" in res.reasons


def test_exif_pii_pattern_flags_phone() -> None:
    img = _make_jpeg(exif_tags={_IMAGE_DESCRIPTION: "lien he 0912345678"})
    res = deid_detector.detect(img, ocr=_fake_ocr(""))
    assert res.status == "flagged"


def test_png_text_identifying_flags() -> None:
    img = _make_png(text={"Author": "Tran Thi B"})
    res = deid_detector.detect(img, ocr=_fake_ocr(""))
    assert res.status == "flagged"
    assert "metadata_identifying_tag" in res.reasons


# ── burned-in text via OCR ────────────────────────────────────────────────────


def test_burned_in_pii_via_ocr_flags() -> None:
    res = deid_detector.detect(_make_jpeg(), ocr=_fake_ocr("BN Nguyễn Văn A 0912345678"))
    assert res.status == "flagged"
    assert "burned_in_pii" in res.reasons


# ── robustness ────────────────────────────────────────────────────────────────


def test_ocr_unavailable_degrades_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    # Default OCR backend returns "" when no Tesseract binary is installed.
    monkeypatch.setattr(deid_detector, "_default_ocr", lambda _b: "")
    res = deid_detector.detect(_make_jpeg())  # no ocr argument
    assert res.status == "clean"


def test_garbage_bytes_do_not_crash() -> None:
    res = deid_detector.detect(b"this is not an image", ocr=_fake_ocr(""))
    assert res.status in {"clean", "flagged"}


def test_reasons_never_contain_pii_content() -> None:
    img = _make_jpeg(exif_tags={_ARTIST: "Nguyen Van A"})
    res = deid_detector.detect(img, ocr=_fake_ocr("SĐT 0912345678"))
    blob = repr(res)
    assert "Nguyen Van A" not in blob
    assert "0912345678" not in blob
