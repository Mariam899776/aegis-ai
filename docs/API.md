# API contract

Base path: `/api/v1`. Interactive schema: `/docs` (Swagger UI) and `/openapi.json`.

Status legend: **live** = implemented and tested; **planned** = specified here, delivered in the
milestone shown.

---

## Conventions

**Authentication.** `Authorization: Bearer <access token>` on every endpoint except
`/auth/login`, `/auth/register`, `/auth/refresh` and the health probes.

**Tenancy.** The tenant is derived from the access token, never from a request parameter. A request
can only ever read or write its own organization's rows.

**Errors.** One shape for every failure:

```json
{
  "error": {
    "code": "validation_error",
    "message": "The request body or parameters are invalid.",
    "details": [{"field": "query.limit", "reason": "Input should be a valid integer"}],
    "request_id": "req_5f2c9a1b7d3e4a68"
  }
}
```

Codes: `validation_error`, `unauthorized`, `forbidden`, `not_found`, `conflict`, `payload_too_large`,
`rate_limited`, `service_unavailable`, `internal_error`, plus domain codes such as
`insufficient_evidence`, `duplicate_document`, `unsupported_file_type`.

**Request correlation.** Every response carries `X-Request-ID`. The same value appears in the error
body and in the server log line for that request.

**Pagination.** List endpoints accept `limit` (default 25, max 100) and `offset`, and return:

```json
{"items": [], "meta": {"total": 0, "limit": 25, "offset": 0, "has_more": false}}
```

**Idempotency.** `POST /documents` accepts an `Idempotency-Key` header; a repeat with the same key
returns the original result instead of creating a second document.

---

## System - live

### `GET /api/v1/health/live`
Process liveness. No dependencies touched.

```json
{"status": "ok", "version": "0.1.0"}
```

### `GET /api/v1/health/ready`
Dependency readiness. `200` when every dependency the deployment mode requires is healthy, `503`
otherwise. Each dependency is reported separately; a backend the mode does not use is `disabled`,
never `ok`.

```json
{
  "status": "unavailable",
  "checks": {
    "database": {"status": "unavailable", "detail": "connection failed (OperationalError)"},
    "redis": {"status": "disabled", "detail": "health probe arrives with Milestone 2"},
    "vector_store": {"status": "disabled", "detail": "Qdrant probe arrives with Milestone 4"},
    "graph_store": {"status": "disabled", "detail": "Neo4j probe arrives with Milestone 7"}
  },
  "request_id": "req_5f2c9a1b7d3e4a68"
}
```

### `GET /api/v1/system/info`
What this deployment can do. The frontend reads it at boot and hides or labels capabilities that
are off.

```json
{
  "name": "AEGIS AI",
  "version": "0.1.0",
  "environment": "development",
  "deployment_mode": "full",
  "features": {
    "dense_retrieval": true,
    "sparse_retrieval_bm25": true,
    "cross_encoder_reranking": true,
    "knowledge_graph": true,
    "neo4j_graph": true,
    "agentic_workflow": true,
    "background_workers": true,
    "streaming_chat": true
  },
  "backends": {"relational": "postgresql", "vector": "qdrant", "graph": "neo4j", "cache": "redis"},
  "models": {"embedding": "BAAI/bge-small-en-v1.5", "reranker": "BAAI/bge-reranker-base"},
  "api_prefix": "/api/v1",
  "docs_url": "/docs"
}
```

---

## Authentication - live (Milestone 2)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/auth/register` | Create an organization and its first owner |
| POST | `/auth/login` | Email + password → access + refresh token |
| POST | `/auth/refresh` | Rotate refresh token, issue new access token |
| POST | `/auth/logout` | Revoke the refresh-token family for this session |
| GET | `/auth/me` | Current user, memberships, effective permissions |
| POST | `/auth/password/change` | Change password, revoke other sessions |

`POST /auth/login` → `200`

```json
{
  "access_token": "eyJ...",
  "refresh_token": "eyJ...",
  "token_type": "bearer",
  "expires_in": 900,
  "user": {"id": "…", "email": "…", "full_name": "…", "organization_id": "…", "role": "owner"}
}
```

Failures: `401 unauthorized` (bad credentials, constant-time comparison), `423`-style lockout
surfaced as `429 rate_limited` with `details[0].reason = "account_locked"`, `409 conflict` for a
duplicate email on register.

---

## Users, roles, organization - live (Milestone 2)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/organizations/current` | Tenant profile and settings |
| PATCH | `/organizations/current` | Update name, retention policy |
| GET | `/users` | List members (paginated, filterable by role) |
| POST | `/users/invite` | Invite by email with a role |
| PATCH | `/users/{id}` | Change role or deactivate |
| DELETE | `/users/{id}` | Remove membership |
| GET | `/roles` | List roles and their permissions |
| POST | `/roles` | Create a tenant role |
| PATCH | `/roles/{id}` | Change a role's permissions |
| DELETE | `/roles/{id}` | Delete a non-system role with no members |

---

## Documents - live (Milestone 3)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/documents` | Multipart upload; returns the document and its ingestion job |
| GET | `/documents` | List with filters: `type`, `status`, `project_id`, `supplier_id`, `q`, date range |
| GET | `/documents/{id}` | Metadata, version chain, processing state, permission summary |
| GET | `/documents/{id}/download` | Original file, permission-checked, `Content-Disposition` set |
| DELETE | `/documents/{id}` | Delete document, chunks, vectors, graph edges (transactional) |
| POST | `/documents/{id}/reprocess` | Re-run ingestion with a chosen strategy |
| GET | `/documents/{id}/permissions` | Document-level access list |
| PUT | `/documents/{id}/permissions` | Replace the access list |
| GET | `/documents/{id}/chunks` | Paginated chunks with page/section provenance |

Upload validation: extension allowlist, MIME sniffing, magic-byte check, size limit
(`AEGIS_SECURITY_MAX_UPLOAD_BYTES`), SHA-256 duplicate detection per tenant (`409
duplicate_document` with the existing document id).

---

## Ingestion and processing - live (Milestone 3)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/ingestion/jobs` | Queue view: status, stage, attempts, errors |
| GET | `/ingestion/jobs/{id}` | One job with per-stage timings |
| POST | `/ingestion/jobs/{id}/retry` | Retry a failed job (bounded) |
| GET | `/ingestion/stream` | SSE stream of job state changes (arrives with chat streaming in Milestone 8; the monitor polls today) |

---

## Chunks and hybrid retrieval - planned (Milestones 6 and 8)

Still planned, and deliberately not mounted yet:

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/chunks/{id}` | Chunk text, parent, page range, section path, neighbours |
| POST | `/retrieval/search` with `strategy: "hybrid_rerank"` | Dense + lexical fusion and reranking, returning dense/sparse/fused ranks |

The dense search that exists today is documented in the next section. Filters by document type,
supplier and date, and the fusion and rerank scores, arrive with Milestone 6.

---

## Retrieval - live (Milestone 4)

Both routes require `documents:read`. The tenant filter and the document-level permission filter are
resolved in SQL and passed into the vector query, so a restricted chunk never occupies a result slot.

### `GET /api/v1/retrieval/config`

```json
{
  "chunk_strategy": "structure_aware",
  "chunk_size_tokens": 512,
  "chunk_overlap_tokens": 64,
  "chars_per_token": 4,
  "embedding_model": "BAAI/bge-small-en-v1.5",
  "embedding_revision": null,
  "embedding_dimensions": 384,
  "vector_store": "demo",
  "top_k": 40,
  "min_score": 0.45,
  "strategies": ["fixed_overlap", "recursive", "semantic", "structure_aware", "table_aware"]
}
```

### `POST /api/v1/retrieval/search`

```json
{"query": "What is the penalty for a late delivery?", "top_k": 5, "min_score": 0.45, "mode": "hybrid"}
```

```json
{
  "query": "What is the penalty for a late delivery?",
  "answerable": true,
  "reason": null,
  "top_score": 0.6544,
  "candidates": 1,
  "duration_ms": 214.3,
  "strategy": "structure_aware",
  "embedding_model": "BAAI/bge-small-en-v1.5",
  "chunks": [
    {
      "chunk_id": "…",
      "document_id": "…",
      "document_title": "Contract NW-C-2025-014 - Al-Noor Logistics",
      "page_from": 1,
      "page_to": 1,
      "score": 0.6544,
      "content": "…",
      "section_path": ["4.2 Delivery penalties"],
      "strategy": "structure_aware",
      "is_parent": false
    }
  ]
}
```

`mode` selects the retriever: `dense` (the default, and what the measurement supports), `hybrid`
(dense plus PostgreSQL full-text, fused with reciprocal rank fusion) or `hybrid_rerank` (hybrid, then
a local cross-encoder). Each result reports `dense_rank`, `sparse_rank`, `fused_score` and
`rerank_score`, so a caller can see why something ranked where it did. `docs/RETRIEVAL.md` carries
the measured comparison.

`answerable` is false when nothing was retrieved or the best score is below `min_score`, and
`reason` says which: `no_documents_readable`, `no_indexed_content`, `no_match` or
`below_threshold`. A caller is expected to abstain on `answerable: false` rather than answer from
the nearest neighbour anyway.

## Chat and agent runs - Milestones 5, 8

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/chat/conversations` | Create a conversation |
| GET | `/chat/conversations` | List conversations for the caller |
| GET | `/chat/conversations/{id}` | Messages with citations and claims |
| DELETE | `/chat/conversations/{id}` | Delete conversation and its traces |
| POST | `/chat/conversations/{id}/messages` | Ask a question (SSE stream) |
| POST | `/chat/messages/{id}/feedback` | Helpful / not helpful + comment |
| GET | `/chat/messages/{id}/export` | Markdown or JSON report with citations |
| POST | `/agents/runs` | Start an explicit multi-step run (plan visible to the user) |
| GET | `/agents/runs/{id}` | Run state, node timings, pending approval |
| POST | `/agents/runs/{id}/approve` | Human-in-the-loop decision on a gated step |

SSE events for `POST /chat/conversations/{id}/messages`:

```
event: plan          data: {"sub_queries": [...], "strategy": "hybrid_rerank_graph"}
event: retrieval     data: {"dense": 40, "sparse": 40, "fused": 18, "reranked": 12}
event: token         data: {"text": "The contract sets"}
event: citation      data: {"claim_id": "…", "document_id": "…", "page": 7, "chunk_id": "…"}
event: sufficiency   data: {"status": "sufficient", "score": 0.81}
event: done          data: {"message_id": "…", "latency_ms": 1840, "abstained": false}
```

Abstention is a normal outcome, not an error:

```json
{"status": "abstained", "reason": "insufficient_evidence",
 "message": "The retrieved documents do not state the delivery penalty for this supplier.",
 "checked": ["…"]}
```

---

## Chat and citations - live (Milestone 5)

All routes require `documents:read`. A conversation belongs to the user who created it; a colleague
in the same organization gets 404, not 403, so the existence of someone else's conversation is not
disclosed.

### `POST /api/v1/chat/conversations`

```json
{"title": "Penalties"}
```

### `POST /api/v1/chat/conversations/{id}/messages`

Server-sent events, `text/event-stream`:

```
event: started
data: {"type": "started", "conversation_id": "…"}

event: retrieval
data: {"type": "retrieval", "candidates": 1, "top_score": 0.6544, "strategy": "structure_aware", "duration_ms": 30.7}

event: claim
data: {"type": "claim", "claim_id": "…", "text": "The penalty for late delivery is 2% of the monthly contract value for each full week of delay, capped at 15%.", "quote": "…", "document_id": "…", "chunk_id": "…", "page": 1, "page_to": 1, "section_path": ["4.2 Delivery penalties"]}

event: done
data: {"type": "done", "message_id": "…", "status": "answered", "abstention_reason": null, "answer": "…", "citations": 1, "rejected": 0, "metrics": {…}}
```

Only validated claims are streamed as citations. `rejected` counts proposed claims that failed
validation, and `status` is `answered` or `abstained` with one of `no_documents_readable`,
`no_indexed_content`, `no_match`, `below_threshold`, `insufficient_support`, `unsupported_claims`.

### `GET /api/v1/evidence/{claim_id}`

```json
{
  "claim_id": "…", "document_id": "…", "document_title": "Contract NW-C-2025-014",
  "page": 1, "page_to": 1, "section_path": ["4.2 Delivery penalties"],
  "quote": "The penalty for late delivery is 2% of the monthly contract value",
  "start": 421, "end": 487, "page_text": "…", "chunk_text": "…",
  "validated": true, "invalid_reason": null
}
```

`start` and `end` are offsets into `page_text`; `-1` means the quote is not on that page verbatim,
which can only happen for a stored claim whose document changed after the answer.

## Knowledge graph - live, backend only (Milestone 7)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/graph/entities?q=` | Find entities by name, in your organization |
| GET | `/api/v1/graph/entities/{id}?depth=2&node_cap=40` | Bounded traversal with the evidence for every edge |
| POST | `/api/v1/graph/entities/{id}/merge` | Point one entity at another; reversible |
| DELETE | `/api/v1/graph/entities/{id}/merge` | Undo the merge |
| POST | `/api/v1/graph/entities/{id}/aliases` | Record another name for an entity |

Every edge in a traversal response carries `document_id`, `document_title`, `chunk_id`, `page`,
`quote` and `confidence`. Traversal resolves the caller's readable documents first and filters on
them, so an edge supported only by a restricted document is never fetched. Depth is capped at 3 and
the node count at 200.

The graph explorer page (`/graph`) uses these routes: entity search, then a traversal rendered with
the sentence, document and page behind each edge.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/graph/entities` | Search/filter entities by type, name, project, supplier |
| GET | `/graph/entities/{id}` | Entity detail with mentions, provenance documents, relationships |
| GET | `/graph/entities/{id}/neighbours` | Bounded neighbourhood (`depth` 1-3, `types`) |
| GET | `/graph/paths` | Shortest evidence-backed path between two entities |
| GET | `/graph/subgraph` | Subgraph for a project or supplier, for the explorer view |
| POST | `/graph/extract/{document_id}` | Re-run extraction for one document |
| GET | `/graph/stats` | Node/edge counts by type, extraction coverage |

Every node and edge in a response carries `document_id`, `chunk_id` and the supporting span, so the
explorer can open the evidence for any edge.

---

## Risk, contradictions, intelligence - Milestone 9

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/risks` | Register with filters: category, status, severity, project, supplier |
| GET | `/risks/{id}` | Risk detail with every supporting passage |
| PATCH | `/risks/{id}` | Review: accept, mitigate, dismiss (records reviewer and reason) |
| POST | `/risks/analyse` | Run risk analysis over a project or the whole tenant |
| GET | `/risks/summary` | Severity distribution, trends, pending reviews |
| GET | `/contradictions` | Detected contradictions with both sides |
| PATCH | `/contradictions/{id}` | Confirm, reject as false positive, mark resolved |
| GET | `/contradictions/summary` | Counts by type, severity, document pair |
| GET | `/projects/{id}/intelligence` | Project profile: documents, suppliers, incidents, risks |
| GET | `/suppliers/{id}/intelligence` | Supplier profile: contracts, incidents, risk trend |

---

## Evaluation and analytics - Milestones 10, 11

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/evaluation/datasets` | Available verified datasets and versions |
| GET | `/evaluation/runs` | Past runs with pipeline, config hash, aggregate metrics |
| GET | `/evaluation/runs/{id}` | Per-question results and metric breakdown |
| POST | `/evaluation/runs` | Start a run (pipeline A-E, dataset, sample size) |
| GET | `/evaluation/compare` | Compare runs on the same dataset |
| GET | `/analytics/overview` | Dashboard widgets: document counts, query volume, quality, risks |
| GET | `/analytics/usage` | Queries per day, latency percentiles, token usage |
| GET | `/analytics/retrieval-quality` | Recall/precision trends over time |

---

## Audit - live, read-only (Milestone 2)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/audit/logs` | Filter by actor, action, resource, outcome, date range |
| GET | `/audit/logs/{id}` | One entry with request id and metadata |
| GET | `/audit/export` | CSV/JSON export for a date range (permission-gated, itself audited) |

The audit log is append-only: there is no endpoint that updates or deletes an entry.

---

## Settings - Milestone 10

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/settings/retrieval` | Current retrieval defaults and model ids |
| PUT | `/settings/retrieval` | Update defaults (owner/admin only, audited) |
| GET | `/settings/security` | Password policy, session lifetime, rate limits |
| PUT | `/settings/security` | Update within allowed bounds |

---

## Agent runs (Milestone 8)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/agent/runs` | Run the agent on a question; returns the run with its trace, or pauses for approval |
| GET | `/agent/runs` | List runs for the organization, newest first, optionally filtered by status |
| GET | `/agent/runs/{id}` | One run with every node, decision, timing and retry |
| POST | `/agent/runs/{id}/resume` | Approve or deny a paused run and continue it |

A run answers, abstains or waits. It never returns empty text as an answer: `status` is
`answered`, `abstained` (with `abstention_reason`), `awaiting_approval` or `failed`.

---

## Risk register (Milestone 9)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/risks/register` | Recompute the register from the organization's documents |
| GET | `/risks` | List risks, highest score first, filterable by status, band, category and `nature` (`risk` or `coverage`) |
| GET | `/risks/{id}` | One risk with its formula inputs and the sentences behind it |
| POST | `/risks/{id}/review` | `start_review`, `accept`, `dismiss`, `mitigate`, `reopen` |

| GET | `/profiles/suppliers` | Suppliers named in the organization's documents, with counts per profile |
| GET | `/profiles/suppliers/{name}` | One supplier profile: documents, contracts, incidents, risks and a timeline, every line sourced |

A supplier profile is derived on request from the documents and the register, not stored.
It is read-only: building the register for a profile does not write it, so opening a profile
cannot change what a reviewer is looking at. The response counts the documents that named no
supplier rather than omitting them.

`POST /risks/register` is idempotent by key: recomputing refreshes the score and the
evidence and leaves the review alone. The response reports `risks` and `coverage`
separately, the bands, the number of documents that produced no facts, and which rules
found nothing.

Every entry carries `nature`. `risk` is something that could hurt; `coverage` is a warning
about the register's own blind spots, such as a document that produced no facts. They are
stored in the same table and read apart, because a library the register could not read is
not a library with contract problems.

---

## Rate limits

| Scope | Default |
| --- | --- |
| Login | 5 attempts / minute / account and / IP |
| Chat message | 20 / minute / user |
| Document upload | 30 / hour / tenant |
| Retrieval search | 60 / minute / user |
| Everything else | 300 / minute / user |

Exceeding a limit returns `429` with `Retry-After` and `error.code = "rate_limited"`.
