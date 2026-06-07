"""add index deleted_at to cases

Revision ID: 0003
Revises: 5d10635debe8
Create Date: 2026-04-19 00:00:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: str | None = '5d10635debe8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(op.f('ix_cases_deleted_at'), 'cases', ['deleted_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_cases_deleted_at'), table_name='cases')
