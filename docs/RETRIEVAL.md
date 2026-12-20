# Retrieval modes

Measured by `scripts/retrieval_benchmark.py` against a running stack, on the synthetic
corpus and the question set in `sample_data/eval/questions.json`. A question counts as
retrieved when a returned chunk contains its answer passage verbatim; nothing is
generated, so the numbers describe retrieval alone.

- Questions: 14, top-5
- `dense`: bge-small embeddings only.
- `hybrid`: dense plus lexical (PostgreSQL full-text) fused with reciprocal rank fusion.
- `hybrid_rerank`: hybrid, then a cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2`) reorders the
  fused candidates. `Reranked: True` means the model actually ran; it is not asserted.
- Measured through the app in-process against a temporary PostgreSQL (`--in-process`), because the
  native stack was restarted twice during this run and a measurement should not depend on it.

| Mode | Recall@1 | Recall@3 | Recall@5 | MRR | Mean ms | Reranked |
| --- | --- | --- | --- | --- | --- | --- |
| dense | 0.929 | 1.000 | 1.000 | 0.964 | 39.2 | False |
| hybrid | 0.857 | 1.000 | 1.000 | 0.929 | 20.5 | False |
| hybrid_rerank | 0.929 | 1.000 | 1.000 | 0.964 | 464.0 | True |


## What these numbers say, including the part I did not want

**Hybrid retrieval did not improve on dense retrieval here.** Recall@1 fell from 0.929 to 0.857 and
MRR from 0.964 to 0.929. Reranking brought both back to exactly the dense figure, at 464 ms per
query instead of 39 ms. Recall@5 is 1.000 in every mode.

Two honest explanations, and neither is a reason to call the milestone a success:

1. The question set cannot separate the modes. Fourteen questions, each answerable from one passage,
   over an index of about 30 chunks: top-5 covers a sixth of the corpus, so every mode reaches 1.000.
   The only signal is which passage comes first, and that is one question's worth of difference.
2. Fusion is not free. Reciprocal rank fusion lets a lexical hit outrank a dense hit, and the lexical
   side matches words, not meaning: the question "What is the penalty for a late delivery under the
   Al-Noor contract?" shares the word "penalty" with the audit report's finding about how the penalty
   was mis-calculated, and the fusion promoted it. That is a real, explainable failure, not noise.

So the default remains `dense`. Hybrid and rerank are implemented, tested, exposed through the API
(`mode`), and measured; they are not the default because they have not earned it. What would change
that: a larger corpus, questions whose answers are identifiers or exact phrases (where the lexical
side wins by construction), and enough questions for a one-question difference to mean something.
That is Milestone 11's evaluation, and the harness is now able to compare modes rather than only
strategies.
