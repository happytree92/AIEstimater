"""Tests for the app factory, health endpoints and request logging."""

import json

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from estimator.api.health import Readiness
from estimator.settings import Environment
from tests.conftest import make_app


def make_client(env: Environment = Environment.TEST) -> TestClient:
    return TestClient(make_app(env=env))


def test_healthz_is_ok() -> None:
    response = make_client().get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readyz_with_default_checks_is_ready() -> None:
    response = make_client().get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"profiles": "ok"}}


def test_readyz_reports_failures_and_errors() -> None:
    app = make_app()
    client = TestClient(app)
    readiness: Readiness = app.state.readiness

    async def ok() -> str | None:
        return None

    async def down() -> str | None:
        return "database unreachable"

    async def broken() -> str | None:
        raise RuntimeError("secret-looking detail")

    readiness.register("ok", ok)
    readiness.register("down", down)
    readiness.register("broken", broken)

    response = client.get("/readyz")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"] == {
        "profiles": "ok",
        "ok": "ok",
        "down": "database unreachable",
        "broken": "error: RuntimeError",
    }
    assert "secret-looking detail" not in response.text


def test_readiness_rejects_duplicate_names() -> None:
    async def ok() -> str | None:
        return None

    readiness = Readiness()
    readiness.register("db", ok)
    with pytest.raises(ValueError, match="already registered"):
        readiness.register("db", ok)


@pytest.mark.parametrize(
    ("env", "status"),
    [(Environment.DEV, 200), (Environment.TEST, 404), (Environment.PROD, 404)],
)
def test_docs_only_in_dev(env: Environment, status: int) -> None:
    client = make_client(env)
    assert client.get("/docs").status_code == status
    assert client.get("/openapi.json").status_code == status


def test_request_is_logged_as_json_with_request_id(capsys: pytest.CaptureFixture[str]) -> None:
    client = make_client()
    capsys.readouterr()

    response = client.get("/missing")

    assert response.status_code == 404
    request_id = response.headers["X-Request-ID"]
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    request_logs = [r for r in records if r.get("event") == "request"]
    assert request_logs == [
        {
            "event": "request",
            "method": "GET",
            "path": "/missing",
            "status": 404,
            "duration_ms": request_logs[0]["duration_ms"],
            "request_id": request_id,
            "level": "info",
            "logger": "estimator.request",
            "timestamp": request_logs[0]["timestamp"],
        }
    ]
    assert request_logs[0]["timestamp"].endswith("Z")


def test_probe_requests_are_not_logged_at_info(capsys: pytest.CaptureFixture[str]) -> None:
    client = make_client()
    capsys.readouterr()
    client.get("/healthz")
    assert '"event": "request"' not in capsys.readouterr().out


def test_lifespan_runs_without_a_close_hook() -> None:
    with TestClient(make_app()) as client:
        assert client.get("/healthz").status_code == 200


def test_unhandled_error_is_logged_with_request_id(capsys: pytest.CaptureFixture[str]) -> None:
    app = make_app()

    @app.get("/boom/{item}")
    async def boom(item: str) -> None:
        marker = "local-value-must-not-be-logged"
        raise RuntimeError("secret detail" + marker[:0] + item[:0])

    client = TestClient(app)
    capsys.readouterr()

    response = client.get("/boom/item-7")

    assert response.status_code == 500
    request_id = response.headers["X-Request-ID"]
    assert response.json() == {
        "error": {
            "message": f"Internal server error. Reference: {request_id}.",
            "type": "server_error",
            "param": None,
            "code": "internal_error",
        }
    }
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    errors = [r for r in records if r.get("event") == "unhandled_error"]
    assert len(errors) == 1
    crash = errors[0]
    assert crash["request_id"] == request_id
    assert crash["level"] == "error"
    assert (crash["method"], crash["path"], crash["route"]) == (
        "GET",
        "/boom/item-7",
        "/boom/{item}",
    )
    assert (crash["status"], crash["exc_type"]) == (500, "RuntimeError")
    assert isinstance(crash["duration_ms"], float)
    assert crash["exception"][0]["exc_type"] == "RuntimeError"
    assert "exc_value" not in crash["exception"][0]
    frames = errors[0]["exception"][0]["frames"]
    assert frames, "the traceback is logged"
    assert all("locals" not in frame for frame in frames), "frame locals can hold secrets"
    assert "secret detail" not in response.text
    assert "secret detail" not in json.dumps(records), "exception messages stay out of logs"
    requests = [r for r in records if r.get("event") == "request"]
    assert [(r["status"], r["request_id"]) for r in requests] == [(500, request_id)]


def test_crash_report_includes_the_handlers_log_context(capsys: pytest.CaptureFixture[str]) -> None:
    app = make_app()

    @app.get("/boom")
    async def boom(request: Request) -> None:
        request.state.log_context = {"profile_id": "example"}
        raise RuntimeError("boom")

    client = TestClient(app)
    capsys.readouterr()
    client.get("/boom")
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    (crash,) = [r for r in records if r.get("event") == "unhandled_error"]
    assert crash["profile_id"] == "example"


@pytest.mark.parametrize(
    "context",
    [
        {"method": "spoofed", "request_id": "spoofed", "event": "x", 1: "x", "profile_id": "p"},
        {"self": "x", "method_name": "x", "stack_info": True, "level": "x", "profile_id": "p"},
        ["not", "a", "dict"],
    ],
    ids=["clashing keys", "logger parameters", "not a dict"],
)
def test_a_bad_log_context_never_breaks_the_crash_report(
    context: object, capsys: pytest.CaptureFixture[str]
) -> None:
    app = make_app()

    @app.get("/boom")
    async def boom(request: Request) -> None:
        request.state.log_context = context
        raise RuntimeError("boom")

    client = TestClient(app, raise_server_exceptions=False)
    capsys.readouterr()
    response = client.get("/boom")
    assert response.status_code == 500
    request_id = response.headers["X-Request-ID"]
    assert response.json()["error"]["code"] == "internal_error"
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    (crash,) = [r for r in records if r.get("event") == "unhandled_error"]
    assert (crash["request_id"], crash["method"]) == (request_id, "GET")
    assert crash.get("profile_id") == ("p" if isinstance(context, dict) else None)
    assert crash["level"] == "error"
    assert "stack" not in crash
