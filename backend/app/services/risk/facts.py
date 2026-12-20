"""Facts: the numbers and dates a document states, with the sentence that states them.

This is the deterministic half of contradiction detection, and the design rule is the
same one the graph follows: a fact exists only if a pattern fired on a sentence, and
the sentence is carried with it. Nothing here infers a value, interpolates one from
context, or reads a table by eye.

What it deliberately cannot do, stated here rather than discovered later:

* It reads numbers and dates only. A contradiction in prose ("the shipment was late"
  against "the shipment arrived on time") is not detected here; that needs a natural
  language inference model, which this project does not ship and does not pretend to.
* It compares only within one attribute of one subject. Two different words for the
  same thing ("penalty" and "liquidated damages") are mapped by a closed vocabulary;
  a phrase outside it produces no fact rather than a guess.
* A fact with no attribute trigger is dropped, so a document full of numbers produces
  nothing rather than a pile of unattached values.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

#: Attribute -> the phrases that name it. Closed on purpose: a phrase that is not here
#: produces no fact, which is the safe direction to fail in.
ATTRIBUTES: dict[str, tuple[str, ...]] = {
    "penalty": ("penalty", "penalties", "fine", "liquidated damages", "late delivery fee"),
    "contract_value": ("contract value", "total value", "total contract", "value of the contract"),
    "delivery_window": ("delivery window", "delivery period", "lead time", "delivery within"),
    "effective_date": (
        "effective from",
        "effective on",
        "commences on",
        "commencing on",
        "begins on",
        "starts on",
        "in force",
    ),
    "expiry_date": (
        "expires on",
        "expires",
        "expiring",
        "expiry date",
        "valid until",
        "termination date",
        "terminates on",
        "ends on",
        "ending on",
    ),
    "payment_terms": ("payment terms", "net ", "days from invoice", "payment within"),
    "quantity": ("quantity", "units", "pallets", "tonnes", "shipments"),
    "notice_period": ("notice period", "days' notice", "days notice"),
}

#: Organisation and identifier shapes, reused so a fact's subject matches the graph's.
#:
#: The document reference is tried first. Both contracts in the corpus name the same
#: organisation in their header, so a subject resolved to the organisation makes two
#: different contracts look like one contract contradicting itself: a value of 1,275,000
#: against 4,850,000, two expiry dates. The reference is the thing the fact is about; the
#: organisation is who it is with.
SUBJECT_PATTERNS = (
    re.compile(r"\b([A-Z]{2,4}(?:-[A-Z])?-\d{4}-\d{3})\b"),
    re.compile(
        r"\b((?:[A-Z][\w&.-]*\s+){1,3}(?:Logistics|Packaging|Group|Industries|Industrial|Company|Ltd|LLC|GmbH|Holdings))\b"
    ),
)

#: Equipment tags such as FL-12 or CV-304, but not a document reference like INC-2025-023.
EQUIPMENT = re.compile(r"\b([A-Z]{2,3}-\d{2,3})\b(?!-\d)")

#: Phrases that say an incident's cause is still open. Stated rather than inferred.
UNRESOLVED_CAUSE = (
    "cause not established",
    "cause has not been established",
    "root cause not",
    "cause unknown",
    "not yet determined",
    "under investigation",
    "remains under investigation",
)

#: Phrases that say an audit finding is still open.
OPEN_FINDING = (
    "remains open",
    "not yet closed",
    "still open",
    "open finding",
    "not been closed",
    "overdue",
    "no further action has been taken",
)

#: Phrases that open an audit finding at all.
FINDING = ("finding", "non-conformance", "nonconformity", "observation raised")

#: Phrases that record a finding as closed. A document that states findings and records
#: no closure is treated as open, because silence is not a clean bill of health.
FINDING_CLOSED = (
    "closed",
    "resolved",
    "remediated",
    "no further action",
    "signed off",
)

#: How a contract states its term: a start and an end in one sentence. "Runs from 1
#: February 2025 to 31 January 2026" is the ordinary way, and a fact layer that cannot
#: read it abstains on real contracts while claiming the document states no expiry.
TERM_RANGE = re.compile(
    r"\b(?:runs?|running|valid|effective|in force|term|period|duration)\b[^.;]{0,60}?"
    r"\bfrom\s+(?P<start>[^.;]{3,40}?)\s*(?:,|and)?\s+"
    r"(?:to|until|till|through|up to|ending)\s+(?P<end>[^.;]{3,40})",
    re.IGNORECASE,
)

MONEY = re.compile(r"\b(EGP|USD|EUR)\s?([\d,]{3,})(?:\.(\d{1,2}))?\b")
PERCENT = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s?%")
DAYS = re.compile(r"\b(\d{1,3})\s+(?:calendar\s+|business\s+)?days\b", re.IGNORECASE)
ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
LONG_DATE = re.compile(
    r"\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})\b"
)
MONTHS = {
    "January": 1,
    "February": 2,
    "March": 3,
    "April": 4,
    "May": 5,
    "June": 6,
    "July": 7,
    "August": 8,
    "September": 9,
    "October": 10,
    "November": 11,
    "December": 12,
}


@dataclass(frozen=True)
class Fact:
    """One value a document states, with its evidence."""

    subject: str
    attribute: str
    kind: str  # "money" | "percent" | "days" | "date"
    value: str  # normalised: "250000.00 EGP", "15 %", "30 days", "2026-12-31"
    value_text: str  # exactly as written
    quote: str
    document_id: uuid.UUID | None = None
    chunk_id: uuid.UUID | None = None
    page: int | None = None
    document_title: str = ""
    extra: dict = field(default_factory=dict)


def sentences(text: str) -> list[str]:
    """Split on sentence ends after reflowing line wraps, as the graph extraction does."""
    reflowed = " ".join(line.strip() for line in text.splitlines() if line.strip())
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", reflowed) if part.strip()]


def equipment_tags(text: str) -> tuple[str, ...]:
    """Equipment identifiers in the text, in order of first appearance."""
    seen: list[str] = []
    for match in EQUIPMENT.finditer(text):
        tag = match.group(1)
        if tag not in seen:
            seen.append(tag)
    return tuple(seen)


def equipment_mentions(text: str) -> tuple[tuple[str, str], ...]:
    """Each equipment identifier with the sentence that names it.

    The sentence is kept so a recurrence finding can quote the report that named the
    equipment. Without it the entry would cite a document and a made-up page.
    """
    found: dict[str, str] = {}
    for sentence in sentences(text):
        for match in EQUIPMENT.finditer(sentence):
            found.setdefault(match.group(1), sentence)
    return tuple(found.items())


def phrase_evidence(text: str, phrases: tuple[str, ...]) -> tuple[bool, str]:
    """Whether one of the phrases appears, and the sentence that contains it.

    The sentence is returned so the risk entry can quote it: a marker without its
    sentence is the same failure as a citation without a page.
    """
    for sentence in sentences(text):
        sentence_lower = sentence.lower()
        if any(phrase in sentence_lower for phrase in phrases):
            return True, sentence
    return False, ""


def audit_finding(text: str) -> tuple[bool, str, str]:
    """Whether an audit document leaves a finding open, the sentence, and why.

    Three outcomes, each stated rather than implied:

    * a sentence says the finding is still open -> open, quoting that sentence;
    * the document states findings and records no closure -> open, quoting the finding,
      because an audit that records findings and no closure has not closed them;
    * the document records findings as closed -> not open.

    A document with no finding at all is not open either, and the reason says so.
    """
    stated_open, open_sentence = phrase_evidence(text, OPEN_FINDING)
    if stated_open:
        return True, open_sentence, "the document states the finding is still open"
    found = sentences(text)
    findings = [sentence for sentence in found if any(p in sentence.lower() for p in FINDING)]
    if not findings:
        return False, "", "the document states no finding"
    # A closure is usually written in a resolution section, not next to the finding, so it
    # is looked for across the document rather than in the neighbouring sentence.
    closed, closed_sentence = phrase_evidence(text, FINDING_CLOSED)
    if closed:
        return False, closed_sentence, "the document records its findings as closed"
    for index, sentence in enumerate(found):
        lowered = sentence.lower()
        if not any(phrase in lowered for phrase in FINDING):
            continue
        # "Finding 1." is a heading, not the finding. Quote the sentence after it, so the
        # evidence says what was found rather than that a section started.
        quote = sentence
        if len(sentence) < 30 and index + 1 < len(found):
            quote = found[index + 1]
        if any(phrase in quote.lower() for phrase in FINDING_CLOSED):
            return False, quote, "the document records its findings as closed"
        return True, quote, "the document states a finding and records no closure"
    return False, "", "the document states no finding"


#: Prose attributes: positions a sentence can take without stating a number or a date.
#: Closed like every other vocabulary here, and stated rather than inferred: a sentence
#: whose position is phrased outside these words produces no claim, and the register says
#: how many documents produced no prose claim at all.
PROSE_ATTRIBUTES: dict[str, tuple[str, ...]] = {
    "finding_status": ("closed", "open", "resolved", "remediated"),
    "payment_status": ("paid", "unpaid", "settled", "overdue"),
    "delivery_status": ("on time", "late", "delayed", "early", "missed"),
    "reporting_status": ("reported", "not reported", "unreported", "notified"),
    "root_cause_status": ("root cause", "cause identified", "cause not"),
}


#: Compiled once, with word boundaries: "open" must not match "opens", or a sentence about
#: a canteen becomes a claim about an audit finding.
PROSE_ATTRIBUTE_PATTERNS = {
    attribute: tuple(re.compile(rf"\b{re.escape(phrase)}\b") for phrase in phrases)
    for attribute, phrases in PROSE_ATTRIBUTES.items()
}


def _prose_attribute(sentence: str) -> str | None:
    lowered = sentence.lower()
    for attribute, patterns in PROSE_ATTRIBUTE_PATTERNS.items():
        if any(pattern.search(lowered) for pattern in patterns):
            return attribute
    return None


#: The organisation shape on its own, for prose pairing. Two documents can only be compared
#: when they are about the same thing, and the document reference is unique per document -
#: pairing on it is structurally impossible. The organisation is what documents share.
ORGANISATION = re.compile(
    r"\b((?:[A-Z][\w&.-]*\s+){1,3}(?:Logistics|Packaging|Group|Industries|Industrial|Company|Ltd|LLC|GmbH|Holdings))\b"
)


def organisation(text: str) -> str | None:
    """The organisation a document is about, if it names one."""
    match = ORGANISATION.search(text)
    return match.group(1).strip() if match else None


def prose_claims(text: str, default_subject: str | None = None) -> list[Fact]:
    """Sentences that state a position without stating a number or a date.

    These are the sentences the deterministic layer cannot compare: "the finding was
    closed" against "the finding remains open" share a subject and an attribute and
    disagree in words. They are emitted as facts of kind ``prose`` with an empty value, so
    the register can pair them without pretending they carry a figure.

    A sentence qualifies when it names a subject (its own or the document's) and carries a
    phrase from PROSE_ATTRIBUTES. A sentence that states a number or a date is left to the
    deterministic layer, which compares those exactly.
    """
    claims: list[Fact] = []
    for sentence in sentences(text):
        subject = _subject(sentence) or default_subject
        if subject is None:
            continue
        attribute = _prose_attribute(sentence)
        if attribute is None:
            continue
        if _money(sentence) or _percent(sentence) or _days(sentence) or _date(sentence):
            continue
        claims.append(
            Fact(
                subject=subject,
                attribute=attribute,
                kind="prose",
                value="",
                value_text="",
                quote=sentence,
            )
        )
    return claims


def _subject(sentence: str) -> str | None:
    for pattern in SUBJECT_PATTERNS:
        match = pattern.search(sentence)
        if match:
            return match.group(1).strip()
    return None


def _attribute(sentence: str) -> str | None:
    lowered = sentence.lower()
    for attribute, phrases in ATTRIBUTES.items():
        if any(phrase in lowered for phrase in phrases):
            return attribute
    return None


def _money(sentence: str) -> tuple[str, str] | None:
    match = MONEY.search(sentence)
    if not match:
        return None
    currency, whole, cents = match.group(1), match.group(2), match.group(3)
    try:
        amount = Decimal(whole.replace(",", "") + ("." + cents if cents else ""))
    except InvalidOperation:  # pragma: no cover - the pattern only matches digits
        return None
    return f"{amount:.2f} {currency}", match.group(0)


def _percent(sentence: str) -> tuple[str, str] | None:
    match = PERCENT.search(sentence)
    if not match:
        return None
    return f"{Decimal(match.group(1)):.2f} %", match.group(0)


def _days(sentence: str) -> tuple[str, str] | None:
    match = DAYS.search(sentence)
    if not match:
        return None
    return f"{int(match.group(1))} days", match.group(0)


def _attribute_at(sentence: str, position: int) -> str | None:
    """The attribute named closest before a value in the sentence.

    A sentence can carry two dates with two attributes ("effective from 1 January 2026
    and expires on 31 December 2026"); pairing each value with the phrase nearest before
    it keeps them apart instead of collapsing the sentence into one fact.
    """
    lowered = sentence.lower()
    best: tuple[str, int] | None = None
    for attribute, phrases in ATTRIBUTES.items():
        for phrase in phrases:
            index = lowered.rfind(phrase, 0, position)
            if index >= 0 and (best is None or index > best[1]):
                best = (attribute, index)
    return best[0] if best else None


def _date(sentence: str) -> tuple[str, str] | None:
    iso = ISO_DATE.search(sentence)
    if iso:
        try:
            parsed = date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            return None
        return parsed.isoformat(), iso.group(0)
    long = LONG_DATE.search(sentence)
    if long:
        try:
            parsed = date(int(long.group(3)), MONTHS[long.group(2)], int(long.group(1)))
        except ValueError:
            return None
        return parsed.isoformat(), long.group(0)
    return None


def extract_facts(text: str, default_subject: str | None = None) -> list[Fact]:
    """Every fact in the text, in reading order.

    A sentence yields one fact per value it contains, and only if it names an attribute
    and a subject. Anything else is dropped: a number with no owner is not a fact, it is
    a number.

    ``default_subject`` is the document's own reference, used only when the sentence
    names no subject of its own - the same rule the graph extraction uses for a sentence
    that names one entity. It is not a fallback that attributes every stray number to
    the document: a sentence with no attribute still yields nothing.
    """
    facts: list[Fact] = []
    for sentence in sentences(text):
        subject = _subject(sentence) or default_subject
        if subject is None:
            continue
        attribute = _attribute(sentence)
        # A term range states two dates and no attribute word this vocabulary knows, so
        # it is read before the gate: "runs from A to B" is an effective date and an
        # expiry, whichever words the contract uses for them.
        term_spans: list[tuple[int, int]] = []
        term = TERM_RANGE.search(sentence)
        if term is not None:
            start, end = _date(term.group("start")), _date(term.group("end"))
            if start and end:
                for value, value_text, name in (
                    (start[0], start[1], "effective_date"),
                    (end[0], end[1], "expiry_date"),
                ):
                    facts.append(
                        Fact(
                            subject=subject,
                            attribute=name,
                            kind="date",
                            value=value,
                            value_text=value_text,
                            quote=sentence,
                        )
                    )
                term_spans = [
                    (term.start("start"), term.end("start")),
                    (term.start("end"), term.end("end")),
                ]
        if attribute is None:
            continue
        for kind, reader in (
            ("money", _money),
            ("percent", _percent),
            ("days", _days),
        ):
            found = reader(sentence)
            if found is None:
                continue
            value, value_text = found
            facts.append(
                Fact(
                    subject=subject,
                    attribute=attribute,
                    kind=kind,
                    value=value,
                    value_text=value_text,
                    quote=sentence,
                )
            )
        # Dates are the one kind a sentence can state twice, each with its own
        # attribute, so they are read one match at a time.
        for match in list(ISO_DATE.finditer(sentence)) + list(LONG_DATE.finditer(sentence)):
            if any(start <= match.start() < end for start, end in term_spans):
                continue
            found = _date(match.group(0))
            if found is None:
                continue
            value, value_text = found
            facts.append(
                Fact(
                    subject=subject,
                    attribute=_attribute_at(sentence, match.start()) or attribute,
                    kind="date",
                    value=value,
                    value_text=value_text,
                    quote=sentence,
                )
            )
    return facts
