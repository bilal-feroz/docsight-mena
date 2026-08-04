"""Tests for the oracle OCR provider and the shared provider contract."""

from __future__ import annotations

from pathlib import Path

import pytest

from docsight.ocr import OcrError, OcrProvider, OracleOcrProvider, build_provider
from docsight.ocr.contract import (
    ContractViolationError,
    assert_provider_contract,
    assert_reads_logical_order,
    has_arabic,
)
from docsight.pages import PageImage
from docsight.schemas.enums import Language
from docsight.schemas.ocr import OcrPage, OcrToken
from synthetic.fonts import DEV_FONTS, FontsMissingError, require_fonts
from synthetic.generate import generate_document, write_document

ALL_LANGUAGES = [Language.EN, Language.AR, Language.MIXED]


@pytest.fixture(scope="session", autouse=True)
def _require_fonts() -> None:
    try:
        require_fonts(DEV_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


def _page_for(language: Language, seed: int = 42) -> tuple[PageImage, list[OcrToken], str]:
    document = generate_document(seed, language=language)
    page = PageImage(image=document.image, page_number=1, source_id=document.spec.doc_id)
    return page, document.tokens, document.spec.doc_id


class TestProtocolConformance:
    def test_oracle_satisfies_the_protocol(self) -> None:
        assert isinstance(OracleOcrProvider(), OcrProvider)

    def test_warmup_is_a_noop(self) -> None:
        OracleOcrProvider().warmup()  # must not raise or download anything


class TestReadingGroundTruth:
    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_reads_from_in_memory_tokens(self, language: Language) -> None:
        page, tokens, doc_id = _page_for(language)
        provider = OracleOcrProvider.from_tokens(doc_id, tokens)

        result = provider.read_page(page)

        assert result.provider == "oracle"
        assert len(result.tokens) == len(tokens)
        assert not result.is_empty

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_reads_from_a_ground_truth_directory(self, language: Language, tmp_path: Path) -> None:
        document = generate_document(77, language=language)
        write_document(document, tmp_path)

        provider = OracleOcrProvider(tmp_path)
        page = PageImage(image=document.image, page_number=1, source_id=document.spec.doc_id)
        result = provider.read_page(page)

        assert len(result.tokens) == len(document.tokens)

    def test_results_are_cached_after_first_read(self, tmp_path: Path) -> None:
        document = generate_document(78, language=Language.EN)
        write_document(document, tmp_path)
        provider = OracleOcrProvider(tmp_path)
        page = PageImage(image=document.image, page_number=1, source_id=document.spec.doc_id)

        first = provider.read_page(page)
        (tmp_path / f"{document.spec.doc_id}.json").unlink()
        second = provider.read_page(page)

        assert len(first.tokens) == len(second.tokens)

    def test_confidence_is_perfect_because_this_is_truth(self) -> None:
        page, tokens, doc_id = _page_for(Language.EN)
        result = OracleOcrProvider.from_tokens(doc_id, tokens).read_page(page)
        assert all(token.confidence == 1.0 for token in result.tokens)
        assert result.mean_confidence == 1.0


class TestContract:
    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_oracle_satisfies_the_contract(self, language: Language) -> None:
        page, tokens, doc_id = _page_for(language)
        result = OracleOcrProvider.from_tokens(doc_id, tokens).read_page(page)
        assert_provider_contract(result, page)

    @pytest.mark.parametrize("language", [Language.AR, Language.MIXED])
    def test_arabic_comes_back_in_logical_order(self, language: Language) -> None:
        """The failure mode this guards against produces valid-looking Arabic
        in reversed order, which nothing downstream can detect."""
        page, tokens, doc_id = _page_for(language)
        result = OracleOcrProvider.from_tokens(doc_id, tokens).read_page(page)

        assert has_arabic(result)
        assert_reads_logical_order(result, ["فاتورة", "ضريبية"])

    def test_contract_rejects_a_reversed_arabic_provider(self) -> None:
        """Prove the check actually catches a visual-order provider."""
        page, tokens, doc_id = _page_for(Language.AR)
        result = OracleOcrProvider.from_tokens(doc_id, tokens).read_page(page)
        reversed_page = result.model_copy(
            update={
                "tokens": [
                    token.model_copy(update={"text": token.text[::-1]}) for token in result.tokens
                ]
            }
        )
        with pytest.raises(ContractViolationError, match="visual order"):
            assert_reads_logical_order(reversed_page, ["فاتورة", "ضريبية"])

    def test_contract_rejects_a_wrong_frame(self) -> None:
        page, tokens, doc_id = _page_for(Language.EN)
        result = OracleOcrProvider.from_tokens(doc_id, tokens).read_page(page)
        wrong = OcrPage(
            page_number=1,
            width=999,
            height=999,
            tokens=result.tokens,
            provider="broken",
        )
        with pytest.raises(ContractViolationError, match="reported size"):
            assert_provider_contract(wrong, page)


class TestErrors:
    def test_missing_source_id_is_a_clear_error(self) -> None:
        document = generate_document(42, language=Language.EN)
        page = PageImage(image=document.image, page_number=1, source_id=None)
        with pytest.raises(OcrError, match="no source_id"):
            OracleOcrProvider().read_page(page)

    def test_missing_ground_truth_file(self, tmp_path: Path) -> None:
        document = generate_document(42, language=Language.EN)
        page = PageImage(image=document.image, page_number=1, source_id="does-not-exist")
        with pytest.raises(OcrError, match="ground truth not found"):
            OracleOcrProvider(tmp_path).read_page(page)

    def test_no_ground_truth_loaded_at_all(self) -> None:
        document = generate_document(42, language=Language.EN)
        page = PageImage(image=document.image, page_number=1, source_id="x")
        with pytest.raises(OcrError, match="no ground truth loaded"):
            OracleOcrProvider().read_page(page)

    def test_frame_mismatch_fails_loudly(self) -> None:
        """A silent mismatch would put every box in the wrong frame while still
        producing numbers."""
        document = generate_document(42, language=Language.EN)
        shrunk = document.image.resize((620, 877))
        page = PageImage(image=shrunk, page_number=1, source_id=document.spec.doc_id)
        provider = OracleOcrProvider.from_tokens(document.spec.doc_id, document.tokens)
        with pytest.raises(OcrError, match="does not match page"):
            provider.read_page(page)


class TestFactory:
    def test_default_settings_build_the_oracle(self) -> None:
        """CI must never accidentally download a model."""
        assert build_provider().name == "oracle"

    def test_unknown_provider_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from docsight.config import Settings

        settings = Settings(ocr_provider="tesseract")
        with pytest.raises(OcrError, match="not implemented"):
            build_provider(settings)


class TestPageImage:
    def test_page_number_is_one_based(self) -> None:
        document = generate_document(42, language=Language.EN)
        with pytest.raises(ValueError, match="1-based"):
            PageImage(image=document.image, page_number=0)

    def test_to_grayscale_is_idempotent(self) -> None:
        document = generate_document(42, language=Language.EN)
        page = PageImage(image=document.image, page_number=1)
        once = page.to_grayscale()
        assert once.to_grayscale() is once
        assert once.image.mode == "L"

    def test_with_image_preserves_provenance(self) -> None:
        document = generate_document(42, language=Language.EN)
        page = PageImage(image=document.image, page_number=1, source_id="abc")
        updated = page.with_image(document.image.rotate(90, expand=True), rotation_applied=90)
        assert updated.source_id == "abc"
        assert updated.page_number == 1
        assert updated.rotation_applied == 90
