"""The nodes of the agent graph.

The rule this file follows: a node that only looks at the state is a pure function
of it, and every node records what it decided in the trace. Purity is not
decoration - it is what lets a run be replayed from its trace and what lets the
tests assert a decision without a database.

Two nodes are not pure, and they are the only two: ``retrieve`` asks the retrieval
service, and ``generate`` composes and validates against stored pages. Both resolve
permissions for themselves, so a resumed run cannot inherit an access decision
taken before a permission changed.
"""

from __future__ import annotations

import re
import time
from typing import Any

from app.services.agent.state import AgentConfig, AgentState, ChunkRef, Step
from app.services.answering.text import terms

#: Question shapes this pipeline recognises. The intent decides nothing about
#: access; it decides how the answer is judged and whether a human has to approve.
INTENTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("amount", ("penalty", "fine", "cost", "price", "value", "egp", "usd", "how much", "fee")),
    ("date", ("when", "deadline", "date", "expiry", "expires", "valid until")),
    ("who", ("who", "which supplier", "which company", "responsible")),
    ("count", ("how many", "how often", "number of")),
    ("reason", ("why", "cause", "reason", "because")),
    ("definition", ("what is", "what are", "define", "meaning of")),
)

IDENTIFIER = re.compile(r"\b([A-Z]{2,4}(?:-[A-Z])?-\d{2,4}(?:-\d{2,4})?)\b")


def _now_ms() -> float:
    return time.time() * 1000.0


def _step(
    state: AgentState,
    node: str,
    decision: str,
    started: float,
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the state update a node returns: the trace plus the elapsed time."""
    elapsed_raw = _now_ms() - float(state.get("started_at") or _now_ms())
    elapsed = round(elapsed_raw, 1)
    step: Step = {
        "node": node,
        "decision": decision,
        "duration_ms": round(_now_ms() - started, 1),
        "detail": detail or {},
    }
    return {
        "trace": [*state.get("trace", []), step],
        "elapsed_ms": elapsed,
        # Compared before rounding: a budget of zero has to mean zero, and a rounded
        # 0.0 would read as "inside the budget".
        "budget_exceeded": bool(state.get("budget_exceeded")) or elapsed_raw > _budget(state),
    }


def _budget(state: AgentState) -> float:
    """The run's budget in milliseconds. Zero means zero, not "unlimited"."""
    value = state.get("latency_budget_ms")
    return float("inf") if value is None else float(value)


# ------------------------------------------------------------------ pure nodes


def understand(state: AgentState, config: AgentConfig) -> dict[str, Any]:
    """Normalise the question and name its shape.

    Deterministic on purpose: the same question always yields the same intent, so a
    stored trace can be read as a decision rather than as a guess.
    """
    started = _now_ms()
    question = (state.get("question") or "").strip()
    normalized = " ".join(question.split())
    lowered = normalized.lower()
    intent = "general"
    for name, markers in INTENTS:
        if any(marker in lowered for marker in markers):
            intent = name
            break
    identifiers = IDENTIFIER.findall(normalized)
    update = _step(
        state,
        "understand",
        intent,
        started,
        {"characters": len(normalized), "identifiers": identifiers},
    )
    update.update({"normalized": normalized, "intent": intent})
    return update


def plan(state: AgentState, config: AgentConfig) -> dict[str, Any]:
    """Turn the question into one to three sub-queries.

    A single query for a plain question; a second, identifier-focused query when the
    question names one, because an identifier is what retrieval misses first.
    """
    started = _now_ms()
    question = state.get("normalized") or state.get("question") or ""
    steps = [{"query": question, "why": "the question as asked"}]
    identifiers = IDENTIFIER.findall(question)
    if identifiers:
        steps.append(
            {
                "query": " ".join(identifiers),
                "why": "the identifiers on their own, which keyword search matches best",
            }
        )
    update = _step(state, "plan_queries", f"{len(steps)} queries", started, {"queries": steps})
    update["plan"] = steps
    return update


def fuse(state: AgentState, config: AgentConfig) -> dict[str, Any]:
    """Merge the retrieved chunks: one row per chunk, best score wins, capped.

    Pure: the same candidate list always fuses to the same order, ties broken by
    chunk id so two runs of the same question agree.
    """
    started = _now_ms()
    best: dict[str, ChunkRef] = {}
    for chunk in state.get("chunks", []):
        key = str(chunk.get("chunk_id"))
        current = best.get(key)
        if current is None or float(chunk.get("score") or 0) > float(current.get("score") or 0):
            best[key] = chunk
    ordered = sorted(
        best.values(),
        key=lambda chunk: (-float(chunk.get("score") or 0), str(chunk.get("chunk_id"))),
    )[: config.top_k]
    update = _step(
        state,
        "fuse",
        f"{len(ordered)} chunks",
        started,
        {"candidates": len(state.get("chunks", [])), "kept": len(ordered)},
    )
    update["chunks"] = ordered
    return update


def verify(state: AgentState, config: AgentConfig) -> dict[str, Any]:
    """Is the evidence good enough to answer from?

    ``relevant`` above the floor, ``weak`` when something came back but below it,
    ``none`` when nothing came back. The floor is a setting, not a judgement made
    here, so the same evidence always gets the same verdict.
    """
    started = _now_ms()
    chunks = state.get("chunks", [])
    top = max((float(chunk.get("score") or 0) for chunk in chunks), default=0.0)
    if not chunks:
        verdict = "none"
    elif top >= config.relevance_floor:
        verdict = "relevant"
    else:
        verdict = "weak"
    update = _step(state, "verify", verdict, started, {"top_score": round(top, 4)})
    update.update({"verdict": verdict, "relevance": round(top, 4)})
    return update


def rewrite(state: AgentState, config: AgentConfig) -> dict[str, Any]:
    """Rewrite the query using the vocabulary of what came back, and count the try.

    Deterministic: the rewritten query is the question's own terms plus the two most
    frequent distinctive terms from the best chunk that the question did not already
    contain. No model, so the same evidence rewrites the same way every time.
    """
    started = _now_ms()
    retries = int(state.get("retries") or 0)
    question = state.get("normalized") or state.get("question") or ""
    question_terms = terms(question)
    chunks = state.get("chunks", [])
    additions: list[str] = []
    if chunks:
        seen: dict[str, int] = {}
        for word in terms(str(chunks[0].get("content") or "")):
            if word in question_terms or len(word) < 4:
                continue
            seen[word] = seen.get(word, 0) + 1
        additions = [word for word, _ in sorted(seen.items(), key=lambda kv: (-kv[1], kv[0]))[:2]]
    query = " ".join([question, *additions]).strip() or question
    retries += 1
    update = _step(
        state,
        "rewrite",
        f"retry {retries}",
        started,
        {"query": query, "added_terms": additions, "retries": retries},
    )
    update.update(
        {
            "retries": retries,
            "rewrites": [*state.get("rewrites", []), query],
            "plan": [{"query": query, "why": "rewritten after weak evidence"}],
            "chunks": [],
        }
    )
    return update


def risk(state: AgentState, config: AgentConfig) -> dict[str, Any]:
    """Score how strong the evidence behind this answer is.

    This is the hook Milestone 9 extends into document risk. What it does here is
    narrow and stated: it counts the distinct documents behind the evidence, flags a
    single-document answer, and asks for human approval when a question about money
    rests on one document.
    """
    started = _now_ms()
    chunks = state.get("chunks", [])
    documents = {str(chunk.get("document_id")) for chunk in chunks}
    top = float(state.get("relevance") or 0.0)
    flags: list[str] = []
    if len(documents) == 1:
        flags.append("single_document")
    if top < config.relevance_floor + 0.05:
        flags.append("thin_evidence")
    intent = state.get("intent") or "general"
    requires_approval = intent == "amount" and "single_document" in flags
    level = "low" if not flags else ("high" if len(flags) > 1 else "medium")
    assessment = {
        "level": level,
        "flags": flags,
        "documents": len(documents),
        "top_score": round(top, 4),
        "requires_approval": requires_approval,
        "reason": (
            "a question about an amount rests on a single document"
            if requires_approval
            else "no approval needed for this evidence"
        ),
    }
    update = _step(state, "assess_risk", level, started, assessment)
    update["risk"] = assessment
    return update


def quality(state: AgentState, config: AgentConfig) -> dict[str, Any]:
    """Accept, retry or abstain - the one place that decides the run is over.

    Accepting needs at least one validated claim. Retrying is allowed only while the
    retry budget holds. Anything else abstains, so a run never ends without saying
    which of the two it did.
    """
    started = _now_ms()
    accepted = [claim for claim in state.get("claims", []) if claim.get("valid")]
    retries = int(state.get("retries") or 0)
    if accepted:
        decision = "accepted"
    elif retries < config.max_retries and not state.get("budget_exceeded"):
        decision = "retry"
    else:
        decision = "abstain"
    update = _step(
        state,
        "quality_check",
        decision,
        started,
        {"accepted": len(accepted), "rejected": state.get("rejected", 0), "retries": retries},
    )
    update["quality"] = decision
    return update


def abstain(state: AgentState, config: AgentConfig) -> dict[str, Any]:
    """Name why the run is not answering, from the state alone."""
    started = _now_ms()
    if state.get("abstention"):
        reason = str(state["abstention"])
    elif state.get("budget_exceeded"):
        reason = "latency_budget"
    elif state.get("verdict") == "none":
        reason = "no_evidence"
    elif int(state.get("retries") or 0) >= config.max_retries:
        reason = "evidence_exhausted"
    else:
        reason = "insufficient_support"
    update = _step(state, "abstain", reason, started, {"retries": state.get("retries", 0)})
    update["abstention"] = reason
    return update


# ------------------------------------------------------------------ routers


def after_verify(state: AgentState, config: AgentConfig) -> str:
    """Where the run goes once the evidence has been judged.

    The retry bound lives here as well as in ``quality``: weak evidence that has used
    its retries abstains instead of rewriting again, which is what stops the loop.
    """
    if state.get("budget_exceeded"):
        return "abstain"
    if state.get("verdict") == "relevant":
        return "risk"
    if int(state.get("retries") or 0) < config.max_retries:
        return "rewrite"
    return "abstain"


def after_gate(state: AgentState) -> str:
    return "generate" if state.get("approved") else "abstain"


def after_quality(state: AgentState) -> str:
    decision = state.get("quality")
    if decision == "accepted":
        return "end"
    if decision == "retry":
        return "rewrite"
    return "abstain"
