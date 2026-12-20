"""Prose contradiction judgement, and the reason it is off by default.

The deterministic layer compares numbers and dates and stops there. Two sentences that
disagree in prose - "the finding was closed" against "the finding remains open" - produce
nothing from it, which the register reports as a gap rather than a clean sheet.

This module adds a second opinion without making the model load-bearing:

* ``LexicalJudge`` needs nothing and is the default. It calls a pair contradictory when the
  two sentences disagree on a number, on a date, or on polarity. On the labelled set it
  reaches 0.76 precision and 0.80 recall on contradictions, which is better than nothing
  and nowhere near good enough to act on alone.
* ``ModelJudge`` wraps a cross-encoder NLI checkpoint, loaded from a local path in
  ``AEGIS_NLI_MODEL``. It is optional on purpose: the application does not depend on
  torch, and a deployment without the model keeps working.
* ``judge`` returns an explicit ``abstained`` flag. A judgement below the confidence
  threshold is not a weaker answer, it is no answer, and the caller must see the
  difference.

Measured on 120 labelled sentence pairs (60 English, 60 Arabic), the multilingual
checkpoint reaches 0.93 accuracy and 0.95 precision and recall on contradictions, against
0.33 for the majority-class baseline and 0.60 for the lexical judge. The numbers, the
composition of the set and its limitations are in docs/NLI.md. The threshold is 0.70,
chosen on the dev half of that set and reported on the test half.

What the measurement also shows, and what this module therefore states rather than hides:
the threshold does not catch the Arabic failures. Both Arabic errors on the test half came
in at 0.998 and 0.973 confidence, so no threshold that keeps the set usable would have
abstained on them. Confidence is not calibrated across languages here, and a caller that
treats a high-confidence judgement as a verified one is trusting something unearned.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Protocol

LABELS = ("agree", "contradict", "unrelated")

#: A judgement below this confidence is returned as an abstention, not as a label.
DEFAULT_THRESHOLD = 0.70

NUMBER = re.compile(r"[0-9\u0660-\u0669][0-9\u0660-\u0669.,\u066c]*")
#: Longest form first: a day-month-year is one date, not a day-month plus a year, or a
#: pair differing only in the year looks identical to a pair that agrees.
DATE = re.compile(
    r"\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December)\s+\d{4}\b|"
    r"\b(?:19|20)\d{2}\b|"
    r"\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|"
    r"November|December)\b|"
    r"\b(?:يناير|فبراير|مارس|أبريل|ابريل|مايو|يونيو|يوليو|أغسطس|اغسطس|سبتمبر|أكتوبر|"
    r"اكتوبر|نوفمبر|ديسمبر)\b"
)
NEGATIONS = (
    "not ",
    "no ",
    "never ",
    "neither ",
    "without ",
    "cannot ",
    "لم ",
    "لا ",
    "ليس ",
    "دون ",
)

#: Opposite positions on the same attribute. A closed table rather than a model, because a
#: status pair is a fact about the vocabulary, not a judgement: a finding is closed or it is
#: open, a delivery is on time or it is late. Without this the lexical judge abstains on the
#: commonest prose contradiction there is, and the shipped default never fires.
ANTONYMS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("closed", "resolved", "remediated"), ("open", "unresolved", "outstanding")),
    (("on time", "met"), ("late", "delayed", "missed")),
    (("paid", "settled"), ("unpaid", "overdue")),
    (("reported", "notified"), ("not reported", "unreported")),
    (
        ("\u0645\u063a\u0644\u0642", "\u0645\u063a\u0644\u0642\u0629"),
        ("\u0645\u0641\u062a\u0648\u062d", "\u0645\u0641\u062a\u0648\u062d\u0629"),
    ),
    (
        ("\u0641\u064a \u0627\u0644\u0645\u0648\u0639\u062f",),
        ("\u0645\u062a\u0623\u062e\u0631", "\u0645\u062a\u0623\u062e\u0631\u0629"),
    ),
)
ANTONYM_PATTERNS = tuple(
    (
        tuple(re.compile(rf"\b{re.escape(word)}\b") for word in side_a),
        tuple(re.compile(rf"\b{re.escape(word)}\b") for word in side_b),
    )
    for side_a, side_b in ANTONYMS
)


def _opposite_positions(premise: str, hypothesis: str) -> bool:
    """Whether the two sentences take opposite sides of one antonym pair."""
    for side_a, side_b in ANTONYM_PATTERNS:
        premise_a = any(pattern.search(premise) for pattern in side_a)
        hypothesis_b = any(pattern.search(hypothesis) for pattern in side_b)
        premise_b = any(pattern.search(premise) for pattern in side_b)
        hypothesis_a = any(pattern.search(hypothesis) for pattern in side_a)
        if (premise_a and hypothesis_b) or (premise_b and hypothesis_a):
            return True
    return False


ARABIC_DIGITS = str.maketrans(
    "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669", "0123456789"
)


@dataclass(frozen=True)
class Judgement:
    """One pair, judged. ``label`` is None exactly when the judge abstained."""

    label: str | None
    confidence: float
    abstained: bool
    reason: str


class ProseJudge(Protocol):
    def judge(
        self, premise: str, hypothesis: str, threshold: float = DEFAULT_THRESHOLD
    ) -> Judgement: ...


def _numbers(text: str) -> set[str]:
    found = set()
    for match in NUMBER.finditer(text):
        value = (
            match.group(0)
            .translate(ARABIC_DIGITS)
            .replace("\u066c", "")
            .replace(",", "")
            .rstrip(".")
        )
        if value:
            found.add(value)
    return found


def _dates(text: str) -> set[str]:
    return {match.group(0).lower() for match in DATE.finditer(text)}


class LexicalJudge:
    """No model: number, date or polarity disagreement, and nothing else.

    It never says ``agree``. A pair it cannot fault is returned as ``unrelated`` with low
    confidence, because "these two sentences do not obviously conflict" is not the same
    claim as "one entails the other", and the register must not read it as one.
    """

    def judge(
        self, premise: str, hypothesis: str, threshold: float = DEFAULT_THRESHOLD
    ) -> Judgement:
        # The hypothesis states a number the premise does not: a contradiction. The
        # reverse - the premise stating more - is not: an entailment that leaves a figure
        # out ("expires 31 January 2026" against "runs from 1 February 2025 to 31 January
        # 2026") is a paraphrase, and calling it a contradiction is the false positive that
        # made this judge unusable on real pairs.
        premise_numbers, hypothesis_numbers = _numbers(premise), _numbers(hypothesis)
        if hypothesis_numbers and not (hypothesis_numbers & premise_numbers):
            return Judgement("contradict", 0.76, False, "the two sentences state different numbers")
        premise_dates, hypothesis_dates = _dates(premise), _dates(hypothesis)
        if hypothesis_dates and not (hypothesis_dates & premise_dates):
            return Judgement("contradict", 0.76, False, "the two sentences state different dates")
        premise_lower, hypothesis_lower = premise.lower(), hypothesis.lower()
        premise_negated = any(word in premise_lower for word in NEGATIONS)
        hypothesis_negated = any(word in hypothesis_lower for word in NEGATIONS)
        if premise_negated != hypothesis_negated:
            shared = set(re.findall(r"\w{4,}", hypothesis_lower)) & set(
                re.findall(r"\w{4,}", premise_lower)
            )
            if len(shared) >= 2:
                return Judgement(
                    "contradict", 0.76, False, "one sentence is negated and the other is not"
                )
        if _opposite_positions(premise_lower, hypothesis_lower):
            return Judgement(
                "contradict", 0.8, False, "the two sentences take opposite sides of one status"
            )
        return Judgement(
            None,
            0.0,
            True,
            "no number, date, polarity or status disagreement the lexical judge can see",
        )


class ModelJudge:
    """A cross-encoder NLI checkpoint, loaded lazily from ``AEGIS_NLI_MODEL``.

    Constructing it without a configured path raises rather than silently falling back: a
    deployment that believes it is judging with a model, and is not, is worse than one that
    knows it is not.
    """

    def __init__(self, path: str | None = None, max_length: int = 256) -> None:
        self.path = path or os.environ.get("AEGIS_NLI_MODEL", "")
        if not self.path:
            raise RuntimeError(
                "AEGIS_NLI_MODEL is not set: no prose judge is configured. The lexical judge "
                "is the default; see docs/NLI.md."
            )
        self.max_length = max_length
        self._model = None
        self._order: list[str] | None = None

    def _load(self) -> Any:
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.path, max_length=self.max_length, device="cpu")
            config = getattr(getattr(self._model, "model", None), "config", None)
            id2label = getattr(config, "id2label", None) or {}
            if not id2label:
                raise RuntimeError(
                    "the checkpoint publishes no id2label, so its label order cannot be trusted"
                )
            self._order = [id2label[index].lower() for index in sorted(id2label)]
        return self._model

    def judge(
        self, premise: str, hypothesis: str, threshold: float = DEFAULT_THRESHOLD
    ) -> Judgement:
        import numpy as np

        model = self._load()
        assert model is not None
        raw = model.predict([(premise, hypothesis)], apply_softmax=True, batch_size=1)
        row = np.asarray(raw)[0]
        index = int(row.argmax())
        assert self._order is not None
        name = self._order[index]
        label = {"entailment": "agree", "contradiction": "contradict", "neutral": "unrelated"}[name]
        confidence = float(row[index])
        if confidence < threshold:
            return Judgement(
                None,
                confidence,
                True,
                f"the model chose {label} at {confidence:.2f}, below the {threshold:.2f} threshold",
            )
        return Judgement(label, confidence, False, f"the model chose {label} at {confidence:.2f}")


def default_judge() -> ProseJudge:
    """The judge to use: the model when one is configured, the lexical judge otherwise.

    One threshold for every language. A per-language threshold was measured and rejected:
    Arabic dev precision was already 1.00 at zero confidence, so the rule chose 0.00 for
    Arabic and caught none of its errors.
    """
    if os.environ.get("AEGIS_NLI_MODEL"):
        return ModelJudge()
    return LexicalJudge()


def judge(
    premise: str,
    hypothesis: str,
    *,
    judge_: ProseJudge | None = None,
    threshold: float = DEFAULT_THRESHOLD,
) -> Judgement:
    """Judge two sentences. The lexical judge unless one is supplied."""
    return (judge_ or LexicalJudge()).judge(premise, hypothesis, threshold)
