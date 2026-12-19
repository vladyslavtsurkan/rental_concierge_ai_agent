"""clean_html on its own: tags, entities, Unicode and whitespace."""

import pytest

from concierge.utils.text.html import clean_html


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("Nice<br/>place", "Nice place"),
        ("A<br />B<BR>C", "A B C"),
        ("<p>one <b>two</b></p>", "one two"),
        ("Fish &amp; chips &#39;ok&#39; &lt;3", "Fish & chips 'ok' <3"),
        ("  lots \n\t of   space ", "lots of space"),
        ("5 < 6 and 7 > 3", "5 < 6 and 7 > 3"),  # a lone "<" is not a tag
        ("Ｊｏｈｎ and ﬁne", "John and fine"),  # NFKC: full-width letters and ligatures
        ("e\u0301cole", "\u00e9cole"),  # NFKC: a letter and its accent become one character
        ("", ""),
    ],
)
def test_clean_html(raw, clean):
    assert clean_html(raw) == clean


def test_cleaning_twice_changes_nothing():
    once = clean_html("<p>Tom &amp; Jerry<br/>  were  here</p>")
    assert clean_html(once) == once
