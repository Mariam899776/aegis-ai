# Dependencies

Every version below was resolved from the package index on 20 December 2026 and, for the packages
installed in Milestone 1, verified by installing and running the test suite against them. Versions
are pinned exactly: a fresh clone reproduces the environment the tests were run in.

Packages marked *planned* are not installed yet. Their version is the one current in the index
today; it is pinned in `pyproject.toml` when that milestone starts, so that no unused dependency
sits in the build in the meantime.

---

## Backend runtime (installed, Milestone 1)

| Package | Version | Why this one |
| --- | --- | --- |
| `fastapi` | 0.115.6 | Async ASGI framework with Pydantic-native validation and automatic OpenAPI. Gives the documented contract the spec requires without a separate schema file. |
| `uvicorn[standard]` | 0.34.0 | ASGI server; `standard` extra brings `uvloop` and `httptools` for throughput and proper SSE flushing. |
| `pydantic` | 2.10.4 | Request/response validation and settings validation in one type system. v2's Rust core keeps validation off the critical path. |
| `pydantic-settings` | 2.7.1 | Environment-driven configuration with typed validation and fail-fast errors at boot. |
| `sqlalchemy` | 2.0.36 | ORM and query builder with typed `Mapped[]` models. 2.0 style avoids the legacy Query API. |
| `alembic` | 1.14.0 | Schema migrations generated from the SQLAlchemy metadata. |
| `psycopg[binary]` | 3.2.3 | PostgreSQL driver (v3). Binary wheel means no compiler needed in the runtime image. |
| `structlog` | 24.4.0 | Structured JSON logs with bound context (request id, tenant, user) that survive through call stacks. |
| `python-multipart` | 0.0.20 | Multipart parsing for document upload (used from Milestone 3). |
| `tenacity` | 9.0.0 | Bounded retry with backoff for external calls (LLM, embedding, OCR). |

## Backend development (installed)

| Package | Version | Why |
| --- | --- | --- |
| `pytest` | 8.3.4 | Test runner. |
| `pytest-asyncio` | 0.25.0 | Async test support for endpoint and pipeline tests. |
| `pytest-cov` | 6.0.0 | Coverage, used as a guard on critical modules rather than a target number. |
| `httpx` | 0.28.1 | Test client transport and, later, the HTTP client for provider calls. |
| `ruff` | 0.8.4 | Lint and format in one fast binary; replaces flake8/isort/black. |
| `mypy` | 1.14.0 | Static typing on service and repository layers. |

## Backend planned

| Package | Version today | Milestone | Why |
| --- | --- | --- | --- |
| `langgraph` | 1.2.25 | 8 | Explicit state machine for the agent workflow: conditional edges, checkpointing, human-in-the-loop interrupts. Chosen over a hand-rolled loop because resumability and inspectable state are requirements, and over CrewAI/AutoGen because those hide the control flow the spec needs to be deterministic. |
| `langchain-core` | 1.7.7 | 5 | Prompt templates, document/retriever interfaces, and the splitter base classes. Not LangChain chains: the orchestration is ours. |
| `langchain-text-splitters` | 1.1.3 | 4 | Recursive and semantic splitters used as baselines to compare against the structure-aware chunker. |
| `qdrant-client` | 1.20.1 | 4 | Dense and sparse named vectors with payload filters, which is what lets permission and metadata filters run before ranking. |
| `pgvector` | 0.5.1 | 4 | SQLAlchemy type for demo-mode vectors. |
| `neo4j` | 6.4.1 | 7 | Official driver; parameterised Cypher only, never string-built queries. |
| `celery` | 5.7.0 | 3 | Task queue for ingestion; retries with backoff and per-task routing to a parsing queue. |
| `redis` | 8.1.0 | 2 | Broker, cache and LangGraph checkpointer backend. |
| `pymupdf` | 1.28.2 | 3 | **Installed.** Fast digital-PDF text, page geometry and page rendering for OCR. |
| `python-docx` | 1.2.0 | 3 | **Installed.** DOCX paragraphs, styles and tables with heading levels preserved. |
| `openpyxl` | 3.1.5 | 3 | **Installed.** XLSX sheets with cell ranges, one page per sheet. |
| `pytesseract` | 0.3.13 | 3 | **Installed.** Thin wrapper over the Tesseract binary; the binary itself is installed in the image (`tesseract-ocr`, `tesseract-ocr-ara`). |
| `pillow` | 12.3.0 | 3 | **Installed.** Greyscale conversion and contrast stretch before OCR. |
| `docling` | 2.159.1 | 3 | Layout-aware PDF/DOCX parsing with table structure and reading order. Chosen over pure PyMuPDF for layout because tables and headings are what chunking depends on. |
| `sentence-transformers` | 6.3.0 | 4 | Local embedding and cross-encoder inference on CPU. |
| `rank-bm25` | 0.2.2 | 6 | Reference BM25 for the baseline comparison; production BM25 uses Qdrant sparse vectors or Postgres `tsvector`. |
| `tiktoken` | 0.14.0 | 4 | Token counting for chunk sizing and context budgeting. |
| `ragas` | 0.4.4 | 11 | Faithfulness, answer relevancy, context precision/recall implementations, used as one input among several; every metric is also computed by our own harness so the numbers do not depend on a library's prompt. |
| `fastembed` | 0.9.1 | 4 | The embedding runtime: ONNX Runtime, no PyTorch, no API key, no GPU. `BAAI/bge-small-en-v1.5` produces 384 dimensions in ~2 s including model load. |

## Models

| Role | Default | Size | Why |
| --- | --- | --- | --- |
| Embeddings | `BAAI/bge-small-en-v1.5` | 33M params, 384 dims | Runs on CPU at usable speed, strong on retrieval benchmarks for its size, and small enough that a full corpus re-index is minutes not hours. A larger model is a config change plus a re-index; the model id and revision are stored with every vector. |
| Reranker | `BAAI/bge-reranker-base` | 278M params | Cross-encoder reranking is the single largest quality gain per unit of compute in the pipeline. Base rather than large so that reranking 40 candidates stays under a second on CPU. |
| Generation | configurable; local by default | - | No hosted API key is required anywhere. The provider interface accepts any OpenAI-compatible endpoint (Ollama, vLLM, LM Studio) so a reviewer can run the full system offline. |

## Frontend (installed, Milestone 1)

| Package | Version | Why |
| --- | --- | --- |
| `react` / `react-dom` | 19.3.1 | Concurrent rendering; the chat stream benefits from it. |
| `typescript` | 7.1.2 | Types across the whole client. |
| `vite` | 8.4.4 | Fast dev server and a small production bundle. |
| `tailwindcss` + `@tailwindcss/vite` | 4.3.5 | Utility CSS with design tokens declared in CSS, which keeps the palette in one file. |
| `react-router-dom` | 7.18.8 | Client routing with nested layouts. |
| `@tanstack/react-query` | 5.108.9 | Server-state cache, request deduplication and polling for the processing monitor. |
| `zustand` | 5.1.0 | Small client-state store for UI preferences; deliberately not used for server data. |
| `framer-motion` | 15.0.3 | Page and panel transitions, kept subtle. |
| `recharts` | 3.11.3 | Charts for analytics and risk dashboards (Milestones 9-12). |
| `@radix-ui/react-slot` | 1.5.4 | Primitive used by the shadcn-style `Button` (`asChild`), with the accessibility work already solved. |
| `class-variance-authority`, `clsx`, `tailwind-merge` | 0.7.1 / 2.1.1 / 3.7.3 | Variant API and class merging for the component set. |
| `lucide-react` | 1.94.0 | Icon set with consistent stroke geometry. |
| `@fontsource-variable/inter` | 5.3.2 | Self-hosted variable font: no external request, no layout shift, no third-party dependency at runtime. |

**shadcn/ui** is used as a convention, not a runtime dependency: the primitives in
`frontend/src/components/ui/` follow its structure (Radix behaviour + `cva` variants + Tailwind
tokens) and can be replaced by the CLI-generated versions without changing call sites.

## Graph visualisation

`React Flow` versus `Cytoscape.js` is decided in Milestone 7, when the node/edge volume of a real
subgraph is known. React Flow is the default candidate for its React-native node rendering and
straightforward interaction model; Cytoscape is the fallback if layout performance becomes the
constraint on subgraphs above a few thousand edges. Either way the API returns the same subgraph
shape, so the choice does not affect the backend.

## Infrastructure images

| Image | Tag | Why |
| --- | --- | --- |
| `pgvector/pgvector` | `1.0.0-pg17` | PostgreSQL 17 with the vector extension preinstalled, so one container serves full and demo mode. |
| `qdrant/qdrant` | `v1.20.4` | Vector store with named dense/sparse vectors. |
| `neo4j` | `5.26.35-community` | LTS line; community edition is sufficient for a single-node deployment. |
| `redis` | `8.2.13-alpine` | Broker and cache. |
| `python` | `3.12-slim` | Runtime base. 3.12 rather than 3.13 because the ML wheels the later milestones need (torch, onnxruntime) lag the newest interpreter. |
| `node` | `22.24-alpine` | Frontend build stage (LTS). |
| `nginx` | `1.30.9` | Serves the built SPA, proxies `/api`, disables buffering for SSE. |

## Deliberately not used

| Rejected | Reason |
| --- | --- |
| LangChain chains / agents | Hides control flow; the spec requires explicit nodes, bounded retries and inspectable state. LangGraph gives that with the same ecosystem. |
| LlamaIndex | Strong ingestion defaults, but its retrieval abstractions would sit between our code and the ranking logic we need to instrument and evaluate. |
| Pinecone / Weaviate cloud | Paid, and the project must run offline with no card. |
| MongoDB / Elasticsearch | A second database would split the system of record; Postgres `tsvector` covers the demo lexical case. |
| Prisma / Django ORM | Python stack with an explicit repository layer was chosen; SQLAlchemy 2.0 is the typed option. |
| Next.js | The frontend is a static SPA behind a separate API; server rendering adds deployment constraints for no benefit here. |

---

## Agent loop (installed, Milestone 8)

| Package | Version | Why this one |
| --- | --- | --- |
| `langgraph` | 0.2.60 | The state machine the spec names for the agentic loop. It brings conditional edges, interrupts for human approval, and a checkpoint interface, which are the three things the milestone needs and the three things a hand-written loop would have to grow. |
| `langgraph-checkpoint-postgres` | 2.0.9 | Stores a run's state in the same PostgreSQL the rest of the system uses, so a run paused for approval survives a restart and can be resumed by another process. |
| `langchain-core` | 0.3.86 | Transitive dependency of `langgraph`; pinned explicitly so the tree is fixed rather than resolved at install time. |

This is the largest dependency addition in the project: twenty packages arrive with it, including
`langsmith`, `orjson` and `psycopg-pool`. That cost is stated rather than hidden. The alternative was
a hand-written state machine of roughly the same size as `app/services/agent/graph.py` with no
checkpointer, no interrupt primitive, and no way to resume a run without inventing all three. The
spec names LangGraph, and the trade is defensible; it is still the biggest thing in the lockfile that
is not strictly about documents, retrieval or storage.

Nothing in the agent path calls an external model. The nodes are deterministic functions and the
composition step is the extractive composer from Milestone 5, so no API key or card is involved and
the graph can run on a free machine.
