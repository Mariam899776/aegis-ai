"""The agent loop: bounded, authorized, resumable, and readable from its trace.

The properties under test are the ones the milestone promises, and each one is
written so that it fails if the property is removed rather than only passing when
it is present.
"""

from __future__ import annotations

import time
import uuid
from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.services.agent.graph import RECURSION_LIMIT, build_graph
from app.services.agent.nodes import (
    abstain,
    after_quality,
    after_verify,
    fuse,
    plan,
    quality,
    understand,
    verify,
)
from app.services.agent.state import AgentConfig

pytestmark = pytest.mark.unit

CHUNK = {
    "chunk_id": "c1",
    "document_id": "d1",
    "document_title": "Contract NW-C-2025-014",
    "page_from": 1,
    "page_to": 1,
    "score": 0.90,
    "content": "Northwind Industrial Group supplies packaging under the contract.",
    "section_path": ["1"],
}


class FakeContext:
    """A context with no database: retrieval returns what the test says it returns."""

    def __init__(self, chunks: list[dict[str, Any]], claims: list[dict[str, Any]] | None = None):
        self.chunks = chunks
        self.claims = (
            claims if claims is not None else [{"text": "an answer", "quote": "q", "valid": True}]
        )
        self.retrieval_calls = 0
        self.queries: list[str] = []

    def retrieve(self, state: dict[str, Any], queries: list[str]) -> list[dict[str, Any]]:
        self.retrieval_calls += 1
        self.queries.extend(queries)
        return list(self.chunks)

    def generate(self, state: dict[str, Any]) -> tuple[list[dict[str, Any]], int, dict[str, Any]]:
        return list(self.claims), 0, {"coverage": 0.5}


def _state(
    question: str = "Which supplier transports the goods?", budget: int = 20000
) -> dict[str, Any]:
    return {
        "run_id": "run-1",
        "organization_id": "org-1",
        "user_id": "user-1",
        "question": question,
        "retries": 0,
        "rewrites": [],
        "chunks": [],
        "claims": [],
        "trace": [],
        "latency_budget_ms": budget,
        "started_at": time.time() * 1000.0,
    }


def run_graph(
    context: FakeContext,
    state: dict[str, Any],
    config: AgentConfig | None = None,
    checkpointer=None,
):
    graph = build_graph(context, config or AgentConfig(), checkpointer=checkpointer)
    thread = {
        "configurable": {"thread_id": f"t-{uuid.uuid4()}"},
        "recursion_limit": RECURSION_LIMIT,
    }
    values = graph.invoke(state, thread)
    return graph, thread, values


# --------------------------------------------------------------- pure nodes


def test_understand_is_a_pure_function_of_the_question() -> None:
    config = AgentConfig()
    state = _state("What is the penalty for late delivery?")
    first = understand(state, config)
    second = understand(dict(state), config)
    assert first["intent"] == second["intent"] == "amount"
    assert first["normalized"] == second["normalized"]
    assert first["trace"][0]["decision"] == second["trace"][0]["decision"]


def test_plan_adds_an_identifier_query_only_when_there_is_an_identifier() -> None:
    config = AgentConfig()
    plain = plan(_state("Which supplier transports the goods?"), config)
    assert [step["query"] for step in plain["plan"]] == ["Which supplier transports the goods?"]
    with_id = plan(_state("What did report INC-2025-023 find?"), config)
    assert len(with_id["plan"]) == 2
    assert with_id["plan"][1]["query"] == "INC-2025-023"


def test_fuse_keeps_the_best_score_per_chunk_and_breaks_ties_the_same_way() -> None:
    config = AgentConfig()
    chunks = [
        {**CHUNK, "chunk_id": "b", "score": 0.5},
        {**CHUNK, "chunk_id": "a", "score": 0.5},
        {**CHUNK, "chunk_id": "b", "score": 0.9},
    ]
    first = fuse({"chunks": chunks, "trace": [], "started_at": time.time() * 1000}, config)
    second = fuse(
        {"chunks": list(reversed(chunks)), "trace": [], "started_at": time.time() * 1000}, config
    )
    assert [chunk["chunk_id"] for chunk in first["chunks"]] == ["b", "a"]
    assert [chunk["chunk_id"] for chunk in second["chunks"]] == ["b", "a"]


def test_verify_reads_the_floor_and_nothing_else() -> None:
    config = AgentConfig(relevance_floor=0.55)
    state = {"chunks": [{**CHUNK, "score": 0.54}], "trace": [], "started_at": time.time() * 1000}
    assert verify(state, config)["verdict"] == "weak"
    state = {"chunks": [{**CHUNK, "score": 0.56}], "trace": [], "started_at": time.time() * 1000}
    assert verify(state, config)["verdict"] == "relevant"
    state = {"chunks": [], "trace": [], "started_at": time.time() * 1000}
    assert verify(state, config)["verdict"] == "none"


def test_quality_retries_only_while_the_budget_holds_then_abstains() -> None:
    config = AgentConfig(max_retries=2)
    base = {"claims": [], "rejected": 2, "trace": [], "started_at": time.time() * 1000}
    assert quality({**base, "retries": 0}, config)["quality"] == "retry"
    assert quality({**base, "retries": 1}, config)["quality"] == "retry"
    assert quality({**base, "retries": 2}, config)["quality"] == "abstain"


def test_abstain_names_the_reason_from_the_state_alone() -> None:
    config = AgentConfig(max_retries=2)
    base = {"trace": [], "started_at": time.time() * 1000}
    assert abstain({**base, "retries": 2}, config)["abstention"] == "evidence_exhausted"
    assert abstain({**base, "verdict": "none"}, config)["abstention"] == "no_evidence"
    assert abstain({**base, "budget_exceeded": True}, config)["abstention"] == "latency_budget"


def test_after_verify_routes_on_the_verdict_and_the_budget() -> None:
    assert after_verify({"verdict": "relevant"}, AgentConfig()) == "risk"
    assert after_verify({"verdict": "weak", "retries": 0}, AgentConfig(max_retries=2)) == "rewrite"
    assert (
        after_verify({"verdict": "relevant", "budget_exceeded": True}, AgentConfig()) == "abstain"
    )
    assert after_verify({"verdict": "weak", "retries": 2}, AgentConfig(max_retries=2)) == "abstain"
    assert after_quality({"quality": "accepted"}) == "end"
    assert after_quality({"quality": "retry"}) == "rewrite"
    assert after_quality({"quality": "abstain"}) == "abstain"


# --------------------------------------------------------------- the graph


def test_a_good_run_answers_and_records_every_node() -> None:
    context = FakeContext([CHUNK])
    _, _, values = run_graph(context, _state())
    assert values["quality"] == "accepted"
    assert values.get("abstention") is None
    nodes = [step["node"] for step in values["trace"]]
    assert nodes == [
        "understand",
        "plan_queries",
        "retrieve",
        "fuse",
        "verify",
        "assess_risk",
        "gate",
        "generate",
        "quality_check",
    ]
    assert all(step["duration_ms"] >= 0 for step in values["trace"])


def test_weak_evidence_is_retried_exactly_to_the_bound_and_then_abstains() -> None:
    """The retry bound is a promise: two rewrites, three retrievals, one abstention."""
    context = FakeContext([{**CHUNK, "score": 0.10}], claims=[])
    config = AgentConfig(max_retries=2)
    _, _, values = run_graph(context, _state(), config)
    assert values["retries"] == 2
    assert context.retrieval_calls == 3
    # The run leaves the loop through the conditional edge, so there is no quality
    # decision to read: the abstention is the outcome.
    assert values.get("quality") is None
    assert values["abstention"] == "evidence_exhausted"
    assert [step["node"] for step in values["trace"]].count("rewrite") == 2


def test_no_evidence_at_all_abstains_without_inventing_any() -> None:
    context = FakeContext([], claims=[])
    _, _, values = run_graph(context, _state(), AgentConfig(max_retries=1))
    assert values["abstention"] == "no_evidence"
    assert values["claims"] == []
    assert context.retrieval_calls == 2


def test_a_run_that_passes_its_latency_budget_abstains_instead_of_finishing_late() -> None:
    context = FakeContext([CHUNK])
    _, _, values = run_graph(context, _state(budget=0), AgentConfig())
    assert values["abstention"] == "latency_budget"
    assert values.get("quality") in (None, "abstain")


def test_an_amount_question_on_one_document_waits_for_a_human_and_then_answers() -> None:
    context = FakeContext([CHUNK])
    graph, thread, paused = run_graph(
        context, _state("What is the penalty for late delivery?"), checkpointer=MemorySaver()
    )
    assert paused["risk"]["requires_approval"] is True
    assert graph.get_state(thread).next == ("gate",)
    resumed = graph.invoke(Command(resume={"approved": True}), thread)
    assert resumed["quality"] == "accepted"
    assert resumed["approved"] is True


def test_a_denied_approval_abstains_and_says_so() -> None:
    context = FakeContext([CHUNK])
    graph, thread, _ = run_graph(
        context, _state("What is the penalty for late delivery?"), checkpointer=MemorySaver()
    )
    resumed = graph.invoke(Command(resume={"approved": False}), thread)
    assert resumed["abstention"] == "approval_denied"
    assert resumed["claims"] == []


def test_one_approval_covers_the_rest_of_the_run() -> None:
    """A retry must not ask the same human the same question again."""
    context = FakeContext([CHUNK], claims=[])
    graph, thread, _ = run_graph(
        context,
        _state("What is the penalty for late delivery?"),
        AgentConfig(max_retries=1),
        checkpointer=MemorySaver(),
    )
    resumed = graph.invoke(Command(resume={"approved": True}), thread)
    gates = [step for step in resumed["trace"] if step["node"] == "gate"]
    assert gates[0]["decision"] == "approved"
    assert all(step["decision"] != "approved" for step in gates[1:])
    assert resumed["retries"] == 1
    assert resumed["abstention"] == "evidence_exhausted"
