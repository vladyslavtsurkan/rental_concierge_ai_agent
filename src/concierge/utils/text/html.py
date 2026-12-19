"""Turn a review's HTML into plain text."""

import re
import unicodedata
from html import unescape

_TAG = re.compile(r"</?[A-Za-z][^>]*>")  # a real tag, not the "<" in "5 < 6 and 7 > 3"
_SPACES = re.compile(r"\s+")


def clean_html(text: str) -> str:
    """Replace tags by a space, unescape entities, normalize Unicode (NFKC), collapse whitespace."""
    text = unescape(_TAG.sub(" ", text))
    return _SPACES.sub(" ", unicodedata.normalize("NFKC", text)).strip()
