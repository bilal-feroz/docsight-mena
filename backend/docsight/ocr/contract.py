"""A reusable conformance check for OCR providers.

Every provider — oracle, EasyOCR, anything added later — runs these assertions
in its own test suite. Two of them cannot be checked anywhere else in the
system: whether text came back in logical order, and whether boxes are in the
page's own frame. Both produce plausible-looking wrong output when violated, so
they must be caught at the provider boundary or not at all.
"""

from __future__ import annotations

from collections.abc import Sequence

from rapidfuzz import fuzz

from docsight.pages import PageImage
from docsight.schemas.enums import Script
from docsight.schemas.ocr import OcrPage


class ContractViolationError(AssertionError):
    """A provider broke the OcrProvider contract."""


def _violate(provider: str, message: str) -> None:
    raise ContractViolationError(f"[{provider}] {message}")


def assert_provider_contract(page_result: OcrPage, page: PageImage) -> None:
    """Assert the structural guarantees every provider owes the pipeline."""
    provider = page_result.provider or "unknown"

    if page_result.page_number != page.page_number:
        _violate(provider, f"page_number {page_result.page_number} != {page.page_number}")
    if (page_result.width, page_result.height) != page.size:
        _violate(
            provider,
            f"reported size {page_result.width}x{page_result.height} != {page.size}",
        )

    for token in page_result.tokens:
        box = token.bbox

        if (box.page_width, box.page_height) != page.size:
            _violate(
                provider,
                f"token {token.text!r} carries frame {box.page_width}x{box.page_height}, "
                f"expected {page.size}",
            )
        if box.x1 > page.width or box.y1 > page.height or box.x0 < 0 or box.y0 < 0:
            _violate(provider, f"token {token.text!r} box {box} falls outside the page")
        if not 0.0 <= token.confidence <= 1.0:
            _violate(provider, f"token {token.text!r} confidence {token.confidence} out of range")
        if token.page_number != page.page_number:
            _violate(provider, f"token {token.text!r} has page_number {token.page_number}")

        # Presentation Forms in the output mean the provider returned shaped,
        # visual-order glyphs. Normalization cannot undo that (ADR-0006), so it
        # has to fail here.
        if any(0xFB50 <= ord(char) <= 0xFEFF for char in token.text):
            _violate(
                provider,
                f"token {token.text!r} contains Arabic Presentation Forms; providers must "
                "return logical-order standard Unicode",
            )


def assert_reads_logical_order(
    page_result: OcrPage, expected_words: Sequence[str], *, min_similarity: float = 55.0
) -> None:
    """Assert Arabic came back in logical, not reversed, order.

    Deliberately **fuzzy**. Exact matching cannot be used here because real OCR
    misrecognises Arabic characters heavily — measured on this stack, ``فاتورة``
    comes back as ``فاتواا`` and ``المبلغ`` as ``المباغ``. Those are recognition
    errors, which are the extraction layer's problem; ordering is the provider's.
    Asserting exact text would conflate the two and fail for the wrong reason.

    The test instead compares similarity of each expected word against the
    output with similarity of its **reversed** form. A visual-order provider
    scores markedly higher reversed, and that comparison survives character-level
    noise that would defeat any equality check.
    """
    provider = page_result.provider or "unknown"
    haystack = " ".join(token.text for token in page_result.tokens)
    if not haystack:
        _violate(provider, "no text returned")

    forward = max(fuzz.partial_ratio(word, haystack) for word in expected_words)
    backward = max(fuzz.partial_ratio(word[::-1], haystack) for word in expected_words)

    if backward > forward:
        _violate(
            provider,
            f"reversed text scores higher than logical ({backward:.0f} vs {forward:.0f}) - "
            "provider appears to return visual order",
        )
    if forward < min_similarity:
        _violate(
            provider,
            f"expected words {list(expected_words)} not found even fuzzily "
            f"(best similarity {forward:.0f} < {min_similarity})",
        )


def has_arabic(page_result: OcrPage) -> bool:
    return any(token.script == Script.ARAB for token in page_result.tokens)
