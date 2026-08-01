"""
tests/test_trial_feedback.py

Covers BE-P1-04: anonymous trial feedback.

Contract under test:
  • POST /v1/trial/feedback stores rating + (redacted) comment.
  • The stored row can NEVER be traced back to a patient, case, or user —
    the table has no such columns at all (schema-level guarantee).
  • Free-text comment is redacted before it touches the DB.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.trial_feedback import TrialFeedback


async def test_submit_feedback_success(client: AsyncClient) -> None:
    resp = await client.post(
        "/v1/trial/feedback",
        json={"rating": 5, "comment": "Rất hữu ích, cảm ơn nhóm phát triển"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["rating"] == 5
    assert "id" in body
    assert "created_at" in body


async def test_submit_feedback_works_without_authentication(anon_client: AsyncClient) -> None:
    """The trial is public — feedback must be accepted with no session at all."""
    resp = await anon_client.post("/v1/trial/feedback", json={"rating": 4, "comment": None})
    assert resp.status_code == 201
    assert resp.json()["rating"] == 4


async def test_submit_feedback_comment_is_redacted(client: AsyncClient, db_session: AsyncSession) -> None:
    resp = await client.post(
        "/v1/trial/feedback",
        json={"rating": 4, "comment": "Liên hệ tôi qua 0912345678 nếu cần thêm thông tin"},
    )
    assert resp.status_code == 201
    row = await db_session.scalar(select(TrialFeedback).where(TrialFeedback.id == resp.json()["id"]))
    assert row is not None
    assert "0912345678" not in row.comment
    assert "[SĐT]" in row.comment


async def test_submit_feedback_comment_optional(client: AsyncClient) -> None:
    resp = await client.post("/v1/trial/feedback", json={"rating": 3})
    assert resp.status_code == 201
    assert resp.json()["rating"] == 3


@pytest.mark.parametrize("rating", [0, 6, -1])
async def test_submit_feedback_rejects_out_of_range_rating(client: AsyncClient, rating: int) -> None:
    resp = await client.post("/v1/trial/feedback", json={"rating": rating})
    assert resp.status_code == 422


def test_trial_feedback_table_has_no_identifying_columns() -> None:
    """
    Schema-level guarantee (AC): no column can trace a feedback row back to a
    patient, case, or user.
    """
    column_names = {c.name for c in TrialFeedback.__table__.columns}
    forbidden = {"user_id", "patient_id", "case_id", "upload_id", "run_id"}
    assert column_names.isdisjoint(forbidden)
    assert column_names == {"id", "rating", "comment", "created_at"}
