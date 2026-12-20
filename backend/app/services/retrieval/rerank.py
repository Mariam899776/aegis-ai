"""Cross-encoder reranking.

A bi-encoder embeds the question and the passage separately, so it never sees them
together. A cross-encoder reads the pair and scores it directly, which is slower
and markedly better at ordering the top of a list. It is applied to the fused
candidates only, never to the whole index.

The model runs locally through ONNX (``fastembed``), so this needs no API key. If
the model cannot be loaded the reranker says so and the caller keeps the fused
order rather than silently pretending it reranked.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.core.logging import get_logger

logger = get_logger(__name__)


class CrossEncoderReranker:
    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self._model: Any = None
        self._failed = False

    def _load(self) -> Any:  # fastembed ships no types
        if self._model is None and not self._failed:
            try:
                from fastembed.rerank.cross_encoder import TextCrossEncoder

                self._model = TextCrossEncoder(model_name=self.model_name)
                logger.info("reranker_loaded", model=self.model_name)
            except Exception as error:  # noqa: BLE001 - a reranker is an improvement, not a dependency
                self._failed = True
                logger.warning("reranker_unavailable", model=self.model_name, error=str(error))
        return self._model

    @property
    def available(self) -> bool:
        return self._load() is not None

    def rerank(
        self, query: str, candidates: list[tuple[uuid.UUID, str]], *, top_n: int
    ) -> list[tuple[uuid.UUID, float]]:
        """Score each candidate against the query, best first."""
        model = self._load()
        if model is None or not candidates:
            return [(chunk_id, 0.0) for chunk_id, _ in candidates][:top_n]
        scores = list(model.rerank(query, [text for _, text in candidates]))
        ranked = sorted(
            zip((chunk_id for chunk_id, _ in candidates), scores, strict=True),
            key=lambda item: float(item[1]),
            reverse=True,
        )
        return [(chunk_id, float(score)) for chunk_id, score in ranked][:top_n]


_shared: dict[str, CrossEncoderReranker] = {}


def get_reranker(model_name: str) -> CrossEncoderReranker:
    if model_name not in _shared:
        _shared[model_name] = CrossEncoderReranker(model_name)
    return _shared[model_name]
