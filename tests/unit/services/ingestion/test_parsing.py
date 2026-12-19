from decimal import Decimal

import pytest

from concierge.services.ingestion.parsing import parse_amenities, parse_price


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("$99.99", Decimal("99.99")),
        ("$1,234.00", Decimal("1234.00")),
        ("$9,999.99", Decimal("9999.99")),
        ("$25,916.67", Decimal("25916.67")),
        ("$1,234,567.00", Decimal("1234567.00")),
        ("150", Decimal("150")),
        ("  $80.00 ", Decimal("80.00")),
        ("", None),
        ("   ", None),
        (None, None),
    ],
)
def test_parse_price(raw, expected):
    assert parse_price(raw) == expected


@pytest.mark.parametrize(
    "raw", ["€99.00", "£99.00", "$1,23.00", "$12,34", "abc", "$", "1.2.3", "-$5.00", "$-5"]
)
def test_parse_price_rejects_other_formats(raw):
    # A wrong currency or a malformed comma must fail loudly, not be guessed.
    with pytest.raises(ValueError, match="price"):
        parse_price(raw)


def test_price_is_decimal_not_float():
    assert isinstance(parse_price("$0.10"), Decimal)
    assert parse_price("$0.10") + parse_price("$0.20") == Decimal("0.30")


def test_parse_amenities():
    assert parse_amenities('["Wifi", "Kitchen"]') == ["Wifi", "Kitchen"]
    assert parse_amenities("") == []
    assert parse_amenities(None) == []


@pytest.mark.parametrize("raw", ["not json", '{"a": 1}', '"Wifi"', "[1, 2"])
def test_parse_amenities_rejects_non_lists(raw):
    with pytest.raises(ValueError, match="amenities"):
        parse_amenities(raw)
