"""Running the graph: start, pause for a human, resume, and store the trace.

Three properties this file is responsible for:

* **Authorization is re-resolved on every step.** The state carries ids, never a
  principal, and each impure node asks the tenancy service who the caller is now.
  A run that was started before a role changed cannot finish with the old role.
* **A run is resumable.** The checkpoint is written to PostgreSQL under a thread id
  that names the organization and the run, so a run paused for approval survives a
  restart and can be resumed by another process.
* **A run always ends in a state that says what happened**: answered, abstained or
  failed, with the reason. ``running`` is never a resting state.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from typing import Any, cast

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ForbiddenError, NotFoundError
from app.db.models import AgentRun, Chunk
from app.db.models.enums import AgentRunStatus
from app.db.session import session_scope
from app.services import audit
from app.services.agent.composition import compose_answer, supports_question
from app.services.agent.graph import RECURSION_LIMIT, AgentContext, build_graph
from app.services.agent.state import AgentConfig
from app.services.answering.composer import Composer, ExtractiveComposer
from app.services.answering.validator import CitationValidator
from app.services.retrieval.service import RetrievalService, RetrievedChunk
from app.services.tenancy.service import Principal, TenancyService


class DatabaseContext:
    """The impure half of the graph, backed by the real services.

    Retrieval runs the plan's queries in parallel, each in its own session and with
    its own freshly resolved principal, which is what makes the authorization claim
    in the module docstring true rather than aspirational.
    """

    def __init__(
        self,
        settings: Settings,
        config: AgentConfig,
        session_factory: Callable[[], AbstractContextManager[Session]] | None = None,
    ) -> None:
        self.settings = settings
        self.config = config
        #: A test passes a factory that hands back its own session, so the same code
        #: path can be exercised inside a transaction it controls.
        self.session_factory = session_factory or (lambda: session_scope(self.settings))

    def _principal(self, session: Session, state: dict[str, Any]) -> Principal:
        tenancy = TenancyService(session, self.settings)
        return tenancy.principal_for(
            uuid.UUID(str(state["organization_id"])), uuid.UUID(str(state["user_id"]))
        )

    def retrieve(self, state: dict[str, Any], queries: list[str]) -> list[dict[str, Any]]:
        def one(query: str) -> list[dict[str, Any]]:
            with self.session_factory() as session:
                principal = self._principal(session, state)
                service = RetrievalService(session, self.settings)
                result = service.search(
                    principal,
                    query,
                    top_k=self.config.top_k,
                    mode=self.settings.retrieval_mode,
                )
                return [
                    {
                        "chunk_id": str(chunk.chunk_id),
                        "document_id": str(chunk.document_id),
                        "document_title": chunk.document_title,
                        "page_from": chunk.page_from,
                        "page_to": chunk.page_to,
                        "score": float(chunk.score),
                        "content": chunk.content,
                        "section_path": list(chunk.section_path),
                    }
                    for chunk in result.chunks
                ]

        if not queries:
            return []
        workers = max(1, min(4, len(queries)))
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="agent-retrieve") as pool:
            collected = list(pool.map(one, queries))
        merged: list[dict[str, Any]] = []
        for batch in collected:
            merged.extend(batch)
        return merged

    def generate(self, state: dict[str, Any]) -> tuple[list[dict[str, Any]], int, dict[str, Any]]:
        question = state.get("normalized") or state.get("question") or ""
        refs = state.get("chunks", [])
        if not refs:
            return [], 0, {"reason": "no_chunks"}

        with self.session_factory() as session:
            principal = self._principal(session, state)
            service = RetrievalService(session, self.settings)
            allowed = set(service.readable_document_ids(principal, None))
            rows = session.execute(
                select(Chunk).where(
                    Chunk.organization_id == principal.organization_id,
                    Chunk.id.in_([uuid.UUID(str(ref["chunk_id"])) for ref in refs]),
                )
            ).scalars()
            chunk_rows = {row.id: row for row in rows}

            usable: list[RetrievedChunk] = []
            skipped = 0
            for ref in refs:
                chunk_id = uuid.UUID(str(ref["chunk_id"]))
                document_id = uuid.UUID(str(ref["document_id"]))
                if document_id not in allowed or chunk_id not in chunk_rows:
                    # The evidence was readable when it was retrieved; re-check now, so a
                    # document revoked mid-run cannot be quoted in the answer.
                    skipped += 1
                    continue
                usable.append(
                    RetrievedChunk(
                        chunk_id=chunk_id,
                        document_id=document_id,
                        document_title=str(ref.get("document_title") or ""),
                        page_from=int(ref.get("page_from") or 1),
                        page_to=int(ref.get("page_to") or ref.get("page_from") or 1),
                        score=float(ref.get("score") or 0.0),
                        content=str(ref.get("content") or ""),
                        section_path=list(ref.get("section_path") or []),
                    )
                )

            composer: Composer = ExtractiveComposer(min_coverage=self.config.min_coverage)
            composition = composer.compose(question, usable, limit=self.config.answer_max_claims)
            outcomes = (
                CitationValidator(session).validate(composition.claims, retrieved_chunks=chunk_rows)
                if composition.claims
                else []
            )

        titles = {chunk.chunk_id: chunk.document_title for chunk in usable}
        claims = [
            {
                "text": outcome.claim.text,
                "quote": outcome.claim.quote,
                "document_title": titles.get(outcome.claim.chunk_id, ""),
                "chunk_id": str(outcome.claim.chunk_id),
                "document_id": str(outcome.claim.document_id),
                "page": outcome.claim.page,
                "page_to": outcome.claim.page_to,
                "section_path": list(outcome.claim.section_path),
                "score": float(outcome.claim.score),
                "valid": outcome.valid,
                "reason": outcome.reason,
            }
            for outcome in outcomes
        ]
        rejected = sum(1 for outcome in outcomes if not outcome.valid)
        detail = {
            "coverage": round(composition.best_coverage, 3),
            "candidates": composition.candidates,
            "unreadable_evidence": skipped,
        }
        return claims, rejected, detail


class AgentRunner:
    def __init__(
        self,
        session: Session,
        settings: Settings,
        *,
        context: Any | None = None,
        checkpointer: Any | None = None,
        config: AgentConfig | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.config = config or AgentConfig.from_settings(settings)
        self.context = context or DatabaseContext(settings, self.config)
        self.checkpointer = checkpointer
        self._prepared = False

    # -- public ------------------------------------------------------------

    def start(
        self,
        principal: Principal,
        question: str,
        conversation_id: uuid.UUID | None = None,
    ) -> AgentRun:
        run = AgentRun(
            organization_id=principal.organization_id,
            user_id=principal.user_id,
            conversation_id=conversation_id,
            question=question.strip(),
            status=AgentRunStatus.RUNNING,
            thread_id=f"{principal.organization_id}:{uuid.uuid4()}",
        )
        self.session.add(run)
        self.session.commit()
        self.session.refresh(run)
        self._advance(run, principal, resume=None)
        return run

    def resume(self, principal: Principal, run_id: uuid.UUID, *, approved: bool) -> AgentRun:
        run = self.session.get(AgentRun, run_id)
        if run is None or run.organization_id != principal.organization_id:
            raise NotFoundError("No such run.")
        if run.user_id != principal.user_id and not principal.can("organization:manage"):
            raise ForbiddenError("Only the person who started a run can approve it.")
        if run.status is not AgentRunStatus.AWAITING_APPROVAL:
            raise ForbiddenError("This run is not waiting for approval.")
        self._advance(run, principal, resume={"approved": approved})
        return run

    # -- internals ---------------------------------------------------------

    def _saver(self) -> tuple[Any, Any]:
        """A PostgreSQL checkpointer and the handle that closes it.

        The tables are created by migration 0009, not here. Calling the library's
        ``setup()`` at runtime would put DDL on the request path, where a lock or a
        slow statement becomes a request that never returns; if the tables are
        missing, that is a deployment error and it is reported as one.
        """
        url = str(self.settings.db.url).replace("+psycopg", "")
        manager = PostgresSaver.from_conn_string(url)
        saver = manager.__enter__()
        if not self._prepared:
            self._assert_checkpoint_tables(saver)
            self._prepared = True
        return saver, manager

    def _assert_checkpoint_tables(self, saver: Any) -> None:
        """Every table the checkpointer needs, named in the error if one is missing.

        The demo database carried alembic_version at head with the checkpoint tables absent:
        the migration had been recorded as applied without its tables existing. A version
        number is not a health check, so the tables are looked for by name and the error names
        the one that is missing rather than saying "run alembic" and leaving the reader to
        discover which part of it did not take.
        """
        missing = [
            table
            for table in ("checkpoints", "checkpoint_writes", "checkpoint_blobs")
            if not (
                saver.conn.execute(
                    "SELECT to_regclass(%s) AS name", (f"public.{table}",)
                ).fetchone()
                or {}
            ).get("name")
        ]
        if missing:
            raise RuntimeError(
                "The agent checkpoint tables are missing: "
                + ", ".join(missing)
                + ". The migration that creates them (0009) is recorded as applied in this "
                "database, so a version check would call it up to date. Create them with "
                "`alembic downgrade 0008 && alembic upgrade head`, or by running the "
                "checkpointer's setup() once against this database."
            )

    def _advance(
        self, run: AgentRun, principal: Principal, *, resume: dict[str, Any] | None
    ) -> None:
        started = time.perf_counter()
        config = {"configurable": {"thread_id": run.thread_id}, "recursion_limit": RECURSION_LIMIT}
        state: dict[str, Any] = {}
        paused = False
        failure: str | None = None

        if self.checkpointer is not None:
            graph = build_graph(
                cast(AgentContext, self.context), self.config, checkpointer=self.checkpointer
            )
            state, paused, failure = self._invoke(graph, config, run, resume)
        else:
            saver, manager = self._saver()
            try:
                graph = build_graph(
                    cast(AgentContext, self.context), self.config, checkpointer=saver
                )
                state, paused, failure = self._invoke(graph, config, run, resume)
            finally:
                manager.__exit__(None, None, None)

        run.trace = list(state.get("trace") or run.trace or [])
        run.plan = list(state.get("plan") or run.plan or [])
        run.risk = dict(state.get("risk") or run.risk or {})
        run.intent = state.get("intent") or run.intent
        run.retries = int(state.get("retries") or 0)
        run.claims = list(state.get("claims") or [])
        run.latency_ms = round((time.perf_counter() - started) * 1000, 1)

        if failure is not None:
            run.status = AgentRunStatus.FAILED
            run.error = failure[:600]
        elif paused:
            run.status = AgentRunStatus.AWAITING_APPROVAL
            run.error = None
        else:
            accepted = [claim for claim in run.claims if claim.get("valid")]
            # A figure question keeps only the claims that state a figure. The passage that
            # defines the term, or describes the process, is nearby in the index and reads
            # like support on the page; it is not an answer to "what is the penalty".
            answering = [
                claim
                for claim in accepted
                if supports_question(
                    str(claim.get("text") or claim.get("quote") or ""), run.intent or ""
                )
            ]
            if answering:
                accepted = answering
                # The page renders the run's stored claims, so the filter has to reach the
                # stored list or the card the answer refused to lean on still renders as if
                # it supported it. Withheld claims stay: they are counted, not shown as
                # evidence.
                keep = {id(claim) for claim in answering}
                run.claims = [
                    claim for claim in run.claims if not claim.get("valid") or id(claim) in keep
                ]
            if accepted:
                run.status = AgentRunStatus.ANSWERED
                run.answer_text = compose_answer(accepted)
                run.abstention_reason = None
            else:
                run.status = AgentRunStatus.ABSTAINED
                run.answer_text = None
                run.abstention_reason = state.get("abstention") or "no_answer"

        self.session.add(run)
        audit.record(
            self.session,
            action="agent.run",
            organization_id=run.organization_id,
            actor_user_id=principal.user_id,
            resource_type="agent_run",
            resource_id=run.id,
            request_id=principal.request_id,
            details={
                "status": run.status.value,
                "retries": run.retries,
                "abstention_reason": run.abstention_reason,
                "nodes": len(run.trace),
            },
        )
        self.session.commit()
        self.session.refresh(run)

    def _invoke(
        self, graph: Any, config: dict[str, Any], run: AgentRun, resume: dict[str, Any] | None
    ) -> tuple[dict[str, Any], bool, str | None]:
        try:
            if resume is None:
                initial = {
                    "run_id": str(run.id),
                    "organization_id": str(run.organization_id),
                    "user_id": str(run.user_id),
                    "question": run.question,
                    "retries": 0,
                    "rewrites": [],
                    "chunks": [],
                    "claims": [],
                    "trace": [],
                    "latency_budget_ms": self.config.latency_budget_ms,
                    "started_at": time.time() * 1000.0,
                }
                graph.invoke(initial, config)
            else:
                graph.invoke(Command(resume=resume), config)
        except Exception as exc:  # noqa: BLE001 - a failed run must say so
            return {}, False, f"{type(exc).__name__}: {exc}"
        snapshot = graph.get_state(config)
        return dict(snapshot.values or {}), bool(snapshot.next), None
