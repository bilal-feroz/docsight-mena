# DocSight MENA — Product Requirements (v0.1)

## Problem

Invoice and purchase-document processing in the Gulf and wider MENA region is
bilingual by default. A single UAE or Saudi tax invoice routinely carries an
Arabic vendor block, English line items, an Arabic-Indic or Western numeral
total, a TRN, and a 5% / 15% VAT line. Mainstream document-AI tooling is trained
and evaluated overwhelmingly on English left-to-right documents. Right-to-left
reading order, contextual Arabic letterforms and Arabic-Indic digits are the
first things to break, and they break silently — the pipeline returns a
confident wrong number rather than an error.

DocSight MENA is a document-intelligence system that treats bilingual
Arabic-English invoices as the primary case rather than an afterthought, and
that reports honestly when it is unsure.

## What this is not

- Not a chatbot, and not document Q&A.
- Not a RAG system. There is no retrieval step and no vector store.
- Not a wrapper around a hosted LLM. The core pipeline calls no external
  inference API and requires no API key.

## Users

**Accounts-payable reviewer** — the primary user. Uploads a document, needs the
extracted fields, needs to see *where* each value came from, needs to fix what
is wrong, and needs the corrected record exported. Does not trust a number they
cannot trace back to the page.

**ML/platform engineer** — the secondary user. Needs to run the evaluation
suite, see per-language and per-field metrics, and determine whether a change
improved or regressed extraction.

## v0.1 scope

One complete vertical slice, working end to end:

```
upload -> validate -> render -> deskew -> OCR -> normalize -> extract
      -> confidence -> evidence boxes -> review UI -> corrected JSON -> eval report
```

### In scope

- PDF / PNG / JPEG upload with validation and size limits.
- PDF page rendering at 150 DPI (see `environment-report.md` C2).
- Orientation detection and rotation correction in 90° steps.
- Arabic + English OCR producing per-token text, confidence and bounding box.
- Arabic text normalization: Arabic-Indic digit folding, presentation-form
  folding, tatweel removal, diacritic stripping, alef/yeh/teh-marbuta variants.
- RTL-aware line and block assembly from raw OCR detections.
- Rule-based field extraction: label dictionaries (bilingual), regex patterns,
  and spatial relationships (value right-of / below / left-of label).
- Per-field confidence combining OCR confidence, match quality and validation.
- Arithmetic validation: `subtotal + vat == total`, line-item sums.
- Evidence: every extracted field carries page number and source bounding box.
- Review threshold: fields below threshold are flagged `needs_review`.
- Review UI: document viewer, box overlay, editable fields, RTL support.
- Human corrections persisted and included in export.
- JSON export of the validated record.
- Evaluation CLI producing real JSON + Markdown reports.

### Out of scope for v0.1

Stated plainly so the README never overclaims:

- No trained layout model. The learned path is *designed for*, not built.
- No handwriting.
- No multi-page invoice stitching beyond per-page extraction.
- No authentication, multi-tenancy or user accounts.
- No Postgres deployment (SQLite only; schema kept portable).
- No production deployment.

## Functional requirements

| ID | Requirement |
|---|---|
| FR-1 | Accept PDF, PNG, JPEG; reject anything else by extension **and** content sniffing |
| FR-2 | Enforce a configurable max upload size; reject oversize before full read |
| FR-3 | Render each PDF page to a raster image at configurable DPI (default 150) |
| FR-4 | Detect page orientation and correct rotation to upright |
| FR-5 | Produce OCR tokens with `text`, `confidence`, `bbox`, `page_number` |
| FR-6 | Assemble tokens into lines/blocks respecting RTL and LTR reading order |
| FR-7 | Extract the invoice schema defined in `architecture.md` |
| FR-8 | Attach `value`, `normalized_value`, `confidence`, `page_number`, `bbox`, `extraction_method` to every field |
| FR-9 | Flag any field below the review threshold as `needs_review` |
| FR-10 | Allow a reviewer to correct any field; persist `human_corrected_value` |
| FR-11 | Export schema-valid JSON reflecting corrections |
| FR-12 | Record per-stage and end-to-end processing latency |
| FR-13 | Produce an evaluation report with measured metrics, never placeholders |

## Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-1 | Extraction runs asynchronously; upload returns immediately with a job id |
| NFR-2 | Per-document processing timeout, configurable, default 120 s |
| NFR-3 | Every request carries a request id, present in logs and error responses |
| NFR-4 | Structured JSON logs; no document content in logs |
| NFR-5 | `/health` (liveness) and `/ready` (model loaded) endpoints |
| NFR-6 | No secrets in source control; `.env.example` only |
| NFR-7 | Core pipeline runs offline after first model download |
| NFR-8 | Deterministic synthetic generation under a fixed seed |
| NFR-9 | Frontend accessible: keyboard navigable, labelled controls, `dir` correct per language |

## Acceptance criteria for v0.1

v0.1 is done when **all** of these are demonstrated by executed commands:

1. `pytest` passes; `ruff check .`, `ruff format --check .` and `mypy` are clean.
2. Frontend lint, type-check and production build all pass.
3. `docker compose config` validates.
4. The synthetic generator produces, from a fixed seed, byte-identical output
   across two runs, with machine-readable ground truth.
5. At least one English, one Arabic and one mixed-language synthetic invoice are
   processed end to end and return schema-valid JSON.
6. Every non-null extracted field carries a bounding box that lies within its
   page bounds, and the UI draws it over the document.
7. A correction submitted through the UI is persisted and appears in the export.
8. `python -m evaluation.run` emits `report.json` and `report.md` containing
   measured values, with unmeasured metrics explicitly marked
   `"not_yet_measured"` and a stated reason.
9. The README's metric table is generated from, or matches, the real report.

### Explicitly deferred, and why

| Deferred | Reason |
|---|---|
| Container health verification | Docker daemon is not running on this host (C8) |
| Trained LiLT model + real fine-tune metrics | Requires labelled data volume and a training run; a smoke run proves the pipeline, not model quality |
| Real-world Arabic invoice benchmark | No public Arabic *invoice* dataset with field annotations exists (see `data-strategy.md`) |
| Confidence calibration curve | Needs a larger evaluation set than v0.1's sample count to be meaningful |

## Requirements I am pushing back on

The brief asks for these; I think they are wrong or premature for v0.1, and I
want an explicit decision rather than silent compliance.

**"Perspective distortion" and "partial obstruction" in the v0.1 generator.**
These are the two hardest augmentations to implement *correctly with ground
truth*, because a perspective warp requires transforming every bounding box
through the same homography, and occlusion requires deciding whether a partly
covered token is still ground truth. They are worth building — but after the
metric harness exists, otherwise there is nothing to prove they help. Proposed:
v0.1 ships rotation, blur, JPEG compression, noise, low contrast and shadow;
perspective and occlusion land in v0.2 with box-transform tests.

**Confidence calibration as a v0.1 metric.** Calibration error computed over a
few dozen documents is noise. I will implement the metric and report it only
once the evaluation set is large enough to make it meaningful; before that it
will read `not_yet_measured`.

**`extraction_confidence` as a single document-level number.** A scalar over
heterogeneous fields is close to meaningless and invites exactly the kind of
fake-precision the brief warns about. I will emit it as the minimum across
required fields, and document that definition, rather than an unweighted mean
that hides a badly-wrong total behind fifteen correct fields.

**OCR CER/WER against a general benchmark.** We can measure CER/WER honestly
against *synthetic* ground truth, where we know every character. Reporting a CER
implying general Arabic OCR quality would be dishonest, because the synthetic
set is drawn from our own renderer and shares its font and layout distribution.
The report will scope every OCR metric as "on synthetic corpus vN".
