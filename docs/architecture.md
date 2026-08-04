# Architecture — DocSight MENA v0.1

## Shape of the system

Three processes, one database, no message broker.

```
┌──────────────┐   HTTP    ┌────────────────────────┐
│  Next.js UI  │ ───────▶ │  FastAPI (api process) │
│  (frontend)  │ ◀─────── │  validate / enqueue    │
└──────────────┘  poll    │  read results / review │
                          └────────┬───────────────┘
                                   │ SQLite (jobs table)
                          ┌────────▼───────────────┐
                          │  worker process        │
                          │  pipeline stages       │
                          │  OCR reader held warm  │
                          └────────────────────────┘
```

The worker is a separate process, not a `BackgroundTask`, for one measured
reason: OCR takes ~28 s per page on this CPU (`environment-report.md` C2) and
holds the GIL in native code. Running it in the API process would stall health
checks and every concurrent request. It polls the `jobs` table — at v0.1 volume
a broker would be infrastructure theatre. See ADR-0004.

## Package layout

```
docsight-mena/
├─ backend/
│  ├─ docsight/
│  │  ├─ api/
│  │  │  ├─ app.py              FastAPI app factory, middleware, lifespan
│  │  │  ├─ routes/             documents.py, review.py, health.py
│  │  │  ├─ deps.py             DI: settings, session, storage
│  │  │  └─ errors.py           exception handlers -> ErrorResponse
│  │  ├─ schemas/
│  │  │  ├─ invoice.py          InvoiceDocument, ExtractedField, LineItem
│  │  │  ├─ ocr.py              OcrToken, OcrLine, OcrPage, BoundingBox
│  │  │  └─ api.py              request/response models
│  │  ├─ ingest/
│  │  │  ├─ validation.py       extension + magic-byte sniff + size
│  │  │  ├─ storage.py          safe filenames, path-traversal guards
│  │  │  └─ render.py           pypdfium2 PDF -> PIL pages
│  │  ├─ preprocess/
│  │  │  ├─ orientation.py      rotation detection + correction
│  │  │  └─ enhance.py          grayscale, denoise, contrast
│  │  ├─ ocr/
│  │  │  ├─ base.py             OcrProvider protocol
│  │  │  ├─ easyocr_provider.py default
│  │  │  ├─ tesseract_provider.py optional/Docker
│  │  │  └─ oracle_provider.py  reads generator ground truth (CI, no download)
│  │  ├─ text/
│  │  │  ├─ normalize.py        Arabic + English normalization
│  │  │  ├─ script.py           script detection per token
│  │  │  └─ reading_order.py    RTL/LTR line + block assembly
│  │  ├─ extract/
│  │  │  ├─ labels.py           bilingual label dictionaries
│  │  │  ├─ patterns.py         regex: dates, money, TRN, invoice/PO ids
│  │  │  ├─ spatial.py          right-of / below / nearest-label resolution
│  │  │  ├─ fields.py           per-field resolvers
│  │  │  ├─ line_items.py       table row/column reconstruction
│  │  │  └─ confidence.py       confidence composition + review threshold
│  │  ├─ pipeline.py            stage orchestration + per-stage timing
│  │  ├─ db/                    models.py, session.py, migrations/
│  │  ├─ worker.py              job loop
│  │  ├─ config.py              pydantic-settings
│  │  └─ logging.py             structlog JSON config
│  ├─ synthetic/                generator — own package, importable by evaluation
│  ├─ evaluation/               metrics + runner, emits JSON + Markdown
│  ├─ training/                 dataset conversion + LiLT trainer (later slice)
│  ├─ tests/
│  └─ pyproject.toml            single source of deps, ruff, mypy, pytest config
├─ frontend/                    Next.js App Router + TypeScript
├─ data/samples/                a few committed tiny fixtures
├─ data/synthetic/              generated, gitignored
├─ docs/decisions/              ADRs
└─ scripts/                     setup + dev helpers
```

Rationale for the deviations from the brief's suggested tree:

- **All Python lives under `backend/`** as one installable distribution with a
  single `pyproject.toml`. `synthetic`, `evaluation` and `training` are siblings
  of `docsight` inside it, not repo-root directories. They share the models in
  `docsight.schemas` — the generator emits `InvoiceDocument` ground truth and the
  evaluation harness scores `InvoiceDocument` predictions — so splitting them
  across the repo root would mean either four projects with four dependency sets
  or one project with a contrived multi-root package config. One venv, one ruff
  config, one mypy config, one test root.
- `synthetic/` is code, not data, so it is not under `data/`. Burying executable
  code inside a data directory invites accidentally gitignoring it.
- Python commands run from `backend/`, frontend commands from `frontend/`.
  No root-level test aggregator — one test root per language.

## Pipeline stages

Each stage is a pure function where possible, takes and returns typed models,
and is individually timed. This is what makes per-stage latency reporting and
targeted unit testing possible.

| # | Stage | Input → Output | Notes |
|---|---|---|---|
| 1 | validate | bytes → `ValidatedUpload` | extension, magic bytes, size |
| 2 | render | `ValidatedUpload` → `list[PageImage]` | pypdfium2 @ 150 DPI; images pass through |
| 3 | orient | `PageImage` → `PageImage` | 90° correction, records applied angle |
| 4 | enhance | `PageImage` → `PageImage` | grayscale, denoise, contrast |
| 5 | ocr | `PageImage` → `OcrPage` | provider-dependent; tokens with bbox + conf |
| 6 | normalize | `OcrPage` → `OcrPage` | Arabic folding, digit folding, NFKC |
| 7 | reading order | `OcrPage` → `OcrPage` | RTL/LTR lines and blocks |
| 8 | extract | `OcrPage[]` → `InvoiceDocument` | labels + regex + spatial |
| 9 | confidence | `InvoiceDocument` → `InvoiceDocument` | compose, validate arithmetic, flag |

Orientation correction (3) happens **before** OCR, and every bounding box
returned by OCR is therefore in *corrected-page* coordinates. The applied
rotation is stored on the page so the UI can render the corrected image and the
boxes in the same frame. Mixing frames here is the classic source of
overlay-misalignment bugs; the invariant is stated in the `PageImage` docstring
and asserted in tests.

## Core data models

### Bounding box

```python
class BoundingBox(BaseModel):
    x0: float; y0: float; x1: float; y1: float   # top-left origin, pixels
    page_width: int; page_height: int            # frame the box belongs to
```

Boxes carry their own frame dimensions. The frontend scales by
`rendered_width / page_width`, so overlays stay correct at any zoom without the
backend knowing the display size. Normalized 0–1 coordinates were rejected
because they lose the ability to assert "box is inside page" cheaply in tests.

### OCR token

```python
class OcrToken(BaseModel):
    text: str                    # logical order, standard Unicode
    normalized_text: str
    confidence: float            # 0..1, provider-reported
    bbox: BoundingBox
    page_number: int
    script: Literal["arab", "latn", "digit", "mixed", "other"]
```

`text` is always **logical order**. EasyOCR was verified to return Arabic in
logical order already (`environment-report.md` C3); providers that do not must
convert in their adapter, not downstream.

### Extracted field

Generic over the value type, so `total_amount` is a `Decimal` and `issue_date`
is a `date` without stringly-typed downstream code.

```python
class ExtractedField(BaseModel, Generic[T]):
    value: str | None                    # verbatim text as it appeared
    normalized_value: T | None           # typed, canonical
    confidence: float
    page_number: int | None
    bbox: BoundingBox | None
    extraction_method: ExtractionMethod  # label_match | regex | spatial |
                                         # computed | oracle | human
    human_corrected_value: str | None = None
    needs_review: bool = False
    notes: list[str] = []                # e.g. "vat != total - subtotal"
```

`value` and `normalized_value` are deliberately separate: `"١٢٬٤٥٠٫٠٠ د.إ"` and
`Decimal("12450.00")` are both needed — the first to show the reviewer what the
page said, the second to compute with.

### Invoice document

Carries the fields from the brief. `currency` is an ISO-4217 enum restricted to
`AED | SAR | USD` for v0.1. `document_type` is
`tax_invoice | proforma_invoice | purchase_order | receipt | credit_note | unknown`.
`language` is `ar | en | mixed`.

`extraction_confidence` is defined as **the minimum confidence across required
fields**, not a mean — see the pushback in `PRD.md`. Required fields for v0.1:
`invoice_number`, `issue_date`, `currency`, `total_amount`.

## OCR provider interface

```python
class OcrProvider(Protocol):
    name: str
    def warmup(self) -> None: ...
    def read_page(self, image: PageImage) -> OcrPage: ...
```

Three implementations:

| Provider | Purpose | Model download |
|---|---|---|
| `oracle` | reads the synthetic generator's ground-truth token layer | none |
| `easyocr` | default runtime provider, Arabic + English | ~100 MB, cached |
| `tesseract` | comparison provider, needs system binary | via Docker |

The `oracle` provider is the important one architecturally. It lets the entire
extraction, confidence, evidence and review stack be tested deterministically in
CI with **zero model downloads and zero OCR latency**, while the same code path
runs against real OCR at runtime. Without it, CI either downloads 100 MB of
models per run or does not test the pipeline at all. See ADR-0003.

## API surface

Asynchronous by necessity (C2). All routes under `/api/v1`.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/documents` | multipart upload → `202` + `{document_id, status}` |
| `GET` | `/documents/{id}` | status + result when ready |
| `GET` | `/documents/{id}/page/{n}/image` | rendered, orientation-corrected page |
| `PATCH` | `/documents/{id}/fields` | submit human corrections |
| `POST` | `/documents/{id}/review` | set `review_status` |
| `GET` | `/documents/{id}/export` | validated JSON, corrections applied |
| `GET` | `/health` | liveness |
| `GET` | `/ready` | readiness — OCR provider warm, DB reachable |

`GET /documents/{id}` response:

```jsonc
{
  "document_id": "01J...",           // ULID
  "status": "pending|processing|completed|failed",
  "review_status": "not_reviewed|in_review|approved|rejected",
  "error": null,
  "timings_ms": { "render": 61, "ocr": 27600, "extract": 14, "total": 27810 },
  "page_count": 1,
  "result": { /* InvoiceDocument, null until completed */ }
}
```

Error responses are uniform:

```jsonc
{ "error": { "code": "unsupported_media_type",
             "message": "Only PDF, PNG and JPEG are accepted.",
             "request_id": "01J..." } }
```

The message is safe to show a user; it never echoes filenames or file content.

## Frontend

Next.js App Router, TypeScript, server components for the shell and client
components for the interactive viewer.

- **Viewer**: renders the page image; an absolutely-positioned SVG overlay draws
  boxes scaled by `rendered_width / page_width`.
- **Review panel**: one row per field showing value, normalized value,
  confidence and method. Hovering a row highlights its box; clicking a box
  focuses its row.
- **RTL**: `dir` is set per *field value* based on detected script, not globally.
  A document-level `dir="rtl"` would mirror the whole layout including the
  document image position, which is wrong for mixed documents. Numeric fields
  stay `dir="ltr"` with `text-align` following the label.
- **Confidence**: shown as a value plus a discrete band (high / medium / low)
  with a non-colour cue, so it is not colour-only information.
- No animation beyond focus/hover transitions. No glassmorphism.

## Persistence

SQLAlchemy 2.0 typed ORM over SQLite. Portability rules so Postgres is a config
change and not a rewrite:

- No SQLite-specific SQL, no `AUTOINCREMENT` reliance.
- ULID primary keys generated in Python, stored as `VARCHAR(26)`.
- JSON payloads in a `JSON` column type, not `TEXT` with manual serialization.
- Timestamps stored timezone-aware in UTC.
- Alembic migrations from the first commit.

Tables: `documents` (id, status, filename, media_type, size, page_count,
timings, error, created_at), `extractions` (document_id, payload JSON,
provider, pipeline_version), `corrections` (document_id, field_path, old, new,
created_at — append-only audit trail).

Corrections are append-only rather than in-place updates so the evaluation
harness can later measure *what humans had to fix*, which is the most honest
signal of extraction quality available.

## Future learned path

`training/` will hold the dataset converter and trainer for **LiLT +
XLM-RoBERTa** (ADR-0005). The interface is designed now so the baseline is not
rewritten later:

- The converter consumes `OcrPage` + `InvoiceDocument` ground truth and emits
  token/bbox/BIO-label records — exactly the models the baseline already
  produces.
- A learned extractor implements the same `FieldExtractor` protocol as the
  rule-based one, so it is swapped by config, and both can run for comparison.

Nothing in `training/` is claimed to be trained. It stays absent from the README
metrics table until a real run produces real numbers.
