"""Chunking strategy registry."""

from __future__ import annotations

from app.services.chunking.base import Chunker, ChunkingConfig, ChunkDraft, split_long_text
from app.services.chunking.strategies import (
    FixedOverlapChunker,
    RecursiveChunker,
    SemanticChunker,
    StructureAwareChunker,
    TableAwareChunker,
)

STRATEGIES: dict[str, type[Chunker]] = {
    FixedOverlapChunker.name: FixedOverlapChunker,
    RecursiveChunker.name: RecursiveChunker,
    StructureAwareChunker.name: StructureAwareChunker,
    TableAwareChunker.name: TableAwareChunker,
    SemanticChunker.name: SemanticChunker,
}

DEFAULT_STRATEGY = StructureAwareChunker.name


def build_chunker(strategy: str, *, embedder=None) -> Chunker:  # noqa: ANN001
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown chunking strategy: {strategy}")
    if strategy == SemanticChunker.name:
        if embedder is None:
            raise ValueError("The semantic strategy needs an embedding service")
        return SemanticChunker(embedder)
    return STRATEGIES[strategy]()


__all__ = [
    "Chunker",
    "ChunkingConfig",
    "ChunkDraft",
    "DEFAULT_STRATEGY",
    "STRATEGIES",
    "build_chunker",
    "split_long_text",
]
