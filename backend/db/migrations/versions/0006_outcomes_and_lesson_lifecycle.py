"""idea outcomes and the lesson lifecycle

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-25 00:30:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0006'
down_revision: str | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('ideas', schema=None) as batch_op:
        batch_op.add_column(sa.Column('outcome', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('outcome_hit', sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column('outcome_r', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('outcome_best_r', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('outcome_day', sa.Date(), nullable=True))
    with op.batch_alter_table('lessons', schema=None) as batch_op:
        batch_op.add_column(sa.Column('closed_at', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('note', sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column('pinned', sa.Boolean(), server_default=sa.text('0'), nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table('lessons', schema=None) as batch_op:
        batch_op.drop_column('pinned')
        batch_op.drop_column('note')
        batch_op.drop_column('closed_at')
    with op.batch_alter_table('ideas', schema=None) as batch_op:
        batch_op.drop_column('outcome_day')
        batch_op.drop_column('outcome_best_r')
        batch_op.drop_column('outcome_r')
        batch_op.drop_column('outcome_hit')
        batch_op.drop_column('outcome')
