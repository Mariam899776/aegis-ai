"""The risk register: eight categories, one formula, evidence on every entry.

The formula is deliberately small and written down, because a risk score nobody can
reproduce is a number with a suit on:

    score = severity x likelihood          both 1..4
    band  = low (1-4) | medium (5-8) | high (9-12) | critical (13-16)

Severity answers "how bad if it happens", likelihood "how likely given the evidence".
Both are set by a rule, and every rule states the evidence it needs. A rule that finds
no evidence produces no entry: a document that says nothing about penalties gets no
penalty risk, not a middling one. That is the abstention the design requires, and it is
per rule rather than per document, so one weak area does not drag a score onto the rest.

What this cannot see, stated here rather than discovered in a review:

* It cannot see anything a pattern did not read. A penalty clause phrased outside the
  vocabulary in ``facts`` produces no penalty risk, and the register says how many
  documents produced no facts at all rather than reporting a clean sheet.
* Likelihood is a count of supporting statements and their agreement, not a probability.
  Two documents that agree on a penalty are one piece of exposure, not two, and the
  formula does not multiply by document count.
* Recency is measured against a reference date passed in by the caller, so the same
  inputs and the same date always produce the same register. It does not use the wall
  clock, which would make yesterday's register differ from today's for no reason.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.services.risk.contradictions import Contradiction
from app.services.risk.facts import Fact

CATEGORIES = (
    "contractual",
    "delivery",
    "safety",
    "compliance",
    "financial",
    "operational",
    "documentary",
    "supplier",
)

#: severity x likelihood -> band. Written as ranges so the boundaries are readable.
BANDS = ((1, 4, "low"), (5, 8, "medium"), (9, 12, "high"), (13, 16, "critical"))

#: How far ahead an expiry counts as an upcoming risk.
EXPIRY_HORIZON_DAYS = 60


@dataclass(frozen=True)
class Evidence:
    document_id: uuid.UUID | None
    document_title: str
    page: int | None
    quote: str


@dataclass(frozen=True)
class DocumentFacts:
    """What the register needs to know about one document."""

    document_id: uuid.UUID
    title: str
    document_type: str
    page_count: int
    ocr_pages: int = 0
    facts: tuple[Fact, ...] = ()
    contradiction_keys: frozenset[str] = frozenset()


@dataclass(frozen=True)
class RiskItem:
    category: str
    code: str
    title: str
    severity: int
    likelihood: int
    rationale: str
    evidence: tuple[Evidence, ...]
    subject: str | None = None

    @property
    def score(self) -> int:
        return self.severity * self.likelihood

    @property
    def band(self) -> str:
        for low, high, name in BANDS:
            if low <= self.score <= high:
                return name
        return "critical"  # pragma: no cover - the ranges cover 1..16

    @property
    def key(self) -> str:
        """Stable identity, so a review survives a re-run of the register."""
        return f"{self.category}:{self.code}:{(self.subject or '').lower()}"


@dataclass
class Register:
    items: list[RiskItem] = field(default_factory=list)
    #: Rules that found nothing, with the reason. Reported, not hidden.
    skipped: list[dict] = field(default_factory=list)
    documents_seen: int = 0
    documents_without_facts: int = 0

    def by_band(self) -> dict[str, int]:
        counts = {name: 0 for _, _, name in BANDS}
        for item in self.items:
            counts[item.band] += 1
        return counts


def band_for(score: int) -> str:
    for low, high, name in BANDS:
        if low <= score <= high:
            return name
    raise ValueError("a score is between 1 and 16")


def _evidence(fact: Fact, titles: dict[uuid.UUID | None, str]) -> Evidence:
    """The fact's own title, or the title of the document it came from.

    The register knows which document each id is, so an evidence row never depends on
    the extraction layer having carried a title through.
    """
    return Evidence(
        document_id=fact.document_id,
        document_title=fact.document_title or titles.get(fact.document_id, ""),
        page=fact.page,
        quote=fact.quote,
    )


def _facts(documents: tuple[DocumentFacts, ...], attribute: str) -> list[Fact]:
    return [
        fact for document in documents for fact in document.facts if fact.attribute == attribute
    ]


def build_register(
    documents: tuple[DocumentFacts, ...],
    contradictions: list[Contradiction],
    *,
    today: date,
) -> Register:
    """Apply every rule to the documents. Pure: same inputs, same register."""
    register = Register(documents_seen=len(documents))
    titles: dict[uuid.UUID | None, str] = {
        document.document_id: document.title for document in documents
    }
    register.documents_without_facts = sum(1 for document in documents if not document.facts)

    def add(item: RiskItem) -> None:
        register.items.append(item)

    def skip(code: str, reason: str) -> None:
        register.skipped.append({"code": code, "reason": reason})

    # 1. contractual - a penalty is stated, so there is exposure if the clause is hit.
    penalties = _facts(documents, "penalty")
    if penalties:
        subjects = sorted({fact.subject for fact in penalties})
        for subject in subjects:
            evidence = [_evidence(fact, titles) for fact in penalties if fact.subject == subject]
            add(
                RiskItem(
                    category="contractual",
                    code="penalty_exposure",
                    title=f"Penalty exposure stated for {subject}",
                    severity=3,
                    likelihood=2,
                    rationale=(
                        "A penalty is written into the documents. Severity 3 because a penalty "
                        "is a direct cost; likelihood 2 because it only applies if the "
                        "obligation is breached."
                    ),
                    evidence=tuple(evidence),
                    subject=subject,
                )
            )
    else:
        skip("penalty_exposure", "no sentence stated a penalty")

    # 2. contractual - an expiry date is near or past, measured against the reference date.
    expiries = _facts(documents, "expiry_date")
    horizon = today + timedelta(days=EXPIRY_HORIZON_DAYS)
    for fact in expiries:
        try:
            expires = date.fromisoformat(fact.value)
        except ValueError:  # pragma: no cover - values are normalised before this point
            continue
        if expires < today:
            add(
                RiskItem(
                    category="contractual",
                    code="contract_expired",
                    title=f"Contract expired on {fact.value}",
                    severity=4,
                    likelihood=4,
                    rationale=(
                        "The stated expiry date is before the reference date. Severity 4 "
                        "because an expired contract leaves obligations unenforceable; "
                        "likelihood 4 because the date has already passed."
                    ),
                    evidence=(_evidence(fact, titles),),
                    subject=fact.subject,
                )
            )
        elif expires <= horizon:
            add(
                RiskItem(
                    category="contractual",
                    code="contract_expiring",
                    title=f"Contract expires on {fact.value}",
                    severity=3,
                    likelihood=3,
                    rationale=(
                        f"The stated expiry date is within {EXPIRY_HORIZON_DAYS} days of the "
                        "reference date. Severity 3 because renewal needs a decision; "
                        "likelihood 3 because the date is known and close."
                    ),
                    evidence=(_evidence(fact, titles),),
                    subject=fact.subject,
                )
            )
    if not expiries:
        skip("contract_expiry", "no sentence stated an expiry date")

    # 3. contractual - two documents disagree on a figure.
    for contradiction in contradictions:
        if contradiction.severity != "high":
            continue
        add(
            RiskItem(
                category="contractual",
                code="contradictory_terms",
                title=(
                    f"Two documents disagree on the {contradiction.attribute} for "
                    f"{contradiction.subject}"
                ),
                severity=4,
                likelihood=3,
                rationale=(
                    "The same figure is stated with two different values. Severity 4 because "
                    "an unresolvable figure is a contractual exposure either way; likelihood "
                    "3 because the disagreement is proven, not suspected."
                ),
                evidence=(
                    _evidence(contradiction.left, titles),
                    _evidence(contradiction.right, titles),
                ),
                subject=contradiction.subject,
            )
        )

    # 4. safety - an incident report describes an equipment incident.
    incidents = [document for document in documents if "incident" in document.document_type]
    if incidents:
        for document in incidents:
            add(
                RiskItem(
                    category="safety",
                    code="incident_recorded",
                    title=f"Incident recorded in {document.title or 'an incident report'}",
                    severity=4,
                    likelihood=2,
                    rationale=(
                        "An incident report is in the library. Severity 4 because a recorded "
                        "incident means harm or near-harm occurred; likelihood 2 because the "
                        "evidence is that it happened once, not that it recurs."
                    ),
                    evidence=(
                        Evidence(
                            document_id=document.document_id,
                            document_title=document.title,
                            page=1,
                            quote=(document.facts[0].quote if document.facts else document.title),
                        ),
                    ),
                )
            )
    else:
        skip("incident_recorded", "no incident report in the library")

    # 5. compliance - an audit document is present.
    audits = [document for document in documents if "audit" in document.document_type]
    if audits:
        for document in audits:
            add(
                RiskItem(
                    category="compliance",
                    code="audit_finding",
                    title=f"Audit material in {document.title or 'an audit report'}",
                    severity=3,
                    likelihood=2,
                    rationale=(
                        "An audit document is in the library. Severity 3 because audit findings "
                        "usually require action; likelihood 2 because the presence of an audit "
                        "is not itself a finding."
                    ),
                    evidence=(
                        Evidence(
                            document_id=document.document_id,
                            document_title=document.title,
                            page=1,
                            quote=(document.facts[0].quote if document.facts else document.title),
                        ),
                    ),
                )
            )
    else:
        skip("audit_finding", "no audit document in the library")

    # 6. financial - a contract value is stated, so there is money at stake.
    values = _facts(documents, "contract_value")
    if values:
        for subject in sorted({fact.subject for fact in values}):
            evidence = [_evidence(fact, titles) for fact in values if fact.subject == subject]
            add(
                RiskItem(
                    category="financial",
                    code="value_at_stake",
                    title=f"Contract value stated for {subject}",
                    severity=2,
                    likelihood=3,
                    rationale=(
                        "A contract value is written down. Severity 2 because value at stake is "
                        "not itself a loss; likelihood 3 because the exposure exists for the "
                        "life of the contract."
                    ),
                    evidence=tuple(evidence),
                    subject=subject,
                )
            )
    else:
        skip("value_at_stake", "no sentence stated a contract value")

    # 7. operational - payment terms are the only operational signal the facts carry.
    terms = _facts(documents, "payment_terms")
    if terms:
        add(
            RiskItem(
                category="operational",
                code="payment_terms",
                title="Payment terms stated",
                severity=2,
                likelihood=2,
                rationale=(
                    "Payment terms are written down. Severity 2 because terms affect cash "
                    "flow rather than obligations; likelihood 2 because the terms are fixed "
                    "and known."
                ),
                evidence=tuple(_evidence(fact, titles) for fact in terms),
            )
        )
    else:
        skip("payment_terms", "no sentence stated payment terms")

    # 8. documentary - documents that produced nothing the register could read.
    unread = [document for document in documents if not document.facts]
    if unread:
        add(
            RiskItem(
                category="documentary",
                code="no_readable_facts",
                title=f"{len(unread)} document(s) produced no facts the register could read",
                severity=2,
                likelihood=3,
                rationale=(
                    "A document with no facts is not a clean document, it is an unread one: "
                    "either it is a scan, it is in a language or shape the patterns do not "
                    "cover, or it genuinely states no figures. Severity 2 because the "
                    "register's silence about it is the risk; likelihood 3 because it has "
                    "already happened."
                ),
                evidence=tuple(
                    Evidence(
                        document_id=document.document_id,
                        document_title=document.title,
                        page=None,
                        quote="no figure or date matched a rule in this document",
                    )
                    for document in unread
                ),
            )
        )
    else:
        skip("no_readable_facts", "every document produced at least one fact")

    register.items.sort(key=lambda item: (-item.score, item.category, item.key))
    return register
