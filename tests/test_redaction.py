"""
tests/test_redaction.py

Pure unit tests for app.core.redaction — no DB, no S3, no HTTP.

Two public contracts under test:
  • redact(text)        — replaces PII spans with stable placeholder tokens.
  • contains_pii(text)  — boolean "does this text contain detectable PII".

Tests are table-driven: each case names the secret that MUST disappear and
the placeholder that MUST appear, so a regression points at the exact rule.
"""

from __future__ import annotations

import pytest

from app.core import redaction

# ── redact(): structured PII ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, secret, token",
    [
        ("Liên hệ mail bsy.tran@example.com nhé", "bsy.tran@example.com", "[EMAIL]"),
        ("SĐT của tôi là 0912345678", "0912345678", "[SĐT]"),
        ("gọi 0912 345 678 giúp", "0912 345 678", "[SĐT]"),
        ("gọi +84 912 345 678 giúp", "912 345 678", "[SĐT]"),
        ("CCCD 012345678901 của bệnh nhân", "012345678901", "[CCCD]"),
        ("CMND số 123456789 đây", "123456789", "[CMND]"),
        ("sinh ngày 12/05/1990 nhé", "12/05/1990", "[NGÀY]"),
        ("ngày sinh 1990-05-12", "1990-05-12", "[NGÀY]"),
    ],
)
def test_redact_structured_pii(text: str, secret: str, token: str) -> None:
    out = redaction.redact(text)
    assert token in out
    assert secret not in out


# ── redact(): patient_code → [MÃ CA] ──────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "Mã ca BV2024-0001 cần xem lại",
        "tham chiếu BV2024-0001 trong hồ sơ",
    ],
)
def test_redact_patient_code(text: str) -> None:
    out = redaction.redact(text)
    assert "[MÃ CA]" in out
    assert "BV2024-0001" not in out


# ── redact(): contextual names → [TÊN] ────────────────────────────────────────


@pytest.mark.parametrize(
    "text, name",
    [
        ("BN Nguyễn Văn A bị đau lưng", "Nguyễn Văn A"),
        ("bệnh nhân Trần Thị B tái khám", "Trần Thị B"),
        ("khám bởi BS Lê Văn C", "Lê Văn C"),
        ("Dr. Smith ghi chú thêm", "Smith"),
        ("Họ tên: Phạm Quốc D", "Phạm Quốc D"),
    ],
)
def test_redact_contextual_names(text: str, name: str) -> None:
    out = redaction.redact(text)
    assert "[TÊN]" in out
    assert name not in out


# ── redact(): must NOT over-redact clinical terms ─────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "Hẹp khoang gian đốt sống L4-L5",
        "Thoái hóa cột sống vùng Lumbar",
        "Phát hiện gai xương ở C5-C6",
        "Ảnh x-quang cột sống bình thường",
    ],
)
def test_redact_leaves_clinical_terms_untouched(text: str) -> None:
    assert redaction.redact(text) == text


# ── contains_pii() ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("liên hệ 0912345678", True),
        ("email a.b@c.com", True),
        ("CCCD 012345678901", True),
        ("BN Nguyễn Văn A", True),
        ("Hẹp khoang gian đốt sống L4-L5", False),
        ("ảnh x-quang cột sống bình thường", False),
    ],
)
def test_contains_pii(text: str, expected: bool) -> None:
    assert redaction.contains_pii(text) is expected


# ── invariants ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "BN Nguyễn Văn A, SĐT 0912345678, mail x.y@z.com",
        "Mã ca BV2024-0001 sinh 12/05/1990",
    ],
)
def test_redact_is_idempotent(text: str) -> None:
    once = redaction.redact(text)
    assert redaction.redact(once) == once


def test_redact_empty_string() -> None:
    assert redaction.redact("") == ""


def test_registry_has_at_least_15_rules() -> None:
    assert len(redaction.REDACTION_RULES) >= 15
