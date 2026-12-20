# Evaluation

The point of this directory is to replace adjectives with measurements. It ships empty at Milestone 1
and is populated in Milestone 11.

## Dataset

200+ questions, each with a verified answer and the chunk ids that must be retrieved to answer it.

| Category | Count | What it tests |
| --- | --- | --- |
| Factual | 45 | Single-passage lookup |
| Exact identifier | 30 | Contract numbers, PO numbers, equipment tags - where BM25 beats dense |
| Multi-document | 35 | Synthesis across two or more documents |
| Multi-hop | 30 | Graph traversal: incident → equipment → manual → project |
| Contradiction | 20 | Detecting conflicting statements and citing both |
| Unanswerable | 20 | Correct abstention |
| Outdated | 15 | Preferring the current version over a superseded one |
| Risk | 25 | Evidence-based risk identification and scoring |

Verification rule: a question is admitted only when two independent passes agree on the expected
answer and the supporting chunk ids. Questions that cannot be pinned to specific chunks are rejected,
because they cannot measure retrieval.

Held-out set: 40 questions scored once per milestone, never used for tuning.

## Metrics

| Metric | Kind | How |
| --- | --- | --- |
| Faithfulness | judged | Every claim entailed by cited evidence |
| Answer relevancy | judged | Answer addresses the question asked |
| Context precision | computed | Fraction of retrieved chunks that are relevant, rank-weighted |
| Context recall | computed | Fraction of required chunks retrieved |
| Recall@k | computed | Required chunks present in top k |
| Precision@k | computed | Relevant fraction of top k |
| MRR | computed | Mean reciprocal rank of the first required chunk |
| nDCG@k | computed | Graded ranking quality |
| Citation accuracy | computed | Citations that pass all three validation checks |
| Unsupported claim rate | computed | Claims without supporting evidence / total claims |
| Correct abstention rate | computed | Abstentions on unanswerable questions / unanswerable questions |
| Retrieval latency | measured | p50 / p95 per pipeline |
| Generation latency | measured | p50 / p95 per pipeline |
| Cost per query | measured | Tokens × configured price; zero for local models, recorded as zero |

LLM-judged metrics use one fixed prompt and one fixed judge configuration, and are always reported
next to the deterministic metrics so a reader can see whether a claimed gain is measured or judged.

## Pipelines compared

| Id | Pipeline |
| --- | --- |
| A | Dense vector retrieval only |
| B | Hybrid: dense + BM25 with RRF |
| C | B + cross-encoder reranking |
| D | C + knowledge graph fusion |
| E | Full agentic: planner, corrective retrieval, verification |

Each run records: dataset version and checksum, pipeline id, configuration hash, git sha, model ids,
per-question results, and aggregate metrics. Results are committed as JSON so a number in the README
can always be traced to the run that produced it.
