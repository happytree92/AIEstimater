"""Placeholder: the package skeleton from DEVELOPER_PLAN §5.1 is importable."""

import importlib

import pytest

SUBPACKAGES = [
    "api",
    "db",
    "engine",
    "ingest",
    "jobs",
    "observability",
    "orchestrator",
    "tools",
]


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_imports(name: str) -> None:
    module = importlib.import_module(f"estimator.{name}")
    assert module.__doc__, f"estimator.{name} should say what it is for"
