# OCR quality slice — working progress

Branch `feat/v0.1-ocr-quality`, branched from `feat/v0.1-evaluation` @ `e78b3e0`.

**This file is the resume point.** It is updated after every completed phase so
another session can continue without conversation history. Every number in it
was produced by a command recorded here.

## Repository state at start

- `main` is at `ce7a414` (S10, the backend slice).
- **The evaluation work is NOT merged into `main`.** It lives only on
  `feat/v0.1-evaluation` @ `e78b3e0` ("S11: real evaluation harness"), which has
  no PR and no merge commit. This branch is therefore cut from
  `feat/v0.1-evaluation`, not from `main`, because the whole task depends on the
  harness. Merging S11 to `main` is still an open action for the user.
- Working tree clean at branch creation.

## Architecture baseline

```
backend/
  docsight/
    ingest/       upload validation, PDF/PNG render, storage
    preprocess/   orientation correction
    ocr/          base.py (OcrProvider Protocol) | contract.py (conformance
                  assertions) | oracle.py (replays generator ground truth) |
                  easyocr_provider.py
    text/         normalize, numbers, dates, script, reading_order
    extract/      labels (bilingual dictionary) | matching (LabelIndex) |
                  fields | line_items | confidence
    api/, db/, worker.py, pipeline.py
  synthetic/      deterministic bilingual invoice generator + ground truth
  evaluation/     corpus (36 fixed seeds), runner, metrics/, report, markdown
reports/evaluation/  latest.json (source of truth), latest.md, failures.json
```

Provider contract (`docsight/ocr/base.py`, asserted by `contract.py`):
logical-order standard Unicode (never presentation forms, never visual order),
boxes in the page's own frame, confidence in [0,1], `warmup()` separate from
`read_page()`.

## Baseline metrics (before any change on this branch)

Source: `reports/evaluation/latest.md` @ `ce7a414`, EasyOCR 1.7.2, CUDA
(RTX 3050 Laptop), 36 documents, 0 failures.

| | Overall | English | Arabic | Mixed |
|---|---|---|---|---|
| OCR CER | 45.0% | 6.4% | 57.9% | 64.0% |
| OCR WER | 70.5% | 40.1% | 85.0% | 80.9% |
| Digit error rate | 5.5% | 2.8% | 6.1% | 7.8% |
| Field exact match (raw, micro) | 20.0% | 48.2% | 4.2% | 7.7% |
| Field exact match (normalized, micro) | 30.4% | 72.0% | 4.2% | 14.9% |
| Precision / Recall / F1 | 58.2 / 38.8 / 46.6% | 72.0 / 100.0 / 83.7% | 24.1 / 4.8 / 8.0% | 37.9 / 19.7 / 25.9% |
| Line-item cell accuracy | 8.2% | 24.3% | 0.0% | 0.0% |
| Arithmetic consistency | 50.0% (6/12 evaluable) | 50.0% | n/a | n/a |
| p50 / p95 total latency | 2,176 / 2,642 ms | — | — | — |
| p50 / p95 OCR latency | 2,126 / 2,582 ms | — | — | — |
| p50 extraction latency | 26 ms | — | — | — |

Oracle-OCR baseline (same extraction code, perfect recognition): 97.6% field
exact match overall — 100.0% en, 100.0% ar, **92.9% mixed**. The mixed gap is a
rule-engine defect, not an OCR defect.

## Confirmed root causes (reproduced, not assumed)

Reproduced with the **oracle** provider (perfect OCR) and from
`reports/evaluation/failures.json`:

1. **Date separator.** EasyOCR reads `/` as `|` on this corpus, sometimes as a
   run: observed `14/05|2026`, `28/06|/2026`, `26|11|2026`, `22|02/2026`,
   `08/01//|2026`. `parse_date` correctly refuses to guess, so `issue_date`
   scores 5.6% and `due_date` 8.3%. 67 date mismatches in `failures.json`.
2. **Bilingual VAT rate read as the amount.** Oracle OCR, `eval-mixed-000`:
   line `VAT / ضريبة القيمة المضافة (5%) AED 8,217.18`; the label absorber stops
   before `(5%)`, so the value region is `(5%) AED 8,217.18` and `parse_decimal`
   returns the first number it sees → `Decimal('5')`. Affects every mixed
   document with a non-zero rate.
3. **Zero-rate bilingual VAT.** Oracle OCR, `eval-mixed-001`: reading order
   interleaves the amount into the Arabic label — `VAT / ضريبة القيمة 0.00
   المضافة USD` — and the label absorber swallows the monetary token `0.00`,
   leaving only `USD` as the value. Extraction then falls through to the
   `الضريبي` (TRN) label and returns `677094271500165` as the VAT amount.
4. **Amount preceded by a garbled currency token.** Real OCR, English:
   `SAR 145,503.00` read as `$4R 145,503. 00`; `parse_decimal` takes the `4`
   from `$4R` → `Decimal('4')`. Same failure on `subtotal`, `vat_amount`,
   `total_amount` in `eval-en-001`, `eval-en-007`.
5. **Arabic recognition collapse.** EasyOCR 1.7.2 emits a `شاشاشا…`
   hallucination in place of Arabic text in the held-out font (Scheherazade
   New). Numbers and Latin identifiers on the same lines read comparatively
   well. This is an OCR problem, addressed in Phases 3–4, not a parser problem.

## Checklist

- [x] Phase 0 — context reconstruction, branch, this file
- [ ] Phase 1 — parser fixes (dates, VAT) + regression tests, committed
- [ ] Phase 2 — unchanged evaluation rerun + comparison report, committed
- [ ] Phase 3 — Arabic OCR provider research, written before implementation
- [ ] Phase 4 — provider implementation + benchmark on the same 36 docs
- [ ] Final — ADR, README measured results, verification sweep

## Log

### Phase 0 — complete

Commands run:

```
git status / git branch -a / git log --oneline --graph --decorate -25
git checkout -b feat/v0.1-ocr-quality        # from feat/v0.1-evaluation e78b3e0
uv run python <scratch probe>                # oracle-OCR reproduction of 2 and 3
```

Environment verified: uv 0.11.32, Python 3.12.13, torch 2.13.0+cu126,
`torch.cuda.is_available()` True, easyocr 1.7.2.

Unresolved / deliberately out of Phase 1 scope:

- `AED 4.733.45` (comma OCRed as a dot) normalizes to `473345` because
  `_resolve_separators` treats a repeated separator as thousands grouping. This
  is the documented ambiguity rule in `docsight/text/numbers.py`, not the VAT
  defect, and changing it is a scoring-relevant behaviour change outside the
  stated Phase 1 scope. Recorded, not fixed.
- `due_date` values on mixed documents carry a polluted prefix
  (`509130556560161 تاريخ الاستحقاق: 10/04/2026`) because the block-gap cut does
  not fire on that line. The date still parses correctly; raw exact match
  suffers. Recorded, not fixed.

### Next exact action

Implement Phase 1A (date separator) and 1B (VAT rate) in
`docsight/text/dates.py`, `docsight/text/numbers.py`,
`docsight/extract/matching.py`, `docsight/extract/fields.py`, with regression
tests, then run the targeted tests, full suite, ruff, format check and mypy.
