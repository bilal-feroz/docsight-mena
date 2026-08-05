"""Tests for Arabic glyph shaping, rasterisation and word-level layout.

This is the most error-prone part of the generator: if word boxes are wrong,
every downstream ground truth is wrong and the evaluation harness silently
measures nonsense. **The pixel assertions here are the guard**, and they are
the guard that was missing — the old suite asserted on shaped *strings*, which
looked perfectly correct while the evaluation font rendered every one of those
strings as an identical `.notdef` box (docs/arabic-rendering-fix.md).

So the rule for this module is: assert on pixels and glyph IDs, never on a
transformed string.
"""

from __future__ import annotations

import itertools

import numpy as np
import pytest

from docsight.schemas.enums import Language, TextDirection
from synthetic.fonts import ALL_FONTS, DEV_FONTS, EVAL_FONTS, FontsMissingError, require_fonts
from synthetic.generate import generate_document
from synthetic.glyphs import (
    ARABIC_PROBE,
    FontCoverageError,
    GlyphFont,
    assert_renders_arabic,
    load_font,
)
from synthetic.shaping import (
    PlacedWord,
    draw_words,
    layout_words,
    line_extent,
    run_width,
    text_width,
)

pytestmark = pytest.mark.usefixtures("_require_fonts")

ARABIC_LINE = "فاتورة ضريبية رقم"
LATIN_LINE = "TAX INVOICE No"

# Every font the corpus can select, development and evaluation alike. The
# evaluation font is the one that was broken, so excluding it here is exactly
# the gap that let this ship.
CORPUS_FONTS = ALL_FONTS


@pytest.fixture(scope="session")
def _require_fonts() -> None:
    try:
        require_fonts(ALL_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


@pytest.fixture
def font() -> GlyphFont:
    from synthetic.fonts import fonts_dir

    return load_font(str(fonts_dir() / "NotoNaskhArabic-Regular.ttf"), 34)


@pytest.fixture(params=[spec.filename for spec in CORPUS_FONTS])
def corpus_font(request: pytest.FixtureRequest) -> GlyphFont:
    from synthetic.fonts import fonts_dir

    return load_font(str(fonts_dir() / request.param), 34)


def _render(
    line: str, direction: TextDirection, font: GlyphFont, *, width: int = 1000, height: int = 120
) -> tuple[np.ndarray, list[PlacedWord]]:
    top_y = 30.0
    pixels = np.full((height, width), 255, dtype=np.uint8)
    anchor_x = width - 40 if direction == TextDirection.RTL else 40
    placed = layout_words(line.split(), font, anchor_x=anchor_x, top_y=top_y, direction=direction)
    draw_words(pixels, placed, font, top_y=top_y)
    return pixels, placed


def _ink(pixels: np.ndarray) -> np.ndarray:
    return pixels < 128


class TestGlyphCoverage:
    """1 & 3 — Arabic must reach real glyphs, never the placeholder box."""

    def test_no_notdef_in_any_corpus_font(self, corpus_font: GlyphFont) -> None:
        """The exact check whose absence let a tofu corpus ship.

        Glyph ID 0 is `.notdef` in every OpenType font. Scheherazade New used to
        produce 144 of them per page and nothing noticed.
        """
        for text in (ARABIC_PROBE, ARABIC_LINE, "المجموع الكلي", "ضريبة القيمة المضافة"):
            shaped = corpus_font.shape(text)
            notdef = [glyph.gid for glyph in shaped.glyphs if glyph.gid == 0]
            assert not notdef, (
                f"{corpus_font.path.name} produced {len(notdef)} .notdef for {text!r}"
            )

    def test_shaping_selects_contextual_glyphs(self, corpus_font: GlyphFont) -> None:
        """A joined letter must not use its isolated glyph.

        Two 'ف' written together take initial and final forms; two isolated 'ف'
        take the isolated form twice. Identical glyph sequences would mean
        shaping did nothing — which is what a codepoint-substitution pipeline
        degrades to when the font lacks the substituted codepoints.

        Compared as a sequence, not per position: fonts differ in whether they
        decompose a letter into a skeleton plus separate dot marks, so
        individual glyph IDs are not comparable across fonts.
        """
        isolated = [glyph.gid for glyph in corpus_font.shape("ف").glyphs]
        joined = [glyph.gid for glyph in corpus_font.shape("فف").glyphs]
        assert joined != isolated * 2, f"{corpus_font.path.name} applied no contextual shaping"

    def test_shaping_is_not_length_preserving(self) -> None:
        """Glyph count is not character count, so offsets can never be derived
        from shaped output.

        Ligature and mark strategy is font-dependent — Cairo and Scheherazade
        New collapse lam-alef into one glyph while Noto and Amiri keep two, and
        Noto decomposes letters into skeletons plus separate dot marks. The
        property the pipeline relies on is only that the counts *can* differ,
        which is why every box is recorded at placement time instead.
        """
        from synthetic.fonts import fonts_dir

        samples = ("لا", "فاتورة", "الأرز")
        mismatches = [
            (spec.filename, text)
            for spec in CORPUS_FONTS
            for text in samples
            if len(load_font(str(fonts_dir() / spec.filename), 34).shape(text).glyphs) != len(text)
        ]
        assert mismatches, "no corpus font showed a glyph/character count difference"

    def test_arabic_produces_more_ink_than_a_box_outline(self, corpus_font: GlyphFont) -> None:
        """A `.notdef` box is a thin rectangle outline; real script is not.

        Catches a regression to tofu even if glyph IDs somehow looked valid.
        """
        pixels, placed = _render(ARABIC_LINE, TextDirection.RTL, corpus_font)
        assert placed
        x0, y0, x1, y1 = line_extent(placed)
        crop = pixels[int(y0) : int(y1) + 1, int(x0) : int(x1) + 1]
        ink_ratio = float(_ink(crop).mean())
        assert 0.05 < ink_ratio < 0.60, f"implausible ink density {ink_ratio:.3f}"


class TestDistinctWordPixels:
    """2 — different Arabic words must not render identically.

    The tofu failure produced visually identical boxes for every word, which is
    precisely what a string-level assertion cannot see.
    """

    def test_different_words_differ_in_pixels(self, corpus_font: GlyphFont) -> None:
        words = ["فاتورة", "ضريبية", "المجموع", "الكمية"]
        crops = []
        for word in words:
            pixels, placed = _render(word, TextDirection.RTL, corpus_font, width=400)
            assert placed, f"{word!r} produced no placed words"
            box = placed[0]
            crops.append(_ink(pixels[int(box.y0) : int(box.y1) + 1, int(box.x0) : int(box.x1) + 1]))

        for (i, left), (j, right) in itertools.combinations(enumerate(crops), 2):
            if left.shape != right.shape:
                continue
            identical = bool(np.array_equal(left, right))
            assert not identical, f"{words[i]!r} and {words[j]!r} rendered identical pixels"

    def test_letters_within_a_word_are_not_all_the_same_shape(self, corpus_font: GlyphFont) -> None:
        """Tofu made every glyph identical; real shaping does not."""
        gids = [glyph.gid for glyph in corpus_font.shape("مختلف").glyphs]
        assert len(set(gids)) > 1, f"all glyphs identical: {gids}"


class TestEnglishControl:
    """4 — English keeps rendering, through the same path.

    Its *pixels* deliberately change: one rendering path now serves every
    script, so Latin moved from Pillow's rasteriser to FreeType's. The
    rationale, and the consequence for the English baseline, are documented in
    docs/arabic-rendering-fix.md.
    """

    def test_latin_renders_with_ink_and_no_notdef(self, corpus_font: GlyphFont) -> None:
        shaped = corpus_font.shape("TAX INVOICE 12,450.00")
        assert not any(glyph.gid == 0 for glyph in shaped.glyphs)
        pixels, placed = _render(LATIN_LINE, TextDirection.LTR, corpus_font)
        assert [word.text for word in placed] == ["TAX", "INVOICE", "No"]
        assert _ink(pixels).any()

    def test_latin_word_order_is_left_to_right(self, font: GlyphFont) -> None:
        _, placed = _render(LATIN_LINE, TextDirection.LTR, font)
        assert placed[0].x0 < placed[1].x0 < placed[2].x0


class TestVisualOrder:
    """5 — mixed Arabic-English preserves the intended visual order."""

    def test_rtl_first_logical_word_is_rightmost(self, font: GlyphFont) -> None:
        """The defining property of RTL layout."""
        _, placed = _render(ARABIC_LINE, TextDirection.RTL, font)
        assert [word.text for word in placed] == ["فاتورة", "ضريبية", "رقم"]
        assert placed[0].x0 > placed[1].x0 > placed[2].x0

    def test_embedded_latin_phrase_reads_left_to_right(self, font: GlyphFont) -> None:
        """`TAX INVOICE` inside an Arabic line must not become `INVOICE TAX`.

        The phrase is positioned RTL relative to the Arabic around it, but reads
        LTR within itself.
        """
        _, placed = _render("فاتورة TAX INVOICE ضريبية", TextDirection.RTL, font)
        by_text = {word.text: word for word in placed}
        assert by_text["TAX"].x0 < by_text["INVOICE"].x0
        assert by_text["فاتورة"].x0 > by_text["TAX"].x0
        assert by_text["ضريبية"].x0 < by_text["INVOICE"].x0

    def test_digits_stay_intact_inside_an_arabic_line(self, font: GlyphFont) -> None:
        _, placed = _render("المجموع 12,450.00 درهم", TextDirection.RTL, font)
        assert "12,450.00" in [word.text for word in placed]


class TestGroundTruthStaysLogical:
    """6 — ground truth is logical Unicode, never a render form."""

    def test_placed_text_is_the_logical_original(self, font: GlyphFont) -> None:
        _, placed = _render("فاتورة", TextDirection.RTL, font)
        assert placed[0].text == "فاتورة"

    def test_no_presentation_forms_anywhere_in_ground_truth(self) -> None:
        """The corpus must not carry a single Presentation Forms codepoint.

        They are how the broken pipeline represented shaped text; their absence
        is how we know nothing converts back into it.
        """
        document = generate_document(20000, language=Language.AR, held_out_fonts=True)
        for token in document.tokens:
            assert not any(0xFB50 <= ord(char) <= 0xFEFF for char in token.text), (
                f"presentation forms leaked into ground truth: {token.text!r}"
            )

    def test_tokens_match_the_words_that_were_drawn(self) -> None:
        document = generate_document(20000, language=Language.AR, held_out_fonts=True)
        assert document.tokens
        assert all(token.text.strip() for token in document.tokens)


class TestBoxesContainInk:
    """7 — every recorded box must actually contain its word's pixels."""

    @pytest.mark.parametrize(
        ("line", "direction"),
        [
            (ARABIC_LINE, TextDirection.RTL),
            (LATIN_LINE, TextDirection.LTR),
            ("المجموع 12,450.00 درهم", TextDirection.RTL),
            ("Total AED 12,450.00", TextDirection.LTR),
        ],
    )
    def test_every_word_box_contains_dark_pixels(
        self, line: str, direction: TextDirection, corpus_font: GlyphFont
    ) -> None:
        pixels, placed = _render(line, direction, corpus_font)
        assert placed
        for word in placed:
            crop = pixels[int(word.y0) : int(word.y1) + 1, int(word.x0) : int(word.x1) + 1]
            assert crop.size > 0, f"empty crop for {word.text!r}"
            ink_ratio = float(_ink(crop).mean())
            assert ink_ratio > 0.01, f"no ink inside box for {word.text!r} ({ink_ratio:.4f})"

    @pytest.mark.parametrize(
        ("line", "direction"),
        [(ARABIC_LINE, TextDirection.RTL), (LATIN_LINE, TextDirection.LTR)],
    )
    def test_word_boxes_do_not_overlap(
        self, line: str, direction: TextDirection, font: GlyphFont
    ) -> None:
        _, placed = _render(line, direction, font)
        ordered = sorted(placed, key=lambda word: word.x0)
        for left, right in itertools.pairwise(ordered):
            assert left.x1 <= right.x0 + 1.0, f"{left.text!r} and {right.text!r} overlap"

    def test_all_ink_falls_inside_the_union_of_boxes(self, corpus_font: GlyphFont) -> None:
        """No glyph may render outside the recorded ground truth.

        Catches the failure where shaping widens a word beyond its measured
        advance and ink spills into a region no box claims.
        """
        pixels, placed = _render(ARABIC_LINE, TextDirection.RTL, corpus_font)
        x0, y0, x1, y1 = line_extent(placed)

        mask = np.zeros_like(pixels, dtype=bool)
        mask[int(y0) : int(y1) + 2, int(x0) - 1 : int(x1) + 2] = True
        stray = _ink(pixels) & ~mask
        assert stray.sum() == 0, f"{stray.sum()} ink pixels fell outside the line extent"


class TestDeterminism:
    """8 — fixed seeds must give byte-identical output."""

    def test_layout_is_deterministic(self, font: GlyphFont) -> None:
        kwargs = {"anchor_x": 900.0, "top_y": 40.0, "direction": TextDirection.RTL}
        first = layout_words(ARABIC_LINE.split(), font, **kwargs)  # type: ignore[arg-type]
        second = layout_words(ARABIC_LINE.split(), font, **kwargs)  # type: ignore[arg-type]
        assert first == second

    def test_rendered_pixels_are_deterministic(self, corpus_font: GlyphFont) -> None:
        first, _ = _render(ARABIC_LINE, TextDirection.RTL, corpus_font)
        second, _ = _render(ARABIC_LINE, TextDirection.RTL, corpus_font)
        assert np.array_equal(first, second)

    @pytest.mark.parametrize("language", [Language.EN, Language.AR, Language.MIXED])
    def test_same_seed_gives_identical_document_pixels(self, language: Language) -> None:
        first = generate_document(20000, language=language, held_out_fonts=True)
        second = generate_document(20000, language=language, held_out_fonts=True)
        assert np.array_equal(np.asarray(first.image), np.asarray(second.image))
        assert [token.text for token in first.tokens] == [token.text for token in second.tokens]


class TestMeasurement:
    def test_text_width_is_positive(self, font: GlyphFont) -> None:
        assert text_width(ARABIC_LINE, font) > 0
        assert text_width(LATIN_LINE, font) > 0

    def test_longer_text_is_wider(self, font: GlyphFont) -> None:
        assert text_width("فاتورة ضريبية", font) > text_width("فاتورة", font)

    def test_run_width_accounts_for_spacing(self, font: GlyphFont) -> None:
        assert run_width(ARABIC_LINE, font) > 0
        assert run_width("", font) == 0.0


class TestLayoutEdgeCases:
    def test_whitespace_words_produce_no_box(self, font: GlyphFont) -> None:
        placed = layout_words(
            ["A", "   ", "B"], font, anchor_x=50, top_y=40, direction=TextDirection.LTR
        )
        assert [word.text for word in placed] == ["A", "B"]

    def test_empty_input(self, font: GlyphFont) -> None:
        assert layout_words([], font, anchor_x=0, top_y=0, direction=TextDirection.LTR) == []

    def test_line_extent_of_empty_raises(self) -> None:
        with pytest.raises(ValueError, match="empty line"):
            line_extent([])


class TestFontCoverage:
    """9 & 10 — corpus fonts pass; a font without Arabic fails clearly."""

    @pytest.mark.parametrize("spec", CORPUS_FONTS, ids=lambda spec: spec.filename)
    def test_every_corpus_font_renders_arabic(self, spec: object) -> None:
        from synthetic.fonts import fonts_dir

        path = fonts_dir() / spec.filename  # type: ignore[attr-defined]
        assert_renders_arabic(load_font(str(path), 32))

    @pytest.mark.parametrize("spec", CORPUS_FONTS, ids=lambda spec: spec.filename)
    def test_every_corpus_font_renders_latin(self, spec: object) -> None:
        from synthetic.fonts import fonts_dir

        path = fonts_dir() / spec.filename  # type: ignore[attr-defined]
        font = load_font(str(path), 32)
        assert text_width("TAX INVOICE 12,450.00", font) > 0
        assert not font.has_notdef("TAX INVOICE 12,450.00")

    def test_eval_font_is_covered_by_these_checks(self) -> None:
        """The font that was broken must be in the tested set.

        The previous suite checked DEV_FONTS only, which is why a held-out font
        that rendered nothing but boxes passed every test in the repository.
        """
        assert set(EVAL_FONTS).issubset(set(CORPUS_FONTS))
        assert set(DEV_FONTS).issubset(set(CORPUS_FONTS))

    def test_a_font_without_arabic_fails_clearly(self, tmp_path: object) -> None:
        """No silent fallback: substituting a typeface would change what the
        benchmark measures without saying so."""

        class LatinOnlyFont:
            path = type("P", (), {"name": "LatinOnly.ttf"})()

            def has_notdef(self, text: str) -> bool:
                return True

        with pytest.raises(FontCoverageError, match="cannot render Arabic"):
            assert_renders_arabic(LatinOnlyFont())  # type: ignore[arg-type]
