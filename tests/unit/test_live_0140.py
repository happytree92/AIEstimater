"""Words from the live test of 0.14.0. Invented data only."""

import pytest

from estimator.tools.agreed import called, doubt, fit_answer
from estimator.tools.owner_words import message_of
from estimator.tools.shop_words import is_parts_only, names_another_car
from estimator.workspace.vehicle import Car

LINES = {"L1": called("Thermostat with seal"), "L2": called("Premixed coolant")}


@pytest.mark.parametrize(
    "message",
    [
        "skip the coolant. the thermostat fits",
        "the thermostat fits, 1.5 hours",
    ],
)
def test_a_fit_beside_other_news(message: str) -> None:
    said = fit_answer(message, LINES, {*LINES})
    assert said is not None
    assert said.fits == {"L1"}


@pytest.mark.parametrize(
    "message",
    [
        "the thermostat fits, but not the coolant",
        "the thermostat fits if it's the 1.5",
        "does it fit? the thermostat fits",
        "the thermostat fits, I think",
        "the thermostat fits. wait, check the seal",
        "I hope the thermostat fits",
    ],
)
def test_a_fit_in_doubt(message: str) -> None:
    assert fit_answer(message, LINES, {*LINES}) is None


@pytest.mark.parametrize(
    ("message", "shown"),
    [
        (
            "kit runs me 285, flywheel's 320 to the customer, figure 9 hours",
            ["kit runs me 285", "flywheel's 320 to the customer", "figure 9 hours"],
        ),
        ("kit is 450 if it's new, 9 hours", [None, "kit is 450 if it's new, 9 hours"]),
        ("make it 10 hours", ["make it 10 hours"]),
    ],
)
def test_a_line_shows_the_words_about_its_own_number(message: str, shown: list[str | None]) -> None:
    read = message_of(message)
    for at, words in enumerate(shown):
        if words is not None:
            assert read.statement(at) == words
    assert "if it's new" in message_of("kit is 450 if it's new, 9 hours").statement(0)


def test_an_old_job_without_a_vehicle() -> None:
    ranger = Car(year=2012, make="Ford", model="Ranger", engine="4.0")
    assert names_another_car("Mustang Clutch Job", ranger)
    assert not names_another_car("Ranger clutch", ranger)
    assert not names_another_car("Clutch job", ranger)
    assert not names_another_car("Water pump, rear seal", ranger)


@pytest.mark.parametrize(
    "message", ["parts only", "just the parts", "no labor", "he's installing it"]
)
def test_parts_only(message: str) -> None:
    assert is_parts_only(message)


@pytest.mark.parametrize(
    "message",
    [
        "just the parts and labor",
        "4 spark plugs",
        "looks good",
        "he's doing a track build, clutch kit 450",
        "they're putting a cam in it",
    ],
)
def test_not_parts_only(message: str) -> None:
    assert not is_parts_only(message)


def test_a_yes_may_say_that_the_quote_is_parts_only() -> None:
    for words in ("Parts only, looks good", "looks good, just the parts", "yes, no labor"):
        assert doubt(words, words, parts_only=True) is None
        assert doubt(words, words) is not None  # there is labor, so this asks for a change
