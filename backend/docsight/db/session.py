"""Database engine and session management."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from docsight.db.models import Base


def create_db_engine(url: str, *, echo: bool = False) -> Engine:
    """Build an engine with SQLite made safe for two processes.

    The API and the worker both open this database. SQLite's defaults are wrong
    for that: without WAL, a reader blocks the writer, and without a busy
    timeout a concurrent write fails immediately rather than waiting. Both
    pragmas are no-ops on Postgres, so the call site does not branch.
    """
    connect_args: dict[str, object] = {}
    if url.startswith("sqlite"):
        # Allow the connection to move between threads; FastAPI and the worker
        # each manage their own sessions.
        connect_args["check_same_thread"] = False

    engine = create_engine(url, echo=echo, connect_args=connect_args, future=True)

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection: object, _record: object) -> None:
            cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


def create_all(engine: Engine) -> None:
    """Create the schema directly.

    Used by tests and first-run bootstrap. Alembic owns schema evolution; this
    is the shortcut for an empty database, not a substitute for migrations.
    """
    Base.metadata.create_all(engine)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """A transactional scope that rolls back on failure."""
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
