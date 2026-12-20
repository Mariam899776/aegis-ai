"""Agent runs against the database: stored, resumable, authorized, tenant-scoped.

These tests use the real runner, which means the real PostgreSQL checkpointer: a run
paused for approval is resumed by a second runner with its own connection, which is
the property the milestone claims and the one that would silently rot if the state
lived only in memory.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import DeploymentMode
from app.core.errors import ForbiddenError, NotFoundError
from app.db.models import AgentRun, Membership, User
from app.db.models.enums import AgentRunStatus
from app.services.agent.runner import AgentRunner, DatabaseContext
from app.services.agent.state import AgentConfig
from app.services.tenancy.service import TenancyService
from tests.conftest import TEST_DB_URL, make_settings, requires_db

pytestmark = [pytest.mark.integration, requires_db]

CHUNK = {
    # Real ids: the generate step resolves them to rows, so a placeholder string is not
    # good enough to exercise the code path that matters.
    "chunk_id": "11111111-1111-4111-8111-111111111111",
    "document_id": "22222222-2222-4222-8222-222222222222",
    "document_title": "Contract NW-C-2025-014",
    "page_from": 1,
    "page_to": 1,
    "score": 0.90,
    "content": "Northwind Industrial Group supplies packaging under the contract.",
    "section_path": ["1"],
}


class FakeContext:
    def __init__(
        self, chunks: list[dict[str, Any]] | None = None, claims: list[dict[str, Any]] | None = None
    ):
        self.chunks = [CHUNK] if chunks is None else chunks
        self.claims = (
            claims if claims is not None else [{"text": "an answer", "quote": "q", "valid": True}]
        )

    def retrieve(self, state: dict[str, Any], queries: list[str]) -> list[dict[str, Any]]:
        return list(self.chunks)

    def generate(self, state: dict[str, Any]) -> tuple[list[dict[str, Any]], int, dict[str, Any]]:
        return list(self.claims), 0, {"coverage": 0.5}


def agent_settings(tmp_path):
    return make_settings(
        db={"url": TEST_DB_URL},  # type: ignore[arg-type]
        storage_root=str(tmp_path / "storage"),
        deployment_mode=DeploymentMode.DEMO,
        agent_max_retries=2,
        agent_latency_budget_ms=20000,
        agent_relevance_floor=0.55,
    )


def principal_for(db: Session, settings, email: str):
    """The principal a request would build, resolved from the database."""
    user = db.execute(select(User).where(User.email == email)).scalar_one()
    membership = db.execute(select(Membership).where(Membership.user_id == user.id)).scalar_one()
    return TenancyService(db, settings).principal_for(membership.organization_id, user.id)


def test_a_run_is_stored_with_its_trace_and_answer(
    api, register_org, db: Session, tmp_path
) -> None:
    settings = agent_settings(tmp_path)
    owner = register_org()
    principal = principal_for(db, settings, owner["email"])

    runner = AgentRunner(db, settings, context=FakeContext())
    run = runner.start(principal, "Which supplier transports the finished goods?")

    assert run.status is AgentRunStatus.ANSWERED
    assert run.answer_text == "an answer"
    assert [step["node"] for step in run.trace][0] == "understand"
    assert run.trace[-1]["node"] == "quality_check"
    assert run.latency_ms is not None and run.latency_ms >= 0
    stored = db.get(AgentRun, run.id)
    assert stored is not None and stored.trace


def test_a_paused_run_is_resumed_by_a_second_runner_from_postgres(
    api, register_org, db: Session, tmp_path
) -> None:
    """The state lives in the checkpointer, not in the runner that created it."""
    settings = agent_settings(tmp_path)
    owner = register_org()
    principal = principal_for(db, settings, owner["email"])

    first = AgentRunner(db, settings, context=FakeContext())
    run = first.start(principal, "What is the penalty for late delivery?")
    assert run.status is AgentRunStatus.AWAITING_APPROVAL
    assert run.answer_text is None
    assert (run.risk or {}).get("requires_approval") is True

    # A different runner, and therefore a different checkpointer connection: if the
    # state were only in the first object's memory this resume would start over.
    second = AgentRunner(db, settings, context=FakeContext())
    resumed = second.resume(principal, run.id, approved=True)
    assert resumed.status is AgentRunStatus.ANSWERED
    assert resumed.answer_text == "an answer"
    assert any(step["decision"] == "approved" for step in resumed.trace if step["node"] == "gate")


def test_only_the_person_who_started_a_run_can_approve_it(
    api, register_org, add_member, db: Session, tmp_path
) -> None:
    settings = agent_settings(tmp_path)
    owner = register_org()
    member = add_member(owner["headers"], role="analyst")
    owner_principal = principal_for(db, settings, owner["email"])

    runner = AgentRunner(db, settings, context=FakeContext())
    run = runner.start(owner_principal, "What is the penalty for late delivery?")
    assert run.status is AgentRunStatus.AWAITING_APPROVAL

    other = principal_for(db, settings, member["email"])
    with pytest.raises(ForbiddenError):
        AgentRunner(db, settings, context=FakeContext()).resume(other, run.id, approved=True)


def test_a_run_from_another_tenant_is_not_found(api, register_org, db: Session, tmp_path) -> None:
    settings = agent_settings(tmp_path)
    first = register_org()
    second = register_org()
    principal_one = principal_for(db, settings, first["email"])
    principal_two = principal_for(db, settings, second["email"])

    run = AgentRunner(db, settings, context=FakeContext()).start(principal_one, "Which supplier?")
    with pytest.raises(NotFoundError):
        AgentRunner(db, settings, context=FakeContext()).resume(
            principal_two, run.id, approved=True
        )


def test_evidence_revoked_mid_run_cannot_be_quoted(
    api, register_org, db: Session, tmp_path
) -> None:
    """The generate step re-checks readability instead of trusting the retrieval step."""
    settings = agent_settings(tmp_path)
    owner = register_org()
    principal = principal_for(db, settings, owner["email"])

    from app.services.retrieval.service import RetrievalService

    original = RetrievalService.readable_document_ids

    def nothing_readable(self, principal, document_ids):  # noqa: ANN001, ARG001
        return []

    RetrievalService.readable_document_ids = nothing_readable  # type: ignore[assignment]
    try:
        context = DatabaseContext(settings, AgentConfig())
        context.session_factory = lambda: _SameSession(db)  # type: ignore[assignment]
        claims, rejected, detail = context.generate(
            {
                "organization_id": str(principal.organization_id),
                "user_id": str(principal.user_id),
                "question": "Which supplier transports the goods?",
                "chunks": [CHUNK],
            }
        )
    finally:
        RetrievalService.readable_document_ids = original  # type: ignore[assignment]

    assert claims == []
    assert rejected == 0
    assert detail["unreadable_evidence"] == 1


class _SameSession:
    """Hands the context the test's own session, so it sees uncommitted rows."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def __enter__(self) -> Session:
        return self.session

    def __exit__(self, *exc: object) -> None:
        return None


# ------------------------------------------------------------------ the API


@pytest.fixture
def agent_api(api, monkeypatch):
    """The real API with a context that does not need its own database connection.

    The endpoint builds the runner itself, so the application state carries the
    context factory; replacing it is the same seam the session dependency already
    provides, and it keeps the HTTP path under test.
    """
    from app.main import create_app  # noqa: F401  (documented import for the seam)

    client_app = api.app
    client_app.state.agent_context_factory = lambda settings: FakeContext()
    return api


def test_the_api_returns_the_run_with_its_trace(agent_api, register_org) -> None:
    owner = register_org()
    created = agent_api.post(
        "/api/v1/agent/runs",
        headers=owner["headers"],
        json={"question": "Which supplier transports the finished goods?"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "answered"
    assert body["answer_text"] == "an answer"
    assert [step["node"] for step in body["trace"]][0] == "understand"

    listed = agent_api.get("/api/v1/agent/runs", headers=owner["headers"])
    assert listed.status_code == 200
    assert any(item["id"] == body["id"] for item in listed.json())

    detail = agent_api.get(f"/api/v1/agent/runs/{body['id']}", headers=owner["headers"])
    assert detail.status_code == 200
    assert detail.json()["trace"] == body["trace"]


def test_the_api_pauses_and_resumes_a_run(agent_api, register_org) -> None:
    owner = register_org()
    created = agent_api.post(
        "/api/v1/agent/runs",
        headers=owner["headers"],
        json={"question": "What is the penalty for late delivery?"},
    )
    assert created.status_code == 201, created.text
    run = created.json()
    assert run["status"] == "awaiting_approval"

    resumed = agent_api.post(
        f"/api/v1/agent/runs/{run['id']}/resume",
        headers=owner["headers"],
        json={"approved": True},
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "answered"


def test_another_tenant_cannot_read_a_run(agent_api, register_org) -> None:
    first = register_org()
    second = register_org()
    created = agent_api.post(
        "/api/v1/agent/runs",
        headers=first["headers"],
        json={"question": "Which supplier transports the finished goods?"},
    )
    run_id = created.json()["id"]

    hidden = agent_api.get(f"/api/v1/agent/runs/{run_id}", headers=second["headers"])
    assert hidden.status_code == 404
    listed = agent_api.get("/api/v1/agent/runs", headers=second["headers"])
    assert all(item["id"] != run_id for item in listed.json())


def test_the_checkpoint_tables_come_from_a_migration(api, db: Session) -> None:
    """The checkpointer's schema is Alembic's job, not the first request's.

    Creating these tables at runtime puts DDL on the request path, where a lock or a
    slow statement becomes a request that never returns. Migration 0009 creates them,
    and the runner reports their absence instead of creating them.
    """
    from sqlalchemy import text

    names = set(
        db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars()
    )
    assert {
        "checkpoints",
        "checkpoint_blobs",
        "checkpoint_writes",
        "checkpoint_migrations",
    } <= names
