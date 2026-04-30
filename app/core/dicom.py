"""
app/core/dicom.py

DICOM processing utilities — pure functions that operate on raw bytes.
No S3, no DB, no I/O outside of in-memory parsing.  Service layer
(upload_service) is responsible for downloading from S3, calling these
functions, and uploading the results back.

Public API:
    InvalidDicomError       – raised when bytes cannot be parsed as DICOM
                              or pixel data cannot be rendered.
    process(dicom_bytes)    – validate + anonymise + render preview in one
                              pass.  Returns (clean_dicom_bytes, preview_png_bytes).

Design notes:
  • All operations are CPU-bound and synchronous.  Callers running in an
    async context MUST wrap calls in `asyncio.to_thread(...)` to avoid
    blocking the event loop.
  • Parses pydicom.Dataset only ONCE per call: anonymise mutates in place,
    then the same Dataset is re-used for preview rendering.
  • Anonymisation uses a fixed allow-list approach: only known PII tags
    are blanked.  Technical tags (Modality, Rows, PixelSpacing, ...) are
    preserved so the AI service can still interpret the image.
"""

from __future__ import annotations

from io import BytesIO

import numpy as np
import pydicom
from PIL import Image
from pydicom.dataset import Dataset
from pydicom.errors import InvalidDicomError as _PydicomInvalidDicomError

import logging
logger = logging.getLogger(__name__)

class InvalidDicomError(Exception):
    """Raised when bytes are not a valid DICOM file or pixel data is unreadable."""

# Tags removed (blanked) during anonymisation.  Order matches DICOM standard
# grouping: patient identifiers first, then study/institution metadata.
# Keep this list explicit — do NOT switch to "remove all private tags" or
# pydicom's aggressive de-identifier, which can strip technical tags the AI
# service needs (Modality, PixelSpacing, etc.).
_PII_TAGS: tuple[str, ...] = (
    "PatientName",
    "PatientID",
    "PatientBirthDate",
    "PatientSex",
    "PatientAddress",
    "PatientTelephoneNumbers",
    "ReferringPhysicianName",
    "InstitutionName",
    "InstitutionAddress",
    "OperatorsName",
)


def _anonymise_in_place(ds: Dataset) -> None:
    """
    Blank PII tags on the given Dataset (mutates in place).
    Tags that don't exist on this Dataset are skipped silently.
    """
    for tag in _PII_TAGS:
        if tag in ds:
            ds[tag].value = ""  # blank value but keep the tag/VR so structure is preserved
    if "StudyDate" in ds and len(str(ds.StudyDate)) == 8:
        ds.StudyDate = str(ds.StudyDate)[:4] + "0101"


def _render_preview_png(ds: Dataset) -> bytes:
    """
    Render the Dataset's pixel array as an 8-bit grayscale PNG and return
    the encoded bytes.

    Raises InvalidDicomError if pixel data is missing or cannot be decoded.
    """
    try:
        pixel_array = ds.pixel_array  # type: ignore[attr-defined]
    except Exception as e:
        raise InvalidDicomError(f"Cannot decode pixel data: {e}") from e

    # Rescale to 0-255 and convert to uint8.  This is a simple linear
    # rescaling that may not be medically accurate, but it's sufficient for
    # preview purposes.
    pixel_array = pixel_array.astype(np.float32)
    pixel_array -= pixel_array.min()
    if pixel_array.max() > 0:
        pixel_array /= pixel_array.max()
    pixel_array *= 255
    pixel_array = pixel_array.astype(np.uint8)

    with BytesIO() as buf:
        Image.fromarray(pixel_array).save(buf, format="PNG")
        return buf.getvalue()


def process(dicom_bytes: bytes) -> tuple[bytes, bytes | None]:
    """
    Validate, anonymise, and render preview for a DICOM file.

    Parameters
    ----------
    dicom_bytes : bytes
        Raw bytes of a .dcm file (typically downloaded from S3).

    Returns
    -------
    (clean_dicom_bytes, preview_png_bytes)
        clean_dicom_bytes  – the original DICOM with PII tags blanked,
                             re-serialised.  Caller overwrites the original
                             S3 object with these bytes.
        preview_png_bytes  – 8-bit grayscale PNG of the pixel array, or
                             None if pixel data could not be decoded
                             (compressed transfer syntax or missing).
                             Caller skips preview upload when None.

    Raises
    ------
    InvalidDicomError
        If `dicom_bytes` is not a valid DICOM file.
    """
    try:
        ds = pydicom.dcmread(BytesIO(dicom_bytes))
    except Exception as e:
        raise InvalidDicomError(f"Invalid DICOM file: {e}") from e

    _anonymise_in_place(ds)
    try: 
        preview_png_bytes = _render_preview_png(ds)
    except InvalidDicomError as e:
        logger.warning("DICOM preview skipped: %s", e)
        preview_png_bytes = None
    with BytesIO() as buf:
        ds.save_as(buf)
        clean_dicom_bytes = buf.getvalue()

    return clean_dicom_bytes, preview_png_bytes
