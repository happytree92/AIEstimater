"""Errors in the OpenAI response format, so OpenAI-compatible clients can show them."""

from typing import cast

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class OpenAIError(Exception):
    """An error returned as `{"error": {"message", "type", "param", "code"}}`."""

    def __init__(
        self,
        status_code: int,
        message: str,
        *,
        type_: str = "invalid_request_error",
        code: str | None = None,
        param: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.type = type_
        self.code = code
        self.param = param
        self.headers = headers

    def body(self) -> dict[str, dict[str, str | None]]:
        return {
            "error": {
                "message": self.message,
                "type": self.type,
                "param": self.param,
                "code": self.code,
            }
        }


async def _openai_error_handler(_: Request, exc: Exception) -> JSONResponse:
    error = cast(OpenAIError, exc)  # Starlette dispatches only OpenAIError here
    return JSONResponse(status_code=error.status_code, content=error.body(), headers=error.headers)


async def _validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    validation_error = cast(RequestValidationError, exc)  # dispatched by type
    if request.url.path.startswith("/workspace/"):
        # Framework error objects contain submitted values. Return field names only.
        errors = validation_error.errors()
        location = ".".join(str(key) for key in errors[0]["loc"][1:]) if errors else ""
        detail = "Check the submitted fields."
        if location and all(
            part.isidentifier() or part.isdecimal() for part in location.split(".")
        ):
            detail = f"Check {location.replace('_', ' ')}."
        return JSONResponse(status_code=422, content={"detail": detail})
    if not request.url.path.startswith("/v1/"):
        # FastAPI's own handler JSON-encodes the errors, including exception objects
        # that a validator's ValueError leaves in "ctx".
        return await request_validation_exception_handler(request, validation_error)
    errors = validation_error.errors()
    # Name the first offending field, but never echo submitted values back.
    first = errors[0] if errors else {}
    location = ".".join(str(part) for part in first.get("loc", ()) if part != "body")
    message = f"Invalid request: {first.get('msg', 'validation failed')}"
    error = OpenAIError(400, message, param=location or None, code="invalid_request")
    return JSONResponse(status_code=400, content=error.body())


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(OpenAIError, _openai_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
