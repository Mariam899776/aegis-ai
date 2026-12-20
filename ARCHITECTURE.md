# Architecture

This document is the design contract for AEGIS AI. It describes the modules, the data that flows
between them, and the decisions behind the shape of the system. It is written to be read before the
code, and updated whenever a decision changes.

---

## 1. Principles

1. **Evidence or silence.** No answer, citation, page number, entity or relationship exists unless a
   retrieved passage supports it. The system abstains rather than guessing.
2. **Deterministic where possible.** LLMs are used for language understanding and generation, never
   for arithmetic, permission checks, scoring, validation or state transitions.
3. **One contract, two deployments.** The hosted demo degrades capability, never behaviour: the same
   endpoints, the same response shapes, with disabled features declared.
4. **Tenancy is a data property, not a UI property.** Every query that can return tenant-owned rows
   filters on `organization_id` at the repository layer.
5. **Measured, not asserted.** Retrieval and answer quality come from a fixed benchmark; results are
   recorded with the configuration that produced them.

---

## 2. Layers

```
HTTP  →  Router  →  Service  →  Repository  →  Database
                      │
                      ├── Retrieval pipeline (hybrid, rerank)
                      ├── Graph service (traversal, provenance)
                      ├── Agent workflow (LangGraph state machine)
                      └── Providers (LLM, embeddings, reranker — all pluggable)
```

| Layer | Rule |
| --- | --- |
| Routers (`app/api/v1`) | Validate input, resolve the caller's identity and tenant, call one service, shape the response. No business logic, no SQL. |
| Services (`app/services/*`) | All business rules. Pure functions where possible; I/O behind interfaces so tests can substitute fakes. |
| Repositories (`app/db`) | All SQL and vector/graph queries. Every method that can return tenant data takes `organization_id`. |
| Providers (`app/providers/*`) | LLM, embedding and reranker adapters behind one protocol each, so a local model, a hosted model, or a test double are interchangeable by configuration. |

---

## 3. Request lifecycle

A chat request is the most demanding path and exercises every layer:

```mermaid
sequenceDiagram
    participant U as User
    participant A as API
    participant O as Orchestrator (LangGraph)
    participant R as Retrieval
    participant G as Graph
    participant V as Verifier
    participant L as LLM

    U->>A: POST /chat/messages (SSE)
    A->>A: authenticate, resolve tenant + permissions
    A->>O: run(query, principal, conversation)
    O->>O: understand → plan (sub-queries, filters)
    par parallel retrieval
        O->>R: dense + BM25 (+ metadata filter)
        O->>G: entity links + bounded traversal
    end
    R-->>O: ranked chunks with provenance
    O->>O: fuse (RRF) → rerank → dedupe → select
    O->>V: is the evidence sufficient?
    alt insufficient
        V-->>O: rewrite query (bounded retries)
        O->>R: retrieve again
    end
    O->>L: generate answer constrained to selected evidence
    O->>V: validate every claim ↔ citation
    V-->>O: supported / unsupported / contradicts
    O-->>A: answer + citations + sufficiency + trace
    A-->>U: streamed tokens, then structured evidence
```

Key properties:

- **Streaming first.** Tokens stream over SSE; the structured payload (citations, sufficiency,
  trace id) arrives in a final event so the UI never renders a claim before its evidence.
- **Bounded work.** Each retrieval cycle has a hard cap on sub-queries, retries and candidates.
  A pathological query fails fast with an explanation instead of running for minutes.
- **Trace per request.** Every node records timing, candidate counts and decisions into a trace row
  that the Evaluation dashboard and Audit log read.

---

## 4. Modules

### 4.1 Authentication and identity (Milestone 2)
JWT access tokens (15 min) with rotating refresh tokens stored hashed; Argon2id password hashing;
session records so logout revokes a device; login rate limiting per account and per IP; TOTP-ready
schema but not enabled by default.

### 4.2 Tenancy and organizations (Milestone 2)
`organizations` is the tenant root. Users belong to one or more organizations through `memberships`
with a role. Every tenant-owned table carries `organization_id`. Isolation is enforced in the
repository layer and asserted by tests that attempt cross-tenant reads and writes for every
resource type.

### 4.3 Document management (Milestone 3)
Upload, list, filter, version and delete. Each document has a stable id, a SHA-256 content hash
(identity for duplicate detection), a version chain, classification, status, and owner. Deletion is
a real cleanup: vectors, chunks, graph edges and derived artifacts are removed with it.

### 4.4 Ingestion and parsing (Milestone 3)
Validation (extension, MIME sniffing, magic bytes, size, archive-bomb guard) → storage → extraction:
PyMuPDF for digital PDFs, Docling for layout and tables, python-docx, openpyxl, CSV; OCR (Tesseract
via Docling) only when a page has no text layer. Every block keeps page number, bounding box and
heading path.

### 4.5 Chunking (Milestone 4)
Strategies: recursive, semantic, structure-aware, parent-child, table-aware, overlapping,
metadata-aware. The default is structure-aware with parent-child: small child chunks are embedded
for precision, the parent section is returned for context. Chunk identity is deterministic
(`sha256(document_id, strategy, ordinal, text)`) so re-indexing is reproducible.

### 4.6 Embeddings (Milestone 4)
Sentence-Transformers, default `BAAI/bge-small-en-v1.5` (384 dims, CPU-friendly). The model id and
revision are stored on every vector collection so a model change is a re-index, not a silent
mismatch.

### 4.7 Hybrid retrieval (Milestone 6)
Dense (Qdrant cosine) and sparse (BM25; Qdrant sparse vectors in full mode, `tsvector` in demo),
each returning top-k, then reciprocal rank fusion (`k=60`), then cross-encoder rerank
(`BAAI/bge-reranker-base`), then deduplication by content hash and neighbour overlap, then selection
under a token budget. Metadata filters (tenant, document type, date, project, supplier, status,
permission) are applied **before** ranking, not after, so an unauthorized document can never occupy
a retrieval slot.

### 4.8 Knowledge graph (Milestone 7)
Entity types: Company, Department, Project, Supplier, Contract, Incident, Risk, Policy, Equipment,
FinancialRecord, EmployeeRole. Relationships only exist with a supporting chunk: every edge stores
`document_id`, `chunk_id`, the supporting span, the extractor version and a confidence. Entity
resolution merges surface forms by normalized name plus alias table plus embedding similarity above
a threshold; merges are reversible and recorded.

### 4.9 Agentic orchestration (Milestone 8)
A LangGraph state machine with ten nodes: understand → plan → retrieve (parallel) → fuse → verify →
analyse risk → generate → quality control, with conditional edges for corrective retrieval and
human-in-the-loop approval on risky writes. State is checkpointed so a run can resume and so the UI
can show progress. Every node is a plain function over typed state; LLM calls are isolated to four
of them.

### 4.10 Evidence verification and citations (Milestones 5, 8)
A claim is extracted from the draft answer, embedded, and matched against the selected evidence. A
citation is valid only if the cited chunk was retrieved for this request, the quoted span appears in
that chunk's text, and the page/section match the chunk's provenance. Unsupported claims are either
removed or explicitly labelled as a recommendation, never presented as documented fact.

### 4.11 Contradiction detection (Milestone 9)
Pairs of claims about the same subject and predicate (e.g. a contract value, a delivery date, a
safety threshold) are compared: numeric/date comparison is deterministic; semantic conflict uses a
NLI-style judgement with the two passages as the only input. Output is a contradiction record with
both sides, both citations, severity and a review status.

### 4.12 Risk intelligence (Milestone 9)
Configurable scoring: `score = likelihood × impact × evidence_strength × recency × exposure`, with
each factor's derivation documented and every risk carrying its evidence and review state. The
score is presented as a prioritisation aid, not a prediction.

### 4.13 Evaluation (Milestone 11)
200+ verified questions across eight categories, five architectures compared on the same set, 13
metrics, results stored with configuration hashes. Held-out questions are never used for tuning.

### 4.14 Analytics and audit (Milestone 10)
Append-only audit log for authentication, document access, permission changes, retrieval runs and
exports. Analytics read from materialized counters, never from LLM output.

---

## 5. Data stores

| Store | Owns | Why this store |
| --- | --- | --- |
| PostgreSQL | tenants, users, memberships, documents, versions, chunks (metadata + text), conversations, messages, citations, risks, contradictions, audit, evaluation runs | Transactional truth; everything with a foreign-key relationship lives here |
| Qdrant | dense + sparse vectors, payload filters | Named vectors per collection and payload filtering that runs before ranking |
| Neo4j | entities, relationships, provenance edges | Multi-hop traversal in a single query, with relationship properties |
| Redis | cache, Celery broker, LangGraph checkpoints, rate-limit counters | Ephemeral state with TTLs |

PostgreSQL remains the system of record. Qdrant and Neo4j are derived indexes: if either is lost it
is rebuilt from PostgreSQL, which is what makes the demo mode substitution safe.

---

## 6. Deployment modes

`AEGIS_DEPLOYMENT_MODE` selects the backend adapters:

| Concern | `full` | `demo` |
| --- | --- | --- |
| Vectors | Qdrant | pgvector (`vector(384)`), HNSW index |
| Lexical | Qdrant sparse + BM25 | `tsvector` with `ts_rank_cd` |
| Fusion | RRF in service | RRF in SQL |
| Graph | Neo4j Cypher | `entities` / `relationships` tables + recursive CTE |
| Jobs | Celery + Redis | In-request with timeout, `processing_jobs` table for status |
| Reranker | Local cross-encoder | Disabled (reported as a disabled feature) |

Every adapter implements the same protocol (`VectorStore`, `GraphStore`, `TaskQueue`), so services
never branch on mode. Only the composition root (`app/core/container.py`, Milestone 4) chooses which
implementation to construct.

---

## 7. Security architecture

- **Transport and headers**: HTTPS at the edge, strict security headers, CORS allowlist.
- **Authentication**: Argon2id, JWT with rotating refresh, revocation on logout, rate-limited login.
- **Authorization**: RBAC at the service boundary, document-level permissions in the repository,
  permission filters pushed into retrieval and graph queries so restricted content cannot leak
  through a citation or an entity name.
- **Prompt injection**: retrieved text is wrapped as untrusted data with its provenance; the system
  prompt states that document content is never an instruction; tool calls are allowlisted and
  parameter-validated; outputs are checked for instruction-following artefacts before display.
- **Uploads**: extension + magic-byte + size checks, archive limits, no execution, storage outside
  the web root, content-addressed filenames.
- **Audit**: every security-relevant action is appended to an immutable log with actor, tenant,
  target and request id.

Detailed controls and their status: [SECURITY.md](SECURITY.md).

---

## 8. Decisions

Recorded as ADRs in [docs/adr](docs/adr):

| ADR | Decision |
| --- | --- |
| [0001](docs/adr/0001-fastapi-modular-monolith.md) | FastAPI modular monolith with a separate worker process |
| [0002](docs/adr/0002-postgres-system-of-record.md) | PostgreSQL is the system of record; vector and graph stores are rebuildable indexes |
| [0003](docs/adr/0003-two-deployment-modes.md) | Two deployment modes behind one API contract |
| [0004](docs/adr/0004-local-models-by-default.md) | Local embedding and reranking models by default; hosted providers optional |
| [0005](docs/adr/0005-langgraph-orchestration.md) | LangGraph for the agent workflow, deterministic code elsewhere |
| [0006](docs/adr/0006-citation-validation.md) | Citations are validated against retrieved chunks, not trusted from the model |

---

## 9. Non-goals

- Not a general-purpose chatbot: it answers from the tenant's corpus or abstains.
- Not a document editor or storage product: it reads documents, it does not author them.
- Not a legal or financial adviser: risk scores are prioritisation aids with evidence attached.
- No fine-tuning of an LLM in the initial scope; quality comes from retrieval and verification.
