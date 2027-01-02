"""Request logging: one structured log line per request, tagged with a request ID."""

import time
import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from estimator.observability.logging import get_logger
from estimator.workspace.exports import PDF_PATH

log = get_logger("estimator.request")

REQUEST_ID_HEADER = "X-Request-ID"
# Probes run every few seconds; log them only at debug level.
_QUIET_PATHS = frozenset({"/healthz", "/readyz"})
# Names a handler's `log_context` may not use: the crash report's own fields; the
# logger's parameters (`self`, `method_name` and `event` raise a TypeError); and fields
# structlog's processors own (`stack_info` would add a stack trace to the report).
_RESERVED_FIELDS = frozenset(
    [
        "event",
        "request_id",
        "method",
        "path",
        "route",
        "status",
        "duration_ms",
        "exc_type",
        "exc_info",
        "self",
        "method_name",
        "level",
        "logger",
        "timestamp",
        "exception",
        "stack_info",
        "stack",
    ]
)


def internal_error_body(request_id: str | None) -> dict[str, dict[str, str | None]]:
    """A generic 500 in the OpenAI error shape. Only the request ID, for support, is shown."""
    reference = f" Reference: {request_id}." if request_id else ""
    return {
        "error": {
            "message": f"Internal server error.{reference}",
            "type": "server_error",
            "param": None,
            "code": "internal_error",
        }
    }


def _log_context(request: Request) -> dict[str, object]:
    """The safe identifiers a handler added for the crash report.

    Only a dict is used, and only its string keys that clash with neither the report's
    own fields nor the logger's, so a mistake in a handler can't break the crash report
    or the 500.
    """
    context = getattr(request.state, "log_context", None)
    if not isinstance(context, dict):
        return {}
    return {k: v for k, v in context.items() if isinstance(k, str) and k not in _RESERVED_FIELDS}


def _path(request: Request) -> str:
    """The path for the log. The link to a PDF opens it, so the log gets only the start of it."""
    path = request.url.path
    return PDF_PATH + "\u2026" if path.startswith(PDF_PATH) else path


class RequestLogMiddleware(BaseHTTPMiddleware):
    """Log method, path, status and duration. Never bodies, headers or query strings.

    An unhandled exception becomes a crash report (`unhandled_error`): the request ID,
    method, path, matched route, status, duration, exception type and traceback
    (without frame locals), plus any safe identifiers a handler put in
    `request.state.log_context`. The client gets a generic 500 naming the request ID.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = uuid.uuid4().hex
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        request.state.request_id = request_id
        start = time.perf_counter()
        status = 500
        try:
            try:
                response = await call_next(request)
            except Exception as exc:
                # Handle it here, while request_id is still bound, so the traceback is
                # logged with it and the 500 still carries the X-Request-ID header.
                route = request.scope.get("route")
                log.exception(
                    "unhandled_error",
                    method=request.method,
                    path=_path(request),
                    route=getattr(route, "path", None),
                    status=500,
                    duration_ms=round((time.perf_counter() - start) * 1000, 1),
                    exc_type=type(exc).__name__,
                    **_log_context(request),
                )
                response = JSONResponse(internal_error_body(request_id), status_code=500)
            status = response.status_code
            response.headers[REQUEST_ID_HEADER] = request_id
            return response
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 1)
            fields = {
                "method": request.method,
                "path": _path(request),
                "status": status,
                "duration_ms": duration_ms,
            }
            if request.url.path in _QUIET_PATHS:
                log.debug("request", **fields)
            else:
                log.info("request", **fields)
            structlog.contextvars.clear_contextvars()
