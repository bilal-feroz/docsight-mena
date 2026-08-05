# ADR-0008 — RapidOCR ships as a second provider; EasyOCR stays the default

**Status:** proposed · **Date:** 2026-08-05 · **Supersedes nothing; extends ADR-0003**

## Context

ADR-0003 defined `OcrProvider` as a Protocol, made EasyOCR the default, and
named RapidOCR — PaddleOCR's models exported to ONNX — as "the most credible
future addition". This ADR acts on that, and records what measuring it revealed.

The work was commissioned to fix "Arabic OCR quality is substantially worse than
English", from Arabic CER 57.9% and mixed 64.0% against English 6.4% in the
`ce7a414` evaluation.

## The premise was wrong, and finding that out is the main result

The evaluation corpus does not contain readable Arabic.

Scheherazade New — the held-out evaluation font — encodes **1 of 144** codepoints
in the Arabic Presentation Forms block (`U+FE70–FEFF`), measured with
`fontTools.getBestCmap()`. ADR-0006 has the generator pre-shape Arabic in Python
and draw the resulting Presentation Forms, because the Windows Pillow wheel has
no RAQM. That reasoning still holds; what it did not anticipate is that the
Presentation Forms block is deprecated and modern OpenType Arabic fonts
implement shaping through `GSUB` rather than encoding it. So every Arabic glyph
on every evaluation page renders as `.notdef` — a box.

| Font | Role | Base Arabic | Presentation Forms |
|---|---|---|---|
| Amiri | development | 6/6 | 140/144 |
| Noto Naskh Arabic | development | 6/6 | 141/144 |
| Cairo | development | 6/6 | 89/144 |
| **Scheherazade New** | **evaluation** | 6/6 | **1/144** |

Corroborated independently: RapidOCR's `arabic_PP-OCRv5_rec_mobile` — different
vendor, architecture and training data — emits the same degenerate `شششش` on the
same pages while reading the numbers on those pages at confidence 1.00. Two
unrelated recognisers do not fail identically by coincidence. They are not
failing; they are reading boxes.

Nothing catches this. Unit tests render with the development fonts, which encode
the block, and score through the `oracle` provider, which replays ground-truth
tokens and never looks at a pixel.

**Therefore the Arabic and mixed figures in `reports/evaluation/latest.md` are
not measurements of Arabic OCR and must not be quoted as such, for any
provider.** Every Arabic claim below comes from a separate diagnostic run on the
development fonts, which do render.

## Decision

1. **Ship `RapidOcrProvider`** behind the existing interface. Apache-2.0 code
   *and* models, ONNX Runtime rather than a second deep-learning framework
   (~20 MB of models against EasyOCR's ~100 MB), actively released 2026-07-21
   against EasyOCR's 2024-09-24 with an unpinned `torch`.
2. **EasyOCR remains the default.** It is beaten decisively on English and beats
   RapidOCR on exactly the two things an invoice product cannot compromise on:
   digits and table structure.
3. **RapidOCR is the recommended provider for Latin-dominant documents**, and
   the presumptive future default once its RTL word-box defect is fixed.
4. **Do not treat this as settled for Arabic** until the corpus renders Arabic.

## Measured — development fonts, the only run that says anything about Arabic

`python -m evaluation.run --provider {easyocr|rapidocr} --device {cuda|cpu} --no-held-out-fonts`
36 documents, 0 failures on both sides. EasyOCR on CUDA, RapidOCR on CPU — the
`onnxruntime` CPU wheel has no `CUDAExecutionProvider`, so **the latency
comparison is not like-for-like and flatters neither side by design**: RapidOCR
is twice as fast on a CPU as EasyOCR on a GPU.

| Metric | EasyOCR (cuda) | RapidOCR (cpu) | Better |
|---|---|---|---|
| CER — English | 2.4% | **0.1%** | RapidOCR |
| CER — Arabic | **14.7%** | 26.7% | EasyOCR |
| CER — mixed | **27.9%** | 40.6% | EasyOCR |
| **Digit error rate — overall** | **7.2%** | 22.5% | **EasyOCR** |
| **Digit error rate — Arabic** | **4.0%** | 34.1% | **EasyOCR** |
| Digit error rate — English | 3.3% | **0.0%** | RapidOCR |
| Field exact match (normalized) — overall | 39.3% | **54.2%** | RapidOCR |
| Field exact match — English | 57.7% | **98.2%** | RapidOCR |
| Field exact match — Arabic | **44.0%** | 35.1% | EasyOCR |
| Field exact match — mixed | 16.1% | **29.2%** | RapidOCR |
| Field F1 — overall | 56.4% | **70.3%** | RapidOCR |
| **Line-item cell accuracy — overall** | **58.2%** | 36.0% | **EasyOCR** |
| Line-item cell accuracy — English | 75.7% | **99.5%** | RapidOCR |
| **Line-item cell accuracy — Arabic** | **49.1%** | 6.4% | **EasyOCR** |
| **Arithmetic consistency** | **90.5%** | 65.2% | **EasyOCR** |
| p50 / p95 total latency | 2,305 / 2,688 ms | **1,113 / 1,322 ms** | RapidOCR |
| Oracle-OCR field exact match | 100.0% | 100.0% | tie |

Held-out corpus, for completeness — English is a real result, Arabic and mixed
are the tofu pages and are recorded rather than interpreted:

| Metric | EasyOCR (cuda) | RapidOCR (cpu) |
|---|---|---|
| CER — English | 6.4% | **0.5%** |
| WER — English | 40.1% | **4.8%** |
| Field exact match (normalized) — English | 84.5% | **92.3%** |
| Field F1 — English | 91.6% | **96.0%** |
| Line-item cell accuracy — English | 24.3% | **96.2%** |
| Arithmetic consistency | 66.7% | **100.0%** |
| p50 total latency | 2,186 ms | **1,456 ms** |

## Why EasyOCR keeps the default despite losing on aggregate accuracy

RapidOCR wins overall field accuracy (54.2% vs 39.3%) and F1 (70.3% vs 56.4%),
and is twice as fast. It still does not get the default, for one reason with two
faces.

**Digits are money.** A 34.1% digit error rate on Arabic against EasyOCR's 4.0%
is disqualifying in an invoice product, whatever the aggregate says. A wrong
letter in a vendor name is cosmetic; a wrong digit in a total is a booking error.

**Arabic tables collapse.** 6.4% cell accuracy against 49.1%, and 0.0% against
49.5% on mixed. Arithmetic consistency — the independent check that catches a
misread amount regardless of what confidence claimed — drops from 90.5% to 65.2%.

Both faces have the same cause, and it is this adapter's own trade-off, not a
model defect. RapidOCR's word-level boxes are derived by slicing the recognised
line left to right, which is *visual* order; on an RTL line that returns each
word's characters reversed. Measured against the shared contract assertion:
reversed scored 100 where logical scored 60. ADR-0006 is unambiguous that
reversed Arabic cannot be repaired downstream — NFKC folds Presentation Forms
but does not undo bidi, so it normalizes into valid Arabic in the wrong order,
which looks entirely plausible and is silently wrong.

So `_iter_detections` emits any line containing Arabic **whole**, at line level,
where recognition is verified logical (100 against 67), and splits only
Latin-script lines into words. That is correct and safe, and it is why Arabic
table cells cannot be assigned to columns: the whole row arrives as one token.

Fixing it — recovering word boxes on RTL lines and proving the result with
`assert_reads_logical_order` — is the single change that would make RapidOCR the
default outright. It was not attempted here rather than guessed at, because a
wrong bidi transform is precisely the class of defect ADR-0006 exists to prevent.

## Alternatives rejected

**Surya.** Capable and actively developed, Arabic explicitly benchmarked
upstream, returns polygons and confidence. Rejected on licence: the code is
Apache-2.0 but the model weights carry a modified AI Pubs Open Rail-M licence
with a commercial gate above $5M revenue. A default whose working artefact needs
a negotiation is not a default. Secondarily, Surya 2 is a 650M-parameter VLM
deployed through vLLM in Docker or llama.cpp, which is not `uv sync` on a laptop.

**PaddleOCR directly.** ADR-0003's two reasons both still hold — visual-order
Arabic (its own issue #14948) and `paddlepaddle` as a second framework beside
torch. RapidOCR delivers the same models without the framework.

**Tesseract 5.** Deferred, not rejected. Apache-2.0, maintained, `ara.traineddata`
is a drop-in, `image_to_data` gives per-word boxes and confidences. It needs a
machine-wide binary install, which is the user's to authorise; and until the
corpus renders Arabic it would only produce a third column of tofu-reading
scores. Its LSTM engine reconstructs boxes from one x-coordinate per character,
weakest exactly on joined scripts. Revisit when the numbers would mean something.

## Consequences

- Two real providers now exercise the same contract, which is what the contract
  was for. `assert_reads_logical_order` earned its place: it caught a live
  visual-order violation that would otherwise have shipped as plausible Arabic.
- `rapidocr` is a **separate extra** from `ocr`. Folding it in would make torch a
  transitive requirement of the provider whose whole advantage is not needing it.
- The evaluation harness now runs any provider and `evaluation.compare` renders
  the difference, flagging provider/device/corpus mismatches rather than
  averaging over them.
- **Blocking follow-up, outside this slice's scope:** the generator must render
  Arabic on fonts that do not encode Presentation Forms — `uharfbuzz`, already
  installed and already named in ADR-0006 as the reserved fallback "if reshaper
  output proves inadequate for a specific font". It has. Until then no Arabic
  quality claim from the held-out corpus means anything, and Cairo's 89/144 says
  the development corpus is partially affected too.
