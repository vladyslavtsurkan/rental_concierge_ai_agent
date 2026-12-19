from datetime import datetime
from typing import Any

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, TimestampMixin, UUIDv7PrimaryKeyMixin


class SavedSearch(UUIDv7PrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "saved_searches"

    name: Mapped[str]
    filters: Mapped[dict[str, Any]] = mapped_column(JSONB)
    last_checked_at: Mapped[datetime | None]
