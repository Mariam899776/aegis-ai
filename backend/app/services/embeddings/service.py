"""Embedding service.

The model runs locally through ONNX Runtime (``fastembed``), so no API key and no
GPU are needed and the same vectors are produced on a laptop, in CI and in the
container. The model id and its dimensions are recorded on every stored vector so
a model change is a visible re-index rather than a silent mismatch.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from typing import Any

from app.core.logging import get_logger

logger = get_logger(__name__)


class EmbeddingService:
    """Wraps a local sentence-transformer exported to ONNX."""

    #: Dimensions of the models this project ships with, so an API can describe
    #: the configuration without downloading weights first.
    KNOWN_DIMENSIONS = {
        "BAAI/bge-small-en-v1.5": 384,
        "BAAI/bge-base-en-v1.5": 768,
        "sentence-transformers/all-MiniLM-L6-v2": 384,
    }

    def __init__(
        self, model_name: str, *, cache_dir: str | None = None, revision: str | None = None
    ) -> None:
        self.model_name = model_name
        self.revision = revision
        self._cache_dir = cache_dir
        self._model: Any = None
        self._dimensions: int | None = None

    @property
    def model_id(self) -> str:
        return self.model_name

    def _load(self) -> Any:  # fastembed ships no types
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=self.model_name, cache_dir=self._cache_dir)
            # One tiny embed reveals the dimension without hardcoding it.
            probe = next(iter(self._model.embed(["dimension probe"])))
            self._dimensions = len(probe)
            logger.info(
                "embedding_model_loaded", model=self.model_name, dimensions=self._dimensions
            )
        return self._model

    @classmethod
    def known_dimensions(cls, model_name: str) -> int | None:
        return cls.KNOWN_DIMENSIONS.get(model_name)

    @property
    def dimensions(self) -> int:
        self._load()
        assert self._dimensions is not None
        return self._dimensions

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load()
        return [[float(value) for value in vector] for vector in model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]


@lru_cache(maxsize=2)
def get_embedding_service(model_name: str, revision: str | None = None) -> EmbeddingService:
    """One model per process: loading it is the expensive part."""
    return EmbeddingService(model_name, revision=revision)


def content_key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
