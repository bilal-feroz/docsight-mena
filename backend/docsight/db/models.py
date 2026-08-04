"""Database models.

SQLite for v0.1, kept Postgres-portable by construction (ADR-0007): ULID string
primary keys generated in Python, JSON columns rather than TEXT plus manual
serialization, timezone-aware UTC timestamps, and no SQLite-specific SQL.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from docsight.schemas.enums import DocumentStatus, ReviewStatus


def utcnow() -> datetime:
    """Timezone-aware UTC now.

    SQLite has no native timestamp type, so awareness has to be enforced in the
    model layer or it silently degrades on the move to Postgres.
    """
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Document(Base):
    """An uploaded document and the state of its processing job.

    Job state lives on the document rather than in a separate queue table: at
    v0.1 volume there is exactly one job per document, and splitting them would
    add a join and a consistency problem for no benefit. The worker consumes
    this table through the ``JobQueue`` interface, so swapping in a real broker
    later touches one class (ADR-0004).
    """

    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(26), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), default=DocumentStatus.PENDING, index=True)
    review_status: Mapped[str] = mapped_column(String(16), default=ReviewStatus.NOT_REVIEWED)

    original_filename: Mapped[str] = mapped_column(String(512))
    media_type: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    page_count: Mapped[int] = mapped_column(Integer, default=0)

    timings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    extraction: Mapped[Extraction | None] = relationship(
        back_populates="document", cascade="all, delete-orphan", uselist=False
    )
    corrections: Mapped[list[Correction]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="Correction.created_at"
    )

    __table_args__ = (Index("ix_documents_status_created", "status", "created_at"),)


class Extraction(Base):
    """The structured result for a document."""

    __tablename__ = "extractions"

    id: Mapped[str] = mapped_column(String(26), primary_key=True)
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), unique=True, index=True
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    ocr_provider: Mapped[str] = mapped_column(String(32))
    pipeline_version: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    document: Mapped[Document] = relationship(back_populates="extraction")


class Correction(Base):
    """A human correction to one field.

    **Append-only.** An in-place update would discard the original prediction,
    and that history is the most honest quality signal the system can produce -
    "what did humans actually have to fix?" needs no labelled test set at all.
    """

    __tablename__ = "corrections"

    id: Mapped[str] = mapped_column(String(26), primary_key=True)
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    field_path: Mapped[str] = mapped_column(String(128))
    """Dotted path, e.g. ``line_items.0.unit_price``, so nested corrections need
    no separate table."""
    old_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    document: Mapped[Document] = relationship(back_populates="corrections")
