"""Drives the real pipeline over the evaluation corpus.

This module does not reimplement any part of document processing. Each
document goes through :func:`docsight.pipeline.run_pipeline` — the exact
function the production worker calls — twice per document:

* once with the **oracle** provider, which replays the generator's own
  ground-truth tokens. Its output serves two purposes: it is the reference
  transcript for OCR text metrics (assembled into reading order by the same
  ``assemble_lines`` code the real run uses, so reference and hypothesis are
  built by identical logic), and its extracted invoice is the "oracle
  baseline" — extraction-rule quality with OCR quality held perfect
  (ADR-0003, docs/evaluation-plan.md).
* once with the **real** provider under test (EasyOCR in the actual
  evaluation run). Its extracted invoice, compared against ground truth, is
  what the report calls "the system."

A document where either run raises is recorded as a failure and excluded from
every metric — never partially scored. This keeps every aggregate's
denominator honest (see docs/evaluation-plan.md's fabrication guardrails) at
the cost of a document occasionally contributing nothing; the failure is
still preserved in the run's failure list, never silently dropped.
"""

from __future__ import annotations

import io
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from docsight.ingest import DocumentStorage, MediaType, ValidatedUpload
from docsight.ocr.base import OcrProvider
from docsight.ocr.oracle import OracleOcrProvider
from docsight.pipeline import PipelineResult, run_pipeline
from docsight.schemas.ocr import OcrResult
from evaluation.corpus import CorpusDocument
from evaluation.metrics.fields import FieldOutcome, compare_field
from evaluation.metrics.line_items import LineItemDocResult, compare_line_items
from evaluation.metrics.text import (
    ErrorRateResult,
    character_error_rate,
    digit_error_rate,
    word_error_rate,
)


@dataclass(frozen=True)
class DocumentFailure:
    """A document that could not be scored at all.

    Preserved rather than hidden: every failure here is one fewer document
    contributing to every aggregate metric, and a reader of the report must be
    able to see why.
    """

    doc_id: str
    language: str
    seed: int
    stage: str
    """``"oracle_pipeline"`` or ``"real_pipeline"`` — which run raised."""
    error_type: str
    error_message: str


@dataclass(frozen=True)
class DocumentEvalResult:
    """Everything measured for one document that completed both runs."""

    doc_id: str
    language: str
    seed: int

    # OCR text quality: real-provider transcript vs the oracle-assembled
    # reference, both produced by the identical reading-order logic.
    cer: ErrorRateResult | None
    wer: ErrorRateResult | None
    digit_cer: ErrorRateResult | None

    # Extraction quality of the system under test, against ground truth.
    field_outcomes: list[FieldOutcome]
    line_items: LineItemDocResult
    arithmetic_consistent: bool | None

    # Extraction quality with OCR held perfect (oracle baseline).
    oracle_field_outcomes: list[FieldOutcome]
    oracle_line_items: LineItemDocResult
    oracle_arithmetic_consistent: bool | None

    # Real-provider pipeline timings, milliseconds per stage plus "total".
    timings_ms: dict[str, int]
    oracle_timings_ms: dict[str, int]


@dataclass
class RunResults:
    provider_name: str
    device: str
    cuda_available: bool
    results: list[DocumentEvalResult] = field(default_factory=list)
    failures: list[DocumentFailure] = field(default_factory=list)

    @property
    def n_attempted(self) -> int:
        return len(self.results) + len(self.failures)


def _upload_for(doc: CorpusDocument) -> ValidatedUpload:
    buffer = io.BytesIO()
    doc.document.image.save(buffer, format="PNG")
    return ValidatedUpload(
        content=buffer.getvalue(),
        media_type=MediaType.PNG,
        original_filename=f"{doc.doc_id}.png",
    )


def _reading_order_text(ocr: OcrResult) -> str:
    """Join the first page's lines, in the reading order the pipeline built.

    Both the reference (oracle) and hypothesis (real) transcripts pass through
    this same function on output already assembled by
    ``docsight.text.reading_order.assemble_lines`` inside ``run_pipeline`` -
    there is no second, hand-rolled ordering algorithm for one side only.
    """
    if not ocr.pages:
        return ""
    return "\n".join(line.text for line in ocr.pages[0].lines)


def _detect_cuda() -> bool:
    try:
        import torch
    except ImportError:
        return False
    return bool(torch.cuda.is_available())


def _provider_device(provider: OcrProvider) -> str:
    return str(getattr(provider, "device", "n/a"))


def _score_document(
    doc: CorpusDocument,
    *,
    oracle: PipelineResult,
    real: PipelineResult,
) -> DocumentEvalResult:
    truth = doc.document.ground_truth
    field_names = list(truth.scalar_fields())

    field_outcomes = [
        compare_field(
            name,
            getattr(real.invoice, name),
            getattr(truth, name),
            document_id=doc.doc_id,
            language=doc.language.value,
        )
        for name in field_names
    ]
    oracle_field_outcomes = [
        compare_field(
            name,
            getattr(oracle.invoice, name),
            getattr(truth, name),
            document_id=doc.doc_id,
            language=doc.language.value,
        )
        for name in field_names
    ]

    line_items = compare_line_items(
        real.invoice.line_items,
        truth.line_items,
        document_id=doc.doc_id,
        language=doc.language.value,
    )
    oracle_line_items = compare_line_items(
        oracle.invoice.line_items,
        truth.line_items,
        document_id=doc.doc_id,
        language=doc.language.value,
    )

    reference_text = _reading_order_text(oracle.ocr)
    hypothesis_text = _reading_order_text(real.ocr)

    return DocumentEvalResult(
        doc_id=doc.doc_id,
        language=doc.language.value,
        seed=doc.seed,
        cer=character_error_rate(reference_text, hypothesis_text),
        wer=word_error_rate(reference_text, hypothesis_text),
        digit_cer=digit_error_rate(reference_text, hypothesis_text),
        field_outcomes=field_outcomes,
        line_items=line_items,
        arithmetic_consistent=real.invoice.arithmetic_is_consistent,
        oracle_field_outcomes=oracle_field_outcomes,
        oracle_line_items=oracle_line_items,
        oracle_arithmetic_consistent=oracle.invoice.arithmetic_is_consistent,
        timings_ms=dict(real.timings),
        oracle_timings_ms=dict(oracle.timings),
    )


def run_evaluation(
    documents: list[CorpusDocument],
    *,
    provider: OcrProvider,
    review_threshold: float,
    render_dpi: int = 150,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> RunResults:
    """Run every corpus document through the real pipeline, twice.

    ``on_progress(completed, total, doc_id)`` is called after each document, if
    given — the full corpus takes minutes with real OCR and a caller normally
    wants to show progress rather than sit in silence.
    """
    provider.warmup()

    run = RunResults(
        provider_name=getattr(provider, "name", "unknown"),
        device=_provider_device(provider),
        cuda_available=_detect_cuda(),
    )

    with tempfile.TemporaryDirectory(prefix="docsight-eval-") as tmp_dir:
        storage = DocumentStorage(Path(tmp_dir))
        storage.ensure_ready()

        for index, doc in enumerate(documents):
            upload = _upload_for(doc)

            try:
                oracle_result = run_pipeline(
                    upload,
                    document_id=doc.doc_id,
                    provider=OracleOcrProvider.from_tokens(doc.doc_id, doc.document.tokens),
                    storage=storage,
                    render_dpi=render_dpi,
                    max_pages=1,
                    review_threshold=review_threshold,
                )
            except Exception as exc:
                # failure here must be recorded as data, not crash the run.
                run.failures.append(
                    DocumentFailure(
                        doc_id=doc.doc_id,
                        language=doc.language.value,
                        seed=doc.seed,
                        stage="oracle_pipeline",
                        error_type=type(exc).__name__,
                        error_message=str(exc),
                    )
                )
                if on_progress:
                    on_progress(index + 1, len(documents), doc.doc_id)
                continue

            try:
                real_result = run_pipeline(
                    upload,
                    document_id=doc.doc_id,
                    provider=provider,
                    storage=storage,
                    render_dpi=render_dpi,
                    max_pages=1,
                    review_threshold=review_threshold,
                )
            except Exception as exc:
                run.failures.append(
                    DocumentFailure(
                        doc_id=doc.doc_id,
                        language=doc.language.value,
                        seed=doc.seed,
                        stage="real_pipeline",
                        error_type=type(exc).__name__,
                        error_message=str(exc),
                    )
                )
                if on_progress:
                    on_progress(index + 1, len(documents), doc.doc_id)
                continue

            run.results.append(_score_document(doc, oracle=oracle_result, real=real_result))
            if on_progress:
                on_progress(index + 1, len(documents), doc.doc_id)

    return run


@dataclass(frozen=True)
class TimedRun:
    """Wall-clock wrapper, used by the CLI to report total evaluation time."""

    results: RunResults
    wall_time_seconds: float


def run_evaluation_timed(
    documents: list[CorpusDocument],
    *,
    provider: OcrProvider,
    review_threshold: float,
    render_dpi: int = 150,
    on_progress: Callable[[int, int, str], None] | None = None,
) -> TimedRun:
    started = time.perf_counter()
    results = run_evaluation(
        documents,
        provider=provider,
        review_threshold=review_threshold,
        render_dpi=render_dpi,
        on_progress=on_progress,
    )
    return TimedRun(results=results, wall_time_seconds=time.perf_counter() - started)
