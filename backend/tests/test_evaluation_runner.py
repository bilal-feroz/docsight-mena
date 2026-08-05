"""Tests for the evaluation runner.

The runner is exercised here with the ``oracle`` provider standing in for
"the real provider" (both slots become oracle-vs-oracle). This validates every
piece of wiring — pipeline invocation, temp storage, field comparison,
transcript assembly, failure capture — in well under a second, with zero model
download. It does **not** validate EasyOCR's actual accuracy; that only comes
from ``python -m evaluation.run``, which is deliberately kept out of the normal
pytest run (marked ``slow`` further down, and never invoked as part of the
36-document benchmark automatically).
"""

from __future__ import annotations

import pytest

from docsight.ocr import OracleOcrProvider
from docsight.pages import PageImage
from docsight.schemas.ocr import OcrPage, OcrToken
from evaluation.corpus import CorpusDocument, build_corpus
from evaluation.runner import run_evaluation
from synthetic.fonts import DEV_FONTS, EVAL_FONTS, FontsMissingError, require_fonts


@pytest.fixture(scope="session", autouse=True)
def _require_fonts() -> None:
    try:
        require_fonts(DEV_FONTS)
        require_fonts(EVAL_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


def _oracle_standin(documents: list[CorpusDocument]) -> OracleOcrProvider:
    """One oracle provider, preloaded with every document's ground truth.

    Standing in for "the real provider" in these plumbing tests needs a single
    shared instance (mirroring how a real EasyOcrProvider instance is reused
    across the whole corpus) that can still resolve any document's tokens - a
    bare ``OracleOcrProvider()`` only knows about one document at a time.
    """
    return OracleOcrProvider(tokens_by_id={doc.doc_id: doc.document.tokens for doc in documents})


class TestRunnerWiring:
    def test_oracle_vs_oracle_has_zero_ocr_error(self) -> None:
        """With the same provider standing in for both 'oracle' and 'real', the
        OCR transcript comparison must be a perfect match - both sides replay
        the identical ground-truth tokens through the identical reading-order
        assembly, so there is no OCR error to measure."""
        documents, _ = build_corpus(docs_per_language=1)
        run = run_evaluation(documents, provider=_oracle_standin(documents), review_threshold=0.75)

        assert run.failures == []
        assert len(run.results) == 3  # one EN, one AR, one MIXED

        for result in run.results:
            assert result.cer is not None
            assert result.cer.error_rate == pytest.approx(0.0)

    def test_oracle_vs_oracle_extraction_is_near_perfect_but_not_asserted_perfect(
        self,
    ) -> None:
        """Perfect OCR input does not guarantee perfect extraction - the rule
        engine has its own, separate error surface (label matching, value-region
        boundaries, parsing), and this corpus caught a real instance of it: a
        mixed-language VAT line renders as
        'VAT / ضريبة القيمة المضافة (5%) AED 8,217.18', the bilingual label
        absorber consumes 'VAT / ضريبة القيمة المضافة' but not the trailing
        '(5%)', and the leftover rate annotation leaks into the parsed value.

        This is a genuine, pre-existing extraction defect - not an artifact of
        this test - and it is exactly the class of thing the oracle-baseline
        metric in the real report exists to surface. Asserting 100% here would
        be asserting something false about the system; instead this asserts the
        much weaker, still-meaningful bound that extraction is *mostly* correct
        under ideal OCR, and documents the known exception rather than hiding
        it behind a loosened, uninformative threshold.
        """
        documents, _ = build_corpus(docs_per_language=1)
        run = run_evaluation(documents, provider=_oracle_standin(documents), review_threshold=0.75)

        all_outcomes = [outcome for result in run.results for outcome in result.field_outcomes]
        mismatches = [outcome for outcome in all_outcomes if not outcome.normalized_match]

        assert len(mismatches) <= 1, (
            f"expected at most the known vat_amount/mixed defect, got: {mismatches}"
        )
        if mismatches:
            assert mismatches[0].field_name == "vat_amount"
            assert mismatches[0].language == "mixed"

    def test_records_provider_name_and_device(self) -> None:
        documents, _ = build_corpus(docs_per_language=1)
        run = run_evaluation(
            documents[:1], provider=_oracle_standin(documents), review_threshold=0.75
        )
        assert run.provider_name == "oracle"
        assert isinstance(run.cuda_available, bool)

    def test_n_attempted_counts_both_successes_and_failures(self) -> None:
        documents, _ = build_corpus(docs_per_language=1)
        run = run_evaluation(documents, provider=_oracle_standin(documents), review_threshold=0.75)
        assert run.n_attempted == len(documents)

    def test_timings_are_recorded_per_stage(self) -> None:
        documents, _ = build_corpus(docs_per_language=1)
        run = run_evaluation(
            documents[:1], provider=_oracle_standin(documents), review_threshold=0.75
        )
        timings = run.results[0].timings_ms
        assert {"render", "orient", "ocr", "extract", "total"} <= set(timings)
        assert timings["total"] >= 0

    def test_oracle_baseline_is_recorded_alongside_the_real_result(self) -> None:
        """Even when the 'real' provider is not actually oracle, the run must
        always carry an oracle-baseline comparison for the oracle-vs-real
        table - this is what proves that comparison isn't reconstructed after
        the fact from the same numbers."""
        documents, _ = build_corpus(docs_per_language=1)
        run = run_evaluation(
            documents[:1], provider=_oracle_standin(documents), review_threshold=0.75
        )
        result = run.results[0]
        assert len(result.oracle_field_outcomes) == len(result.field_outcomes)
        assert result.oracle_timings_ms

    def test_line_items_are_compared(self) -> None:
        documents, _ = build_corpus(docs_per_language=1)
        run = run_evaluation(documents, provider=_oracle_standin(documents), review_threshold=0.75)
        for result in run.results:
            assert result.line_items.truth_row_count > 0
            assert result.line_items.row_count_match is True

    def test_arithmetic_consistency_is_recorded(self) -> None:
        """Recorded, not assumed true: a real vat_amount parsing defect on
        mixed-language documents (see the extraction test above) can make this
        legitimately False even under perfect OCR, and the metric must reflect
        that rather than assert an invariant the system does not actually
        guarantee."""
        documents, _ = build_corpus(docs_per_language=1)
        run = run_evaluation(documents, provider=_oracle_standin(documents), review_threshold=0.75)
        for result in run.results:
            assert result.arithmetic_consistent is not None


class TestFailureIsolation:
    def test_a_broken_provider_produces_a_failure_not_a_crash(self) -> None:
        """A document that cannot be processed must be recorded, not silently
        dropped and not allowed to abort the whole run."""

        class _AlwaysFails:
            name = "broken"

            def warmup(self) -> None:
                pass

            def read_page(self, page: PageImage) -> OcrPage:
                raise RuntimeError("simulated OCR failure")

        documents, _ = build_corpus(docs_per_language=1)
        run = run_evaluation(documents, provider=_AlwaysFails(), review_threshold=0.75)

        assert run.results == []
        assert len(run.failures) == 3
        for failure in run.failures:
            assert failure.stage == "real_pipeline"
            assert failure.error_type == "RuntimeError"

    def test_one_bad_document_does_not_block_the_rest(self) -> None:
        """A provider that fails only on a specific document must still let
        every other document be scored."""

        class _FailsOnArabic:
            name = "selective"

            def __init__(self, tokens: dict[str, list[OcrToken]]) -> None:
                self._tokens = tokens

            def warmup(self) -> None:
                pass

            def read_page(self, page: PageImage) -> OcrPage:
                if page.source_id and "ar" in page.source_id:
                    raise RuntimeError("simulated failure on Arabic documents")
                assert page.source_id is not None
                return OracleOcrProvider.from_tokens(
                    page.source_id, self._tokens[page.source_id]
                ).read_page(page)

        documents, _ = build_corpus(docs_per_language=1)
        tokens = {doc.doc_id: doc.document.tokens for doc in documents}
        run = run_evaluation(documents, provider=_FailsOnArabic(tokens), review_threshold=0.75)

        assert len(run.results) == 2  # en and mixed succeed
        assert len(run.failures) == 1  # ar fails
        assert run.failures[0].language == "ar"


@pytest.mark.slow
class TestRealEasyOcrIntegration:
    """One real document through EasyOCR - the only place in the default test
    suite this happens. This is deliberately not the 36-document benchmark:
    it exists to catch integration bugs (provider construction, device
    resolution, the CER/WER wiring actually producing a number from real,
    noisy OCR output) without paying the full corpus's wall-clock cost. The
    full benchmark is exclusively `python -m evaluation.run`.
    """

    def test_one_document_end_to_end_with_real_ocr(self) -> None:
        pytest.importorskip("easyocr", reason="OCR extra not installed")
        from docsight.ocr.easyocr_provider import EasyOcrProvider

        documents, _ = build_corpus(docs_per_language=1)
        provider = EasyOcrProvider(languages=["ar", "en"], device="cpu")

        run = run_evaluation(documents[:1], provider=provider, review_threshold=0.75)

        assert run.provider_name == "easyocr"
        assert len(run.results) + len(run.failures) == 1
        if run.results:
            result = run.results[0]
            # Real OCR is noisy; the only honest assertion is that the
            # measurement machinery produced *a* number, not that it is zero.
            assert result.cer is not None
            assert 0.0 <= result.cer.error_rate <= 1.0
            assert "total" in result.timings_ms
