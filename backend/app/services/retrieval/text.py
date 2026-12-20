"""Text preparation for the lexical index.

PostgreSQL's text search configurations are language-specific, and the ``simple``
configuration does no stemming at all, which is what an unlisted language needs.
Arabic also needs normalisation before it is indexed, because the same word is
commonly written several ways:

* diacritics (tashkeel) are optional and rarely typed;
* alef appears as ا, أ, إ or آ;
* alef maqsura (ى) is written for final ya (ي) in Egyptian text;
* ta marbuta (ة) is often typed as ha (ه);
* the tatweel (ـ) is decoration inside a word.

Without normalisation the same word becomes two different tokens, and a search for
one misses the other. Normalisation is applied to the stored text and to the query
by the same function, so the index and the question cannot disagree.
"""

from __future__ import annotations

import re
import unicodedata

ARABIC_RANGE = re.compile(r"[\u0600-\u06FF]")
_TASHKEEL = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_TATWEEL = "\u0640"
_ALEF = re.compile(r"[\u0622\u0623\u0625\u0671]")

#: Stopwords for the lexical side, English and Arabic. Kept short and explicit
#: rather than pulled from a package, so the list is reviewable.
STOPWORDS = frozenset(
    """
    a an and are as at be been being but by can could did do does for from had has have how
    i if in into is it its may might must of on or our shall should so than that the their
    them then there these they this those to was we were what when where which who whom why
    will with would you your
    في من على إلى عن أن إن كان كانت هذا هذه ذلك تلك مع أو ثم قد لقد ما لا لم لن هو هي هم
    """.split()
)


def is_arabic(text: str) -> bool:
    return bool(ARABIC_RANGE.search(text))


def normalise_arabic(text: str) -> str:
    """Fold the Arabic variants that make one word look like two."""
    text = unicodedata.normalize("NFKC", text)
    text = _TASHKEEL.sub("", text)
    text = text.replace(_TATWEEL, "")
    text = _ALEF.sub("\u0627", text)  # all alef forms to bare alef
    text = text.replace("\u0649", "\u064a")  # alef maqsura to ya
    text = text.replace("\u0629", "\u0647")  # ta marbuta to ha
    return text


def search_text(text: str) -> str:
    """The form stored for lexical search and used to normalise a query."""
    return normalise_arabic(text).lower()


def ts_config(query: str) -> str:
    """The PostgreSQL text search configuration to use for this query."""
    return "simple" if is_arabic(query) else "english"
