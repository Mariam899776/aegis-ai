# ADR 0001 - FastAPI modular monolith with a separate worker process

**Status:** accepted (Milestone 1)

## Context

The specification asks for seventeen modules and a deployable full-stack system. The choice is
between a modular monolith, a set of microservices, and a serverless split.

## Decision

One FastAPI application, organised by module (`app/services/<module>`), plus a separate Celery
worker process built from the same image.

## Why

- **Module boundaries are enforced by imports, not by network calls.** A service can be extracted
  later; the reverse (merging services) is much harder.
- **One transaction covers a document and its chunks.** Ingestion writes metadata and chunk rows in
  one commit; across services that becomes a saga.
- **The worker is separate where it matters.** Parsing and embedding are CPU-bound and long-running;
  running them in the API process would block request handling.
- **Deployment cost.** Free tiers charge by service. One API container and one worker fit; seven
  microservices do not.

## Consequences

- The API and worker share code and schema versions; a rolling deploy must keep them compatible.
- Horizontal scaling is per process, not per module. Acceptable: the bottleneck is model inference,
  which scales by adding workers.
