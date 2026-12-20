"""Composing an answer from retrieved evidence, with no external service.

The default composer is extractive: it selects sentences that already exist in the
retrieved chunks and presents them as the answer, so the text and the quote are
the same string and a citation cannot drift from its evidence.

That is a deliberate choice rather than a stopgap. It needs no API key, no card
and no network, which matters for a project that has to run on a free machine, and
it removes the most common failure of generated answers: a fluent sentence that
the sources do not support. A generative model can be added later behind
:class:`Composer`; the validator is what decides whether its citations stand.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.services.answering.text import coverage, sentences, terms
from app.services.answering.validator import DraftClaim
from app.services.retrieval.service import RetrievedChunk


@dataclass
class Composition:
    claims: list[DraftClaim]
    #: Highest question-term coverage among the candidate sentences.
    best_coverage: float
    candidates: int


class Composer(Protocol):
    def compose(
        self, question: str, chunks: list[RetrievedChunk], *, limit: int
    ) -> Composition: ...


class ExtractiveComposer:
    """Answer by quoting the sentences that best cover the question."""

    def __init__(self, *, min_coverage: float = 0.34) -> None:
        self.min_coverage = min_coverage

    def compose(
        self, question: str, chunks: list[RetrievedChunk], *, limit: int = 3
    ) -> Composition:
        question_terms = terms(question)
        scored: list[tuple[float, float, RetrievedChunk, str]] = []
        for chunk in chunks:
            for sentence in sentences(chunk.content):
                if len(sentence) < 30:
                    continue  # a heading or a stub is not an answer
                score = coverage(question_terms, sentence)
                if score <= 0:
                    continue
                # Coverage first, then the retrieval score: a sentence that covers
                # the question beats a chunk that merely ranked well.
                scored.append((score, chunk.score, chunk, sentence))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        best = scored[0][0] if scored else 0.0

        claims: list[DraftClaim] = []
        seen: set[str] = set()
        for score, chunk_score, chunk, sentence in scored:
            if score < self.min_coverage:
                continue
            key = sentence.lower()
            if key in seen:
                continue
            seen.add(key)
            claims.append(
                DraftClaim(
                    text=sentence,
                    quote=sentence,
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    # A chunk can span pages; the sentence is quoted from the page
                    # it actually appears on, which the validator re-checks.
                    page=chunk.page_from,
                    page_to=chunk.page_to,
                    section_path=list(chunk.section_path),
                    score=chunk_score,
                )
            )
            if len(claims) >= limit:
                break

        return Composition(claims=claims, best_coverage=best, candidates=len(scored))
