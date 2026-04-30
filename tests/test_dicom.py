"""
tests/test_dicom.py

Pure unit tests for app.core.dicom — no DB, no S3, no HTTP.

Tests focus on the three AC1 contracts:
  • PII tags are blanked while technical tags are preserved.
  • Pixel array is rendered as a valid PNG.
  • Invalid bytes raise InvalidDicomError.

Helper `make_dicom_bytes()` builds a synthetic DICOM in memory so tests
don't depend on external sample files.
"""

from __future__ import annotations

from io import BytesIO

import numpy as np
import pydicom
import pytest
from PIL import Image
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, generate_uid

from app.core import dicom


# ── Helpers ───────────────────────────────────────────────────────────────────

def make_dicom_bytes(
    *,
    patient_name: str = "TEST^PATIENT",
    patient_id: str = "PID-12345",
    patient_birth_date: str = "19900101",
    patient_address: str = "123 Test Street",
    institution_name: str = "TEST HOSPITAL",
    referring_physician_name: str = "DR^TEST",
    operators_name: str = "OPERATOR^TEST",
    modality: str = "CR",
    rows: int = 32,
    cols: int = 32,
) -> bytes:
    """
    Build a minimal valid DICOM file in memory and return its bytes.
    Used as input for process() tests.
    """
    file_meta = FileMetaDataset()
    file_meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.7"  # Secondary capture
    file_meta.MediaStorageSOPInstanceUID = generate_uid()
    file_meta.TransferSyntaxUID = ExplicitVRLittleEndian

    ds = Dataset()
    ds.file_meta = file_meta
    ds.is_little_endian = True
    ds.is_implicit_VR = False

    # PII tags — all 7 required by AC2
    ds.PatientName = patient_name
    ds.PatientID = patient_id
    ds.PatientBirthDate = patient_birth_date
    ds.PatientAddress = patient_address
    ds.InstitutionName = institution_name
    ds.ReferringPhysicianName = referring_physician_name
    ds.OperatorsName = operators_name
    ds.StudyDate = "20240315"
    ds.BodyPartExamined = "SPINE"
    ds.Manufacturer = "TEST MANUFACTURER"

    # Technical tags (must be preserved by anonymisation)
    ds.Modality = modality
    ds.Rows = rows
    ds.Columns = cols
    ds.BitsAllocated = 8
    ds.BitsStored = 8
    ds.HighBit = 7
    ds.PixelRepresentation = 0
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"

    pixel_array = np.random.randint(0, 256, (rows, cols), dtype=np.uint8)
    ds.PixelData = pixel_array.tobytes()

    buf = BytesIO()
    ds.save_as(buf, write_like_original=False)
    return buf.getvalue()


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_process_strips_pii() -> None:
    """
    process() must blank all PII tags but leave technical tags untouched
    so the AI service can still interpret the image.
    """
    raw = make_dicom_bytes(patient_name="VAN A", patient_id="BVA-1")

    clean_bytes, _ = dicom.process(raw)

    ds = pydicom.dcmread(BytesIO(clean_bytes))
    # All 7 AC2 tags must be blank.
    assert str(ds.PatientName) == ""
    assert ds.get("PatientID", "") == ""
    assert ds.get("PatientBirthDate", "") == ""
    assert ds.get("PatientAddress", "") == ""
    assert ds.get("InstitutionName", "") == ""
    assert str(ds.get("ReferringPhysicianName", "")) == ""
    assert str(ds.get("OperatorsName", "")) == ""
    # Technical tags must still be present and untouched.
    assert ds.Modality == "CR"
    assert ds.Rows == 32
    assert ds.Columns == 32


def test_process_returns_valid_png() -> None:
    """
    Second element of process() return tuple must be valid PNG bytes
    decodable by Pillow, with size matching DICOM Rows × Columns.
    """
    raw = make_dicom_bytes(rows=64, cols=48)

    _, preview_bytes = dicom.process(raw)

    img = Image.open(BytesIO(preview_bytes))
    assert img.format == "PNG"
    # PIL uses (width, height) = (cols, rows).
    assert img.size == (48, 64)


def test_process_raises_on_garbage_bytes() -> None:
    """
    Random / non-DICOM bytes must raise InvalidDicomError so the route
    can convert it to HTTP 400 INVALID_DICOM.
    """
    with pytest.raises(dicom.InvalidDicomError):
        dicom.process(b"this is not a dicom file at all")


def test_process_raises_on_truncated_dicom() -> None:
    """
    Bytes too short to contain a valid DICOM header must raise
    InvalidDicomError at parse time (before pixel data is touched).
    """
    raw = make_dicom_bytes()
    truncated = raw[:50]  # cuts before DICM preamble is complete → dcmread fails

    with pytest.raises(dicom.InvalidDicomError):
        dicom.process(truncated)

def test_process_truncates_study_date() -> None:
    raw = make_dicom_bytes()  # StudyDate="20240315"
    clean_bytes, _ = dicom.process(raw)
    ds = pydicom.dcmread(BytesIO(clean_bytes))
    assert ds.StudyDate == "20240101"   # year kept, month+day zeroed


def test_process_preserves_technical_tags() -> None:
    raw = make_dicom_bytes()
    clean_bytes, _ = dicom.process(raw)
    ds = pydicom.dcmread(BytesIO(clean_bytes))
    assert ds.Modality == "CR"
    assert ds.get("BodyPartExamined") == "SPINE"
    assert ds.get("Manufacturer") == "TEST MANUFACTURER"


def test_process_skips_preview_on_missing_pixel_data() -> None:
    """
    If pixel data is missing or undecodable, process() must return
    None for preview bytes instead of raising — inference can still proceed.
    """
    raw = make_dicom_bytes()
    ds = pydicom.dcmread(BytesIO(raw))
    del ds.PixelData
    buf = BytesIO()
    ds.save_as(buf, write_like_original=False)
    no_pixel_bytes = buf.getvalue()

    clean_bytes, preview_bytes = dicom.process(no_pixel_bytes)

    assert clean_bytes is not None
    assert preview_bytes is None
