# Evaluation Plan

Evaluation is a deliverable, not a report generated at the end. The rule that
governs this whole document: **a number appears in the README only if a command
produced it.** Everything else is `not_yet_measured` with a stated reason.

## Command

```bash
python -m evaluation.run --corpus data/synthetic/eval --provider easyocr --out evaluation/reports/
```

Emits `report.json` (machine-readable, the source of truth) and `report.md`
(human-readable, generated *from* the JSON — never written by hand).

Every report embeds a provenance block, because a metric without its conditions
is not a metric:

```jsonc
{
  "run_id": "01J...",
  "timestamp_utc": "2026-08-04T12:00:00Z",
  "git_commit": "b88ecc3",
  "pipeline_version": "0.1.0",
  "ocr_provider": "easyocr",
  "corpus": {"name": "synthetic-eval-v1", "documents": 45, "synthetic": true,
             "held_out_fonts": ["Scheherazade New"], "seed": 1337},
  "hardware": {"device": "cpu", "cpu": "AMD Ryzen 7 7435HS"},
  "caveats": ["Synthetic corpus only. Metrics measure performance against this
               project's own renderer and do not predict real-world accuracy."]
}
```

## Metrics

### OCR quality

| Metric | Definition | Notes |
|---|---|---|
| CER | Levenshtein / reference length, character level | computed via `jiwer` |
| WER | word level | Arabic word segmentation is whitespace-based |
| CER (Arabic-only tokens) | as above, filtered by script | reported separately |
| CER (Latin-only tokens) | as above | |
| Digit error rate | errors restricted to `[0-9٠-٩]` | **the one that matters for invoices** |

Digit error rate is broken out because the probe showed `٤٥٠` read as `٤٥` — a
dropped digit is a 10× error in a total, while a dropped letter in a vendor name
is cosmetic. A blended CER hides this completely.

Normalization before scoring: NFKC, Arabic presentation forms folded to standard
forms, tatweel stripped, diacritics stripped, Arabic-Indic digits folded to
ASCII. The exact normalization function is shared with the pipeline and unit
tested, so evaluation and runtime cannot drift.

### Field extraction

Per field and aggregated, over the whole corpus and per language:

| Metric | Definition |
|---|---|
| Exact match | `normalized_value == ground_truth.normalized_value` |
| Precision | of fields the system emitted, fraction correct |
| Recall | of fields present in ground truth, fraction correctly emitted |
| F1 | harmonic mean |
| Normalized numeric accuracy | for money/quantity fields, `abs(pred - truth) < 0.01` |
| Date accuracy | exact match on the parsed `date` object, format-insensitive |

Precision and recall differ from exact match here because a field can be
*absent*. Emitting `null` for a field that genuinely is not on the page is
correct behaviour and must not be scored as a miss — that distinction is what
separates precision/recall from accuracy, and getting it wrong would make a
system that outputs nothing look good.

### Evidence quality

Not requested in the brief, but the product claims "bounding-box evidence", so
it must be measured or the claim is unsupported:

| Metric | Definition |
|---|---|
| Box IoU | IoU between predicted field box and ground-truth field box |
| Box hit rate | fraction of fields whose predicted box has IoU ≥ 0.5 with truth |
| Box validity | fraction of boxes fully inside page bounds |

Box validity should be 1.0; anything less is a coordinate-frame bug.

### Line items

Table extraction is scored differently from scalar fields because row alignment
is itself part of the task:

| Metric | Definition |
|---|---|
| Row count accuracy | predicted rows == true rows |
| Row-level exact match | all cells in a row correct, after optimal row alignment |
| Cell-level F1 | per column (description / quantity / unit_price / tax / total) |
| Line-item total reconciliation | `sum(row.total) == subtotal` in prediction |

Rows are aligned to ground truth by Hungarian matching on cell similarity before
scoring, so a single spurious row does not cascade into every subsequent row
being marked wrong.

### Confidence calibration

| Metric | Definition |
|---|---|
| Expected calibration error | binned, 10 bins |
| Reliability curve | per-bin predicted vs actual accuracy |
| Review precision | of fields flagged `needs_review`, fraction actually wrong |
| Review recall | of actually-wrong fields, fraction flagged |

**Review recall is the metric that matters for the product.** A reviewer's
entire value is catching errors; a field that is wrong and *not* flagged is the
worst possible outcome, strictly worse than over-flagging. The report ranks
these accordingly.

Calibration over 45 documents is statistically thin. v0.1 will compute and
report ECE with an explicit `"sample_size_warning"` flag, and the README will
not headline it. This is the honest version of "confidence calibration" for a
corpus this size.

### Latency

Measured per stage and end to end, reported as p50 / p95 / max, with N stated.

Per-stage breakdown matters: knowing the pipeline takes 28 s is useless; knowing
27.6 s of it is OCR (already measured — `environment-report.md` C2) tells you
the only optimization that matters.

## Per-language reporting

Every field metric is reported four ways: `overall`, `ar`, `en`, `mixed`. This
is non-negotiable for this project — a blended number would let strong English
performance mask weak Arabic performance, which is precisely the failure this
project exists to expose.

## Failure examples

The report includes, per field, up to 5 concrete failures:

```jsonc
{
  "field": "vat_amount",
  "language": "ar",
  "doc_id": "syn-eval-000012",
  "expected": "592.86",
  "predicted": "59286",
  "ocr_text": "٥٩٢٫٨٦",
  "confidence": 0.61,
  "was_flagged": true,
  "hypothesis": "Arabic decimal separator U+066B not mapped to '.'"
}
```

Failures with hypotheses are more useful than aggregate scores for actually
fixing the system, and they make the report reviewable by someone who does not
trust the aggregates.

## Baselines for comparison

A metric without a baseline is a number without meaning. Three comparison points:

1. **Oracle OCR** — run the pipeline with the `oracle` provider. This isolates
   extraction quality from OCR quality. If extraction F1 is 0.95 with oracle OCR
   and 0.62 with EasyOCR, the bottleneck is OCR, not the rules.
2. **Label-only** — extraction using label dictionaries with no spatial
   reasoning. Quantifies what spatial reasoning actually buys.
3. **EasyOCR end to end** — the real system.

This three-way comparison is the most informative single table the project can
produce, and it costs almost nothing once the harness exists.

## What will not be measured in v0.1, and why

| Metric | Reason |
|---|---|
| Real-world Arabic invoice accuracy | No such public dataset exists (`data-strategy.md`) |
| CORU generalization | Deferred to v0.2; field ontology mapping needed first |
| Learned-model metrics | No model trained. A smoke run proves plumbing, not quality |
| Cross-engine OCR comparison (Tesseract) | Requires system binary; Docker-only path not yet verified (C8) |
| Throughput under concurrency | Single-worker v0.1; a concurrency number would be misleading |

Each appears in `report.json` as `{"status": "not_yet_measured", "reason": "..."}`
so the shape of the report does not change when they become available.

## Guardrails against fabrication

- `report.md` is generated from `report.json`; there is no hand-written metric.
- The README metric table is generated by a script from the latest report, and
  CI fails if the README table and `report.json` disagree.
- Any metric field left as a placeholder fails schema validation, so a report
  cannot be emitted with fake values.
- Reports are written to `evaluation/reports/<run_id>/` and the report directory
  is gitignored except for one committed reference run, clearly labelled with
  its commit and date.
