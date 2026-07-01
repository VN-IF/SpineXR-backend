"""add trial_feedback (Phase 1 trial, anonymous)

Revision ID: 0006
Revises: 0005
Create Date: 2026-07-01 00:00:00.000000

Deliberately has NO user_id / patient_id / case_id / upload_id / run_id
column — see PHASE1_BACKEND.md §1/§6 and app/models/trial_feedback.py.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "trial_feedback",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("rating >= 1 AND rating <= 5", name="ck_trial_feedback_rating_range"),
    )


def downgrade() -> None:
    op.drop_table("trial_feedback")
