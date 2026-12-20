# ADR 0006 - Citations are validated against retrieved chunks, not trusted from the model

**Status:** accepted (Milestone 1, implemented Milestone 5)

## Context

Asking a model to cite its sources produces plausible citations, including page numbers that do not
exist and quotes that were never in the document. A citation that looks right and is wrong is worse
than no citation, because it transfers unearned trust.

## Decision

A citation is a record, not a string. It is created only after three checks pass:

1. **Retrieval membership** - the chunk id exists in the candidate set for *this* request.
2. **Quote containment** - the quoted passage appears verbatim in that chunk's stored text.
3. **Entailment** - the claim is supported by the quote, judged with the quote as the only premise.

Page and section are copied from the chunk's stored provenance, never from model output. A claim
failing any check is removed, or explicitly labelled a recommendation.

## Why

Check 1 alone stops invention but not misattribution. Check 2 stops fabricated quotes. Check 3 is
the only one that addresses "the quote is real but does not say that". Together they let the UI say
"verified" and mean it.

## Consequences

- Answers get shorter: unsupported sentences are dropped rather than smoothed over.
- Abstention becomes common on sparse corpora, which is the correct behaviour and is reported as a
  metric (correct abstention rate), not hidden as a failure.
- The unsupported-claim rate becomes a first-class evaluation metric.
