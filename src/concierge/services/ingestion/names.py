"""Names that can appear in review text, so the masker knows what to hide.

Read from every snapshot on disk, held in memory only, and never written anywhere.
"""

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from pathlib import Path

from .csvfile import ISO_DATE, open_csv

_LISTINGS = "listings.csv.gz"
_REVIEWS = "reviews.csv.gz"


class KnownNames:
    """Host names per listing, and every name of reviewers who were renamed between snapshots.

    A review names the host of its time and the reviewer may use a newer name, so all names from
    all snapshots count. That also makes the result independent of the load order.
    """

    def __init__(
        self,
        hosts: Mapping[int, Sequence[str]] | None = None,
        renamed_guests: Mapping[tuple[int, int], Sequence[str]] | None = None,
    ) -> None:
        self._hosts = hosts or {}
        self._guests = renamed_guests or {}

    @classmethod
    def read(cls, snapshot_folders: Iterable[Path], since: date) -> "KnownNames":
        """Read names from the given folders; reviews dated before `since` are not looked at."""
        folders = list(snapshot_folders)
        return cls(_read_hosts(folders), _read_renamed_guests(folders, since))

    def hosts(self, listing_id: int) -> Sequence[str]:
        return self._hosts.get(listing_id, ())

    def guests(self, listing_id: int, review_id: int) -> Sequence[str]:
        """All names of the reviewer, only if the review has more than one."""
        return self._guests.get((listing_id, review_id), ())


def _read_hosts(folders: Iterable[Path]) -> dict[int, tuple[str, ...]]:
    names: dict[int, list[str]] = {}
    for folder in folders:
        path = folder / _LISTINGS
        if not path.is_file():
            continue
        for raw in open_csv(path):
            host = (raw.get("host_name") or "").strip()
            if not host or not raw.get("id", "").isdigit():
                continue
            known = names.setdefault(int(raw["id"]), [])
            if host not in known:
                known.append(host)
    return {listing_id: tuple(found) for listing_id, found in names.items()}


def _read_renamed_guests(
    folders: Iterable[Path], since: date
) -> dict[tuple[int, int], tuple[str, ...]]:
    first: dict[tuple[int, int], str] = {}
    renamed: dict[tuple[int, int], list[str]] = {}
    first_day = since.isoformat()
    for folder in folders:
        path = folder / _REVIEWS
        if not path.is_file():
            continue
        for raw in open_csv(path):
            day, listing, review = raw.get("date", ""), raw.get("listing_id", ""), raw.get("id", "")
            name = (raw.get("reviewer_name") or "").strip()
            if not name or not ISO_DATE.fullmatch(day) or day < first_day:
                continue
            if not (listing.isdigit() and review.isdigit()):
                continue
            key = (int(listing), int(review))
            known = first.setdefault(key, name)
            if known != name:
                names = renamed.setdefault(key, [known])
                if name not in names:
                    names.append(name)
    return {key: tuple(names) for key, names in renamed.items()}
