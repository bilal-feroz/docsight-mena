"""Persistence layer.

SQLite for v0.1, kept Postgres-portable by construction (ADR-0007).
"""

from docsight.db.models import Base, Correction, Document, Extraction, utcnow
from docsight.db.repository import DocumentRepository
from docsight.db.session import (
    create_all,
    create_db_engine,
    create_session_factory,
    session_scope,
)

__all__ = [
    "Base",
    "Correction",
    "Document",
    "DocumentRepository",
    "Extraction",
    "create_all",
    "create_db_engine",
    "create_session_factory",
    "session_scope",
    "utcnow",
]
