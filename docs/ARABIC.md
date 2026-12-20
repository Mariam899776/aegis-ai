# Arabic: what the pipeline reads, measured

The English fact layer reads a closed vocabulary of phrases. Arabic needed its own pass, and
this page states what that pass reads on a real document rather than claiming parity.

## The measure

One document: `sample_data/corpus/supplier-letter-alnoor-ar.txt`, a supplier letter from
Al-Noor Logistics to Northwind Industrial Group about delivery penalties.

**What a reader can point at in the letter, and what the extractor found:**

| Item in the letter | Extracted |
| --- | --- |
| Letter date: 12 مايو 2025 | yes, `2025-05-12` |
| Fleet of fourteen refrigerated trucks | yes, count `14` |
| Two new trucks added in April | yes, count `2` |
| Capacity of eighteen tonnes per truck | yes, count `18` |
| Penalty of 2% of the monthly contract value per week | yes, percent `2 %` |
| Clause reference 4.2 of the contract | no |
| Delivery window 06:00 to 10:00 | no |
| The two party names as structured fields | partly: one organisation, the wrong one |

**5 of 8.** That is the number, and it is the one that belongs in any report about Arabic
support in this build.

The two misses are stated plainly rather than worked around. A clause reference is not one of
the attributes the register scores, so reading it would produce a fact nothing uses. A time
window written in words (من الساعة السادسة حتى العاشرة صباحاً) needs a clock parser the English
path does not have either, so adding one only for Arabic would create a false parity.

The partial miss is worse than either. The letter is *from* Al-Noor Logistics and *to*
Northwind Industrial Group, and the extractor took the first organisation named in the
document, which is the recipient in the header. The resulting risk is filed against the
customer:

    Penalty exposure stated for مجموعة نورث ويند الصناعية

That is a real defect in subject attribution for letters, and it is not Arabic-specific: an
English letter headed with the recipient would fail the same way. It is recorded here because
this is where it was found, and it is not fixed yet.

## What the pass reads

* **Digits**, Western and Arabic-Indic (١٢ and 12), normalised before comparison.
* **Amounts** with an Arabic currency word (جنيه, جنيهاً, ج.م, ريال, درهم, دولار).
* **Percentages** with `%` or `٪`.
* **Durations** in days (يوم, يوماً, أيام).
* **Dates** in the Arabic word order, day then month name then year (12 مايو 2025).
* **Number words** for the values a contract or letter actually uses, one to twenty and the
  tens, because Arabic writes small counts as words as often as digits.
* **Attribute vocabulary** mapped onto the same attribute names the English pass uses, so one
  set of register rules covers both languages: penalty, contract value, expiry, effective
  date, payment terms, quantity, delivery window, notice period.

## What it does not read, and why that is not a translation problem

* **Morphology.** Arabic attaches the article and prepositions to the word: غرامة, الغرامة,
  بالغرامة, وغرامات. The patterns allow the common clitics explicitly (و, ف, ب, ل, ك followed
  by ال). This covers the forms that appear in contracts and letters; it does not cover
  broken plurals or case endings this vocabulary has not seen.
* **Composed numbers.** Above twenty Arabic composes the number (اثنان وعشرون, twenty-two).
  Composing it here would be reconstructing a value the document spells out, so those produce
  nothing rather than a guess.
* **Word order for amounts.** The amount can precede or follow the noun it belongs to. The
  pass pairs an attribute with the nearest value in the sentence, which is the same rule the
  English pass uses and fails in the same places.
* **Bilingual documents** run both passes over the same text. That is deliberate: a contract
  with Arabic and English clauses states the same facts twice, and the register de-duplicates
  them per document.

## Where it shows up in the product

Before this pass, the Arabic letter produced no facts and appeared in the register only as a
coverage warning. After it, the register reports 7 risks instead of 6, and the new one is the
Arabic penalty clause with its sentence quoted. The unread-document count fell by one.

That is the honest shape of the improvement: one document moved from unread to read, with two
of its eight facts still missed and its subject attributed to the wrong party.

## A scanned Arabic page, verified

`sample_data/corpus/supplier-letter-alnoor-ar-scanned.pdf` is the letter rendered to an image
and saved with no text layer, so the only way to read it is OCR. Two tests run on it in CI,
where the Arabic language pack is installed: one asserts the page is read as Arabic and
contains the words the letter contains, and one uploads the scan, asserts the stored chunks
carry Arabic text, and asserts the register then reports the document as read rather than
unread. Both skip on a machine without the pack, and the skip is in the output rather than
hidden.

What the scan proves, and what it does not:

* The page reads well. The stored text contains the letter's Arabic sentences almost
  verbatim.
* **The penalty percentage is lost.** OCR read "2%" as "962". The percentage rule therefore
  finds nothing in the scan, and the penalty risk that the text version produces does not
  appear. Repairing it would mean deciding that "962" means 2%, which is inventing a value,
  and the OCR module's own rule is that repair never changes letters or words because the
  stored text is what a citation will quote. So the test asserts the smaller true claim - the
  document is readable - and this paragraph records the fact that a scanned Arabic penalty
  clause is not scored today.

## Subject direction: fixed for letters

The wrong-party defect recorded above is fixed. Direction is read from the markers a letter
carries - خطاب مورد, من, From, Letter from, To, إلى - and the phrase that established it
travels with the fact, so a reader can check the attribution and not only the figure. The
penalty risk for the Arabic letter now reads:

    Penalty exposure stated for النور للخدمات اللوجستية

with the rationale ending: The party is read as the sender from "خطاب مورد - النور للخدمات اللوجستية".

A document that establishes no direction gets no party subject at all rather than defaulting
to the first organisation named, because a silent default is how the wrong party gets blamed.
A contract, which states no direction, is still identified by its own reference.

## Still open

* An Arabic labelled set for fact extraction comparable to the NLI set: this page measures one
  document, not a distribution, and one document is a demonstration, not a benchmark.
* A scanned Arabic penalty clause is not scored, for the OCR reason above.
* Composed numbers above twenty, and prose contradictions in Arabic, produce nothing.
