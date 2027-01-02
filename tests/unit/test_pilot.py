"""Deployment contract for the standalone workspace pilot."""

import json
import re
from functools import reduce
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
VERSION = json.loads((ROOT / ".release-please-manifest.json").read_text())["."]


def test_pilot_starts_locally_without_research() -> None:
    stack = yaml.safe_load((ROOT / "compose.pilot.yaml").read_text())
    services = stack["services"]
    assert set(services) == {"api", "migrate", "postgres"}
    assert stack["networks"]["database"]["internal"]
    for name in ("postgres", "migrate"):
        assert services[name]["networks"] == ["database"]
        assert "ports" not in services[name]
    api = services["api"]
    assert api["ports"] == ["127.0.0.1:${PILOT_PORT:-8010}:8000"]
    assert api["environment"]["ESTIMATOR_ENV"] == "prod"
    assert api["environment"]["ESTIMATOR_LOCAL_ONLY"] == "true"
    assert "ANTHROPIC_API_KEY" not in api["environment"]
    assert "estimator_app:" in api["environment"]["ESTIMATOR_DATABASE_URL"]
    assert api["depends_on"]["migrate"]["condition"] == "service_completed_successfully"
    assert "/readyz" in api["healthcheck"]["test"][-1]
    overlay = yaml.safe_load((ROOT / "compose.research.yaml").read_text())
    research = overlay["services"]["api"]["environment"]
    assert research["ESTIMATOR_LOCAL_ONLY"] == "false"
    assert research["ANTHROPIC_API_KEY"].startswith("${PILOT_PROVIDER_KEY:?")


def test_chat_window_joins_the_pilot() -> None:
    chat = yaml.safe_load((ROOT / "compose.chat.yaml").read_text())
    assert set(chat["services"]) == {"open-webui"}, "either provider's file can go with it"
    webui = chat["services"]["open-webui"]
    openai = yaml.safe_load((ROOT / "compose.openai.yaml").read_text())
    settings = openai["services"]["api"]["environment"]
    assert settings["ESTIMATOR_LOCAL_ONLY"] == "false"
    assert settings["ESTIMATOR_OPENAI_KEY"].startswith("${PILOT_OPENAI_KEY:?")
    assert settings["ESTIMATOR_OPENAI_MODEL"].startswith("${PILOT_OPENAI_MODEL:?")
    assert webui["ports"] == ["127.0.0.1:${PILOT_CHAT_PORT:-3000}:8080"]
    assert webui["networks"] == ["gateway"], "the chat has no route to the database"

    dev = yaml.safe_load((ROOT / "compose.yaml").read_text())["services"]["open-webui"]
    assert webui["image"] == dev["image"]
    own = {"WEBUI_SECRET_KEY", "WEBUI_URL", "OPENAI_API_BASE_URLS", "OPENAI_API_KEYS"}
    shared = {k: v for k, v in webui["environment"].items() if k not in own}
    assert shared == {
        k: v for k, v in dev["environment"].items() if k not in own | {"DATABASE_URL"}
    }
    names = (ROOT / "scripts/pilot-init.sh").read_text()
    for value in (
        webui["environment"]["WEBUI_SECRET_KEY"],
        webui["environment"]["OPENAI_API_KEYS"],
    ):
        assert value.removeprefix("${PILOT_").split(":")[0] in names


def test_first_start_uses_pilot_services_with_published_images() -> None:
    expected = yaml.safe_load((ROOT / "compose.pilot.yaml").read_text())
    del expected["services"]["migrate"]["build"]
    for name in ("migrate", "api"):
        expected["services"][name]["image"] = (
            f"ghcr.io/happytree92/estimator:{VERSION}@"
            "${PILOT_DIGEST:?run scripts/prebuilt.sh --first-start}"
        )
    assert yaml.safe_load((ROOT / "compose.first-start.yaml").read_text()) == expected


def merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    """Merge two Compose files the way `docker compose -f base -f overlay` does.

    Mappings merge key by key and the later file wins. Compose joins some lists and replaces
    others, so a list that both files set stops here instead of being merged by a guess.
    """
    merged = dict(base)
    for key, value in overlay.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = merge(merged[key], value)
        else:
            assert not (key in merged and isinstance(value, list)), f"two files set the list {key}"
            merged[key] = value
    return merged


def test_portainer_stack_is_the_three_files_merged() -> None:
    parts = ("compose.first-start.yaml", "compose.openai.yaml", "compose.chat.yaml")
    expected = reduce(merge, (yaml.safe_load((ROOT / part).read_text()) for part in parts))
    del expected["name"]  # Portainer names the stack
    assert yaml.safe_load((ROOT / "compose.portainer.yaml").read_text()) == expected


def test_portainer_page_lists_every_setting_the_stack_needs() -> None:
    needed = set(re.findall(r"\$\{(PILOT_\w+):\?", (ROOT / "compose.portainer.yaml").read_text()))
    page = (ROOT / "docs/portainer.md").read_text()
    assert set(re.findall(r"^\s*(PILOT_\w+)=", page, flags=re.MULTILINE)) == needed


def test_release_updates_every_first_start_version() -> None:
    """`prebuilt.sh --first-start` refuses a stack whose version differs from the tag."""
    config = json.loads((ROOT / "release-please-config.json").read_text())
    managed = {f["path"] for f in config["packages"]["."]["extra-files"] if f["type"] == "generic"}
    assert managed == {"compose.first-start.yaml", "compose.portainer.yaml", "docs/pilot.md"}
    for name in ("compose.first-start.yaml", "compose.portainer.yaml"):
        stack = (ROOT / name).read_text().splitlines()
        images = [line for line in stack if "happytree92/estimator:" in line]
        assert len(images) == 2, name
        assert all(line.endswith("# x-release-please-version") for line in images), name
    guide = (ROOT / "docs/pilot.md").read_text()
    block = guide.split("x-release-please-start-version")[1].split("x-release-please-end")[0]
    assert re.findall(r"--branch v(\S+)", guide) == [VERSION]
    assert f"--branch v{VERSION} " in block


def test_opening_cart_links_can_be_switched_off_everywhere() -> None:
    switches = {
        "compose.yaml": ("estimator-api", "${ESTIMATOR_OPEN_CART_LINKS:-true}"),
        "compose.pilot.yaml": ("api", "${PILOT_OPEN_CART_LINKS:-true}"),
        "compose.first-start.yaml": ("api", "${PILOT_OPEN_CART_LINKS:-true}"),
        "compose.portainer.yaml": ("api", "${PILOT_OPEN_CART_LINKS:-true}"),
    }
    for name, (service, value) in switches.items():
        api = yaml.safe_load((ROOT / name).read_text())["services"][service]
        assert api["environment"]["ESTIMATOR_OPEN_CART_LINKS"] == value, name
    assert "ESTIMATOR_OPEN_CART_LINKS=true" in (ROOT / ".env.example").read_text()


def test_ai_messages_are_deleted_after_90_days_everywhere() -> None:
    for name in ("compose.yaml", "compose.pilot.yaml", "compose.first-start.yaml"):
        assert "_KEEP_AI_MESSAGES_DAYS:-90}" in (ROOT / name).read_text(), name
    assert "_KEEP_AI_MESSAGES_DAYS:-90}" in (ROOT / "compose.portainer.yaml").read_text()
    assert "ESTIMATOR_KEEP_AI_MESSAGES_DAYS=90" in (ROOT / ".env.example").read_text()


def test_every_stack_can_say_where_the_workspace_is() -> None:
    for name in (
        "compose.yaml",
        "compose.pilot.yaml",
        "compose.first-start.yaml",
        "compose.portainer.yaml",
    ):
        assert "_WORKSPACE_URL:-http://localhost:8010}" in (ROOT / name).read_text(), name
