"""Structured logging.

Hard rule enforced here: **document content never reaches the logs.** No OCR
text, no extracted field values, no filenames from the client. Logs carry
document ids, stage names, durations and error codes. This is a privacy
property of the system, so it is implemented as a processor that runs on every
event rather than left to caller discipline.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import MutableMapping
from typing import Any

import structlog
from structlog.typing import EventDict, WrappedLogger

from docsight.config import LogLevel

# Keys that must never be emitted. If a call site passes one, it is replaced
# rather than dropped silently, so the redaction is visible in the output.
_REDACTED_KEYS = frozenset(
    {
        "text",
        "ocr_text",
        "value",
        "normalized_value",
        "filename",
        "original_filename",
        "field_value",
        "content",
        "tokens",
    }
)

_REDACTION_PLACEHOLDER = "<redacted>"


def redact_content(
    _logger: WrappedLogger, _method: str, event_dict: EventDict
) -> MutableMapping[str, Any]:
    """Replace any document-content key with a placeholder.

    Defence in depth. Call sites are expected not to log content at all; this
    guarantees it even when someone forgets.
    """
    for key in _REDACTED_KEYS & event_dict.keys():
        event_dict[key] = _REDACTION_PLACEHOLDER
    return event_dict


def configure_logging(*, level: LogLevel = "INFO", json_output: bool = True) -> None:
    """Configure structlog and the stdlib root logger.

    Idempotent: safe to call from both the API and worker entry points.
    """
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, level),
        force=True,
    )

    shared_processors: list[structlog.typing.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        redact_content,
    ]

    renderer: structlog.typing.Processor = (
        structlog.processors.JSONRenderer()
        if json_output
        else structlog.dev.ConsoleRenderer(colors=False)
    )

    structlog.configure(
        processors=[*shared_processors, structlog.processors.format_exc_info, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(getattr(logging, level)),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a bound logger for a module."""
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
