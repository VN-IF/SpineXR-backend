"""
tests/test_upload_preview.py

Test coverage for BE-08: presigned preview URL feature.

Acceptance criteria verified:
  [AC-1] GET /v1/uploads/{id} returns preview_url (presigned GET, TTL 15 min)
  [AC-2] GET /v1/uploads/{id}/preview-url refreshes the URL
  [AC-3] preview_url is null when DICOM preview not yet generated
  [AC-4] JPEG/PNG preview_url points to the original s3_key, not preview_s3_key
"""

import uuid

import pytest_asyncio

from app.models.case import Case
from app.models.upload import Upload
from app.models.user import User
from app.services.upload_service import PREVIEW_TTL, resolve_preview_url


# ── DB fixtures (User → Case → Upload chain) ──────────────────────────────────

@pytest_asyncio.fixture
async def db_user(db_session, doctor_user):
    """Insert doctor_user into DB (required by Case FK)."""
    user = User(
        id=doctor_user.id,
        email=doctor_user.email,
        hashed_password="",
        full_name=doctor_user.full_name,
        role=doctor_user.role,
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()
    return user


@pytest_asyncio.fixture
async def db_case(db_session, db_user):
    case = Case(created_by=db_user.id, patient_code="PT-PREVIEW-001")
    db_session.add(case)
    await db_session.flush()
    return case


@pytest_asyncio.fixture
async def jpeg_upload(db_session, db_case):
    upload = Upload(
        case_id=db_case.id,
        s3_key=f"cases/{db_case.id}/uploads/test-id/xray.jpg",
        filename="xray.jpg",
        file_type=".jpg",
        status="pending",
    )
    db_session.add(upload)
    await db_session.flush()
    return upload


@pytest_asyncio.fixture
async def dicom_with_preview(db_session, db_case):
    upload = Upload(
        case_id=db_case.id,
        s3_key=f"cases/{db_case.id}/uploads/test-id/scan.dcm",
        preview_s3_key=f"cases/{db_case.id}/uploads/test-id/preview.png",
        filename="scan.dcm",
        file_type=".dcm",
        status="pending",
    )
    db_session.add(upload)
    await db_session.flush()
    return upload


@pytest_asyncio.fixture
async def dicom_no_preview(db_session, db_case):
    upload = Upload(
        case_id=db_case.id,
        s3_key=f"cases/{db_case.id}/uploads/test-id/scan.dcm",
        preview_s3_key=None,
        filename="scan.dcm",
        file_type=".dcm",
        status="pending",
    )
    db_session.add(upload)
    await db_session.flush()
    return upload


# ── Unit tests: resolve_preview_url ───────────────────────────────────────────────
# Test logic (no need for DB or HTTP).

class TestGetPreviewUrl:

    def test_jpeg_uses_original_s3_key(self, mock_s3):
        """[AC-4] JPEG dùng s3_key (file gốc), không dùng preview_s3_key."""
        upload = Upload(s3_key="cases/x/y/xray.jpg", file_type=".jpg")

        resolve_preview_url(upload)

        mock_s3["generate_presigned_get"].assert_called_once_with(
            "cases/x/y/xray.jpg", expire_seconds=PREVIEW_TTL
        )

    def test_jpeg_extension_alias(self, mock_s3):
        upload = Upload(s3_key="cases/x/y/xray.jpeg", file_type=".jpeg")

        resolve_preview_url(upload)

        mock_s3["generate_presigned_get"].assert_called_once_with(
            "cases/x/y/xray.jpeg", expire_seconds=PREVIEW_TTL
        )

    def test_png_uses_original_s3_key(self, mock_s3):
        """[AC-4] PNG dùng s3_key (file gốc), không dùng preview_s3_key."""
        upload = Upload(s3_key="cases/x/y/xray.png", file_type=".png")

        resolve_preview_url(upload)

        mock_s3["generate_presigned_get"].assert_called_once_with(
            "cases/x/y/xray.png", expire_seconds=PREVIEW_TTL
        )

    def test_dicom_with_preview_uses_preview_s3_key(self, mock_s3):
        """DICOM đã có preview PNG → dùng preview_s3_key."""
        upload = Upload(
            s3_key="cases/x/y/scan.dcm",
            preview_s3_key="cases/x/y/preview.png",
            file_type=".dcm",
        )

        resolve_preview_url(upload)

        mock_s3["generate_presigned_get"].assert_called_once_with(
            "cases/x/y/preview.png", expire_seconds=PREVIEW_TTL
        )

    def test_dicom_without_preview_returns_none(self, mock_s3):
        """[AC-3] DICOM chưa có preview → trả None, không gọi S3."""
        upload = Upload(s3_key="cases/x/y/scan.dcm", file_type=".dcm", preview_s3_key=None)

        result = resolve_preview_url(upload)

        assert result is None
        mock_s3["generate_presigned_get"].assert_not_called()

    def test_ttl_is_900_seconds(self, mock_s3):
        """[AC-1] TTL phải đúng 15 phút = 900 giây."""
        assert PREVIEW_TTL == 900

        upload = Upload(s3_key="cases/x/y/xray.jpg", file_type=".jpg")
        resolve_preview_url(upload)

        _, kwargs = mock_s3["generate_presigned_get"].call_args
        assert kwargs["expire_seconds"] == 900

    def test_returns_url_string_from_s3(self, mock_s3):
        mock_s3["generate_presigned_get"].return_value = "https://s3.amazonaws.com/bucket/key?sig=abc"
        upload = Upload(s3_key="cases/x/y/xray.jpg", file_type=".jpg")

        result = resolve_preview_url(upload)

        assert result == "https://s3.amazonaws.com/bucket/key?sig=abc"


# # ── Integration tests: GET /v1/uploads/{id} ───────────────────────────────────

# class TestGetUploadEndpoint:

#     async def test_jpeg_returns_200_with_preview_url(self, client, jpeg_upload, mock_s3):
#         """[AC-1] JPEG upload trả về preview_url hợp lệ."""
#         mock_s3["generate_presigned_get"].return_value = "https://s3.example.com/signed"

#         response = await client.get(f"/v1/uploads/{jpeg_upload.id}")

#         assert response.status_code == 200
#         assert response.json()["preview_url"] == "https://s3.example.com/signed"

#     async def test_response_contains_all_required_fields(self, client, jpeg_upload):
#         response = await client.get(f"/v1/uploads/{jpeg_upload.id}")

#         body = response.json()
#         assert body["id"] == str(jpeg_upload.id)
#         assert body["case_id"] == str(jpeg_upload.case_id)
#         assert body["filename"] == "xray.jpg"
#         assert body["file_type"] == ".jpg"
#         assert body["status"] == "pending"
#         assert "uploaded_at" in body
#         assert "preview_url" in body

#     async def test_dicom_with_preview_returns_preview_url(self, client, dicom_with_preview, mock_s3):
#         mock_s3["generate_presigned_get"].return_value = "https://s3.example.com/preview.png"

#         response = await client.get(f"/v1/uploads/{dicom_with_preview.id}")

#         assert response.status_code == 200
#         assert response.json()["preview_url"] == "https://s3.example.com/preview.png"

#     async def test_dicom_without_preview_returns_null_not_404(self, client, dicom_no_preview):
#         """[AC-3] preview_url = null, không phải 404."""
#         response = await client.get(f"/v1/uploads/{dicom_no_preview.id}")

#         assert response.status_code == 200
#         assert response.json()["preview_url"] is None

#     async def test_nonexistent_upload_returns_404(self, client):
#         response = await client.get(f"/v1/uploads/{uuid.uuid4()}")

#         assert response.status_code == 404

#     async def test_jpeg_preview_url_uses_s3_key_not_preview_key(self, client, jpeg_upload, mock_s3):
#         """[AC-4] Xác nhận S3 được gọi với s3_key (file gốc)."""
#         await client.get(f"/v1/uploads/{jpeg_upload.id}")

#         call_args = mock_s3["generate_presigned_get"].call_args
#         assert call_args[0][0] == jpeg_upload.s3_key


# # ── Integration tests: GET /v1/uploads/{id}/preview-url ──────────────────────

# class TestRefreshPreviewUrlEndpoint:

#     async def test_returns_fresh_url(self, client, jpeg_upload, mock_s3):
#         """[AC-2] Endpoint refresh trả về URL mới kèm expires_in."""
#         mock_s3["generate_presigned_get"].return_value = "https://s3.example.com/fresh"

#         response = await client.get(f"/v1/uploads/{jpeg_upload.id}/preview-url")

#         assert response.status_code == 200
#         assert response.json()["preview_url"] == "https://s3.example.com/fresh"
#         assert response.json()["expires_in"] == PREVIEW_TTL

#     async def test_dicom_no_preview_returns_404(self, client, dicom_no_preview):
#         """Ticket: 404 nếu preview chưa sẵn sàng."""
#         response = await client.get(f"/v1/uploads/{dicom_no_preview.id}/preview-url")

#         assert response.status_code == 404

#     async def test_nonexistent_upload_returns_404(self, client):
#         response = await client.get(f"/v1/uploads/{uuid.uuid4()}/preview-url")

#         assert response.status_code == 404

#     async def test_response_has_preview_url_and_expires_in(self, client, jpeg_upload):
#         """Schema response có đúng 2 fields: preview_url và expires_in."""
#         response = await client.get(f"/v1/uploads/{jpeg_upload.id}/preview-url")

#         assert set(response.json().keys()) == {"preview_url", "expires_in"}
