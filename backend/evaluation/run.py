"""CLI entrypoint for the evaluation harness.

    python -m evaluation.run --provider easyocr --device cuda

This is the full 36-document benchmark — with the ``easyocr`` provider it
takes minutes and needs the OCR models downloaded (``uv sync --extra ocr``,
see docs/setup-gpu.md for the CUDA build). It is never invoked from the normal
pytest run; ``tests/test_evaluation_runner.py`` covers the same code paths in
under a second using the ``oracle`` provider standing in for "the real
provider," and a small ``@pytest.mark.slow`` subset in that file exercises one
real EasyOCR document without running the whole corpus.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from docsight.config import Settings, ensure_utf8_stdio, get_settings
from docsight.logging import configure_logging, get_logger
from docsight.ocr import OracleOcrProvider, build_provider
from docsight.ocr.base import OcrProvider
from evaluation.corpus import DOCS_PER_LANGUAGE, CorpusDocument, build_corpus
from evaluation.report import build_failures_payload, build_report, write_report_files
from evaluation.runner import run_evaluation_timed
from synthetic.fonts import FontsMissingError

logger = get_logger(__name__)

DEFAULT_OUT_DIR = Path(__file__).resolve().parents[2] / "reports" / "evaluation"


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the DocSight MENA evaluation harness against the real pipeline."
    )
    parser.add_argument(
        "--provider",
        choices=["easyocr", "oracle"],
        default="easyocr",
        help="OCR provider under test. 'oracle' is for fast development runs "
        "only and produces a report that measures nothing about real OCR.",
    )
    parser.add_argument(
        "--device",
        choices=["auto", "cpu", "cuda"],
        default="auto",
        help="Device for the OCR provider. 'auto' prefers CUDA and falls back to CPU cleanly.",
    )
    parser.add_argument(
        "--docs-per-language",
        type=int,
        default=DOCS_PER_LANGUAGE,
        help=f"Documents per language (default {DOCS_PER_LANGUAGE}).",
    )
    parser.add_argument(
        "--held-out-fonts",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Use the evaluation-only font rather than development fonts "
        "(default: on). Turning this off measures the system against fonts "
        "it was tuned against and should not be used for a reported result.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help=f"Output directory (default: {DEFAULT_OUT_DIR}).",
    )
    parser.add_argument(
        "--review-threshold",
        type=float,
        default=None,
        help="Review confidence threshold. Defaults to DOCSIGHT_REVIEW_CONFIDENCE_THRESHOLD.",
    )
    return parser.parse_args(argv)


def _progress(completed: int, total: int, doc_id: str) -> None:
    print(f"  [{completed:>3}/{total}] {doc_id}", flush=True)


def _build_provider_under_test(
    provider_name: str, provider_settings: Settings, documents: list[CorpusDocument]
) -> OcrProvider:
    """Build the provider standing in for "the real system".

    ``oracle`` cannot go through the default ``build_provider()`` path: that
    builds a provider backed by a ground-truth *directory*
    (``settings.oracle_ground_truth_dir``), but this corpus is generated
    entirely in memory and never written to disk (docs/data-strategy.md — the
    corpus is not committed, so there is nothing on disk to point a
    directory-backed provider at). ``--provider oracle`` exists for fast
    development runs, so it gets an in-memory provider preloaded with the
    corpus's own tokens instead - the same pattern the runner itself already
    uses for the oracle *baseline* half of every document.
    """
    if provider_name == "oracle":
        return OracleOcrProvider(
            tokens_by_id={doc.doc_id: doc.document.tokens for doc in documents}
        )
    return build_provider(provider_settings)


def main(argv: list[str] | None = None) -> int:
    ensure_utf8_stdio()
    args = _parse_args(argv)

    settings = get_settings()
    configure_logging(level=settings.log_level, json_output=settings.log_json)

    provider_settings = Settings(ocr_provider=args.provider, ocr_device=args.device)

    print(f"Building evaluation corpus (held_out_fonts={args.held_out_fonts})...")
    try:
        documents, manifest = build_corpus(
            docs_per_language=args.docs_per_language, held_out_fonts=args.held_out_fonts
        )
    except FontsMissingError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Corpus ready: {manifest.total_documents} documents ({manifest.version}).")

    print(f"Building '{args.provider}' provider (device={args.device})...")
    provider = _build_provider_under_test(args.provider, provider_settings, documents)
    print("Warming up provider (this downloads/loads models on first use)...")

    review_threshold = args.review_threshold
    if review_threshold is None:
        review_threshold = settings.review_confidence_threshold

    print(f"Running the pipeline over {len(documents)} documents (this takes a while)...")
    timed_run = run_evaluation_timed(
        documents,
        provider=provider,
        review_threshold=review_threshold,
        render_dpi=settings.render_dpi,
        on_progress=_progress,
    )
    print(
        f"Done in {timed_run.wall_time_seconds:.1f}s: "
        f"{len(timed_run.results.results)} succeeded, "
        f"{len(timed_run.results.failures)} failed."
    )

    try:
        report = build_report(timed_run, manifest)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    from evaluation.markdown import render_markdown

    failures_payload = build_failures_payload(timed_run.results.results, timed_run.results.failures)
    markdown = render_markdown(report, failures_payload)

    write_report_files(report, failures_payload, markdown, args.out)
    print(f"Report written to {args.out}/")
    print(f"  - {args.out / 'latest.json'}")
    print(f"  - {args.out / 'latest.md'}")
    print(f"  - {args.out / 'failures.json'}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
