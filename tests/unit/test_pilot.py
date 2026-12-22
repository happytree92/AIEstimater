"""Deployment contract for the standalone workspace pilot."""

import json
import re
from pathlib import Path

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


def test_release_updates_every_first_start_version() -> None:
    """`prebuilt.sh --first-start` refuses a stack whose version differs from the tag."""
    config = json.loads((ROOT / "release-please-config.json").read_text())
    managed = {f["path"] for f in config["packages"]["."]["extra-files"] if f["type"] == "generic"}
    assert managed == {"compose.first-start.yaml", "docs/pilot.md"}
    stack = (ROOT / "compose.first-start.yaml").read_text().splitlines()
    images = [line for line in stack if "happytree92/estimator:" in line]
    assert len(images) == 2
    assert all(line.endswith("# x-release-please-version") for line in images)
    guide = (ROOT / "docs/pilot.md").read_text()
    block = guide.split("x-release-please-start-version")[1].split("x-release-please-end")[0]
    assert re.findall(r"--branch v(\S+)", guide) == [VERSION]
    assert f"--branch v{VERSION} " in block
