"""Baseline chunking.

Deliberately simple, and named as such: chunks never span a page boundary, so a
chunk's page numbers are always exact, and long pages are split at paragraph
boundaries up to a character budget. Milestone 4 replaces this with the
structure-aware, parent-child and table-aware strategies, measured against this
baseline on the evaluation set.

Keeping the baseline honest matters: every retrieval number Milestone 4 reports
is compared against something real, not against nothing.
"""

from __future__ import annotations

import hashlib
import re

from app.services.ingestion.parsers.base import ParsedPage

STRATEGY = "page_paragraph"
MAX_CHARS = 1400
MIN_CHARS = 120


class ChunkDraft:
    __slots__ = ("content", "content_hash", "page_from", "page_to", "section_path", "token_count")

    def __init__(
        self,
        content: str,
        page_from: int,
        page_to: int,
        section_path: list[str] | None = None,
    ) -> None:
        self.content = content
        self.content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        self.page_from = page_from
        self.page_to = page_to
        self.section_path = section_path or []
        # ~4 characters per token for English prose; refined in Milestone 4 with
        # a real tokenizer once the embedding model is fixed.
        self.token_count = max(1, len(content) // 4)


#: A numbered heading, the way contracts and reports write them: "2. Term and value",
#: "4.2 Delivery penalties", "1 Parties". The heading is the line, not the paragraph.
HEADING = re.compile(r"^(?P<number>\d+(?:\.\d+)*)\.?\s+(?P<title>[^\n]{2,80})$")


def _heading(paragraph: str) -> tuple[int, str] | None:
    """The heading a paragraph opens with, and its depth, or None.

    Sections were never populated before this: every chunk carried an empty section path, so
    every citation read "page 1 · no section" on a contract that numbers its clauses. The
    headings were in the parsed text all along; nothing looked for them.
    """
    first_line = paragraph.split("\n", 1)[0].strip()
    match = HEADING.match(first_line)
    if match is None:
        return None
    number = match.group("number")
    title = match.group("title").strip()
    if len(title.split()) > 12:
        return None
    return number.count(".") + 1, f"{number} {title}"


def _split_paragraphs(text: str) -> list[str]:
    paragraphs = [block.strip() for block in text.replace("\r\n", "\n").split("\n\n")]
    return [paragraph for paragraph in paragraphs if paragraph]


def chunk_pages(pages: list[ParsedPage]) -> list[ChunkDraft]:
    drafts: list[ChunkDraft] = []
    # The section a paragraph belongs to, carried across pages: a clause does not restart at
    # a page break, so the stack is not reset per page.
    sections: list[str] = []
    for page in pages:
        paragraphs = _split_paragraphs(page.text)
        if not paragraphs:
            continue

        buffer: list[str] = []
        buffer_sections: list[str] = []
        size = 0
        for paragraph in paragraphs:
            heading = _heading(paragraph)
            if heading is not None:
                depth, title = heading
                sections = sections[: max(0, depth - 1)] + [title]
            # A single oversized paragraph is split on line boundaries.
            while len(paragraph) > MAX_CHARS:
                head, paragraph = paragraph[:MAX_CHARS], paragraph[MAX_CHARS:]
                if buffer:
                    drafts.append(
                        ChunkDraft("\n\n".join(buffer), page.number, page.number, buffer_sections)
                    )
                    buffer, buffer_sections, size = [], [], 0
                drafts.append(ChunkDraft(head, page.number, page.number, list(sections)))

            if size + len(paragraph) > MAX_CHARS and buffer:
                drafts.append(
                    ChunkDraft("\n\n".join(buffer), page.number, page.number, buffer_sections)
                )
                buffer, buffer_sections, size = [], [], 0
            if not buffer:
                buffer_sections = list(sections)
            buffer.append(paragraph)
            size += len(paragraph)

        if buffer:
            drafts.append(
                ChunkDraft("\n\n".join(buffer), page.number, page.number, buffer_sections)
            )

    # Fold a trailing fragment into the previous chunk of the same page rather
    # than emitting a 30-character chunk that retrieves nothing useful.
    merged: list[ChunkDraft] = []
    for draft in drafts:
        if (
            merged
            and len(draft.content) < MIN_CHARS
            and merged[-1].page_to == draft.page_from
            and len(merged[-1].content) + len(draft.content) <= MAX_CHARS * 2
        ):
            previous = merged[-1]
            merged[-1] = ChunkDraft(
                f"{previous.content}\n\n{draft.content}",
                previous.page_from,
                draft.page_to,
                previous.section_path,
            )
        else:
            merged.append(draft)
    return merged
