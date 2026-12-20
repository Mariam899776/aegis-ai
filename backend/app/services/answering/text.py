"""Sentence splitting and whitespace-insensitive matching.

The citation validator compares a quoted passage against the stored page text. It
normalises whitespace on both sides, because the extractor reflows line breaks,
but it never normalises letters, punctuation or digits: a quote that changes a
date, an amount or a name is not the same quote.
"""

from __future__ import annotations

import re

_WHITESPACE = re.compile(r"\s+")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(])")

#: Words carrying no retrieval signal in a question. Kept deliberately short and
#: English-only, and stated here rather than hidden in a dependency.
STOPWORDS = frozenset(
    """
    a an and are as at be been being but by can could did do does for from had has have how
    i if in into is it its may might must of on or our shall should so than that the their
    them then there these they this those to was we were what when where which who whom why
    will with would you your
    """.split()
)


def normalise(text: str) -> str:
    return _WHITESPACE.sub(" ", text).strip()


def sentences(text: str) -> list[str]:
    """Split into sentences, keeping the full stops that end them.

    A single newline is a line break inside a paragraph, not the end of a
    sentence: PDF extraction wraps at the page width, and splitting there produced
    quotes that stopped mid-sentence ("...contract value for"). Paragraph breaks
    (a blank line) do end a sentence group, because the text is no longer one
    continuous statement.
    """
    parts: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        block = " ".join(line.strip() for line in paragraph.splitlines() if line.strip())
        if not block:
            continue
        for piece in _SENTENCE_END.split(block):
            piece = piece.strip()
            if piece:
                parts.append(piece)
    return parts


def terms(text: str) -> set[str]:
    """Content words of a question, lowercased, digits kept."""
    return {
        word
        for word in re.findall(r"[a-z0-9][a-z0-9'’.\-/]*", text.lower())
        if word not in STOPWORDS and len(word) > 1
    }


def coverage(question_terms: set[str], sentence: str) -> float:
    """Share of the question's content words that appear in the sentence."""
    if not question_terms:
        return 0.0
    sentence_terms = terms(sentence)
    return len(question_terms & sentence_terms) / len(question_terms)
