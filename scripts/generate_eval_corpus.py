#!/usr/bin/env python
"""Generate the wider evaluation corpus and the question set that goes with it.

The first corpus was 15 documents, and every retrieval mode scored recall@5 of
1.000 on it, which made the comparison uninformative. This script builds a corpus
large enough for top-5 to be a real constraint, and it builds the questions from
the same records as the documents, so every expected answer is guaranteed to be in
the text it points at. It verifies that before writing the question file.

    python scripts/generate_eval_corpus.py
"""

from __future__ import annotations

import json
import pathlib
import random

import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "sample_data" / "corpus-eval"
QUESTIONS = ROOT / "sample_data" / "eval" / "questions-eval.json"

COMPANY = "Northwind Industrial Group"

SUPPLIERS = [
    ("Al-Noor Logistics", "transport"),
    ("Horizon Packaging", "packaging"),
    ("Delta Steel Works", "steel"),
    ("Cairo Freight Systems", "transport"),
    ("Nile Chemicals", "chemicals"),
    ("Levant Components", "components"),
    ("Red Sea Shipping", "transport"),
    ("Sahara Plastics", "plastics"),
]

SITES = ["Tenth of Ramadan plant", "Cairo distribution centre", "Alexandria warehouse", "Ismailia line 2"]

EQUIPMENT = ["CV-304", "CV-512", "FL-12", "FL-27", "PK-118", "CR-09"]


def _write_pdf(path: pathlib.Path, title: str, sections: list[tuple[str, str]]) -> None:
    document = pymupdf.open()
    page = document.new_page()
    y = 60
    page.insert_text((60, y), COMPANY, fontsize=12)
    y += 26
    page.insert_text((60, y), title, fontsize=15)
    y += 30
    for heading, body in sections:
        if y > 720:
            page = document.new_page()
            y = 60
        page.insert_text((60, y), heading, fontsize=11)
        y += 18
        for line in _wrap(body, 92):
            if y > 780:
                page = document.new_page()
                y = 60
            page.insert_text((60, y), line, fontsize=10)
            y += 14
        y += 10
    path.write_bytes(document.tobytes())
    document.close()


def _wrap(text: str, width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        if len(current) + len(word) + 1 > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return lines


def build() -> tuple[dict[str, str], list[dict]]:
    """Return {filename: text} for verification, and the question list."""
    random.seed(20261220)
    OUT.mkdir(parents=True, exist_ok=True)
    texts: dict[str, str] = {}
    questions: list[dict] = []

    for index, (supplier, category) in enumerate(SUPPLIERS, start=1):
        reference = f"NW-C-2025-{index:03d}"
        value = 1_200_000 + index * 430_000
        penalty = 2 + (index % 3)
        notice = 30 + 10 * (index % 4)
        site = SITES[index % len(SITES)]
        title = f"Contract {reference} - {supplier}"
        sections = [
            ("1. Parties", f"This agreement is made between {COMPANY} (the Client) and {supplier} "
                           f"(the Supplier) for {category} services at the {site}."),
            ("2. Term and value", f"The contract runs for twelve months and its total value is EGP "
                                  f"{value:,}, invoiced monthly in arrears. Either party may terminate "
                                  f"with {notice} days written notice."),
            ("3. Delivery obligations", f"The Supplier shall deliver to the {site} within the agreed "
                                        f"windows and shall report any delay the same day."),
            ("4.2 Delivery penalties", f"A late delivery is any consignment arriving more than two hours "
                                       f"after its window. The penalty for late delivery is {penalty}% of "
                                       f"the monthly contract value for each full week of delay."),
            ("5. Liability", f"The Supplier's total liability under {reference} is limited to three "
                             f"months of invoices."),
        ]
        filename = f"contract-{supplier.split()[0].lower()}-2025.pdf"
        _write_pdf(OUT / filename, title, sections)
        texts[filename] = " ".join(f"{heading} {body}" for heading, body in sections)
        questions += [
            {
                "id": f"c{index}a",
                "question": f"What is the penalty rate for late delivery in the {supplier} contract?",
                "document": filename,
                "answer_contains": f"The penalty for late delivery is {penalty}% of the monthly contract value",
                "class": "exact_phrase",
            },
            {
                "id": f"c{index}b",
                "question": f"What is the total value of contract {reference}?",
                "document": filename,
                "answer_contains": f"EGP {value:,}",
                "class": "identifier",
            },
            {
                "id": f"c{index}c",
                "question": f"How much notice does {supplier} have to give to terminate?",
                "document": filename,
                "answer_contains": f"{notice} days written notice",
                "class": "number",
            },
        ]

    for index, (supplier, category) in enumerate(SUPPLIERS, start=1):
        reference = f"NW-C-2024-{index:03d}"
        value = 980_000 + index * 315_000
        penalty = 3 + (index % 2)
        notice = 45 + 5 * (index % 3)
        site = SITES[(index + 1) % len(SITES)]
        sections = [
            ("1. Parties", f"This agreement is made between {COMPANY} (the Client) and {supplier} "
                           f"(the Supplier) for {category} services at the {site}, renewing the prior year."),
            ("2. Term and value", f"The contract runs for twelve months and its total value is EGP "
                                  f"{value:,}. Either party may terminate with {notice} days written notice."),
            ("4.2 Delivery penalties", f"The penalty for late delivery is {penalty}% of the monthly "
                                       f"contract value for each full week of delay, and it is calculated "
                                       f"on the invoiced value for that month."),
        ]
        filename = f"contract-{supplier.split()[0].lower()}-2024.pdf"
        _write_pdf(OUT / filename, f"Contract {reference} - {supplier}", sections)
        texts[filename] = " ".join(f"{heading} {body}" for heading, body in sections)
        questions += [
            {
                "id": f"y{index}a",
                "question": f"What penalty rate does the 2024 {supplier} contract set for late delivery?",
                "document": filename,
                "answer_contains": f"The penalty for late delivery is {penalty}% of the monthly contract value",
                "class": "exact_phrase",
            },
            {
                "id": f"y{index}b",
                "question": f"What is the value of contract {reference}?",
                "document": filename,
                "answer_contains": f"EGP {value:,}",
                "class": "identifier",
            },
        ]

    for index in range(11, 20):
        reference = f"INC-2025-{100 + index}"
        equipment = EQUIPMENT[index % len(EQUIPMENT)]
        supplier = SUPPLIERS[index % len(SUPPLIERS)][0]
        site = SITES[index % len(SITES)]
        severity = ["Low", "Medium", "High"][index % 3]
        day = 1 + (index % 27)
        description = (
            f"On {day} November 2025 {equipment} was involved in an event at the {site}. "
            f"The area was isolated and re-inspected before restart. {supplier} attended as the "
            f"supplier responsible for the area."
        )
        sections = [
            ("Incident details", f"Reference {reference}. Date {day} November 2025. Severity {severity}. "
                                 f"Equipment {equipment}."),
            ("Description", description),
            ("Actions", f"The corrective action plan for {reference} was closed after {15 + index} days."),
        ]
        filename = f"incident-{reference.lower()}.pdf"
        _write_pdf(OUT / filename, f"Incident report {reference}", sections)
        texts[filename] = " ".join(f"{heading} {body}" for heading, body in sections)
        questions += [
            {
                "id": f"j{index}a",
                "question": f"What equipment was involved in {reference}?",
                "document": filename,
                "answer_contains": f"Equipment {equipment}",
                "class": "identifier",
            },
            {
                "id": f"j{index}b",
                "question": f"How long did it take to close the corrective action for {reference}?",
                "document": filename,
                "answer_contains": f"closed after {15 + index} days",
                "class": "number",
            },
        ]

    for index in range(1, 11):
        reference = f"INC-2025-{100 + index}"
        equipment = EQUIPMENT[index % len(EQUIPMENT)]
        supplier = SUPPLIERS[index % len(SUPPLIERS)][0]
        site = SITES[index % len(SITES)]
        severity = ["Low", "Medium", "High"][index % 3]
        day = 3 + index
        description = (
            f"On {day} October 2025 {equipment} was involved in an event at the {site}. The area was "
            f"made safe and the equipment was inspected before return to service. {supplier} was the "
            f"supplier on site at the time."
        )
        sections = [
            ("Incident details", f"Reference {reference}. Date {day} October 2025. Severity {severity}. "
                                 f"Equipment {equipment}."),
            ("Description", description),
            ("Actions", f"A corrective action plan was opened and assigned to the {site} engineering "
                        f"team, to be completed within {20 + index} days."),
        ]
        filename = f"incident-{reference.lower()}.pdf"
        _write_pdf(OUT / filename, f"Incident report {reference}", sections)
        texts[filename] = " ".join(f"{heading} {body}" for heading, body in sections)
        questions += [
            {
                "id": f"i{index}a",
                "question": f"Which equipment was involved in {reference}?",
                "document": filename,
                "answer_contains": f"Equipment {equipment}",
                "class": "identifier",
            },
            {
                "id": f"i{index}b",
                "question": f"What severity was recorded for incident {reference}?",
                "document": filename,
                "answer_contains": f"Severity {severity}",
                "class": "exact_phrase",
            },
            {
                "id": f"i{index}c",
                "question": f"How many days were allowed to complete the corrective action for {reference}?",
                "document": filename,
                "answer_contains": f"within {20 + index} days",
                "class": "number",
            },
        ]

    for index, (supplier, category) in enumerate(SUPPLIERS[:6], start=1):
        spend = 400_000 + index * 210_000
        on_time = 88 + index
        filename = f"supplier-report-{supplier.split()[0].lower()}-q4-2025.txt"
        body = (
            f"{COMPANY}\nSupplier performance report - {supplier}\nQuarter 4 2025\n\n"
            f"Category: {category}. Total spend for the quarter was EGP {spend:,}. "
            f"On-time delivery was {on_time}% of consignments, measured against the agreed windows. "
            f"Two quality notices were raised and both were closed within ten working days.\n\n"
            f"The supplier's account manager confirmed the {on_time}% figure in writing."
        )
        (OUT / filename).write_text(body, encoding="utf-8")
        texts[filename] = body
        questions += [
            {
                "id": f"s{index}a",
                "question": f"What was the total spend with {supplier} in Q4 2025?",
                "document": filename,
                "answer_contains": f"EGP {spend:,}",
                "class": "number",
            },
            {
                "id": f"s{index}b",
                "question": f"How reliable were {supplier} deliveries in the fourth quarter?",
                "document": filename,
                "answer_contains": f"On-time delivery was {on_time}%",
                "class": "paraphrase",
            },
        ]

    for index, (supplier, category) in enumerate(SUPPLIERS[:6], start=1):
        spend = 355_000 + index * 188_000
        on_time = 84 + index
        filename = f"supplier-report-{supplier.split()[0].lower()}-q3-2025.txt"
        body = (
            f"{COMPANY}\nSupplier performance report - {supplier}\nQuarter 3 2025\n\n"
            f"Category: {category}. Total spend for the quarter was EGP {spend:,}. "
            f"On-time delivery was {on_time}% of consignments. One quality notice was raised and "
            f"closed within eight working days.\n"
        )
        (OUT / filename).write_text(body, encoding="utf-8")
        texts[filename] = body
        questions += [
            {
                "id": f"q3{index}a",
                "question": f"What was the third-quarter spend with {supplier}?",
                "document": filename,
                "answer_contains": f"EGP {spend:,}",
                "class": "number",
            },
        ]

    # Questions with no answer in the corpus: abstention is a result too.
    for index, question in enumerate(
        [
            "What does the collective agreement say about overtime for night-shift welders?",
            "Which supplier holds the ISO 45001 certificate for the Alexandria site?",
            "What is the annual budget for the solar installation at the Tenth of Ramadan plant?",
            "How many apprenticeship places were funded in 2025?",
            "What was the outcome of the union ballot on shift patterns?",
        ],
        start=1,
    ):
        questions.append(
            {
                "id": f"u{index}",
                "question": question,
                "document": None,
                "answer_contains": None,
                "class": "unanswerable",
            }
        )

    return texts, questions


def main() -> int:
    texts, questions = build()

    # Every expected answer must exist in the document it points at, or the
    # measurement would be measuring the question file's mistakes.
    missing = []
    for item in questions:
        if item["answer_contains"] is None:
            continue
        haystack = " ".join(texts[item["document"]].split())
        needle = " ".join(item["answer_contains"].split())
        if needle not in haystack:
            missing.append(item["id"])
    if missing:
        print(f"answers not found in their documents: {missing}")
        return 1

    answerable = [item for item in questions if item["answer_contains"] is not None]
    QUESTIONS.parent.mkdir(parents=True, exist_ok=True)
    QUESTIONS.write_text(
        json.dumps(
            {
                "description": (
                    "Evaluation set for the wider corpus. Every answer_contains was verified against "
                    "the generated document before this file was written. class is identifier, "
                    "exact_phrase, number, paraphrase or unanswerable."
                ),
                "top_k": 5,
                "questions": questions,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"documents: {len(texts)}  questions: {len(questions)}  answerable: {len(answerable)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
