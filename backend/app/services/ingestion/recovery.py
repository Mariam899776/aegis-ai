"""Documents a crash left mid-ingestion.

A worker that dies, or a process that is stopped while a job is running, leaves a
document in a stage that is not an outcome. The processing monitor then polls it
forever: a demo that hangs at ingestion looks exactly like one that is broken.

At startup, a document in a non-terminal stage has no worker behind it, so it is
marked failed with a reason instead of being left to look busy. This runs in the
API process and assumes that process owns its documents; a deployment with
several API instances would need a worker heartbeat rather than a startup sweep.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import Document, IngestionJob
from app.db.models.enums import DocumentStatus, IngestionStatus
from app.db.session import session_scope

logger = get_logger(__name__)

#: Stages a document passes through before it either indexes or fails. A document
#: found in one of these at startup was interrupted.
INTERRUPTED_STAGES = (
    DocumentStatus.VALIDATING,
    DocumentStatus.PARSING,
    DocumentStatus.CHUNKING,
    DocumentStatus.EMBEDDING,
)

INTERRUPTED_DETAIL = (
    "The process stopped while this document was being ingested, so the job never "
    "finished. Upload it again or reprocess it."
)


def mark_interrupted(settings: Settings, session: Session | None = None) -> int:
    """Mark every document left in a non-terminal stage as failed.

    Returns how many documents were repaired, which is what a test asserts and what
    the startup log records. Startup passes no session, so the sweep opens the same
    kind of scope a worker uses; a test that already holds a transaction passes its
    own session, because it can see rows the sweep otherwise could not.
    """
    if session is not None:
        return _sweep(session)
    with session_scope(settings) as scoped:
        return _sweep(scoped)


def _sweep(session: Session) -> int:
    stuck = list(
        session.execute(
            select(Document).where(
                Document.status.in_(INTERRUPTED_STAGES),
                Document.deleted_at.is_(None),
            )
        ).scalars()
    )
    if not stuck:
        return 0
    for document in stuck:
        document.status = DocumentStatus.FAILED
    session.execute(
        update(IngestionJob)
        .where(
            IngestionJob.document_id.in_([document.id for document in stuck]),
            IngestionJob.status.in_((IngestionStatus.QUEUED, IngestionStatus.RUNNING)),
        )
        .values(
            status=IngestionStatus.FAILED,
            error_code="interrupted",
            error_detail=INTERRUPTED_DETAIL,
            finished_at=datetime.now(timezone.utc),
        )
    )
    session.commit()
    logger.warning("interrupted_ingestions_marked_failed", count=len(stuck))
    return len(stuck)
