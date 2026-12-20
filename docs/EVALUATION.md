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
| dense | 0.383 | 0.664 | 0.724 | 0.515 | 32 ms |
| hybrid | 0.481 | 0.682 | 0.766 | 0.607 | 35 ms |
| hybrid + rerank | 0.607 | 0.785 | 0.832 | 0.709 | 755 ms |

Read it honestly: on a corpus this size, the best pipeline still fails to put the answering
passage in the top five for **one question in six**. That is the number that matters, and it is
worse than the earlier 1.000 recall@5 the project recorded, because that figure came from a
corpus small enough that top-5 was not a constraint. Reranking buys 0.17 recall@1 for 20x the
latency. The contract-value questions (`c5b` through `y8b`) miss in every mode, including dense,
so fusion is not what fails them; whether the cause is chunking or the index has not been
diagnosed.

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
