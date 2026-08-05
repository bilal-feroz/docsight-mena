# OCR quality slice — working progress

**Continuation entry point.** Read this file top-to-bottom before doing
anything else; it is kept current so a session can resume with zero prior
chat context. Every number here was produced by a command recorded here.

## Where things stand right now

- `main` @ `cb3a7fe` contains everything through the OCR-quality slice
  (parser fixes, HarfBuzz Arabic rendering, `eval-corpus-v2`, RapidOCR
  provider, ADR-0008). Merged via PR #3.
- Current branch: **`feat/v0.1-arabic-quality`**, created from `main` @
  `cb3a7fe`.
- Goal of this branch: improve EasyOCR's Arabic/mixed extraction quality using
  evidence from `eval-corpus-v2` (the corpus with correct Arabic rendering).
- **Do not** touch corpus seeds/fonts/layouts/degradations/scoring. Do not add
  another OCR provider. Do not weaken validation/evaluation rules.

## Full history (for context only — do not re-derive)

Session 1 (`feat/v0.1-ocr-quality`, commits `c169069`..`e2959cd`, now on
`main`): parser fixes (date `|` separator, VAT rate-vs-amount), unchanged-
corpus rerun, OCR provider research and RapidOCR implementation, then the
discovery that `eval-corpus-v1`'s Arabic pages were `.notdef` tofu (generator
drew deprecated Presentation Forms; the eval font encodes 1/144 of them).
Session 2 (same branch): HarfBuzz/FreeType glyph renderer replacing the
Presentation Forms pipeline, `eval-corpus-v2`, both providers re-benchmarked,
ADR-0008 revised — EasyOCR is the default (Arabic field accuracy 59.5% vs
RapidOCR's 25.6%; RapidOCR's word boxes are visual-order on RTL lines, so it
returns zero Arabic line-item cells).

**Current EasyOCR baseline on `eval-corpus-v2`** (36 docs, 0 failures):

| | Overall | English | Arabic | Mixed |
|---|---|---|---|---|
| OCR CER | 12.8% | 4.8% | 12.9% | 18.8% |
| Field exact match (normalized) | 54.4% | 69.6% | 59.5% | 33.9% |
| Line-item cell accuracy | 64.0% | 56.7% | 67.3% | 68.4% |
| Arithmetic consistency | 36.4% (33 evaluable) | 58.3% | 41.7% | 0.0% |

Per-field, Arabic: `invoice_number` 0%, `due_date` 0%, `purchase_order_number`
0%, `vendor_address` 0%, `issue_date` 100% (normalized), `currency` 58.3%.
Per-field, mixed: `invoice_number` 0%, `due_date` 0%, `purchase_order_number`
0%, `customer_name` 0%, `vendor_name` 0%, `vendor_address` 0%, `payment_terms`
0%, `currency` 75%.

Full detail: `reports/evaluation/latest.md`, `docs/decisions/0008-ocr-provider-selection.md`.

## Checklist — this branch

- [x] T1 — failure taxonomy from `failures.json` + pipeline inspection
      (`reports/evaluation/arabic-failure-taxonomy.md`, commit `3abc043`)
- [x] T2 — select ≤3 fixes, documented before coding (this file, below)
- [ ] T3a — Fix 1: bilingual-label token-fusion matching
- [ ] T3b — Fix 2: identifier leading-character OCR normalization
- [ ] T3c — Fix 3: label:value token-fusion inline extraction
- [ ] T4 — unchanged-corpus rerun, baseline-vs-new comparison
- [ ] T5 — decision gate (frontend go/no-go)
- [ ] T6 — final verification sweep

## T2 — selected fixes (documented before coding, per instructions)

Full mechanism/evidence for each is in
`reports/evaluation/arabic-failure-taxonomy.md`. Summary here:

**Fix 1 — bilingual-label token fusion** (taxonomy Category 1). EasyOCR
returns `"Bill To فاتورة إلى"` as ONE token on every mixed document; the
window-based fuzzy matcher can only test it as a single (too-long) string
against each spelling and fails. `customer_name` then false-matches a
different line, which corrupts `vendor_name`/`vendor_address`
(`extract_vendor_block`'s search-region `upper_bound` comes from the false
match's y-position) and `payment_terms` never matches at all. **48 field
instances, 12/12 mixed docs.** Fix: when a single token contains both an
Arabic letter and a Latin letter (only possible via OCR fusion — real words
never mix scripts), also test it split at script-transition boundaries.
`docsight/extract/matching.py`.

**Fix 2 — identifier leading-character OCR confusion** (Category 3). EasyOCR
reads `INV-` as `[NV-` and `PO-` as `P0-`, consistently, in all three
languages. Field is already found at 0.67–0.99 confidence; only the first
character is wrong. **26+ field instances.** Fix: a small, symmetric
confusion table (`[`→`I`, `0`→`O`) applied only to the alphabetic *prefix* of
`kind="identifier"` values when deriving `normalized_value`; raw `value`
untouched. `docsight/extract/fields.py`.

**Fix 3 — label:value token fusion** (Category 2). `due_date`'s Arabic label
tail fuses with its own value into one token: `"الاستحقاق : 2026|04|13"`.
Whole-string ratio against the spelling scores 73.2, just under the 78
threshold, so the real label never matches; `due_date` instead false-matches
`issue_date`'s label and returns *issue_date's value*. **12/12 Arabic docs,
wrong date, not a formatting miss.** Fix: colon-anchored split
(`label : digit/separator-only value`) — cannot fire on identifiers (no colon
used there) — test the label part alone; if it clears threshold, carry the
value fragment on a new `LabelMatch.inline_value` field, consumed by
`extract_scalar_field` as a fallback synthetic token only when the normal
token-based value region is empty. `docsight/extract/matching.py`,
`docsight/extract/fields.py`.

**Not selected** (documented, deferred, with reasons): Category 4 (Arabic
root-similarity collisions — needs verified threshold tuning against every
existing intentional fuzzy-match case first), Category 5 (interleaved
bilingual blocks — needs absorption-logic redesign), Category 6 (currency `$`
false positive — no safe discriminating rule designed yet), Category 7
(line-item row/column misassignment — table reconstruction, bigger project),
Category 8 (genuine OCR character errors — no safe fix exists by definition).

## Environment note

`uv sync` reverts torch to the CPU build and can also revert
`opencv-python-headless` in a way that breaks `import cv2` (hit this on this
branch). After any `uv sync --extra ocr [--extra rapidocr]`, run:

```bash
uv pip install --reinstall --index-url https://download.pytorch.org/whl/cu126 torch==2.13.0 torchvision==0.28.0
uv run python -c "import cv2, torch; print(cv2.__version__, torch.cuda.is_available())"
```

If `cv2` still fails to import after that, `uv pip install --reinstall
opencv-python-headless==5.0.0.93` then re-run `uv sync` to pull numpy back to
the pinned `2.4.4` (the opencv reinstall alone drifts it to `2.5.1`).

## Next exact action

Implement Fix 1 (`docsight/extract/matching.py`), with regression tests
(Arabic, English, mixed, negative cases proving no false-splits on ordinary
tokens/identifiers), run targeted tests, commit separately. Then Fix 2, then
Fix 3, each as its own commit. Then T4 (rerun), T5 (decision gate), T6
(verification sweep).
