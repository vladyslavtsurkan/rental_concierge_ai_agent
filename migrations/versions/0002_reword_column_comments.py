"""reword column comments

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "events",
        "idempotency_key",
        existing_type=sa.TEXT(),
        existing_nullable=False,
        comment="Replaying the same events twice must not create duplicates: "
        "insert ... ON CONFLICT DO NOTHING.",
    )
    op.alter_column(
        "listings",
        "price",
        existing_type=sa.NUMERIC(precision=10, scale=2),
        existing_nullable=True,
        comment="USD per night. NULL when the source is empty. Never 0 as a placeholder.",
    )


def downgrade() -> None:
    """Comments only: nothing to undo."""
