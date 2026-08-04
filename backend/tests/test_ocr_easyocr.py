"""Tests for the EasyOCR provider.

Real OCR is slow (~28 s per A4 page on CPU) and needs a ~100 MB model download,
so everything that actually recognises text is marked ``slow`` and deselected in
CI with ``-m 'not slow'``. CI covers the same pipeline through the oracle
provider.
"""

from __future__ import annotations

import pytest
from rapidfuzz import fuzz

from docsight.ocr.base import OcrError
from docsight.ocr.contract import (
    assert_provider_contract,
    assert_reads_logical_order,
    has_arabic,
)
from docsight.pages import PageImage
from docsight.schemas.enums import Language
from synthetic.fonts import DEV_FONTS, FontsMissingError, require_fonts
from synthetic.generate import generate_document

easyocr = pytest.importorskip("easyocr", reason="OCR extra not installed")
torch = pytest.importorskip("torch", reason="OCR extra not installed")

from docsight.ocr.easyocr_provider import EasyOcrProvider, resolve_device  # noqa: E402

CUDA_AVAILABLE = torch.cuda.is_available()


@pytest.fixture(scope="session", autouse=True)
def _require_fonts() -> None:
    try:
        require_fonts(DEV_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


@pytest.fixture(scope="session")
def cpu_provider() -> EasyOcrProvider:
    provider = EasyOcrProvider(languages=["ar", "en"], device="cpu")
    provider.warmup()
    return provider


def _page(language: Language, seed: int = 42) -> PageImage:
    document = generate_document(seed, language=language)
    return PageImage(image=document.image, page_number=1, source_id=document.spec.doc_id)


class TestDeviceResolution:
    """Device selection must degrade cleanly, not crash, on a CPU-only host."""

    def test_explicit_cpu(self) -> None:
        assert resolve_device("cpu") == ("cpu", False)

    def test_auto_matches_actual_availability(self) -> None:
        device, use_gpu = resolve_device("auto")
        assert device == ("cuda" if CUDA_AVAILABLE else "cpu")
        assert use_gpu is CUDA_AVAILABLE

    @pytest.mark.skipif(CUDA_AVAILABLE, reason="requires a machine without CUDA")
    def test_explicit_cuda_without_a_gpu_raises_clearly(self) -> None:
        with pytest.raises(OcrError, match="CUDA requested"):
            resolve_device("cuda")

    @pytest.mark.skipif(not CUDA_AVAILABLE, reason="requires CUDA")
    def test_explicit_cuda_with_a_gpu(self) -> None:
        assert resolve_device("cuda") == ("cuda", True)


class TestWarmup:
    def test_warmup_is_idempotent(self, cpu_provider: EasyOcrProvider) -> None:
        cpu_provider.warmup()
        cpu_provider.warmup()
        assert cpu_provider.device == "cpu"

    def test_unsupported_language_combination_is_a_clear_error(self) -> None:
        """EasyOCR rejects incompatible script pairs; the message must say so."""
        provider = EasyOcrProvider(languages=["ar", "ch_sim"], device="cpu")
        with pytest.raises(OcrError, match="failed to construct reader"):
            provider.warmup()


@pytest.mark.slow
class TestRecognition:
    @pytest.mark.parametrize("language", [Language.EN, Language.AR, Language.MIXED])
    def test_satisfies_the_provider_contract(
        self, cpu_provider: EasyOcrProvider, language: Language
    ) -> None:
        page = _page(language)
        result = cpu_provider.read_page(page)
        assert_provider_contract(result, page)
        assert not result.is_empty

    def test_english_invoice_number_is_recognised_approximately(
        self, cpu_provider: EasyOcrProvider
    ) -> None:
        """Fuzzy, not exact — and that is the honest assertion.

        Measured on this stack, 'INV-2026-107176' comes back as
        '|NV-2026-107176': a capital I read as a pipe. Other observed errors on
        the same clean page include Bill->Bil|, Qty->0ty, USD->U5D and
        VAT->٧٥T (Latin read as Arabic-Indic digits).

        Recovering the true value from this is the extraction layer's job, via
        fuzzy label matching and normalization. Asserting exact provider output
        would be asserting that OCR is perfect, which it demonstrably is not.
        """
        document = generate_document(42, language=Language.EN)
        page = PageImage(image=document.image, page_number=1, source_id=document.spec.doc_id)
        result = cpu_provider.read_page(page)

        expected = document.ground_truth.invoice_number.value
        assert expected is not None
        text = " ".join(token.text for token in result.tokens)
        assert fuzz.partial_ratio(expected, text) >= 85, (
            f"{expected!r} not recognisably present in OCR output"
        )

    @pytest.mark.parametrize("language", [Language.AR, Language.MIXED])
    def test_arabic_is_returned_in_logical_order(
        self, cpu_provider: EasyOcrProvider, language: Language
    ) -> None:
        """The property the whole Arabic path depends on.

        A visual-order provider returns valid Arabic codepoints in reversed
        order; normalization cannot repair it (ADR-0006), so it must be caught
        at the provider boundary.
        """
        result = cpu_provider.read_page(_page(language))
        assert has_arabic(result)
        assert_reads_logical_order(result, ["فاتورة", "ضريبية", "المجموع"])

    def test_confidences_are_within_range(self, cpu_provider: EasyOcrProvider) -> None:
        result = cpu_provider.read_page(_page(Language.EN))
        assert all(0.0 <= token.confidence <= 1.0 for token in result.tokens)

    def test_boxes_stay_inside_the_page(self, cpu_provider: EasyOcrProvider) -> None:
        """EasyOCR routinely returns polygon points slightly off-image."""
        page = _page(Language.MIXED)
        result = cpu_provider.read_page(page)
        for token in result.tokens:
            assert 0 <= token.bbox.x0 < token.bbox.x1 <= page.width
            assert 0 <= token.bbox.y0 < token.bbox.y1 <= page.height


@pytest.mark.gpu
@pytest.mark.slow
@pytest.mark.skipif(not CUDA_AVAILABLE, reason="requires a CUDA device")
class TestGpu:
    """Real GPU execution, not a mock.

    The CPU path stays fully supported; this only asserts that CUDA works when
    present and produces equivalent output.
    """

    def test_cuda_is_actually_used(self) -> None:
        provider = EasyOcrProvider(languages=["ar", "en"], device="cuda")
        provider.warmup()
        assert provider.device == "cuda"

        result = provider.read_page(_page(Language.EN))
        assert not result.is_empty
        assert_provider_contract(result, _page(Language.EN))

    def test_gpu_and_cpu_find_the_invoice_number(self, cpu_provider: EasyOcrProvider) -> None:
        """Device choice must not change what is extracted."""
        document = generate_document(42, language=Language.EN)
        page = PageImage(image=document.image, page_number=1, source_id=document.spec.doc_id)
        expected = document.ground_truth.invoice_number.value
        assert expected is not None

        gpu_provider = EasyOcrProvider(languages=["ar", "en"], device="cuda")
        gpu_provider.warmup()

        gpu_text = " ".join(t.text for t in gpu_provider.read_page(page).tokens)
        cpu_text = " ".join(t.text for t in cpu_provider.read_page(page).tokens)
        assert fuzz.partial_ratio(expected, gpu_text) >= 85
        assert fuzz.partial_ratio(expected, cpu_text) >= 85
