# ADR 0002 - PostgreSQL is the system of record; vector and graph stores are rebuildable indexes

**Status:** accepted (Milestone 1)

## Context

Three stores hold data: PostgreSQL, Qdrant, Neo4j. Any of them can drift or be lost.

## Decision

Every fact is written to PostgreSQL first, inside a transaction. Vectors and graph edges are derived
and can be rebuilt from PostgreSQL alone. A rebuild command is a first-class operation, not a
recovery procedure.

## Why

- **Consistency.** Documents, chunks, citations, risks and audit rows have foreign-key relationships;
  that belongs in one transactional store.
- **Recoverability.** Losing Qdrant costs a re-index, not data. Losing Neo4j costs a re-extraction.
- **Testability.** Integration tests run against PostgreSQL only; vector and graph adapters are
  swapped for fakes.
- **Portability.** It is what makes demo mode possible: pgvector and relational graph tables are
  another implementation of the same interfaces.

## Consequences

- Writes are two-phase (commit, then index), so an indexing failure must be visible and retryable -
  hence `ingestion_jobs` with per-stage status.
- Deletion must clean every derived store; a document delete that misses a vector is a privacy bug,
  so it is tested explicitly.
