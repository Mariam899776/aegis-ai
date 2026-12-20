# Security

## Reporting

This is a portfolio project, not a production service. If you find a vulnerability, open an issue
describing the impact without exploit details, or contact the maintainer directly.

## Threat model

Assets: tenant documents, extracted text and embeddings, conversation history, credentials, audit
records.

Adversaries considered:

| Adversary | Capability | Primary defence |
| --- | --- | --- |
| Authenticated user of tenant A | Valid credentials, normal API access | Tenant isolation, document-level permissions, permission-aware retrieval and traversal |
| Anonymous attacker | Public endpoints only | Rate limits, no enumeration (uniform 404s), constant-time credential checks, no verbose errors |
| Malicious document author | Controls content that will be parsed and embedded | Prompt-injection defence, untrusted-content isolation, tool allowlist, output validation |
| Compromised dependency | Code execution inside the container | Pinned versions, non-root container user, least-privilege DB grants |
| Insider with database access | Direct SQL | Argon2id hashes, no plaintext secrets, append-only audit with no UPDATE/DELETE grant |

Out of scope for this project: physical security, host-level compromise, and denial of service at
network scale (the free-tier deployment cannot defend against a large volumetric attack, and says so).

## Controls

Status as of Milestone 1. Each row names where the control lives, and what verifies it.

| Control | Status | Where | Verified by |
| --- | --- | --- | --- |
| Security headers on every response | **Implemented** | `app/core/middleware.py` | `tests/test_errors.py::test_security_headers_are_present` |
| Request correlation for incident response | **Implemented** | `app/core/middleware.py` | `tests/test_errors.py::test_unknown_route_returns_error_envelope` |
| No internal error detail leaked to clients | **Implemented** | `app/core/errors.py` | `tests/test_errors.py::test_internal_error_detail_is_not_leaked` |
| Configuration fails fast on a missing secret in production | **Implemented** | `app/core/config.py` | `tests/test_config.py::test_production_requires_a_jwt_secret` |
| Database credentials never appear in responses | **Implemented** | `app/core/config.py` (`safe_url`) | `tests/test_system_info.py::test_database_credentials_are_never_exposed` |
| CORS allowlist, explicit methods and headers | **Implemented** | `app/main.py` | reviewed; test added in Milestone 10 |
| Argon2id password hashing (64 MiB, 3 passes) | **Implemented** | `app/services/auth/passwords.py` | `tests/test_passwords.py` |
| JWT with refresh rotation and family revocation | **Implemented** | `app/services/auth/tokens.py`, `service.py` | `tests/test_auth_api.py::test_refresh_rotates_and_the_old_token_stops_working` |
| Login rate limiting and lockout | **Implemented** | `app/core/rate_limit.py`, `app/services/auth/service.py` | `test_login_rate_limit_returns_429_with_retry_after`, `test_account_locks_after_five_failures` |
| RBAC enforced at the service boundary | **Implemented** | `app/api/deps.py` (`require_permissions`) | `tests/test_rbac_api.py` |
| Tenant isolation on every query | **Implemented** | `app/db/repositories/base.py`, `documents.py` | `tests/test_tenant_isolation.py`, `tests/test_isolation_coverage.py` |
| Document-level permissions | **Implemented** (enforcement) | `app/services/tenancy/documents.py` | `tests/test_document_permissions.py` |
| Permission-aware document reads | **Implemented** | `app/services/tenancy/documents.py` | `tests/test_document_permissions.py` |
| Permission-aware retrieval and graph traversal | Milestones 6, 7 | store adapters | planned |
| Upload validation (magic bytes, extension agreement, size) | **Implemented** | `app/services/ingestion/validation.py` | `tests/test_ingestion.py::test_a_file_whose_bytes_do_not_match_its_name_is_refused`, `::test_an_oversized_upload_is_refused_before_storage` |
| Prompt-injection defence | Milestone 10 | `app/services/agents` | planned (injection corpus) |
| Append-only audit log (writes and tenant-scoped reads) | **Implemented** | `app/db/models/audit.py`, `app/api/v1/endpoints/audit.py` | `tests/test_tenant_isolation.py::test_audit_log_only_shows_the_callers_organization` |
| Secrets never committed | **Implemented** | `.gitignore`, `.env.example`, CI | reviewed |

## Known limitation: where the session token lives

The SPA keeps the refresh token in `localStorage`, which survives a reload and is readable by any
script running on the origin. For a static frontend calling a separate API origin that is the
practical choice, but it is weaker than an httpOnly `SameSite=Strict` cookie, which an XSS cannot
read. Moving the refresh token into a cookie needs CSRF protection and a same-site deployment; it is
recorded as a Milestone 10 hardening item rather than pretended away. The access token is
short-lived (15 minutes) and every refresh rotates, so a stolen access token has a small window and
a stolen refresh token is detectable: reuse revokes the whole session family.

## Design rules

1. **Authorization is never a frontend concern.** Every endpoint checks permission server-side;
   the UI hiding a button is a convenience, not a control.
2. **Tenant identity comes from the token.** No endpoint accepts an organization id from the client
   to decide which rows to read.
3. **Retrieved text is data, never instruction.** Document content is wrapped with provenance and
   the system prompt says so explicitly.
4. **No dynamic query construction from model output.** Tools are allowlisted; SQL and Cypher are
   parameterised and built in code.
5. **Fail closed.** An error in an authorization check denies the request.
6. **Secrets are environment-only.** `.env` is ignored; `.env.example` documents keys with
   placeholders, never values.

## Container hardening

- Multi-stage builds; the runtime image has no compiler.
- Non-root user (`uid 10001`).
- Only the API port is exposed; databases are reachable only inside the compose network.
- `tini` as PID 1 so signals are handled and no zombies accumulate.

## Audit log guarantees

Append-only by grant: the application role has `INSERT` and `SELECT` on `audit_logs`, no `UPDATE` or
`DELETE`. Retention is configurable; export is permission-gated and itself audited.

## Data

All sample data is synthetic. No real company documents are included, and the ingestion path warns
before a document is marked shareable if it contains no classification.
