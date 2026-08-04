# Implementation Backlog — v0.1

Ordered. Each slice is independently reviewable, leaves the repo green
(`pytest`, `ruff`, `mypy` passing), and is a candidate commit. No slice is
"scaffolding only" — every one changes observable behaviour or measurable
quality.

## Slice ordering principle

The riskiest unknowns are front-loaded. The synthetic generator comes **before**
the API, because ground-truth generation is the hardest part and everything
downstream (tests, evaluation, the oracle provider) depends on it. Building the
API first would mean building it against no data.

---

### S0 — Repository foundation
**Deliverable:** `uv sync` works; `pytest`, `ruff check`, `ruff format --check`,
`mypy` all run clean on an empty-but-real package.

- `pyproject.toml` with pinned deps, ruff + mypy config (strict), pytest config
- `.python-version`, `.gitignore`, `.gitattributes` (`* text=auto eol=lf` — required
  for deterministic synthetic checksums given `core.autocrlf=true`)
- `.env.example`, `docsight/config.py` (pydantic-settings), `docsight/logging.py`
- One real test (settings load correctly) so the suite is not vacuous

**Exit:** four commands pass, executed and shown.

---

### S1 — Core schemas
**Deliverable:** the typed vocabulary the whole system speaks.

- `BoundingBox` with frame dimensions + `contains`/`iou` helpers
- `OcrToken`, `OcrLine`, `OcrPage`
- `ExtractedField[T]` generic, `LineItem`, `InvoiceDocument`
- Enums: currency (AED/SAR/USD), document_type, language, review_status,
  extraction_method

**Tests:** validation rejects out-of-frame boxes; IoU correctness; round-trip
JSON serialization.

---

### S2 — Text normalization  *(highest value per line in the project)*
**Deliverable:** `docsight/text/normalize.py`, shared by pipeline and evaluation.

- Arabic-Indic → ASCII digits (`٠-٩`, and Eastern `۰-۹`)
- Arabic Presentation Forms → standard Unicode; NFKC
- Tatweel removal, diacritic stripping, alef/yeh/teh-marbuta unification
- Arabic decimal separator `٫` U+066B and thousands `٬` U+066C
- Script detection per token

**Tests:** table-driven, including the exact failures observed in probing
(`٤٥٠`, `٫` as decimal point, lam-alef ligature folding).

Directly motivated by measured OCR behaviour — see `environment-report.md` C3.

---

### S3 — Synthetic generator
**Deliverable:** `python -m synthetic.generate --seed 42 --count 12 --out data/synthetic/dev`

- OFL font fetch script (gitignored fonts)
- Reshape + bidi rendering path (ADR-0006)
- 2 layout templates × {ar, en, mixed}, reconciling arithmetic
- Per-word bounding-box derivation from advance widths
- Ground-truth JSON per the schema in `data-strategy.md`

**Tests:** same seed → identical SHA-256; every word box contains dark pixels;
boxes within page bounds; `sum(line_items) == subtotal`, `subtotal + vat == total`.

**Risk:** the word-box derivation is the single hardest piece. If it slips,
everything downstream slips.

---

### S4 — Oracle OCR provider + provider interface
**Deliverable:** `OcrProvider` protocol; `oracle` implementation replaying
generator tokens.

Unblocks the entire extraction stack with zero model downloads and zero latency
(ADR-0003).

---

### S5 — Degradations
**Deliverable:** rotation, blur, JPEG, noise, contrast, shadow — with box
transforms for rotation.

**Tests:** rotating 90° then back is identity on boxes; boxes stay in bounds.

---

### S6 — Rule-based extraction
**Deliverable:** the actual intelligence.

- Bilingual label dictionaries, **fuzzy-matched** (`rapidfuzz`) — motivated by
  `VAT` → `VA7` observed in probing
- Regex: dates (multiple formats), money, TRN, invoice/PO identifiers
- Spatial resolution: value right-of / below / left-of label, RTL-aware
- RTL/LTR line and block assembly, merging fragmented Arabic detections
- Line-item table reconstruction by column clustering
- Confidence composition + arithmetic validation + review flagging

**Tests:** against oracle OCR on all three languages; each field resolver
independently.

**This is the largest slice.** It may need splitting into S6a (scalar fields)
and S6b (line items).

---

### S7 — EasyOCR provider
**Deliverable:** real OCR behind the same interface. Warm reader, timeout.

**Tests:** marked `@pytest.mark.slow`, skipped by default in CI.

---

### S8 — Ingest + preprocess
**Deliverable:** validation (extension, magic bytes, streaming size limit, page
cap), safe storage, pypdfium2 rendering at 150 DPI, orientation correction.

**Tests:** traversal attempts rejected; wrong magic bytes rejected; oversize
aborted mid-stream; page-count cap enforced.

---

### S9 — Persistence + worker
**Deliverable:** SQLAlchemy models, Alembic migration, job loop, per-stage
timing, per-document timeout.

---

### S10 — API
**Deliverable:** every endpoint in `architecture.md`; request-id middleware;
uniform errors; `/health`, `/ready`; structured logs.

**Tests:** httpx against the app with the oracle provider — full upload → poll →
result → correct → export cycle.

---

### S11 — Evaluation harness
**Deliverable:** `python -m evaluation.run` → real `report.json` + `report.md`.

- OCR CER/WER/digit-error; field precision/recall/F1/exact-match; numeric
  accuracy; box IoU + hit rate; line-item metrics; latency p50/p95
- Per-language breakdown; failure examples with hypotheses
- Three-way baseline comparison (oracle / label-only / EasyOCR)
- Unmeasurable metrics emitted as `{"status": "not_yet_measured", "reason": ...}`

---

### S12 — Frontend
**Deliverable:** upload, polling, viewer + box overlay, review panel, export.

- Per-field `dir` (not document-level), confidence bands with non-colour cue
- Hover row ↔ highlight box, both directions
- Lint, type-check, tests, production build all pass

---

### S13 — Docker + CI
**Deliverable:** Dockerfiles (non-root, multi-stage, pinned base digests),
compose, GitHub Actions running lint/type/test for both stacks.

CI uses the **oracle** provider — no model downloads.

**Note:** container health verification cannot be completed on this host until
the Docker daemon is started (`environment-report.md` C8).

---

### S14 — README + CLAUDE.md
**Deliverable:** accurate README whose metric table is **generated from**
`report.json`, with a CI check that fails on drift. Concise `CLAUDE.md`.

---

### S15 — Training interface *(only after S1–S14)*
**Deliverable:** LiLT dataset converter + trainer skeleton (ADR-0005). Labelled
explicitly as untrained. A smoke run, if executed, is reported as a pipeline
validation and never as model quality.

---

## Realistic scope for one session

Honest assessment, given that S3 and S6 are genuinely hard and that a full
EasyOCR evaluation run costs ~50 minutes of wall clock.

**Achievable today: S0 → S6, plus S7.**
That is a real vertical slice: generate a bilingual invoice with ground truth →
run it through normalization and rule-based extraction → get a schema-valid
`InvoiceDocument` with confidences and evidence boxes → all verified by tests
against oracle OCR, with real EasyOCR working end to end.

**Likely today if S6 goes smoothly: S8, S9, S10** — the API layer is mostly
assembly once the pipeline exists.

**Probably not today: S11 → S15.** The frontend (S12) alone is a session. The
evaluation harness (S11) is worth doing carefully rather than fast, because its
whole purpose is trustworthiness.

**Explicitly postponed beyond v0.1:** perspective distortion and occlusion
(v0.2), CORU generalization benchmark (v0.2), any trained model, confidence
calibration as a headline metric, Postgres, authentication.

I would rather deliver S0–S7 fully tested and honest than S0–S15 half-working
with a README full of numbers nobody measured.
