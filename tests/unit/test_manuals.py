"""The shop's own manuals in the chat (ADR-0054). Invented pages."""

import pytest

from estimator.tools import manuals
from estimator.tools.manuals import Manual, find, fits, hide, sourced
from estimator.workspace.vehicle import Car

MUSTANG = Car(year=2015, make="Ford", model="Mustang GT", engine="5.0L")
BASE = "http://localhost:8010"
BOOK = Manual(
    7,
    "2015-2017 Mustang service manual",
    (
        "General information. Lift points and fluids. Engine oil capacity 8.0 quarts with filter.",
        "Clutch. Pressure plate bolts 46 ft-lb. Flywheel bolts: tighten to 18 ft-lb, then 90"
        " degrees. Use new flywheel bolts. Replace the pilot bearing. Labor 4.6 hours.",
    ),
)
SOURCE = (
    "([2015-2017 Mustang service manual, page 2](" + BASE + "/workspace/api/references/7#page=2))"
)


@pytest.mark.parametrize(
    ("said", "page"),
    [
        ("Torque the pressure plate bolts to 46 ft-lb (not checked).", 2),
        ("Torque the pressure plate bolts to 46 lb-ft (not checked).", 2),
        ("Flywheel bolts take 18 ft-lbs plus 90 degrees (not checked).", 2),
        ("The engine oil capacity is 8 quarts (not checked).", 1),
        ("The engine oil capacity is 8 qt on the 2015 Mustang 5.0L (not checked).", 1),
    ],
)
def test_a_number_that_a_manual_has_gets_its_source(said: str, page: int) -> None:
    shown = sourced(said, [BOOK], MUSTANG, BASE)
    assert shown == said.replace(
        "(not checked)", SOURCE.replace("page 2", f"page {page}").replace("=2", f"={page}")
    )


@pytest.mark.parametrize(
    "said",
    [
        "Torque the flywheel bolts to 46 ft-lb (not checked).",  # that is for the pressure plate
        "Torque the pressure plate bolts to 18 ft-lb (not checked).",
        "Torque the pressure plate bolts to 47 ft-lb (not checked).",
        "Torque the pressure plate bolts to 46 in-lb (not checked).",
        "Flywheel bolts take 18 ft-lb plus 80 degrees (not checked).",
        "There are 8 flywheel bolts at 18 ft-lb (not checked).",  # the 8 stands nowhere
        "It takes 46 ft-lb (not checked).",
        "The flywheel has 164 teeth (not checked).",
        "Front struts take 46 ft-lb (not checked).",
    ],
)
def test_any_other_number_stays_not_checked(said: str) -> None:
    assert sourced(said, [BOOK], MUSTANG, BASE) == said


def test_only_a_manual_for_this_vehicle_counts() -> None:
    said = "Torque the pressure plate bolts to 46 ft-lb (not checked)."
    for other in (
        Car(year=2012, make="Ford", model="Mustang GT"),
        Car(year=2015, make="Ford", model="F-150"),
        None,
    ):
        assert not fits(BOOK, other)
        assert sourced(said, [BOOK], other, BASE) == said
        assert find("pressure plate bolts", [BOOK], other) == []
    assert fits(
        Manual(1, "Shop book", ("For the F150 and others",)), Car(make="Ford", model="F-150")
    )


def test_half_a_name_is_not_the_model() -> None:
    page = ("See step 3 of the Grand Prix section",)
    assert not fits(Manual(1, "Notes", page), Car(make="BMW", model="3 Series"))
    assert not fits(Manual(1, "Notes", page), Car(make="Jeep", model="Grand Cherokee"))
    assert fits(Manual(1, "Grand Cherokee", ("",)), Car(make="Jeep", model="Grand Cherokee"))


def test_each_sentence_gets_its_own() -> None:
    text = "Flywheel bolts: 18 ft-lb (not checked).\nHead bolts: 30 ft-lb (not checked)."
    shown = sourced(text, [BOOK], MUSTANG, BASE)
    assert shown.splitlines()[0].endswith(SOURCE + ".")
    assert shown.splitlines()[1] == "Head bolts: 30 ft-lb (not checked)."


def test_it_finds_the_page_and_the_block_goes_out_again() -> None:
    hits = find("torque for the flywheel bolts", [BOOK], MUSTANG)
    assert [(hit.page, hit.manual.key) for hit in hits] == [(2, 7)]
    assert "18 ft-lb, then 90 degrees" in hits[0].excerpt
    assert find("timing chain tensioner", [BOOK], MUSTANG) == []
    assert find("what does it take", [BOOK], MUSTANG) == []

    block = manuals.block(hits, BASE)
    assert "references/7#page=2" in block
    for by_user in (False, True):
        left = hide(f"See below.\n\n{block}\n\nAnd more.", by_user=by_user)
        assert "18 ft-lb" not in left
        assert left.startswith("See below.")
        assert left.endswith("And more.")
    cut = block[: block.index("And") if "And" in block else -40]
    assert "18 ft-lb" not in hide("See below.\n\n" + cut, by_user=False)
    assert manuals.no_imitations(f"Yes.\n{manuals.START}\nReally.") == "Yes.\nReally."
