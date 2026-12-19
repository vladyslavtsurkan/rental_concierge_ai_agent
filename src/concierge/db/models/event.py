from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, TimestampMixin, UUIDv7PrimaryKeyMixin


class Event(UUIDv7PrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "events"

    type: Mapped[str]
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    from_snapshot: Mapped[date | None]
    to_snapshot: Mapped[date | None]
    idempotency_key: Mapped[str] = mapped_column(
        unique=True,
        comment="Replaying the same events twice must not create duplicates (Phase 6): "
        "insert ... ON CONFLICT DO NOTHING.",
    )
