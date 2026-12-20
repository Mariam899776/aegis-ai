"""Measure the retrieval modes on the evaluation corpus.

A test rather than a script because it needs the same fixtures as the rest of the
suite: a migrated database, the application wired in demo mode, inline ingestion.
A standalone script kept hanging on the HTTP client after the uploads, which is a
harness problem rather than a retrieval problem, and a benchmark that cannot run
unattended is not a benchmark.

    WRITE_BENCHMARK=1 python -m pytest tests/test_retrieval_modes.py -q -s
"""

from __future__ import annotations

import json
import os
import pathlib

import pytest
from fastapi.testclient import TestClient

from app.core.config import DeploymentMode
from tests.conftest import TEST_DB_URL, make_settings, requires_db

pytestmark = [pytest.mark.integration, requires_db]

ROOT = pathlib.Path(__file__).resolve().parents[2]
CORPUS_DIRS = [ROOT / "sample_data" / "corpus", ROOT / "sample_data" / "corpus-eval"]
QUESTIONS = ROOT / "sample_data" / "eval" / "questions-eval.json"
#: Which modes to measure. One at a time keeps the process inside this machine's
#: memory: the embedding model, the cross-encoder and a 62-document index do not
#: fit together, and a killed run measures nothing.
MODES = os.environ.get("BENCH_MODES", "dense,hybrid,hybrid_rerank").split(",")


@pytest.fixture
def api(tmp_path):
    """A client with its own sessions, not the test's shared one.

    The other tests share a single session so their work rolls back. A benchmark
    that ingests 63 documents through one session keeps every page, chunk, vector,
    entity and edge in its identity map, and that is what killed the first attempt
    with the process out of memory. Each request gets its own session here, and the
    organization is deleted at the end.
    """
    from fastapi.testclient import TestClient

    from app.main import create_app

    settings = make_settings(
        db={"url": TEST_DB_URL},  # type: ignore[arg-type]
        storage_root=str(tmp_path / "storage"),
        ingestion_inline=True,
        deployment_mode=DeploymentMode.DEMO,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def _normalise(text: str) -> str:
    return " ".join(text.split()).lower()


def test_measure_retrieval_modes(api: TestClient, register_org) -> None:
    if not os.environ.get("WRITE_BENCHMARK"):
        pytest.skip("set WRITE_BENCHMARK=1 to run the retrieval benchmark")

    owner = register_org()
    files = [
        path
        for directory in CORPUS_DIRS
        if directory.exists()
        for path in sorted(directory.iterdir())
    ]
    uploaded = 0
    for path in files:
        with path.open("rb") as handle:
            response = api.post(
                "/api/v1/documents",
                headers=owner["headers"],
                files={"file": (path.name, handle, "application/octet-stream")},
                data={"document_type": "other"},
            )
        assert response.status_code == 201, f"{path.name}: {response.text[:200]}"
        uploaded += 1
    print(f"\ndocuments: {uploaded}")

    payload = json.loads(QUESTIONS.read_text())
    questions = [item for item in payload["questions"] if item.get("answer_contains")]
    top_k = payload.get("top_k", 5)
    print(f"questions: {len(questions)}  top_k: {top_k}")

    rows = []
    for mode in MODES:
        ranks: list[int | None] = []
        reranked = False
        timings: list[float] = []
        for item in questions:
            response = api.post(
                "/api/v1/retrieval/search",
                headers=owner["headers"],
                json={"query": item["question"], "top_k": top_k, "mode": mode},
            )
            assert response.status_code == 200, response.text
            body = response.json()
            reranked = reranked or bool(body.get("reranked"))
            timings.append(body["duration_ms"])
            needle = _normalise(item["answer_contains"])
            rank = None
            for position, chunk in enumerate(body["chunks"], start=1):
                if needle in _normalise(chunk["content"]):
                    rank = position
                    break
            ranks.append(rank)

        def recall(k: int, measured: list[int | None] = ranks) -> float:
            return sum(1 for rank in measured if rank and rank <= k) / len(measured)

        row = {
            "mode": mode,
            "recall1": recall(1),
            "recall3": recall(3),
            "recall5": recall(top_k),
            "mrr": sum((1.0 / rank) if rank else 0.0 for rank in ranks) / len(ranks),
            "misses": [
                item["id"] for item, rank in zip(questions, ranks, strict=True) if rank is None
            ],
            "reranked": reranked,
            "mean_ms": round(sum(timings) / len(timings), 1),
        }
        rows.append(row)
        print(
            f"  {mode:14} r@1={row['recall1']:.3f} r@3={row['recall3']:.3f} "
            f"r@{top_k}={row['recall5']:.3f} mrr={row['mrr']:.3f} "
            f"mean_ms={row['mean_ms']:7} reranked={row['reranked']} missed={len(row['misses'])}"
        )

    suffix = "" if len(MODES) == 3 else "-" + "-".join(MODES)
    markdown = ROOT / "docs" / f"RETRIEVAL{suffix}.md"
    lines = [
        "# Retrieval modes",
        "",
        "Measured by `backend/tests/test_retrieval_modes.py` (`WRITE_BENCHMARK=1`) against a",
        "migrated PostgreSQL with the application in demo mode: it uploads both corpora through",
        "the API and asks every answerable question in each mode. A question counts as retrieved",
        "when a returned",
        "chunk contains its answer passage verbatim; nothing is generated.",
        "",
        f"- Documents: {uploaded}",
        f"- Questions: {len(questions)} answerable, top-{top_k}",
        "- `dense`: bge-small embeddings only.",
        "- `hybrid`: dense plus PostgreSQL full-text, fused with reciprocal rank fusion.",
        "- `hybrid_rerank`: hybrid, then a cross-encoder reorders the fused candidates.",
        "",
        f"| Mode | Recall@1 | Recall@3 | Recall@{top_k} | MRR | Mean ms | Reranked | Missed |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['mode']} | {row['recall1']:.3f} | {row['recall3']:.3f} | "
            f"{row['recall5']:.3f} | "
            f"{row['mrr']:.3f} | {row['mean_ms']} | {row['reranked']} | {len(row['misses'])} |"
        )
    lines.append("")
    for row in rows:
        if row["misses"]:
            lines.append(f"- `{row['mode']}` missed: {', '.join(row['misses'][:25])}")
    markdown.write_text("\n".join(lines) + "\n")
    print(f"wrote {markdown}")
