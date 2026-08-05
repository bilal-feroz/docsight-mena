# Arabic rendering: from Presentation Forms to HarfBuzz glyph positioning

**Design, written before implementation.** Records the intended
logical-text → glyph-rendering flow and the decisions taken, so the code can be
read against an argument rather than reverse-engineered.

## Root cause

The generator draws pre-shaped **Arabic Presentation Forms** (`U+FB50–FEFF`).
ADR-0006 chose this because the Windows Pillow wheel ships without RAQM, so
`ImageDraw.text` cannot shape complex scripts. `arabic_reshaper` maps logical
Arabic onto Presentation Forms codepoints and `python-bidi` reorders them; the
result is an ordinary Unicode string Pillow can draw.

The Presentation Forms block is **deprecated**. Unicode includes it only for
round-trip compatibility with legacy encodings, and modern OpenType Arabic fonts
implement contextual shaping through the `GSUB` table instead of encoding those
codepoints in `cmap`. A font is under no obligation to carry them, and the
project's own evaluation font does not:

| Font | Role | Base Arabic `U+0600–06FF` | Presentation Forms `U+FE70–FEFF` |
|---|---|---|---|
| Amiri | development | 6/6 | 140/144 |
| Noto Naskh Arabic | development | 6/6 | 141/144 |
| Cairo | development | 6/6 | **89/144** |
| **Scheherazade New** | **evaluation** | 6/6 | **1/144** |

So every Arabic glyph on every evaluation page renders as `.notdef` — a tofu
box. Both OCR providers read those boxes correctly and score terribly for it.
Cairo's 89/144 means the development corpus is silently affected too.

Nothing caught it. The unit tests render with development fonts, which happen to
encode the block, and score extraction through the `oracle` provider, which
replays ground-truth tokens and never looks at a pixel.

## The corrected flow

Presentation Forms are removed from the pipeline entirely. Nothing converts
back into them at any stage.

```
  logical Unicode word            "فاتورة"      ← ground truth, never transformed
        │
        ▼
  HarfBuzz shaping                hb.shape(font, buffer)
        │                         uses the font's real GSUB/GPOS/cmap
        ▼
  positioned glyph IDs            [(1172, +14.22), (548, +11.31), …]
        │                         glyph *indices* into this font, not codepoints
        ▼
  FreeType rasterisation          face.load_glyph(gid, FT_LOAD_RENDER)
        │                         → 8-bit antialiased bitmap per glyph
        ▼
  blit at shaped positions        into the Pillow image
```

HarfBuzz answers "which glyphs, where"; FreeType answers "what do those glyphs
look like". Neither step produces a Unicode string, which is the point: there is
no intermediate text form left to be wrong, and no font-coverage assumption
beyond the glyphs the font itself selected.

### Why not keep it in the string domain

Replacing `arabic_reshaper` with another string transformation would reproduce
the same class of defect: it would still depend on a *codepoint* being encoded
in `cmap` and still assume one shaped codepoint per output glyph. HarfBuzz emits
glyph IDs precisely because that assumption is false — ligatures collapse
several codepoints into one glyph, and marks attach with zero advance.

### Direction and bidi

Two levels, kept separate, as they already are:

* **Within a word** — `hb.Buffer.guess_segment_properties()` sets the script and
  direction from the text, and HarfBuzz emits glyphs in **visual order** for an
  RTL run. The renderer then walks the returned glyphs advancing in `+x` for
  both directions, which is HarfBuzz's documented contract. `python-bidi` is no
  longer involved in shaping.
* **Between words** — `segment_runs` and `layout_words` are unchanged. They
  already split a line into maximal same-direction runs and position each run,
  which is what keeps `TAX INVOICE` reading left-to-right inside an Arabic line.
  That logic is layout, not shaping, and it is already tested.

### Ground truth is untouched

`PlacedWord.text` remains the **logical** original and is what
`Canvas.tokens()` records. No offset, box or length is ever derived from shaped
output back onto the logical string. Boxes are computed at the moment a word is
placed, from that word's own measured advance and ink extents — the property
ADR-0006 established and the reason per-word shaping was chosen. That does not
change; only what "shaped" means changes.

`PlacedWord.shaped: str` is **removed**. There is no longer a shaped *string* to
store; a `ShapedRun` of glyph IDs replaces it. Anything asserting on
`.shaped` is asserting on the old mechanism.

## Units and vertical placement

HarfBuzz is scaled to `(size * 64, size * 64)` and FreeType to
`set_pixel_sizes(0, size)`, so both report 26.6 fixed-point pixels and their
advances agree without conversion.

`top_y` keeps its current meaning — the **ascender line**, matching Pillow's
default `"la"` anchor — so every existing call site's y coordinate stays
correct. The baseline is `top_y + ascender`, and a glyph's bitmap is blitted at
`(pen_x + bitmap_left, baseline_y - bitmap_top)`.

Pen positions are rounded to integer pixels at blit time. Subpixel positioning
would be marginally prettier and would make output depend on accumulated
floating-point error; determinism is worth more here than a fraction of a pixel.

## One rendering path for every script

Latin text goes through HarfBuzz and FreeType too, rather than keeping Pillow
for Latin and adding a second path for Arabic.

The obvious argument for a dual path is that English pixels would stay
byte-identical and the existing English baseline would remain comparable. It is
rejected for two reasons.

A dual path would put Latin and Arabic words on **different vertical metrics**
within the same line — Pillow's rounded ascender against FreeType's — so mixed
Arabic-English lines, the hardest and most important case this project handles,
would be visibly misaligned. That is a worse defect than the one being fixed.

And a renderer with two silently divergent modes is exactly the shape of the bug
being fixed here: a path that is only exercised for one script, and therefore
only wrong for that script, invisibly. One path is testable as one thing.

**Consequence, stated rather than discovered later:** English pixels change, so
the English baseline is re-measured rather than carried forward. Whether they
changed is *verified* by hashing the rendered pages, not assumed. The size of
the English metric change is itself useful evidence — a faithful renderer should
move English very little.

## Font validation

A font that cannot render Arabic must fail loudly at generation time, not
silently produce tofu that only an OCR benchmark reveals months later.

`assert_renders_arabic(font)` shapes a probe string and raises
`FontCoverageError` if HarfBuzz returns any `.notdef` (glyph ID 0). It is
checked for every corpus font when the corpus is built, so the specific failure
that caused this work cannot recur unnoticed. There is deliberately **no
fallback font**: silently substituting a different typeface would change what
the benchmark measures without saying so.

## Determinism

HarfBuzz shaping and FreeType rasterisation are both deterministic for a fixed
font file, size and load flags. Shaping results are cached per `(font, text)`
within a font instance, which affects speed only. The generator's seeded content
selection is untouched, so a given seed still produces the same document — with
different, correct pixels.

## Dependencies

Added as core dependencies, because `synthetic` is a packaged module the
evaluation harness imports:

| Package | Version | Licence | Role |
|---|---|---|---|
| `uharfbuzz` | 0.56.0 (HarfBuzz 14.3.0) | Apache-2.0 / MIT | shaping |
| `freetype-py` | 2.5.1 (FreeType 2.13.2) | BSD-3-Clause | rasterisation |

Both ship self-contained Windows wheels with the native library bundled, so
`uv sync` remains one command and ADR-0001's setup constraint holds. Pillow is
still used for the image surface, rules, table shading and I/O — only glyph
drawing moves.

`arabic_reshaper` and `python-bidi` remain installed: they are used by
`docsight.text` for OCR-output normalization, which is a separate concern from
rendering. They are no longer imported by the generator.

## What this does not fix

The corrected corpus is still synthetic. It measures the system against its own
renderer, and no real-world Arabic invoice performance has been measured or can
be inferred from it (`docs/data-strategy.md`). Correct pixels make the Arabic
numbers *meaningful*; they do not make them *general*.
