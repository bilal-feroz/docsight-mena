"""Tests for persistence, the job queue and the worker.

The pipeline runs over the ``oracle`` OCR provider so these tests are
deterministic and fast; the same code path runs against EasyOCR at runtime.
"""

from __future__ import annotations

import io
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from docsight.config import Settings
from docsight.db import DocumentRepository, create_all, create_db_engine, create_session_factory
from docsight.db.models import utcnow
from docsight.ingest import DocumentStorage, MediaType, ValidatedUpload, new_document_id
from docsight.ocr import OracleOcrProvider
from docsight.ocr.base import OcrError
from docsight.pages import PageImage
from docsight.schemas.enums import DocumentStatus, Language, ReviewStatus
from docsight.worker import Worker
from synthetic.fonts import DEV_FONTS, FontsMissingError, require_fonts
from synthetic.generate import generate_document


@pytest.fixture(scope="session", autouse=True)
def _require_fonts() -> None:
    try:
        require_fonts(DEV_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


@pytest.fixture
def session_factory(tmp_path: Path) -> sessionmaker[Session]:
    engine = create_db_engine(f"sqlite+pysqlite:///{tmp_path / 'test.sqlite3'}")
    create_all(engine)
    return create_session_factory(engine)


@pytest.fixture
def storage(tmp_path: Path) -> DocumentStorage:
    store = DocumentStorage(tmp_path / "storage")
    store.ensure_ready()
    return store


def _png_upload(image_bytes: bytes, filename: str = "invoice.png") -> ValidatedUpload:
    return ValidatedUpload(
        content=image_bytes, media_type=MediaType.PNG, original_filename=filename
    )


def _synthetic_upload(seed: int, language: Language) -> tuple[ValidatedUpload, object, str]:
    """A synthetic invoice as an uploadable PNG, plus its ground truth."""
    document = generate_document(seed, language=language)
    buffer = io.BytesIO()
    document.image.save(buffer, format="PNG")
    return _png_upload(buffer.getvalue()), document, document.spec.doc_id


def _enqueue(
    factory: sessionmaker[Session],
    storage: DocumentStorage,
    upload: ValidatedUpload,
    document_id: str,
) -> str:
    with factory() as session:
        DocumentRepository(session).create(
            document_id=document_id,
            original_filename=upload.original_filename,
            media_type=upload.media_type.value,
            size_bytes=upload.size_bytes,
        )
        session.commit()
    storage.save_original(document_id, upload)
    return document_id


def _worker(
    factory: sessionmaker[Session],
    storage: DocumentStorage,
    provider: object,
    **overrides: object,
) -> Worker:
    settings = Settings(storage_root=storage.root, **overrides)  # type: ignore[arg-type]
    return Worker(
        settings=settings,
        session_factory=factory,
        provider=provider,  # type: ignore[arg-type]
        storage=storage,
    )


class TestRepository:
    def test_create_starts_pending(self, session_factory: sessionmaker[Session]) -> None:
        with session_factory() as session:
            document = DocumentRepository(session).create(
                document_id=new_document_id(),
                original_filename="a.png",
                media_type="image/png",
                size_bytes=10,
            )
            assert document.status == DocumentStatus.PENDING
            assert document.review_status == ReviewStatus.NOT_REVIEWED
            assert document.attempts == 0

    def test_claim_moves_to_processing(self, session_factory: sessionmaker[Session]) -> None:
        document_id = new_document_id()
        with session_factory() as session:
            DocumentRepository(session).create(
                document_id=document_id,
                original_filename="a.png",
                media_type="image/png",
                size_bytes=10,
            )
            session.commit()

        with session_factory() as session:
            claimed = DocumentRepository(session).claim_next_pending()
            assert claimed is not None
            assert claimed.id == document_id
            assert claimed.status == DocumentStatus.PROCESSING
            assert claimed.attempts == 1
            assert claimed.started_at is not None

    def test_claim_returns_none_when_idle(self, session_factory: sessionmaker[Session]) -> None:
        with session_factory() as session:
            assert DocumentRepository(session).claim_next_pending() is None

    def test_a_document_is_claimed_only_once(self, session_factory: sessionmaker[Session]) -> None:
        """The conditional UPDATE is what prevents two workers from both
        processing the same document."""
        with session_factory() as session:
            DocumentRepository(session).create(
                document_id=new_document_id(),
                original_filename="a.png",
                media_type="image/png",
                size_bytes=10,
            )
            session.commit()

        with session_factory() as session:
            first = DocumentRepository(session).claim_next_pending()
        with session_factory() as session:
            second = DocumentRepository(session).claim_next_pending()

        assert first is not None
        assert second is None

    def test_claims_oldest_first(self, session_factory: sessionmaker[Session]) -> None:
        ids = [new_document_id() for _ in range(3)]
        with session_factory() as session:
            repository = DocumentRepository(session)
            for document_id in ids:
                repository.create(
                    document_id=document_id,
                    original_filename="a.png",
                    media_type="image/png",
                    size_bytes=10,
                )
            session.commit()

        claimed = []
        for _ in range(3):
            with session_factory() as session:
                document = DocumentRepository(session).claim_next_pending()
                assert document is not None
                claimed.append(document.id)
        assert claimed == ids

    def test_stale_processing_is_recovered(self, session_factory: sessionmaker[Session]) -> None:
        """A worker killed mid-job leaves its row claimed forever; a restart
        must recover it rather than silently lose the document."""
        document_id = new_document_id()
        with session_factory() as session:
            repository = DocumentRepository(session)
            repository.create(
                document_id=document_id,
                original_filename="a.png",
                media_type="image/png",
                size_bytes=10,
            )
            session.commit()
        with session_factory() as session:
            DocumentRepository(session).claim_next_pending()

        with session_factory() as session:
            recovered = DocumentRepository(session).reset_stale_processing(
                older_than=utcnow() + timedelta(minutes=1)
            )
            session.commit()
            assert recovered == 1

        with session_factory() as session:
            recovered_document = DocumentRepository(session).get(document_id)
            assert recovered_document is not None
            assert recovered_document.status == DocumentStatus.PENDING

    def test_corrections_are_append_only(self, session_factory: sessionmaker[Session]) -> None:
        """History is the most honest quality signal available and needs no
        labelled test set, so it is never overwritten."""
        document_id = new_document_id()
        with session_factory() as session:
            repository = DocumentRepository(session)
            document = repository.create(
                document_id=document_id,
                original_filename="a.png",
                media_type="image/png",
                size_bytes=10,
            )
            repository.record_correction(
                document, field_path="total_amount", old_value="1", new_value="2"
            )
            repository.record_correction(
                document, field_path="total_amount", old_value="2", new_value="3"
            )
            session.commit()

        with session_factory() as session:
            reloaded = DocumentRepository(session).get(document_id)
            assert reloaded is not None
            assert len(reloaded.corrections) == 2
            assert [c.new_value for c in reloaded.corrections] == ["2", "3"]


class TestWorkerProcessing:
    @pytest.mark.parametrize("language", [Language.EN, Language.AR, Language.MIXED])
    def test_processes_a_document_end_to_end(
        self,
        session_factory: sessionmaker[Session],
        storage: DocumentStorage,
        language: Language,
    ) -> None:
        upload, document, doc_id = _synthetic_upload(42, language)
        _enqueue(session_factory, storage, upload, doc_id)

        provider = OracleOcrProvider.from_tokens(doc_id, document.tokens)  # type: ignore[attr-defined]
        worker = _worker(session_factory, storage, provider)

        assert worker.run_once() is True

        with session_factory() as session:
            stored = DocumentRepository(session).get(doc_id)
            assert stored is not None
            assert stored.status == DocumentStatus.COMPLETED, stored.error_message
            assert stored.extraction is not None
            assert stored.page_count == 1

            payload = stored.extraction.payload
            assert payload["invoice_number"]["normalized_value"] == (
                document.ground_truth.invoice_number.normalized_value  # type: ignore[attr-defined]
            )
            assert payload["invoice_number"]["bbox"] is not None

    def test_records_per_stage_timings(
        self, session_factory: sessionmaker[Session], storage: DocumentStorage
    ) -> None:
        """An aggregate is not actionable; the breakdown is what identifies the
        stage worth optimising."""
        upload, document, doc_id = _synthetic_upload(42, Language.EN)
        _enqueue(session_factory, storage, upload, doc_id)
        provider = OracleOcrProvider.from_tokens(doc_id, document.tokens)  # type: ignore[attr-defined]

        _worker(session_factory, storage, provider).run_once()

        with session_factory() as session:
            stored = DocumentRepository(session).get(doc_id)
            assert stored is not None
            assert {"render", "ocr", "extract", "total"} <= set(stored.timings)
            assert stored.timings["total"] >= 0

    def test_writes_the_corrected_page_image(
        self, session_factory: sessionmaker[Session], storage: DocumentStorage
    ) -> None:
        """The API serves the corrected frame that boxes belong to; serving the
        original would misalign every overlay on a rotated scan."""
        upload, document, doc_id = _synthetic_upload(42, Language.EN)
        _enqueue(session_factory, storage, upload, doc_id)
        provider = OracleOcrProvider.from_tokens(doc_id, document.tokens)  # type: ignore[attr-defined]

        _worker(session_factory, storage, provider).run_once()
        assert storage.page_path(doc_id, 1).is_file()

    def test_returns_false_when_no_work(
        self, session_factory: sessionmaker[Session], storage: DocumentStorage
    ) -> None:
        worker = _worker(session_factory, storage, OracleOcrProvider())
        assert worker.run_once() is False


class TestWorkerFailures:
    def test_ocr_failure_marks_the_document_failed(
        self, session_factory: sessionmaker[Session], storage: DocumentStorage
    ) -> None:
        upload, _, doc_id = _synthetic_upload(42, Language.EN)
        _enqueue(session_factory, storage, upload, doc_id)

        class _Failing:
            name = "broken"

            def warmup(self) -> None: ...

            def read_page(self, page: PageImage) -> None:
                raise OcrError("broken", "simulated recognition failure")

        _worker(session_factory, storage, _Failing()).run_once()

        with session_factory() as session:
            stored = DocumentRepository(session).get(doc_id)
            assert stored is not None
            assert stored.status == DocumentStatus.FAILED
            assert stored.error_code == "ocr_failed"
            # The client-facing message must not leak internals.
            assert "simulated" not in (stored.error_message or "")

    def test_missing_original_is_reported(
        self, session_factory: sessionmaker[Session], storage: DocumentStorage
    ) -> None:
        doc_id = new_document_id()
        with session_factory() as session:
            DocumentRepository(session).create(
                document_id=doc_id,
                original_filename="gone.png",
                media_type="image/png",
                size_bytes=10,
            )
            session.commit()

        _worker(session_factory, storage, OracleOcrProvider()).run_once()

        with session_factory() as session:
            stored = DocumentRepository(session).get(doc_id)
            assert stored is not None
            assert stored.status == DocumentStatus.FAILED
            assert stored.error_code == "original_missing"

    def test_timeout_marks_failed_without_hanging_the_loop(
        self, session_factory: sessionmaker[Session], storage: DocumentStorage
    ) -> None:
        """A slow document must not stall the queue.

        Python cannot interrupt native OCR, so the abandoned thread runs on;
        the contract asserted here is that the job is marked failed and the
        worker returns.
        """
        import time as _time

        upload, document, doc_id = _synthetic_upload(42, Language.EN)
        _enqueue(session_factory, storage, upload, doc_id)

        class _Slow:
            name = "slow"

            def warmup(self) -> None: ...

            def read_page(self, page: PageImage) -> object:
                _time.sleep(2.0)
                return OracleOcrProvider.from_tokens(doc_id, document.tokens).read_page(page)  # type: ignore[attr-defined]

        worker = _worker(session_factory, storage, _Slow(), processing_timeout_seconds=0.25)
        worker.run_once()

        with session_factory() as session:
            stored = DocumentRepository(session).get(doc_id)
            assert stored is not None
            assert stored.status == DocumentStatus.FAILED
            assert stored.error_code == "processing_timeout"

    def test_failure_does_not_block_the_next_document(
        self, session_factory: sessionmaker[Session], storage: DocumentStorage
    ) -> None:
        bad_id = new_document_id()
        with session_factory() as session:
            DocumentRepository(session).create(
                document_id=bad_id,
                original_filename="gone.png",
                media_type="image/png",
                size_bytes=10,
            )
            session.commit()

        upload, document, good_id = _synthetic_upload(42, Language.EN)
        _enqueue(session_factory, storage, upload, good_id)

        provider = OracleOcrProvider.from_tokens(good_id, document.tokens)  # type: ignore[attr-defined]
        worker = _worker(session_factory, storage, provider)
        worker.run_once()
        worker.run_once()

        with session_factory() as session:
            repository = DocumentRepository(session)
            assert repository.get(bad_id).status == DocumentStatus.FAILED  # type: ignore[union-attr]
            assert repository.get(good_id).status == DocumentStatus.COMPLETED  # type: ignore[union-attr]


class TestPortability:
    def test_timestamps_are_timezone_aware(self) -> None:
        """SQLite has no native timestamp type, so awareness must be enforced in
        the model layer or it degrades silently on the move to Postgres."""
        assert utcnow().tzinfo is not None

    def test_ids_are_strings_not_autoincrement(
        self, session_factory: sessionmaker[Session]
    ) -> None:
        with session_factory() as session:
            document = DocumentRepository(session).create(
                document_id=new_document_id(),
                original_filename="a.png",
                media_type="image/png",
                size_bytes=10,
            )
            assert isinstance(document.id, str)
            assert len(document.id) == 26
