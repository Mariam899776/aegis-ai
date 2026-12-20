# Prose contradiction judgement, measured

The deterministic layer reads numbers and dates. It cannot see that "the finding was closed"
and "the finding remains open" disagree, because neither sentence states a value. This is the
measurement behind the decision to add a model for that gap, and the statement of what the
measurement does not establish.

Numbers below come from `evaluation/nli/results.json`, produced by
`evaluation/nli/measure.py` against the labelled set in this directory. Nothing here is
estimated.

## The labelled set

| | |
| --- | --- |
| Pairs | 120 |
| English | 60 (30 dev, 30 test) |
| Arabic | 60 (30 dev, 30 test) |
| Labels | 40 agree, 40 contradict, 40 unrelated (evenly split across language and half) |

Composition, by construction rather than by topic:

| Construction | Examples in the set |
| --- | --- |
| Agreement, paraphrase | "runs from 1 February 2025 to 31 January 2026" / "expires on 31 January 2026" |
| Number mismatch | penalty EGP 250,000 against EGP 150,000; 82% against 92%; two incidents against one |
| Date mismatch | expiry 31 January 2026 against 2027; 14 March 2026 against 2025 |
| Explicit negation | "was closed" against "was not closed"; "was reported" against "was not reported" |
| Quantifier and polarity | "every delivery commitment met" against "missed two"; "both" against "neither" |
| Cause swap | belt tensioner against electrical fault |
| Scope mismatch | "procurement and delivery" against "payroll only" |
| Entity swap | Al-Noor Logistics against Horizon Packaging |
| Unrelated | a contract figure against the canteen opening time, the roof, the budget |

The vocabulary is the corpus's own (contract references, equipment tags, penalty and expiry
language, audit findings) because that is what the platform will meet. The sentences are
short and clean: one claim each, no co-reference, no table fragments, no OCR noise.

**How the pairs were chosen, stated plainly, because it bounds every number below.** One
person wrote them: me. There is no second annotator, so there is no inter-annotator
agreement figure, and no independent check that my "agree" is entailment rather than
similarity. The set was written before the model was run and has not been edited since, and
the threshold is chosen on the dev half and reported on the test half, which removes the
crudest form of tuning-to-the-test. It does not remove author bias. A model measured on
pairs written by the person who set its threshold is measured with a thumb on the scale;
the dev/test split is the most this set can offer, and it is not the same as an independent
sample.

## Method

* Model: `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli`, a multilingual MNLI/X-NLI cross-encoder,
  run on CPU with batch size 4. The checkpoint's label order is read from its own config;
  the script refuses to guess it.
* Threshold: chosen on dev, the lowest confidence threshold whose contradiction precision is
  at least 0.95 while still answering at least 80% of the pairs. Chosen value: **0.70**.
* Reported: the test half only, at that threshold.
* Baselines: the majority class of the dev split, and the lexical judge the application
  ships (`app/services/risk/nli.py`), imported rather than reimplemented so the baseline
  cannot drift from the shipped code.

## Results, test half (60 pairs, 20 per class)

| Judge | Accuracy | Contradict precision | Contradict recall |
| --- | --- | --- | --- |
| Majority class (always "agree") | 0.333 | 0.00 | 0.00 |
| Lexical (no model, what ships by default) | 0.550 | 0.762 | 0.80 |
| mDeBERTa-v3-base-mnli-xnli | **0.933** | **0.95** | **0.95** |

Per class, model, test half:

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| agree | 0.905 | 0.95 | 0.927 | 20 |
| contradict | 0.95 | 0.95 | 0.95 | 20 |
| unrelated | 0.947 | 0.90 | 0.923 | 20 |

By language, at each language's own threshold:

| Language | Accuracy | Contradict precision | Contradict recall |
| --- | --- | --- | --- | --- |
| English | 0.933 | 0.909 | 1.00 |
| Arabic | 0.933 | 1.00 | 0.90 |

Both languages are reported at the single global threshold of 0.70. A per-language
threshold was tried and rejected: Arabic dev precision was already 1.00 at zero confidence,
so the rule chose 0.00 for Arabic, bought no protection, and let two near-certain errors
through on the test half. A threshold of zero on a judge that is not calibrated across
languages is not a threshold. The Arabic numbers above are the same predictions under 0.70.

The margin over both baselines on the contradiction class is the reason the model route was
taken: +0.19 precision over the lexical judge and +0.95 over the majority class.

The lexical judge gained a closed table of status antonyms since the first measurement -
closed against open, on time against late, paid against unpaid, reported against not reported
- because without it the shipped default abstained on the commonest prose contradiction there
is. That took it from 0.533 to 0.550 accuracy and from 0.75 to 0.80 recall on contradictions,
and it also made it flag more unrelated pairs as contradictions, which is why its unrelated
precision is 0.436. The table is a vocabulary fact, not a judgement, and the cost is visible
in that column.

## The four errors on the test half

| Pair | Truth | Predicted | Confidence | Construction |
| --- | --- | --- | --- | --- |
| en-test-04 | agree | unrelated | 0.82 | "the belt tensioner failure was the cause identified" against "the investigation found that the belt tensioner had failed" |
| en-test-27 | unrelated | contradict | 0.71 | equipment CV-304 against "the Nile floods every August" |
| ar-test-19 | contradict | agree | **0.998** | "appears in two incident reports" against "appears in one incident report" |
| ar-test-25 | unrelated | agree | **0.973** | payment terms against "the team has four members" |

Two of the four are wrong with near-certainty, and both are Arabic. That is the finding that
matters more than the headline accuracy: **the confidence threshold does not catch the Arabic
failures.** The Arabic threshold chosen on dev came out at 0.00, because Arabic dev
contradiction precision was already 1.00, so the per-language rule bought no protection at
all; and the two Arabic errors arrive at 0.998 and 0.973, above any threshold that leaves the
set usable. Confidence from this checkpoint is not calibrated across languages, and treating a
high-confidence judgement as a verified one would be trusting something unearned.

## What ships, and what does not

Ships:

* `app/services/risk/nli.py`: a `ProseJudge` protocol, a lexical judge needing no
  dependencies (the default), and a `ModelJudge` that loads a checkpoint from
  `AEGIS_NLI_MODEL`. A judgement below the threshold is returned as an abstention with the
  reason, never as a label. A configured-but-missing model raises instead of silently
  degrading to the lexical judge.
* The labelled set, the harness and `results.json`, so the numbers can be re-derived.

Wired in, over a bounded candidate set, and it fires:

* Two corpus documents written to exercise the path - one supplier report saying deliveries
  arrived late, one supplier letter saying they arrived on time - produce a
  `contradictory_prose` risk against Horizon Packaging, citing both sentences. **Those two
  documents were written by me to make the feature fire.** They are evidence that the path
  works end to end; they are not evidence that real documents produce prose contradictions,
  and nothing in this repository should be read as claiming the second.
* The two files are marked as such in `sample_data/corpus/README.md`, which names them, says
  why they exist and states the limit of what they prove. The register reports their
  contradiction like any other, because the register cannot know why a document was written;
  the honesty lives in the corpus README and in this page.

* The register pairs prose claims across documents on the same (subject, prose attribute),
  at most six pairs per group, and judges each pair. A contradicted pair becomes a
  `contradictory_prose` risk, severity 4 and likelihood 2, citing both sentences.
* An abstention is counted and reported in the register's skipped list, never silently
  treated as agreement: "3 prose pair(s) judged, 1 contradicted, 2 abstained: an
  abstention is not a clean pair". When no two documents take a position on the same prose
  attribute, the register says prose contradictions are not detected by this build rather
  than leaving the reader to assume they were checked.
* The prose vocabulary is closed and stated: finding status, payment status, delivery
  status, reporting status, root-cause status. A position phrased outside those words
  produces no claim, which is the same safe direction the value patterns fail in.

Still open, and named:

* No end-to-end measurement exists of contradictions found in the corpus's own prose. This
  set measures the judge, not the pipeline.
* The prose vocabulary is narrow by construction. A contradiction phrased as an opinion, a
  hedge or a comparison produces nothing.

## Reproducing

```
python -m venv .venv-nli
.venv-nli/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv-nli/bin/pip install sentence-transformers
.venv-nli/bin/python evaluation/nli/measure.py
```

The application does not depend on torch. `requirements.txt` is unchanged; the model is an
extra, and the shipped default is the lexical judge.
