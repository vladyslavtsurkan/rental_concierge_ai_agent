"""IngestRequest: validation lives in the service layer, so every caller gets it."""

from datetime import date

import pytest
from pydantic import ValidationError

from concierge.schemas import IngestRequest


def test_defaults():
    request = IngestRequest()
    assert request.city == "seattle"
    assert request.snapshots == []  # empty = every snapshot found on disk
    assert request.max_reject_rate == 0.05


def test_snapshot_strings_are_parsed_deduplicated_and_sorted():
    request = IngestRequest(snapshots=["2026-09-20", "2026-06-15", "2026-09-20"])
    assert request.snapshots == [date(2026, 6, 15), date(2026, 9, 20)]


@pytest.mark.parametrize(
    ("options", "field", "text"),
    [
        ({"city": "atlantis"}, "city", "unknown city 'atlantis'"),
        ({"snapshots": ["tomorrow"]}, "snapshots", "must look like 2026-09-20"),
        ({"snapshots": ["2026-13-45"]}, "snapshots", "must look like 2026-09-20"),
        ({"max_reject_rate": 7}, "max_reject_rate", "less than or equal to 1"),
        ({"max_reject_rate": -0.1}, "max_reject_rate", "greater than or equal to 0"),
    ],
)
def test_invalid_requests_name_the_field(options, field, text):
    with pytest.raises(ValidationError) as caught:
        IngestRequest(**options)
    (error,) = caught.value.errors()
    assert error["loc"] == (field,)
    assert text in error["msg"]


def test_request_is_immutable():
    request = IngestRequest()
    with pytest.raises(ValidationError):
        request.city = "x"
