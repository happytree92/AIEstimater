"""Numbers that are no price and no time of their own, or only a part of one. Invented messages."""

import pytest

from estimator.tools.owner_words import RefusedError, clash, read
from tests.unit.test_owner_words_shop import BRAKE_WORK, KINDS, PUMP, QUOTE, ROTORS, taken

CHANGES = [
    *("a $50 discount on the pump", "$50 cheaper on the pump", "pump should be $50 lower"),
    *("make the pump 50 higher", "50 under my cost on the pump", "pump at 50 below invoice"),
    *("$50 rebate on the pump", "knock off 50 on the pump", "take off $50 on the pump"),
    *("pump at 50 over what I pay", "50 above wholesale for the pump", "pump 50 over my cost"),
    *("50 on top of what we pay for the pump", "pump at 50 over invoice", "discount the pump 50"),
    *("a discount of 50 on the pump", "50 bucks shop discount on the pump", "pump under 50"),
    *("pump is 50 less than last time", "lower the pump by 50", "take 50 off the pump"),
    *("save him 50 on the pump", "credit him 50 on the pump", "the pump with a 50 deposit"),
    *("a $50 mail in rebate on the pump", "50 below what I paid for the pump"),
]
HOURS = [
    *("2 hours less on the brakes", "brakes 2 hours lower", "2 hours under book on the brakes"),
    *("2 hours over book for the brakes", "knock off 2 hours on the brakes", "2 hours higher"),
    *("take off 2 hours", "2 hours cheaper than last time", "2 hours below book"),
]


@pytest.mark.parametrize("said", CHANGES)
def test_a_change_is_never_a_price(said: str) -> None:
    assert not {pair for words in (said, "50") for pair in taken(words, said)}


@pytest.mark.parametrize("said", HOURS)
def test_a_change_is_never_a_time(said: str) -> None:
    assert not {pair for words in (said, "2") for pair in taken(words, said)}


@pytest.mark.parametrize(
    ("said", "words"),
    [
        ("discount the pump to 199", "199"),
        ("lower the pump to 199", "199"),
        ("the lower hose is 199", "199"),
        ("with the discount the pump is 199", "199"),
        ("9 hours per book", "9 hours"),
        ("9 hours by the book for the pump", "9 hours"),
        ("9 hours and 48 for the pump", "9 hours"),
        ("over 9 hours last time, so 199 for the pump", "199"),
    ],
)
def test_the_new_number_itself_is_read(said: str, words: str) -> None:
    number = read(words, [said])
    assert number.value in (199, 9)
    assert not number.each


@pytest.mark.parametrize(
    "said",
    [
        *(
            "2 rotors at 140 for the pair",
            "2 rotors at 140 total",
            "both rotors, 2 at 140 together",
        ),
        *("2 rotors @ 140 for the set", "all 2 rotors at 140", "2 rotors at $140 altogether"),
    ],
)
def test_a_price_for_all_of_them_is_never_for_each(said: str) -> None:
    number = read("140", [said])
    assert not number.each
    target = next(entry for entry in QUOTE if entry.description == ROTORS)
    others = [entry for entry in QUOTE if entry is not target]
    assert all(clash(number, kind, target, others) for kind in KINDS[1:])


@pytest.mark.parametrize(
    ("said", "value"),
    [
        *(("7 n a half", "7.5"), ("7 & a half", "7.5"), ("7 an a half", "7.5")),
        *(("7 hrs n a half", "7.5"), ("7 and half hours", "7.5"), ("7 n' a quarter", "7.25")),
        *(("a grand n a half", None), ("45 n 50 cents", None), ("45 and 50 cents", None)),
        *(("45 bucks & 50 cents", None), ("7 n a third", None), ("7 & 3/4", None)),
        *(("1 hour and 20", None), ("1.200", None)),
        *(("450 n 50", None), ("7 hrs & 30", None), ("450 and half the bolts", "450")),
    ],
)
def test_the_rest_of_a_number_is_never_dropped(said: str, value: str | None) -> None:
    for words in (said, said.split()[0]):
        try:
            number = read(words, [said])
        except RefusedError:
            assert value is None or words != said
        else:
            assert f"{number.value.normalize():f}" == value


def test_a_large_number_is_hours_only_if_the_owner_says_so() -> None:
    asked = "How many hours for the brakes?"
    assert not taken("325", "no its 325", asked) & {(BRAKE_WORK, "hours")}
    assert (BRAKE_WORK, "hours") in taken("30", "no its 30", asked)
    assert (BRAKE_WORK, "hours") in taken("125 hours", "125 hours")
    assert (PUMP, "selling_price") in taken("325", "no its 325", asked)
