"""ReviewLoader hooks and the review row model, no database."""

from datetime import date

import pytest
from pydantic import ValidationError

from concierge.services.ingestion.loaders import ReviewLoader, _years_before
from concierge.services.ingestion.names import KnownNames
from concierge.services.ingestion.rows import ReviewRow
from concierge.utils.text.language import LanguageDetector

SNAPSHOT = date(2026, 9, 20)
detector = LanguageDetector()


def loader(hosts=None) -> ReviewLoader:
    return ReviewLoader(SNAPSHOT, KnownNames(hosts=hosts), detector=detector)


def values(**overrides):
    """What the loop hands to `transform`: a validated row plus the extra values."""
    row = {
        "listing_id": 1, "id": 7, "date": date(2026, 9, 1), "reviewer_name": "Zoë",
        "comments": "Zoe was here. Sarah is a wonderful host and the apartment was spotless.",
        "first_seen_snapshot": SNAPSHOT,
    }  # fmt: skip
    return {**row, **overrides}


@pytest.mark.parametrize(
    ("day", "skipped"),
    [
        ("2024-09-19", True),  # one day before the 2-year window
        ("2024-09-20", False),  # the first day inside it
        ("2026-09-21", False),  # reviews can be newer than the snapshot label
        ("not-a-date", False),  # malformed: validation rejects and logs it
        ("", False),
    ],
)
def test_the_window_is_two_years_before_the_snapshot_date(day, skipped):
    assert loader().skip({"date": day}) is skipped


def test_a_leap_day_snapshot_has_a_window_start():
    assert _years_before(date(2028, 2, 29), 2) == date(2026, 2, 28)
    assert _years_before(date(2026, 9, 20), 2) == date(2024, 9, 20)


def test_transform_returns_exactly_the_columns_to_store():
    out = loader({1: ("Sarah",)}).transform(values())
    assert set(out) == {
        "listing_id", "id", "date", "comment_masked", "language", "first_seen_snapshot",
    }  # fmt: skip
    assert out["comment_masked"].startswith("[GUEST] was here. [HOST] is a wonderful host")
    assert out["language"] == "en"
    for forbidden in ("reviewer_name", "reviewer_id", "comments"):
        assert forbidden not in out


def test_details_count_hits_and_unknowns():
    review_loader = loader({1: ("Sarah",)})
    review_loader.transform(values())
    review_loader.transform(values(listing_id=2, comments="ok"))  # no host known, no language
    assert review_loader.details() == {
        "guest": 1, "host": 1, "email": 0, "phone": 0, "url": 0,
        "language_unknown": 1, "host_unknown": 1,
    }  # fmt: skip


def test_details_start_at_zero_and_are_plain_counts():
    details = loader().details()
    assert set(details.values()) == {0}
    assert all(isinstance(v, int) for v in details.values())


def test_the_row_model_never_reads_the_reviewer_id():
    row = ReviewRow.model_validate(
        {"listing_id": "1", "id": "2", "date": "2026-01-01", "reviewer_id": "999",
         "reviewer_name": "Zoë", "comments": "Nice"}
    )  # fmt: skip
    assert set(row.model_dump()) == {"listing_id", "id", "date", "reviewer_name", "comments"}


def test_a_blank_comment_is_invalid_and_a_blank_name_is_missing():
    base = {"listing_id": "1", "id": "2", "date": "2026-01-01"}
    with pytest.raises(ValidationError):
        ReviewRow.model_validate({**base, "reviewer_name": "x", "comments": "   "})
    assert (
        ReviewRow.model_validate({**base, "reviewer_name": " ", "comments": "ok"}).reviewer_name
        is None
    )


def test_a_renamed_reviewer_is_masked_under_every_name():
    names = KnownNames(renamed_guests={(1, 7): ("Tim", "Timothy")})
    review_loader = ReviewLoader(SNAPSHOT, names, detector=detector)
    out = review_loader.transform(
        values(reviewer_name="Tim", comments="Timothy and Tim were here.")
    )
    assert out["comment_masked"] == "[GUEST] and [GUEST] were here."
    assert ReviewLoader.window_start(SNAPSHOT) == date(2024, 9, 20)
