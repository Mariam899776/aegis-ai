#!/usr/bin/env python
"""Extend the evaluation question set to the Milestone 11 size, without touching the corpus.

`generate_eval_corpus.py` builds the documents and a first set of questions from the same
records. This script adds the rest of the set: the categories that file never asked (dates,
cross-references, questions that need two documents), and more of the categories it did ask.

It does not regenerate a single document. The corpus is the input, not the output: every
expected answer is checked against the text of the file it points at, on disk, and a question
whose anchor is not found is a bug in this script rather than something to ship. The records
are recomputed with the same arithmetic the generator used, so the anchors line up with the
files that are already committed.

    python scripts/add_eval_questions.py            # write the merged question set
    python scripts/add_eval_questions.py --check    # verify only, change nothing
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re

import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
CORPUS = ROOT / "sample_data" / "corpus-eval"
QUESTIONS = ROOT / "sample_data" / "eval" / "questions-eval.json"

#: The eight categories the set is meant to cover. A category with no questions is a gap,
#: so the script reports the count of every one rather than only the ones it added.
CATEGORIES = (
    "exact_phrase",
    "identifier",
    "number",
    "date",
    "paraphrase",
    "cross_reference",
    "multi_document",
    "unanswerable",
)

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

SITES = [
    "Tenth of Ramadan plant",
    "Cairo distribution centre",
    "Alexandria warehouse",
    "Ismailia line 2",
]

EQUIPMENT = ["CV-304", "CV-512", "FL-12", "FL-27", "PK-118", "CR-09"]


def collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def read_text(path: pathlib.Path) -> str:
    if path.suffix == ".pdf":
        with pymupdf.open(path) as document:
            return "\n".join(page.get_text() for page in document)
    return path.read_text(encoding="utf-8")


def contract_records() -> list[dict]:
    """The contract records, recomputed with the generator's own arithmetic."""
    records = []
    for index, (supplier, _category) in enumerate(SUPPLIERS, start=1):
        value = 1_200_000 + index * 430_000
        penalty = 2 + (index % 3)
        notice = 30 + 10 * (index % 4)
        site = SITES[index % len(SITES)]
        records.append(
            {
                "index": index,
                "supplier": supplier,
                "reference": f"NW-C-2025-{index:03d}",
                "value": value,
                "penalty": penalty,
                "notice": notice,
                "site": site,
                "file": f"contract-{supplier.split()[0].lower()}-2025.pdf",
            }
        )
    return records


def incident_records() -> list[dict]:
    records = []
    for index in range(1, 11):
        records.append(
            {
                "reference": f"INC-2025-{100 + index}",
                "equipment": EQUIPMENT[index % len(EQUIPMENT)],
                "supplier": SUPPLIERS[index % len(SUPPLIERS)][0],
                "site": SITES[index % len(SITES)],
                "severity": ["Low", "Medium", "High"][index % 3],
                "day": 3 + index,
                "month": "October",
                "file": f"incident-inc-2025-{100 + index}.pdf",
                "prefix": "i",
            }
        )
    for index in range(11, 20):
        records.append(
            {
                "reference": f"INC-2025-{100 + index}",
                "equipment": EQUIPMENT[index % len(EQUIPMENT)],
                "supplier": SUPPLIERS[index % len(SUPPLIERS)][0],
                "site": SITES[index % len(SITES)],
                "severity": ["Low", "Medium", "High"][index % 3],
                "day": 1 + (index % 27),
                "month": "November",
                "file": f"incident-inc-2025-{100 + index}.pdf",
                "prefix": "j",
            }
        )
    return records


def supplier_report_records() -> list[dict]:
    records = []
    for index, (supplier, _category) in enumerate(SUPPLIERS[:6], start=1):
        records.append(
            {
                "index": index,
                "supplier": supplier,
                "q4_spend": 400_000 + index * 210_000,
                "q4_on_time": 88 + index,
                "q3_spend": 355_000 + index * 188_000,
                "q3_on_time": 84 + index,
                "q4_file": f"supplier-report-{supplier.split()[0].lower()}-q4-2025.txt",
                "q3_file": f"supplier-report-{supplier.split()[0].lower()}-q3-2025.txt",
            }
        )
    return records


def new_questions() -> list[dict]:
    questions: list[dict] = []

    for record in contract_records():
        supplier = record["supplier"]
        reference = record["reference"]
        questions += [
            {
                "id": f"m-{reference}-liability",
                "question": f"What limits the total liability of {supplier} under {reference}?",
                "document": record["file"],
                "answer_contains": "limited to three months of invoices",
                "class": "cross_reference",
            },
            {
                "id": f"m-{reference}-notice-paraphrase",
                "question": (
                    f"How much warning must either side give before ending the {supplier} "
                    f"agreement?"
                ),
                "document": record["file"],
                "answer_contains": f"{record['notice']} days written notice",
                "class": "paraphrase",
            },
            {
                "id": f"m-{reference}-site",
                "question": f"Which site does the {supplier} contract cover?",
                "document": record["file"],
                "answer_contains": f"services at the {record['site']}",
                "class": "exact_phrase",
            },
        ]

        questions += [
            {
                "id": f"m-{reference}-term",
                "question": f"How long does the {supplier} contract run for?",
                "document": record["file"],
                "answer_contains": "The contract runs for twelve months",
                "class": "date",
            },
            {
                "id": f"m-{reference}-penalty-change",
                "question": (
                    f"Is the late-delivery penalty in the 2025 {supplier} contract the same as "
                    f"in the 2024 one?"
                ),
                "document": record["file"],
                "answer_contains": (
                    f"The penalty for late delivery is {record['penalty']}% of the monthly "
                    f"contract value"
                ),
                "class": "multi_document",
            },
        ]

    for record in incident_records():
        reference = record["reference"]
        questions += [
            {
                "id": f"m-{reference}-date",
                "question": f"On what date did the event recorded in {reference} happen?",
                "document": record["file"],
                "answer_contains": f"Date {record['day']} {record['month']} 2025",
                "class": "date",
            },
            {
                "id": f"m-{reference}-supplier",
                "question": f"Which supplier was on site for {reference}?",
                "document": record["file"],
                "answer_contains": record["supplier"],
                "class": "cross_reference",
            },
        ]

    for record in supplier_report_records():
        supplier = record["supplier"]
        questions += [
            {
                "id": f"m-{supplier.split()[0].lower()}-q4-ontime",
                "question": f"What share of {supplier} consignments arrived on time in Q4 2025?",
                "document": record["q4_file"],
                "answer_contains": f"On-time delivery was {record['q4_on_time']}%",
                "class": "number",
            },
            {
                "id": f"m-{supplier.split()[0].lower()}-q4-manager",
                "question": f"Who confirmed the on-time figure for {supplier}?",
                "document": record["q4_file"],
                "answer_contains": "The supplier's account manager confirmed",
                "class": "cross_reference",
            },
            {
                "id": f"m-{supplier.split()[0].lower()}-q4-notices",
                "question": f"How many quality notices were raised for {supplier} in Q4 2025?",
                "document": record["q4_file"],
                "answer_contains": "Two quality notices were raised",
                "class": "number",
            },
            {
                "id": f"m-{supplier.split()[0].lower()}-q3-notices",
                "question": f"How many quality notices did {supplier} receive in Q3 2025?",
                "document": record["q3_file"],
                "answer_contains": "One quality notice was raised",
                "class": "number",
            },
            {
                "id": f"m-{supplier.split()[0].lower()}-trend",
                "question": (
                    f"Did {supplier} improve its on-time delivery between Q3 and Q4 2025?"
                ),
                "document": record["q4_file"],
                "answer_contains": f"On-time delivery was {record['q4_on_time']}%",
                "class": "multi_document",
            },
        ]

    return questions


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="verify without writing")
    args = parser.parse_args()

    payload = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    existing = payload["questions"]
    seen = {collapse(item["question"]) for item in existing}

    texts: dict[str, str] = {}
    for path in sorted(CORPUS.iterdir()):
        if path.suffix in {".pdf", ".txt"}:
            texts[path.name] = read_text(path)

    added: list[dict] = []
    problems: list[str] = []
    for item in new_questions():
        if collapse(item["question"]) in seen:
            continue
        document = item["document"]
        text = texts.get(document)
        if text is None:
            problems.append(f"{item['id']}: no such document {document}")
            continue
        if collapse(item["answer_contains"]) not in collapse(text):
            problems.append(
                f"{item['id']}: anchor not found in {document}: {item['answer_contains']!r}"
            )
            continue
        seen.add(collapse(item["question"]))
        added.append(item)

    if problems:
        print("Refusing to write: questions whose evidence is not in the corpus")
        for problem in problems:
            print(" ", problem)
        return 1

    merged = existing + added
    # The held-out split is fixed by position in the merged file, so it never moves when
    # questions are added at the end. Every fifth question is held out.
    for position, item in enumerate(merged):
        item.setdefault("split", "held_out" if position % 5 == 4 else "dev")

    counts: dict[str, int] = {name: 0 for name in CATEGORIES}
    for item in merged:
        counts[item["class"]] = counts.get(item["class"], 0) + 1
    held_out = sum(1 for item in merged if item.get("split") == "held_out")

    print(f"existing {len(existing)}, added {len(added)}, total {len(merged)}")
    print(f"held out {held_out}, dev {len(merged) - held_out}")
    for name in CATEGORIES:
        print(f"  {name:16s} {counts.get(name, 0)}")
    for name in sorted(set(counts) - set(CATEGORIES)):
        print(f"  {name:16s} {counts[name]}  (not one of the eight)")

    if args.check:
        print("check only: nothing written")
        return 0

    payload["questions"] = merged
    payload["categories"] = list(CATEGORIES)
    payload["description"] = (
        payload["description"].rstrip(".")
        + ". Questions carry a split: 'held_out' questions are kept out of tuning and reported "
        "separately, so a threshold cannot be tuned on the questions it is scored on."
    )
    QUESTIONS.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {QUESTIONS.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
