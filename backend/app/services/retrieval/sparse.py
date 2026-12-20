"""Lexical retrieval over the chunk index.

PostgreSQL does the work: ``content_tsv`` for English (stemmed) and
``content_tsv_simple`` for everything else, both GIN-indexed and both generated
from stored columns, so a rank can never describe text that is no longer there.

The tenant filter and the document filter are part of the statement. A lexical
search that filtered afterwards would leak the existence of a restricted passage
through its rank.
"""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.retrieval.text import search_text, ts_config

BASE = """
SELECT c.id AS chunk_id,
       c.document_id,
       ts_rank_cd({vector}, to_tsquery('{config}', :query)) AS score
FROM chunks c
WHERE c.organization_id = CAST(:organization_id AS uuid)
  AND c.document_id = ANY(CAST(:document_ids AS uuid[]))
  AND {vector} @@ to_tsquery('{config}', :query)
  -- Parent chunks are containers: they hold the same text as their children and are never
  -- embedded, so a parent returned here can only occupy a result slot with no vector behind
  -- it. They were doing exactly that, and the slots they took were slots a real chunk lost.
  AND COALESCE(c.metadata ->> 'is_parent', 'false') <> 'true'
ORDER BY score DESC
LIMIT CAST(:limit AS integer)
"""


def _statement(config: str) -> str:
    vector = "c.content_tsv" if config == "english" else "c.content_tsv_simple"
    return BASE.format(vector=vector, config=config)


def to_tsquery(query: str) -> str:
    """Turn a question into a tsquery that means "any of these words".

    ``websearch_to_tsquery`` is friendlier but throws on some punctuation, and a
    question mark or a stray quote must not turn a search into an error. Words are
    joined with OR because a question is not a phrase.
    """
    words = [word for word in search_text(query).replace("'", " ").split() if word]
    cleaned = []
    for word in words:
        token = "".join(char for char in word if char.isalnum() or char in "-_")
        if token and token not in {"-", "_"}:
            cleaned.append(token)
    return " | ".join(cleaned)


class SparseRetriever:
    def __init__(self, session: Session) -> None:
        self.session = session

    def search(
        self,
        *,
        organization_id: uuid.UUID,
        query: str,
        limit: int,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[tuple[uuid.UUID, uuid.UUID, float]]:
        if not document_ids:
            return []
        tsquery = to_tsquery(query)
        if not tsquery:
            return []
        rows = self.session.execute(
            text(_statement(ts_config(query))),
            {
                "query": tsquery,
                "organization_id": str(organization_id),
                "document_ids": [str(document_id) for document_id in document_ids],
                "limit": limit,
            },
        ).all()
        return [(row.chunk_id, row.document_id, float(row.score)) for row in rows]
