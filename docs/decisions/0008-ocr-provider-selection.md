# ADR-0008 — EasyOCR is the default; RapidOCR is the Latin-document choice

**Status:** proposed · **Date:** 2026-08-05 · **Extends ADR-0003**

**Revised** on `eval-corpus-v2`. The first version of this ADR was written on
`eval-corpus-v1`, whose Arabic pages contained no readable Arabic — see
*Superseded reasoning* at the end. The decision it reached was right; two of the
reasons behind it were not.

## Context

ADR-0003 defined `OcrProvider` as a Protocol, made EasyOCR the default and named
RapidOCR — PaddleOCR's models exported to ONNX — as "the most credible future
addition". This ADR acts on that.

It could only be decided properly once the corpus rendered Arabic. It did not
until `eval-corpus-v2`: the generator drew deprecated Arabic Presentation Forms,
the evaluation font encodes 1 of the 144 codepoints it used, and every Arabic
glyph on every page was a `.notdef` box
(`reports/evaluation/rendering-corpus-migration.md`).

## Decision

1. **EasyOCR remains the default provider.** On correctly rendered Arabic it is
   not merely ahead, it is the only one of the two that works: Arabic field
   accuracy 59.5% against 25.6%, Arabic line-item cells 67.3% against **0.0%**.
2. **RapidOCR ships as a selectable provider and is the recommended choice for
   Latin-only documents**, where it is decisively better and much faster.
3. **No language routing and no fallback chain is implemented.** The benchmark
   would justify the *idea*; the mechanism does not exist yet. Recorded below as
   a recommendation with its blocking obstacle, per this slice's scope.

## Measured — `eval-corpus-v2`, 36 documents, 0 failures either side

```bash
python -m evaluation.run --provider easyocr  --device cuda
python -m evaluation.run --provider rapidocr --device cpu \
    --out ../reports/evaluation/providers/rapidocr
```

EasyOCR on CUDA, RapidOCR on CPU — the `onnxruntime` CPU wheel has no
`CUDAExecutionProvider`, so **the latency rows are not like-for-like** and
RapidOCR's GPU memory was not measurable. That asymmetry flatters RapidOCR's
latency and is stated rather than hidden.

| Metric | EasyOCR (cuda) | RapidOCR (cpu) | Better |
|---|---|---|---|
| **OCR** | | | |
| CER — English | 4.8% | **0.5%** | RapidOCR |
| CER — Arabic | **12.9%** | 39.0% | EasyOCR |
| CER — mixed | **18.8%** | 48.9% | EasyOCR |
| WER — English | 26.6% | **3.3%** | RapidOCR |
| WER — Arabic | **41.1%** | 45.7% | EasyOCR |
| Digit error rate — overall | **9.4%** | 23.4% | EasyOCR |
| Digit error rate — English | 5.3% | **0.1%** | RapidOCR |
| **Digit error rate — Arabic** | **10.2%** | 33.2% | **EasyOCR** |
| Digit error rate — mixed | **12.8%** | 37.5% | EasyOCR |
| **Extraction** | | | |
| Field exact match (raw) — overall | 40.7% | **41.7%** | RapidOCR |
| Field exact match (normalized) — overall | **54.4%** | 48.8% | EasyOCR |
| Field exact match — English | 69.6% | **91.1%** | RapidOCR |
| **Field exact match — Arabic** | **59.5%** | 25.6% | **EasyOCR** |
| Field exact match — mixed | **33.9%** | 29.8% | EasyOCR |
| Precision / Recall / F1 — overall | 63.3 / **79.4** / **70.4%** | **78.3** / 56.4 / 65.6% | mixed |
| F1 — English | 82.1% | **95.3%** | RapidOCR |
| F1 — Arabic | **74.6%** | 40.8% | EasyOCR |
| **Line items** | | | |
| Cell accuracy — overall | **64.0%** | 28.9% | EasyOCR |
| Cell accuracy — English | 56.7% | **85.2%** | RapidOCR |
| **Cell accuracy — Arabic / mixed** | **67.3% / 68.4%** | **0.0% / 0.0%** | **EasyOCR** |
| Row-count match — overall | **94.4%** | 27.8% | EasyOCR |
| **Performance** | | | |
| p50 / p95 total latency | 2,262 / 2,666 ms | **956 / 1,093 ms** | RapidOCR† |
| p50 / p95 OCR latency | 2,221 / 2,614 ms | **916 / 1,043 ms** | RapidOCR† |
| p50 / p95 extraction latency | 26 / 34 ms | **20** / 38 ms | — |
| Device | cuda | cpu | — |
| GPU memory | not instrumented | n/a (CPU wheel) | — |
| **Operational** | | | |
| Document failures / crashes | 0 | 0 | tie |
| Empty OCR pages | 0 | 0 | tie |
| Fields present but missing a box | 0 | 0 | tie |
| **Oracle-OCR ceiling** | 100.0% | 100.0% | tie |

† On different devices. RapidOCR is nonetheless faster on a CPU than EasyOCR is
on a GPU, which is a real result even though the comparison is not controlled.

### The arithmetic row is a trap, and is reported as one

| | EasyOCR | RapidOCR |
|---|---|---|
| Arithmetic consistency rate | 36.4% | **100.0%** |
| Documents it was evaluable on | **33 of 36** | **11 of 36** |

RapidOCR's perfect score is computed on the eleven documents where it found
enough amounts to check. On the other twenty-five it did not find them at all,
so they are `unknown` and silently leave the denominator. EasyOCR attempts
thirty-three and gets twenty-one wrong. Reading the rate alone inverts the
truth, which is why both columns carry their denominator here.

EasyOCR's own rate *fell* from v1's 66.7% for the same reason in reverse: on v1
it could not read Arabic amounts at all, so those documents were excluded; now
it reads them and some are wrong. A metric that improves when a system stops
seeing the data is a metric to quote carefully.

## Why EasyOCR keeps the default

Per-field Arabic accuracy, `eval-corpus-v2`:

| Field | EasyOCR | RapidOCR |
|---|---|---|
| `subtotal` | **100.0%** | 0.0% |
| `vendor_tax_registration_number` | **100.0%** | 0.0% |
| `issue_date` | **100.0%** | 0.0% |
| `document_type` | 100.0% | 100.0% |
| `customer_name` | **83.3%** | 0.0% |
| `vat_amount` | 83.3% | **100.0%** |
| `payment_terms` | **75.0%** | 0.0% |
| `vendor_name` | **75.0%** | 25.0% |
| `total_amount` | **58.3%** | 0.0% |
| `currency` | 58.3% | **100.0%** |

This is not a close call. On the language half of a bilingual MENA invoice
product, RapidOCR returns nothing usable for eight of fourteen fields, and zero
line-item cells on Arabic *and* mixed pages.

**The cause is this adapter's own trade-off, and it is documented rather than
hidden.** RapidOCR's word-level boxes are derived by slicing the recognised line
left to right — visual order — so on an RTL line every word comes back
character-reversed. Measured with the shared contract assertion: reversed scored
100 where logical scored 60. ADR-0006 is unambiguous that reversed Arabic cannot
be repaired downstream, because NFKC folds Presentation Forms without undoing
bidi and the result is valid Arabic in the wrong order — plausible and silently
wrong. So `_iter_detections` emits any Arabic-bearing line **whole**, where
recognition is verified logical, and splits only Latin lines into words.

A whole row arriving as one token has no columns, which is exactly why Arabic
and mixed cell accuracy is 0.0% rather than merely poor.

RapidOCR's Arabic CER of 39.0% against EasyOCR's 12.9% is a separate,
independent weakness: `arabic_PP-OCRv5_rec_mobile` genuinely reads this
typeface worse. Fixing the word-box defect would not close that gap.

## Recommendation — not implemented — language-aware selection

The split is clean enough to be worth acting on later: RapidOCR is better on
every English metric (CER 0.5% vs 4.8%, F1 95.3% vs 82.1%, cells 85.2% vs
56.7%) and worse on every Arabic one.

It is **not** implemented here, for a reason the benchmark cannot resolve:
**language is not known before OCR runs.** `docsight.text.detect_language`
classifies text the pipeline does not have until a provider has already read the
page. The options each carry a real cost — run a cheap detector pass first,
run both providers and choose, or take the language as an upload hint — and
choosing between them is a pipeline design decision with its own latency and
contract consequences, not a benchmark result. It needs its own ADR.

A **fallback chain** (try one, fall back on failure) is *not* justified: both
providers completed 36/36 documents with zero crashes and zero empty pages.
There is no failure to fall back from. The difference is quality, not
availability, and a fallback triggered by quality is a routing decision wearing
a disguise.

## Alternatives rejected

**Surya.** Capable, actively developed, Arabic benchmarked upstream, returns
polygons and confidence. Rejected on licence: the code is Apache-2.0 but the
model weights carry a modified AI Pubs Open Rail-M licence with a commercial
gate above $5M revenue. A default whose working artefact needs a negotiation is
not a default. Secondarily, Surya 2 is a 650M-parameter VLM deployed through
vLLM in Docker or llama.cpp — not `uv sync` on a laptop (ADR-0001).

**PaddleOCR directly.** ADR-0003's two reasons still hold: visual-order Arabic
(its own issue #14948) and `paddlepaddle` as a second framework beside torch.
RapidOCR delivers the same models without the framework.

**Tesseract 5.** Still deferred. Apache-2.0, maintained, `ara.traineddata` is a
drop-in, `image_to_data` gives per-word boxes and confidences. It needs a
machine-wide binary install, which is the user's to authorise. Now that the
corpus renders Arabic its numbers would finally *mean* something, so the reason
to defer is narrower than before — it is worth adding when someone is willing to
install it.

## Consequences

- Two real providers exercise the same contract, which is what the contract was
  for. `assert_reads_logical_order` earned its place twice: it caught RapidOCR's
  visual-order word boxes before they shipped as plausible Arabic.
- `rapidocr` stays a **separate extra** from `ocr`. Folding it in would make
  torch a transitive requirement of the provider whose advantage is not needing
  it.
- Arabic extraction is now genuinely measurable and genuinely partial: 59.5%
  field accuracy and 67.3% line-item cells with the default provider. Usable for
  a demo with a human reviewer in the loop; not usable unattended.
- The next OCR-quality question is no longer "which provider" but "why is
  EasyOCR's Arabic CER 12.9%" — a recognition-quality question against a corpus
  that can finally answer it.

## Superseded reasoning

The first version of this ADR reached the same decision — EasyOCR stays default
— from an Arabic comparison run on `eval-corpus-v1`, plus a diagnostic on the
development fonts. Two of its claims are now corrected:

- It reported RapidOCR winning **aggregate** field accuracy (54.2% vs 39.3%)
  and framed the decision as trading aggregate accuracy for digit safety. On
  `eval-corpus-v2` EasyOCR wins normalized field accuracy outright (54.4% vs
  48.8%) as well as Arabic, cells and row counts. There is no aggregate
  trade-off to make.
- It described the dev-font run as the only source of Arabic signal. That run
  measured the system against the fonts it was developed on, which is what
  held-out fonts exist to prevent. `eval-corpus-v2` measures the held-out font
  with correct rendering, and supersedes it.
