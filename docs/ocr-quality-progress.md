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
- [x] T3a — Fix 1: bilingual-label token-fusion matching (`ddb2ea5`)
- [x] T3b — Fix 2: identifier leading-character OCR normalization (`ba10179`)
- [x] T3c — Fix 3: label:value token-fusion inline extraction (`35342fd`)
- [x] T4 — unchanged-corpus rerun, baseline-vs-new comparison
- [x] T5 — decision gate: **PASSED**, condition A
- [x] T6 — final verification sweep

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

## T3 — implementation log (measured against the real pipeline, not assumed)

**Fix 1 (`ddb2ea5`)** — `docsight/text/script.py:split_by_script`,
`docsight/extract/matching.py:_window_score` (script-split fallback, **strictly
`size==1`** — an earlier version applied it to any window and let an internal
match on `"المجموع الفرعي"` credit a 5-token window, silently absorbing an
amount into a label span; caught by a regression test before landing, not in
production). Also fixed `extract_vendor_block`'s "skip the title" assumption:
the title is itself a fused bilingual token, so excluding `Script.MIXED` from
"textual" meant it never qualified as a row and vendor_name/vendor_address
were shifted by one. **Verified on eval-mixed-000/001**: customer_name,
subtotal, payment_terms, vendor_name, vendor_address all now resolve
correctly (previously None or contaminated on 12/12 mixed docs).

**Fix 2 (`ba10179`)** — `docsight/extract/fields.py:_normalize_identifier`.
Scoped to the dash-separated prefix, capped at 5 chars, requires a letter
present. **Caught a real bug before landing**: without the "must contain a
dash" guard, a pre-existing unrelated defect (`vendor_tax_registration_number`
occasionally grabbing `"Due Date:  28/06/2026"`, no dash) got its digits
corrupted (`06`→`O6`) by treating the whole phrase as a prefix. Fixed by
requiring an actual `-` before this engages at all. **Verified**:
`invoice_number` correct on eval-ar-000/001, eval-mixed-000, eval-en-000;
`purchase_order_number` correct on eval-ar-001; TRNs (pure digit, no dash)
confirmed untouched everywhere.

**Fix 3 (`35342fd`)** — `docsight/extract/matching.py:_split_fused_label_value`
(colon-anchored, value side digits/separators only — never matches an
identifier), `LabelMatch.inline_value`, `docsight/extract/fields.py:_inline_value_token`
(synthetic token reusing the fused token's own bbox/confidence, consumed only
when the normal value region is empty). **Measured impact, not assumed: 4/12**
Arabic `due_date` now correct (eval-ar-000/003/008/010). The label match
itself recovers on **all 12** (confirmed via `LabelIndex.candidates`), but
**8/12 hit a separate, newly-discovered gap**: EasyOCR scrambles the digit
*group* order within the fused token itself (`"12/2026|15"` for an expected
`15/12/2026` — month/year/day, not day/month/year), which `parse_date`'s
patterns don't cover regardless of separator tolerance. This is a different
root cause from label:value fusion, outside the 3-fix budget, and is recorded
here rather than silently left unexplained.

## T4 — unchanged benchmark rerun

Same corpus, same command, same seeds, same scoring — only the three fixes
changed:

```bash
uv run python -m evaluation.run --provider easyocr --device cuda   # 36/36, 0 failed, 108s
uv run python -m evaluation.compare \
    --baseline ../reports/evaluation/baseline-pre-arabic-quality.json \
    --current ../reports/evaluation/latest.json \
    --out ../reports/evaluation/baseline-vs-new-comparison.md
```

`reports/evaluation/baseline-pre-arabic-quality.json` is the frozen pre-fix
report (commit `2f6c475`), kept for reproducible comparison the same way
`baseline.json` and `baseline-v1-easyocr.json` already are.

| Metric | Before (`2f6c475`) | After (`35342fd`) |
|---|---|---|
| OCR CER/WER/digit-ER, all languages | — | **identical to the decimal** |
| Field norm — overall | 54.4% | **75.2%** |
| Field norm — English | 69.6% | **88.1%** |
| Field norm — Arabic | 59.5% | **70.8%** |
| Field norm — mixed | 33.9% | **66.7%** |
| Precision / Recall / F1 — overall | 63.3 / 79.4 / 70.4% | **78.5 / 94.8 / 85.8%** |
| Line-item cells | 64.0% | 64.0% (unchanged — none of the 3 fixes touch line items) |
| Arithmetic consistency | 36.4% (33 evaluable) | 33.3% (**36** evaluable) |
| p50 extraction latency | 25 ms | 78 ms (more matching work; still ~30x smaller than the OCR stage) |

**OCR rows identical on every language — the proof these are extraction-layer
fixes and nothing else.** Full table, every metric, both directions:
`reports/evaluation/baseline-vs-new-comparison.md`.

Arithmetic's apparent drop is the SAME denominator trap ADR-0008 already
documented for the EasyOCR-vs-RapidOCR comparison: mixed went from
`0 consistent / 9 inconsistent / 3 unknown` to `0 / 12 / 0` — three documents
that previously had no amount at all (excluded as `unknown`) now resolve
*some* amount via the newly-fixed fields and are honestly counted as wrong
rather than dropped. Not a regression in the three fixes; a side effect of
measuring 3 more documents than before.

Per-field moves (`ar`): `due_date` 0→33.3%, `invoice_number` 0→91.7%,
`purchase_order_number` 0→33.3%. Per-field moves (`mixed`): `customer_name`
0→100%, `due_date` 0→33.3%, `invoice_number` 0→100%, `payment_terms` 0→83.3%,
`subtotal` 0→83.3%, `vendor_name` 0→58.3%. `vendor_address` stayed at 0% on
both — genuine OCR character noise (comma read as a stray hamza/semicolon),
Category 8, not attempted.

## T5 — decision gate

**Condition A met.** Arabic normalized field accuracy 59.52% → **70.83%**
(≥70%), English improved alongside it (69.64% → 88.10%, not regressed).
Verified directly from `latest.json`, not estimated.

**Frontend work may begin.**

## Remaining Arabic failures (honest accounting)

1. `vendor_address` 0% on Arabic and mixed — genuine OCR punctuation noise
   (Category 8), no safe fix exists.
2. `due_date` still wrong on 8/12 Arabic docs — Fix 3 recovers the label
   match on all 12, but 8 expose a NEW, separate gap: EasyOCR scrambles the
   digit-*group* order within the fused token itself (`"12/2026|15"` for an
   expected `15/12/2026`), which `parse_date` doesn't cover. Documented in
   Fix 3's commit and tests; not attempted (outside the 3-fix budget).
3. `due_date`/`vat_amount` on mixed docs partially still resolve to the
   vendor's TRN number — taxonomy Category 5 (interleaved bilingual blocks),
   explicitly deferred, unchanged by this pass.
4. Arabic root-similarity collisions (Category 4: `الضريبي`/`الضريبة`,
   `صافي`/`الصافي`) — explicitly deferred, needs verified threshold tuning.
5. `purchase_order_number` still 0% on mixed docs, and partially on Arabic
   (33.3%, up from 0%) — some cases are Fix 2's leading-character correction
   working; others still have the label entirely unfound, un-investigated.
6. Line-item quantity/description misalignment (Category 7) — unchanged,
   table reconstruction under high CER, bigger project.
7. Provider comparison in the README is now **stale**: the 3 fixes live in
   the provider-agnostic extraction layer and apply to RapidOCR too, but only
   EasyOCR was re-benchmarked (out of this task's stated scope). Re-running
   RapidOCR under the same corpus is the natural next step before trusting
   that comparison again.

## T6 — final verification

```
uv run pytest tests/test_extraction.py tests/test_text_normalize.py -q  # 163 passed
uv run pytest -q                                                        # 838 passed, 2 skipped (hardware-gated)
uv run ruff check .                                                     # clean
uv run ruff format --check .                                            # clean, 97 files
uv run mypy                                                             # clean, 98 files
uv run python -m evaluation.run --provider easyocr --device cuda        # 36/36, 0 failed
report consistency                                                      # corpus=eval-corpus-v2,
                                                                         # renderer=harfbuzz-glyphs-v1,
                                                                         # invalidity caveat present
git status                                                              # clean after this commit
```

All required report files present: `latest.json`, `latest.md`,
`failures.json`, `arabic-failure-taxonomy.md`,
`baseline-vs-new-comparison.md`, `baseline-pre-arabic-quality.json`.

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
