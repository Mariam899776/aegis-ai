# Sample corpus

Milestone 1 ships this directory empty of documents on purpose: the corpus is generated in
Milestone 3 by a script, not committed as binary blobs, so it stays reviewable and reproducible.

## What will be generated

A single coherent fictional company, **Northwind Industrial Group**, with documents that
deliberately reference each other, so multi-document and multi-hop questions have real answers:

| Category | Count | Purpose |
| --- | --- | --- |
| Supplier contracts | 12 | Parties, values, delivery dates, penalty clauses |
| Financial reports | 10 | Quarterly figures, budget vs actual |
| Project documentation | 14 | Charter, plan, status reports, change requests |
| Supplier performance reports | 8 | Delivery rates, quality incidents |
| Incident reports | 15 | Equipment, dates, severity, affected project |
| Safety policies | 9 | Thresholds and procedures that incidents can violate |
| Technical manuals | 6 | Equipment specifications and maintenance intervals |
| Compliance documents | 7 | Certifications with expiry dates |
| Internal procedures | 8 | Approval chains and escalation paths |
| Audit reports | 6 | Findings referencing the documents above |

## Planted facts, by design

- **Contradictions**: a contract states a penalty of 2% per week, the related audit report states
  1.5%; two status reports give different completion percentages for the same milestone.
- **Outdated information**: a superseded safety policy with a lower threshold than the current one,
  both present in the corpus, with dates that make the newer one authoritative.
- **Missing documentation**: a supplier with incidents but no current safety certificate.
- **Multi-hop chains**: incident → equipment → technical manual → maintenance interval → the
  project that owns the equipment.
- **Unanswerable questions**: questions about a supplier that does not exist in the corpus, to test
  abstention.

## Formats

Generated as PDF (digital and a scanned subset), DOCX, XLSX and CSV, so every parser path is
exercised. Filenames follow `<type>-<subject>-<date>.pdf` so filtering by filename is also testable.

## Licensing

All content is synthetic prose written for this project. No real company, person or contract is
represented, and no confidential material is included.
