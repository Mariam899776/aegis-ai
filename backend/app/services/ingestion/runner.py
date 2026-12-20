"""Background execution for ingestion jobs.

Two implementations behind one call:

* :class:`ThreadedRunner` - a bounded worker pool inside the API process. This is
  what demo mode uses, because a free host has no worker fleet. The API returns
  as soon as the job row exists; the document's status changes as the worker
  progresses, which is what the processing monitor polls.
* :class:`InlineRunner` - runs the job in the caller's thread. Used by tests so
  the pipeline is deterministic, and by the CLI when reprocessing in bulk.

A job gets its own database session: a worker must not share a request session
that has already been closed, and a failure in one job must not poison another.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.session import session_scope
from app.services.ingestion.pipeline import IngestionService
from app.services.ingestion.storage import DocumentStorage

logger = get_logger(__name__)


class InlineRunner:
    def __init__(self, settings: Settings, storage: DocumentStorage) -> None:
        self.settings = settings
        self.storage = storage

    def enqueue(self, job_id: uuid.UUID, session: object | None = None) -> None:
        """Run the job now.

        When the caller passes its own session the job runs inside that session's
        transaction, which is what makes a test deterministic: the test and the
        pipeline see the same rows without waiting on a commit.
        """
        if session is not None:
            IngestionService(session, self.settings, self.storage).process(job_id)  # type: ignore[arg-type]
            return
        self.run(job_id)

    def run(self, job_id: uuid.UUID) -> None:
        with session_scope(self.settings) as session:
            IngestionService(session, self.settings, self.storage).process(job_id)

    def shutdown(self) -> None:  # pragma: no cover - symmetry with ThreadedRunner
        return None


class ThreadedRunner:
    def __init__(self, settings: Settings, storage: DocumentStorage, max_workers: int = 2) -> None:
        self.settings = settings
        self.storage = storage
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="ingest")

    def enqueue(self, job_id: uuid.UUID, session: object | None = None) -> None:
        # A background worker always opens its own session; the caller's session
        # is closed as soon as the request returns.
        self._pool.submit(self._run_safely, job_id)

    def _run_safely(self, job_id: uuid.UUID) -> None:
        try:
            with session_scope(self.settings) as session:
                IngestionService(session, self.settings, self.storage).process(job_id)
        except Exception:  # pragma: no cover - the job row already records the failure
            logger.exception("ingestion_worker_crashed", job_id=str(job_id))

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
