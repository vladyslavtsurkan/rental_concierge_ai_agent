from datetime import date

from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert

from concierge.db.models import Snapshot

from .base import BaseRepository


class SnapshotRepository(BaseRepository[Snapshot]):
    model = Snapshot

    async def mark_started(
        self, snapshot_date: date, *, city: str, source_base_url: str, license: str
    ) -> None:
        """Insert the parent row first (foreign keys need it). A re-run resets completed_at."""
        stmt = insert(Snapshot).values(
            snapshot_date=snapshot_date,
            city=city,
            source_base_url=source_base_url,
            license=license,
        )
        await self.session.execute(
            stmt.on_conflict_do_update(
                index_elements=["snapshot_date"],
                set_={
                    "city": stmt.excluded.city,
                    "source_base_url": stmt.excluded.source_base_url,
                    "license": stmt.excluded.license,
                    "started_at": func.now(),
                    "completed_at": None,
                },
            )
        )

    async def mark_completed(self, snapshot_date: date) -> None:
        """Set last. A snapshot with completed_at NULL is visibly an unfinished load."""
        await self.session.execute(
            update(Snapshot)
            .where(Snapshot.snapshot_date == snapshot_date)
            .values(completed_at=func.now())
        )
