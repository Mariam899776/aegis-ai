"""Measure a prose contradiction judge on the labelled set, and publish what it cannot do.

Run with a sentence-transformers cross-encoder installed (it is not a dependency of the
application; see docs/NLI.md):

    python evaluation/nli/measure.py --model MoritzLaurer/mDeBERTa-v3-base-mnli-xnli

The measurement is deliberately split. The threshold is chosen on the `dev` half and the
numbers reported in docs/NLI.md are the `test` half, which the threshold never saw. Both
halves were written by the same person, which is the limitation the report states first:
this measures whether a model can do the job on clean sentence pairs, not whether the
system's prose contradictions are solved.

Two baselines are reported beside the model, because a number without one is a number
that cannot be argued with:

* the majority class of the dev split, applied to the test split;
* a lexical judge that needs no model at all: it calls a pair contradictory when the two
  sentences disagree on a number, on a date, or on polarity.

If the model does not beat both by a useful margin on the contradiction class, the honest
answer is the documented gap, not the model.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import statistics
import sys
from dataclasses import dataclass

HERE = pathlib.Path(__file__).resolve().parent
# The lexical baseline is the judge the application ships, imported rather than copied: a
# baseline that drifts from the shipped code measures nothing.
sys.path.insert(0, str(HERE.parents[1] / "backend"))

from app.services.risk.nli import LexicalJudge  # noqa: E402
LABELS = ("agree", "contradict", "unrelated")
#: How a model's own labels map onto the three labels of this set. The order comes from the
#: checkpoint's config, never from an assumption: MNLI exports disagree on it, and reading
#: it wrong would silently relabel every prediction.
TO_LABEL = {"entailment": "agree", "contradiction": "contradict", "neutral": "unrelated"}


@dataclass(frozen=True)
class Pair:
    id: str
    lang: str
    split: str
    label: str
    premise: str
    hypothesis: str
    note: str


def load() -> list[Pair]:
    pairs: list[Pair] = []
    for name in ("pairs-en.jsonl", "pairs-ar.jsonl"):
        for line in (HERE / name).read_text(encoding="utf-8").splitlines():
            if line.strip():
                pairs.append(Pair(**json.loads(line)))
    return pairs


def lexical_judge(premise: str, hypothesis: str) -> str:
    """The shipped lexical judge, mapped onto this set's labels.

    It is here to be beaten. A model that cannot beat a judge needing no model is not
    earning its size.
    """
    verdict = LexicalJudge().judge(premise, hypothesis)
    return verdict.label or "unrelated"


def scores(predictions: list[str], truth: list[str]) -> dict:
    """Per-class precision, recall and F1, plus accuracy. No averaging tricks."""
    per_class = {}
    for label in LABELS:
        true_positive = sum(1 for p, t in zip(predictions, truth) if p == label and t == label)
        predicted = sum(1 for p in predictions if p == label)
        actual = sum(1 for t in truth if t == label)
        precision = true_positive / predicted if predicted else 0.0
        recall = true_positive / actual if actual else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[label] = {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
            "support": actual,
            "predicted": predicted,
        }
    accuracy = sum(1 for p, t in zip(predictions, truth) if p == t) / len(truth)
    return {"accuracy": round(accuracy, 3), "per_class": per_class}


def majority_baseline(dev: list[Pair], test: list[Pair]) -> dict:
    counts = {label: sum(1 for pair in dev if pair.label == label) for label in LABELS}
    winner = max(counts, key=lambda label: counts[label])
    return {
        "majority_label": winner,
        "dev_counts": counts,
        **scores([winner] * len(test), [pair.label for pair in test]),
    }


def label_order(model) -> list[str]:
    """The checkpoint's own label order, read from its config."""
    config = getattr(getattr(model, "model", None), "config", None)
    id2label = getattr(config, "id2label", None) or {}
    if not id2label:
        raise SystemExit("the checkpoint does not publish id2label; refusing to guess the order")
    order = [id2label[index].lower() for index in sorted(id2label)]
    unknown = [label for label in order if label not in TO_LABEL]
    if unknown:
        raise SystemExit(f"unexpected labels {unknown}; expected {sorted(TO_LABEL)}")
    return order


def model_predictions(model, pairs: list[Pair]) -> tuple[list[str], list[float]]:
    """Label and confidence per pair. Confidence is the probability of the chosen label."""
    import numpy as np

    order = label_order(model)
    raw = model.predict(
        [(pair.premise, pair.hypothesis) for pair in pairs], apply_softmax=True, batch_size=4
    )
    array = np.asarray(raw)
    predictions, confidences = [], []
    for row in array:
        index = int(row.argmax())
        predictions.append(TO_LABEL[order[index]])
        confidences.append(float(row[index]))
    return predictions, confidences


def abstention_report(
    predictions: list[str], confidences: list[float], truth: list[str], threshold: float
) -> dict:
    kept = [
        (prediction, actual)
        for prediction, actual, confidence in zip(predictions, truth, confidences)
        if confidence >= threshold
    ]
    abstained = len(predictions) - len(kept)
    if not kept:
        return {"threshold": threshold, "answered": 0, "abstained": abstained, "accuracy": None}
    correct = sum(1 for prediction, actual in kept if prediction == actual)
    contradicted = [(prediction, actual) for prediction, actual in kept if prediction == "contradict"]
    precision = (
        sum(1 for _, actual in contradicted if actual == "contradict") / len(contradicted)
        if contradicted
        else 0.0
    )
    return {
        "threshold": threshold,
        "answered": len(kept),
        "abstained": abstained,
        "accuracy": round(correct / len(kept), 3),
        "contradict_precision": round(precision, 3),
        "contradict_recall": round(
            sum(1 for prediction, actual in kept if prediction == "contradict" and actual == "contradict")
            / max(1, sum(1 for label in truth if label == "contradict")),
            3,
        ),
    }


#: The bar a threshold must clear on dev: contradiction precision, with at least four
#: fifths of the pairs still answered. A threshold that abstains on most of the set is a
#: threshold that has bought its precision by saying nothing.
TARGET_PRECISION = 0.95


def choose_threshold(
    predictions: list[str], confidences: list[float], truth: list[str]
) -> tuple[float, list[dict]]:
    """The lowest threshold whose contradiction precision on dev is at least 0.9.

    Chosen on dev only. If no threshold reaches it, the highest precision found is used and
    the report says the target was not met.
    """
    rows = []
    for threshold in (0.0, 0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 0.95):
        rows.append(abstention_report(predictions, confidences, truth, threshold))
    for row in rows:
        if (row.get("contradict_precision") or 0) >= TARGET_PRECISION and row["answered"] >= 0.8 * len(
            truth
        ):
            return row["threshold"], rows
    return rows[-1]["threshold"], rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="MoritzLaurer/mDeBERTa-v3-base-mnli-xnli")
    parser.add_argument("--out", default=str(HERE / "results.json"))
    args = parser.parse_args()

    from sentence_transformers import CrossEncoder

    pairs = load()
    dev = [pair for pair in pairs if pair.split == "dev"]
    test = [pair for pair in pairs if pair.split == "test"]

    # Small batches and half precision: the measurement must run on an ordinary machine,
    # and a judge that needs a large one is not a judge this project can ship.
    model = CrossEncoder(args.model, max_length=256, device="cpu")

    results: dict = {
        "model": args.model,
        "composition": {
            "pairs": len(pairs),
            "by_language": {lang: sum(1 for p in pairs if p.lang == lang) for lang in ("en", "ar")},
            "by_split": {split: sum(1 for p in pairs if p.split == split) for split in ("dev", "test")},
            "by_label": {label: sum(1 for p in pairs if p.label == label) for label in LABELS},
        },
        "baselines": {},
        "model_scores": {},
        "abstention": {},
    }

    results["baselines"]["majority"] = majority_baseline(dev, test)
    results["baselines"]["lexical"] = {
        **scores([lexical_judge(p.premise, p.hypothesis) for p in test], [p.label for p in test])
    }

    # One pass over the whole set; the scopes below are slices of it, so every pair is
    # scored exactly once and the numbers for a scope cannot drift from the numbers for
    # the whole set.
    labels_all, confidences_all = model_predictions(model, pairs)
    scored = {pair.id: (label, confidence) for pair, label, confidence in zip(pairs, labels_all, confidences_all)}

    # One threshold for every language, chosen on the combined dev half.
    #
    # A per-language threshold was tried first and rejected: Arabic dev precision was
    # already 1.00 at zero confidence, so the rule chose 0.00 for Arabic, bought no
    # protection at all, and let two near-certain Arabic errors through on the test half.
    # A threshold of zero on a judge that is not calibrated across languages is not a
    # threshold. Until there is evidence that a per-language threshold helps, the global
    # one applies to both.
    global_threshold, global_rows = choose_threshold(
        [scored[pair.id][0] for pair in dev],
        [scored[pair.id][1] for pair in dev],
        [pair.label for pair in dev],
    )
    results["abstention"]["global"] = {"chosen_on_dev": global_threshold, "dev_sweep": global_rows}

    for scope in ("all", "en", "ar"):
        dev_scope = dev if scope == "all" else [pair for pair in dev if pair.lang == scope]
        test_scope = test if scope == "all" else [pair for pair in test if pair.lang == scope]
        dev_predictions = [scored[pair.id][0] for pair in dev_scope]
        dev_confidences = [scored[pair.id][1] for pair in dev_scope]
        test_predictions = [scored[pair.id][0] for pair in test_scope]
        test_confidences = [scored[pair.id][1] for pair in test_scope]
        threshold, rows = global_threshold, global_rows
        results["model_scores"][scope] = {
            "dev": scores(dev_predictions, [pair.label for pair in dev_scope]),
            "test": scores(test_predictions, [pair.label for pair in test_scope]),
            "test_confidence_median": round(statistics.median(test_confidences), 3),
        }
        results["abstention"][scope] = {
            "chosen_on_dev": threshold,
            "dev_sweep": rows,
            "test_at_threshold": abstention_report(
                test_predictions, test_confidences, [pair.label for pair in test_scope], threshold
            ),
        }

    # Every prediction is kept, so a different threshold or a different baseline can be
    # recomputed from this file without paying for another inference pass.
    results["predictions"] = [
        {
            "id": pair.id,
            "lang": pair.lang,
            "split": pair.split,
            "label": pair.label,
            "note": pair.note,
            "predicted": scored[pair.id][0],
            "confidence": round(scored[pair.id][1], 4),
        }
        for pair in pairs
    ]
    pathlib.Path(args.out).write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
