"""The processing worker.

A **separate process**, not a FastAPI background task. OCR is native code that
holds the GIL for tens of seconds (measured: ~28 s per A4 page on CPU,
docs/environment-report.md C2). In-process it would stall ``/health``,
``/ready`` and every concurrent request — a liveness probe that times out during
normal work is worse than no probe at all.

Jobs are claimed by polling the ``documents`` table. A broker would add a
service, a dependency and a failure mode to move work between two processes on
one machine; the polling loop is behind an interface so swapping in Celery or
Redis later touches this file only (ADR-0004).
"""

from __future__ import annotations

import signal
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from datetime import timedelta
from pathlib import Path
from types import FrameType

from sqlalchemy.orm import Session, sessionmaker

from docsight.config import Settings, ensure_utf8_stdio, get_settings
from docsight.db.models import Document, utcnow
from docsight.db.repository import DocumentRepository
from docsight.db.session import create_all, create_db_engine, create_session_factory
from docsight.ingest import DocumentStorage, UploadRejectedError, ValidatedUpload
from docsight.ingest.validation import MediaType
from docsight.logging import configure_logging, get_logger
from docsight.ocr import build_provider
from docsight.ocr.base import OcrError, OcrProvider
from docsight.pipeline import run_pipeline

logger = get_logger(__name__)

# A document still 'processing' after this long belongs to a worker that died.
STALE_AFTER = timedelta(minutes=30)


class Worker:
    """Claims documents and runs them through the pipeline."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: sessionmaker[Session],
        provider: OcrProvider,
        storage: DocumentStorage,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.provider = provider
        self.storage = storage
        self._running = False

    # -- lifecycle ---------------------------------------------------------

    def warmup(self) -> None:
        """Load models once, before any job is claimed.

        Reader construction was measured at 36 s including first-run download.
        Paying that inside a job would blow the per-document timeout on the
        first document after every restart.
        """
        self.storage.ensure_ready()
        self.provider.warmup()
        with self.session_factory() as session:
            recovered = DocumentRepository(session).reset_stale_processing(
                older_than=utcnow() - STALE_AFTER
            )
            session.commit()
        if recovered:
            logger.warning("recovered_stale_documents", count=recovered)

    def stop(self) -> None:
        self._running = False

    def run_forever(self) -> None:
        """Poll for work until stopped."""
        self._running = True
        logger.info(
            "worker_started",
            provider=getattr(self.provider, "name", "unknown"),
            poll_interval=self.settings.worker_poll_interval_seconds,
        )
        while self._running:
            if not self.run_once():
                time.sleep(self.settings.worker_poll_interval_seconds)
        logger.info("worker_stopped")

    # -- one unit of work --------------------------------------------------

    def run_once(self) -> bool:
        """Process one document. Returns ``True`` if work was found."""
        with self.session_factory() as session:
            repository = DocumentRepository(session)
            document = repository.claim_next_pending()
            if document is None:
                return False

            document_id = document.id
            logger.info("job_claimed", document_id=document_id, attempt=document.attempts)

            try:
                self._process(repository, document)
                session.commit()
            except Exception as exc:
                session.rollback()
                self._record_failure(document_id, exc)
            return True

    def _process(self, repository: DocumentRepository, document: Document) -> None:
        upload = self._load_upload(document)
        timeout = self.settings.processing_timeout_seconds

        # The timeout runs the pipeline on a worker thread and abandons it on
        # expiry. Python cannot interrupt native OCR code, so the abandoned
        # thread continues until it finishes on its own - the job is correctly
        # marked failed and the loop moves on, but the CPU is not reclaimed
        # immediately. Documented rather than pretended away; a process pool
        # would be the fix if this ever matters.
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                run_pipeline,
                upload,
                document_id=document.id,
                provider=self.provider,
                storage=self.storage,
                render_dpi=self.settings.render_dpi,
                max_pages=self.settings.max_pdf_pages,
                review_threshold=self.settings.review_confidence_threshold,
            )
            try:
                result = future.result(timeout=timeout)
            except FutureTimeoutError:
                repository.mark_failed(
                    document,
                    code="processing_timeout",
                    message=f"Processing exceeded the {timeout:.0f}s limit.",
                )
                logger.warning("job_timeout", document_id=document.id, timeout_seconds=timeout)
                return

        repository.mark_completed(
            document,
            invoice=result.invoice,
            timings=result.timings,
            page_count=result.page_count,
        )
        logger.info(
            "job_completed",
            document_id=document.id,
            pages=result.page_count,
            **result.timings,
        )

    def _load_upload(self, document: Document) -> ValidatedUpload:
        media_type = MediaType(document.media_type)
        extension = {
            MediaType.PDF: ".pdf",
            MediaType.PNG: ".png",
            MediaType.JPEG: ".jpg",
        }[media_type]
        path: Path = self.storage.original_path(document.id, extension)
        if not path.is_file():
            raise UploadRejectedError("original_missing", "The stored document is missing.")
        return ValidatedUpload(
            content=path.read_bytes(),
            media_type=media_type,
            original_filename=document.original_filename,
        )

    def _record_failure(self, document_id: str, exc: Exception) -> None:
        """Persist a failure in its own session.

        A fresh session is used because the one that raised has been rolled
        back; reusing it would lose the failure record itself.
        """
        if isinstance(exc, UploadRejectedError):
            code, message = exc.code, exc.message
        elif isinstance(exc, OcrError):
            code, message = "ocr_failed", "Text recognition failed for this document."
        else:
            code, message = "processing_error", "The document could not be processed."

        # The exception is logged with its type but the client only ever sees
        # the safe message above - no stack traces, no paths, no file content.
        logger.exception(
            "job_failed", document_id=document_id, error_code=code, error_type=type(exc).__name__
        )

        with self.session_factory() as session:
            repository = DocumentRepository(session)
            document = repository.get(document_id)
            if document is not None:
                repository.mark_failed(document, code=code, message=message)
                session.commit()


def build_worker(settings: Settings | None = None) -> Worker:
    resolved = settings or get_settings()
    engine = create_db_engine(resolved.database_url)
    create_all(engine)
    storage = DocumentStorage(resolved.storage_root_resolved)
    provider = build_provider(resolved, ground_truth_dir=resolved.oracle_ground_truth_dir)
    return Worker(
        settings=resolved,
        session_factory=create_session_factory(engine),
        provider=provider,
        storage=storage,
    )


def main() -> int:
    ensure_utf8_stdio()
    settings = get_settings()
    configure_logging(level=settings.log_level, json_output=settings.log_json)

    worker = build_worker(settings)
    worker.warmup()

    def _handle_signal(signum: int, _frame: FrameType | None) -> None:
        logger.info("worker_signal", signal=signum)
        worker.stop()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    worker.run_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
