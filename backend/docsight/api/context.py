"""Per-request context.

The request id is held in a ``ContextVar`` rather than passed down through every
call, so any layer — including exception handlers that never see the request
object — can stamp the same id on its output. That is what lets an operator join
a client-facing error to the log lines that explain it.
"""

from __future__ import annotations

from contextvars import ContextVar

REQUEST_ID_HEADER = "X-Request-ID"

_request_id: ContextVar[str] = ContextVar("request_id", default="-")


def set_request_id(value: str) -> None:
    _request_id.set(value)


def current_request_id() -> str:
    return _request_id.get()
