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
- [x] Phase 1 — parser fixes (dates, VAT) + regression tests, committed
- [x] Phase 2 — unchanged evaluation rerun + comparison report, committed
- [x] Phase 3 — Arabic OCR provider research, written before implementation
- [x] Phase 4 — provider implementation + benchmark on the same 36 docs
- [x] Final — ADR, README measured results, verification sweep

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

### Phase 1 — complete (`c169069`, `29b0cce`)

Changed, all in `backend/`:

- `docsight/text/dates.py` — `_NUMERIC_SEPARATOR = [-/.|\]{1,3}` between
  numeric date components only. Not a global pipe replacement;
  `parse_date("4|August|2026")` is still `None`. Validation unchanged.
- `docsight/text/numbers.py` — `parse_rate_annotation` / `is_rate_annotation`
  (a token that is *entirely* a rate), `is_amount_token` (parses as a number
  and carries no letters), `select_amount_text` (of the numeric runs in a
  string, most digits wins).
- `docsight/extract/matching.py` — label absorption stops at a monetary token.
- `docsight/extract/fields.py` — `_pick_amount` drops rate tokens and skips to
  the first amount token; decimal fields then take `select_amount_text` of the
  result. Rate and full value region recorded as notes; bbox merged from the
  tokens actually chosen.
- Tests: `TestOcrPlausibleDateSeparators`, `TestRateAnnotation`,
  `TestAmountToken`, `TestSelectAmountText` in `tests/test_text_numbers_dates.py`;
  `TestVatLineParsing` (9 cases, en/ar/bilingual) in `tests/test_extraction.py`.

Commands run:

```
uv run pytest tests/test_text_numbers_dates.py tests/test_extraction.py -q
uv run pytest -q          # 727 passed, 1 skipped
uv run ruff check .       # clean
uv run ruff format --check .   # clean
uv run mypy               # clean, 94 files
```

Note on `29b0cce`: the first Phase 1 commit assumed `SAR` and the amount are
separate OCR tokens. Verified against the real provider, they are not —
EasyOCR returns `$4R 145,503. 00` as one token — so `select_amount_text` was
added to choose the substring. Caught by the Phase 2 rerun, not by assumption.

### Phase 2 — complete (`bc7b843`)

Corpus, scoring, seeds, fonts and OCR configuration all unchanged. Same
command as the baseline:

```
uv run python -m evaluation.run --provider easyocr --device cuda   # 36/36, 0 failed, 88 s
uv run python -m evaluation.compare                                 # writes comparison.md
```

Baseline `ce7a414` → current `29b0cce`, EasyOCR 1.7.2 CUDA, 36 documents,
0 failures on both sides.

| Metric | overall | English | Arabic | Mixed |
|---|---|---|---|---|
| OCR CER | 45.0 → 45.0% | 6.4 → 6.4% | 57.9 → 57.9% | 64.0 → 64.0% |
| OCR WER | 70.5 → 70.5% | 40.1 → 40.1% | 85.0 → 85.0% | 80.9 → 80.9% |
| Digit error rate | 5.5 → 5.5% | 2.8 → 2.8% | 6.1 → 6.1% | 7.8 → 7.8% |
| Field exact match (raw) | 20.0 → **23.2%** | 48.2 → **57.7%** | 4.2 → 4.2% | 7.7 → 7.7% |
| Field exact match (normalized) | 30.4 → **34.5%** | 72.0 → **84.5%** | 4.2 → 4.2% | 14.9 → 14.9% |
| Field F1 | 46.6 → **51.3%** | 83.7 → **91.6%** | 8.0 → 8.0% | 25.9 → 25.9% |
| Line-item cell accuracy | 8.2 → 8.2% | 24.3 → 24.3% | 0.0 → 0.0% | 0.0 → 0.0% |
| Arithmetic consistency | 50.0 → **66.7%** | — | — | — |
| Oracle-OCR field match | 97.6 → **100.0%** | 100 → 100% | 100 → 100% | 92.9 → **100.0%** |

Per field: `issue_date` 5.6 → 33.3%, `due_date` 8.3 → 27.8%, `total_amount`
22.2 → 27.8%, `subtotal` and `vat_amount` 27.8 → 30.6%. Everything else
unchanged. Latency unchanged within noise (p50 total 2,176 → 2,186 ms).

**Parser improvement vs OCR improvement.** Every OCR metric is *identical* to
the baseline, to the digit — no recognition changed, and none was expected to.
The extraction metrics moved on their own. Arabic and mixed field accuracy did
not move at all, because their bottleneck is not parsing: EasyOCR does not read
the Arabic text on these pages, so there is nothing for a better parser to
parse. The rule engine now scores **100.0% on all three languages with perfect
OCR input**, which is the ceiling; from here every remaining point is a
recognition problem. That is what Phases 3 and 4 address.

### Phase 3 — complete. See `docs/ocr-provider-research.md`

**The premise of Phases 3–4 turned out to be wrong, and this is the headline
result of the whole slice.**

Arabic OCR is not the bottleneck. The evaluation corpus does not render Arabic.
Scheherazade New — the held-out evaluation font — encodes **1 of 144** Arabic
Presentation Forms codepoints, and ADR-0006 has the generator draw pre-shaped
Presentation Forms. So every Arabic glyph on every evaluation page is a
`.notdef` box, and the recognisers are reading those boxes correctly.

Measured (`fontTools`, `getBestCmap()` over `U+FE70–FEFF`):

| Font | Role | Base Arabic | Presentation Forms |
|---|---|---|---|
| Amiri | dev | 6/6 | 140/144 |
| Noto Naskh Arabic | dev | 6/6 | 141/144 |
| Cairo | dev | 6/6 | 89/144 |
| Scheherazade New | **eval** | 6/6 | **1/144** |

Independently corroborated: RapidOCR's `arabic_PP-OCRv5_rec_mobile` — different
vendor, architecture and training set — emits the same `شششش` on the same pages
while reading the numbers at confidence 1.00.

Nothing catches this: unit tests use the dev fonts (which encode the block) and
score through the `oracle` provider, which never looks at a pixel.

Selected: **RapidOCR** (Apache-2.0 code *and* models, `arabic_PP-OCRv5_rec_mobile`,
ONNX Runtime CPU/CUDA with no second DL framework, boxes + per-line confidence,
~20 MB of models, active 2026-07-21 release). Risk to test, not assume:
PaddleOCR models return Arabic in visual order, which the provider contract
forbids; `assert_reads_logical_order` decides it.

Rejected: **Surya** (model weights under modified AI Pubs Open Rail-M — a
commercial gate; and vLLM/Docker deployment). **PaddleOCR direct** (ADR-0003's
reasons still hold). **Tesseract 5** deferred — needs a machine-wide binary
install that is the user's to authorise, and would only add a third column of
tofu-reading scores until the corpus renders Arabic.

Commands run:

```
uv run --with rapidocr --with onnxruntime --no-project python <scratch probe>
uv run --with fonttools --no-project python <scratch cmap probe>
```

### Phase 4 — complete. See ADR-0008

Added `docsight/ocr/rapidocr_provider.py`, the `rapidocr` extra (separate from
`ocr` — its whole advantage is needing no torch), `Settings.ocr_provider`
gained `"rapidocr"`, `build_provider` gained a branch, and
`evaluation/run.py --provider` gained a choice. `evaluation/run.py` now also
builds the report's `reproduce_command` from the actual arguments; it was
hardcoded to `--provider easyocr --device cuda`, so any non-default run printed
a false statement in a generated report.

`tests/test_ocr_rapidocr.py`: 10 fast tests (device resolution, detection
flattening, missing-dependency message) + 9 `slow` tests (full provider
contract on all three languages, logical order, no presentation forms,
word-level boxes). No model download in the fast path.

**The word-box / RTL trade-off, which explains RapidOCR's Arabic numbers.**
`return_word_box=True` gives per-word text, confidence and polygon — much better
evidence than EasyOCR's phrases (`Invoice No.INV-2026-612317` as one detection).
But RapidOCR derives word boxes by slicing the recognised line left to right,
which is visual order, so on an RTL line every word's characters come back
reversed. Caught by `assert_reads_logical_order`: reversed scored 100, logical
60. Line-level output *is* logical (100 vs 67). So `_iter_detections` emits any
Arabic-bearing line whole and splits only Latin lines into words. Correct and
safe, and the direct cause of RapidOCR's Arabic table-cell collapse — the whole
row arrives as one token, so no cell can be assigned to a column.

Commands run (all 36 documents, 0 failures in all four):

```
uv run python -m evaluation.run --provider rapidocr --device cpu \
    --out ../reports/evaluation/providers/rapidocr
uv run python -m evaluation.run --provider rapidocr --device cpu --no-held-out-fonts \
    --out ../reports/evaluation/diagnostic-dev-fonts/rapidocr
uv run python -m evaluation.run --provider easyocr --device cuda --no-held-out-fonts \
    --out ../reports/evaluation/diagnostic-dev-fonts/easyocr
uv run python -m evaluation.compare --baseline ... --current ... --out ...
```

Dev-font diagnostic — the only run in which Arabic renders. **Diagnostic, not a
reported result**: these are the fonts the system was developed against.

| Metric | EasyOCR (cuda) | RapidOCR (cpu) |
|---|---|---|
| CER en / ar / mixed | 2.4 / **14.7** / **27.9%** | **0.1** / 26.7 / 40.6% |
| WER en / ar / mixed | 14.5 / 35.8 / 47.9% | **0.9** / 37.2 / 58.5% |
| Digit ER overall / ar | **7.2 / 4.0%** | 22.5 / 34.1% |
| Field norm overall | 39.3% | **54.2%** |
| Field norm en / ar / mixed | 57.7 / **44.0** / 16.1% | **98.2** / 35.1 / **29.2%** |
| Field F1 overall | 56.4% | **70.3%** |
| Cells overall / en / ar / mixed | **58.2** / 75.7 / **49.1 / 49.5%** | 36.0 / **99.5** / 6.4 / 0.0% |
| Arithmetic consistency | **90.5%** | 65.2% |
| p50 / p95 total latency | 2,305 / 2,688 ms | **1,113 / 1,322 ms** |
| Oracle-OCR field norm | 100.0% | 100.0% |

Held-out corpus (English is real; Arabic and mixed are the tofu pages):

| Metric | EasyOCR (cuda) | RapidOCR (cpu) |
|---|---|---|
| CER / WER — English | 6.4 / 40.1% | **0.5 / 4.8%** |
| Field norm — English | 84.5% | **92.3%** |
| Field F1 — English | 91.6% | **96.0%** |
| Cells — English | 24.3% | **96.2%** |
| Arithmetic consistency | 66.7% | **100.0%** |
| p50 total latency | 2,186 ms | **1,456 ms** |

Devices differ (the `onnxruntime` CPU wheel has no `CUDAExecutionProvider`), so
latency is not like-for-like — and RapidOCR is still twice as fast on CPU as
EasyOCR on GPU. GPU memory was not measurable for RapidOCR for the same reason.

**Decision: EasyOCR stays the default.** RapidOCR wins aggregate accuracy and
speed but loses on Arabic digits (34.1% vs 4.0%) and Arabic tables (6.4% vs
49.1%), which an invoice product cannot trade away. RapidOCR ships as a
selectable provider and is the recommended choice for Latin-dominant documents.

### Unresolved issues

1. **The corpus does not render Arabic.** Highest-value fix in the project.
   Scheherazade New encodes 1/144 Presentation Forms; the generator draws them.
   `uharfbuzz` is installed and ADR-0006 already names it as the reserved
   fallback for exactly this. Cairo (89/144) means the dev corpus is partly
   affected too. Not fixed here: changing fonts or the generator is outside
   this slice's stated scope.
2. **RapidOCR word boxes are visual-order on RTL lines.** Fixing this — and
   proving it with `assert_reads_logical_order` — is the single change that
   would make RapidOCR the default outright. Not guessed at, because a wrong
   bidi transform is the exact defect class ADR-0006 exists to prevent.
3. `AED 4.733.45` (a comma OCRed as a dot) still normalizes to `473345`.
   `_resolve_separators` treats a repeated separator as thousands grouping —
   the documented ambiguity rule, pinned by a test, not this slice's defect.
4. `due_date` on mixed documents carries a polluted raw prefix; the date parses
   correctly, raw exact match suffers.
5. `purchase_order_number` is 0.0% on the held-out corpus in both providers.
   Not investigated.

### Next exact action

Fix the generator's Arabic rendering so it does not depend on the deprecated
Presentation Forms block — `uharfbuzz` shaping in `synthetic/shaping.py`, per
ADR-0006's own reserved fallback — then re-run all four evaluations. Every
Arabic number in this repository is meaningless until that is done. **Frontend
work should not start before it.**
