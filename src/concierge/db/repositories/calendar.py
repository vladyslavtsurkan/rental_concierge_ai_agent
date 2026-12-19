from concierge.db.models import Calendar

from .base import BaseRepository


class CalendarRepository(BaseRepository[Calendar]):
    model = Calendar
