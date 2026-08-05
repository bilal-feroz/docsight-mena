"""Tests for the RapidOCR provider.

Anything that actually recognises text needs a ~20 MB model download and takes
seconds per page, so it is marked ``slow`` and deselected in CI with
``-m 'not slow'``. CI covers the same pipeline through the oracle provider.

The load-bearing test here is ``test_arabic_comes_back_in_logical_order``.
ADR-0003 rejected PaddleOCR partly because it returns Arabic in visual order,
and these are PaddleOCR's models; ADR-0006 explains that normalization cannot
repair visual order, so a provider that violates it produces plausible reversed
Arabic that nothing downstream can detect. That question is settled by
measurement here rather than by inheriting either assumption.
"""

from __future__ import annotations

import pytest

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

pytest.importorskip("rapidocr", reason="rapidocr extra not installed")
onnxruntime = pytest.importorskip("onnxruntime", reason="rapidocr extra not installed")

from docsight.ocr.rapidocr_provider import (  # noqa: E402
    RapidOcrProvider,
    _iter_detections,
    resolve_device,
)

CUDA_AVAILABLE = "CUDAExecutionProvider" in onnxruntime.get_available_providers()


@pytest.fixture(scope="session", autouse=True)
def _require_fonts() -> None:
    try:
        require_fonts(DEV_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


@pytest.fixture(scope="session")
def cpu_provider() -> RapidOcrProvider:
    provider = RapidOcrProvider(languages=["ar", "en"], device="cpu")
    provider.warmup()
    return provider


def _page(language: Language, seed: int = 42) -> PageImage:
    """A page rendered with the DEVELOPMENT fonts.

    Not the evaluation font, deliberately. Scheherazade New encodes 1 of 144
    Arabic Presentation Forms codepoints, so a page rendered in it contains no
    readable Arabic at all (docs/ocr-provider-research.md) — asserting anything
    about Arabic recognition against it would assert a property of that font
    rather than of this provider.
    """
    document = generate_document(seed, language=language)
    return PageImage(image=document.image, page_number=1, source_id=document.spec.doc_id)


class TestDeviceResolution:
    """Device selection must degrade cleanly, not crash, on a CPU-only host."""

    def test_explicit_cpu(self) -> None:
        assert resolve_device("cpu") == "cpu"

    def test_auto_matches_actual_availability(self) -> None:
        assert resolve_device("auto") == ("cuda" if CUDA_AVAILABLE else "cpu")

    @pytest.mark.skipif(CUDA_AVAILABLE, reason="requires a machine without a CUDA ORT wheel")
    def test_explicit_cuda_without_a_gpu_wheel_raises_clearly(self) -> None:
        """Silently running 40x slower on CPU is worse than failing."""
        with pytest.raises(OcrError, match="CUDA requested"):
            resolve_device("cuda")

    @pytest.mark.skipif(not CUDA_AVAILABLE, reason="requires a CUDA ORT wheel")
    def test_explicit_cuda_with_a_gpu(self) -> None:
        assert resolve_device("cuda") == "cuda"


class TestDetectionFlattening:
    """Pure conversion logic, exercised without downloading anything."""

    def test_latin_lines_are_split_into_words(self) -> None:
        class Result:
            txts = ("TAX INVOICE",)
            scores = (0.99,)
            boxes = ([[0, 0], [20, 0], [20, 5], [0, 5]],)
            word_results = (
                (
                    ("TAX", 0.99, [[0, 0], [10, 0], [10, 5], [0, 5]]),
                    ("INVOICE", 0.98, [[11, 0], [20, 0], [20, 5], [11, 5]]),
                ),
            )

        detections = _iter_detections(Result())
        assert [text for text, _, _ in detections] == ["TAX", "INVOICE"]

    def test_arabic_lines_are_kept_whole(self) -> None:
        """Word slicing is left-to-right, which reverses an RTL line's text.

        Line-level recognition is logical order; the word split is not. A line
        carrying Arabic must therefore survive intact.
        """

        class Result:
            txts = ("فاتورة ضريبية",)
            scores = (0.95,)
            boxes = ([[0, 0], [20, 0], [20, 5], [0, 5]],)
            word_results = (
                (
                    ("ةروتاف", 0.95, [[0, 0], [10, 0], [10, 5], [0, 5]]),
                    ("ةيبيرض", 0.95, [[11, 0], [20, 0], [20, 5], [11, 5]]),
                ),
            )

        detections = _iter_detections(Result())
        assert [text for text, _, _ in detections] == ["فاتورة ضريبية"]

    def test_misaligned_word_groups_fall_back_to_lines(self) -> None:
        """An unexpected shape must produce coarser evidence, never a guess at
        the correspondence."""

        class Result:
            txts = ("TAX INVOICE", "Falcon Bay")
            scores = (0.99, 0.98)
            boxes = (
                [[0, 0], [20, 0], [20, 5], [0, 5]],
                [[0, 6], [20, 6], [20, 11], [0, 11]],
            )
            word_results = ((("TAX", 0.99, [[0, 0], [10, 0], [10, 5], [0, 5]]),),)

        detections = _iter_detections(Result())
        assert [text for text, _, _ in detections] == ["TAX INVOICE", "Falcon Bay"]

    def test_falls_back_to_line_boxes(self) -> None:
        """A model without word-box support must degrade to coarser evidence,
        not to nothing."""

        class Result:
            word_results = None
            txts = ("Invoice No.",)
            scores = (0.9,)
            boxes = ([[0, 0], [10, 0], [10, 5], [0, 5]],)

        detections = _iter_detections(Result())
        assert [text for text, _, _ in detections] == ["Invoice No."]

    def test_empty_result_yields_no_detections(self) -> None:
        class Result:
            word_results = None
            txts = None
            scores = None
            boxes = None

        assert _iter_detections(Result()) == []


class TestWarmup:
    @pytest.mark.slow
    def test_warmup_is_idempotent(self, cpu_provider: RapidOcrProvider) -> None:
        cpu_provider.warmup()
        cpu_provider.warmup()
        assert cpu_provider.device == "cpu"

    @pytest.mark.slow
    def test_reports_its_version(self, cpu_provider: RapidOcrProvider) -> None:
        """The report records which provider version produced a number."""
        assert cpu_provider.version != "unknown"


@pytest.mark.slow
class TestContract:
    """Every provider owes the pipeline the same structural guarantees."""

    @pytest.mark.parametrize("language", [Language.EN, Language.AR, Language.MIXED])
    def test_satisfies_the_provider_contract(
        self, cpu_provider: RapidOcrProvider, language: Language
    ) -> None:
        page = _page(language)
        assert_provider_contract(cpu_provider.read_page(page), page)

    def test_reads_english(self, cpu_provider: RapidOcrProvider) -> None:
        result = cpu_provider.read_page(_page(Language.EN))
        text = " ".join(token.text for token in result.tokens)
        assert "INVOICE" in text.upper()

    def test_arabic_comes_back_in_logical_order(self, cpu_provider: RapidOcrProvider) -> None:
        """The question ADR-0003 left open for PaddleOCR-derived models.

        Fuzzy by necessity: recognition errors are the extraction layer's
        problem, ordering is the provider's, and an equality check would
        conflate them.
        """
        result = cpu_provider.read_page(_page(Language.AR))
        assert has_arabic(result)
        assert_reads_logical_order(result, ["فاتورة", "الرقم", "المبلغ"])

    def test_returns_no_presentation_forms(self, cpu_provider: RapidOcrProvider) -> None:
        """Presentation Forms in the output mean shaped, visual-order glyphs,
        which normalization cannot undo (ADR-0006)."""
        result = cpu_provider.read_page(_page(Language.AR))
        assert not any(
            0xFB50 <= ord(char) <= 0xFEFF for token in result.tokens for char in token.text
        )

    def test_boxes_are_word_level_not_whole_lines(self, cpu_provider: RapidOcrProvider) -> None:
        """Word boxes are the reason to prefer this provider's evidence.

        EasyOCR returns `Invoice No.INV-2026-612317` as one detection, fusing a
        label to its own value.
        """
        page = _page(Language.EN)
        result = cpu_provider.read_page(page)
        assert result.tokens
        widest = max(token.bbox.width for token in result.tokens)
        assert widest < page.width * 0.5


class TestFailureHandling:
    def test_missing_dependency_message_is_actionable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A provider that cannot load must say how to fix it."""
        import builtins

        real_import = builtins.__import__

        def fail(name: str, *args: object, **kwargs: object) -> object:
            if name == "rapidocr":
                raise ImportError("no module named rapidocr")
            return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(builtins, "__import__", fail)
        with pytest.raises(OcrError, match="uv sync --extra rapidocr"):
            RapidOcrProvider().warmup()
