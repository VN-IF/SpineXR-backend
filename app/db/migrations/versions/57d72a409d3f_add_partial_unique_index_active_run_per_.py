"""add partial unique index active run per upload

Revision ID: 57d72a409d3f
Revises: 0003
Create Date: 2026-04-28 00:52:07.521774

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '57d72a409d3f'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE UNIQUE INDEX uniq_active_run_per_upload
        ON inference_runs(upload_id)
        WHERE status IN ('pending', 'running')
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uniq_active_run_per_upload")
    # ### end Alembic commands ###
