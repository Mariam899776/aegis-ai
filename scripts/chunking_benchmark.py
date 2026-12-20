#!/usr/bin/env python
"""Measure chunking strategies on the same documents and the same questions.

The measurement is recall of the answering passage: for each question the top-k
chunks are retrieved by cosine similarity, and the question counts as a hit when
one of them contains the expected passage verbatim. No model writes anything
here, so the number is a property of chunking plus embeddings and can be
reproduced on any machine that can run the script.

`whole_document` is included as the floor: one chunk per document, no structure
at all. A strategy that cannot beat it is not earning its complexity.

    python scripts/chunking_benchmark.py --markdown docs/CHUNKING.md
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import Settings  # noqa: E402
from app.services.chunking import ChunkingConfig, build_chunker  # noqa: E402
from app.services.embeddings.service import EmbeddingService  # noqa: E402
from app.services.ingestion import parsers  # noqa: E402
from app.services.ingestion.validation import detect  # noqa: E402

CORPUS = ROOT / "sample_data" / "corpus"
QUESTIONS = ROOT / "sample_data" / "eval" / "questions.json"
STRATEGIES = [
    "whole_document",
    "fixed_overlap",
    "recursive",
    "structure_aware",
    "table_aware",
    "semantic",
]
SIZES = [128, 512]


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = (sum(x * x for x in a) ** 0.5) * (sum(y * y for y in b) ** 0.5)
    return dot / norm if norm else 0.0


def build_chunks(
    strategy: str,
    documents: dict,
    config: ChunkingConfig,
    embedder: EmbeddingService,
) -> list[dict]:
    chunks: list[dict] = []
    if strategy == "whole_document":
        for name, parsed in documents.items():
            chunks.append({"document": name, "text": "\n".join(page.text for page in parsed.pages)})
        return chunks

    chunker = build_chunker(strategy, embedder=embedder)
    for name, parsed in documents.items():
        for draft in chunker.chunk(parsed.pages, config):
            if draft.metadata.get("is_parent"):
                continue  # parents give context to a hit; they are not indexed
            chunks.append({"document": name, "text": draft.content})
    return chunks


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--markdown", type=pathlib.Path, default=None)
    parser.add_argument("--top-k", type=int, default=0)
    parser.add_argument("--sizes", type=str, default="", help="comma-separated token budgets")
    args = parser.parse_args()

    settings = Settings()
    sizes = [int(value) for value in args.sizes.split(",")] if args.sizes else SIZES
    embedder = EmbeddingService(settings.embedding_model)

    eval_set = json.loads(QUESTIONS.read_text())
    questions = eval_set["questions"]
    top_k = args.top_k or eval_set["top_k"]

    documents = {}
    for path in sorted(CORPUS.iterdir()):
        try:
            data = path.read_bytes()
            detected = detect(data, path.name)
            documents[path.name] = parsers.PARSERS[detected.kind](data)
        except Exception as error:  # noqa: BLE001 - one bad file must not stop the run
            print(f"skip {path.name}: {error}")
    print(f"documents: {len(documents)}  questions: {len(questions)}  top_k: {top_k}\n")

    rows: list[dict] = []
    for size in sizes:
        config = ChunkingConfig(
            max_chars=size * settings.chars_per_token,
            overlap_chars=settings.chunk_overlap_tokens * settings.chars_per_token,
        )
        print(f"-- budget {size} tokens ({config.max_chars} chars) --")
        for strategy in STRATEGIES:
            started = time.perf_counter()
            chunks = build_chunks(strategy, documents, config, embedder)
            chunk_ms = (time.perf_counter() - started) * 1000

            embed_started = time.perf_counter()
            vectors = embedder.embed_texts([chunk["text"] for chunk in chunks])
            embed_ms = (time.perf_counter() - embed_started) * 1000

            ranks: list[int | None] = []
            for item in questions:
                query = embedder.embed_query(item["question"])
                scored = sorted(
                    ((cosine(query, vector), index) for index, vector in enumerate(vectors)),
                    reverse=True,
                )[:top_k]
                needle = normalise(item["answer_contains"])
                rank = None
                for position, (_, index) in enumerate(scored, start=1):
                    if needle in normalise(chunks[index]["text"]):
                        rank = position
                        break
                ranks.append(rank)

            def recall_at(k: int) -> float:
                return sum(1 for rank in ranks if rank is not None and rank <= k) / len(ranks)

            row = {
                "size": size,
                "strategy": strategy,
                "chunks": len(chunks),
                "avg_chars": round(sum(len(c["text"]) for c in chunks) / max(1, len(chunks))),
                "recall1": recall_at(1),
                "recall3": recall_at(3),
                "recallk": recall_at(top_k),
                "mrr": sum((1.0 / rank) if rank else 0.0 for rank in ranks) / len(ranks),
                "chunk_ms": round(chunk_ms),
                "embed_ms": round(embed_ms),
                "misses": [q["id"] for q, rank in zip(questions, ranks) if rank is None],
            }
            rows.append(row)
            print(
                f"  {strategy:16} chunks={row['chunks']:4} avg_chars={row['avg_chars']:5} "
                f"r@1={row['recall1']:.3f} r@3={row['recall3']:.3f} r@{top_k}={row['recallk']:.3f} "
                f"mrr={row['mrr']:.3f} chunk_ms={row['chunk_ms']:5} embed_ms={row['embed_ms']:5}"
            )
            if row["misses"]:
                print(f"  {'':16} missed: {', '.join(row['misses'])}")
        print()

    if args.markdown:
        lines = [
            "# Chunking comparison",
            "",
            "Generated by `scripts/chunking_benchmark.py`. Every number below was measured on this",
            "machine against the synthetic corpus in `sample_data/corpus` and the question set in",
            "`sample_data/eval/questions.json`. Nothing here is estimated, and nothing is generated",
            "by a model: a question counts as retrieved when the chunk holding its answer passage is",
            "in the top k, which is a property of chunking plus embeddings alone.",
            "",
            f"- Documents: {len(documents)}",
            f"- Questions: {len(questions)}",
            f"- Embeddings: {settings.embedding_model} (cosine similarity, brute force in this harness)",
            f"- Overlap: {settings.chunk_overlap_tokens} tokens",
            "- `whole_document` is the floor: one chunk per document, no structure.",
            "",
        ]
        for size in sizes:
            lines += [
                f"## Budget {size} tokens",
                "",
                # The corpus size is in every row, not only in the header: a recall figure
                # copied out of this table without the size beside it is how a 1.000 measured on
                # fourteen documents gets quoted as if it described a real corpus.
                f"| Strategy | Docs | Questions | Chunks | Avg chars | Recall@1 | Recall@3 | "
                f"Recall@{top_k} | MRR | Chunk ms | Embed ms |",
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
            for row in [entry for entry in rows if entry["size"] == size]:
                lines.append(
                    f"| {row['strategy']} | {len(documents)} | {len(questions)} | {row['chunks']} | "
                    f"{row['avg_chars']} | {row['recall1']:.3f} | {row['recall3']:.3f} | "
                    f"{row['recallk']:.3f} | {row['mrr']:.3f} | {row['chunk_ms']} | {row['embed_ms']} |"
                )
            lines.append("")
        for row in rows:
            if row["misses"]:
                lines.append(
                    f"- `{row['strategy']}` at {row['size']} tokens missed: {', '.join(row['misses'])}"
                )
        args.markdown.write_text("\n".join(lines) + "\n")
        print(f"wrote {args.markdown}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
