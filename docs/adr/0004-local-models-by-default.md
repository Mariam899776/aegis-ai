# ADR 0004 - Local embedding and reranking models by default

**Status:** accepted (Milestone 1)

## Context

Embeddings and reranking are the two highest-volume model calls. Hosted providers cost money per
token and require an API key.

## Decision

Default to `BAAI/bge-small-en-v1.5` for embeddings and `BAAI/bge-reranker-base` for reranking, both
run locally on CPU. Generation defaults to a local OpenAI-compatible endpoint, with any provider
configurable through environment variables.

## Why

- **No card, no key.** The whole system runs on a laptop and on a free host.
- **Reproducibility.** Evaluation numbers do not change because a provider updated a model behind an
  endpoint. The model id and revision are stored with every vector.
- **Latency is predictable.** A 40-candidate rerank on CPU is bounded and measurable; a remote call
  is not.
- **Cost of being wrong is low.** Swapping to a larger model is a config change plus a re-index, and
  the re-index command exists from Milestone 4.

## Consequences

- Quality ceiling is lower than a frontier embedding model; the evaluation records the ceiling so the
  tradeoff is visible rather than implied.
- The Docker image grows when the models are baked in; they are downloaded on first use instead, with
  the cache directory documented.
