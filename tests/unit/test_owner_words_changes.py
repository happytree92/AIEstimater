"""Numbers that are no price and no time of their own, or only a part of one. Invented messages."""

from decimal import Decimal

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
    *("$50 knocked off the pump", "give him a $50 break on the pump", "a break of 50 on the pump"),
    *("come off 50 on the pump", "we can come off another 50", "50 taken off the pump"),
    *("pump at 50 percent off", "bump the pump 50", "pump goes up 50", "pump -50"),
    *("pump is 50 bucks too high", "pump goes up by 50", "pump 50 down, rest later"),
    *("give 50 back on the pump", "give him 50 on the pump", "pump 50 back"),
    *("pump's 50 over what I said", "50 on top of that for the pump"),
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
        ("front pads 199 back pads 48", "199"),
        ("pump is 199 down from 210", "199"),
        ("front break pads 199", "199"),  # a "break" is often a brake
        ("199 for the break job", "199"),
        ("9 hours of labor", "9 hours"),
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
        *(("7 nd a half", "7.5"), ("7 anda half", "7.5"), ("7 + half", "7.5"), ("7+a half", "7.5")),
        *(("7 n three quarters", "7.75"), ("7 and three quarters hours", "7.75")),
        *(("7 hours nd a quarter", "7.25"), ("7 hrs + half", "7.5")),
        # However it is spelled, the half is never dropped.
        *(("7 ana half", None), ("7 an then a half", None), ("7 hours, and like a half", None)),
        *(("7 plus a half", None), ("7 with a quarter", None), ("450 half off", None)),
        *(("7 and three quarters of an hour", None), ("7 ish and a half hours", None)),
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


@pytest.mark.parametrize(
    ("said", "words", "value"),
    [
        *(("3 hours and a half shaft 180", "3 hours", 3), ("450, half shaft 180", "450", 450)),
        *(("3 hours and a quarter panel 180", "3", 3), ("3 hours and a half inch bolt 9", "3", 3)),
        *(("3 hours and half the bolts", "3", 3), ("3 hours and a half quart 18", "3", 3)),
        *(("450 and half an hour", "450", 450), ("450 two and a half hours", "450", 450)),
        *(("450 half an hour", "450", 450), ("hour and a half brakes 65 pads", "65", 65)),
    ],
)
def test_half_of_something_else_is_not_in_the_number(said: str, words: str, value: int) -> None:
    assert read(words, [said]).value == value


@pytest.mark.parametrize(
    ("said", "price", "time"),
    [
        ("pump 189 hour and a half", "189", "1.5"),
        ("pump 189 hr and a half", "189", "1.5"),
        ("pump 189 an hour and a half", "189", "1.5"),
        ("pump $189 hour and a quarter labor", "189", "1.25"),
        ("pump 189 1 hour and a half", "189", "1.5"),
        ("pump 189 and hour and a half", "189", "1.5"),
    ],
)
def test_an_hour_and_a_half_is_a_number_of_its_own(said: str, price: str, time: str) -> None:
    assert str(read(price, [said]).value) == price
    words = said[said.index("189") + 4 :].removeprefix("and ")
    assert f"{read(words, [said]).value}" == time


def test_a_number_that_begins_before_the_words_is_not_in_them() -> None:
    for words in ("hour and a half", "and a half", "hours and a half"):
        with pytest.raises(RefusedError):
            read(words, ["about 8 hours and a half" if "hours" in words else "2 hour and a half"])
    assert read("450", ["it is $450"]).value == 450
    assert read("8", ["it is .8"]).value == Decimal("0.8")


def test_a_large_number_is_hours_only_if_the_owner_says_so() -> None:
    asked = "How many hours for the brakes?"
    assert not taken("325", "no its 325", asked) & {(BRAKE_WORK, "hours")}
    assert (BRAKE_WORK, "hours") in taken("30", "no its 30", asked)
    assert (BRAKE_WORK, "hours") in taken("125 hours", "125 hours")
    assert (PUMP, "selling_price") in taken("325", "no its 325", asked)
