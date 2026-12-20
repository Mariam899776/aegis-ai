# Corpus

Synthetic documents for tests, benchmarks and demos. Every file here is written or generated
for this project; none is a real contract, letter or report, and no figure in them describes a
real company.

## Written to exercise a path, not to represent reality

Two files exist because a feature had no document to fire on:

| File | Why it exists |
| --- | --- |
| `supplier-report-horizon-status-q4-2025.txt` | Says deliveries arrived late, so the prose contradiction path has one side of a pair |
| `supplier-response-horizon-q4-2025.txt` | Says deliveries arrived on time, so the same path has the other side |

They prove the prose judge fires end to end on two documents that disagree. They are **not**
evidence that real supplier documents produce prose contradictions, and any report that cites
them must say which of those two claims it is making. The register reports the contradiction
they produce exactly as it reports any other, because the register cannot know why a document
was written; the honesty has to live here and in the docs.

## Generated

`supplier-letter-alnoor-ar-scanned.pdf` is `supplier-letter-alnoor-ar.txt` rendered to an
image and saved with no text layer, so OCR is the only way to read it. A test asserts it has
no text layer, so an OCR test cannot pass by reading text that was never scanned.
