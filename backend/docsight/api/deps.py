"""Dependency wiring for the API.

Shared resources — the engine, the session factory, the storage root and the OCR
provider — are built once during the lifespan and held on ``app.state``. Building
them per request would reopen the database on every call and, for a real OCR
provider, reconstruct a model that takes tens of seconds to load.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from docsight.config import Settings
from docsight.db import DocumentRepository
from docsight.ingest import DocumentStorage
from docsight.ocr.base import OcrProvider


@dataclass
class AppResources:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    storage: DocumentStorage
    provider: OcrProvider


def get_resources(request: Request) -> AppResources:
    resources: AppResources = request.app.state.resources
    return resources


def get_settings_dep(request: Request) -> Settings:
    return get_resources(request).settings


def get_storage(request: Request) -> DocumentStorage:
    return get_resources(request).storage


def get_session(request: Request) -> Iterator[Session]:
    """A per-request session, committed on success and rolled back on failure."""
    factory = get_resources(request).session_factory
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_repository(session: Session = Depends(get_session)) -> DocumentRepository:
    return DocumentRepository(session)
