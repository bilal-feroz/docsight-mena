"""Tests for the fixed evaluation corpus.

Generation itself is fast (no OCR involved), so these run in the default
pytest invocation, skipped only when the required fonts have not been fetched.
"""

from __future__ import annotations

import pytest

from docsight.schemas.enums import Language
from evaluation.corpus import CORPUS_VERSION, build_corpus, seeds_for
from synthetic.fonts import DEV_FONTS, EVAL_FONTS, FontsMissingError, require_fonts


@pytest.fixture(scope="session", autouse=True)
def _require_fonts() -> None:
    try:
        require_fonts(DEV_FONTS)
        require_fonts(EVAL_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


class TestSeeds:
    def test_seed_ranges_are_disjoint_across_languages(self) -> None:
        en = set(seeds_for(Language.EN))
        ar = set(seeds_for(Language.AR))
        mixed = set(seeds_for(Language.MIXED))
        assert not (en & ar)
        assert not (en & mixed)
        assert not (ar & mixed)

    def test_seed_ranges_avoid_small_integers_used_elsewhere(self) -> None:
        """Dev fixtures and other tests use small seeds like 1, 42, 43. A
        collision would make the evaluation corpus silently overlap with
        documents used to develop the extraction rules."""
        for language in Language:
            assert all(seed >= 10_000 for seed in seeds_for(language))

    def test_seed_count_matches_requested_size(self) -> None:
        assert len(seeds_for(Language.EN, count=5)) == 5


class TestCorpusComposition:
    def test_uses_a_small_corpus_for_speed(self) -> None:
        """Full 12/12/12 generation is exercised in test_evaluation_runner's
        harness-building tests; this file only needs enough documents to prove
        the composition and determinism properties."""
        documents, manifest = build_corpus(docs_per_language=2)
        assert manifest.total_documents == 6
        assert len(documents) == 6

    def test_default_size_is_twelve_per_language(self) -> None:
        # Composition property checked at the requested size; the *default*
        # constant is asserted directly so a future accidental edit is caught.
        from evaluation.corpus import DOCS_PER_LANGUAGE

        assert DOCS_PER_LANGUAGE == 12

    def test_languages_are_balanced(self) -> None:
        documents, _ = build_corpus(docs_per_language=2)
        counts = dict.fromkeys(Language, 0)
        for doc in documents:
            counts[doc.language] += 1
        assert counts == {Language.EN: 2, Language.AR: 2, Language.MIXED: 2}

    def test_document_ids_are_unique_and_readable(self) -> None:
        documents, _ = build_corpus(docs_per_language=2)
        ids = [doc.doc_id for doc in documents]
        assert len(ids) == len(set(ids))
        assert "eval-en-000" in ids
        assert "eval-ar-000" in ids
        assert "eval-mixed-000" in ids

    def test_manifest_records_version_and_seeds(self) -> None:
        _, manifest = build_corpus(docs_per_language=2)
        assert manifest.version == CORPUS_VERSION
        assert manifest.docs_per_language == 2
        assert manifest.seeds_by_language["en"] == seeds_for(Language.EN, count=2)

    def test_held_out_font_is_used_by_default(self) -> None:
        documents, manifest = build_corpus(docs_per_language=1)
        assert manifest.held_out_fonts is True
        assert manifest.font_names == ["Scheherazade New"]
        for doc in documents:
            assert doc.document.spec.font_filename == "ScheherazadeNew-Regular.ttf"

    def test_dev_fonts_selected_when_held_out_disabled(self) -> None:
        documents, manifest = build_corpus(docs_per_language=1, held_out_fonts=False)
        assert manifest.held_out_fonts is False
        used = {doc.document.spec.font_filename for doc in documents}
        assert used <= {spec.filename for spec in DEV_FONTS}


class TestDeterminism:
    def test_same_seed_produces_identical_ground_truth(self) -> None:
        first, _ = build_corpus(docs_per_language=2)
        second, _ = build_corpus(docs_per_language=2)
        for a, b in zip(first, second, strict=True):
            assert a.seed == b.seed
            assert a.document.ground_truth_payload() == b.document.ground_truth_payload()

    def test_ground_truth_has_the_expected_language(self) -> None:
        documents, _ = build_corpus(docs_per_language=1)
        for doc in documents:
            assert doc.document.ground_truth.language == doc.language
