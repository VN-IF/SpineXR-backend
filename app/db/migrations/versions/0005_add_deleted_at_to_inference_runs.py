"""add deleted_at to inference_runs

Revision ID: 0005
Revises: 0004
Create Date: 2026-05-02 08:41:12.292308

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0005'
down_revision: Union[str, None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('inference_runs', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f('ix_inference_runs_deleted_at'), 'inference_runs', ['deleted_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_inference_runs_deleted_at'), table_name='inference_runs')
    op.drop_column('inference_runs', 'deleted_at')
