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
| dense | 0.509 | 0.710 | 0.794 | 0.623 | 33 ms |
| hybrid | 0.584 | 0.748 | 0.846 | 0.697 | 34 ms |
| hybrid + rerank | 0.607 | 0.780 | 0.832 | 0.710 | 1245 ms |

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

The contract-value questions still missed after that fix, so the answering chunk was probed
directly: its top 20 chunks in both modes, printed with scores. The chunk holding the value was
absent from all 20, while the list was crowded with parent chunks scoring exactly 0.000. Parents
hold the same text as their children and are never embedded, so a parent that the lexical search
returns can only take a slot with no vector behind it, and every slot it takes is a slot a real
chunk loses. The lexical query now excludes them.

That fixed the class it was aimed at. Hybrid recall@1 went 0.519 to 0.584, MRR 0.660 to 0.697, and
the misses fell from ten to five (`c3b`, `y8b`, and three paraphrase questions). Recall@5 moved
0.855 to 0.846, which is the trade this fix makes and is not rounded away.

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

## The metric set, defined before it is measured

These are the definitions the comparison will be built on. Each one is a deterministic check
against stored text, not a model's opinion of an answer, because a metric that depends on a judge
model measures the judge. Only the retrieval rows above are measured today; the rest are defined
here so the harness cannot quietly redefine them once the numbers exist.

**Retrieval (measured).**

- `recall@k`: the share of answerable questions whose answering passage appears in the top k
  chunks. A passage counts as retrieved only if its expected answer span is in the returned chunk,
  verbatim after whitespace collapse.
- `MRR`: mean of 1/rank of the first chunk containing the answer, 0 when it is not returned.
- `precision@k`: the share of the k returned chunks that come from the document the question is
  about. A mode that finds the answer inside five chunks from five other documents is not precise,
  even when its recall is identical.
- `nDCG@k`: with one relevant passage per question, 1/log2(rank+1), normalised by the ideal 1.0.

**Answering (defined, not yet measured).**

- `faithfulness`: of the claims presented in an answer, the share whose quote appears verbatim on
  the page the claim cites. Re-checked independently of the validator that admitted the claim, so
  a bug in the validator cannot score itself as correct.
- `unsupported claim rate`: presented claims that fail that independent check, divided by presented
  claims. It should be zero by construction, and it is reported anyway because "by construction" is
  the claim under test.
- `withheld rate`: claims the validator rejected, divided by claims it saw. This is the number that
  makes faithfulness readable: a system that withholds everything is faithful and useless.
- `citation accuracy`: presented claims whose cited document, page and section all contain the
  quote. A claim whose quote is real but whose page number is wrong fails here and passes
  faithfulness, which is why both exist.
- `correct abstention rate`: of the questions with no answer in the corpus, the share the run
  abstains on.
- `false abstention rate`: of the questions that do have an answer, the share the run abstains on.
  Reported beside the previous number and never without it: a system that always abstains scores a
  perfect correct-abstention rate.
- `cost`: in this deployment there is no paid model in the answering path, so cost is zero by
  design and the real price is latency. Latency is reported per mode, and a mode that buys recall
  with 20x the latency says so in the same table.

## Measured: answering

`scripts/answer_benchmark.py` asks the questions through the real agent path (`POST /agent/runs`)
and re-checks every presented claim against the source file itself, independently of the
validator that admitted it. Run on 2026-12-21 at `0157726`, config hash `0731d842692b`, 63
documents.

**First 30 dev-split questions (all answerable):**

| Metric | Value |
| --- | --- |
| Presented claims | 60 |
| Faithfulness | 1.000 |
| Unsupported claim rate | 0.000 |
| Citation accuracy | 1.000 |
| Withheld claims | 0 |
| False abstention | 0.133 (4 of 30 answerable questions abstained) |
| Mean latency | 1764 ms |

**The five unanswerable questions:**

| Metric | Value |
| --- | --- |
| Correct abstention | 0.800 (4 of 5) |
| Claims presented on the one it answered | 3 |

Read the two tables together, because either alone flatters the system.

- **Faithfulness 1.000 with zero withheld claims is a property of the design, not a triumph.** The
  answer is extractive: every claim is a quotation from a chunk, so a quote that is in the chunk is
  in the page. The metric exists to catch the day that stops being true, and the run that reports
  it must not present it as evidence of quality. The number that carries information here is false
  abstention: **one answerable question in seven** got no answer.
- **Correct abstention 0.800 means one unanswerable question in five produced a confident,
  well-cited answer to a different question.** Its claims are faithful, which is exactly why this
  is the dangerous failure: nothing in the output looks wrong. The abstention threshold was set on
  a smaller corpus and has not been tuned on this one.
- These are the first 30 dev questions, not the whole set, and the unanswerable set is five
  questions. Both are too small to treat as stable, and the numbers are reported at this size
  rather than withheld until they look better.

## Dev and held-out, reported separately

Same harness, same corpus, 30 questions from each split, run at `edaccfd`. The splits are never
blended into one figure: a single number is how a project convinces itself it generalises.

| Metric | Dev (30 questions) | Held-out (30 questions) |
| --- | --- | --- |
| Answerable questions | 30 | 29 |
| Unanswerable questions | 0 | 1 |
| Presented claims | 60 | 46 |
| Faithfulness | 1.000 | 1.000 |
| Citation accuracy | 1.000 | 1.000 |
| Withheld claims | 0 | 0 |
| Unverifiable claims | 0 | 1 |
| False abstention | 0.133 | **0.241** |
| Correct abstention | not measured (no unanswerable question in the sample) | 1.000 (1 of 1) |
| Mean latency | 1764 ms | 2498 ms |

What this shows, stated plainly:

- **False abstention nearly doubles on the held-out questions** (0.133 to 0.241). The threshold
  under-answers on questions it was not set against, which is the generalisation failure the split
  exists to expose.
- The held-out "correct abstention 1.000" is one question. It is reported because the definition
  says to report it, and it means nothing at that size; it is not evidence of anything.
- One claim could not be verified because its source is a format this harness does not read. It is
  counted separately rather than as a failure, because "the quote is wrong" and "I could not look"
  are different facts.
- The full 176-question dev run was started and abandoned: under memory pressure each question cost
  tens of seconds instead of the ~3 seconds it costs on an idle machine, which puts a full split
  run past an hour. The numbers above are 30-question samples, and they are labelled as such rather
  than presented as full-split results.

## The abstention threshold, with the curve

Abstention is decided by `answer_min_coverage`: the share of the question's terms the accepted
claim covers. The study below ran **without the reranker** (`hybrid`, not `hybrid_rerank`) and with
that choice recorded in each result: abstention is a property of a cutoff against retrieval quality,
and a cross-encoder costing twenty times the latency adds noise to a study about a cutoff. These
numbers therefore do not describe the full pipeline, and they are not presented as if they did.

63 documents, `hybrid`, 2026-12-21:

| `answer_min_coverage` | False abstention (20 dev questions) | Correct abstention (5 unanswerable) |
| --- | --- | --- |
| 0.34 (current) | 0.200 | 0.800 |
| 0.50 | 0.350 | 1.000 |

Both settings either side of the current value, and neither is acceptable:

- At **0.34** the system refuses one answerable question in five and still answers one unanswerable
  question in five.
- At **0.50** it refuses every unanswerable question correctly, and refuses more than a third of the
  answerable ones. That is a system that abstains its way to a good abstention score.

Raising the threshold buys correct abstention at roughly 1.5 points of false abstention per 0.1 of
coverage, which is not a trade worth tuning: it is evidence that coverage is a weak signal for
"can this be answered", because it measures how much of the question's wording appears in the
claim, not whether the claim answers the question. The next step is a better signal (a score margin
between the best and second-best passage, or a judge on the claim-question pair), not a different
number in the same slot. Tuning this knob further would produce a nicer table and a worse system.

The held-out split has not been run at either setting yet; that is the next measurement, and it is
reported separately when it exists.

## The alternative that was rejected: a judge in the answering path

The obvious fix for the abstention problem is a model that reads the question and the claim and
decides whether the claim answers it. It is rejected here, and the reason is not cost.

A judge in the answering path would decide what counts as answerable, which means the abstention
claim could no longer be checked against the documents: the system would be graded on whether it
agrees with a model, and the project's central promise, that every claim traces to a sentence in a
source, would stop being falsifiable at exactly the point where it matters. A judge can still be
used to *measure* the system from outside, where its errors are visible in a report rather than
hidden inside the thing being measured.

The replacement being built is a score margin: the gap between the best passage and the next best
one for the same question. It is deterministic, it needs no model in the answering path, and its
curve will be published the same way the coverage curve above was, on both splits, so the next
reader sees where it stops working rather than only where the tuning stopped.
