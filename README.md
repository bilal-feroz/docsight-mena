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

Real OCR (EasyOCR) is an optional extra — the default install runs the full
pipeline against the deterministic `oracle` provider, which needs no model
download:

```bash
uv sync --extra ocr
```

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

**Measured on 2026-08-04**, commit `ce7a414`, EasyOCR 1.7.2 on an NVIDIA RTX
3050 Laptop GPU (CUDA). Full report:
[`reports/evaluation/latest.md`](reports/evaluation/latest.md).

> **These numbers describe this project's own synthetic renderer, not
> real-world scanned invoices.** No public Arabic invoice dataset with
> field-level ground truth exists (see
> [`docs/data-strategy.md`](docs/data-strategy.md)), so there is nothing to
> validate against beyond synthetic documents rendered in a font
> (Scheherazade New) held out from development. Do not read these as
> real-world accuracy figures.

| | Overall | English | Arabic | Mixed |
|---|---|---|---|---|
| Documents | 36 | 12 | 12 | 12 |
| OCR character error rate | 45.0% | 6.4% | 57.9% | 64.0% |
| OCR digit error rate | 5.5% | 2.8% | 6.1% | 7.8% |
| Field exact match (normalized, micro) | 30.4% | 72.0% | 4.2% | 14.9% |
| Field F1 | 46.6% | 83.7% | 8.0% | 25.9% |
| Line-item cell accuracy | 8.2% | 24.3% | 0.0% | 0.0% |
| p50 total latency | 2,176 ms | — | — | — |
| p50 OCR-stage latency | 2,126 ms | — | — | — |

**The Arabic and mixed-language numbers are dominated by one specific,
confirmed failure mode**, not a general "Arabic is hard" statement: EasyOCR
1.7.2 essentially fails to read this specific held-out font (Scheherazade
New), repeatedly outputting a garbled `شاشاشا...` hallucination pattern in
place of real Arabic text, while numbers and Latin identifiers on the same
lines are read comparatively well. Verified by inspecting raw OCR output
directly — see the Methodology and Representative Failures sections of
[`latest.md`](reports/evaluation/latest.md). Whether this is specific to this
font, to EasyOCR's Arabic model generally, or to this rendering pipeline is
not yet known; the held-out-font corpus is a single font, not a
representative sample of typefaces (also stated as a limitation in the
report itself).

**Oracle-OCR baseline** (same extraction code, perfect ground-truth OCR
input instead of EasyOCR) scores 97.6% field exact match overall — this
isolates the gap above to OCR quality on this font, not to the extraction
rules. The full oracle-vs-real comparison, per language, is in
[`latest.md`](reports/evaluation/latest.md).

A large share of the field-level misses trace to two identified, narrow root
causes rather than random noise: (1) EasyOCR visually confuses the date
separator `/` with `|`, and the date parser correctly refuses to guess a date
it cannot parse rather than fabricate one; (2) a pre-existing rule-engine gap
in parsing a bilingual VAT line's trailing rate annotation. Neither has been
fixed as part of this evaluation slice — the harness's job is to measure and
report, not to silently improve the score it produces.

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
