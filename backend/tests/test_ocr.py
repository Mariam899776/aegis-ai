"""OCR post-processing: repairs whitespace artefacts and nothing else."""

from __future__ import annotations

import pytest

from app.services.ingestion.parsers.ocr import repair_text, resolve_languages

pytestmark = pytest.mark.unit


def test_a_digit_glued_to_a_word_is_separated() -> None:
    assert repair_text("in bay 4during unloading") == "in bay 4 during unloading"


def test_a_missing_space_after_a_full_stop_is_added() -> None:
    assert repair_text("unloading.No injuries") == "unloading. No injuries"


def test_runs_of_spaces_and_blank_lines_are_collapsed() -> None:
    assert repair_text("a   b\n\n\n\nc") == "a b\n\nc"


def test_identifiers_are_left_alone() -> None:
    """Codes and decimals must survive untouched: they are often the evidence."""
    for value in ("INC-2025-040", "NW-C-2025-014", "3.5 mm/s", "EGP 4,850,000", "CV-304"):
        assert repair_text(value) == value


def test_letters_are_never_changed() -> None:
    """The repair pass must not invent or drop characters.

    "Noinjuries" is left as it is: fixing it would require a dictionary guess, and
    the stored text is what a citation quotes.
    """
    assert repair_text("Noinjuries were reported") == "Noinjuries were reported"


def test_an_uninstalled_language_pack_falls_back_to_english() -> None:
    resolved = resolve_languages("eng+zz")
    assert "eng" in resolved
    assert "zz" not in resolved
