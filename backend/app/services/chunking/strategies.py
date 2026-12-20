"""Chunking strategies.

Each one answers a different failure mode, and the evaluation harness measures
which answer is actually better on this corpus rather than assuming:

* ``fixed_overlap`` - the baseline everyone starts with. Cheap, blind to
  structure, and it splits tables and headings in half.
* ``recursive`` - splits on paragraph, then line, then word boundaries. Better
  boundaries than fixed, still blind to document structure.
* ``structure_aware`` - follows the document's own headings, keeps sections
  whole, and keeps a parent chunk per section so retrieval can return a precise
  child with the surrounding context.
* ``table_aware`` - never splits a table row from its header, and repeats the
  header on every piece, because a row without its header means nothing.
* ``semantic`` - groups consecutive sentences until the embedding of the group
  drifts from the next sentence. Expensive, and only worth it where structure is
  absent (a long undifferentiated report).
"""

from __future__ import annotations

import re
from typing import Protocol

from app.services.chunking.base import ChunkDraft, Chunker, ChunkingConfig, split_long_text
from app.services.ingestion.parsers.base import ParsedPage

#: A heading, in either of the two forms the corpus uses. Markdown headings were the only
#: form this recognised, so every PDF and text document - which number their clauses instead
#: of marking them with hashes - produced chunks with an empty section path, and every
#: citation read "page 1 · no section" on a contract that numbers its sections. The headings
#: were in the parsed text all along.
HEADING = re.compile(
    r"^(?:"
    r"(?P<hashes>#{1,6})\s+(?P<markdown>.+)$"
    r"|"
    r"(?P<number>\d+(?:\.\d+)*)\.?\s+(?P<numbered>[^\n]{2,80})$"
    r")"
)


def heading(raw: str) -> tuple[int, str] | None:
    """The heading's depth and title, or None when the line is not a heading."""
    match = HEADING.match(raw.strip())
    if match is None:
        return None
    if match.group("hashes"):
        return len(match.group("hashes")), match.group("markdown").strip()
    title = match.group("numbered").strip()
    if len(title.split()) > 12:
        return None
    return match.group("number").count(".") + 1, f"{match.group('number')} {title}"


class FixedOverlapChunker(Chunker):
    name = "fixed_overlap"

    def chunk(self, pages: list[ParsedPage], config: ChunkingConfig) -> list[ChunkDraft]:
        drafts: list[ChunkDraft] = []
        for page in pages:
            for piece in split_long_text(page.text, config.max_chars, config.overlap_chars):
                drafts.append(ChunkDraft(piece, page.number, page.number))
        return drafts


class RecursiveChunker(Chunker):
    name = "recursive"

    def chunk(self, pages: list[ParsedPage], config: ChunkingConfig) -> list[ChunkDraft]:
        drafts: list[ChunkDraft] = []
        for page in pages:
            blocks = [block.strip() for block in page.text.split("\n\n") if block.strip()]
            if not blocks:
                blocks = [line.strip() for line in page.text.splitlines() if line.strip()]
            buffer: list[str] = []
            size = 0
            for block in blocks:
                for piece in split_long_text(block, config.max_chars, config.overlap_chars):
                    if size + len(piece) > config.max_chars and buffer:
                        drafts.append(ChunkDraft("\n\n".join(buffer), page.number, page.number))
                        buffer, size = [], 0
                    buffer.append(piece)
                    size += len(piece)
            if buffer:
                drafts.append(ChunkDraft("\n\n".join(buffer), page.number, page.number))
        return _merge_small(drafts, config)


class StructureAwareChunker(Chunker):
    name = "structure_aware"

    def chunk(self, pages: list[ParsedPage], config: ChunkingConfig) -> list[ChunkDraft]:
        """Follow headings, keep sections, and keep a parent per section.

        The parent is a normal chunk with ``metadata["is_parent"] = True`` and the
        children point at it by ``parent_key``; nothing is duplicated in the
        retrieval index unless the caller decides to index parents too.
        """
        drafts: list[ChunkDraft] = []
        headings: list[str] = []
        section_buffer: list[str] = []
        section_pages: set[int] = set()
        section_index = 0

        def flush() -> None:
            nonlocal section_buffer, section_pages, section_index
            if not section_buffer:
                return
            # Single newlines are line wraps inside a paragraph, so the section is
            # joined with them and not doubled: a doubled newline makes every
            # wrapped line a paragraph, and a chunk cut at such a boundary ends
            # mid-sentence. sentences() rejoins the wraps when quoting.
            parent_text = "\n".join(section_buffer)
            parent_key = f"s{section_index}"
            section_index += 1
            page_from = min(section_pages)
            page_to = max(section_pages)
            if config.keep_parents:
                drafts.append(
                    ChunkDraft(
                        parent_text[: config.max_chars * 4],
                        page_from,
                        page_to,
                        list(headings),
                        parent_key=parent_key,
                        metadata={"is_parent": True},
                    )
                )
            for piece in split_long_text(parent_text, config.max_chars, config.overlap_chars):
                drafts.append(
                    ChunkDraft(
                        piece,
                        page_from,
                        page_to,
                        list(headings),
                        parent_key=parent_key,
                    )
                )
            section_buffer, section_pages = [], set()

        for page in pages:
            for raw_line in page.text.splitlines():
                match = heading(raw_line)
                if match is not None:
                    flush()
                    depth, title = match
                    headings = headings[: depth - 1] + [title]
                    continue
                if raw_line.strip():
                    section_buffer.append(raw_line.strip())
                    section_pages.add(page.number)
        flush()
        return _merge_small(drafts, config)


class TableAwareChunker(Chunker):
    name = "table_aware"
    HEADER_ROWS = 1

    def chunk(self, pages: list[ParsedPage], config: ChunkingConfig) -> list[ChunkDraft]:
        """Detect pipe-delimited tables and keep header plus rows together."""
        drafts: list[ChunkDraft] = []
        for page in pages:
            number = page.number
            lines = [line for line in page.text.splitlines() if line.strip()]
            block: list[str] = []
            table_rows: list[str] = []
            header: str | None = None

            def flush_text(number: int = number) -> None:
                nonlocal block
                if block:
                    for piece in split_long_text(
                        "\n\n".join(block), config.max_chars, config.overlap_chars
                    ):
                        drafts.append(ChunkDraft(piece, number, number))
                    block = []

            def flush_table(number: int = number) -> None:
                nonlocal table_rows, header
                if not table_rows:
                    return
                body = table_rows
                current: list[str] = []
                size = 0
                prefix = f"{header}\n" if header else ""
                for row in body:
                    if size + len(row) > config.max_chars and current:
                        drafts.append(
                            ChunkDraft(prefix + "\n".join(current), number, number, is_table=True)
                        )
                        current, size = [], len(prefix)
                    current.append(row)
                    size += len(row)
                if current:
                    drafts.append(
                        ChunkDraft(prefix + "\n".join(current), number, number, is_table=True)
                    )
                table_rows, header = [], None

            for line in lines:
                if "|" in line:
                    flush_text()
                    if header is None and not table_rows:
                        header = line
                        table_rows = [line]
                    else:
                        table_rows.append(line)
                else:
                    flush_table()
                    block.append(line)
            flush_table()
            flush_text()
        return drafts


class EmbeddingLike(Protocol):
    """The one method semantic chunking needs from the embedding service."""

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class SemanticChunker(Chunker):
    """Group sentences until the embedding drifts away from the running topic."""

    name = "semantic"

    def __init__(self, embedder: EmbeddingLike | None = None) -> None:
        if embedder is None:
            raise ValueError("The semantic strategy needs an embedding service")
        self._embedder = embedder

    def chunk(self, pages: list[ParsedPage], config: ChunkingConfig) -> list[ChunkDraft]:
        drafts: list[ChunkDraft] = []
        for page in pages:
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", page.text) if s.strip()]
            if len(sentences) <= 2:
                drafts.extend(RecursiveChunker().chunk([page], config))
                continue

            vectors = self._embedder.embed_texts(sentences)
            current = [sentences[0]]
            current_vector = list(vectors[0])
            for index in range(1, len(sentences)):
                joined = "\n".join(current + [sentences[index]])
                similarity = _cosine(current_vector, vectors[index])
                if (similarity < 0.72 or len(joined) > config.max_chars) and current:
                    drafts.append(ChunkDraft("\n".join(current), page.number, page.number))
                    current = [sentences[index]]
                    current_vector = list(vectors[index])
                else:
                    current.append(sentences[index])
                    current_vector = [
                        (a * len(current) + b) / (len(current) + 1)
                        for a, b in zip(current_vector, vectors[index], strict=False)
                    ]
            if current:
                drafts.append(ChunkDraft("\n".join(current), page.number, page.number))
        return _merge_small(drafts, config)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def _merge_small(drafts: list[ChunkDraft], config: ChunkingConfig) -> list[ChunkDraft]:
    """Fold a tiny trailing chunk into its predecessor on the same page.

    A 30-character chunk retrieves nothing useful and costs a vector, so it is
    merged rather than indexed.
    """
    merged: list[ChunkDraft] = []
    for draft in drafts:
        if (
            merged
            and not draft.metadata.get("is_parent")
            and len(draft.content) < config.min_chars
            and merged[-1].page_to == draft.page_from
            and not merged[-1].metadata.get("is_parent")
            and len(merged[-1].content) + len(draft.content) <= config.max_chars * 2
        ):
            previous = merged[-1]
            merged[-1] = ChunkDraft(
                f"{previous.content}\n\n{draft.content}",
                previous.page_from,
                draft.page_to,
                previous.section_path,
                parent_key=previous.parent_key,
                is_table=previous.is_table or draft.is_table,
                metadata=previous.metadata,
            )
        else:
            merged.append(draft)
    for ordinal, draft in enumerate(merged):
        draft.ordinal = ordinal
    return merged
