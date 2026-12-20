"""Supplier profiles, derived from the documents rather than stored.

There is no supplier table and no project table, so nothing here invents one. A profile is
computed from what the organization's documents say: which documents name the supplier,
which contracts are with it and what they state, which incidents involve it, which risks
the register attributes to it, and a timeline of the dates those documents carry.

Everything in a profile is traceable to a document and, for risks, to the sentence behind
them. A profile that cannot say where a line came from is a summary, and summaries are what
this project exists to replace.

Two honest limits, stated here rather than discovered later:

* A supplier exists in this view only if a document names it in a shape the organisation
  pattern recognises. A supplier written in Arabic, or named only in a letterhead image,
  produces no profile, and the response says how many documents produced no supplier at all
  instead of quietly omitting them.
* The register is rebuilt in memory for each profile request. That is cheap for a corpus of
  this size and correct for it; it is not the design for ten thousand documents, and the
  service says so rather than pretending it scales.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date

from app.services.risk.facts import Fact, organisation
from app.services.risk.register import DocumentFacts, RiskItem
from app.services.risk.service import RiskService
from app.services.tenancy.service import Principal


@dataclass
class SupplierProfile:
    name: str
    documents: list[dict] = field(default_factory=list)
    contracts: list[dict] = field(default_factory=list)
    incidents: list[dict] = field(default_factory=list)
    risks: list[dict] = field(default_factory=list)
    timeline: list[dict] = field(default_factory=list)


def _document_line(document: DocumentFacts) -> dict:
    return {
        "document_id": str(document.document_id),
        "title": document.title,
        "document_type": document.document_type,
        "pages": document.page_count,
        "ocr_pages": document.ocr_pages,
    }


def _risk_line(item: RiskItem) -> dict:
    return {
        "key": item.key,
        "code": item.code,
        "nature": item.nature,
        "category": item.category,
        "title": item.title,
        "band": item.band,
        "score": item.score,
        "evidence": [
            {
                "document_id": str(entry.document_id) if entry.document_id else None,
                "document_title": entry.document_title,
                "page": entry.page,
                "quote": entry.quote,
            }
            for entry in item.evidence
        ],
    }


def _dated_facts(document: DocumentFacts) -> list[tuple[date, Fact]]:
    dated: list[tuple[date, Fact]] = []
    for fact in document.facts:
        if fact.kind != "date":
            continue
        try:
            dated.append((date.fromisoformat(fact.value), fact))
        except ValueError:  # pragma: no cover - values are normalised before this point
            continue
    return dated


class ProfileService:
    def __init__(self, risks: RiskService) -> None:
        self.risks = risks

    def _build(self, principal: Principal) -> tuple[dict[str, SupplierProfile], dict]:
        documents = self.risks._documents(principal)  # noqa: SLF001 - same service family
        built = self.risks.build(principal, commit=False)
        register_items = built.register.items

        profiles: dict[str, SupplierProfile] = {}
        documents_by_id: dict[uuid.UUID, DocumentFacts] = {
            document.document_id: document for document in documents
        }
        without_supplier = 0
        for document in documents:
            name = organisation(document.title)
            if name is None:
                # The organisation pattern reads the title; fall back to any organisation
                # named in the facts' sentences, which is where a contract names its party.
                for fact in document.facts:
                    name = organisation(fact.quote)
                    if name:
                        break
            if name is None:
                without_supplier += 1
                continue
            profile = profiles.setdefault(name, SupplierProfile(name=name))
            profile.documents.append(_document_line(document))
            for moment, fact in _dated_facts(document):
                profile.timeline.append(
                    {
                        "date": moment.isoformat(),
                        "attribute": fact.attribute,
                        "document_title": document.title,
                        "quote": fact.quote,
                    }
                )
            if "incident" in document.document_type:
                profile.incidents.append(
                    {
                        "document_id": str(document.document_id),
                        "title": document.title,
                        "equipment": list(document.equipment),
                        "cause_unresolved": document.unresolved_cause,
                    }
                )
            for fact in document.facts:
                if fact.attribute != "contract_value":
                    continue
                profile.contracts.append(
                    {
                        "document_id": str(document.document_id),
                        "document_title": document.title,
                        "subject": fact.subject,
                        "value": fact.value,
                        "quote": fact.quote,
                        "page": fact.page,
                    }
                )

        for item in register_items:
            touched: set[str] = set()
            if item.subject:
                touched.add(item.subject.lower())
            for entry in item.evidence:
                source = documents_by_id.get(entry.document_id) if entry.document_id else None
                if source is not None:
                    touched.add(source.title.lower())
            for profile in profiles.values():
                if profile.name.lower() in touched or any(
                    profile.name.lower() in title for title in touched
                ):
                    profile.risks.append(_risk_line(item))

        for profile in profiles.values():
            profile.timeline.sort(key=lambda row: row["date"])

        summary = {
            "documents": len(documents),
            "suppliers": len(profiles),
            "documents_without_supplier": without_supplier,
        }
        return profiles, summary

    def list(self, principal: Principal) -> tuple[list[dict], dict]:
        profiles, summary = self._build(principal)
        rows = [
            {
                "name": profile.name,
                "documents": len(profile.documents),
                "contracts": len(profile.contracts),
                "incidents": len(profile.incidents),
                "risks": len(profile.risks),
                "highest_score": max((risk["score"] for risk in profile.risks), default=0),
            }
            for profile in sorted(profiles.values(), key=lambda item: item.name)
        ]
        return rows, summary

    def get(self, principal: Principal, name: str) -> dict | None:
        profiles, summary = self._build(principal)
        for profile_name, profile in profiles.items():
            if profile_name.lower() == name.lower():
                return {
                    "name": profile.name,
                    "documents": profile.documents,
                    "contracts": profile.contracts,
                    "incidents": profile.incidents,
                    "risks": profile.risks,
                    "timeline": profile.timeline,
                    "corpus": summary,
                }
        return None
