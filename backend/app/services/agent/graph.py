"""The graph: understand, plan, retrieve, fuse, verify, risk, gate, generate, quality.

The shape is deliberate. Retrieval is the only step that can be repeated, so it is
the only step inside the loop, and the loop is bounded by the retry budget in the
state rather than by a counter somewhere else. Every branch that is not the happy
path ends at ``abstain``, which records a reason, so no run finishes without
saying either what it answered or why it did not.

The gate is where a human can be asked. It is a no-op unless the risk node marks
the run as needing approval, which keeps the pause a property of the evidence
rather than a mode the caller selects.
"""

from __future__ import annotations

from typing import Any, Protocol

from langgraph.graph import END, StateGraph
from langgraph.types import interrupt

from app.services.agent.nodes import (
    _now_ms,
    _step,
    abstain,
    after_gate,
    after_quality,
    after_verify,
    fuse,
    plan,
    quality,
    rewrite,
    risk,
    understand,
    verify,
)
from app.services.agent.state import AgentConfig, AgentState

#: LangGraph counts every node as a step, and one retry cycle is nine nodes, so the
#: default limit of 25 cuts a run off mid-cycle. The bound that matters is the retry
#: budget in the state; this only has to be big enough not to interfere with it.
RECURSION_LIMIT = 60


class AgentContext(Protocol):
    """The two impure steps, behind an interface a test can replace."""

    def retrieve(self, state: AgentState, queries: list[str]) -> list[dict[str, Any]]: ...

    def generate(self, state: AgentState) -> tuple[list[dict[str, Any]], int, dict[str, Any]]: ...


def retrieve_node(state: AgentState, config: AgentConfig, context: AgentContext) -> dict[str, Any]:
    """Run the plan's queries and collect the candidates.

    The queries are executed by the context, which resolves the caller's permissions
    for itself on every query: a run cannot inherit access from the request that
    started it, and a resumed run cannot inherit access from before a revocation.
    """
    started = _now_ms()
    queries = [str(step.get("query") or "") for step in state.get("plan", []) if step.get("query")]
    if not queries:
        queries = [state.get("normalized") or state.get("question") or ""]
    chunks = context.retrieve(state, queries)
    update = _step(
        state,
        "retrieve",
        f"{len(chunks)} candidates",
        started,
        {"queries": queries, "candidates": len(chunks)},
    )
    update["chunks"] = chunks
    return update


def gate_node(state: AgentState, config: AgentConfig) -> dict[str, Any]:
    """Stop for a human when the evidence says one is needed."""
    started = _now_ms()
    assessment = state.get("risk") or {}
    if state.get("approved") is True:
        # One approval covers the run. Asking again on every retry would make the same
        # human answer the same question repeatedly and read as if the first answer
        # had been ignored.
        update = _step(state, "gate", "already approved", started, {"requires_approval": True})
        update["approved"] = True
        return update
    if not assessment.get("requires_approval"):
        update = _step(state, "gate", "skipped", started, {"requires_approval": False})
        update["approved"] = True
        return update
    decision = interrupt(
        {
            "run_id": state.get("run_id"),
            "question": state.get("question"),
            "risk": assessment,
            "claims": [claim.get("text") for claim in state.get("claims", [])],
        }
    )
    approved = bool(decision.get("approved")) if isinstance(decision, dict) else bool(decision)
    update = _step(
        state,
        "gate",
        "approved" if approved else "denied",
        started,
        {"requires_approval": True, "approved": approved},
    )
    update["approved"] = approved
    if not approved:
        update["abstention"] = "approval_denied"
    return update


def generate_node(state: AgentState, config: AgentConfig, context: AgentContext) -> dict[str, Any]:
    """Compose the answer from the evidence and validate every citation."""
    started = _now_ms()
    claims, rejected, detail = context.generate(state)
    accepted = [claim for claim in claims if claim.get("valid")]
    update = _step(
        state,
        "generate",
        f"{len(accepted)} claims",
        started,
        {"proposed": len(claims), "rejected": rejected, **detail},
    )
    update.update({"claims": claims, "rejected": rejected})
    return update


def build_graph(context: AgentContext, config: AgentConfig, checkpointer: Any = None) -> Any:
    """Wire the state machine. Same graph for a first run and for a resume."""
    graph: StateGraph = StateGraph(AgentState)
    graph.add_node("understand", lambda state: understand(state, config))
    graph.add_node("plan_queries", lambda state: plan(state, config))
    graph.add_node("retrieve", lambda state: retrieve_node(state, config, context))
    graph.add_node("fuse", lambda state: fuse(state, config))
    graph.add_node("verify", lambda state: verify(state, config))
    graph.add_node("rewrite", lambda state: rewrite(state, config))
    graph.add_node("assess_risk", lambda state: risk(state, config))
    graph.add_node("gate", lambda state: gate_node(state, config))
    graph.add_node("generate", lambda state: generate_node(state, config, context))
    graph.add_node("quality_check", lambda state: quality(state, config))
    graph.add_node("abstain", lambda state: abstain(state, config))

    graph.set_entry_point("understand")
    graph.add_edge("understand", "plan_queries")
    graph.add_edge("plan_queries", "retrieve")
    graph.add_edge("retrieve", "fuse")
    graph.add_edge("fuse", "verify")
    graph.add_conditional_edges(
        "verify",
        lambda state: after_verify(state, config),
        {"risk": "assess_risk", "rewrite": "rewrite", "abstain": "abstain"},
    )
    graph.add_edge("rewrite", "retrieve")
    graph.add_edge("assess_risk", "gate")
    graph.add_conditional_edges("gate", after_gate, {"generate": "generate", "abstain": "abstain"})
    graph.add_edge("generate", "quality_check")
    graph.add_conditional_edges(
        "quality_check",
        after_quality,
        {"end": END, "rewrite": "rewrite", "abstain": "abstain"},
    )
    graph.add_edge("abstain", END)
    return graph.compile(checkpointer=checkpointer)
