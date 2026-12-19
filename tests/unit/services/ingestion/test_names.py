"""KnownNames: host and renamed-reviewer names read from snapshot files, no database."""

import gzip
from datetime import date

from concierge.services.ingestion.names import KnownNames

WINDOW = date(2024, 1, 1)


def test_an_empty_lookup_knows_nobody():
    names = KnownNames()
    assert names.hosts(1) == ()
    assert names.guests(1, 2) == ()


def _write_listings(folder, rows):
    folder.mkdir(parents=True)
    with gzip.open(folder / "listings.csv.gz", "wt", encoding="utf-8", newline="") as handle:
        handle.write("id,host_name\n" + "".join(f"{i},{name}\n" for i, name in rows))


def test_host_names_are_collected_from_every_snapshot(tmp_path):
    _write_listings(tmp_path / "2026-06-15", [(1, "Sarah"), (2, "Dan"), (3, "")])
    _write_listings(tmp_path / "2026-09-20", [(1, "Sarah"), (2, "Dana"), (4, "Pat")])
    (tmp_path / "2026-12-01").mkdir()  # a folder without a listings file is ignored

    names = KnownNames.read(
        [tmp_path / "2026-06-15", tmp_path / "2026-09-20", tmp_path / "2026-12-01"], WINDOW
    )

    assert names.hosts(1) == ("Sarah",)
    assert names.hosts(2) == ("Dan", "Dana")
    assert names.hosts(4) == ("Pat",)
    assert names.hosts(3) == ()  # no name
    assert names.hosts(99) == ()  # unknown listing


def _write_reviews(folder, rows):
    folder.mkdir(parents=True)
    with gzip.open(folder / "reviews.csv.gz", "wt", encoding="utf-8", newline="") as handle:
        handle.write("listing_id,id,date,reviewer_id,reviewer_name,comments\n")
        for listing, review, day, name in rows:
            handle.write(f"{listing},{review},{day},1,{name},text\n")


def test_reviewer_names_are_collected_only_for_renamed_reviews_in_the_window(tmp_path):
    _write_reviews(tmp_path / "a", [
        (1, 1, "2026-01-01", "Timothy"), (1, 2, "2026-01-01", "Same"), (1, 3, "2020-01-01", "Old"),
        (2, 4, "2026-01-01", ""), (1, 5, "bad-date", "Odd"),
    ])  # fmt: skip
    _write_reviews(tmp_path / "b", [
        (1, 1, "2026-01-01", "Tim"), (1, 2, "2026-01-01", "Same"), (1, 3, "2020-01-01", "Older"),
        (2, 4, "2026-01-01", "Zed"), (1, 1, "2026-01-01", "Tim"),
    ])  # fmt: skip

    names = KnownNames.read([tmp_path / "a", tmp_path / "b"], date(2024, 1, 1))

    # (1, 1) was renamed. (1, 2) never. (1, 3) is older than the window. (2, 4) had no name before.
    assert names.guests(1, 1) == ("Timothy", "Tim")
    for unchanged in [(1, 2), (1, 3), (2, 4), (1, 5)]:
        assert names.guests(*unchanged) == ()
