"""Phase 4: separately-committing side effects + task-to-event correlation.

Adds:
  - tasks.related_seq: correlates an ACTIVITY_TASK to the seq of the
    ActivityScheduled event it was created for. Needed so a worker can
    derive a stable idempotency key (execution_id + related_seq) without
    re-deriving index-matching logic.
  - side_effects: durable, idempotency-keyed record of a side effect that
    commits in its OWN transaction, separately from the ActivityCompleted
    event that records it happened. This is what makes the crash-B state
    (side effect durable, completion not recorded) constructible at all —
    the single-transaction design hardened in Phases 1-3 structurally
    cannot produce it. See DECISIONS.md.

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-05 00:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("related_seq", sa.Integer(), nullable=True))

    op.create_table(
        "side_effects",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("activity", sa.Text(), nullable=False),
        sa.Column("result", JSONB(), nullable=False, server_default="{}"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("idempotency_key", name="uq_side_effects_idempotency_key"),
    )


def downgrade() -> None:
    op.drop_table("side_effects")
    op.drop_column("tasks", "related_seq")
