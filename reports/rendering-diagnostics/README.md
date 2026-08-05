# Rendering diagnostics

Side-by-side proof that the Arabic rendering fix works, one strip per corpus
font. Regenerate with:

```bash
cd backend
python -m synthetic.diagnostics
```

## Why these exist

The defect they document was invisible to every string-level assertion in the
repository. `arabic_reshaper` produced a correct-looking Presentation Forms
string; the test suite checked that string and passed; and the font then
rendered all 144 of those codepoints as identical `.notdef` boxes. Two OCR
providers were benchmarked against those boxes and their Arabic scores were
reported as Arabic accuracy.

The only evidence that could have caught it is pixels, and pixels have to be
looked at. `tests/test_shaping.py` now asserts on them; these images are for a
human to check the assertions are asserting the right thing.

## What each strip shows

| Column | |
|---|---|
| **BEFORE** | The old pipeline, reproduced exactly — `arabic_reshaper` + `python-bidi` into Presentation Forms, drawn with Pillow. Not a mock: both libraries are still installed for OCR-output normalization, so this is the real former behaviour. |
| **AFTER** | The corrected pipeline — HarfBuzz shaping to positioned glyph IDs, rasterised by FreeType. |

Six rows: three Arabic samples, two mixed Arabic-English, and an English
control.

## What to look for

- `before-after-ScheherazadeNew-Regular.png` is the important one. It is the
  **evaluation** font, and its BEFORE column is a row of empty boxes for every
  Arabic sample while its AFTER column is connected Naskh.
- The **English control** row renders in both columns. English was never
  broken. Its pixels still changed, because one rendering path now serves every
  script — see `docs/arabic-rendering-fix.md`.
- The **mixed** rows show the property that matters most here: `TAX INVOICE`
  reads left-to-right as a unit while sitting to the right of the Arabic, and
  the digits in `TRN / الرقم الضريبي: 336916494971273` stay intact and in order.
- `before-after-Cairo-Regular.png` shows the same defect in milder form. Cairo
  encodes 89 of 144 Presentation Forms, so its BEFORE column drops individual
  letters rather than every letter — a corpus that looked fine and was not.

These are small PNGs (~35 KB each) and are committed deliberately. No generated
corpus is committed; see `docs/data-strategy.md`.
