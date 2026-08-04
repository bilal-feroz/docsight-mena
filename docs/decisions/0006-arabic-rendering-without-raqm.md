# ADR-0006 — Arabic rendering via explicit reshaping, and logical-order ground truth

**Status:** proposed · **Date:** 2026-08-04

## Context

Rendering Arabic requires two things Latin text does not: **contextual shaping**
(letters change form by position) and **bidirectional reordering**. Pillow
delegates both to RAQM (HarfBuzz + FriBiDi).

Measured on this host:

```
--- FREETYPE2 support ok, loaded 2.14.3
*** RAQM (Bidirectional Text) support not installed
```

`features.check("raqm") is False`; harfbuzz and fribidi both `None`. The official
Pillow 12.2.0 Windows wheel has no RAQM. `ImageDraw.text(..., direction="rtl")`
cannot shape Arabic here — output is disconnected, wrongly-ordered glyphs.

## Decision

1. Pre-shape in Python before drawing:
   `get_display(arabic_reshaper.reshape(logical_text))`. Verified working:
   `'فاتورة ضريبية'` → `'ﻑﺎﺗﻮﺭﺓ ﺿﺮﻳﺒﻴﺔ'` (Presentation Forms-B).
2. **Ground truth is always the logical string.** The shaped/visual string
   exists only to produce pixels and is never persisted as truth.
3. Normalization folds Arabic Presentation Forms back to standard Unicode
   (NFKC + explicit mapping) on *both* the OCR output path and the evaluation
   path, using one shared function.

## Why the logical/visual split is non-negotiable

Shaping is **not length-preserving**: lam-alef collapses two codepoints into one
ligature. Any code deriving character offsets from the shaped string is wrong for
a large fraction of real Arabic. Word boxes are therefore derived by measuring
cumulative advance widths on the shaped run while indexing words in the logical
string — the one genuinely subtle part of the generator, and it gets a dedicated
test asserting each word box contains dark pixels and does not overlap its
neighbours.

## Related constraint: cp1252 console

Printing Arabic to Windows stdout raises `UnicodeEncodeError: 'charmap' codec
can't encode characters`. All entry points set `PYTHONUTF8=1`; all file I/O
passes `encoding="utf-8"` explicitly. Compose files and CI set it too.

## Alternatives rejected

- **Build Pillow with RAQM** — requires compiling HarfBuzz/FriBiDi on Windows.
  Destroys `uv sync` as a one-command setup.
- **Headless browser / HTML rendering** — correct shaping for free, but adds a
  browser dependency and makes exact per-word ground-truth boxes harder, not
  easier.
- **uharfbuzz directly** — the most correct option and it is installed, but it
  means positioning glyphs manually. Reserved as a fallback if reshaper output
  proves inadequate for a specific font.

## Consequences

- Generator works identically on Windows, Linux and in Docker, since it never
  relies on the platform's text stack.
- Good news from probing: **EasyOCR returns Arabic in logical order**, so no
  un-bidi step is needed on the OCR output path. Providers that do not must
  convert inside their adapter.
