"""Deployment contract for the standalone workspace pilot."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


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


def test_first_start_uses_pilot_services_with_published_images() -> None:
    expected = yaml.safe_load((ROOT / "compose.pilot.yaml").read_text())
    del expected["services"]["migrate"]["build"]
    for name in ("migrate", "api"):
        expected["services"][name]["image"] = (
            "ghcr.io/happytree92/estimator:0.7.0@"
            "${PILOT_DIGEST:?run scripts/prebuilt.sh --first-start}"
        )
    assert yaml.safe_load((ROOT / "compose.first-start.yaml").read_text()) == expected
