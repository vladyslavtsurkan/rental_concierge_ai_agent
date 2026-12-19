"""Reviews on real Postgres: masking, no reviewer data, window, rejects, reruns, 2 snapshots.

Every name and text is made up. The audit test uses plain word matching and none of the masker's
code, so it can catch a masker that is wrong.
"""

import re
import unicodedata
from datetime import date

import pytest

from concierge.bootstrap import Database
from concierge.schemas import IngestRequest
from concierge.services.ingestion import IngestError, IngestService

JUNE = date(2026, 6, 15)
SEPTEMBER = date(2026, 9, 20)


@pytest.fixture
def raw_with_reviews(tmp_path, write_snapshot, listing_row, calendar_row, review_row):
    """One listing hosted by "Sarah & Tom", five reviews of it."""
    raw = tmp_path / "raw"
    write_snapshot(
        raw,
        [listing_row(1, host_name="Sarah & Tom")],
        [calendar_row(1, "2026-09-20")],
        reviews=[
            review_row(1, 10, reviewer_name="Zoë", comments=(
                "Zoe and ZOË loved the apartment.<br/>Sarah was a wonderful host, thanks Tom! "
                "Write to zoe@example.com or 206-555-1234 or https://example.org/x. "
                "The place was spotless and quiet and very close to the lake."
            )),
            review_row(1, 11, reviewer_name="Will", comments=(
                "We will be back, the apartment was great and the street was calm."
            )),
            review_row(1, 12, reviewer_name="Ana", comments=(
                "Barrio seguro y tranquilo. Habitación limpia y ordenada, muy recomendable."
            )),
            review_row(99, 13, reviewer_name="Kim", comments="Kim liked it, a very nice stay."),
            review_row(1, 14, reviewer_name="", comments="No name at all, but a lovely stay here."),
        ],
    )  # fmt: skip
    return raw


def words(text: str) -> set[str]:
    folded = unicodedata.normalize("NFKD", text.casefold())
    return set(re.findall(r"[a-z]+", "".join(c for c in folded if not unicodedata.combining(c))))


async def test_reviews_are_masked_and_the_audit_finds_no_name(
    sql, raw_with_reviews, tmp_path, run_ingest
):
    stats = {s.table: s for s in await run_ingest(raw_with_reviews, tmp_path / "rej")}

    assert (stats["reviews"].read, stats["reviews"].loaded, stats["reviews"].rejected) == (5, 5, 0)
    stored = {row[0]: row[1:] for row in sql(
        "SELECT id, comment_masked, language, first_seen_snapshot FROM reviews ORDER BY id"
    )}  # fmt: skip
    assert stored[10][0].startswith("[GUEST] and [GUEST] loved the apartment. [HOST] was a")
    assert "[EMAIL]" in stored[10][0] and "[PHONE]" in stored[10][0] and "[URL]" in stored[10][0]
    assert "<br" not in stored[10][0]
    assert stored[11][0].startswith("We [GUEST] be back")  # a name that is a word is masked
    assert (stored[10][1], stored[12][1]) == ("en", "es")
    assert stored[10][2] == SEPTEMBER

    # The audit: each stored text, checked against the names of its own row in the raw files.
    names = {10: {"zoe", "sarah", "tom"}, 11: {"will"}, 12: {"ana"}, 13: {"kim"}, 14: set()}
    for review_id, (text, *_rest) in stored.items():
        assert not words(text) & names[review_id], f"review {review_id} still holds a name"
    assert sql("SELECT count(*) FROM reviews WHERE comment_masked ~* 'sarah|zoe|tom\\M'") == [(0,)]


async def test_no_table_has_a_column_for_reviewer_or_host_names(
    sql, raw_with_reviews, tmp_path, run_ingest
):
    await run_ingest(raw_with_reviews, tmp_path / "rej")
    assert sql(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND (column_name ILIKE '%reviewer%' "
        "OR column_name ILIKE '%host_name%' OR column_name ILIKE 'comments')"
    ) == []  # fmt: skip


async def test_the_report_counts_masking_but_holds_no_text(
    clean_db, raw_with_reviews, tmp_path, run_ingest
):
    stats = {s.table: s for s in await run_ingest(raw_with_reviews, tmp_path / "rej")}
    details = stats["reviews"].details
    assert details["guest"] == 4  # "Zoe" and "ZOË" in review 10, "will" in 11, "Kim" in 13
    assert details["host"] == 2  # "Sarah" and "Tom" in review 10
    assert (details["email"], details["phone"], details["url"]) == (1, 1, 1)
    assert details["host_unknown"] == 1  # listing 99 is in no listings file
    assert all(isinstance(value, int) for value in details.values())


async def test_the_window_rejects_and_the_reject_log(
    sql, tmp_path, write_snapshot, listing_row, calendar_row, review_row, run_ingest, reject_lines
):
    raw = tmp_path / "raw"
    write_snapshot(
        raw,
        [listing_row(1)],
        [calendar_row(1, "2026-09-20")],
        reviews=[
            review_row(1, 1, "2024-09-19"),  # one day too old: skipped
            review_row(1, 2, "2024-09-20"),  # first day of the window
            review_row(1, 3, "2026-09-21"),  # newer than the snapshot label: kept
            review_row(1, 4, "not-a-date", reviewer_name="SecretName", comments="SECRET-REVIEW"),
            review_row(1, 2, "2025-01-01"),  # duplicate key (1, 2)
            review_row(1, 5, comments="   ", reviewer_name="SecretName2"),  # empty comment
        ],
    )
    rejected = tmp_path / "rej"
    tables = await run_ingest(raw, rejected, max_reject_rate=0.9)  # 3 of 5 considered rows are bad
    stats = {s.table: s for s in tables}["reviews"]

    assert (stats.read, stats.skipped, stats.loaded, stats.rejected) == (6, 1, 2, 3)
    assert sql("SELECT id FROM reviews ORDER BY id") == [(2,), (3,)]
    lines = reject_lines(rejected, "reviews")
    assert sorted(line["reason"] for line in lines) == [
        "comments:string_type", "date:date_from_datetime_parsing", "duplicate_key",
    ]  # fmt: skip
    assert all(set(line["key"]) == {"listing_id", "id"} for line in lines)
    raw_log = (rejected / SEPTEMBER.isoformat() / "reviews.jsonl").read_text()
    for secret in ("SECRET-REVIEW", "SecretName", "Guesty", "Lovely stay"):
        assert secret not in raw_log


async def test_a_failed_load_names_no_review_text_or_reviewer(
    sql, tmp_path, write_snapshot, listing_row, calendar_row, review_row, run_ingest
):
    raw = tmp_path / "raw"
    write_snapshot(
        raw,
        [listing_row(1)],
        [calendar_row(1, "2026-09-20")],
        reviews=[review_row(1, n, "bad-date", reviewer_name="SecretName", comments="SECRET-REVIEW")
                 for n in range(1, 4)],
    )  # fmt: skip
    with pytest.raises(IngestError) as caught:
        await run_ingest(raw, tmp_path / "rej", max_reject_rate=0.05)
    message = str(caught.value) + repr(caught.value.__cause__)
    assert "SECRET-REVIEW" not in message and "SecretName" not in message
    assert sql("SELECT count(*) FROM reviews") == [(0,)]  # the table rolled back


async def test_second_run_changes_nothing(sql, raw_with_reviews, tmp_path, run_ingest):
    versions = "SELECT listing_id, id, xmin::text FROM reviews ORDER BY 1, 2"
    await run_ingest(raw_with_reviews, tmp_path / "rej")
    before = sql(versions)

    await run_ingest(raw_with_reviews, tmp_path / "rej")
    assert sql(versions) == before  # same xmin: no review was rewritten
    assert sql("SELECT count(*) FROM reviews") == [(5,)]


async def test_first_seen_snapshot_survives_a_later_snapshot(
    sql, tmp_path, write_snapshot, listing_row, calendar_row, review_row
):
    raw = tmp_path / "raw"
    old = review_row(
        1, 10, "2026-06-01", reviewer_name="Zoë", comments="Zoe loved it, a calm and clean place."
    )
    write_snapshot(
        raw, [listing_row(1)], [calendar_row(1, "2026-06-15")], snapshot=JUNE, reviews=[old]
    )
    newer = review_row(1, 11, "2026-09-01", comments="A second review, newer than June.")
    write_snapshot(
        raw,
        [listing_row(1)],
        [calendar_row(1, "2026-09-20")],
        snapshot=SEPTEMBER,
        reviews=[old, newer],
    )
    request = IngestRequest(data_dir=raw, rejected_dir=tmp_path / "rej", max_reject_rate=0.5)
    service = IngestService()

    async with Database():
        await service.load_snapshot(request, JUNE)
        june_state = sql("SELECT id, first_seen_snapshot, xmin::text FROM reviews ORDER BY id")
        await service.load_snapshot(request, SEPTEMBER)

    assert june_state == [(10, JUNE, june_state[0][2])]
    assert sql("SELECT id, first_seen_snapshot, xmin::text FROM reviews ORDER BY id") == [
        (10, JUNE, june_state[0][2]),  # first seen in June, and not rewritten in September
        (11, SEPTEMBER, sql("SELECT xmin::text FROM reviews WHERE id = 11")[0][0]),
    ]


async def test_a_host_who_changed_names_is_masked_in_old_reviews_and_load_order_is_irrelevant(
    sql, tmp_path, write_snapshot, listing_row, calendar_row, review_row
):
    """Host "Dan" in June, "Dana" in September, and listing 2 exists only in September."""
    raw = tmp_path / "raw"
    june_review = review_row(
        1, 1, "2026-06-01", comments="Dan was very kind and the room was clean."
    )
    other = review_row(2, 2, "2026-06-02", comments="Pat showed us around and the place was great.")
    write_snapshot(raw, [listing_row(1, host_name="Dan")], [calendar_row(1, "2026-06-15")],
                   snapshot=JUNE, reviews=[june_review, other])  # fmt: skip
    write_snapshot(
        raw,
        [listing_row(1, host_name="Dana"), listing_row(2, host_name="Pat")],
        [calendar_row(1, "2026-09-20")],
        snapshot=SEPTEMBER,
        reviews=[june_review, other],
    )
    request = IngestRequest(data_dir=raw, rejected_dir=tmp_path / "rej", max_reject_rate=0.5)

    async with Database():  # the older snapshot first, then the newer one, via run()
        await IngestService().run(request)
    expected = sql("SELECT id, comment_masked FROM reviews ORDER BY id")
    assert expected[0][1].startswith("[HOST] was very kind")
    assert expected[1][1].startswith("[HOST] showed us around")  # listing 2 is not in the June file

    async with Database():  # the newer first, then the older: the same result
        await IngestService().load_snapshot(request.model_copy(update={"snapshots": []}), SEPTEMBER)
        await IngestService().load_snapshot(request, JUNE)
    assert sql("SELECT id, comment_masked FROM reviews ORDER BY id") == expected


async def test_a_review_edited_between_snapshots_keeps_its_first_text_and_is_never_rewritten(
    sql, tmp_path, write_snapshot, listing_row, calendar_row, review_row
):
    """Append-only: otherwise every full run would rewrite an edited review twice."""
    raw = tmp_path / "raw"
    june = review_row(1, 10, "2026-06-01", comments="Zoe loved it, so clean.")
    september = review_row(1, 10, "2026-06-01", comments="Zoe loved it, so clean and quiet.")
    for snapshot, row, day in ((JUNE, june, "2026-06-15"), (SEPTEMBER, september, "2026-09-20")):
        write_snapshot(
            raw, [listing_row(1)], [calendar_row(1, day)], snapshot=snapshot, reviews=[row]
        )
    request = IngestRequest(data_dir=raw, rejected_dir=tmp_path / "rej", max_reject_rate=0.5)
    state = "SELECT comment_masked, first_seen_snapshot, xmin::text FROM reviews"

    async with Database():
        await IngestService().run(request)
    first = sql(state)
    assert first[0][:2] == ("Zoe loved it, so clean.", JUNE)  # the first version won

    async with Database():
        await IngestService().run(request)
    assert sql(state) == first  # same text and same xmin: nothing was rewritten


@pytest.mark.parametrize("order", [(JUNE, SEPTEMBER), (SEPTEMBER, JUNE)])
async def test_a_reviewer_who_changed_name_is_masked_under_both_names_in_any_load_order(
    order, sql, tmp_path, write_snapshot, listing_row, calendar_row, review_row
):
    """People rename themselves: both names are masked, whichever snapshot loads first."""
    raw = tmp_path / "raw"
    text = "Tim and Timothy loved it. Thank you Tim! A calm, clean and comfortable place."
    for snapshot, name, day in ((JUNE, "Timothy", "2026-06-15"), (SEPTEMBER, "Tim", "2026-09-20")):
        write_snapshot(
            raw,
            [listing_row(1)],
            [calendar_row(1, day)],
            snapshot=snapshot,
            reviews=[review_row(1, 10, "2026-06-01", reviewer_name=name, comments=text)],
        )
    request = IngestRequest(data_dir=raw, rejected_dir=tmp_path / "rej", max_reject_rate=0.5)

    async with Database():
        for day in order:
            await IngestService().load_snapshot(request, day)

    stored = sql("SELECT comment_masked FROM reviews")[0][0]
    assert stored.startswith("[GUEST] and [GUEST] loved it. Thank you [GUEST]!")
