"""All ORM models. Importing this package registers every table on `Base.metadata`,
which is what Alembic's autogenerate compares against the database."""

from .base import Base, CreatedAtMixin, TimestampMixin, UpdatedAtMixin, UUIDv7PrimaryKeyMixin
from .calendar import Calendar
from .embedding_cache import EmbeddingCacheEntry
from .event import Event
from .hold import Hold
from .listing import Listing
from .neighbourhood import Neighbourhood
from .review import Review
from .saved_search import SavedSearch
from .snapshot import Snapshot

__all__ = [
    "Base",
    "Calendar",
    "CreatedAtMixin",
    "EmbeddingCacheEntry",
    "Event",
    "Hold",
    "Listing",
    "Neighbourhood",
    "Review",
    "SavedSearch",
    "Snapshot",
    "TimestampMixin",
    "UUIDv7PrimaryKeyMixin",
    "UpdatedAtMixin",
]
