# Database design

PostgreSQL is the system of record. Every fact the platform will assert - a document, a chunk, a
citation, a risk, an audit entry - has a row here. Qdrant and Neo4j are derived indexes that can be
rebuilt from this schema.

Milestone 1 ships the base classes, the session layer and an empty baseline migration. The tables
below are the target schema; each arrives in the milestone named in the right-hand column.

---

## Conventions

- **Primary keys**: UUID v4, generated in the application, so related rows can be written in one
  transaction without a round trip for a sequence.
- **Tenancy**: every tenant-owned table has `organization_id uuid NOT NULL` referencing
  `organizations(id) ON DELETE CASCADE`, indexed. Repository methods always filter on it.
- **Timestamps**: `created_at`, `updated_at` as `timestamptz` with server defaults.
- **Soft delete**: only for user-visible documents (`deleted_at`); everything else is hard deleted
  inside a transaction that also cleans vectors and graph edges.
- **Money and quantities**: `numeric`, never floating point.
- **Enums**: Postgres enums for closed sets that change rarely (roles, statuses); lookup tables where
  the set is user-configurable.
- **Naming**: constraints named through the metadata convention in `app/db/base.py` so Alembic
  autogenerate produces stable names.

---

## Entity relationship overview

```mermaid
erDiagram
    organizations ||--o{ memberships : has
    organizations ||--o{ documents : owns
    organizations ||--o{ projects : owns
    organizations ||--o{ suppliers : owns
    organizations ||--o{ conversations : owns
    organizations ||--o{ audit_logs : records

    users ||--o{ memberships : joins
    users ||--o{ refresh_tokens : holds
    roles ||--o{ memberships : grants

    documents ||--o{ document_versions : versions
    documents ||--o{ chunks : "split into"
    documents ||--o{ document_permissions : "restricted by"
    documents ||--o{ ingestion_jobs : "processed by"

    chunks ||--o{ chunk_embeddings : "embedded as"
    chunks ||--o{ citations : "cited by"
    chunks ||--o{ entity_mentions : "mentions"

    conversations ||--o{ messages : contains
    messages ||--o{ citations : carries
    messages ||--o{ claims : asserts
    claims ||--o{ citations : supported_by

    entities ||--o{ entity_mentions : "referenced in"
    entities ||--o{ relationships : "source of"
    entities ||--o{ relationships : "target of"

    projects ||--o{ risks : has
    suppliers ||--o{ risks : has
    risks ||--o{ risk_evidence : evidenced_by
    contradictions ||--o{ contradiction_sides : has

    evaluation_runs ||--o{ evaluation_results : produces
```

---

## Tables

### Identity and tenancy (Milestone 2)

**organizations** - the tenant root.
`id`, `name`, `slug` (unique), `plan`, `settings jsonb`, `created_at`, `updated_at`.

**users** - global identity, not tenant-scoped.
`id`, `email` (citext, unique), `password_hash` (Argon2id), `full_name`, `is_active`,
`email_verified_at`, `last_login_at`, `failed_login_count`, `locked_until`, `created_at`,
`updated_at`.

**roles** - seeded system roles plus tenant-defined ones.
`id`, `organization_id` (nullable for system roles), `name`, `permissions text[]`, `is_system`.
Seed: `owner`, `admin`, `analyst`, `viewer`. Permissions are strings such as
`documents:read`, `documents:write`, `risks:review`, `audit:read`, `users:manage`.

**memberships** - a user's role inside a tenant. Unique on `(organization_id, user_id)`.
`id`, `organization_id`, `user_id`, `role_id`, `created_at`.

**refresh_tokens** - rotation chain for JWT refresh.
`id`, `user_id`, `token_hash` (sha256), `family_id`, `issued_at`, `expires_at`, `revoked_at`,
`replaced_by_id`, `user_agent`, `ip`. Reuse of a rotated token revokes the whole family.

### Documents (Milestone 3)

**documents** - logical document.
`id`, `organization_id`, `project_id` (nullable), `supplier_id` (nullable), `filename`,
`content_type`, `byte_size`, `sha256` (unique per tenant), `document_type` (enum: contract,
financial_report, project_doc, supplier_report, incident_report, safety_policy, technical_manual,
compliance_doc, procedure, audit_report, other), `title`, `language`, `classification_source`,
`status` (enum: uploaded, validating, parsing, chunking, embedding, indexed, failed, quarantined),
`version`, `supersedes_id`, `storage_key`, `page_count`, `metadata jsonb`, `uploaded_by`,
`created_at`, `updated_at`, `deleted_at`.

**document_versions** - immutable record of each replacement.
`id`, `document_id`, `version`, `sha256`, `storage_key`, `page_count`, `created_by`, `created_at`.

**document_permissions** - document-level access for users or roles.
`id`, `document_id`, `organization_id`, `subject_type` (enum: user, role), `subject_id`,
`permission` (enum: read, write, manage), `created_at`. A document with no rows inherits the
tenant-wide default; a document with rows is restricted to them.

**ingestion_jobs** - one per processing attempt.
`id`, `document_id`, `organization_id`, `status` (queued, running, succeeded, failed, retrying),
`attempt`, `stage`, `error_code`, `error_detail`, `started_at`, `finished_at`, `duration_ms`,
`metrics jsonb`.

### Chunks and vectors (Milestone 4)

**chunks** - the retrievable unit.
`id`, `document_id`, `organization_id`, `parent_id` (nullable, self-reference for parent-child),
`strategy` (enum), `ordinal`, `content`, `content_hash`, `token_count`, `page_from`, `page_to`,
`section_path text[]`, `heading`, `is_table`, `table_context jsonb`, `metadata jsonb`,
`created_at`. Indexes: `(organization_id, document_id, ordinal)`, GIN on `content` via `tsvector`
for demo-mode lexical search.

**chunk_embeddings** - demo-mode vector storage (full mode stores vectors in Qdrant and keeps this
table empty).
`id`, `chunk_id`, `organization_id`, `model_id`, `model_revision`, `dimensions`, `embedding
vector(384)`, `created_at`. HNSW index on `embedding` with cosine distance.

### Chunks and vectors (Milestone 4)

`chunks` gained `content_tsv`, a stored generated `tsvector` over `content`, with a GIN index. Being
generated rather than written by a trigger means the lexical index cannot drift from the text and
arrives in the same transaction as the chunk.

`chunk_embeddings` holds one row per embedded chunk:

| Column | Notes |
| --- | --- |
| `chunk_id` | primary key, `ON DELETE CASCADE` from `chunks` |
| `organization_id` | tenant, indexed with `document_id` for scoped deletes |
| `document_id` | so a document delete can remove its vectors explicitly |
| `model_id`, `model_revision` | what produced the vector; searches filter on `model_id` so two models never mix |
| `dimensions` | recorded, and checked when a Qdrant collection is opened |
| `embedding` | `double precision[]`; pgvector's `vector(384)` with HNSW replaces this when the extension is present |

Parent chunks are stored in `chunks` with `metadata->>'is_parent' = 'true'` and are deliberately not
embedded: they exist to widen a retrieved child's context, and embedding them would double the
vector count for no retrieval gain.

### Conversations, messages and claims (Milestone 5)

| Table | Notes |
| --- | --- |
| `conversations` | tenant, owning user, title; a conversation is private to its user |
| `messages` | role (`user`/`assistant`), content, status (`asked`/`answered`/`abstained`), `abstention_reason`, and a JSONB `retrieval` block with the scores and timings of the search that produced it |
| `claims` | one row per proposed citation: the claim text, the verbatim `quote`, `chunk_id`, `document_id`, `page` and `page_to`, the chunk score, `validated`, and `invalid_reason` when it was rejected |

Rejected claims are stored rather than dropped, so a later reader can see what the system refused to
cite and why. Both `chunk_id` and `document_id` cascade: deleting a document removes the claims that
depended on it, which is why an old answer can lose a citation but never keep a dangling one.

### Knowledge graph (Milestone 7)

| Table | Notes |
| --- | --- |
| `entities` | tenant, `kind` (organization, document_reference, equipment, amount), name, normalized name, `merged_into_id` + `merged_at` for a reversible merge, `first_chunk_id` |
| `entity_aliases` | another name for an entity, with the chunk it was seen in |
| `relationships` | `subject_id`, `predicate`, `object_id`, `confidence`, and the provenance columns `source_chunk_id` (NOT NULL, cascades from `chunks`), `document_id`, `page`, `quote` |

The unique constraint on `(organization_id, subject_id, predicate, object_id, source_chunk_id)` makes
re-indexing idempotent: the same sentence cannot produce the same edge twice.

**entities** - relational mirror and demo-mode store of graph nodes.
`id`, `organization_id`, `type` (enum: company, department, project, supplier, contract, incident,
risk, policy, equipment, financial_record, employee_role), `canonical_name`, `normalized_name`,
`aliases text[]`, `attributes jsonb`, `confidence`, `created_at`, `updated_at`.
Unique on `(organization_id, type, normalized_name)`.

**entity_mentions** - where an entity was found. This is what makes a graph node evidence-backed.
`id`, `entity_id`, `chunk_id`, `document_id`, `organization_id`, `surface_form`, `span_start`,
`span_end`, `confidence`, `extractor_version`.

**relationships** - evidence-backed edges.
`id`, `organization_id`, `source_entity_id`, `target_entity_id`, `type` (enum:
project_has_contract, project_uses_supplier, incident_affects_project, incident_involves_equipment,
contract_belongs_to_supplier, policy_regulates_activity, risk_caused_by_incident,
document_mentions_entity), `confidence`, `supporting_chunk_id` (NOT NULL - no edge without
evidence), `document_id`, `extractor_version`, `valid_from`, `valid_to`, `created_at`.
Unique on `(organization_id, source_entity_id, type, target_entity_id, supporting_chunk_id)`.

**entity_merges** - audit of entity resolution decisions, reversible.
`id`, `organization_id`, `surviving_entity_id`, `merged_entity_id`, `reason`, `score`,
`performed_by`, `created_at`.

### Conversations, claims and citations (Milestones 5, 8)

**conversations** - `id`, `organization_id`, `user_id`, `title`, `created_at`, `updated_at`.

**messages** - `id`, `conversation_id`, `organization_id`, `role` (user, assistant, system),
`content`, `status` (streaming, complete, abstained, failed), `strategy` (which pipeline variant
answered), `sufficiency` (sufficient, partial, insufficient), `trace_id`, `latency_ms`,
`token_usage jsonb`, `created_at`.

**claims** - the atomic factual assertions inside an assistant message.
`id`, `message_id`, `organization_id`, `text`, `claim_type` (documented_fact, derived_comparison,
recommendation), `verification` (supported, partially_supported, unsupported, contradicted),
`confidence`, `created_at`.

**citations** - the link that makes a claim traceable. One row per claim-evidence pair.
`id`, `claim_id`, `message_id`, `organization_id`, `chunk_id`, `document_id`, `filename`,
`page`, `section`, `quoted_text`, `validation` (valid, quote_not_found, chunk_not_retrieved,
page_mismatch), `relevance_score`, `created_at`.
`validation` is written by the citation engine after the fact; a citation that fails validation is
never shown to a user as verified.

**query_traces** - one row per request through the retrieval or agent pipeline.
`id`, `organization_id`, `user_id`, `message_id`, `pipeline`, `query`, `rewritten_queries text[]`,
`sub_queries jsonb`, `retrieval_stats jsonb`, `rerank_stats jsonb`, `graph_stats jsonb`,
`node_timings jsonb`, `retries`, `total_latency_ms`, `created_at`.

### Risk and contradictions (Milestone 9)

**projects** - `id`, `organization_id`, `name`, `code`, `status`, `started_on`, `due_on`,
`metadata jsonb`.
**suppliers** - `id`, `organization_id`, `name`, `country`, `category`, `metadata jsonb`.

**risks** - `id`, `organization_id`, `project_id`, `supplier_id`, `category` (enum: contractual,
financial, operational, supplier, schedule, safety, compliance, documentation), `title`,
`description`, `likelihood`, `impact`, `evidence_strength`, `recency_factor`, `exposure`, `score`,
`methodology_version`, `status` (open, in_review, accepted, mitigated, dismissed), `reviewed_by`,
`reviewed_at`, `created_at`.
`risk_evidence` - `id`, `risk_id`, `chunk_id`, `document_id`, `rationale`.

**contradictions** - `id`, `organization_id`, `subject`, `predicate`, `severity`, `status`
(open, confirmed, false_positive, resolved), `detected_by`, `created_at`.
`contradiction_sides` - `id`, `contradiction_id`, `claim_text`, `chunk_id`, `document_id`, `page`,
`value_normalized`.

### Evaluation (Milestone 11)

**evaluation_datasets** - `id`, `name`, `version`, `question_count`, `checksum`, `created_at`.
**evaluation_questions** - `id`, `dataset_id`, `question`, `category` (factual, exact_identifier,
multi_document, multi_hop, contradiction, unanswerable, outdated, risk), `expected_answer`,
`expected_document_ids uuid[]`, `expected_chunk_ids uuid[]`, `is_held_out`, `verified_by`,
`verified_at`.
**evaluation_runs** - `id`, `dataset_id`, `pipeline` (A-E), `config_hash`, `git_sha`, `started_at`,
`finished_at`, `status`, `aggregate_metrics jsonb`.
**evaluation_results** - `id`, `run_id`, `question_id`, `answer`, `metrics jsonb`,
`latency_ms`, `cost_usd`, `error`.

### Audit (Milestone 10)

**audit_logs** - append-only. No UPDATE or DELETE grants for the application role.
`id`, `organization_id`, `actor_user_id`, `actor_type` (user, system, api_key), `action`,
`resource_type`, `resource_id`, `outcome` (success, denied, error), `ip`, `user_agent`,
`request_id`, `metadata jsonb`, `created_at`. Indexed on `(organization_id, created_at)` and
`(organization_id, resource_type, resource_id)`.

---

## Indexing strategy

| Query pattern | Index |
| --- | --- |
| List a tenant's documents, newest first | `documents (organization_id, created_at DESC)` partial `WHERE deleted_at IS NULL` |
| Duplicate detection on upload | `documents (organization_id, sha256)` unique |
| Chunks of one document in order | `chunks (document_id, ordinal)` |
| Demo-mode lexical search | GIN on `to_tsvector('english', chunks.content)` |
| Demo-mode vector search | HNSW on `chunk_embeddings.embedding` (cosine) |
| Entity lookup during resolution | `entities (organization_id, type, normalized_name)` unique; trigram on `normalized_name` |
| Graph traversal from an entity | `relationships (source_entity_id, type)`, `(target_entity_id, type)` |
| Citations for a message | `citations (message_id)` |
| Audit timeline | `audit_logs (organization_id, created_at DESC)` |

---

## Migration policy

- Every schema change is a migration; autogenerate is a starting point, reviewed before commit.
- Migrations are forward-only in production; `downgrade` exists for local use.
- A migration that rewrites a large table is split: add nullable column, backfill in batches,
  enforce constraint.
- `alembic upgrade head` runs on API container start in compose and in CI.
