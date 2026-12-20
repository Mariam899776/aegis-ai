"""Arabic facts: what the second pass reads, and what it honestly cannot.

The measure that matters is in docs/ARABIC.md: how many facts are extracted from the Arabic
supplier letter against what a reader can point at in it. These tests pin the behaviour so
that number cannot drift silently.
"""

from __future__ import annotations

import pathlib

import pytest

from app.services.risk.facts_ar import extract_arabic_facts, has_arabic, normalise_digits

pytestmark = pytest.mark.unit

CORPUS = pathlib.Path(__file__).resolve().parents[2] / "sample_data" / "corpus"


def test_arabic_digits_are_normalised_to_western() -> None:
    assert normalise_digits("١٢ مايو ٢٠٢٥") == "12 مايو 2025"


def test_a_date_in_arabic_word_order_is_read() -> None:
    facts = extract_arabic_facts("ينتهي العقد في 12 مايو 2025", default_subject="خطاب")
    dates = [fact for fact in facts if fact.kind == "date"]
    assert [fact.value for fact in dates] == ["2025-05-12"]


def test_a_bare_date_with_no_attribute_is_not_a_fact() -> None:
    """A letterhead date is not an expiry date, and the extractor does not pretend it is."""
    assert extract_arabic_facts("التاريخ: 12 مايو 2025", default_subject="خطاب") == []


def test_a_penalty_percentage_is_read_with_its_sentence() -> None:
    facts = extract_arabic_facts(
        "لأن حساب الغرامة بنسبة 2% من قيمة العقد الشهرية لكل أسبوع تأخير",
        default_subject="خطاب",
    )
    penalties = [fact for fact in facts if fact.attribute == "penalty"]
    assert [fact.value for fact in penalties] == ["2 %"]
    assert penalties[0].quote.startswith("لأن حساب الغرامة")


def test_a_definite_article_does_not_hide_the_attribute() -> None:
    """غرامة and الغرامة are the same word with the article attached."""
    bare = extract_arabic_facts("غرامة التأخير 2%", default_subject="خطاب")
    definite = extract_arabic_facts("الغرامة التأخير 2%", default_subject="خطاب")
    assert [fact.attribute for fact in bare] == [fact.attribute for fact in definite]


def test_a_number_word_becomes_a_count() -> None:
    facts = extract_arabic_facts("تبلغ سعة كل شاحنة ثمانية عشر طناً.", default_subject="خطاب")
    counts = [fact for fact in facts if fact.kind == "count"]
    assert [fact.value for fact in counts] == ["18"]


def test_an_arabic_sentence_with_no_attribute_produces_nothing() -> None:
    assert extract_arabic_facts("وتفضلوا بقبول فائق الاحترام،", default_subject="خطاب") == []


def test_the_corpus_letter_yields_the_facts_it_actually_states() -> None:
    """Pinned so the published number in docs/ARABIC.md cannot drift unnoticed."""
    text = (CORPUS / "supplier-letter-alnoor-ar.txt").read_text(encoding="utf-8")
    facts = extract_arabic_facts(text)
    kinds = sorted((fact.kind, fact.value) for fact in facts)
    assert kinds == [
        ("count", "14"),
        ("count", "18"),
        ("count", "2"),
        ("date", "2025-05-12"),
        ("percent", "2 %"),
    ]


def test_english_text_is_not_treated_as_arabic() -> None:
    assert not has_arabic("The contract runs from 1 February 2025 to 31 January 2026.")
