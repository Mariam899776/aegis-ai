#!/usr/bin/env python
"""Measure retrieval modes on the same index and the same questions.

Run against a live stack (scripts/start_stack_native.sh or docker compose): it
uploads the synthetic corpus once, then asks the evaluation questions in each
retrieval mode through the API, so the numbers describe the code that serves
requests rather than a copy of it inside the script.

A question counts as retrieved when a returned chunk contains its answer passage
verbatim, with whitespace collapsed. Nothing is generated.

    python scripts/retrieval_benchmark.py --base-url http://127.0.0.1:8000/api/v1
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import time

import httpx

ROOT = pathlib.Path(__file__).resolve().parents[1]
CORPUS_DIRS = [ROOT / "sample_data" / "corpus", ROOT / "sample_data" / "corpus-eval"]
QUESTIONS = ROOT / "sample_data" / "eval" / "questions-eval.json"
MODES = ["dense", "hybrid", "hybrid_rerank"]


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def sign_in(client: httpx.Client, email: str, password: str) -> str:
    login = client.post("/auth/login", json={"email": email, "password": password})
    if login.status_code == 200:
        return login.json()["access_token"]
    unique = int(time.time())
    registered = client.post(
        "/auth/register",
        json={
            "organization_name": f"Retrieval Benchmark {unique}",
            "full_name": "Mariam Shebl",
            "email": f"bench-{unique}@example.com",
            "password": password,
        },
    )
    registered.raise_for_status()
    return registered.json()["access_token"]


def upload_corpus(client: httpx.Client, headers: dict[str, str]) -> list[str]:
    documents = []
    for path in sorted(CORPUS.iterdir()):
        with path.open("rb") as handle:
            response = client.post(
                "/documents",
                headers=headers,
                files={"file": (path.name, handle, "application/octet-stream")},
                data={"document_type": "other"},
            )
        if response.status_code != 201:
            print(f"  skip {path.name}: {response.status_code} {response.text[:120]}")
            continue
        documents.append(response.json()["document"]["id"])
    print(f"  uploaded {len(documents)} documents")
    return documents


def wait_until_indexed(client: httpx.Client, headers: dict[str, str], ids: list[str]) -> None:
    deadline = time.time() + 180
    pending = set(ids)
    while pending and time.time() < deadline:
        for document_id in list(pending):
            status = client.get(f"/documents/{document_id}", headers=headers).json()["status"]
            if status in {"indexed", "failed"}:
                pending.discard(document_id)
                if status == "failed":
                    print(f"  document {document_id} failed to index")
        if pending:
            time.sleep(2)
    print(f"  {len(ids) - len(pending)} documents indexed")


def measure(client: httpx.Client, headers: dict[str, str], questions: list[dict], mode: str, top_k: int):
    ranks: list[int | None] = []
    reranked = False
    sparse_seen = 0
    timings = []
    for item in questions:
        response = client.post(
            "/retrieval/search",
            headers=headers,
            json={"query": item["question"], "top_k": top_k, "mode": mode},
        )
        response.raise_for_status()
        body = response.json()
        reranked = reranked or bool(body.get("reranked"))
        sparse_seen += int(body.get("sparse_candidates") or 0)
        timings.append(body["duration_ms"])
        needle = normalise(item["answer_contains"])
        rank = None
        for position, chunk in enumerate(body["chunks"], start=1):
            if needle in normalise(chunk["content"]):
                rank = position
                break
        ranks.append(rank)

    def recall_at(k: int) -> float:
        return sum(1 for rank in ranks if rank and rank <= k) / len(ranks)

    return {
        "mode": mode,
        "recall1": recall_at(1),
        "recall3": recall_at(3),
        "recall5": recall_at(top_k),
        "mrr": sum((1.0 / rank) if rank else 0.0 for rank in ranks) / len(ranks),
        "misses": [item["id"] for item, rank in zip(questions, ranks) if rank is None],
        "reranked": reranked,
        "sparse_candidates": sparse_seen,
        "mean_ms": round(sum(timings) / len(timings), 1),
    }


def in_process_client(tmp: pathlib.Path):
    """Run the app in-process against a temporary PostgreSQL.

    The native stack is the honest target, but it is a separate moving part; this
    mode measures the same code paths through the same HTTP surface without one.
    """
    import os
    import sys

    sys.path.insert(0, str(ROOT / "backend"))
    import pgserver
    from fastapi.testclient import TestClient

    data = tmp / "pg"
    data.mkdir(parents=True, exist_ok=True)
    server = pgserver.get_server(data)
    os.environ["AEGIS_DB_URL"] = f"postgresql+psycopg://postgres@/aegis?host={data}"
    with __import__("psycopg").connect(
        f"postgresql://postgres@/postgres?host={data}", autocommit=True
    ) as connection:
        if not connection.execute("SELECT 1 FROM pg_database WHERE datname = 'aegis'").fetchone():
            connection.execute("CREATE DATABASE aegis")

    from alembic import command
    from alembic.config import Config

    config = Config(str(ROOT / "backend" / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    config.set_main_option(
        "sqlalchemy.url", f"postgresql+psycopg://postgres@/aegis?host={data}"
    )
    command.upgrade(config, "head")

    from app.core.config import DeploymentMode, Environment, Settings
    from app.main import create_app

    settings = Settings(
        environment=Environment.TEST,
        deployment_mode=DeploymentMode.DEMO,
        db={"url": f"postgresql+psycopg://postgres@/aegis?host={data}"},  # type: ignore[arg-type]
        storage_root=str(tmp / "storage"),
        ingestion_inline=True,
        log_json=False,
        log_level="WARNING",
    )
    client = TestClient(create_app(settings), base_url="http://bench")
    client._pgserver = server  # keep the server alive for the run
    return client


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--email", default="benchmark@example.com")
    parser.add_argument("--password", default="correct-horse-battery-9")
    parser.add_argument("--markdown", type=pathlib.Path, default=None)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--in-process", action="store_true", help="run the app in-process instead of against a server")
    args = parser.parse_args()

    questions = json.loads(QUESTIONS.read_text())["questions"]
    answerable = [item for item in questions if item.get("answer_contains")]
    questions = answerable  # an unanswerable question has no passage to retrieve
    if args.in_process:
        import tempfile

        tmp = pathlib.Path(tempfile.mkdtemp(prefix="aegis-bench-"))
        client = in_process_client(tmp)
        run_benchmark(client, questions, args, prefix="/api/v1")
        return 0

    with httpx.Client(base_url=args.base_url, timeout=120) as client:
        token = sign_in(client, args.email, args.password)
        headers = {"Authorization": f"Bearer {token}"}
        run_benchmark(client, questions, args, prefix="", headers=headers)
        return 0


def run_benchmark(client, questions, args, *, prefix: str, headers: dict | None = None) -> None:
    if headers is None:
        registered = client.post(
            f"{prefix}/auth/register",
            json={
                "organization_name": "Retrieval Benchmark",
                "full_name": "Mariam Shebl",
                "email": "bench-inproc@example.com",
                "password": "correct-horse-battery-9",
            },
        )
        registered.raise_for_status()
        headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}

    print("uploading corpus", flush=True)
    ids = []
    files = [path for directory in CORPUS_DIRS if directory.exists() for path in sorted(directory.iterdir())]
    started = time.perf_counter()
    for path in files:
        with path.open("rb") as handle:
            response = client.post(
                f"{prefix}/documents",
                headers=headers,
                files={"file": (path.name, handle, "application/octet-stream")},
                data={"document_type": "other"},
            )
        if response.status_code != 201:
            print(f"  skip {path.name}: {response.status_code} {response.text[:120]}", flush=True)
            continue
        ids.append(response.json()["document"]["id"])
        print(f"  [{len(ids):3}/{len(files)}] {path.name} {time.perf_counter() - started:.1f}s", flush=True)
    print(f"  uploaded {len(ids)} documents", flush=True)
    print("  uploads are ingested inline, so they are indexed on return", flush=True)

    print(f"\nquestions: {len(questions)}  top_k: {args.top_k}")
    rows = []
    for mode in MODES:
        ranks: list[int | None] = []
        reranked = False
        timings = []
        for item in questions:
            response = client.post(
                f"{prefix}/retrieval/search",
                headers=headers,
                json={"query": item["question"], "top_k": args.top_k, "mode": mode},
            )
            response.raise_for_status()
            body = response.json()
            reranked = reranked or bool(body.get("reranked"))
            timings.append(body["duration_ms"])
            needle = normalise(item["answer_contains"])
            rank = None
            for position, chunk in enumerate(body["chunks"], start=1):
                if needle in normalise(chunk["content"]):
                    rank = position
                    break
            ranks.append(rank)
        recall = lambda k: sum(1 for rank in ranks if rank and rank <= k) / len(ranks)  # noqa: E731
        row = {
            "mode": mode,
            "recall1": recall(1),
            "recall3": recall(3),
            "recall5": recall(args.top_k),
            "mrr": sum((1.0 / rank) if rank else 0.0 for rank in ranks) / len(ranks),
            "misses": [item["id"] for item, rank in zip(questions, ranks) if rank is None],
            "reranked": reranked,
            "mean_ms": round(sum(timings) / len(timings), 1),
        }
        rows.append(row)
        print(
            f"  {mode:14} r@1={row['recall1']:.3f} r@3={row['recall3']:.3f} "
            f"r@{args.top_k}={row['recall5']:.3f} mrr={row['mrr']:.3f} "
            f"mean_ms={row['mean_ms']:7} reranked={row['reranked']}"
        )
        if row["misses"]:
            print(f"  {'':14} missed: {', '.join(row['misses'])}")

    if args.markdown:
        lines = [
            "# Retrieval modes",
            "",
            "Measured by `scripts/retrieval_benchmark.py` against a running stack, on the synthetic",
            "corpus and the question set in `sample_data/eval/questions.json`. A question counts as",
            "retrieved when a returned chunk contains its answer passage verbatim; nothing is",
            "generated, so the numbers describe retrieval alone.",
            "",
            f"- Questions: {len(questions)}, top-{args.top_k}",
            "- `dense`: bge-small embeddings only.",
            "- `hybrid`: dense plus lexical (PostgreSQL full-text) fused with reciprocal rank fusion.",
            "- `hybrid_rerank`: hybrid, then a cross-encoder reorders the fused candidates.",
            "",
            f"| Mode | Recall@1 | Recall@3 | Recall@{args.top_k} | MRR | Mean ms | Reranked |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for row in rows:
            lines.append(
                f"| {row['mode']} | {row['recall1']:.3f} | {row['recall3']:.3f} | "
                f"{row['recall5']:.3f} | {row['mrr']:.3f} | {row['mean_ms']} | {row['reranked']} |"
            )
        lines.append("")
        for row in rows:
            if row["misses"]:
                lines.append(f"- `{row['mode']}` missed: {', '.join(row['misses'])}")
        args.markdown.write_text("\n".join(lines) + "\n")
        print(f"\nwrote {args.markdown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
