"""Data access for documents, extractions and corrections.

All database access goes through here so the worker and the API share one set
of state transitions. The claim operation in particular must live in one place:
duplicating "take the next pending job" is how two workers end up processing the
same document.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.orm import Session, selectinload
from ulid import ULID

from docsight.db.models import Correction, Document, Extraction, utcnow
from docsight.schemas.enums import DocumentStatus, ReviewStatus
from docsight.schemas.invoice import InvoiceDocument


class DocumentRepository:
    """Reads and writes document state."""

    def __init__(self, session: Session) -> None:
        self.session = session

    # -- creation ----------------------------------------------------------

    def create(
        self,
        *,
        document_id: str,
        original_filename: str,
        media_type: str,
        size_bytes: int,
    ) -> Document:
        document = Document(
            id=document_id,
            status=DocumentStatus.PENDING,
            review_status=ReviewStatus.NOT_REVIEWED,
            original_filename=original_filename,
            media_type=media_type,
            size_bytes=size_bytes,
            timings={},
        )
        self.session.add(document)
        self.session.flush()
        return document

    # -- reads -------------------------------------------------------------

    def get(self, document_id: str) -> Document | None:
        statement = (
            select(Document)
            .where(Document.id == document_id)
            .options(selectinload(Document.extraction), selectinload(Document.corrections))
        )
        return self.session.execute(statement).scalar_one_or_none()

    def list_recent(self, *, limit: int = 50) -> list[Document]:
        statement = select(Document).order_by(Document.created_at.desc()).limit(limit)
        return list(self.session.execute(statement).scalars())

    def count_by_status(self, status: DocumentStatus) -> int:
        statement = select(Document).where(Document.status == status)
        return len(list(self.session.execute(statement).scalars()))

    # -- job lifecycle -----------------------------------------------------

    def claim_next_pending(self) -> Document | None:
        """Atomically take the oldest pending document, or return ``None``.

        The status transition is a **conditional UPDATE**: the row moves from
        ``pending`` to ``processing`` only if it is still ``pending`` when the
        write lands. Selecting first and then updating would let two workers
        both see the same pending row and both process it.
        """
        candidate = self.session.execute(
            select(Document.id)
            .where(Document.status == DocumentStatus.PENDING)
            .order_by(Document.created_at)
            .limit(1)
        ).scalar_one_or_none()

        if candidate is None:
            return None

        # Session.execute is annotated as returning Result[Any], but an UPDATE
        # always yields a CursorResult at runtime. The cast is narrowing to the
        # real type rather than silencing a genuine mismatch.
        claimed = cast(
            "CursorResult[Any]",
            self.session.execute(
                update(Document)
                .where(Document.id == candidate, Document.status == DocumentStatus.PENDING)
                .values(
                    status=DocumentStatus.PROCESSING,
                    started_at=utcnow(),
                    attempts=Document.attempts + 1,
                    updated_at=utcnow(),
                )
            ),
        )
        self.session.commit()

        if claimed.rowcount == 0:
            # Another worker won the race. Not an error.
            return None
        return self.get(candidate)

    def mark_completed(
        self,
        document: Document,
        *,
        invoice: InvoiceDocument,
        timings: dict[str, int],
        page_count: int,
    ) -> Document:
        document.status = DocumentStatus.COMPLETED
        document.timings = dict(timings)
        document.page_count = page_count
        document.finished_at = utcnow()
        document.error_code = None
        document.error_message = None

        payload = invoice.model_dump(mode="json")
        if document.extraction is None:
            document.extraction = Extraction(
                id=str(ULID()),
                document_id=document.id,
                payload=payload,
                ocr_provider=invoice.ocr_provider,
                pipeline_version=invoice.pipeline_version,
            )
        else:
            document.extraction.payload = payload
            document.extraction.ocr_provider = invoice.ocr_provider
            document.extraction.pipeline_version = invoice.pipeline_version

        self.session.flush()
        return document

    def mark_failed(self, document: Document, *, code: str, message: str) -> Document:
        document.status = DocumentStatus.FAILED
        document.error_code = code
        document.error_message = message
        document.finished_at = utcnow()
        self.session.flush()
        return document

    def reset_stale_processing(self, *, older_than: datetime) -> int:
        """Return documents stuck in ``processing`` to ``pending``.

        A worker killed mid-job leaves its row claimed forever. Run at worker
        start, so a restart recovers rather than silently losing the document.
        """
        result = cast(
            "CursorResult[Any]",
            self.session.execute(
                update(Document)
                .where(
                    Document.status == DocumentStatus.PROCESSING,
                    Document.started_at < older_than,
                )
                .values(status=DocumentStatus.PENDING, started_at=None, updated_at=utcnow())
            ),
        )
        return int(result.rowcount)

    # -- review ------------------------------------------------------------

    def record_correction(
        self, document: Document, *, field_path: str, old_value: str | None, new_value: str | None
    ) -> Correction:
        correction = Correction(
            id=str(ULID()),
            document_id=document.id,
            field_path=field_path,
            old_value=old_value,
            new_value=new_value,
        )
        self.session.add(correction)
        self.session.flush()
        return correction

    def set_review_status(self, document: Document, status: ReviewStatus) -> Document:
        document.review_status = status
        document.updated_at = utcnow()
        self.session.flush()
        return document

    def update_extraction_payload(self, document: Document, payload: dict[str, Any]) -> None:
        if document.extraction is None:
            raise ValueError(f"document {document.id} has no extraction to update")
        document.extraction.payload = payload
        # SQLAlchemy does not track in-place mutation of a JSON column, so the
        # attribute is reassigned above rather than mutated; flag_modified would
        # be the alternative and is easier to forget.
        self.session.flush()
