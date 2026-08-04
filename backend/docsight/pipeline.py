"""Pipeline orchestration with per-stage timing.

Each stage is timed individually because an aggregate is not actionable:
knowing a document took 28 s says nothing, while knowing 27.6 s of it was OCR
identifies the only optimisation that matters (docs/environment-report.md C2).

The pipeline is deliberately synchronous and side-effect free apart from writing
page images. It is called by the worker, which owns concurrency, retries and
timeouts — keeping those out of here is what makes the pipeline directly
testable without a database or an event loop.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from docsight.extract import extract_invoice_from_page
from docsight.ingest import DocumentStorage, ValidatedUpload, render_upload
from docsight.logging import get_logger
from docsight.ocr.base import OcrProvider
from docsight.pages import PageImage
from docsight.preprocess import correct_orientation
from docsight.schemas.enums import PipelineStage
from docsight.schemas.invoice import InvoiceDocument
from docsight.schemas.ocr import OcrPage, OcrResult
from docsight.text.reading_order import assemble_lines

logger = get_logger(__name__)

PIPELINE_VERSION = "0.1.0"


@dataclass
class StageTimings:
    """Wall-clock duration of each stage, in milliseconds."""

    durations: dict[str, int] = field(default_factory=dict)

    @contextmanager
    def measure(self, stage: PipelineStage) -> Iterator[None]:
        started = time.perf_counter()
        try:
            yield
        finally:
            elapsed = int((time.perf_counter() - started) * 1000)
            self.durations[stage.value] = self.durations.get(stage.value, 0) + elapsed

    def as_dict(self) -> dict[str, int]:
        total = sum(self.durations.values())
        return {**self.durations, "total": total}


@dataclass
class PipelineResult:
    invoice: InvoiceDocument
    ocr: OcrResult
    timings: dict[str, int]
    page_count: int
    rotations: list[int]


def run_pipeline(
    upload: ValidatedUpload,
    *,
    document_id: str,
    provider: OcrProvider,
    storage: DocumentStorage,
    render_dpi: int,
    max_pages: int,
    review_threshold: float,
) -> PipelineResult:
    """Run a validated upload through to a structured invoice.

    Page images are written to storage as they are produced so the API can serve
    the *corrected* frame that bounding boxes belong to. Serving the original
    instead would misalign every overlay on a rotated scan.
    """
    timings = StageTimings()

    with timings.measure(PipelineStage.RENDER):
        pages = render_upload(upload, dpi=render_dpi, max_pages=max_pages, document_id=document_id)

    corrected: list[PageImage] = []
    rotations: list[int] = []
    with timings.measure(PipelineStage.ORIENT):
        for page in pages:
            rotated, orientation = correct_orientation(page)
            rotations.append(orientation.rotation)
            corrected.append(rotated)

    _write_pages(storage, document_id, corrected)

    ocr_pages: list[OcrPage] = []
    with timings.measure(PipelineStage.OCR):
        for page in corrected:
            ocr_pages.append(provider.read_page(page))

    with timings.measure(PipelineStage.READING_ORDER):
        ocr_pages = [assemble_lines(page) for page in ocr_pages]

    ocr_result = OcrResult(
        pages=ocr_pages,
        provider=getattr(provider, "name", "unknown"),
        duration_ms=timings.durations.get(PipelineStage.OCR.value, 0),
    )

    with timings.measure(PipelineStage.EXTRACT):
        invoice = extract_invoice_from_page(
            ocr_pages[0],
            review_threshold=review_threshold,
            pipeline_version=PIPELINE_VERSION,
        )
        # v0.1 extracts fields from page one but records the true page count, so
        # a multi-page document is never silently reported as a single page.
        invoice = invoice.model_copy(update={"page_count": len(corrected)})

    logger.info(
        "pipeline_complete",
        document_id=document_id,
        pages=len(corrected),
        provider=ocr_result.provider,
        **timings.as_dict(),
    )

    return PipelineResult(
        invoice=invoice,
        ocr=ocr_result,
        timings=timings.as_dict(),
        page_count=len(corrected),
        rotations=rotations,
    )


def _write_pages(storage: DocumentStorage, document_id: str, pages: list[PageImage]) -> list[Path]:
    written: list[Path] = []
    for page in pages:
        destination = storage.page_path(document_id, page.page_number)
        destination.parent.mkdir(parents=True, exist_ok=True)
        page.image.save(destination, format="PNG")
        written.append(destination)
    return written
