# AEGIS AI

Document question answering where every citation is checked against what was actually retrieved.
Six of thirteen planned milestones are built; the rest is documented design in the roadmap below.

Today it ingests contracts, financial reports, project documentation, supplier reports, incident
reports, safety policies, technical manuals, compliance documents and audit reports; extracts their
structure; builds an evidence-backed knowledge graph; retrieves across dense, sparse and graph
signals; and produces answers where **every factual claim is traceable to the exact passage that
supports it**.

If the evidence does not support an answer, it says so. It does not fill the gap.

The longer-term ambition, once the remaining milestones land, is an enterprise intelligence and
risk platform that also detects contradictions and scores operational risk across a document set.
That work is not built yet and is tracked milestone by milestone in the roadmap.

---

## What makes this different from a RAG tutorial

| Typical tutorial app | AEGIS AI |
| --- | --- |
| Embed chunks, cosine search, answer | Hybrid dense + BM25 with reciprocal rank fusion, metadata filtering, query decomposition, cross-encoder reranking, deduplication |
| Flat chunking | Structure-aware, parent-child, table-aware chunking that keeps page and section provenance |
| Citations typed by the model | A citation engine that validates every cited chunk against what was actually retrieved, and refuses unsupported claims |
| Confidence from the LLM | Evidence sufficiency rules, bounded corrective retrieval, and explicit abstention |
| One retriever | Knowledge graph traversal fused with vector retrieval, every edge carrying its source |
| No measurement | A 200+ question verified benchmark comparing five architectures on 13 metrics |
| Single-tenant demo | Tenant isolation, document-level permissions, permission-aware retrieval *and* graph traversal, with isolation tests |

---

## Status

Milestones 1 to 6 of 13 are complete: architecture and foundation, authentication and tenancy,
document ingestion and parsing, advanced chunking and embeddings, answers with validated
citations, then hybrid retrieval with a measured comparison of the modes.
Everything below the "Milestone 1" line is documented design, not shipped code. The
[roadmap](docs/ROADMAP.md) states what each milestone delivers and what is verified at the end of it.

| Milestone | Scope | Status |
| --- | --- | --- |
| 1 | Architecture and project foundation | **Done** |
| 2 | Authentication and database infrastructure | **Done** |
| 3 | Document ingestion and parsing | **Done** |
| 4 | Advanced chunking and embeddings | **Done** |
| 5 | Basic RAG and citations | **Done** |
| 6 | Hybrid retrieval and reranking | **Done** |
| 7 | Knowledge graph RAG | **Done** (relational traversal; no Neo4j by design) |
| 4 | Advanced chunking and embeddings | Planned |
| 5 | Basic RAG and citations | Planned |
| 6 | Hybrid retrieval and reranking | Planned |
| 7 | Knowledge graph RAG | Planned |
| 8 | Agentic RAG and corrective retrieval | Planned |
| 9 | Risk intelligence and contradiction detection | Planned |
| 10 | Enterprise security and audit | Planned |
| 11 | RAG evaluation and benchmarking | Planned |
| 12 | Frontend integration | Planned |
| 13 | Testing and deployment | Planned |

The dashboard reads this from the API, so the interface cannot claim a capability the backend does
not have.

---

## Architecture at a glance

```mermaid
flowchart TB
  subgraph Client
    SPA["React + TypeScript SPA<br/>Vite · Tailwind · shadcn/ui"]
  end

  subgraph API["FastAPI (API layer)"]
    R["Routers /api/v1"]
    S["Services (business logic)"]
    P["Repositories (data access)"]
  end

  subgraph Workers["Celery workers"]
    ING["Ingestion · OCR · parsing"]
    EMB["Chunking · embeddings"]
    GR["Graph extraction"]
  end

  subgraph Stores
    PG[("PostgreSQL<br/>tenants · users · documents<br/>chunks · conversations · audit")]
    QD[("Qdrant<br/>dense + sparse vectors")]
    NEO[("Neo4j<br/>entities · relationships")]
    RD[("Redis<br/>cache · queues · checkpoints")]
  end

  subgraph RAG["Retrieval and reasoning"]
    HR["Hybrid retrieval<br/>dense + BM25 + RRF"]
    RR["Cross-encoder rerank"]
    GQ["Graph traversal"]
    LG["LangGraph workflow<br/>plan → retrieve → verify → answer"]
  end

  SPA -->|REST + SSE| R --> S --> P
  P --> PG
  S --> HR --> QD
  S --> GQ --> NEO
  S --> LG
  HR --> RR --> LG
  S --> RD
  Workers --> PG
  Workers --> QD
  Workers --> NEO
```

Full design, including the request lifecycle, ingestion pipeline, agent graph, citation validation
and the hosted-demo degradation map: [ARCHITECTURE.md](ARCHITECTURE.md).

---

## Repository layout

```
aegis-ai/
├── backend/               FastAPI application, domain services, migrations, tests
│   ├── app/
│   │   ├── api/v1/        HTTP routers (thin; no business logic)
│   │   ├── core/          config, logging, errors, middleware
│   │   ├── db/            declarative base, session management, models
│   │   ├── schemas/       Pydantic request/response models
│   │   └── services/      business logic, one package per module
│   ├── alembic/           schema migrations
│   └── tests/             unit, integration, security, retrieval tests
├── frontend/              React + TypeScript single-page application
├── infrastructure/        container configs, database init, monitoring
├── evaluation/            verified question set, harness, results
├── sample_data/           synthetic enterprise corpus generator
├── scripts/               developer and operations entrypoints
├── docs/                  architecture, API, database, roadmap, risks, ADRs
├── docker-compose.yml     full local stack
└── .github/workflows/     CI: lint, tests, frontend build, container build
```

---

## Run it

### Full stack (Docker Compose)

Requires Docker with Compose v2 and about 6 GB of free memory (Neo4j and Qdrant are the heavy
parts).

```bash
cp .env.example .env
# Generate the one required secret:
python3 -c "import secrets; print('AEGIS_SECURITY_JWT_SECRET=' + secrets.token_urlsafe(48))" >> .env

docker compose up --build
```

| Service | URL |
| --- | --- |
| Frontend | http://localhost:5173 |
| API | http://localhost:8000 |
| API docs (OpenAPI) | http://localhost:8000/docs |
| Qdrant dashboard | http://localhost:6333/dashboard |
| Neo4j browser | http://localhost:7474 |

Migrations run automatically on API start (`alembic upgrade head`).

### Backend only (no Docker)

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest                 # unit tests need no services
.venv/bin/uvicorn app.main:app --reload
```

### Frontend only

```bash
cd frontend
npm install
npm run dev                      # proxies /api to http://localhost:8000
```

---

## Hosted demo mode

The full stack cannot run on free hosting: Neo4j, Qdrant and a worker fleet all need more memory
than any free tier provides. Rather than fake the stack, the same codebase runs in a second
deployment mode behind the same API contract:

| Capability | Full mode | Demo mode |
| --- | --- | --- |
| Relational store | PostgreSQL (local container) | PostgreSQL (Neon free tier) |
| Vector search | Qdrant, dense + sparse named vectors | pgvector + Postgres full-text search |
| Lexical search | Qdrant sparse vectors + BM25 | Postgres `tsvector` BM25-style ranking |
| Knowledge graph | Neo4j | Relational entity/relationship tables with recursive CTEs |
| Background jobs | Celery + Redis | In-request execution with an explicit timeout |
| Cross-encoder reranking | Local BGE cross-encoder | Disabled and reported as such |
| Streaming answers | SSE | SSE |

`GET /api/v1/system/info` reports the active mode and each feature flag, and the UI labels what is
off instead of hiding it. Nothing in demo mode requires a paid account, a card or an API key.

---

## Tests

```bash
cd backend && .venv/bin/pytest -q          # unit tests only: no database needed
cd frontend && npm run build               # type-check + production build
```

Database tests (authentication, tenancy, isolation) need a PostgreSQL. Without Docker:

```bash
cd backend
python scripts/local_pg.py                 # throwaway PostgreSQL on a unix socket
# in another shell:
AEGIS_TEST_DB_URL='postgresql+psycopg://postgres@/aegis?host=/tmp/aegis-pg' .venv/bin/pytest
```

With Docker, point `AEGIS_TEST_DB_URL` at the compose Postgres instead. CI runs the full suite
against a service container.

Current results are recorded per milestone in [docs/ROADMAP.md](docs/ROADMAP.md). Numbers in that
file are copied from real runs, not estimated.

---

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) - components, pipelines, agent workflow, degradation map
- [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) - every pinned version and why it was chosen
- [docs/DATABASE.md](docs/DATABASE.md) - schema, tenancy model, indexes
- [docs/API.md](docs/API.md) - the full `/api/v1` contract, group by group
- [docs/ROADMAP.md](docs/ROADMAP.md) - milestones, acceptance criteria, recorded results
- [docs/RISKS.md](docs/RISKS.md) - technical risks and cost constraints
- [SECURITY.md](SECURITY.md) - threat model and controls
- [docs/adr/](docs/adr/) - architecture decision records

## Sample corpus

`sample_data/corpus/` holds a synthetic enterprise corpus generated by
`scripts/generate_corpus.py`: two contracts, three incident reports (one of them a
scan with no text layer), two supplier reports, a technical manual, an audit
report, two safety policies (one superseded), a compliance register and a
financial workbook. Every company, supplier and figure is invented, so the corpus
is safe to publish. It contains planted contradictions, an outdated policy and a
missing certificate, which is what later milestones need to demonstrate
contradiction detection and risk analysis.

## Data

All content in this repository is synthetic or drawn from openly licensed public datasets. No
confidential company documents are included, and the ingestion path is designed so a user cannot
accidentally publish private material through the sample corpus.

## License

MIT.
