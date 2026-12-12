"""Replay recorded Open WebUI requests against the API (DEVELOPER_PLAN §7.1).

The fixtures in fixtures/ were recorded from the Open WebUI version named in
fixtures/meta.json. Re-record them whenever that version changes; the guard test
below fails if compose.yaml pins a different version.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from estimator.orchestrator.profiles import ProfileRegistry
from tests.conftest import REPO_ROOT, TEST_API_KEY, FakeLlm, final, make_app, make_services

FIXTURES = Path(__file__).parent / "fixtures"
META = json.loads((FIXTURES / "meta.json").read_text())
REQUESTS = sorted(p for p in FIXTURES.glob("*.json") if p.name != "meta.json")
CHAT_REQUESTS = [p for p in REQUESTS if json.loads(p.read_text())["path"].endswith("/completions")]


def load(path: Path) -> dict[str, Any]:
    fixture: dict[str, Any] = json.loads(path.read_text())
    return fixture


def replay(client: TestClient, fixture: dict[str, Any]) -> Any:
    headers = {k: v for k, v in fixture["headers"].items() if k != "authorization"}
    headers["authorization"] = f"Bearer {TEST_API_KEY}"
    return client.request(fixture["method"], fixture["path"], json=fixture["body"], headers=headers)


def test_fixtures_match_the_pinned_open_webui_version() -> None:
    compose = (REPO_ROOT / "compose.yaml").read_text()
    pinned = re.search(r"open-webui/open-webui:v([0-9.]+)@sha256:", compose)
    assert pinned is not None
    assert pinned.group(1) == META["open_webui_version"], (
        "compose.yaml pins a different Open WebUI version: re-record tests/contract/fixtures"
    )


def test_every_kind_of_request_was_recorded() -> None:
    names = {p.stem for p in REQUESTS}
    assert {"models", "chat", "chat-stream", "task-title", "task-tags", "task-follow-ups"} <= names


@pytest.mark.parametrize("path", REQUESTS, ids=lambda p: p.stem)
def test_fixtures_hold_no_secrets_or_personal_data(path: Path) -> None:
    fixture = load(path)
    headers = fixture["headers"]
    assert headers.get("authorization") == "Bearer <redacted>"
    for name in ("x-openwebui-user-email", "x-openwebui-user-name"):
        assert headers.get(name, "<redacted>") == "<redacted>"
    assert "@" not in json.dumps(fixture["body"]), "no email addresses in recorded bodies"


def test_models_request() -> None:
    response = replay(TestClient(make_app()), load(FIXTURES / "models.json"))
    assert response.status_code == 200
    assert {m["id"] for m in response.json()["data"]} == {"estimator", "estimator-tasks"}


@pytest.mark.parametrize("path", CHAT_REQUESTS, ids=lambda p: p.stem)
def test_chat_requests_are_accepted_and_converted(path: Path) -> None:
    fixture = load(path)
    body = fixture["body"]
    llm = FakeLlm()
    services = make_services(llm)
    response = replay(TestClient(make_app(services)), fixture)

    assert response.status_code == 200
    if body.get("stream"):
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.text.rstrip().endswith("data: [DONE]")
    else:
        assert response.json()["choices"][0]["message"]["role"] == "assistant"

    (sent,) = llm.requests
    profile = ProfileRegistry.load(REPO_ROOT).profiles[body["model"]]
    assert sent.model == profile.spec.model
    assert sent.system == profile.system_prompt_text, "the server's prompt, never the client's"
    assert sent.max_tokens == profile.spec.max_tokens, "client max_tokens is ignored"
    expected = [
        {"role": m["role"], "content": m["content"].strip()}
        for m in body["messages"]
        if m["role"] in ("user", "assistant") and isinstance(m["content"], str)
    ]
    assert sent.messages == expected


@pytest.mark.parametrize("path", [p for p in CHAT_REQUESTS if p.stem.startswith("task-")])
def test_background_tasks_go_to_the_tasks_profile(path: Path) -> None:
    body = load(path)["body"]
    assert body["model"] == "estimator-tasks", "set SYSTEM_MODEL_EXTERNAL=estimator-tasks"
    assert body["messages"][0]["content"].startswith("### Task:")


# Replies with currency amounts, split mid-number, for each recorded task request.
TASK_REPLIES = {
    "task-title": ['{"title": "Office repaint, about $1,', '200"}'],
    "task-tags": ['{"tags": ["Business", "Painting", "Budget of USD 5', '00"]}'],
    "task-follow-ups": [
        '{"follow_ups": ["What does a budget of $2,000 cover?", ',
        '"Should the ceilings get 2 coats?"]}',
    ],
}
TASK_KEYS = {"task-title": "title", "task-tags": "tags", "task-follow-ups": "follow_ups"}


@pytest.mark.parametrize("name", sorted(TASK_REPLIES))
def test_guarded_task_replies_are_still_the_json_open_webui_expects(name: str) -> None:
    # The numbers guard (ADR-0022) must not break the JSON that Open WebUI parses for
    # titles, tags and follow-ups, and must still remove the amounts.
    llm = FakeLlm([*TASK_REPLIES[name], final()])
    response = replay(TestClient(make_app(make_services(llm))), load(FIXTURES / f"{name}.json"))

    assert response.status_code == 200
    content = response.json()["choices"][0]["message"]["content"]
    parsed = json.loads(content)
    assert isinstance(parsed, dict)
    assert set(parsed) == {TASK_KEYS[name]}
    assert not re.search(r"[0-9]", content), "every number in a money block is removed"
    assert "[number removed]" in content
