"""Who a document is about: the direction a letter was sent in, with the phrase behind it.

A supplier letter names two parties, and the first one in the header is usually the
recipient. Reading the first organisation and calling it the subject files a supplier's
penalty against the customer, which is the worst kind of error this system can make: every
sentence it quotes is correct, and the conclusion is wrong.

So direction is read from the markers a letter actually carries - من and إلى, From and To,
"Letter from", and the signature at the end - and the phrase that established it travels
with the fact. A reader can then check the direction as well as the fact.

When no marker establishes a direction, this returns nothing rather than guessing. A silent
default is how the wrong party gets blamed, and a document with no readable direction is
reported as unread instead of being filed against whoever was named first.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.risk.facts import ORGANISATION
from app.services.risk.facts_ar import ARABIC_ORGANISATION


@dataclass(frozen=True)
class Party:
    name: str
    #: The phrase the direction was read from, quoted so the reader can check it.
    phrase: str


@dataclass(frozen=True)
class Direction:
    sender: Party | None
    recipient: Party | None

    @property
    def established(self) -> bool:
        return self.sender is not None


#: (role, pattern). The organisation shape is substituted in, so one pattern covers both
#: scripts. Sender markers come first: a letter says who sent it more often than who it is
#: addressed to, and when both are present the sender is what a fact belongs to.
_ORG = rf"(?P<name>(?:{ORGANISATION.pattern}|{ARABIC_ORGANISATION.pattern}))"

MARKERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # "Letter from Al-Noor Logistics" / "خطاب مورد - النور للخدمات اللوجستية"
    (
        "sender",
        re.compile(rf"(?:letter\s+from|خطاب\s+مورد|خطاب\s+من)\s*[:\-–—]?\s*{_ORG}", re.IGNORECASE),
    ),
    # "From: Al-Noor Logistics" / "من: النور للخدمات اللوجستية"
    ("sender", re.compile(rf"(?:^|\n)\s*(?:from|المرسل|من)\s*[:\-–—]\s*{_ORG}", re.IGNORECASE)),
    # "To: Northwind Industrial Group" / "إلى: مجموعة نورث ويند الصناعية"
    (
        "recipient",
        re.compile(
            rf"(?:^|\n)\s*(?:to|المرسل\s+إليه|إلى|الى|السيد|السادة)\s*[:\-–—]?\s*{_ORG}",
            re.IGNORECASE,
        ),
    ),
)


def _signature(text: str) -> Party | None:
    """The last organisation named, which in a letter is the signature block.

    Only used when a letter marker is present, so an ordinary contract's closing page does
    not become its sender.
    """
    matches = list(ORGANISATION.finditer(text))
    matches += list(ARABIC_ORGANISATION.finditer(text))
    if not matches:
        return None
    last = max(matches, key=lambda match: match.start())
    return Party(name=last.group(0).strip(), phrase=f"signature: {last.group(0).strip()}")


def read_direction(text: str) -> Direction:
    """Read who sent a document and who received it, with the phrase that said so."""
    sender: Party | None = None
    recipient: Party | None = None
    for role, pattern in MARKERS:
        match = pattern.search(text)
        if match is None:
            continue
        party = Party(name=match.group("name").strip(), phrase=match.group(0).strip())
        if role == "sender" and sender is None:
            sender = party
        elif role == "recipient" and recipient is None:
            recipient = party
    if sender is None and recipient is not None:
        # A letter that names only the recipient may still close with a signature. That is
        # the sender, and it is evidence rather than a default.
        sender = _signature(text)
    return Direction(sender=sender, recipient=recipient)
