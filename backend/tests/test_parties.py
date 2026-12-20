"""Who a document is about, and the phrase that says so.

The defect these tests exist for: a supplier letter's penalty was filed against the
customer, because the first organisation named in the header is the recipient. Every
sentence the risk quoted was correct and the conclusion was wrong.
"""

from __future__ import annotations

import pathlib

import pytest

from app.services.risk.parties import read_direction

pytestmark = pytest.mark.unit

CORPUS = pathlib.Path(__file__).resolve().parents[2] / "sample_data" / "corpus"


def test_an_arabic_letter_names_its_sender_not_its_recipient() -> None:
    text = (CORPUS / "supplier-letter-alnoor-ar.txt").read_text(encoding="utf-8")
    direction = read_direction(text)
    assert direction.sender is not None
    assert "النور" in direction.sender.name
    assert "خطاب مورد" in direction.sender.phrase


def test_an_english_letter_reads_from_and_to() -> None:
    direction = read_direction(
        "Northwind Industrial Group\n"
        "Letter from Horizon Packaging\n"
        "To: Northwind Industrial Group\n"
    )
    assert direction.sender is not None and direction.sender.name == "Horizon Packaging"
    assert direction.recipient is not None
    assert direction.recipient.name == "Northwind Industrial Group"
    assert "Letter from" in direction.sender.phrase


def test_a_recipient_only_letter_falls_back_to_its_signature() -> None:
    direction = read_direction(
        "To: Northwind Industrial Group\n\nWe write about the delivery.\n\n"
        "Operations Department - Al-Noor Logistics\n"
    )
    assert direction.sender is not None
    assert "Al-Noor Logistics" in direction.sender.name
    assert direction.sender.phrase.startswith("signature")


def test_a_contract_establishes_no_direction() -> None:
    """No letter markers, so no party is assumed: the reference is the subject instead."""
    direction = read_direction(
        "Contract NW-C-2025-014 between Northwind Industrial Group and Al-Noor Logistics."
    )
    assert direction.sender is None
    assert not direction.established
