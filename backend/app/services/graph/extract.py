"""Deterministic entity and relationship extraction.

No model is involved, which is the point: an edge is either supported by a pattern
that fired on a sentence, or it is not there. Every extraction returns the sentence
it came from, so provenance is not a later join - it is part of the result.

The patterns are written for the kind of text this corpus contains (contracts,
incident reports, audit findings, supplier letters) and are stated rather than
pretended to be general. They are the reason the graph is small and trustworthy
instead of large and doubtful.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.services.retrieval.text import search_text

#: Organisation names: a capitalised phrase followed by a company word.
ORG_SUFFIXES = (
    "Logistics",
    "Packaging",
    "Group",
    "Industries",
    "Industrial",
    "Company",
    "Ltd",
    "LLC",
    "GmbH",
    "Holdings",
)
ORG_PATTERN = re.compile(r"\b((?:[A-Z][\w&.-]*\s+){1,3}(?:" + "|".join(ORG_SUFFIXES) + r"))\b")

#: Identifiers: document and incident references (INC-2025-023, NW-C-2025-014).
DOC_REFERENCE = re.compile(r"\b([A-Z]{2,4}(?:-[A-Z])?-\d{4}-\d{3})\b")
#: Equipment and asset tags (CV-304, FL-12).
EQUIPMENT = re.compile(r"\b([A-Z]{2,3}-\d{2,3})\b")
#: Money and percentages, kept as entities so an edge can point at a figure.
AMOUNT = re.compile(r"\b((?:EGP|USD|EUR)\s?[\d,]{4,}(?:\.\d+)?|\d+(?:\.\d+)?%)")

#: Predicates, with the words that signal them. A sentence containing the signal
#: and two entities produces one edge per (signal, pair).
PREDICATES: dict[str, tuple[str, ...]] = {
    "supplies": ("supplier", "supplies", "provided", "provide"),
    "transports": ("transport supplier", "transported", "delivery window", "vehicles"),
    "was_involved_in": ("was the transport supplier on site", "struck", "incident"),
    "audits": ("audit", "reviewed", "finding"),
    "penalises": ("penalty", "penalties", "fine"),
    "maintains": ("maintenance", "inspected", "bearings", "replaced"),
    "references": ("reference", "contract", "clause", "section"),
}


@dataclass
class ExtractedEntity:
    kind: str
    name: str
    normalized: str


@dataclass
class ExtractedEdge:
    subject: ExtractedEntity
    predicate: str
    object: ExtractedEntity
    confidence: float
    quote: str = ""


@dataclass
class Extraction:
    entities: list[ExtractedEntity] = field(default_factory=list)
    edges: list[ExtractedEdge] = field(default_factory=list)


def normalise(name: str) -> str:
    return search_text(name).strip(" .,:;()[]")


def _entities_in(sentence: str) -> list[ExtractedEntity]:
    found: list[ExtractedEntity] = []
    for match in ORG_PATTERN.finditer(sentence):
        found.append(
            ExtractedEntity("organization", match.group(1).strip(), normalise(match.group(1)))
        )
    for match in DOC_REFERENCE.finditer(sentence):
        found.append(
            ExtractedEntity("document_reference", match.group(1), normalise(match.group(1)))
        )
    for match in EQUIPMENT.finditer(sentence):
        name = match.group(1)
        # The document-reference pattern already claimed anything with a year.
        if not DOC_REFERENCE.fullmatch(name):
            found.append(ExtractedEntity("equipment", name, normalise(name)))
    for match in AMOUNT.finditer(sentence):
        found.append(ExtractedEntity("amount", match.group(1).strip(), normalise(match.group(1))))
    return found


def extract(text: str, context: ExtractedEntity | None = None) -> Extraction:
    """Extract entities and edges from one passage, keeping the sentence.

    ``context`` is the entity the document itself is about (its reference number, or
    the supplier named in its title). A sentence that names one entity and a
    predicate is a statement about that entity and the document's subject - the
    sentence "Al-Noor Logistics was the transport supplier on site" in the report
    about INC-2025-023 is exactly such an edge - so the context supplies the missing
    end rather than the edge being dropped.
    """
    result = Extraction()
    seen: set[tuple[str, str]] = set()

    # A single newline is a line wrap inside a sentence, not the end of one: PDF
    # extraction wraps at the page width, and splitting there produced edges whose
    # quote stopped mid-sentence ("...during the night").
    reflowed = " ".join(line.strip() for line in text.splitlines() if line.strip())
    for sentence in re.split(r"(?<=[.!?])\s+", reflowed):
        sentence = sentence.strip()
        if len(sentence) < 20:
            continue
        entities = _entities_in(sentence)
        for entity in entities:
            key = (entity.kind, entity.normalized)
            if key not in seen:
                seen.add(key)
                result.entities.append(entity)

        lowered = sentence.lower()
        for predicate, signals in PREDICATES.items():
            if not any(signal in lowered for signal in signals):
                continue
            if len(entities) == 1 and context is not None:
                only = entities[0]
                if only.normalized != context.normalized:
                    result.edges.append(
                        ExtractedEdge(
                            subject=only,
                            predicate=predicate,
                            object=context,
                            confidence=0.45,
                            quote=sentence,
                        )
                    )
                continue
            # One edge per ordered pair of distinct entities in the sentence: the
            # sentence is the evidence, so both ends must appear in it.
            for left, subject in enumerate(entities):
                for right, obj in enumerate(entities):
                    if left >= right:
                        continue  # one direction per pair, in reading order
                    if subject.normalized == obj.normalized:
                        continue
                    if subject.kind == obj.kind == "amount":
                        continue
                    result.edges.append(
                        ExtractedEdge(
                            subject=subject,
                            predicate=predicate,
                            object=obj,
                            confidence=0.6,
                            quote=sentence,
                        )
                    )
    return result
