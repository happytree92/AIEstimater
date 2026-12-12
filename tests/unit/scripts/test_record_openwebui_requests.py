"""The fixture recorder's naming (the proxy itself is exercised by recording)."""

import importlib.util
from pathlib import Path
from types import ModuleType

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "record_openwebui_requests.py"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("record_openwebui_requests", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fixture_names_describe_the_request() -> None:
    name = load_script()._fixture_name
    task = {"messages": [{"role": "user", "content": 'Reply as JSON: { "tags": [] }'}]}
    assert name(3, "/v1/chat/completions", task) == "003-v1-chat-completions-tags.json"
    chat = {"stream": True, "messages": [{"role": "user", "content": "Hi"}]}
    assert name(4, "/v1/chat/completions", chat) == "004-v1-chat-completions-stream.json"
    assert name(1, "/v1/models", None) == "001-v1-models.json"
    assert name(2, "/", None) == "002-root.json"
