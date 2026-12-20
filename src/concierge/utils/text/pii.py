"""Mask the names of one review's reviewer and host, plus emails, URLs and phone numbers.

- **Per review, never global.** The names come from the review's own reviewer and listing host.
  A global dictionary of all names would also hit ordinary words.
- **Always mask.** A name that is also a word is masked everywhere in that review, with no
  context rules.
- **Possessives.** A name followed by "s" (a possessive written without the apostrophe) is masked
  too, for names of four or more letters. Shorter ones collide with plural nouns.
- **One pass.** A single regex finds contacts and words in the original text, so an inserted
  placeholder is never scanned again, and masking a masked text changes nothing.
- **Counters only.** The result holds the masked text and counts, nothing else. No code path
  here logs, prints or puts input text into an exception.
"""

import re
import unicodedata
from collections.abc import Iterable
from functools import lru_cache
from typing import ClassVar

from pydantic import BaseModel

from .html import clean_html

GUEST = "[GUEST]"
HOST = "[HOST]"
EMAIL = "[EMAIL]"
PHONE = "[PHONE]"
URL = "[URL]"

# Connectors inside a full name field. Never names themselves. The only words skipped for guests.
NAME_STOPLIST = frozenset({"and", "the", "y", "et", "und"})
MIN_NAME_LENGTH = 2
POSSESSIVE_MIN_LENGTH = 4

# Words of business-like host names that are not personal names. Masking them would replace
# ordinary words with [HOST]. Applies to hosts only; a personal name that is also a word is not
# listed here and stays masked.
HOST_NOT_NAMES = frozenset(
    {
        # function words and numbers
        "at", "in", "my", "by", "on", "us", "la", "plus", "more", "one", "five", "first", "wish",
        "min",
        # words of business names
        "stay", "home", "house", "place", "property", "rental", "vacation", "nights", "furnished",
        "happy", "line", "level", "air", "hotel", "hospitality", "bnb", "airbnb",
        # places
        "seattle", "washington", "ballard", "lake", "university", "park", "hill", "sound", "pike",
        "capitol", "west",
    }
)  # fmt: skip

# Order matters: at one position the first alternative that matches wins. An email must win over
# the word "john" inside it, and an existing placeholder must win over the word "guest" inside it.
_TOKEN = re.compile(
    r"""
    (?P<placeholder>\[(?:GUEST|HOST|EMAIL|PHONE|URL)\])
  | (?P<email>[\w.+-]+@[\w-]+(?:\.[\w-]+)+)
  | (?P<url>(?:https?://|www\.)[^\s<>"')\]]*[^\s<>"')\].,;:!?])
  | (?P<phone>
        (?<![\w$.,-])\+\d[\d\s().-]{7,}\d(?!\d)                    # +44 20 7946 0958
      | (?<![\w$.,-])(?:\+?1[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)   # US 10
      | (?<![\w$.,-])\d{3}[\s.-]\d{4}(?!\d)                        # 555-1234
    )
  | (?P<word>[^\W\d_]+)
    """,
    re.VERBOSE,
)


_CONTACTS = {"email": EMAIL, "url": URL, "phone": PHONE}


@lru_cache(maxsize=500_000)
def _fold(word: str) -> str:
    """Case- and accent-insensitive form of a word: `ZOË`, `Zoë` and `zoe` all give `zoe`."""
    decomposed = unicodedata.normalize("NFKD", word)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def name_tokens(name: str | None) -> frozenset[str]:
    """The folded parts of a name to look for: `Anne-Marie` gives {anne, marie}."""
    if not name:
        return frozenset()
    text = unicodedata.normalize("NFKC", name)
    words = (_fold(m.group()) for m in re.finditer(r"[^\W\d_]+", text))
    return frozenset(w for w in words if len(w) >= MIN_NAME_LENGTH and w not in NAME_STOPLIST)


def _is_name(word: str, names: frozenset[str]) -> bool:
    """`word` is a name, or a name plus "s" (a possessive without the apostrophe)."""
    if word in names:
        return True
    stem = word.removesuffix("s")
    return stem != word and len(stem) >= POSSESSIVE_MIN_LENGTH and stem in names


class MaskResult(BaseModel):
    """The masked text and how many of each thing were masked. No names, no input pieces."""

    text: str
    guest: int = 0
    host: int = 0
    email: int = 0
    phone: int = 0
    url: int = 0


class CommentMasker:
    """Stateless; build one and reuse it (the patterns are compiled once, at import)."""

    PLACEHOLDERS: ClassVar[tuple[str, ...]] = (GUEST, HOST, EMAIL, PHONE, URL)

    def mask(
        self,
        comment: str,
        *,
        guest_names: Iterable[str | None] = (),
        host_names: Iterable[str | None] = (),
    ) -> MaskResult:
        """Clean `comment`, then mask contacts, guests (as [GUEST]) and hosts (as [HOST]).

        Both take several names: people rename themselves and hosts change, and the text may use
        any of the names. A token that is both guest and host is [GUEST]. Words in
        `HOST_NOT_NAMES` are never masked as a host (guests are not affected by it).
        """
        guest = frozenset().union(*(name_tokens(n) for n in guest_names))
        host = frozenset().union(*(name_tokens(n) for n in host_names)) - guest - HOST_NOT_NAMES
        counts = {"guest": 0, "host": 0, "email": 0, "phone": 0, "url": 0}

        def replace(match: re.Match[str]) -> str:
            kind = match.lastgroup
            if kind == "word":
                folded = _fold(match.group())
                if _is_name(folded, guest):
                    counts["guest"] += 1
                    return GUEST
                if _is_name(folded, host):
                    counts["host"] += 1
                    return HOST
            elif kind in _CONTACTS:
                counts[kind] += 1
                return _CONTACTS[kind]
            return match.group()  # a plain word, or a placeholder that is already in the text

        masked = _TOKEN.sub(replace, clean_html(comment))
        return MaskResult(text=masked, **counts)
