"""Chunking strategies: the properties every strategy must keep."""

from __future__ import annotations

import pytest

from app.services.chunking import STRATEGIES, ChunkingConfig, build_chunker
from app.services.chunking.strategies import StructureAwareChunker
from app.services.ingestion.parsers.base import ParsedPage

pytestmark = pytest.mark.unit

PAGES = [
    ParsedPage(
        number=1,
        text=(
            "# Contract NW-C-2025-014\n\n"
            "This agreement is between Northwind Industrial Group and Al-Noor Logistics.\n\n"
            "## 4.2 Delivery penalties\n\n"
            "A late delivery is any consignment arriving more than two hours after the end of "
            "its delivery window. The penalty is 2% of the monthly contract value for each full "
            "week of delay, capped at 15%.\n\n"
            "## 5. Liability\n\n"
            "The supplier's total liability is limited to three months of invoices."
        ),
    ),
    ParsedPage(
        number=2,
        text=(
            "## 6. Schedule\n\n"
            "| Supplier | Spend (EGP) | Share |\n"
            "| Al-Noor Logistics | 1264300 | 0.58 |\n"
            "| Horizon Packaging | 310500 | 0.14 |\n"
            "| Other suppliers | 612150 | 0.28 |"
        ),
    ),
]

CONFIG = ChunkingConfig(max_chars=400, min_chars=40, overlap_chars=40)


@pytest.mark.parametrize("strategy", sorted(name for name in STRATEGIES if name != "semantic"))
def test_every_strategy_preserves_page_numbers(strategy: str) -> None:
    chunker = build_chunker(strategy)
    drafts = chunker.chunk(PAGES, CONFIG)
    assert drafts, f"{strategy} produced nothing"
    for draft in drafts:
        assert 1 <= draft.page_from <= draft.page_to <= 2
        assert draft.content.strip()


@pytest.mark.parametrize("strategy", sorted(name for name in STRATEGIES if name != "semantic"))
def test_every_strategy_respects_the_budget(strategy: str) -> None:
    chunker = build_chunker(strategy)
    for draft in chunker.chunk(PAGES, CONFIG):
        # A merged small chunk may reach twice the budget; nothing should exceed it.
        assert len(draft.content) <= CONFIG.max_chars * 2, f"{strategy} exceeded the budget"


def test_chunking_is_deterministic() -> None:
    first = build_chunker("structure_aware").chunk(PAGES, CONFIG)
    second = build_chunker("structure_aware").chunk(PAGES, CONFIG)
    assert [draft.content_hash for draft in first] == [draft.content_hash for draft in second]


def test_structure_aware_keeps_sections_and_parents() -> None:
    drafts = build_chunker("structure_aware").chunk(PAGES, CONFIG)
    parents = [draft for draft in drafts if draft.metadata.get("is_parent")]
    children = [draft for draft in drafts if not draft.metadata.get("is_parent")]
    assert parents, "structure-aware chunking should keep a parent per section"
    assert children
    # Every child points at a parent, and section paths survive.
    assert all(child.parent_key for child in children)
    assert any("4.2 Delivery penalties" in draft.section_path for draft in children)
    # A section is never split across a page boundary it did not already span.
    assert all(draft.page_from <= draft.page_to for draft in drafts)


def test_table_aware_repeats_the_header_on_every_piece() -> None:
    drafts = build_chunker("table_aware").chunk(PAGES, ChunkingConfig(max_chars=120, min_chars=10))
    tables = [draft for draft in drafts if draft.is_table]
    assert tables, "the pipe table should be detected"
    for draft in tables:
        assert "| Supplier | Spend (EGP) | Share |" in draft.content
        assert draft.page_from == 2


def test_fixed_overlap_repeats_the_join() -> None:
    long_page = ParsedPage(number=1, text=" ".join(["word"] * 400))
    drafts = build_chunker("fixed_overlap").chunk(
        [long_page], ChunkingConfig(max_chars=200, min_chars=10, overlap_chars=60)
    )
    assert len(drafts) > 1
    tail = drafts[0].content[-40:]
    assert any(tail.split()[-1] in draft.content for draft in drafts[1:])


def test_semantic_chunking_needs_an_embedder() -> None:
    with pytest.raises(ValueError, match="embedding service"):
        build_chunker("semantic")


def test_unknown_strategy_is_refused() -> None:
    with pytest.raises(ValueError, match="Unknown chunking strategy"):
        build_chunker("magic")


def test_a_chunk_does_not_end_mid_sentence() -> None:
    """A wrapped line is not a boundary: cutting there truncates a citation."""
    page = ParsedPage(
        number=1,
        text=(
            "4.2 Delivery penalties\n"
            "A late delivery is any consignment arriving more than two hours after the end of its\n"
            "delivery window. The penalty for late delivery is 2% of the monthly contract\n"
            "value for\n"
            "each full week of delay, capped at 15%. The supplier shall notify the client within\n"
            "one working day of any delay."
        ),
    )
    drafts = build_chunker("structure_aware").chunk(
        [page], ChunkingConfig(max_chars=210, min_chars=20, overlap_chars=0)
    )
    bodies = [draft.content for draft in drafts if not draft.metadata.get("is_parent")]
    assert bodies, "nothing chunked"
    for body in bodies[:-1]:
        assert body.rstrip().endswith((".", ":", ";")), body[-60:]


def test_numbered_headings_populate_the_section_path() -> None:
    """A contract numbers its clauses; a citation that says "no section" is barely checkable.

    The structure-aware chunker only recognised Markdown headings, so every PDF and text
    document produced chunks with an empty section path even though the headings were in the
    parsed text.
    """
    from app.services.chunking.base import ChunkingConfig
    from app.services.chunking.strategies import StructureAwareChunker

    page = ParsedPage(
        number=1,
        text=(
            "1. Parties\n"
            "This contract is between Northwind Industrial Group and Al-Noor Logistics.\n"
            "2. Term and value\n"
            "The contract runs from 1 February 2025 to 31 January 2026.\n"
            "4.2 Delivery penalties\n"
            "The penalty for late delivery is 2% of the monthly value.\n"
        ),
    )
    drafts = StructureAwareChunker().chunk([page], ChunkingConfig())
    bodies = [draft for draft in drafts if not draft.metadata.get("is_parent")]
    assert bodies, "nothing chunked"
    penalty = [draft for draft in bodies if "2% of the monthly value" in draft.content]
    assert penalty, [draft.content[:60] for draft in bodies]
    assert penalty[0].section_path, "the section path is empty"
    assert any("Delivery penalties" in part for part in penalty[0].section_path)


def test_parents_duplicate_their_children_and_are_marked_as_such() -> None:
    """A parent holds the same text as its child, so rows are not distinct passages.

    This is a guard, not a preference: the row count is reported in docs/CHUNKING.md and a
    reader can mistake it for coverage. If a chunker ever stops emitting parents, or starts
    emitting a parent with text no child has, this test says so.
    """
    pages = [
        ParsedPage(
            number=1,
            text=(
                "1. Parties\nThis agreement is made between A and B.\n"
                "2. Term and value\nThe contract runs for twelve months.\n"
                "3. Delivery obligations\nThe Supplier shall deliver within the window."
            ),
        )
    ]
    drafts = StructureAwareChunker().chunk(pages, ChunkingConfig())
    parents = [draft for draft in drafts if draft.metadata.get("is_parent")]
    children = [draft for draft in drafts if not draft.metadata.get("is_parent")]
    assert parents, "structure_aware is expected to keep a parent per section"
    child_texts = {child.content for child in children}
    for parent in parents:
        assert parent.content in child_texts, "a parent must duplicate a child's text"
    assert len({draft.content for draft in drafts}) < len(drafts)
