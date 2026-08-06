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

Arabic rendering in the synthetic generator was rebuilt on HarfBuzz glyph
positioning in `eval-corpus-v2`; the previous corpus drew deprecated
Presentation Forms and produced unreadable Arabic. See
[`docs/arabic-rendering-fix.md`](docs/arabic-rendering-fix.md).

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

**Measured on 2026-08-05**, commit `35342fd`, corpus `eval-corpus-v2`, renderer
`harfbuzz-glyphs-v1`, EasyOCR 1.7.2 on an NVIDIA RTX 3050 Laptop GPU (CUDA).
Full report: [`reports/evaluation/latest.md`](reports/evaluation/latest.md).
Parser/matching-fix delta vs the previous measurement:
[`baseline-vs-new-comparison.md`](reports/evaluation/baseline-vs-new-comparison.md).

> **These numbers describe this project's own synthetic renderer, not
> real-world scanned invoices.** No public Arabic invoice dataset with
> field-level ground truth exists (see
> [`docs/data-strategy.md`](docs/data-strategy.md)), so there is nothing to
> validate against beyond synthetic documents. Correct rendering makes the
> Arabic numbers *meaningful*; it does not make them *general*.
>
> **Everything previously published from `eval-corpus-v1` is superseded.** Its
> Arabic pages contained no readable Arabic — the generator drew deprecated
> Presentation Forms that the evaluation font does not encode, so every Arabic
> glyph was a `.notdef` box and both OCR providers read those boxes correctly.
> v1 English numbers are not directly comparable either: 0 of 36 v1 pages are
> byte-identical to v2, verified by hashing both corpora. See
> [`rendering-corpus-migration.md`](reports/evaluation/rendering-corpus-migration.md)
> and [`docs/arabic-rendering-fix.md`](docs/arabic-rendering-fix.md).

| | Overall | English | Arabic | Mixed |
|---|---|---|---|---|
| Documents | 36 | 12 | 12 | 12 |
| OCR character error rate | 12.8% | 4.8% | 12.9% | 18.8% |
| OCR word error rate | 39.1% | 26.6% | 41.1% | 46.4% |
| OCR digit error rate | 9.4% | 5.3% | 10.2% | 12.8% |
| Field exact match (raw, micro) | 51.6% | 63.7% | 46.4% | 44.6% |
| Field exact match (normalized, micro) | 75.2% | 88.1% | 70.8% | 66.7% |
| Precision / Recall / F1 | 78.5 / 94.8 / 85.8% | 88.1 / 100.0 / 93.7% | 74.8 / 93.0 / 82.9% | 71.8 / 90.3 / 80.0% |
| Line-item cell accuracy | 64.0% | 56.7% | 67.3% | 68.4% |
| Line-item row-count match | 94.4% | 100.0% | 91.7% | 91.7% |
| Arithmetic consistency | 33.3% (36 evaluable) | 58.3% | 41.7% | 0.0% |
| p50 / p95 total latency | 2,489 / 2,976 ms | — | — | — |
| p50 / p95 OCR-stage latency | 2,384 / 2,839 ms | — | — | — |
| p50 extraction-stage latency | 78 ms | — | — | — |
| Document failures / crashes | 0 | 0 | 0 | 0 |

**Oracle-OCR baseline** (same extraction code, perfect ground-truth OCR input)
scores **100.0% field exact match on all three languages**, unchanged — the
extraction rules still have no remaining gap on this corpus.

**These parser/matching fixes move only the field, precision/recall/F1 and
arithmetic rows.** Every OCR metric (CER, WER, digit error rate) is identical
to the previous measurement, to the decimal, on every language — no
recognition changed, none was expected to, and the identical OCR rows are the
proof that everything above came from three extraction-layer fixes:
recovering label matches from a fused bilingual OCR token, correcting a
leading-character misread in identifiers, and recovering a label fused with
its own value. Full mechanism and evidence:
[`arabic-failure-taxonomy.md`](reports/evaluation/arabic-failure-taxonomy.md).

Arabic normalized field accuracy moved **59.5% → 70.8%**, crossing the 70%
bar with English *improving* alongside it (69.6% → 88.1%, not regressing).
Mixed moved further still: 33.9% → 66.7%. Arithmetic consistency's apparent
drop (36.4% → 33.3%) is the same "metric inverts when the denominator
changes" trap documented in ADR-0008: 3 mixed documents that previously had
no amount at all (`unknown`, excluded) now resolve *some* amount via the
newly-fixed fields and are honestly counted as `inconsistent` rather than
silently dropped — see the comparison report for the exact counts.

Arabic extraction is now measurably closer to demo-usable — 70.8% field
accuracy, 67.3% line-item cells — with a human reviewer in the loop; still not
usable unattended. `vendor_address` remains 0% in Arabic and mixed: genuine
OCR character-level noise (comma read as a stray hamza or semicolon) with no
safe fix, not something this pass attempted.

### Provider comparison

**Stale relative to the numbers above.** The three parser/matching fixes live
in the provider-agnostic extraction layer and apply to RapidOCR too, but only
EasyOCR was re-benchmarked in this pass (see
[`ocr-quality-progress.md`](docs/ocr-quality-progress.md) for why — the task
this branch executed was scoped to EasyOCR specifically). The table below is
the last *comparative* measurement and predates these fixes; re-running
RapidOCR under the same corpus is the natural next step before trusting a
provider comparison again.

Two real providers sit behind the same interface. Full table:
[`provider-comparison.md`](reports/evaluation/provider-comparison.md), decision
and reasoning in [ADR-0008](docs/decisions/0008-ocr-provider-selection.md).
EasyOCR ran on CUDA and RapidOCR on CPU (the ONNX Runtime CPU wheel has no CUDA
provider), so the latency row is **not** like-for-like.

| Metric | EasyOCR (cuda) | RapidOCR (cpu) |
|---|---|---|
| CER — English / Arabic | 4.8% / **12.9%** | **0.5%** / 39.0% |
| Digit error rate — Arabic | **10.2%** | 33.2% |
| Field exact match — overall (pre-fix) | 54.4% | 48.8% |
| Field exact match — English (pre-fix) | 69.6% | **91.1%** |
| Field exact match — Arabic (pre-fix) | **59.5%** | 25.6% |
| F1 — English / Arabic (pre-fix) | 82.1% / **74.6%** | **95.3%** / 40.8% |
| Line-item cells — Arabic / mixed | **67.3% / 68.4%** | 0.0% / 0.0% |
| p50 total latency | 2,262 ms | **956 ms** |
| Failures / crashes | 0 | 0 |

**EasyOCR remains the default.** RapidOCR is decisively better on Latin-script
documents and twice as fast on a CPU as EasyOCR is on a GPU, but on Arabic it
returns nothing usable for eight of fourteen fields and zero line-item cells.
The cell collapse is a documented adapter trade-off: RapidOCR's word boxes are
sliced in visual order, which reverses RTL text, so Arabic lines must be emitted
whole — and a whole row has no columns.

Language-aware provider selection is **recommended but not implemented**: the
language is not known until after OCR has run, which makes it a pipeline design
decision rather than a benchmark result. A fallback chain is *not* justified —
both providers completed 36/36 documents with zero crashes.

Calibration (ECE) was computed (0.114, n=483) but is intentionally not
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
reports/rendering-diagnostics/  before/after proof of the Arabic rendering fix
```

## Data and integrity rules

- No employer, customer or confidential documents — synthetic or listed
  public datasets only (see `docs/data-strategy.md`).
- No fabricated metrics. A number appears in a report only if a command
  produced it; anything not yet measured is stated as such.
- No paid APIs and no hosted LLM in the core pipeline.

## License

MIT — see [`LICENSE`](LICENSE).
