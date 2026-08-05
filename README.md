# DocSight MENA

Arabic-English document intelligence for invoices and purchase documents:
rendering, orientation correction, bilingual OCR, normalization, rule-based
structured field extraction with bounding-box evidence, human review and
correction, and a measured evaluation harness. Not a chatbot, not a RAG
wrapper, not a hosted-LLM demo — the core pipeline calls no external
inference API and needs no API key.

See [`docs/PRD.md`](docs/PRD.md) for the full product requirements and
[`docs/architecture.md`](docs/architecture.md) for the system design.

## Status: v0.1 vertical slice

Upload → validate → render → orient → OCR → normalize → extract → confidence
scoring → schema-valid JSON with per-field bounding-box evidence, served over
a FastAPI backend with an asynchronous job worker. Verified end to end
against a real EasyOCR pipeline on English, Arabic and mixed-language
synthetic invoices — see [Evaluation results](#evaluation-results) below for
the actual measured numbers, not a claim.

Not yet built: the review-UI frontend, image degradation augmentation (S5),
Docker/CI.

## Setup

```bash
cd backend
uv sync
```

Real OCR is an optional extra — the default install runs the full pipeline
against the deterministic `oracle` provider, which needs no model download:

```bash
uv sync --extra ocr
```

There are two real providers, in separate extras because they share no
dependencies. `ocr` installs EasyOCR and torch (~1.2 GB); `rapidocr` installs
RapidOCR on ONNX Runtime (~13 MB of runtime, ~20 MB of models) and needs no
deep-learning framework at all:

```bash
uv sync --extra rapidocr
```

Which to use is answered with measured numbers in
[ADR-0008](docs/decisions/0008-ocr-provider-selection.md) — short version:
EasyOCR is the default, RapidOCR is markedly better on Latin-script documents
and markedly worse on Arabic digits and Arabic tables.

GPU acceleration (CUDA) requires reinstalling torch from the PyTorch CUDA
index after syncing — see [`docs/setup-gpu.md`](docs/setup-gpu.md).

Synthetic invoice generation needs OFL-licensed fonts, fetched (not
committed) on first use:

```bash
python -m synthetic.fonts
```

## Commands

Run all from `backend/`:

```bash
uv run pytest -q                    # fast suite (no OCR models required)
uv run pytest -q -m slow            # includes real EasyOCR / CUDA tests
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

Frontend commands: not applicable yet — no frontend exists in v0.1.

## Evaluation

```bash
cd backend
python -m evaluation.run --provider easyocr --device cuda
```

Runs the real pipeline over a deterministic 36-document synthetic corpus (12
English, 12 Arabic, 12 mixed Arabic-English) and writes
[`reports/evaluation/latest.json`](reports/evaluation/latest.json),
[`latest.md`](reports/evaluation/latest.md) and
[`failures.json`](reports/evaluation/failures.json). See
[`reports/evaluation/README.md`](reports/evaluation/README.md) for what each
file contains and the full methodology.

### Evaluation results

**Measured on 2026-08-05**, commit `29b0cce`, EasyOCR 1.7.2 on an NVIDIA RTX
3050 Laptop GPU (CUDA). Full report:
[`reports/evaluation/latest.md`](reports/evaluation/latest.md).

> **These numbers describe this project's own synthetic renderer, not
> real-world scanned invoices.** No public Arabic invoice dataset with
> field-level ground truth exists (see
> [`docs/data-strategy.md`](docs/data-strategy.md)), so there is nothing to
> validate against beyond synthetic documents. Do not read these as
> real-world accuracy figures.
>
> **The Arabic and mixed columns below do not measure Arabic OCR at all.**
> The held-out evaluation font, Scheherazade New, encodes 1 of 144 codepoints
> in the Arabic Presentation Forms block, and the generator draws pre-shaped
> Presentation Forms ([ADR-0006](docs/decisions/0006-arabic-rendering-without-raqm.md)),
> so every Arabic glyph on every evaluation page renders as a `.notdef` box.
> Both providers read those boxes correctly and score terribly for it. This is
> a defect in the corpus, not in the recognisers — see
> [`docs/ocr-provider-research.md`](docs/ocr-provider-research.md) and
> [ADR-0008](docs/decisions/0008-ocr-provider-selection.md) for the evidence.
> **Fixing it is the next piece of work.**

| | Overall | English | Arabic† | Mixed† |
|---|---|---|---|---|
| Documents | 36 | 12 | 12 | 12 |
| OCR character error rate | 45.0% | 6.4% | 57.9% | 64.0% |
| OCR word error rate | 70.5% | 40.1% | 85.0% | 80.9% |
| OCR digit error rate | 5.5% | 2.8% | 6.1% | 7.8% |
| Field exact match (raw, micro) | 23.2% | 57.7% | 4.2% | 7.7% |
| Field exact match (normalized, micro) | 34.5% | 84.5% | 4.2% | 14.9% |
| Field F1 | 51.3% | 91.6% | 8.0% | 25.9% |
| Line-item cell accuracy | 8.2% | 24.3% | 0.0% | 0.0% |
| Arithmetic consistency | 66.7% | 66.7% | n/a | n/a |
| p50 / p95 total latency | 2,186 / 2,573 ms | — | — | — |
| p50 / p95 OCR-stage latency | 2,139 / 2,513 ms | — | — | — |
| p50 extraction-stage latency | 24 ms | — | — | — |

† Not a measurement of Arabic recognition. See the caveat above.

**Oracle-OCR baseline** (same extraction code, perfect ground-truth OCR input)
scores **100.0% field exact match on all three languages**. The extraction
rules have no remaining gap on this corpus; every point of the shortfall above
is recognition or rendering.

### Parser fixes, measured against the unchanged corpus

Two confirmed extraction defects were fixed and the identical evaluation re-run
— same seeds, same fonts, same scoring, same provider and device. Every OCR
metric came back **identical to the digit**, so the movement below is
attributable to the parser and to nothing else. Full table:
[`comparison.md`](reports/evaluation/comparison.md).

| | Before (`ce7a414`) | After (`29b0cce`) |
|---|---|---|
| Field exact match (normalized) — overall | 30.4% | 34.5% |
| Field exact match (normalized) — English | 72.0% | 84.5% |
| Field F1 — English | 83.7% | 91.6% |
| `issue_date` | 5.6% | 33.3% |
| `due_date` | 8.3% | 27.8% |
| Arithmetic consistency | 50.0% | 66.7% |
| Oracle-OCR field exact match | 97.6% | 100.0% |

The two defects: EasyOCR reads a date's `/` as `|`, so numeric date components
now accept an OCR-plausible separator run (never a global pipe substitution —
`4|August|2026` is still rejected); and a bilingual VAT line's `(5%)` rate
annotation was being returned as the VAT *amount*, verified under perfect OCR.

### Provider comparison

Two real providers now sit behind the same interface. Measured on the
development fonts, because that is the only run in which Arabic renders — a
**diagnostic, not a headline result**, since those are the fonts the system was
developed against. EasyOCR on CUDA, RapidOCR on CPU (the ONNX Runtime CPU wheel
has no CUDA provider), so the latency row is not like-for-like.

| Metric | EasyOCR (cuda) | RapidOCR (cpu) |
|---|---|---|
| CER — English | 2.4% | **0.1%** |
| CER — Arabic | **14.7%** | 26.7% |
| Digit error rate — overall | **7.2%** | 22.5% |
| Digit error rate — Arabic | **4.0%** | 34.1% |
| Field exact match (normalized) — overall | 39.3% | **54.2%** |
| Field exact match — English | 57.7% | **98.2%** |
| Field exact match — Arabic | **44.0%** | 35.1% |
| Line-item cell accuracy — Arabic | **49.1%** | 6.4% |
| Arithmetic consistency | **90.5%** | 65.2% |
| p50 total latency | 2,305 ms | **1,113 ms** |

**EasyOCR remains the default.** RapidOCR wins on aggregate accuracy and is
twice as fast on a CPU as EasyOCR is on a GPU, but it loses on the two things
an invoice product cannot compromise: Arabic digits (34.1% error against 4.0%)
and Arabic table structure. Both have the same cause, documented in ADR-0008 —
RapidOCR's word boxes are sliced in visual order, which reverses RTL text, so
this adapter emits Arabic lines whole and Arabic table rows cannot be split
into columns.

Calibration (ECE) was computed (0.145, n=263) but is intentionally not
headlined as a primary result — see the report for why.

## Repository layout

```
backend/
  docsight/     application: ingest, preprocess, OCR providers, extraction, API, worker
  synthetic/    deterministic bilingual invoice generator
  evaluation/   metrics, corpus, runner, report generation (this harness)
  tests/
data/fonts/     OFL fonts, fetched not committed
docs/           PRD, architecture, ADRs, data strategy, evaluation plan
reports/evaluation/  generated evaluation reports (committed, regenerated by the harness)
```

## Data and integrity rules

- No employer, customer or confidential documents — synthetic or listed
  public datasets only (see `docs/data-strategy.md`).
- No fabricated metrics. A number appears in a report only if a command
  produced it; anything not yet measured is stated as such.
- No paid APIs and no hosted LLM in the core pipeline.

## License

MIT — see [`LICENSE`](LICENSE).
