# ADR 0003 - Two deployment modes behind one API contract

**Status:** accepted (Milestone 1)

## Context

The full stack (Qdrant, Neo4j, Redis, workers) does not fit any free hosting tier. A reviewer's first
click is likely to be a hosted link.

## Decision

`AEGIS_DEPLOYMENT_MODE` selects adapters at the composition root. The API contract is identical in
both modes. Capabilities that cannot run in demo mode are reported as disabled by
`GET /api/v1/system/info`, and the UI labels them.

## Why

Alternatives considered:

1. **Ship only the local stack.** Honest, but the reviewer sees nothing without cloning.
2. **Mock the missing pieces in demo mode.** Produces a demo that lies; rejected outright.
3. **Run a reduced stack and hide the gaps.** Same problem as 2, less visible.
4. **Two codebases.** Guarantees drift.

Option 4 is out, and 2/3 violate the project's central rule. So: one codebase, two adapter sets,
explicit capability reporting.

## Consequences

- Every store and queue needs an interface with two implementations.
- Demo mode must be tested too, which means CI runs the suite in both modes.
- The degradation must be described in the same words in the UI, the README and the API response.
