"""Structured JSON logging to stdout (DEVELOPER_PLAN §2.3).

structlog renders every record, including those from the standard library and
Uvicorn, as one JSON object per line. Never log secrets, tokens or full prompt or
response bodies: those belong only in the `llm_calls` table.
"""

import logging
import sys
from typing import Any

import structlog
from structlog.tracebacks import ExceptionDictTransformer
from structlog.typing import EventDict, WrappedLogger

_SHARED_PROCESSORS: list[Any] = [
    structlog.contextvars.merge_contextvars,
    structlog.stdlib.add_log_level,
    structlog.stdlib.add_logger_name,
    structlog.processors.TimeStamper(fmt="iso", utc=True),
]
# Tracebacks as structured data, without each frame's local variables: those can hold
# request headers, keys or prompt text (structlog shows them by default).
_TRACEBACKS = structlog.processors.ExceptionRenderer(ExceptionDictTransformer(show_locals=False))
# Exception messages, notes and syntax-error text are dropped: they can quote input
# (a validation error repeats the value it rejected) or a provider's response. A crash
# report keeps the exception type and the frames (file, line, function).
_DROPPED_EXCEPTION_FIELDS = ("exc_value", "exc_notes", "syntax_error")


def _strip(stacks: list[dict[str, Any]]) -> None:
    for stack in stacks:
        for field in _DROPPED_EXCEPTION_FIELDS:
            stack.pop(field, None)
        for group in stack.get("exceptions") or ():  # members of an ExceptionGroup
            _strip(group)


def _drop_exception_messages(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    if isinstance(event_dict.get("exception"), list):
        _strip(event_dict["exception"])
    return event_dict


def configure_logging(level: str) -> None:
    """Route structlog and standard-library logging to stdout as JSON."""
    structlog.configure(
        processors=[*_SHARED_PROCESSORS, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=_SHARED_PROCESSORS,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            _TRACEBACKS,
            _drop_exception_messages,
            structlog.processors.JSONRenderer(),
        ],
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)

    # If a line can't be written, Python would print the error it was about, with its message.
    logging.raiseExceptions = False

    # Uvicorn installs its own handlers; send its records through ours instead.
    # Its access log is replaced by the request-log middleware.
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True
    access = logging.getLogger("uvicorn.access")
    access.handlers = []
    access.propagate = False

    # The HTTP client logs each address at INFO, and more at DEBUG. A cart's address opens the cart
    # for anyone who has it (ADR-0049).
    for name in ("httpx2", "httpcore2"):
        logging.getLogger(name).setLevel(max(root.level, logging.WARNING))


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.stdlib.get_logger(name)
    return logger
