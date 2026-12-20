"""CommentMasker: names of one review's reviewer and host, plus contacts. No database.

All names here are made up.
"""

import pytest

from concierge.utils.text.pii import HOST_NOT_NAMES, NAME_STOPLIST, CommentMasker, name_tokens

masker = CommentMasker()


def mask(text: str, reviewer: str | None = None, hosts: tuple[str, ...] = ()) -> str:
    return masker.mask(text, guest_names=(reviewer,), host_names=hosts).text


def test_a_name_that_is_also_a_word_is_always_masked():
    out = mask("We stayed with Grace and the grace period was fine.", "Grace")
    assert out == "We stayed with [GUEST] and the [GUEST] period was fine."


def test_a_hyphenated_name_leaves_neither_part():
    out = mask("Anne-Marie loved it, thanks Marie!", "Anne-Marie")
    assert "Anne" not in out and "Marie" not in out


def test_a_name_inside_an_email_gives_one_email_placeholder():
    assert mask("write to john.smith@example.com", "John") == "write to [EMAIL]"


def test_case_and_accents_do_not_hide_a_name():
    assert mask("zoe, ZOË and Zoë", "Zoë") == "[GUEST], [GUEST] and [GUEST]"


def test_glued_punctuation_does_not_hide_a_name_and_other_text_is_untouched():
    out = mask("thanks,Sarah. and SARAH!! and (Sarah)", hosts=("Sarah",))
    assert out == "thanks,[HOST]. and [HOST]!! and ([HOST])"
    plain = "Clean room, great location."
    assert mask(plain, "Zed", ("Sarah",)) == plain


def test_every_will_is_masked_for_a_reviewer_called_will():
    out = mask("Will said we will love it. Thanks Will!", "Will")
    assert out == "[GUEST] said we [GUEST] love it. Thanks [GUEST]!"


def test_a_name_matches_whole_words_only():
    assert mask("Mark marked the market", "Mark") == "[GUEST] marked the market"
    assert mask("also nice, Al said", "Al") == "also nice, [GUEST] said"


def test_a_possessive_keeps_its_suffix():
    assert mask("John's place", "John") == "[GUEST]'s place"


@pytest.mark.parametrize("reviewer", ["Mary Ann", "Mary-Ann", "Mary  Ann"])
def test_every_part_of_a_multi_part_name_is_masked(reviewer):
    assert mask("Ann and Mary were kind", reviewer) == "[GUEST] and [GUEST] were kind"


def test_connectors_in_a_name_are_not_names():
    assert name_tokens("John and Mary") == {"john", "mary"}
    assert name_tokens("John & Mary") == {"john", "mary"}
    assert mask("The tea and the view", "John and Mary") == "The tea and the view"
    assert {"and", "the"} <= NAME_STOPLIST


def test_a_host_with_two_names_masks_both():
    assert (
        mask("Sarah and Tom were great", hosts=("Sarah & Tom",)) == "[HOST] and [HOST] were great"
    )


def test_a_listing_can_have_had_several_hosts():
    out = mask("Sarah was nice, Dan too", hosts=("Sarah", "Dan"))
    assert out == "[HOST] was nice, [HOST] too"


def test_a_name_that_is_both_guest_and_host_becomes_guest():
    result = masker.mask("Sam said hi", guest_names=["Sam"], host_names=["Sam & Tom"])
    assert result.text == "[GUEST] said hi"
    assert (result.guest, result.host) == (1, 0)


def test_a_reviewer_called_guest_never_produces_nested_placeholders_and_masking_is_idempotent():
    once = mask("Dear guest, [GUEST] and the guest room", "Guest")
    assert once == "Dear [GUEST], [GUEST] and the [GUEST] room"
    assert "[[" not in once
    assert mask(once, "Guest") == once


@pytest.mark.parametrize("reviewer", [None, "", "   ", "!!!", "A"])
def test_a_missing_or_empty_name_masks_nothing(reviewer):
    text = "Great place."
    assert mask(text, reviewer) == text
    assert mask(text, None, ("", "  ")) == text


@pytest.mark.parametrize(
    "name", ["A(b", "*", "\\", "[a-z", "(?P<x>", "a" * 10_000, "J\x00hn", "💥"]
)
def test_odd_names_neither_crash_nor_hang(name):
    assert isinstance(mask("Some text, J\x00hn and (b) * \\", name, (name,)), str)


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("Nice<br/>place", "Nice place"),
        ("A<br />B<BR>C", "A B C"),
        ("Fish &amp; chips &#39;ok&#39;", "Fish & chips 'ok'"),
        ("<p>one <b>two</b></p>", "one two"),
        ("  lots \n\t of   space ", "lots of space"),
        ("5 < 6 and 7 > 3", "5 < 6 and 7 > 3"),  # not a tag
    ],
)
def test_html_is_cleaned(raw, clean):
    assert mask(raw) == clean


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("mail me: a.b+c@mail.example.org!", "mail me: [EMAIL]!"),
        ("see https://example.com/a?b=1&c=2 now", "see [URL] now"),
        ("see https://example.com/a. Then", "see [URL]. Then"),
        ("(www.example.org/x)", "([URL])"),
        ("call 206-555-1234", "call [PHONE]"),
        ("call (206) 555 1234 today", "call [PHONE] today"),
        ("call +1 206.555.1234", "call [PHONE]"),
        ("call +44 20 7946 0958", "call [PHONE]"),
        ("local 555-1234", "local [PHONE]"),
    ],
)
def test_contacts_are_masked(text, expected):
    assert mask(text) == expected


@pytest.mark.parametrize(
    "text",
    ["It cost $1,200 total", "Checked in 2026-09-20", "4 bed 2 bath", "2024-2025 season",
     "Room 12, 3.5 stars", "arrived at 10.30.45", "about 1,000,000 tourists"],
)  # fmt: skip
def test_prices_dates_and_counts_are_not_phones(text):
    assert mask(text) == text


def test_counters_count_each_kind_and_never_hold_text():
    result = masker.mask(
        "Sarah, Sarah and Joe: a@b.co https://x.org 206-555-1234",
        guest_names=["Joe"],
        host_names=["Sarah"],
    )
    assert result.model_dump(exclude={"text"}) == {
        "guest": 1, "host": 2, "email": 1, "phone": 1, "url": 1,
    }  # fmt: skip


def test_an_error_inside_masking_never_contains_the_input(monkeypatch):
    """The class has no try/except and no logging; a failure must not echo the text either."""
    secret = "SECRET-NAME-IN-TEXT"

    def boom(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("concierge.utils.text.pii._fold", boom)
    with pytest.raises(RuntimeError) as caught:
        masker.mask(secret, guest_names=[secret])
    assert secret not in str(caught.value)


# --- business words in a host name --------------------------------------------------------
def test_words_of_a_business_host_name_are_not_masked_but_the_person_is():
    hosts = ("Sarah at Home Seattle",)
    out = mask("Sarah showed us the home at Seattle. We stay in Ballard.", hosts=hosts)
    assert out == "[HOST] showed us the home at Seattle. We stay in Ballard."


@pytest.mark.parametrize("name", ["Will", "Don", "Anne", "Vince", "May", "Summer"])
def test_a_host_name_that_is_also_a_word_is_still_masked(name):
    assert mask(f"{name} was kind", hosts=(name,)) == "[HOST] was kind"
    assert name.lower() not in HOST_NOT_NAMES


def test_a_guest_whose_name_is_in_the_host_skip_list_is_still_masked():
    assert mask("Hill was here", "Hill", ("Hill Hotel",)) == "[GUEST] was here"


def test_the_skip_list_is_lowercase_and_has_no_connectors_or_duplicates():
    assert all(word == word.casefold() and word.isalpha() for word in HOST_NOT_NAMES)
    assert HOST_NOT_NAMES.isdisjoint(NAME_STOPLIST)


def test_other_names_of_the_same_reviewer_are_masked_too():
    result = masker.mask("Tim and Timothy loved it, thanks Tim!", guest_names=["Timothy", "Tim"])
    assert result.text == "[GUEST] and [GUEST] loved it, thanks [GUEST]!"
    assert result.guest == 3


def test_a_possessive_without_an_apostrophe_is_masked():
    result = masker.mask(
        "We loved Lucas place and Annas tips", host_names=["Luca"], guest_names=["Anna"]
    )
    assert result.text == "We loved [HOST] place and [GUEST] tips"
    assert (result.host, result.guest) == (1, 1)


def test_short_names_do_not_get_the_possessive_rule():
    assert mask("Pats and Rays", reviewer="Pat", hosts=("Ray",)) == "Pats and Rays"


def test_the_possessive_rule_leaves_other_words_and_skipped_host_words_alone():
    assert mask("Lucas, Luc and Lucy", reviewer="Luca") == "[GUEST], Luc and Lucy"
    assert mask("The homes were nice", hosts=("Home",)) == "The homes were nice"  # skip list


def test_possessive_masking_is_idempotent():
    once = mask("Lucas place", hosts=("Luca",))
    assert mask(once, hosts=("Luca",)) == once
