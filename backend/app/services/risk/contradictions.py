"""Contradictions: two documents stating different values for the same thing.

The rule is narrow on purpose. Two facts contradict when they are about the same
subject, the same attribute and the same kind of value, they come from different
documents, and the normalised values differ. Anything else is not a contradiction and
is not reported:

* two different values in one document is a drafting problem, not a cross-document
  conflict, and it is left to the reviewer rather than guessed at;
* two subjects that look similar are not merged - merging is a separate, reversible
  operation on the graph, and doing it silently here would invent a conflict;
* prose is not compared at all. "The shipment was late" against "the shipment arrived on
  time" needs an inference model, which this build does not have. Saying so is part of
  the result: the API reports how many facts were compared and which kinds were read.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from app.services.risk.facts import Fact

#: Which attributes matter most when they disagree. A contract stating two penalties is
#: a commercial problem; two delivery windows is an operational one.
SEVERITY: dict[str, str] = {
    "penalty": "high",
    "contract_value": "high",
    "expiry_date": "high",
    "effective_date": "medium",
    "payment_terms": "medium",
    "delivery_window": "medium",
    "quantity": "low",
    "notice_period": "low",
}


@dataclass(frozen=True)
class Contradiction:
    subject: str
    attribute: str
    kind: str
    severity: str
    left: Fact
    right: Fact

    @property
    def key(self) -> str:
        """Stable identity: the same pair of values always produces the same key."""
        return "|".join(
            [
                self.subject.lower(),
                self.attribute,
                self.kind,
                self.left.value,
                self.right.value,
            ]
        )


def find_contradictions(facts: list[Fact]) -> list[Contradiction]:
    """Every pair of facts that disagree, in a deterministic order."""
    grouped: dict[tuple[str, str, str], list[Fact]] = defaultdict(list)
    for fact in facts:
        grouped[(fact.subject.lower(), fact.attribute, fact.kind)].append(fact)

    found: list[Contradiction] = []
    for (_subject, attribute, kind), items in sorted(grouped.items()):
        ordered = sorted(items, key=lambda fact: (fact.value, fact.quote, str(fact.document_id)))
        for index, left in enumerate(ordered):
            for right in ordered[index + 1 :]:
                if left.value == right.value:
                    continue
                if left.document_id is not None and left.document_id == right.document_id:
                    continue
                found.append(
                    Contradiction(
                        subject=left.subject,
                        attribute=attribute,
                        kind=kind,
                        severity=SEVERITY.get(attribute, "medium"),
                        left=left,
                        right=right,
                    )
                )
    found.sort(key=lambda item: (item.severity, item.subject.lower(), item.attribute, item.key))
    return found


def coverage(facts: list[Fact]) -> dict[str, int]:
    """What was actually compared, so a report can say what it did not look at."""
    counts: dict[str, int] = defaultdict(int)
    for fact in facts:
        counts[fact.kind] += 1
    return dict(sorted(counts.items()))
