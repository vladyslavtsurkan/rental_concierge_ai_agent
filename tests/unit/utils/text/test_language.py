"""LanguageDetector: offline, deterministic, None when unsure."""

import pytest

from concierge.utils.text.language import LanguageDetector

detector = LanguageDetector()


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("The apartment was clean, quiet and close to everything. We would stay again.", "en"),
        ("Barrio seguro y tranquilo. Habitación limpia y ordenada, muy recomendable.", "es"),
        ("Très bel appartement, très bien situé, merci pour votre accueil!", "fr"),
        ("Die Wohnung war sauber und der Gastgeber sehr freundlich, gerne wieder.", "de"),
    ],
)
def test_clear_texts_get_their_language(text, language):
    assert detector.detect(text) == language


@pytest.mark.parametrize("text", ["", "ok!", "?????", "!!", "12345", "[GUEST]", "👍👍👍"])
def test_texts_with_too_few_letters_get_none(text):
    assert detector.detect(text) is None


def test_placeholders_do_not_count_as_language():
    assert detector.detect("[GUEST] [HOST] [EMAIL]") is None
    assert detector.detect("[GUEST] was a lovely host and the place was spotless") == "en"


def test_the_same_text_always_gives_the_same_answer():
    text = "A lovely quiet place near the water, thank you for everything."
    assert {detector.detect(text) for _ in range(5)} == {"en"}
