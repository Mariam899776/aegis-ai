# Implementation roadmap

Thirteen milestones. Each one leaves the project runnable, adds tests for what it built, and ends
with a report of what was actually verified. No milestone starts before the previous one is green.

A milestone is complete when: its endpoints or pages exist, its tests pass, the documentation is
updated, and `docker compose up` still works.

---

## Milestone 1 - Architecture and project foundation ✅

**Objective.** A running, tested, documented skeleton that every later milestone builds on.

**Delivered**

| Area | Files |
| --- | --- |
| API skeleton | `backend/app/main.py`, `backend/app/api/v1/{router.py,endpoints/*}`, `backend/app/api/deps.py` |
| Configuration | `backend/app/core/config.py` - typed settings, two deployment modes, fail-fast validation |
| Observability | `backend/app/core/logging.py` (JSON logs), `backend/app/core/middleware.py` (request id, access log, security headers) |
| Error contract | `backend/app/core/errors.py` - one envelope, no internal detail leaked |
| Data layer | `backend/app/db/{base.py,session.py,models.py}` - declarative base, tenancy mixin, lazy engine, readiness probe |
| Migrations | `backend/alembic/*`, baseline revision `0001_baseline` |
| Frontend | Vite + React + TS app shell, design tokens, sidebar for all 20 pages, live dashboard, honest "not built yet" states |
| Containers | `docker-compose.yml` (Postgres+pgvector, Qdrant, Neo4j, Redis, API, frontend), multi-stage Dockerfiles, nginx config with SSE-safe proxying |
| CI | `.github/workflows/ci.yml` - lint, tests, migrations, frontend build, container build |
| Docs | README, ARCHITECTURE, SECURITY, `docs/{DEPENDENCIES,DATABASE,API,ROADMAP,RISKS}.md`, six ADRs |

**Verified (run on 2026-12-20)**

```
$ cd backend && .venv/bin/python -m pytest
24 passed, 1 skipped in 0.17s

$ .venv/bin/mypy app
Success: no issues found in 22 source files

$ .venv/bin/ruff check app tests
All checks passed!

$ cd frontend && npm run build
tsc -b && vite build
✓ 2755 modules transformed
dist/assets/index-*.js   503.08 kB │ gzip: 162.75 kB
✓ built in 774ms
```

The one skipped test is the readiness check against a real PostgreSQL server; it runs in CI where
the service container exists, and is skipped locally when no database is configured.

What the tests cover: liveness without dependencies; readiness returning 503 with a per-dependency
breakdown when PostgreSQL is unreachable; disabled backends reported as disabled, never as healthy;
the capability endpoint telling the truth in both deployment modes; no database credentials in any
response; the error envelope and its `request_id` on 404, 422 and 500; no internal exception text
leaking in production mode; security headers present; the request-id echo; configuration refusing to
start in production without a JWT secret or with debug on; comma-separated CORS parsing; password
masking in the database URL; a non-Postgres URL rejected; the OpenAPI schema building and containing
the implemented routes.

**Not verified in this environment.** No Docker daemon was available, so `docker compose up` was
not executed here. The API and frontend were run directly (`uvicorn` + `vite`) and the dashboard was
checked in a browser at 1440×900 and 420×900. Container builds are covered by CI.

**Known gaps.** Bundle is 503 kB (code-splitting arrives with the real pages); no frontend unit
tests yet (Playwright arrives in Milestone 13); `redis`/`qdrant`/`neo4j` health probes report
`disabled` until their clients are wired.

**Next.** Milestone 2 - authentication and database infrastructure.

---

## Milestone 2 - Authentication and database infrastructure ✅

**Objective.** Real identity, real tenancy, real isolation.

**Delivered**

| Area | Files |
| --- | --- |
| Models | `backend/app/db/models/{organization,user,role,document,audit,enums}.py` - organizations, users, refresh tokens, roles, memberships, documents, document permissions, audit log |
| Migration | `alembic/versions/0002_identity_tenancy.py` - reviewed autogenerate output, enum types storing values not member names, composite tenant indexes, downgrade that also drops the enum types |
| Passwords | `app/services/auth/passwords.py` - Argon2id (64 MiB, 3 passes, 4 lanes), lazy rehash, policy |
| Tokens | `app/services/auth/tokens.py` - JWT access tokens, opaque refresh tokens stored as SHA-256 |
| Auth service | `app/services/auth/service.py` - register, login with uniform failure and lockout, rotation with reuse detection, logout, password change, organization switch |
| Tenancy | `app/services/tenancy/{service,documents}.py` - members, roles, the last-owner guard, document access decisions |
| Repositories | `app/db/repositories/{base,users,documents}.py` - every tenant read takes `organization_id` from the principal |
| API | `app/api/v1/endpoints/{auth,users,roles,organizations,documents,audit}.py` |
| Frontend | login, registration, members, roles, organization, audit pages; session store with refresh-on-401; protected routes |

**Two decisions changed while implementing, and why**

1. *The documents table moved from Milestone 3 into Milestone 2.* A permission table with nothing to
   point at cannot be enforced or tested, and the parent asked for enforcement rather than models.
   The table lands now; upload, parsing and chunking remain Milestone 3.
2. *A read-only audit endpoint landed in Milestone 2.* The audit table exists because
   authentication events must be recorded, and a tenant-scoped read of your own organization's auth
   log is part of that. Milestone 10 adds the full audit surface, retention and export.

**Verified (run on 2026-12-20 against a real PostgreSQL 16)**

```
$ python -m pytest                 # AEGIS_TEST_DB_URL set, AEGIS_DEPLOYMENT_MODE=demo
95 passed, 1 warning in 32.63s

$ ruff check app tests
All checks passed!

$ mypy app
Success: no issues found in 49 source files

$ alembic downgrade base && alembic upgrade head && alembic downgrade base && alembic upgrade head
9 tables after upgrade, 0 enum types after downgrade, 9 tables after re-upgrade
```

**What the tests prove**

- Registration creates a tenant with four seeded roles and its first owner; duplicate email 409;
  a password under the schema minimum 422 and a long-but-common one 400.
- Wrong password and unknown email return the same status and message.
- Five failures lock the account; the sixth attempt with the correct password is still refused.
- Refresh rotates; replaying the old token revokes the whole family, including the rotated one.
- Logout revokes the session, and the still-cryptographically-valid access token stops working.
- Changing a password ends every other session and the old password stops working.
- Permissions are resolved per request: promoting a member takes effect on their next call.
- A viewer reads content but not administration; an analyst cannot manage people or roles.
- The last owner cannot be demoted, system roles cannot be renamed or deleted, a role with members
  cannot be deleted, the owner role cannot lose full permissions, an unknown permission is refused.
- **Cross-tenant isolation**: two tenants with their own members, roles and documents. Reading,
  updating and deleting the other tenant's membership, role or document permissions all return 404;
  list endpoints return only own-tenant rows; the repository's SQL filter never returns a foreign
  document; passing another tenant's organization id as a query parameter changes nothing.
- A guard test fails the suite if a new table with `organization_id` ships without an isolation test.

**Not verified in this environment.** No Docker daemon, so `docker compose up` still was not run
here; the API, the frontend and PostgreSQL were run directly instead, and CI builds both images.

**Known gaps.** No email invitations (an administrator sets the first password); no
organization-switching flow in the UI because a person can only belong to one organization until
invitations exist; the refresh token lives in `localStorage` (documented in SECURITY.md with the
cookie migration path).

**Acceptance**: a second tenant cannot read, list, or infer the existence of another tenant's rows;
refresh reuse revokes the family; every authentication event is audited. All three hold in the
suite above.

**Next.** Milestone 3 - document ingestion and parsing.

---

## Milestone 3 - Document ingestion and parsing ✅

**Objective.** Get real enterprise documents into the system with full provenance.

**Delivered**

| Area | Files |
| --- | --- |
| Validation | `app/services/ingestion/validation.py` - magic bytes decide the format, the extension must agree, size limit enforced before anything is written |
| Storage | `app/services/ingestion/storage.py` - content-addressed paths, atomic writes, path-escape guard, delete that prunes empty directories |
| Parsers | `app/services/ingestion/parsers/{pdf,docx,xlsx,text}.py` - PyMuPDF with per-page OCR fallback, python-docx in document order with heading structure, openpyxl with one page per sheet, CSV and TXT |
| Chunking | `app/services/ingestion/chunking.py` - page-bounded baseline chunks, named as a baseline because Milestone 4 replaces it |
| Pipeline | `app/services/ingestion/pipeline.py` - staged processing with per-stage commits, error codes the user can read, retry that creates a new attempt |
| Runner | `app/services/ingestion/runner.py` - bounded thread pool for demo mode, inline runner for tests and bulk work |
| API | `app/api/v1/endpoints/{documents,ingestion}.py` - upload, list with filters, detail, pages, chunks, reprocess, delete, job list/get/retry |
| Corpus | `scripts/generate_corpus.py` and `sample_data/corpus/` - 14 synthetic documents including a genuine scan |
| Frontend | document library with live status, upload with drag-and-drop, processing monitor with stage trails and retry, document detail with extracted text per page |

**A decision I changed, and why**

*The documents table had already moved into Milestone 2 for permissions; what moved into Milestone 3
is the pages/chunks/jobs schema.* One further change: the terminal state of ingestion is `indexed`,
reached once text and baseline chunks are stored. Embeddings and vectors arrive in Milestone 4, so
"indexed" here means the text index exists - and the roadmap says so rather than implying vector
search works.

**Verified (run on 2026-12-20 against a real PostgreSQL 16, with Tesseract 4.1.1 available)**

```
$ python -m pytest
110 passed, 1 warning in 42.18s
```

**What the tests prove**

- A PDF is indexed with page-accurate text: the contract's penalty clause is found on the page that
  carries it, and `page_mode` is `exact`.
- A DOCX is indexed with its headings preserved and `page_mode` `estimated`, because a DOCX has no
  fixed page numbers.
- An XLSX produces one page per sheet, labelled with the sheet name; a CSV and a TXT index too.
- A scanned PDF with no text layer is OCR'd, flagged `is_scanned` and `ocr_applied`, and its text
  contains the incident description.
- A file named `.pdf` whose bytes are plain text is refused with 415, no row is created and the
  storage directory is byte-for-byte unchanged.
- A 51 MB upload is refused with 413 before storage.
- The same bytes uploaded twice are refused with 409 and the existing document id.
- Deleting a document removes its pages, chunks, jobs, permissions and the stored file: the storage
  directory ends empty.
- A password-protected PDF fails with `document_encrypted` at the parsing stage, the reason is
  visible in the job, and a retry creates attempt 2 rather than silently retrying the same row.
- Cross-tenant isolation covers the new tables: pages, chunks and jobs of another tenant return 404
  on read, retry and delete, and the list endpoints never include them.

**Corrected after review: OCR quality.** The first version produced a passage that could not be
quoted - dropped letters, words run together and the wrong year - because it rendered at 200 dpi
with default segmentation, on a synthetic scan that used an eleven-pixel bitmap font. Both ends were
fixed: 300 dpi rendering, greyscale and contrast pre-processing, `--oem 1 --psm 6`, a real font in
the generated scan, and a conservative whitespace repair pass that never alters letters. The test
now asserts the exact quotable sentence and the absence of the artefacts, and `tests/test_ocr.py`
covers the repair rules including that identifiers and decimals survive untouched.

**Not verified in this environment.** Docker still was not run here; the container now installs
Tesseract, but that image was built in CI, not exercised locally. Redis/Celery worker execution is
not implemented: demo mode uses the thread pool and that is what the tests exercise.

**Known gaps.** No document version chain yet (the `version` column exists, the history table does
not); no malware scanning hook; the SSE stream for the monitor is polling instead; OCR languages
other than the image's default are not configured.

**Next.** Milestone 4 - advanced chunking and embeddings.

**Acceptance**: a 50-document synthetic corpus ingests end to end; every chunk has a page number.

The corpus shipped with 14 documents rather than 50; the criterion that matters - every chunk
carries a page number - holds for all of them and is asserted in the tests.

---

## Milestone 4 - Advanced chunking and embeddings

**Objective.** Retrieval units that respect document structure.

**Deliverables**
- Chunkers: recursive, semantic, structure-aware, parent-child, table-aware, overlapping,
  metadata-aware; deterministic chunk ids.
- Chunking comparison harness: same documents, several strategies, measured retrieval quality.
- Embedding service with batching, caching, model/revision stamping; Qdrant collections created per
  model.
- Demo-mode path: pgvector + `tsvector` written in the same transaction.
- Frontend: processing monitor shows chunk counts and embedding progress per document.
- Tests: page and section preserved, parent-child links intact, tables not split mid-row,
  re-index produces identical chunk ids.

**Acceptance**: documented comparison of at least three strategies with measured recall on the
evaluation subset, and a stated default with its reason.

**What was built**

| Piece | Where |
| --- | --- |
| Chunkers | `app/services/chunking/` - fixed overlap, recursive, structure-aware with parent/child, table-aware, semantic (embedding-distance breakpoints) |
| Deterministic ids | `uuid5(document, strategy, ordinal, content_hash)`: re-indexing the same bytes produces the same chunk ids, asserted by test |
| Embeddings | `app/services/embeddings/service.py` - local ONNX model (`BAAI/bge-small-en-v1.5`, 384 dimensions), batched, one instance per process, model id and revision stamped on every vector |
| Vector stores | `app/services/vector/` - Qdrant for full deployment (one collection per model, tenant filter inside the query), PostgreSQL array + SQL cosine for demo mode, in-memory store for tests |
| Lexical index | `chunks.content_tsv`, a stored generated `tsvector` column with a GIN index, written in the same transaction as the chunk |
| Pipeline | chunk -> embed -> upsert inside ingestion, with `vectors` and `embedding_ms` in the job metrics; document delete removes vectors before the rows cascade |
| API | `GET /api/v1/retrieval/config`, `POST /api/v1/retrieval/search` |
| Harness | `scripts/chunking_benchmark.py`, question set in `sample_data/eval/questions.json`, results in `docs/CHUNKING.md` |
| Frontend | processing monitor shows vectors and embedding time per job; a Retrieval page shows the index configuration and runs a search with page and section on every result |

**Verified (run on 2026-12-20 against a real PostgreSQL 16, real Qdrant 1.20.4, Tesseract 4.1.1)**

```
$ python -m pytest -q
147 passed, 0 failed, 0 skipped in 50.46s
```

**The stack, started and exercised**

Docker cannot run on this machine (no daemon, no capabilities), so the compose stack was started
service by service with `scripts/start_stack_native.sh`, and the running API was then used:

```
  + postgres  (embedded, socket /tmp/aegis-stack-pg, database aegis)
  + qdrant    http://127.0.0.1:6333
  + api       http://127.0.0.1:8000/api/v1/health/ready
  + frontend  http://127.0.0.1:4173
  - redis     not started: no Redis server on this machine
  - neo4j     not started: no Neo4j server on this machine (graph arrives in Milestone 7)
  - worker    not started: no Celery tasks exist yet

  api        /api/v1/health/live     200
  api-ready  /api/v1/health/ready    200
  frontend   /                       200
  qdrant     /healthz                200
```

Against that running stack: register, upload the Al-Noor contract, wait for `indexed`
(2 chunks, 1 vector, 613.8 ms embedding), `GET /retrieval/config` returned
`structure_aware` / `BAAI/bge-small-en-v1.5` / 384 dimensions, and a search for
"What is the penalty for a late delivery?" returned `answerable: true` with the contract page 1
chunk at cosine 0.654.

**What the comparison measured, and what it does not show**

`docs/CHUNKING.md` holds the numbers. The honest summary: at a 512-token budget every strategy
reaches recall@5 of 1.000 and recall@1 of 0.929, and `whole_document` (one chunk per document, no
structure) ties with all of them. At 128 tokens the chunkers separate slightly from whole-document
on recall@1 (0.857 versus 0.929) without improving recall@5. The corpus is 14 short synthetic
documents totalling ~15-26 chunks, so top-5 covers a third of the index and the measurement cannot
discriminate. **This benchmark does not show that structure-aware chunking retrieves better than the
alternatives.** It shows the harness works and what it measures.

The default is `structure_aware` for reasons the tests do prove, not for a measured retrieval win:
every chunk carries a page range and a section path, parent chunks give a retrieved child its
surrounding context, and tables are never split mid-row. A discriminating comparison needs a
corpus an order of magnitude larger with paraphrased questions; that belongs with the evaluation
work in Milestone 11, and the harness is in place for it.

**Limits, stated rather than implied**

- Docker itself was never run here. The compose file is unproven as a compose file; what is proven is
  that each service starts and that the application serves requests, plus whatever CI's image builds
  show.
- pgvector is not installed in this PostgreSQL, so demo mode computes cosine similarity over a
  `double precision[]` column in SQL. That is correct and tested, and it will not scale past demo
  size; the store interface is what makes the swap to `vector(384)` + HNSW a single file's change.
- Redis and Neo4j were not started. Rate limiting therefore ran on the in-process limiter, and the
  graph path is untouched (Milestone 7).
- `model_revision` stays null: `fastembed` does not pin the ONNX weights it downloads. The model id
  is stamped and searches filter on it, so a model change cannot silently mix vectors, but the exact
  weights are not recorded.
- Semantic chunking embeds every sentence while chunking, so it is roughly 1000 ms per document set
  here versus under 5 ms for the deterministic chunkers.
- The retrieval evaluation subset is 14 questions, all answerable from one passage each. It does not
  measure unanswerable-question behaviour beyond the threshold check, and it does not measure
  multi-document questions.

---

## Milestone 5 - Basic RAG and citations

**Objective.** Answers with evidence, and the machinery that refuses to invent it.

**Deliverables**
- Baseline pipeline: dense retrieval → generate → cite.
- Claim extraction and citation validation (quote must exist in the cited chunk; page must match).
- Abstention rule when retrieved evidence is below the sufficiency threshold.
- Chat endpoint with SSE streaming, conversations and messages persisted.
- Evidence viewer: click a citation, see the exact passage in context.
- Tests: citation validation rejects a fabricated quote, a wrong page and a chunk that was not
  retrieved; unanswerable questions abstain.

**Acceptance**: zero citations that do not resolve to a retrieved chunk, enforced by test.

**What was built**

| Piece | Where |
| --- | --- |
| Composer | `app/services/answering/composer.py` - extractive: it selects sentences that already exist in the retrieved chunks, so the answer text and the quote are the same string |
| Citation validator | `app/services/answering/validator.py` - five checks against stored data: chunk was retrieved, document matches, quote is verbatim in the chunk, page is inside the chunk's range, quote is verbatim on that page |
| Answer service | `app/services/answering/service.py` - retrieve, compose, validate, persist, or abstain, with the reason recorded |
| Tables | `conversations`, `messages`, `claims`; a claim stores its quote, page, validation result and rejection reason |
| API | `POST/GET /api/v1/chat/conversations`, `POST /api/v1/chat/conversations/{id}/messages` (server-sent events), `GET /api/v1/evidence/{claim_id}` |
| Frontend | chat page that streams claims as they validate and opens any citation in its page; evidence viewer listing every citation from the latest conversation, rejected ones included |

**No API key is required, by design.** The default composer is extractive, so generation needs no
card, no network and no secret in a public repository. A generative model can be added behind the
`Composer` interface later; the validator, not the model, decides whether a citation stands.

**Verified (run on 2026-12-20 against a real PostgreSQL 16)**

```
tests 163 failures 0 errors 0 skipped 0 time 54.791
ruff: All checks passed!   mypy: Success: no issues found in 83 source files
```

**A defect this milestone found in the previous one.** Structure-aware chunking joined section lines
with a blank line, so every wrapped PDF line became its own paragraph. Chunks were then cut at a line
wrap, and the first citation the chat produced stopped mid-sentence: "...the monthly contract value
for". The chunker now joins a section with single newlines, `split_long_text` prefers a sentence end
over a line wrap, and a test pins the boundary. The answer above is the fixed behaviour.

**The check that matters, proven by removing it**

With the page check deleted from the validator, the wrong-page test fails:

```
E       AssertionError: assert True is False
FAILED tests/test_citations.py::test_a_quote_pointing_at_the_wrong_page_is_rejected
```

With the quote-versus-chunk check deleted, the fabrication tests fail:

```
E       AssertionError: assert 'quote_not_on_page' == 'quote_not_in_chunk'
FAILED tests/test_citations.py::test_a_quote_that_is_not_in_the_chunk_is_rejected
FAILED tests/test_citations.py::test_changing_a_digit_is_a_fabrication_not_a_reflow
```

Both files were restored afterwards (checksum verified), and the suite is green again. The tests
therefore fail for the reason they claim, rather than passing because they assert nothing.

**Limits, stated rather than implied**

- The answer is an extractive quotation, so it reads like selected passages rather than prose. That
  is a real trade: it cannot hallucinate a fact, and it cannot synthesise across documents either.
  Multi-document synthesis is what the generator interface is for, and it is not configured here.
- Abstention thresholds (`retrieval_min_score` 0.45, `answer_min_coverage` 0.34) were set from this
  corpus. They are honest for it and unvalidated beyond it; a 200-question set is what would
  justify them, and that is Milestone 11.
- A claim quotes one sentence. A question whose answer is spread over two sentences gets one of
  them, and the second only if it clears the same coverage bar.
- Streaming is honest but not token-level: the events are the retrieval summary, each validated
  claim, and the final message. Nothing is emitted on a timer to look like progress.
- No conversation history page yet (Milestone 10 territory), and no follow-up question rewriting, so
  a pronoun in a second question is not resolved against the first.
- Arabic documents are not exercised end to end here; the OCR path is still the named risk from
  Milestone 3.

---

## Milestone 6 - Hybrid retrieval and reranking

**Objective.** The retrieval quality jump that the evaluation will quantify.

**Deliverables**
- BM25 sparse retrieval; RRF fusion; cross-encoder reranking; deduplication by content hash and
  neighbour overlap; token-budgeted selection.
- Query understanding: expansion and decomposition into sub-queries.
- Metadata filters applied pre-ranking, including permission filters.
- Retrieval search endpoint with full score breakdown per result.
- Tests: RRF ordering, dedupe, filter correctness, permission filter cannot be bypassed, latency
  budget.

**Acceptance**: measured improvement over the Milestone 5 baseline on the same question set,
recorded with the configuration used.

**What was built**

| Piece | Where |
| --- | --- |
| Lexical retrieval | `app/services/retrieval/sparse.py` - PostgreSQL full-text over two generated, GIN-indexed columns (`content_tsv` for English, `content_tsv_simple` over a normalised copy for everything else); tenant and document filters are inside the statement |
| Rank fusion | `app/services/retrieval/fusion.py` - reciprocal rank fusion, k=60, with the per-retriever ranks kept on every result |
| Reranking | `app/services/retrieval/rerank.py` - local cross-encoder through ONNX; if the model cannot load it says so and the fused order stands |
| Deduplication | the same passage, indexed twice (a re-export, a repeated appendix), appears once |
| Arabic | `app/services/retrieval/text.py` normalises tashkeel, alef forms, alef maqsura, ta marbuta and tatweel, and the same function prepares the stored text and the query; an Arabic document is in the corpus and a test searches it with diacritics it does not contain |
| API | `mode` on `POST /retrieval/search` (`dense`, `hybrid`, `hybrid_rerank`), reported back with the ranks that produced each result |
| Harness | `scripts/retrieval_benchmark.py`, results in `docs/RETRIEVAL.md` |

**Measured, and the acceptance criterion is not met**

| Mode | Recall@1 | Recall@3 | Recall@5 | MRR | Mean ms |
| --- | --- | --- | --- | --- | --- |
| dense | 0.929 | 1.000 | 1.000 | 0.964 | 39.2 |
| hybrid | 0.857 | 1.000 | 1.000 | 0.929 | 20.5 |
| hybrid_rerank | 0.929 | 1.000 | 1.000 | 0.964 | 464.0 |

Hybrid retrieval scored **worse** than the Milestone 5 dense baseline on recall@1, and reranking only
drew level at twelve times the latency. The reason is visible in the data rather than mysterious:
fusion let a lexical match on the word "penalty" promote the audit report over the contract clause,
and a 14-question set over ~30 chunks cannot reward the difference anyway because recall@5 is already
1.000 everywhere. The default therefore stays `dense`. Hybrid and rerank exist, are tested, and are
one setting away - they are not the default because they have not earned it. `docs/RETRIEVAL.md`
carries the full explanation, including what would make the comparison meaningful.

**Verified (run on 2026-12-20 against a real PostgreSQL 16)**

```
tests 172 failures 0 errors 0 skipped 0 time 59.606
ruff: All checks passed!   mypy: Success: no issues found in 87 source files
```

**The negative proofs**

With the tenant filter deleted from the lexical query, the isolation test fails:

```
E       AssertionError: assert [(UUID('74f5d...4677e'), 0.3)] == []
tests/test_hybrid.py:215: AssertionError
```

With deduplication deleted, the duplicate test fails:

```
E       AssertionError: the same passage was returned twice
FAILED tests/test_hybrid.py::test_deduplication_keeps_one_copy_of_the_same_passage
```

**Limits**

- The acceptance criterion - measured improvement over the Milestone 5 baseline - is **not met**. The
  feature is built and measured; the improvement is not there on this corpus, and I am not going to
  report a number I did not measure.
- The reranker model is fetched from Hugging Face on first use (~90 MB). It works offline afterwards,
  but the first run needs network. `reranked: false` in a result means the model was unavailable and
  the fused order was kept.
- Arabic is now proven for **text**: indexing, normalisation and retrieval, with a test. Arabic **OCR**
  is still unverified - the language pack is not installed on this machine. That verification lands
  in Milestone 10 (hardening), where the CI image already installs `tesseract-ocr-ara`; the roadmap
  entry there now says so instead of the risk being carried again.
- The lexical side uses PostgreSQL's built-in tokenisers. Arabic works through normalisation plus the
  `simple` configuration, which means no stemming: singular and plural forms of an Arabic word are
  different tokens. A proper Arabic analyser is a later improvement, stated rather than implied.

---

## Milestone 7 - Knowledge graph RAG

**Objective.** Multi-hop reasoning over evidence-backed relationships.

**Deliverables**
- **Corpus expansion, so the measurements mean something.** Named and dated here rather than carried:
  the evaluation corpus grows from 15 documents to at least 60, generated by
  `scripts/generate_corpus.py` and committed like the rest, and the question set grows from 14 to at
  least 60, split into five classes: identifiers (`INC-2025-023`, `CV-304`), exact phrases, numbers
  and amounts, paraphrases, and questions with no answer in the corpus. The target is measurable:
  dense recall@5 must fall below 0.95, because a benchmark where every mode scores 1.000 cannot
  distinguish a good retriever from a mediocre one. Until this lands, `docs/RETRIEVAL.md` is honest
  but uninformative, and it says so.
- Entity and relationship extraction with span-level provenance; entity resolution with reversible
  merges.
- Neo4j writer and Cypher queries (parameterised only); relational fallback for demo mode.
- Bounded traversal (depth ≤ 3, node cap) fused with vector retrieval.
- Graph explorer UI with provenance panel on every edge.
- Tests: no relationship without a supporting chunk, traversal respects permissions, resolution
  merges the right aliases and can be undone.

**Acceptance**: a multi-hop question that vector-only retrieval cannot answer is answered correctly
with a path of evidence-backed edges.

**Status: complete except the Neo4j writer, which is deliberately not built.** The graph backend, the
explorer and the multi-hop acceptance test are in; the graph runs on the relational tables.

**What exists now**

| Piece | Where |
| --- | --- |
| Extraction | `app/services/graph/extract.py` - deterministic patterns for organizations, document references, equipment tags and amounts, with a predicate list; every edge carries the sentence it was read from |
| Graph store | `entities`, `entity_aliases`, `relationships` (migration 0007). `relationships.source_chunk_id` is NOT NULL and cascades from `chunks` |
| Service | `app/services/graph/service.py` - index a document's chunks, forget a document's edges, bounded traversal (depth <= 3, node cap), merge and unmerge |
| Pipeline | ingestion now extracts entities and edges as a stage, with `entities` and `relationships` in the job metrics; deleting a document removes the edges it supported |
| API | `GET /graph/entities`, `GET /graph/entities/{id}?depth=`, `POST /graph/entities/{id}/merge`, `DELETE /graph/entities/{id}/merge`, `POST /graph/entities/{id}/aliases` |

**Verified (run on 2026-12-20 against a real PostgreSQL 16)**

```
tests 181 failures 0 errors 0 skipped 0 time 64.242
ruff: All checks passed!   mypy: Success: no issues found in 92 source files
alembic: upgrade head, downgrade 0006, downgrade base, upgrade head, alembic check exit 0
```

**The negative proofs**

With the permission filter deleted from the traversal query, the test that restricts a document and
then looks for its edges fails:

```
>       assert after["edges"] == [], "an edge supported only by a restricted document was returned"
E       AssertionError: an edge supported only by a restricted document was returned
```

Provenance is a database constraint rather than a convention, so the negative proof is that the
insert itself is refused:

```
test_the_database_refuses_an_edge_without_a_chunk
    with pytest.raises(IntegrityError): db.flush()
```

**What is not done, and is not claimed**

- No Neo4j writer and no Cypher. Traversal reads the relational tables; that is the demo-mode path
  the roadmap asked for, and it is the only one that exists.
- ~~No graph explorer UI.~~ Built: `/graph` searches entities and shows a traversal with the sentence,
  document and page behind every edge.
- The acceptance test **is written** (`tests/test_multihop.py`): *what penalty rate applies to the
  supplier named in the incident involving FL-12?* It asserts both halves - that no single retrieved
  chunk contains the equipment reference and the rate together, so vector retrieval cannot answer it
  from one passage, and that the graph path FL-12 → Al-Noor Logistics → contract → 2% exists with a
  quote, chunk and page on every edge. It passes.
- The corpus expansion **landed and changed the answer**. 63 documents, 106 answerable questions in
  five classes, every expected answer verified against its source document before the question file
  is written. Dense recall@5 fell from 1.000 to 0.849, which is the falsifiable criterion this
  (superseded in Milestone 11: the set is now 219 questions and dense recall@5 is 0.724, hybrid
  0.766, hybrid+rerank 0.832, in `docs/EVALUATION.md`).
  milestone set, and with a benchmark that can discriminate, hybrid now beats dense on every metric
  (recall@1 0.547 vs 0.462, recall@5 0.877 vs 0.849, MRR 0.699 vs 0.619, +4 ms). The earlier
  "hybrid lost" finding was a property of the corpus, not of hybrid retrieval, and `docs/RETRIEVAL.md`
  now says so in those words. The reranked mode has no row yet: the run is killed by memory on this
  machine, and that is recorded rather than papered over.
- ~~The corpus expansion is generated and committed, but not yet measured.~~ `scripts/generate_eval_corpus.py`
  adds 24 documents (8 contracts, 10 incident reports, 6 supplier reports) and 71 questions in five
  classes - identifier, exact phrase, number, paraphrase and unanswerable - and it verifies every
  expected answer against the document it points at before writing the question file, so a mistake in
  the question set cannot become a measurement. The corpus is 39 documents in total, not the 60 the
  target names: eight more supplier contracts and a second quarter of reports are the next increment.
  The re-measurement did not finish in this run - the benchmark hung uploading 39 documents through
  the in-process client after five minutes and was stopped rather than left running - so the numbers
  in `docs/RETRIEVAL.md` are still the 15-document ones and the file says so.

---

## Milestone 8 - Agentic RAG and corrective retrieval

**Objective.** Controlled reasoning that knows when it does not know.

**Deliverables**
- LangGraph state machine: understand → plan → parallel retrieve → fuse → verify → risk → generate →
  quality control, with conditional edges.
- Corrective retrieval: relevance check, query rewrite, bounded retries (max 2), then abstention.
- Checkpointing so a run resumes; human-in-the-loop approval for gated steps.
- Run inspector UI: nodes, timings, decisions, retries.
- Tests: retry bound honoured, abstention on exhausted evidence, checkpoint resume, no node bypasses
  authorization, deterministic nodes are pure functions.

**Acceptance**: every run is reproducible from its trace, and no run exceeds its retry or latency
budget.

**Status.** Built: the graph, corrective retrieval, checkpointing, the approval gate, the API, the
run inspector page and the tests. One approval covers the rest of a run: a retry after approval does
not ask again, which the tests assert.

What it does not do: the chat page does not run through the agent yet. It still uses the Milestone 5
answer path, and the agent is a separate surface until the frontend integration milestone wires them
together. The risk node is a stub for Milestone 9: it counts distinct documents and flags thin
evidence, and it is not yet the risk register.


---

## Milestone 9 - Risk intelligence and contradiction detection

**Objective.** Turn documents into a reviewed risk picture.

**Deliverables**
- Contradiction detection: claim pairing by subject/predicate, deterministic comparison for numbers
  and dates, NLI judgement for prose, both sides always cited.
- Risk engine: eight categories, documented scoring formula, evidence per risk, review workflow.
- Project and supplier profiles: documents, contracts, incidents, risks, timeline.
- Frontend: risk dashboard (severity distribution, trends, pending reviews), contradiction analysis.
- Tests: numeric and date contradictions detected, non-contradictions not flagged, score is
  deterministic for the same inputs, review transitions audited.

**Acceptance**: the synthetic corpus produces the planted contradictions and no more than the
stated false-positive rate on the reviewed sample.

**Status.** Built: deterministic facts (money, percentages, days, dates), contradiction
pairing, the register with a documented formula, persistence with an idempotent rebuild,
the review workflow with audited transitions, the API, and the risk dashboard page.

**Seven categories, not eight.** A review of the first formula found that three of the
eight rules scored the presence of a document rather than a risk: an incident report in the
library, audit material in the library, a stated contract value. Those are inventory facts.
They were rewritten to score something that could hurt - the same equipment named in two
incident reports, an incident whose cause is stated as unresolved, an audit finding that is
still open, a contract value more than twice the median of the values the library states -
and the supplier rule was deleted rather than kept as inventory. A document that produces
no facts is still reported, marked `nature="coverage"` and read apart from the risks.

Prose contradiction judgement is measured rather than assumed: 120 labelled sentence pairs
(60 English, 60 Arabic, 40 per label, dev and test halves), a multilingual cross-encoder at
0.933 accuracy and 0.95 precision and recall on contradictions, against 0.333 for the
majority-class baseline and 0.533 for the lexical judge the application ships. The threshold
is 0.70, chosen on the dev half. The measurement's own limits are in docs/NLI.md, including
the two Arabic errors that arrive above every usable threshold, which is why the model is an
opt-in extra and the lexical judge is the default.

The prose judge is wired into the register over a bounded candidate set - same subject, same
prose attribute, different documents, at most six pairs per group - and an abstention is
counted in the register's skipped list rather than read as agreement. The prose vocabulary
is closed and narrow, and a position phrased outside it produces nothing.

Supplier profiles are built: derived on request from the documents and the register, with
documents, contracts, incidents, risks and a timeline, every line carrying its source, and a
count of the documents that named no supplier. Project profiles are not built, and the reason
is stated rather than worked around: there is no project entity in the data model, so a
project profile would have to invent one. The frontend pages for either are not built; the
API is.

---

## Milestone 10 - Enterprise security and audit

**Objective.** Prove the controls rather than claim them.

**Deliverables**
- Prompt-injection defence: untrusted-content wrapping, instruction-stripping checks, tool
  allowlist, output validation.
- Audit log covering auth, document access, permission changes, exports, risk reviews.
- Rate limits on every group; CORS locked down; upload hardening.
- Security test suite: cross-tenant reads/writes, permission-aware retrieval and traversal, injection
  payloads in documents, JWT tampering, expired and revoked tokens, upload attacks.
- **Arabic OCR verification, carried here from Milestone 3 and named as a deliverable rather than a
  risk.** Milestone 6 proves Arabic text end to end (indexing, normalisation, retrieval). What is
  still unproven is an Arabic *scan*: the language pack is absent on the development machine and
  present in the CI image, so this milestone runs a scanned Arabic document through OCR in CI and
  asserts the extracted text, closing the risk R11 entry instead of carrying it again.
- **Arabic as a first-class path, not a translation of the English one.** Fact extraction from
  Arabic sentences with the same evidence and page requirements the English path has, and a
  published measure rather than a claim: docs/ARABIC.md records that the Arabic supplier letter
  yields 5 of the 8 facts a reader can point at, and names the two misses and the wrong-party
  subject defect. The measured count is the deliverable; parity is not claimed.
- `SECURITY.md` updated with evidence for each control.

**Acceptance**: every control in SECURITY.md maps to a passing test or a documented operational
procedure.

---

## Milestone 11 - RAG evaluation and benchmarking

**Objective.** Numbers, not adjectives.

**Deliverables**
- 200+ question dataset across eight categories, each with verified expected evidence; held-out
  subset kept separate.
- Harness computing faithfulness, answer relevancy, context precision/recall, recall@k, precision@k,
  MRR, nDCG, citation accuracy, unsupported claim rate, correct abstention rate, latency and cost.
- Five pipelines compared on the same dataset: vector, hybrid, hybrid+rerank, hybrid+graph, full
  agentic.
- Evaluation dashboard reading real run records.
- Results committed as JSON with config hashes and git sha.

**Acceptance**: the comparison table in the README is generated from a committed run, reproducible
with one command.

---

## Milestone 12 - Frontend integration

**Objective.** Every page real, every number from the API.

**Deliverables**
- Remaining pages completed: document management, upload, processing, chat with evidence, evidence
  viewer, graph explorer, risks, contradictions, projects, suppliers, evaluation, history,
  organization, users, roles, audit, settings.
- Code-splitting per route; loading, empty and error states everywhere.
- Accessibility pass: keyboard navigation, focus order, contrast, reduced-motion support.
- Playwright end-to-end tests for the main flows.

**Acceptance**: no placeholder screens remain; a full scenario runs in the browser end to end.

---

## Milestone 13 - Testing and deployment

**Objective.** Hand it to someone else and have it work.

**Deliverables**
- Coverage of critical modules; load test on ingestion and retrieval.
- Hosted demo deployment (Neon + Vercel + free API host) with the degraded-mode banner.
- Backup, restore and upgrade documentation.
- Final README with the measured evaluation table and a recorded walkthrough.

**Acceptance**: a reviewer can clone, `docker compose up`, ingest the sample corpus and ask a
question with a valid citation, without asking a question first.
