"""Language of a review: offline, deterministic, no network and no download at run time.

`py3langid` ships its model inside the wheel and is fast once the model is loaded.
"""

import re
from typing import Any

from py3langid.langid import MODEL_FILE, LanguageIdentifier

# Restricting the set raises accuracy and makes the probabilities meaningful (they are
# normalised over these languages only).
LANGUAGES = "en es fr de it pt nl zh ja ko ru pl sv da no tr ar he hi uk cs fi el th vi id".split()
MIN_CONFIDENCE = 0.5  # below this the text is too short or too mixed to say: None
MIN_LETTERS = 3
MAX_CHARS = 150  # the start of a text is enough, and cost grows with length

_PLACEHOLDER = re.compile(r"\[(?:GUEST|HOST|EMAIL|PHONE|URL)\]")
_LETTER = re.compile(r"[^\W\d_]")


class LanguageDetector:
    """Build once (loading the model takes a moment) and reuse."""

    def __init__(self) -> None:
        self._identifier: Any = LanguageIdentifier.from_model_file(MODEL_FILE, norm_probs=True)
        self._identifier.set_languages(list(LANGUAGES))

    def detect(self, text: str) -> str | None:
        """ISO 639-1 code (`en`), or None when the text is too short or the guess is weak.

        Placeholders such as [GUEST] are removed first: they are not language.
        """
        text = _PLACEHOLDER.sub(" ", text)[:MAX_CHARS]
        if len(_LETTER.findall(text)) < MIN_LETTERS:
            return None
        language, probability = self._identifier.classify(text)
        return str(language) if probability >= MIN_CONFIDENCE else None
