# Arabic + English OCR providers — research and rejection reasoning

**Written before any provider was implemented**, as the record of what was
checked and why the shortlist is what it is. Every claim below is either quoted
from the project's own documentation, from the upstream project's own
documentation, or measured on this machine with the command shown.

Host: Windows 11, Python 3.12.13, torch 2.13.0+cu126, `torch.cuda.is_available()`
True, NVIDIA RTX 3050 Laptop GPU.

## The finding that reframes this whole exercise

The premise for this work was "Arabic OCR quality is substantially worse than
English" — Arabic CER 57.9% and mixed 64.0% against English 6.4%, with EasyOCR
emitting a repeated `شاشاشا…` pattern in place of Arabic text.

**That is not an OCR failure. The evaluation corpus does not contain readable
Arabic.**

Discovered by running a completely independent engine over the same images.
RapidOCR's `arabic_PP-OCRv5_rec_mobile` — a different architecture, a different
training set, a different vendor — produces the *same* degenerate output:

```
=== eval-ar-000 ===
   0.84 'شش شششش شششششششش'
   0.63 'شششششش'
   1.00 '1,879.50'          <- numbers read perfectly
   1.00 '21'
```

Two unrelated recognisers agreeing that precisely is not two coincident model
failures. Rendering the page and looking at it confirms why: every Arabic glyph
on the page is a `.notdef` box. The engines are reading the page correctly.
The page is tofu.

The mechanism, measured (`fontTools`, `getBestCmap()` over `U+FE70–FEFF`):

| Font | Role | Base Arabic encoded | Presentation Forms encoded |
|---|---|---|---|
| Amiri | development | 6/6 | 140/144 |
| Noto Naskh Arabic | development | 6/6 | 141/144 |
| Cairo | development | 6/6 | **89/144** |
| **Scheherazade New** | **held-out evaluation font** | 6/6 | **1/144** |

ADR-0006 decides that the generator pre-shapes Arabic in Python and draws the
resulting **Arabic Presentation Forms-B** codepoints, because the Windows Pillow
wheel has no RAQM. That decision is sound and its reasoning still holds. What it
did not account for is that the Presentation Forms block is deprecated in
Unicode and modern OpenType Arabic fonts are not obliged to encode it — they
implement shaping through `GSUB` instead. Scheherazade New encodes the base
Arabic block completely and the Presentation Forms block essentially not at all,
so drawing shaped text in it yields `.notdef` for every letter.

Nothing catches this today. The unit tests render with the *development* fonts,
which do encode the block, and they score extraction through the `oracle`
provider, which replays ground-truth tokens and never looks at a pixel. The
defect is therefore invisible everywhere except the evaluation run — where it
presented convincingly as an Arabic OCR problem.

Cairo's 89/144 is the same defect in milder form, and is visible as a single
dropped glyph in `فاتورة` when rendered in Cairo. It affects the development
corpus.

**Consequences for this research:**

1. The Arabic and mixed numbers in `reports/evaluation/latest.md` do not measure
   Arabic OCR. They measure how a recogniser handles a page of identical boxes.
   They should not be quoted as Arabic accuracy by any provider, including the
   incumbent.
2. No provider swap can improve them. Selecting a provider on those numbers
   would be selecting on noise.
3. The corpus fix is a change to fonts or to the generator, both of which this
   task's scope explicitly excludes. It is stated here as the recommended next
   action rather than performed.

The provider comparison below is still worth doing, and is still done — but its
Arabic verdict comes from a separate diagnostic run on fonts that render, not
from the held-out corpus.

## What each candidate was checked against

Licence and commercial suitability · Arabic, English and mixed support ·
maintenance status · Windows · CPU and CUDA · bounding boxes · confidence ·
model size and VRAM · Python compatibility · installation complexity ·
reproducibility.

The `OcrProvider` contract (`docsight/ocr/base.py`) adds two hard requirements
that eliminate candidates on their own: output must be **logical-order standard
Unicode**, never visual order or Presentation Forms, and boxes must be in the
page's own coordinate frame. ADR-0006 explains why the first cannot be repaired
downstream — NFKC folds Presentation Forms but does not undo bidi reordering, so
visual-order text normalizes into valid Arabic in reversed order, which looks
plausible and is undetectable.

## Selected — RapidOCR

- **Licence** Apache-2.0, code and the ONNX models. Commercially clean, no
  revenue gate, no model-weight rider.
- **Arabic** `arabic_PP-OCRv5_rec_mobile` is a first-class entry in the shipped
  model list (`LangRec.ARABIC`), paired with `ch_PP-OCRv5_det_mobile` for
  detection — detection is script-agnostic, so the Chinese detector is the
  documented pairing. Verified working on this machine, not assumed.
- **Mixed** Latin characters are in the Arabic model's dictionary; verified
  reading Latin identifiers and digits correctly off the mixed pages.
- **Maintenance** 3.9.2, released 2026-07-21 — active, versus EasyOCR 1.7.2 from
  2024-09-24 with an unpinned `torch` dependency.
- **Windows** Badged and verified: installed and ran here.
- **CPU and CUDA** ONNX Runtime for CPU, `onnxruntime-gpu` for CUDA. Notably it
  does **not** drag in a second deep-learning framework — the reason ADR-0003
  rejected PaddleOCR itself. ONNX Runtime is ~13 MB against torch's ~1.2 GB.
- **Boxes and confidence** `RapidOCROutput` carries `boxes` as an `(N, 4, 2)`
  polygon array, `txts`, and per-line `scores`. Verified.
- **Model size** 7.65 MB for the Arabic recogniser, plus a small detector and
  angle classifier — roughly 20 MB total against EasyOCR's ~100 MB.
- **Python** `>=3.8, <4`; 3.12 is in range.
- **Installation** `pip install rapidocr onnxruntime`. Models download on first
  use from ModelScope with SHA256 verification.
- **Reproducibility** Model URLs are pinned to the package version and
  checksummed.

**The one real risk**, and it is the reason ADR-0003 rejected PaddleOCR: these
are PaddleOCR models, and PaddleOCR is documented to return Arabic in **visual**
order (PaddlePaddle/PaddleOCR issue #14948, still the reported behaviour). The
provider contract forbids that. It is containable — the adapter can un-bidi, and
`arabic-reshaper` and `python-bidi` are already core dependencies of this
project for the generator — but "containable" is a claim to be tested, not
assumed. `assert_reads_logical_order` in `docsight/ocr/contract.py` exists
precisely to decide this empirically, and it decides it for this provider on a
page that actually renders Arabic.

## Rejected — Surya

Strong on capability: 90+ languages, Arabic explicitly benchmarked by upstream
at 72.7%, returns polygons, bboxes and confidence, actively developed.

**Rejected on licence.** The code is Apache-2.0 but the model weights are under
a modified AI Pubs Open Rail-M licence — free for research, personal use, and
companies under $5M funding/revenue, with broader commercial use requiring a
paid licence from the vendor. That is a commercial gate on the artefact that
does the actual work. A provider whose default cannot be used commercially
without a negotiation is not a viable default for this project, and shipping it
as an option invites exactly the mistake it is trying to avoid.

Secondary, and enough on its own for a v0.1 slice: Surya 2 is a 650M-parameter
vision-language model whose documented deployment paths are vLLM in Docker with
the NVIDIA Container Toolkit, or llama.cpp. Neither is a `uv sync` on a Windows
laptop, and ADR-0001's one-command setup is a standing constraint.

## Rejected — PaddleOCR directly

Already rejected in ADR-0003 for two reasons that both still hold: it returns
Arabic in visual order (its own issue tracker, #14948, #14947), and
`paddlepaddle` is a second full deep-learning framework alongside torch.

RapidOCR gets the same models without the framework, which is precisely the
"most credible future addition" ADR-0003 anticipated. Nothing here supersedes
that ADR; this is it being acted on.

## Deferred — Tesseract 5

Genuinely credible on paper, and already named in ADR-0003 as the intended
comparison provider: Apache-2.0, actively maintained, `ara.traineddata` ships as
a drop-in, `pytesseract.image_to_data` returns per-word boxes and confidences,
Python 3.8–3.12, and it is the most reproducible engine of the three.

Deferred rather than rejected, for two reasons.

It is not installable from Python. It needs the Tesseract binary on the machine
— on Windows, the UB Mannheim installer or `winget install
UB-Mannheim.TesseractOCR`, a machine-wide install. That is a change to the
user's system rather than to this repository, so it is theirs to authorise, not
mine to perform unasked.

More decisively: it would not answer anything right now. The question a second
provider exists to answer is "how good is Arabic recognition", and on the
current corpus that question is unanswerable for *any* engine, because there is
no Arabic on the pages. Tesseract is CPU-only with no CUDA path and is known to
struggle with cursive scripts — its LSTM engine emits one x-coordinate per
character and reconstructs boxes from it, which is weakest exactly on joined
Arabic. Adding it now would cost a system-level install to produce a third
column of tofu-reading scores.

The right time to add it is after the corpus renders Arabic, when its numbers
would mean something.

## Sources

- [RapidOCR](https://github.com/RapidAI/RapidOCR) · [model list](https://rapidai.github.io/RapidOCRDocs/main/model_list/) · [PyPI](https://pypi.org/project/rapidocr/)
- [PaddleOCR PP-OCRv5 multilingual](https://www.paddleocr.ai/latest/en/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.html) · [RTL reading-order issue #14948](https://github.com/PaddlePaddle/PaddleOCR/issues/14948)
- [Surya](https://github.com/datalab-to/surya)
- [Tesseract](https://github.com/tesseract-ocr/tesseract) · [pytesseract](https://pypi.org/project/pytesseract/)
