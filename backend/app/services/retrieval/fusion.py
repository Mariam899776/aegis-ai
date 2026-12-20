"""Reciprocal rank fusion.

Two retrievers rank the same chunks for different reasons: the dense one matches
meaning, the lexical one matches words and identifiers. Their scores are not
comparable, so the ranks are fused rather than the scores:

    score = sum over retrievers of 1 / (k + rank)

with k = 60 as in the original TREC formulation. A chunk that both retrievers put
near the top wins, which is the whole point of hybrid retrieval.
"""

from __future__ import annotations

import uuid

RRF_K = 60


def reciprocal_rank_fusion(
    rankings: dict[str, list[uuid.UUID]], *, k: int = RRF_K
) -> list[tuple[uuid.UUID, float, dict[str, int]]]:
    """Fuse named rankings into one ordered list with the ranks that produced it."""
    scores: dict[uuid.UUID, float] = {}
    ranks: dict[uuid.UUID, dict[str, int]] = {}
    for name, ordered in rankings.items():
        for position, chunk_id in enumerate(ordered, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + position)
            ranks.setdefault(chunk_id, {})[name] = position
    fused = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    return [(chunk_id, score, ranks[chunk_id]) for chunk_id, score in fused]
