# ADR 0005 - LangGraph for the agent workflow, deterministic code everywhere else

**Status:** accepted (Milestone 1)

## Context

The specification requires conditional routing, corrective retrieval, bounded retries,
checkpointing and human-in-the-loop approval.

## Decision

Model the workflow as an explicit LangGraph state machine with ten named nodes. Everything that does
not need language understanding - ranking, filtering, scoring, citation validation, permission
checks - is plain Python called from those nodes.

## Why

- **Inspectable.** The run inspector shows exactly which node ran, in what order, with what input,
  and why an edge was taken. A free-running agent gives you a transcript instead.
- **Resumable.** Checkpoints let a run pause for approval and continue, and let a failed run resume
  without re-paying for completed work.
- **Bounded by construction.** Retry counters live in typed state, so "bounded" is a data structure,
  not a prompt instruction.
- **Deterministic where it matters.** An LLM never decides whether a citation is valid or whether a
  user may read a document.

## Consequences

- More code than an agent loop; the state schema must be maintained.
- Node functions must be pure where possible, which pushes I/O into services - a good constraint.
