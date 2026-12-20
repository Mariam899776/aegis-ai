"""Say so when the evidence disagrees with itself.

The composer is extractive: it stitches verified sentences into an answer. That is what makes
every claim checkable, and it is also how an answer can mislead while every sentence in it is
true. The screenshot that prompted this module read:

    The penalty for late delivery is 2% of the monthly contract value ... 4.2 Delivery
    penalties The penalty for late delivery is 1.5% ... Finding 1 The delivery penalty applied
    to Al-Noor Logistics was calculated at 1.5% ... which does not match the rate stated in
    the contract.

Three true sentences, one misleading paragraph: a reader skimming takes 2% and never reaches
the sentence that says the figure was misapplied. The register already knew the documents
disagree. The answer did not.

So this is a composition rule, not a model: find the figures the accepted claims state, and
when two claims state different values of the same kind, put a sentence saying so at the front
of the answer. A notice nobody reads because it is in a side panel is not a notice.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

#: Kinds of figure the notice compares. Money is compared per currency, percentages as
#: percentages, and days as durations; anything else is left alone rather than guessed at.
PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*%")
MONEY = re.compile(r"\b(EGP|USD|EUR)\s?([\d,]+(?:\.\d{1,2})?)")
DAYS = re.compile(r"\b(\d{1,3})\s+(?:calendar\s+|business\s+)?days\b", re.IGNORECASE)


@dataclass(frozen=True)
class Figure:
    kind: str
    value: str
    display: str
    document_title: str
    quote: str


def figures(claims: list[dict[str, Any]]) -> list[Figure]:
    """The first figure of each kind in each claim.

    Only the first: a sentence that states a rate and then a cap ("2%, capped at 15%") is one
    statement about a rate, and comparing the cap against another document's rate would report
    a disagreement that does not exist. This was wrong in the first version, and the live run
    showed it: the notice read "1.5%; 15%; 2%", with two of those three from one contract.
    """
    found: list[Figure] = []
    for claim in claims:
        text = str(claim.get("text") or claim.get("quote") or "")
        title = str(claim.get("document_title") or "")
        for match in list(PERCENT.finditer(text))[:1]:
            found.append(Figure("percent", match.group(1), f"{match.group(1)}%", title, text))
        for match in list(MONEY.finditer(text))[:1]:
            amount = match.group(2).replace(",", "")
            # Grouped by currency: EGP 4,850,000 and USD 300,000 are different amounts of
            # different money, not two statements about one figure.
            found.append(Figure(f"money:{match.group(1)}", amount, match.group(0), title, text))
        for match in list(DAYS.finditer(text))[:1]:
            found.append(Figure("days", match.group(1), match.group(0), title, text))
    return found


def disagreement_notice(claims: list[dict[str, Any]]) -> str | None:
    """A sentence naming the disagreement, or None when the evidence agrees.

    It compares values of the same kind only, and only across different documents: two
    sentences from one document stating different figures is a document problem the register
    reports, not a disagreement between sources.
    """
    found = figures(claims)
    by_kind: dict[str, list[Figure]] = {}
    for figure in found:
        by_kind.setdefault(figure.kind, []).append(figure)

    for kind, group in by_kind.items():
        distinct = {figure.value for figure in group}
        if len(distinct) < 2:
            continue
        documents = {figure.document_title for figure in group if figure.document_title}
        if len(documents) < 2:
            continue
        ordered = sorted(group, key=lambda figure: (figure.value, figure.document_title))
        shown: list[str] = []
        seen_values: set[str] = set()
        for figure in ordered:
            if figure.value in seen_values:
                continue
            seen_values.add(figure.value)
            shown.append(
                f"{figure.display}"
                + (f" ({figure.document_title})" if figure.document_title else "")
            )
        label = {
            "percent": "rate",
            "days": "duration",
        }.get(kind, "amount" if kind.startswith("money:") else kind)
        return (
            f"The documents disagree on the {label}: "
            + "; ".join(shown)
            + ". Each is quoted below, and the register reports the contradiction."
        )
    return None


#: A heading that leaked into a claim's text, the way the source wrote it: "4.2 Delivery
#: penalties The penalty for late delivery is 1.5% ...". The heading belongs in the citation,
#: not in the answer sentence.
LEADING_HEADING = re.compile(r"^\d+(?:\.\d+)*\.?\s+[A-Z][^.]{2,60}?\s+(?=[A-Z])")


def clean_claim_text(text: str) -> str:
    """A claim without a heading glued to its front."""
    stripped = LEADING_HEADING.sub("", text.strip(), count=1)
    return stripped or text.strip()


#: The kinds of figure a question asks for. A question that asks for an amount wants a rate or
#: a sum; a passage that defines a term or describes a process does not answer it, however
#: close it sits in the index. Ranking such a passage as a supporting claim is the error that
#: looks most like a correct answer, because it renders exactly like the good ones.
FIGURE_ANSWERS: dict[str, tuple[re.Pattern[str], ...]] = {
    "amount": (PERCENT, MONEY),
}


def supports_question(text: str, intent: str) -> bool:
    """Whether a passage answers a question of this shape.

    Only figure questions are filtered: for an amount question a claim has to state a rate or
    a sum. Everything else passes, because "does this sentence answer that question" is not a
    judgement this layer can make honestly without a model.
    """
    patterns = FIGURE_ANSWERS.get(intent or "")
    if not patterns:
        return True
    return any(pattern.search(text) for pattern in patterns)


def compose_answer(claims: list[dict[str, Any]]) -> str | None:
    """The answer prose: the disagreement when there is one, otherwise the best sentence.

    Not a stitched paragraph. The evidence is rendered beside the answer as cards with their
    own pages and quotes, so repeating every passage in the prose made the answer a passage
    dump followed by the same passages again.

    When the documents disagree the prose stops at the notice. Appending the highest-scoring
    sentence after announcing a disagreement silently picked a side: the answer said the
    sources disagree and then stated one of the two figures as the conclusion. The cards carry
    both positions, which is the only answer the evidence supports.
    """
    if not claims:
        return None
    notice = disagreement_notice(claims)
    if notice is not None:
        return notice
    ordered = sorted(claims, key=lambda claim: float(claim.get("score") or 0.0), reverse=True)
    return clean_claim_text(str(ordered[0].get("text") or ordered[0].get("quote") or ""))
