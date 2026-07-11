"""Phase 24: add execution_id, claimed_by, max_attempts to side_effects

Revision ID: a1b2c3d4e5f6
Revises: 145b2af22da2
Create Date: 2026-07-10

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'a1b2c3d4e5f6'
down_revision: Union[str, None] = '145b2af22da2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('side_effects', sa.Column(
        'execution_id',
        postgresql.UUID(as_uuid=True),
        nullable=True
    ))
    op.create_foreign_key(
        'fk_side_effects_execution_id',
        'side_effects', 'workflow_executions',
        ['execution_id'], ['id']
    )
    op.add_column('side_effects', sa.Column('claimed_by', sa.Text(), nullable=True))
    op.add_column('side_effects', sa.Column('max_attempts', sa.Integer(), nullable=False, server_default='3'))
    op.create_index('ix_side_effects_execution_id', 'side_effects', ['execution_id'])


def downgrade() -> None:
    op.drop_index('ix_side_effects_execution_id', table_name='side_effects')
    op.drop_column('side_effects', 'max_attempts')
    op.drop_column('side_effects', 'claimed_by')
    op.drop_constraint('fk_side_effects_execution_id', 'side_effects', type_='foreignkey')
    op.drop_column('side_effects', 'execution_id')
