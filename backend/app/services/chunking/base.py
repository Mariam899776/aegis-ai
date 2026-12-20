"""Chunking contracts.

A chunker turns parsed pages into retrieval units. Two properties are not
negotiable, because everything downstream depends on them:

* a chunk always carries the page range it came from, so a citation's page is
  derived from data rather than guessed;
* chunk ids and content hashes are deterministic, so re-indexing the same
  document with the same strategy produces the same chunks in the same order.

Everything else - size, overlap, whether parents are kept - is configuration.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from app.services.ingestion.parsers.base import ParsedPage


@dataclass(frozen=True)
class ChunkingConfig:
    strategy: str = "structure_aware"
    max_chars: int = 1400
    min_chars: int = 120
    overlap_chars: int = 0
    #: Keep a parent (section-sized) chunk for each child so retrieval can return
    #: precision from the child and context from the parent.
    keep_parents: bool = True


@dataclass
class ChunkDraft:
    content: str
    page_from: int
    page_to: int
    section_path: list[str] = field(default_factory=list)
    ordinal: int = 0
    parent_key: str | None = None
    is_table: bool = False
    metadata: dict = field(default_factory=dict)

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.content.encode("utf-8")).hexdigest()

    @property
    def token_count(self) -> int:
        # Four characters per token is a fair estimate for English prose and is
        # replaced with a real tokenizer count once embeddings are computed.
        return max(1, len(self.content) // 4)


class Chunker:
    name: str = "base"

    def chunk(self, pages: list[ParsedPage], config: ChunkingConfig) -> list[ChunkDraft]:
        raise NotImplementedError


def split_long_text(text: str, max_chars: int, overlap: int = 0) -> list[str]:
    """Split text on paragraph, then line, then word boundaries.

    Never cuts mid-word unless a single word exceeds the budget, which is the only
    case where a hard cut is the least bad option.
    """
    if len(text) <= max_chars:
        return [text]

    pieces: list[str] = []
    remaining = text
    while len(remaining) > max_chars:
        window = remaining[:max_chars]
        # Prefer the strongest boundary available, in order: a paragraph break, then a
        # sentence end, then a line wrap, then a word. The previous order fell through to a
        # line wrap whenever the last sentence end sat before the halfway point, and a line
        # wrap is where a sentence continues - so the chunk ended mid-sentence and its
        # citation stopped mid-sentence. A shorter chunk is the better trade.
        cut = window.rfind("\n\n")
        keep = cut
        if cut <= 0:
            cut = window.rfind(". ")
            keep = cut + 1 if cut > 0 else cut
        if cut <= 0:
            cut = window.rfind("\n")
            keep = cut
        if cut <= 0:
            cut = window.rfind(" ")
            keep = cut
        if cut <= 0:
            cut = keep = max_chars
        pieces.append(remaining[:keep].strip())
        step = max(0, cut - overlap)
        remaining = remaining[step:].lstrip()
    if remaining.strip():
        pieces.append(remaining.strip())
    return [piece for piece in pieces if piece]
