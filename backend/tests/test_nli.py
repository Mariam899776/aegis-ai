"""The prose judge: what it claims, what it refuses to claim, and what it is not.

The point of these tests is the boundary rather than the model. The model's accuracy is
measured in evaluation/nli and reported in docs/NLI.md; what has to hold in the application
is that a judgement below the threshold is an abstention, that the default judge needs no
model, and that a configured-but-missing model fails loudly instead of quietly degrading.
"""

from __future__ import annotations

import pytest

from app.services.risk.nli import (
    DEFAULT_THRESHOLD,
    Judgement,
    LexicalJudge,
    ModelJudge,
    judge,
)

pytestmark = pytest.mark.unit


def test_a_number_disagreement_is_a_contradiction() -> None:
    verdict = LexicalJudge().judge(
        "The penalty for late delivery is EGP 250,000.",
        "The penalty for late delivery is EGP 150,000.",
    )
    assert verdict.label == "contradict"
    assert not verdict.abstained
    assert "different numbers" in verdict.reason


def test_a_date_disagreement_is_a_contradiction() -> None:
    verdict = LexicalJudge().judge(
        "The contract expires on 31 January 2026.", "The contract expires on 31 January 2027."
    )
    assert verdict.label == "contradict"


def test_polarity_on_a_shared_subject_is_a_contradiction() -> None:
    verdict = LexicalJudge().judge(
        "The finding was closed on 4 November 2025.", "The finding was not closed."
    )
    assert verdict.label == "contradict"


def test_a_pair_the_lexical_judge_cannot_fault_is_an_abstention_not_an_agreement() -> None:
    """It must never say "agree": it has no way to establish entailment."""
    verdict = LexicalJudge().judge(
        "The contract runs from 1 February 2025 to 31 January 2026.",
        "The contract expires on 31 January 2026.",
    )
    assert verdict.label is None
    assert verdict.abstained
    assert "lexical judge" in verdict.reason


def test_a_low_confidence_model_judgement_abstains_rather_than_guessing() -> None:
    class Unsure:
        def judge(self, premise: str, hypothesis: str, threshold: float = DEFAULT_THRESHOLD):
            return Judgement(None, 0.41, True, "below threshold")

    verdict = judge("a", "b", judge_=Unsure())
    assert verdict.label is None
    assert verdict.abstained


def test_the_default_judge_needs_no_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AEGIS_NLI_MODEL", raising=False)
    verdict = judge("The total value is EGP 4,850,000.", "The total value is EGP 1,275,000.")
    assert verdict.label == "contradict"


def test_a_model_judge_without_a_configured_path_refuses_to_load(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AEGIS_NLI_MODEL", raising=False)
    with pytest.raises(RuntimeError, match="AEGIS_NLI_MODEL is not set"):
        ModelJudge()
