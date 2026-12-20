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

## Documents - Milestone 3 (permission endpoints are live now)

Implemented now: `GET /documents/{id}/permissions` and `PUT /documents/{id}/permissions`, which is
what makes document-level access enforceable before upload exists.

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

## Ingestion and processing - Milestone 3

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/ingestion/jobs` | Queue view: status, stage, attempts, errors |
| GET | `/ingestion/jobs/{id}` | One job with per-stage timings |
| POST | `/ingestion/jobs/{id}/retry` | Retry a failed job (bounded) |
| GET | `/ingestion/stream` | SSE stream of job state changes for the processing monitor |

---

## Chunks and retrieval - Milestones 4, 6

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/chunks/{id}` | Chunk text, parent, page range, section path, neighbours |
| POST | `/retrieval/search` | Hybrid search without generation; returns ranked chunks + scores + provenance |
| GET | `/retrieval/config` | Active retrieval configuration (top-k, fusion, rerank, model ids) |

`POST /retrieval/search` request:

```json
{
  "query": "penalty for late delivery in the Al-Noor contract",
  "filters": {"document_types": ["contract"], "supplier_ids": ["…"], "date_from": "2025-01-01"},
  "top_k": 12,
  "strategy": "hybrid_rerank"
}
```

Response items always include the full provenance tuple:

```json
{
  "chunk_id": "…", "document_id": "…", "filename": "supplier-agreement-alnoor.pdf",
  "page": 7, "section": "4.2 Delivery penalties", "score": 0.83,
  "dense_rank": 4, "sparse_rank": 1, "fused_rank": 1, "rerank_score": 0.91,
  "text": "…"
}
```

---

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

## Knowledge graph - Milestone 7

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

## Rate limits

| Scope | Default |
| --- | --- |
| Login | 5 attempts / minute / account and / IP |
| Chat message | 20 / minute / user |
| Document upload | 30 / hour / tenant |
| Retrieval search | 60 / minute / user |
| Everything else | 300 / minute / user |

Exceeding a limit returns `429` with `Retry-After` and `error.code = "rate_limited"`.
