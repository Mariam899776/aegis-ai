"""What a run carries between nodes.

Everything in the state is JSON-serialisable on purpose. A checkpoint is written
after every node and a run has to be resumable from it, in another process, after
a restart. That rules out sessions, ORM rows and the principal object: the state
holds the user and organization ids, and each node that touches data re-resolves
permissions for them instead of trusting a snapshot taken at the start.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TypedDict


class Step(TypedDict, total=False):
    """One node's contribution to the trace: what it did, and why."""

    node: str
    decision: str
    duration_ms: float
    detail: dict[str, Any]


class ChunkRef(TypedDict, total=False):
    """A retrieved chunk, reduced to what later nodes and the UI need."""

    chunk_id: str
    document_id: str
    document_title: str
    page_from: int
    page_to: int
    score: float
    content: str
    section_path: list[str]


class PlanStep(TypedDict, total=False):
    query: str
    why: str


class ClaimRef(TypedDict, total=False):
    text: str
    quote: str
    chunk_id: str
    document_id: str
    page: int
    page_to: int
    section_path: list[str]
    score: float
    valid: bool
    reason: str | None


class AgentState(TypedDict, total=False):
    run_id: str
    organization_id: str
    user_id: str
    question: str
    normalized: str
    intent: str
    plan: list[PlanStep]
    rewrites: list[str]
    retries: int
    chunks: list[ChunkRef]
    relevance: float | None
    verdict: str
    claims: list[ClaimRef]
    rejected: int
    abstention: str | None
    risk: dict[str, Any]
    quality: str
    approved: bool
    trace: list[Step]
    started_at: float
    latency_budget_ms: int
    elapsed_ms: float
    budget_exceeded: bool


@dataclass(frozen=True)
class AgentConfig:
    """The knobs a run is held to. Immutable so a node cannot widen its own budget."""

    max_retries: int = 2
    latency_budget_ms: int = 20000
    relevance_floor: float = 0.55
    top_k: int = 12
    answer_max_claims: int = 3
    min_coverage: float = 0.34

    @classmethod
    def from_settings(cls, settings: Any) -> AgentConfig:
        return cls(
            max_retries=settings.agent_max_retries,
            latency_budget_ms=settings.agent_latency_budget_ms,
            relevance_floor=settings.agent_relevance_floor,
            top_k=settings.agent_top_k,
            answer_max_claims=settings.answer_max_claims,
            min_coverage=settings.answer_min_coverage,
        )
