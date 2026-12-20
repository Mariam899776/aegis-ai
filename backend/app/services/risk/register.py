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
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from app.services.risk.contradictions import Contradiction
from app.services.risk.facts import Fact
from app.services.risk.nli import LexicalJudge, ProseJudge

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

#: How many prose pairs one (subject, attribute) group may hand to the judge. The model
#: costs roughly a second a pair, and a library with ten documents making the same claim
#: would otherwise produce forty-five pairs about one question.
MAX_PROSE_PAIRS = 6

#: Attribute names as they are written in a sentence, for titles a person reads.
ATTRIBUTE_LABELS = {
    "contract_value": "contract value",
    "penalty": "penalty",
    "expiry_date": "expiry date",
    "payment_terms": "payment terms",
}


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
    #: Equipment tags named anywhere in the document, for the recurrence rule.
    equipment: tuple[str, ...] = ()
    #: (tag, page, sentence) for each tag, so a recurrence entry can quote the report.
    equipment_mentions: tuple[tuple[str, int | None, str], ...] = ()
    #: Whether the document says an incident's cause is still open, and the sentence.
    unresolved_cause: bool = False
    cause_quote: str = ""
    cause_page: int | None = None
    #: Whether an audit document says a finding is still open, and the sentence.
    open_finding: bool = False
    open_finding_quote: str = ""
    open_finding_page: int | None = None
    #: Why the audit document counts as open, or as closed, in the register's own words.
    finding_reason: str = ""


@dataclass(frozen=True)
class RiskItem:
    category: str
    #: "risk" is something that could hurt; "coverage" is a warning about the register's
    #: own blind spots. They are kept apart because they are read differently: one is
    #: worked on, the other tells you the register is not seeing everything.
    nature: str
    code: str
    title: str
    severity: int
    likelihood: int
    rationale: str
    evidence: tuple[Evidence, ...]
    subject: str | None = None
    #: Extra part of the key when two entries share a category, code and subject: two
    #: different figures contradicted on the same contract are two entries, not one.
    discriminator: str | None = None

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
        parts = [self.category, self.code, (self.subject or "").lower()]
        if self.discriminator:
            parts.append(self.discriminator.lower())
        return ":".join(parts)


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


def _mention(document: DocumentFacts, tag: str) -> tuple[int | None, str]:
    """The page and sentence that named this equipment in this document.

    ``None`` and an empty quote when the caller supplied the tag without a sentence:
    the entry still cites the document, and it does not invent a page for it.
    """
    for mention_tag, page, sentence in document.equipment_mentions:
        if mention_tag == tag:
            return page, sentence
    return None, ""


def _facts(documents: tuple[DocumentFacts, ...], attribute: str) -> list[Fact]:
    return [
        fact for document in documents for fact in document.facts if fact.attribute == attribute
    ]


def build_register(
    documents: tuple[DocumentFacts, ...],
    contradictions: list[Contradiction],
    *,
    today: date,
    judge: ProseJudge | None = None,
) -> Register:
    """Apply every rule to the documents. Pure: same inputs, same register."""
    register = Register(documents_seen=len(documents))
    titles: dict[uuid.UUID | None, str] = {
        document.document_id: document.title for document in documents
    }
    register.documents_without_facts = sum(1 for document in documents if not document.facts)

    def add(item: RiskItem) -> None:
        # The table is unique on (organization, key), so a build that emits the same key
        # twice would fail at insert with a constraint error instead of a register. A
        # merge belongs in the rule; this is the guard that says so.
        if any(existing.key == item.key for existing in register.items):
            raise ValueError(f"two rules produced the same key: {item.key}")
        # Overlapping chunks repeat a sentence, so the same passage can arrive twice. One
        # statement cited twice reads as two statements agreeing, which is the opposite of
        # what the evidence is there to show.
        register.items.append(replace(item, evidence=tuple(dict.fromkeys(item.evidence))))

    def skip(code: str, reason: str) -> None:
        register.skipped.append({"code": code, "reason": reason})

    # 1. contractual - a penalty is stated, so there is exposure if the clause is hit.
    penalties = _facts(documents, "penalty")
    if penalties:
        subjects = sorted({fact.subject for fact in penalties})
        for subject in subjects:
            penalty_facts = [fact for fact in penalties if fact.subject == subject]
            evidence = [_evidence(fact, titles) for fact in penalty_facts]
            # The direction a letter was sent in is quoted when it decided the party, so a
            # reader can check the attribution and not only the fact.
            direction = next(
                (
                    fact.extra.get("direction")
                    for fact in penalty_facts
                    if fact.extra.get("direction")
                ),
                "",
            )
            add(
                RiskItem(
                    category="contractual",
                    nature="risk",
                    code="penalty_exposure",
                    title=f"Penalty exposure stated for {subject}",
                    severity=3,
                    likelihood=2,
                    rationale=(
                        "A penalty is written into the documents. Severity 3 because a penalty "
                        "is a direct cost; likelihood 2 because it only applies if the "
                        "obligation is breached."
                        + (
                            f' The party is read as the sender from "{direction}".'
                            if direction
                            else ""
                        )
                    ),
                    evidence=tuple(evidence),
                    subject=subject,
                )
            )
    else:
        skip("penalty_exposure", "no sentence stated a penalty")

    # 2. contractual - an expiry date is near or past, measured against the reference date.
    #
    # Grouped by subject: a contract whose term is stated in two documents is one expiry,
    # not two entries with the same key, and the earliest stated date is the one that
    # matters.
    expiries = _facts(documents, "expiry_date")
    horizon = today + timedelta(days=EXPIRY_HORIZON_DAYS)
    expired: dict[str, list[tuple[date, Fact]]] = {}
    expiring: dict[str, list[tuple[date, Fact]]] = {}
    for fact in expiries:
        try:
            expires = date.fromisoformat(fact.value)
        except ValueError:  # pragma: no cover - values are normalised before this point
            continue
        if expires < today:
            expired.setdefault(fact.subject, []).append((expires, fact))
        elif expires <= horizon:
            expiring.setdefault(fact.subject, []).append((expires, fact))

    for subject, group in sorted(expired.items()):
        group.sort(key=lambda pair: pair[0])
        earliest = group[0][0]
        add(
            RiskItem(
                category="contractual",
                nature="risk",
                code="contract_expired",
                title=f"Contract expired on {earliest.isoformat()}",
                severity=4,
                likelihood=4,
                rationale=(
                    "The stated expiry date is before the reference date. Severity 4 "
                    "because an expired contract leaves obligations unenforceable; "
                    "likelihood 4 because the date has already passed."
                    + (
                        f" {len(group)} stated expiry dates have passed for this subject; "
                        "the earliest is shown."
                        if len(group) > 1
                        else ""
                    )
                ),
                evidence=tuple(_evidence(fact, titles) for _, fact in group),
                subject=subject,
            )
        )
    for subject, group in sorted(expiring.items()):
        group.sort(key=lambda pair: pair[0])
        soonest = group[0][0]
        add(
            RiskItem(
                category="contractual",
                nature="risk",
                code="contract_expiring",
                title=f"Contract expires on {soonest.isoformat()}",
                severity=3,
                likelihood=3,
                rationale=(
                    f"The stated expiry date is within {EXPIRY_HORIZON_DAYS} days of the "
                    "reference date. Severity 3 because renewal needs a decision; "
                    "likelihood 3 because the date is known and close."
                ),
                evidence=tuple(_evidence(fact, titles) for _, fact in group),
                subject=subject,
            )
        )
    if not expiries:
        skip("contract_expiry", "no sentence stated an expiry date")

    # 3. contractual - two documents disagree on a figure.
    #
    # Three documents stating three different penalties for one contract are one
    # disagreement with three statements behind it, not three risks. They are grouped by
    # (subject, attribute) and merged, which is also what keeps the entry's key unique.
    disagreements: dict[tuple[str, str], list[Contradiction]] = {}
    for contradiction in contradictions:
        if contradiction.severity != "high":
            continue
        # Grouped on the lowered subject because the key is lowered: two spellings of the
        # same contract are one disagreement, not two entries with the same key.
        disagreements.setdefault(
            (contradiction.subject.lower(), contradiction.attribute), []
        ).append(contradiction)
    for (_lowered, attribute), disputed in sorted(disagreements.items()):
        subject = disputed[0].subject
        statements: list[Evidence] = []
        for contradiction in disputed:
            for side in (contradiction.left, contradiction.right):
                entry = _evidence(side, titles)
                if entry not in statements:
                    statements.append(entry)
        add(
            RiskItem(
                category="contractual",
                nature="risk",
                code="contradictory_terms",
                title=(
                    "Two documents disagree on the "
                    f"{ATTRIBUTE_LABELS.get(attribute, attribute.replace('_', ' '))} for {subject}"
                ),
                severity=4,
                likelihood=3,
                rationale=(
                    "The same "
                    f"{ATTRIBUTE_LABELS.get(attribute, attribute.replace('_', ' '))} is stated "
                    f"with {len(statements)} different values. "
                    "Severity 4 because an unresolvable figure is a contractual exposure "
                    "either way; likelihood 3 because the disagreement is proven, not "
                    "suspected."
                ),
                evidence=tuple(statements),
                subject=subject,
                discriminator=attribute,
            )
        )

    # 4. safety - a fault that repeats, not the existence of an incident report.
    #
    # One closed incident is history. The same equipment appearing in two incident
    # reports is a fault that was not fixed, which is the thing worth a risk entry. A
    # report that says the cause is still being investigated is a second signal: an
    # incident nobody has explained yet.
    incidents = [document for document in documents if "incident" in document.document_type]
    equipment: dict[str, list[DocumentFacts]] = {}
    unresolved: list[DocumentFacts] = []
    for document in incidents:
        for tag in document.equipment:
            equipment.setdefault(tag, []).append(document)
        if document.unresolved_cause:
            unresolved.append(document)

    safety_risks = 0
    for tag in sorted(equipment):
        documents_for_tag = equipment[tag]
        if len(documents_for_tag) < 2:
            continue
        safety_risks += 1
        add(
            RiskItem(
                category="safety",
                nature="risk",
                code="recurring_equipment_fault",
                title=f"{tag} appears in {len(documents_for_tag)} incident reports",
                severity=4,
                likelihood=3,
                rationale=(
                    f"The same equipment is named in {len(documents_for_tag)} separate "
                    "incident reports. Severity 4 because a repeated equipment fault means "
                    "harm or near-harm recurs; likelihood 3 because recurrence is evidence "
                    "that the cause was not addressed."
                ),
                evidence=tuple(
                    Evidence(
                        document_id=document.document_id,
                        document_title=document.title,
                        page=mention[0],
                        quote=mention[1],
                    )
                    for document in documents_for_tag
                    for mention in (_mention(document, tag),)
                ),
                subject=tag,
            )
        )
    for document in unresolved:
        safety_risks += 1
        add(
            RiskItem(
                category="safety",
                nature="risk",
                code="unresolved_cause",
                title=f"Cause not established in {document.title}",
                severity=3,
                likelihood=3,
                rationale=(
                    "The report states that the cause is not yet established. Severity 3 "
                    "because an unexplained incident can repeat; likelihood 3 because the "
                    "document itself says the question is open."
                ),
                evidence=(
                    Evidence(
                        document_id=document.document_id,
                        document_title=document.title,
                        page=document.cause_page,
                        quote=document.cause_quote or document.title,
                    ),
                ),
            )
        )
    if not safety_risks:
        skip(
            "safety",
            "no recurring equipment and no incident with an open cause: a single closed "
            "incident is history, not a risk",
        )

    # 5. compliance - a finding that is still open, not the existence of an audit.
    open_findings = [
        document
        for document in documents
        if document.document_type == "audit_report" and document.open_finding
    ]
    for document in open_findings:
        add(
            RiskItem(
                category="compliance",
                nature="risk",
                code="open_audit_finding",
                title=f"Open audit finding in {document.title}",
                severity=3,
                likelihood=3,
                rationale=(
                    f"The audit document is read as leaving a finding open: "
                    f"{document.finding_reason or 'the document states a finding'}. Severity "
                    "3 because an open finding is a known control gap; likelihood 3 because "
                    "the document itself says so, or records the finding and no closure."
                ),
                evidence=(
                    Evidence(
                        document_id=document.document_id,
                        document_title=document.title,
                        page=document.open_finding_page,
                        quote=document.open_finding_quote or document.title,
                    ),
                ),
            )
        )
    if not open_findings:
        skip(
            "open_audit_finding",
            "no audit document states an open finding: audit material alone is not a risk",
        )

    # 6. financial - an amount that is out of line with the rest of the corpus.
    #
    # The presence of a number is not exposure. A contract value far above the median of
    # the values this library states is: it is the one that would hurt if it went wrong.
    values = _facts(documents, "contract_value")
    amounts: list[tuple[float, Fact]] = []
    for fact in values:
        try:
            amounts.append((float(fact.value.split(" ")[0]), fact))
        except (ValueError, IndexError):  # pragma: no cover - values are normalised
            continue
    if len(amounts) >= 3:
        ordered = sorted(amount for amount, _ in amounts)
        median = ordered[len(ordered) // 2]
        for amount, fact in amounts:
            if median > 0 and amount > 2 * median:
                add(
                    RiskItem(
                        category="financial",
                        nature="risk",
                        code="value_outlier",
                        title=f"Contract value {amount:,.0f} is more than twice the median",
                        severity=3,
                        likelihood=2,
                        rationale=(
                            f"The stated value is {amount:,.0f}, more than twice the median of "
                            f"the {len(amounts)} values this library states ({median:,.0f}). "
                            "Severity 3 because concentration in one contract is exposure; "
                            "likelihood 2 because a large value is not itself a loss."
                        ),
                        evidence=(_evidence(fact, titles),),
                        subject=fact.subject,
                    )
                )
    else:
        skip(
            "value_outlier",
            f"{len(amounts)} contract value(s) stated: an outlier needs at least three to "
            "mean anything",
        )

    # 7. contractual - two documents take opposite positions in prose.
    #
    # Bounded on purpose: only sentences that name a subject and carry a phrase from the
    # closed prose vocabulary, only across different documents, and only a handful of pairs
    # per (subject, attribute). The judge abstains rather than guessing, and every
    # abstention is counted into the register's own report so a reader can see what it did
    # not decide.
    prose = [fact for document in documents for fact in document.facts if fact.kind == "prose"]
    positions: dict[tuple[str, str], list[Fact]] = {}
    for claim in prose:
        positions.setdefault((claim.subject.lower(), claim.attribute), []).append(claim)

    judge_ = judge or LexicalJudge()
    judged = contradicted = abstained = 0
    for (_lowered, attribute), positions_group in sorted(positions.items()):
        pairs = [
            (left, right)
            for index, left in enumerate(positions_group)
            for right in positions_group[index + 1 :]
            if left.document_id != right.document_id
        ][:MAX_PROSE_PAIRS]
        prose_evidence: list[Evidence] = []
        for left, right in pairs:
            judged += 1
            verdict = judge_.judge(left.quote, right.quote)
            if verdict.abstained:
                abstained += 1
                continue
            if verdict.label != "contradict":
                continue
            contradicted += 1
            for fact in (left, right):
                entry = _evidence(fact, titles)
                if entry not in prose_evidence:
                    prose_evidence.append(entry)
        if prose_evidence:
            subject = positions_group[0].subject
            readable = attribute.replace("_", " ")
            add(
                RiskItem(
                    category="contractual",
                    nature="risk",
                    code="contradictory_prose",
                    title=(
                        f"Two documents take opposite positions on the {readable} " f"for {subject}"
                    ),
                    severity=4,
                    likelihood=2,
                    rationale=(
                        f"The same {readable} is stated in words rather than "
                        "figures, and the prose judge called the pair contradictory. Severity 4 "
                        "because two positions cannot both be true; likelihood 2 because a "
                        "judged contradiction is less certain than a stated figure that differs, "
                        "and the sentences are quoted for a reader to check."
                    ),
                    evidence=tuple(prose_evidence),
                    subject=subject,
                    discriminator=f"prose:{attribute}",
                )
            )

    if judged == 0:
        skip(
            "contradictory_prose",
            f"{len(prose)} prose claim(s) found across "
            f"{len({fact.document_id for fact in prose})} document(s), but no two documents "
            "took a position on the same subject and attribute, so nothing was judged: prose "
            "contradictions are not detected by this build",
        )
    elif abstained:
        skip(
            "contradictory_prose",
            f"{judged} prose pair(s) judged, {contradicted} contradicted, {abstained} abstained: "
            "an abstention is not a clean pair",
        )

    # 8. coverage - documents that produced nothing the register could read.
    #
    # This is a warning about the register's blind spots, not a contract risk, so it is
    # marked nature="coverage" and read separately from the risks.
    unread = [document for document in documents if not document.facts]
    if unread:
        add(
            RiskItem(
                category="documentary",
                nature="coverage",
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
