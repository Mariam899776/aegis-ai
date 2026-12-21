#!/usr/bin/env python
"""Measure the answering path, not just retrieval: faithfulness, citations, abstention.

The definitions this implements are written down in `docs/EVALUATION.md`. Each one is a
deterministic check against the text of the document, never a judge model's opinion, because a
metric that depends on a judge measures the judge.

Every presented claim is re-checked here, independently of the validator that admitted it: the
quote is looked for on the page the claim cites, in the source file. If the validator is broken,
this script finds out; it does not inherit the validator's answer.

    backend/.venv/bin/python scripts/answer_benchmark.py --split dev --limit 60
    backend/.venv/bin/python scripts/answer_benchmark.py --split all --json results.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import retrieval_benchmark as rb  # noqa: E402


def collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def page_text(path: pathlib.Path, page: int) -> str | None:
    """The text of one page, or None when this harness cannot read that format.

    A claim whose source is a format this script cannot read is counted as unverifiable and
    excluded from the faithfulness denominator, rather than silently counted as a failure: the
    difference between "the quote is wrong" and "I could not look" has to survive into the number.
    """
    if path.suffix == ".pdf":
        with pymupdf.open(path) as document:
            if 1 <= page <= document.page_count:
                return document[page - 1].get_text()
        return ""
    if path.suffix == ".txt":
        return path.read_text(encoding="utf-8", errors="ignore")
    return None


def git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:  # pragma: no cover - a benchmark should still run outside a repo
        return "unknown"


def config_hash() -> str:
    """A hash of the settings that decide these numbers, so a result names its configuration."""
    from app.core.config import Settings

    settings = Settings()
    payload = json.dumps(
        {
            "chunk_strategy": settings.chunk_strategy,
            "chunk_size_tokens": settings.chunk_size_tokens,
            "chunk_overlap_tokens": settings.chunk_overlap_tokens,
            "embedding_model": settings.embedding_model,
            "retrieval_mode": settings.retrieval_mode,
            "retrieval_min_score": settings.retrieval_min_score,
            "answer_min_coverage": settings.answer_min_coverage,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode()).hexdigest()[:12]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="dev", choices=["dev", "held_out", "all"])
    parser.add_argument("--limit", type=int, default=0, help="0 means every selected question")
    parser.add_argument(
        "--retrieval-mode",
        default=None,
        choices=["dense", "hybrid", "hybrid_rerank"],
        help="override AEGIS_RETRIEVAL_MODE; abstention does not need the cross-encoder",
    )
    parser.add_argument(
        "--answer-coverage",
        type=float,
        default=None,
        help="override AEGIS_ANSWER_MIN_COVERAGE, the threshold that decides abstention",
    )
    parser.add_argument(
        "--only-unanswerable",
        action="store_true",
        help="ask only the questions the corpus does not answer, to measure abstention",
    )
    parser.add_argument("--json", type=pathlib.Path, default=None)
    args = parser.parse_args()

    # The settings are read from the environment when the app is built, so an override has to
    # be set before the client exists. The overrides are recorded in the result, because a
    # threshold study whose settings are not in its output is not reproducible.
    overrides: dict[str, object] = {}
    if args.retrieval_mode:
        os.environ["AEGIS_RETRIEVAL_MODE"] = args.retrieval_mode
        overrides["retrieval_mode"] = args.retrieval_mode
    if args.answer_coverage is not None:
        os.environ["AEGIS_ANSWER_MIN_COVERAGE"] = str(args.answer_coverage)
        overrides["answer_min_coverage"] = args.answer_coverage

    questions = json.loads(rb.QUESTIONS.read_text())["questions"]
    if args.split != "all":
        questions = [q for q in questions if q.get("split", "dev") == args.split]
    if args.only_unanswerable:
        questions = [q for q in questions if q.get("answer_contains") is None]
    if args.limit:
        questions = questions[: args.limit]

    tmp = pathlib.Path(tempfile.mkdtemp(prefix="aegis-answer-bench-"))
    client = rb.in_process_client(tmp)
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Answer Benchmark",
            "full_name": "Mariam Shebl",
            "email": "answer-bench@example.com",
            "password": "correct-horse-battery-9",
        },
    )
    headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}

    files = [p for d in rb.CORPUS_DIRS if d.exists() for p in sorted(d.iterdir())]
    by_name = {path.name: path for path in files}
    by_id: dict[str, pathlib.Path] = {}
    for path in files:
        with path.open("rb") as handle:
            response = client.post(
                "/api/v1/documents",
                headers=headers,
                files={"file": (path.name, handle, "application/octet-stream")},
                data={"document_type": "other"},
            )
        if response.status_code == 201:
            by_id[response.json()["document"]["id"]] = path
    print(f"indexed {len(by_id)} documents, asking {len(questions)} questions", flush=True)

    presented = supported = cited_right = withheld = unverifiable = 0
    answerable = abstained_on_answerable = 0
    unanswerable = abstained_on_unanswerable = 0
    latencies: list[float] = []
    failures: list[dict] = []

    for position, item in enumerate(questions, start=1):
        started = time.perf_counter()
        run = client.post(
            "/api/v1/agent/runs", headers=headers, json={"question": item["question"]}
        ).json()
        latencies.append(run.get("latency_ms") or (time.perf_counter() - started) * 1000)
        status = run.get("status")
        has_answer = item.get("answer_contains") is not None
        if has_answer:
            answerable += 1
        else:
            unanswerable += 1

        if status != "answered":
            if has_answer:
                abstained_on_answerable += 1
            else:
                abstained_on_unanswerable += 1
            if status != "abstained":
                failures.append({"id": item["id"], "status": status, "error": run.get("error")})
            continue

        for claim in run.get("claims") or []:
            if not claim.get("valid"):
                withheld += 1
                continue
            presented += 1
            quote = collapse(claim.get("quote") or claim.get("text") or "")
            path = by_id.get(str(claim.get("document_id")))
            page = claim.get("page")
            if path is None or page is None:
                failures.append({"id": item["id"], "why": "claim without document or page"})
                continue
            raw = page_text(path, int(page))
            if raw is None:
                unverifiable += 1
                presented -= 1
                continue
            text = collapse(raw)
            if quote and quote in text:
                supported += 1
                cited_right += 1
            else:
                failures.append(
                    {
                        "id": item["id"],
                        "why": "quote not on the cited page",
                        "document": path.name,
                        "page": page,
                        "quote": quote[:120],
                    }
                )
        if position % 20 == 0:
            print(f"  {position}/{len(questions)}", flush=True)

    def rate(numerator: int, denominator: int) -> float | None:
        return round(numerator / denominator, 3) if denominator else None

    result = {
        "git_sha": git_sha(),
        "config_hash": config_hash(),
        "split": args.split,
        "overrides": overrides,
        "questions": len(questions),
        "documents": len(by_id),
        "presented_claims": presented,
        "faithfulness": rate(supported, presented),
        "unsupported_claim_rate": rate(presented - supported, presented),
        "citation_accuracy": rate(cited_right, presented),
        "withheld_claims": withheld,
        "unverifiable_claims": unverifiable,
        "withheld_rate": rate(withheld, presented + withheld),
        "correct_abstention": rate(abstained_on_unanswerable, unanswerable),
        "false_abstention": rate(abstained_on_answerable, answerable),
        "answerable": answerable,
        "unanswerable": unanswerable,
        "mean_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else None,
        "failures": failures[:20],
    }
    print(json.dumps(result, indent=2))

    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
