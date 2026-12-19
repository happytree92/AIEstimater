"""Conversation-only relevance checks and a closed vocabulary for OpenAI tools."""

import re
from collections.abc import Sequence
from typing import Any

from estimator.workspace.history import work_terms

# Send fixed descriptions only. Never interpolate database text, even after redaction.
_COMPONENTS = (
    "engine oil",
    "motor oil",
    "oil filter",
    "oil change",
    "drain plug",
    "drain washer",
    "air filter",
    "fuel filter",
    "spark plug",
    "ignition coil",
    "fuel pump",
    "injector",
    "brake pad",
    "brake rotor",
    "brake fluid",
    "brake hose",
    "clutch",
    "flywheel",
    "release bearing",
    "pilot bearing",
    "driveshaft",
    "gearbox",
    "differential",
    "turbo",
    "wastegate",
    "intercooler",
    "radiator",
    "coolant",
    "thermostat",
    "water pump",
    "timing belt",
    "serpentine belt",
    "oil cooler",
    "exhaust",
    "intake",
    "alignment",
    "calibration",
    "pressure test",
    "road test",
)
_PATTERNS = {
    name: re.compile(r"\b" + name.replace(" ", r"[\s-]+") + r"s?\b", re.I) for name in _COMPONENTS
}


def components(text: str) -> set[str]:
    return {name for name, pattern in _PATTERNS.items() if pattern.search(text)}


def vehicle_overlap(vehicle: str, label: str) -> bool:
    """Require a model hint for specific vehicles. A shared year alone is insufficient."""

    def words(value: str) -> list[str]:
        return re.findall(r"[a-z0-9]+", re.sub(r"(?<=[a-z])-(?=\d)", "", value.lower()))

    terms = words(vehicle)
    target = words(label)
    years = {v for v in terms if re.fullmatch(r"(19|20)\d\d", v)}
    if years and any(re.fullmatch(r"(19|20)\d\d", v) for v in target) and years.isdisjoint(target):
        return False
    if not years:
        return not any(
            any(c.isdigit() for c in word) and word not in target
            for word in terms
            if word.isalnum() and not word.isdigit()
        )
    names = [v for v in terms if v not in years and not v.isdigit()]
    return not names or names[min(1, len(names) - 1)] in target


def relevant(scope: str, description: str) -> bool:
    wanted = components(scope)
    found = components(description)
    if "oil change" in wanted:
        if re.search(
            r"\b(?:gear|transmission|differential|hydraulic|compressor) oil\b|"
            r"\b(?:mount|adapter|housing|clamp|cooler|gasket|hose)\b",
            description,
            re.I,
        ) and not (found & (wanted - {"oil change"})):
            return False
        wanted.update(("engine oil", "motor oil", "oil filter", "drain plug", "drain washer"))
        if found - wanted:
            return False
    if wanted:
        return bool(wanted & found)
    return bool(
        (
            work_terms(scope)
            - {"change", "filter", "review", "planned", "suggest", "item", "missing"}
        )
        & work_terms(description)
    )


def project(result: dict[str, Any], tools: Sequence[str]) -> dict[str, list[str]]:
    """Return components by source without counts, identifiers, prices or free text."""
    sources = {
        "inventory": [row["description"] for row in result["catalogue"]],
        "history": [line for row in result["comparisons"] for line in row["components"]],
    }
    return {
        tool: sorted({name for line in sources[tool] for name in components(line)})
        for tool in tools
    }
