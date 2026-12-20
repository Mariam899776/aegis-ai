# Evaluation

Numbers here come from a committed run of `scripts/retrieval_benchmark.py`, not from an
estimate. The question set is `sample_data/eval/questions-eval.json`.

## The question set

219 questions over the evaluation corpus (63 documents), in eight categories. Every question
carries the expected answer as a verbatim span, and `scripts/add_eval_questions.py` refuses to
write the file if any span is not found in the document it points at, so the set cannot
measure its own mistakes.

| Category | Questions | What it asks |
| --- | --- | --- |
| `exact_phrase` | 34 | A sentence the document states almost word for word |
| `identifier` | 35 | A contract or incident reference, and the record it belongs to |
| `number` | 57 | An amount, a rate, a count, a duration |
| `date` | 27 | When a term runs, when an event happened |
| `paraphrase` | 14 | The same fact, asked in words the document does not use |
| `cross_reference` | 33 | A fact that names another entity (the supplier on site, the liability cap) |
| `multi_document` | 14 | A question that needs two documents to answer |
| `unanswerable` | 5 | Nothing in the corpus answers it; abstention is the correct result |

43 of the 219 are marked `held_out`, fixed by position so the split does not move when
questions are appended.

## Measured: retrieval

Run on 2026-12-21 against an in-process stack (same code path as the server, through the same
HTTP surface), 63 documents, 214 answerable questions, top 5:

| Mode | recall@1 | recall@3 | recall@5 | MRR | mean latency |
| --- | --- | --- | --- | --- | --- |
| dense | 0.509 | 0.710 | 0.794 | 0.623 | 31 ms |
| hybrid | 0.519 | 0.766 | 0.855 | 0.660 | 34 ms |
| hybrid + rerank | 0.607 | 0.785 | 0.827 | 0.711 | 757 ms |

These are the numbers after the contextual-index fix described below. Before it, the same run
scored dense 0.383 / 0.664 / 0.724, hybrid 0.481 / 0.682 / 0.766 and hybrid+rerank 0.607 / 0.785 /
0.832. The fix is worth +7.0 points of dense recall@5 and +8.9 points of hybrid recall@5, and it
left the reranked mode where it was, which is what a reranker does: it recovers what the index
loses, so an index that loses less has less to recover.

Read it honestly: on a corpus this size, the best pipeline still fails to put the answering
passage in the top five for **one question in six**. That is the number that matters, and it is
worse than the earlier 1.000 recall@5 the project recorded, because that figure came from a
corpus small enough that top-5 was not a constraint. Reranking buys 0.10 recall@1 for about 22x the latency, and on recall@5 it is now slightly
*worse* than plain hybrid (0.827 against 0.855), which is worth saying plainly rather than
rounding away.

The contextual-index fix came from a specific failure. A question naming a contract by reference
("What is the value of contract NW-C-2025-005?") missed in every mode, and the passage holding
the value was in the index all along: the chunk read "The contract runs for twelve months and its
total value is EGP 3,350,000" with no reference in it at all, while the reference appeared only in
the title and liability chunks. Chunks are now embedded and lexically indexed under their document
name and section path, while the stored content that citations quote stays clean, so a prefix can
never appear in a quote.

The contract-value questions (`c5b`, `c7b`, `c8b`, `y3b`-`y8b`) still miss in every mode after
that fix, so the diagnosis was incomplete for that exact class: the identifier is now in the
indexed text and they still do not rank. The overall gain is real and measured; the cause of
those remaining misses is not diagnosed, and no claim is made about it here.

## What this does not measure yet

- Two of the five pipelines the specification asks for: hybrid + graph, and the full agentic
  run. The three above are the retrieval modes only.
- The metric set beyond retrieval: nDCG, precision@k, context precision and recall,
  faithfulness, answer relevancy, citation accuracy, unsupported claim rate, correct
  abstention rate, cost.
- The held-out split is marked in the file but not yet reported separately; the table above is
  over all answerable questions.
- Nothing here is a claim about an Arabic corpus.

Reproduce with:

```
backend/.venv/bin/python scripts/retrieval_benchmark.py --in-process
```
