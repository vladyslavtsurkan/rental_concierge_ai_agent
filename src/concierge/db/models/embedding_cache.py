from sqlalchemy import LargeBinary, SmallInteger, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, CreatedAtMixin


class EmbeddingCacheEntry(CreatedAtMixin, Base):
    __tablename__ = "embedding_cache"

    key: Mapped[str] = mapped_column(
        Text,
        primary_key=True,
        comment="sha256 hex of model, dimension and the exact embedded text.",
    )
    model: Mapped[str] = mapped_column(Text)
    dim: Mapped[int] = mapped_column(SmallInteger)
    vector: Mapped[bytes] = mapped_column(
        LargeBinary, comment="float32 little-endian, `dim` values."
    )

    __table_args__ = (
        {"comment": "Paid embeddings, kept so the same text is never embedded twice."},
    )
