from sqlalchemy import Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Neighbourhood(Base):
    __tablename__ = "neighbourhoods"

    neighbourhood: Mapped[str] = mapped_column(Text, primary_key=True)
    neighbourhood_group: Mapped[str] = mapped_column(Text)
