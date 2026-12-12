"""Internal bearer-key authentication for the OpenAI-compatible endpoints.

Only Open WebUI holds `ESTIMATOR_API_KEY` (DEVELOPER_PLAN §7.1). The comparison is
constant-time so response timing reveals nothing about the key.
"""

import hmac

from fastapi import Request

from estimator.api.errors import OpenAIError
from estimator.settings import Settings


async def require_api_key(request: Request) -> None:
    settings: Settings = request.app.state.settings
    expected = settings.api_key.get_secret_value().encode()
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    supplied = token.strip().encode() if scheme.lower() == "bearer" else b""
    # compare_digest runs even when the header is missing, keeping timing uniform.
    if not hmac.compare_digest(supplied, expected) or not supplied:
        raise OpenAIError(
            401,
            "Invalid or missing API key.",
            type_="authentication_error",
            code="invalid_api_key",
            headers={"WWW-Authenticate": "Bearer"},
        )
