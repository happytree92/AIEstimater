"""Tests for bearer auth, OpenAI-format errors and GET /v1/models."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, field_validator

from estimator.api.errors import install_error_handlers
from tests.conftest import auth_headers, make_app, make_settings, write_profile


@pytest.fixture
def client() -> TestClient:
    return TestClient(make_app())


def test_lists_enabled_profiles_as_models(client: TestClient) -> None:
    response = client.get("/v1/models", headers=auth_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "list"
    assert [(m["id"], m["name"], m["object"]) for m in body["data"]] == [
        ("estimator", "Estimator", "model"),
        ("estimator-tasks", "Estimator (background tasks)", "model"),
    ]
    assert all(isinstance(m["created"], int) for m in body["data"])


def test_disabled_profiles_are_hidden(config_dir: Path) -> None:
    write_profile(config_dir, "hidden", enabled=False)
    client = TestClient(make_app(config_dir=config_dir))
    ids = [m["id"] for m in client.get("/v1/models", headers=auth_headers()).json()["data"]]
    assert ids == ["demo"]


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer wrong-key"},
        {"Authorization": "Basic " + "x" * 40},
        auth_headers("y" * 40),
    ],
)
def test_rejects_missing_or_wrong_key(client: TestClient, headers: dict[str, str]) -> None:
    response = client.get("/v1/models", headers=headers)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json() == {
        "error": {
            "message": "Invalid or missing API key.",
            "type": "authentication_error",
            "param": None,
            "code": "invalid_api_key",
        }
    }


def test_health_endpoints_need_no_key(client: TestClient) -> None:
    assert client.get("/healthz").status_code == 200
    ready = client.get("/readyz")
    assert ready.status_code == 200
    assert ready.json()["checks"] == {"profiles": "ok"}


def test_short_api_key_fails_without_echoing_it() -> None:
    with pytest.raises(ValueError, match="api_key") as excinfo:
        make_settings(api_key="too-short-secret")
    assert "too-short-secret" not in str(excinfo.value)


class _Body(BaseModel):
    count: int


class _CheckedBody(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


def _validation_app() -> TestClient:
    app = FastAPI()
    install_error_handlers(app)

    @app.post("/checked")
    async def checked(body: _CheckedBody) -> _CheckedBody:
        return body

    @app.post("/v1/echo")
    async def v1_echo(body: _Body) -> _Body:
        return body

    @app.post("/other")
    async def other(body: _Body) -> _Body:
        return body

    return TestClient(app)


def test_validation_errors_use_openai_format_under_v1() -> None:
    response = _validation_app().post("/v1/echo", json={"count": "not-a-number"})
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert error["code"] == "invalid_request"
    assert error["param"] == "count"
    assert "not-a-number" not in response.text, "submitted values must not be echoed"


def test_validation_errors_elsewhere_keep_fastapi_format() -> None:
    response = _validation_app().post("/other", json={})
    assert response.status_code == 422
    assert "detail" in response.json()


def test_validator_errors_elsewhere_are_json_encoded() -> None:
    # A field_validator's ValueError puts the exception object in the error's ctx.
    response = _validation_app().post("/checked", json={"name": " "})
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"] == "Value error, must not be blank"
