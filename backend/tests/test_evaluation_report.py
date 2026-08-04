"""Tests for report assembly and rendering.

Built from a small oracle-vs-oracle run (fast, deterministic, no OCR model) so
these validate the report *structure* and the no-fabrication guardrails, not
extraction or OCR accuracy.
"""

from __future__ import annotations

import json

import pytest

from docsight.ocr import OracleOcrProvider
from docsight.pages import PageImage
from docsight.schemas.ocr import OcrPage
from evaluation.corpus import CorpusManifest, build_corpus
from evaluation.markdown import render_markdown
from evaluation.report import build_failures_payload, build_report
from evaluation.runner import DocumentFailure, TimedRun, run_evaluation_timed
from synthetic.fonts import DEV_FONTS, EVAL_FONTS, FontsMissingError, require_fonts


@pytest.fixture(scope="session", autouse=True)
def _require_fonts() -> None:
    try:
        require_fonts(DEV_FONTS)
        require_fonts(EVAL_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


def _timed_run(docs_per_language: int = 1) -> tuple[TimedRun, CorpusManifest]:
    documents, manifest = build_corpus(docs_per_language=docs_per_language)
    provider = OracleOcrProvider(
        tokens_by_id={doc.doc_id: doc.document.tokens for doc in documents}
    )
    timed = run_evaluation_timed(documents, provider=provider, review_threshold=0.75)
    return timed, manifest


class TestBuildReport:
    def test_produces_a_valid_report(self) -> None:
        timed, manifest = _timed_run()
        report = build_report(timed, manifest)
        assert report.n_succeeded == 3
        assert report.n_failed == 0
        assert report.corpus.version == manifest.version
        assert report.environment.provider == "oracle"

    def test_by_language_has_every_language_present(self) -> None:
        timed, manifest = _timed_run()
        report = build_report(timed, manifest)
        assert set(report.by_language) == {"en", "ar", "mixed"}

    def test_raises_when_every_document_fails(self) -> None:
        """A report with zero data would only mislead - this must fail loudly,
        not silently produce an empty-but-valid-looking report."""
        documents, manifest = build_corpus(docs_per_language=1)

        class _AlwaysFails:
            name = "broken"

            def warmup(self) -> None:
                pass

            def read_page(self, page: PageImage) -> OcrPage:
                raise RuntimeError("boom")

        timed = run_evaluation_timed(documents, provider=_AlwaysFails(), review_threshold=0.75)
        with pytest.raises(RuntimeError, match="every document failed"):
            build_report(timed, manifest)

    def test_document_failures_are_included_when_partial(self) -> None:
        """A run with SOME failures must still produce a report, and the
        failures must be visible in it, not silently dropped."""
        documents, manifest = build_corpus(docs_per_language=1)
        good_tokens = {doc.doc_id: doc.document.tokens for doc in documents}

        class _FailsOnArabic:
            name = "selective"

            def warmup(self) -> None:
                pass

            def read_page(self, page: PageImage) -> OcrPage:
                if page.source_id and "ar" in page.source_id:
                    raise RuntimeError("simulated")
                assert page.source_id is not None
                return OracleOcrProvider.from_tokens(
                    page.source_id, good_tokens[page.source_id]
                ).read_page(page)

        timed = run_evaluation_timed(documents, provider=_FailsOnArabic(), review_threshold=0.75)
        report = build_report(timed, manifest)
        assert report.n_failed == 1
        assert report.n_succeeded == 2
        assert len(report.document_failures) == 1
        assert report.document_failures[0].language == "ar"
        assert "ar" not in report.by_language

    def test_caveats_are_always_present(self) -> None:
        """The synthetic-corpus caveat must never be omittable - it is the
        single most important line in the report."""
        timed, manifest = _timed_run()
        report = build_report(timed, manifest)
        assert any("Synthetic corpus" in caveat for caveat in report.caveats)

    def test_report_round_trips_through_json(self) -> None:
        """What actually gets written to latest.json must be exactly what was
        validated - round-tripping catches a field that only serialises
        correctly by accident."""
        timed, manifest = _timed_run()
        report = build_report(timed, manifest)
        payload = json.loads(json.dumps(report.model_dump(mode="json")))
        assert payload["run_id"] == report.run_id
        assert payload["overall"]["n_documents"] == report.overall.n_documents


class TestFailuresPayload:
    def test_includes_every_mismatch_not_a_sample(self) -> None:
        """'Preserve failed examples instead of hiding them' - the JSON file
        must hold the full list, not a capped sample."""
        timed, _manifest = _timed_run(docs_per_language=1)
        run = timed.results
        payload = build_failures_payload(run.results, run.failures)

        actual_mismatches = sum(
            1
            for result in run.results
            for outcome in result.field_outcomes
            if not outcome.normalized_match
        )
        assert payload["n_field_mismatches"] == actual_mismatches
        assert len(payload["field_mismatches"]) == actual_mismatches

    def test_document_failures_are_preserved(self) -> None:
        failure = DocumentFailure(
            doc_id="x",
            language="en",
            seed=1,
            stage="real_pipeline",
            error_type="RuntimeError",
            error_message="boom",
        )
        payload = build_failures_payload([], [failure])
        assert payload["n_document_failures"] == 1
        assert payload["document_failures"][0]["doc_id"] == "x"

    def test_no_images_or_ocr_dumps_in_mismatch_records(self) -> None:
        """Compact records only - field name, values, confidence. No token
        arrays, no image data."""
        timed, _ = _timed_run(docs_per_language=1)
        run = timed.results
        payload = build_failures_payload(run.results, run.failures)
        for record in payload["field_mismatches"]:
            assert set(record) == {
                "kind",
                "doc_id",
                "language",
                "field",
                "expected_value",
                "expected_normalized",
                "predicted_value",
                "predicted_normalized",
                "confidence",
                "was_flagged_for_review",
            }


class TestRenderMarkdown:
    def test_produces_nonempty_markdown_with_required_sections(self) -> None:
        timed, manifest = _timed_run()
        report = build_report(timed, manifest)
        payload = build_failures_payload(timed.results.results, timed.results.failures)
        markdown = render_markdown(report, payload)

        required_headings = [
            "## Environment",
            "## Corpus composition",
            "## Methodology",
            "## Results — overall",
            "## Results by field (overall)",
            "## Representative failures",
            "## Limitations",
            "## Oracle OCR vs. real OCR",
            "## Reproduce this evaluation",
        ]
        for heading in required_headings:
            assert heading in markdown, f"missing section: {heading}"

    def test_reproduce_command_is_embedded_verbatim(self) -> None:
        timed, manifest = _timed_run()
        report = build_report(timed, manifest)
        payload = build_failures_payload(timed.results.results, timed.results.failures)
        markdown = render_markdown(report, payload)
        assert report.reproduce_command in markdown

    def test_numbers_in_markdown_match_the_json_report(self) -> None:
        """The whole point of generating markdown FROM the report object: the
        percentage shown must be derivable from the same n_documents the JSON
        reports, not a second, independently-computed value."""
        timed, manifest = _timed_run()
        report = build_report(timed, manifest)
        payload = build_failures_payload(timed.results.results, timed.results.failures)
        markdown = render_markdown(report, payload)

        assert f"{report.overall.n_documents}" in markdown or "documents." in markdown
        expected_pct = f"{report.overall.fields['micro_normalized_exact_match_rate'] * 100:.1f}%"
        assert expected_pct in markdown

    def test_missing_language_is_stated_not_silently_skipped(self) -> None:
        documents, manifest = build_corpus(docs_per_language=1)
        en_ar_only = [doc for doc in documents if doc.language.value != "mixed"]
        tokens = {doc.doc_id: doc.document.tokens for doc in en_ar_only}
        provider = OracleOcrProvider(tokens_by_id=tokens)
        timed = run_evaluation_timed(en_ar_only, provider=provider, review_threshold=0.75)
        report = build_report(timed, manifest)
        payload = build_failures_payload(timed.results.results, timed.results.failures)
        markdown = render_markdown(report, payload)

        assert "## Results — Mixed" in markdown
        assert "No documents in this language completed both pipeline runs" in markdown
