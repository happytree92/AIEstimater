"""Several labor lines, each with its own hours (change 3.2, ADR-0050). Invented data only."""

import pytest

from estimator.tools.owner_words import RefusedError, clash, read
from estimator.workspace.documents import Entry

NAMES = {
    "L1": ("labour", "Remove and reinstall engine"),
    "L2": ("labour", "Assemble engine"),
    "L3": ("part", "Head gasket set"),
    "L4": ("service", "Machine shop"),
}
LINES = [
    Entry.model_validate({"line_id": key, "kind": kind, "description": name, "taxable": True})
    for key, (kind, name) in NAMES.items()
]
JOB = "Rebuild the engine on a 2010 Outback, 18 hours out and in, 14 to assemble"


def takes(words: str, said: str, lines: list[Entry] | None = None) -> dict[str, str]:
    """The labor lines that the AI could put these hours on."""
    every = lines or LINES
    found = {}
    for line in (one for one in every if one.kind == "labour"):
        try:
            number = read(words, [said], line.description, since=0)
        except RefusedError:
            continue
        if clash(number, "hours", line, [one for one in every if one is not line]) is None:
            found[line.line_id] = f"{number.value:f}"
    return found


@pytest.mark.parametrize(
    ("said", "words", "line", "hours"),
    [
        (JOB, "18 hours out and in", "L1", "18"),
        (JOB, "14 to assemble", "L2", "14"),
        ("18 hours to pull the engine, 14 to assemble it", "18 hours to pull", "L1", "18"),
        ("18 hours to pull the engine, 14 to assemble it", "14 to assemble it", "L2", "14"),
        ("engine removal 18 hours, engine assembly 14 hours", "removal 18 hours", "L1", "18"),
        ("engine removal 18 hours, engine assembly 14 hours", "assembly 14 hours", "L2", "14"),
        ("make the assembly 15 hours", "", "L2", "15"),
        ("assembly 15 hours", "", "L2", "15"),
        ("15 to assemble", "", "L2", "15"),
        ("18 out and in", "", "L1", "18"),
        ("20 hours to pull it", "", "L1", "20"),
        ("pulling it takes 20 hours", "", "L1", "20"),
        ("6 hours to reinstall", "", "L1", "6"),
    ],
)
def test_the_kind_of_work_says_which_line_it_is(
    said: str, words: str, line: str, hours: str
) -> None:
    assert takes(words or said, said) == {line: hours}


@pytest.mark.parametrize("said", ["engine 18 hours", "the engine is 18 hours"])
def test_what_fits_both_is_asked_about(said: str) -> None:
    assert takes(said, said) == {}


def test_two_lines_with_the_same_work_are_told_apart_by_their_name() -> None:
    two = [
        LINES[0],
        LINES[0].model_copy(update={"line_id": "L9", "description": "Remove transmission"}),
    ]
    assert takes("transmission out 4 hours", "transmission out 4 hours", two) == {"L9": "4"}
    assert takes("engine out 9 hours", "engine out 9 hours", two) == {"L1": "9"}


def test_a_single_labor_line_takes_hours_as_before() -> None:
    assert takes("assembly 15 hours", "assembly 15 hours", [LINES[0], LINES[2]]) == {"L1": "15"}
