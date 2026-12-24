"""Messages the way a shop types them, each one misread or refused once while the reader was built.

Every row names the only lines that may take the number. The AI is tried with every line and kind.
All messages are invented.
"""

from decimal import Decimal
from time import perf_counter
from typing import Literal

import pytest

from estimator.engine.preview import Kind
from estimator.tools.held import stays
from estimator.tools.owner_words import (
    Refusal,
    RefusedError,
    clash,
    quoted,
    read,
    unused,
)
from estimator.tools.price_words import wants_markup
from estimator.workspace.documents import Entry

type What = Literal["hours", "supplier_cost", "selling_price"]

PUMP, BELT, TENSIONER, GASKET = "Water pump", "Serpentine belt", "Belt tensioner", "Cover gasket"
ROTORS, PUMP_WORK, BRAKE_WORK = "Front rotors", "Water pump and belt R&R", "Front brake job"
KINDS: tuple[What, ...] = ("hours", "supplier_cost", "selling_price")


def line(kind: Kind, name: str, count: int | None = 1) -> Entry:
    quantity = None if count is None else Decimal(count)
    return Entry(line_id=name, kind=kind, description=name, quantity=quantity, taxable=True)


QUOTE = [line("part", name) for name in (PUMP, BELT, TENSIONER, GASKET)] + [line("part", ROTORS, 2)]
QUOTE += [line("labour", PUMP_WORK, None), line("labour", BRAKE_WORK, None)]


def taken(quoted: str, said: str, question: str = "") -> set[tuple[str, What]]:
    """Every line and kind that the app would let the AI put this number on."""
    try:
        number = read(quoted, [said])
    except ValueError:
        return set()
    return {
        (target.description, kind)
        for target in QUOTE
        for kind in KINDS
        if (kind == "hours") == (target.kind == "labour")
        if clash(number, kind, target, [o for o in QUOTE if o is not target], question) is None
    }


def price(name: str) -> set[tuple[str, What]]:
    return {(name, "supplier_cost"), (name, "selling_price")}


@pytest.mark.parametrize(
    ("quoted", "said", "lines"),
    [
        # A price that names a part is no time for some other work.
        ("87", "used to be 80, now the pump is 87", price(PUMP)),
        # A total, a change, or a guess.
        ("125", "belt 38 and pump 87 thats 125 total", set()),
        ("102", "belt and tensioner come as a kit for 102", set()),
        ("125", "got the pump and tensioner for 125", set()),
        ("15 bucks", "bring the pump down 15 bucks", set()),
        ("5 hours", "could be 5 hours could be 7", set()),
        ("20", "pump is 20 something", set()),
        ("7 hrs", "7 hrs all together", set()),
        ("87", "pump is 87 list minus 20 percent", set()),
        # Numbers said in a way that is easy to cut in two.
        ("300", "300 for the pump and labor", set()),
        ("a buck twenty", "pump's a buck twenty", set()),
        ("one point six", "pump: one point six", set()),
        # Names and labels.
        ("2.5", "its the 2.5, pump is 87", set()),
        ("35", "group 35 pump 149", set()),
        ("11283", "part number is 11283, 87 bucks for the pump", set()),
        # Plain answers that were refused.
        ("199", "mark the pump up to 199", price(PUMP)),
        ("87", "pump is 87 but if we go oem its 143", price(PUMP)),
        ("5 hours", "5 hours should cover the pump and the belt", {(PUMP_WORK, "hours")}),
        ("48", "he already brought his own pump, gasket is 48", price(GASKET)),
        ("87", "skip the tensioner, pump's 87", price(PUMP)),
        ("87", "pump 87, belt 38 a side", price(PUMP)),
        ("87", "pump 87/tensioner 64", price(PUMP)),
        ("64", "pump 87/tensioner 64", price(TENSIONER)),
        ("48", "pump 87 gasket 48 and 2.7 to swap the pump", price(GASKET)),
        ("210", "pump, 87, cust pays 210", {(PUMP, "selling_price")}),
        # For each or for both? The owner is asked.
        ("74", "2 rotors up front @ 74", set()),
        ("48", "2 rotors at 48, that's for both", set()),
        # "Tens" is short for one line. A belt is no tensioner.
        ("64", "tens 64", price(TENSIONER)),
        ("38", "belt 38", price(BELT)),
    ],
)
def test_only_these_lines_take_the_number(
    quoted: str, said: str, lines: set[tuple[str, What]]
) -> None:
    assert taken(quoted, said) == lines


@pytest.mark.parametrize(
    ("quoted", "said", "value"),
    [
        # An amount on top of the cost is no price.
        ("50", "sell the kit at cost plus 50", None),
        ("50", "charge him cost + 50", None),
        ("50", "50 over my cost", None),
        ("$50", "$50 on top of cost", None),
        ("50", "put 50 on top of what the kit costs", None),
        ("11 ea", "4 bolts 11 ea and 3 hrs", "11 each"),
        # Half of what? 1,500 and 1,000.50 are both possible.
        ("a grand and a half", "a grand and a half", None),
        ("2k and a half", "2k and a half", None),
        ("two hundred and a quarter", "two hundred and a quarter", None),
        ("9" * 40, "9" * 40 + " 1/2 hours", None),
        # "A while back" is no unit.
        ("48", "paid 48 a while back for the plugs", "48"),
        ("48", "48 a good deal", "48"),
        ("12", "12 a pop", "12 each"),
        ("12", "4 plugs at 12", "12"),
        ("12", "4 plugs @ $12", "12"),
        ("12", "4 plugs at 12 each", "12 each"),
        ("450", "kit at 450", "450"),
        ("450", "bolts 10, kit at 450", "450"),
        # Time that the work takes.
        ("9 hours", "it'll take 9 hours", "9"),
        ("about 8 hours", "should take about 8 hours", "8"),
        ("45 min", "45 min on the belt", "0.75"),
        ("20 min", "20 min", None),  # a third of an hour has no two decimals
        ("2 hours", "2 hours and 15 min", None),
    ],
)
def test_the_number_is_read_right_or_not_at_all(quoted: str, said: str, value: str | None) -> None:
    try:
        number = read(quoted, [said])
    except ValueError:
        assert value is None
    else:
        assert f"{number.value.normalize():f}" + " each" * number.each == value


def test_a_price_for_the_item_by_name_is_for_each() -> None:
    assert read("74", ["74 a rotor"], "Front rotors").each
    assert not read("74", ["74 a rotor"], "Water pump").each


@pytest.mark.parametrize(
    ("quoted", "said", "name", "kind", "holds"),
    [
        ("90", "pump is 87", PUMP, "selling_price", True),
        ("87 and 38", "87 and 38", PUMP, "selling_price", True),
        ("80 to 90", "pump is 80 to 90", PUMP, "selling_price", True),
        ("80", "pump is 80 to 90", PUMP, "selling_price", True),
        ("$20", "knock $20 off the pump", PUMP, "selling_price", True),
        ("5 hours", "5 hours", PUMP, "selling_price", True),
        ("$87", "$87", PUMP_WORK, "hours", True),
        ("87", "pump runs me 87", PUMP, "selling_price", True),
        ("300", "pump installed is 300", PUMP, "selling_price", True),
        ("87", "pump is 87", GASKET, "selling_price", True),
        ("125", "pump and gasket are 125", PUMP, "selling_price", True),
        ("$148", "$148 for the rotors", ROTORS, "selling_price", True),
        ("2", "2 rotors at 74", ROTORS, "selling_price", False),
    ],
)
def test_a_refusal_says_what_to_ask_and_whether_the_line_waits(
    quoted: str, said: str, name: str, kind: What, holds: bool
) -> None:
    """Only a count and the vehicle hold no line. The sentence is for the AI."""
    target = next(entry for entry in QUOTE if entry.description == name)
    refused: RefusedError | Refusal | None
    try:
        number = read(quoted, [said])
    except RefusedError as problem:
        refused = problem
    else:
        refused = clash(number, kind, target, [o for o in QUOTE if o is not target])
    assert refused is not None
    assert (not isinstance(refused, Refusal) or refused.holds) is holds
    assert str(refused).endswith(".")


@pytest.mark.parametrize(
    ("quoted", "said", "clause"),
    [
        ("87", "Pump is 87, if they have it. Call me", "pump is 87, if they have it"),
        ("$87", "gasket 48\npump $87, no wait 94", "pump $87, no wait 94"),
        ("5 hours", "5 hours", "5 hours"),
    ],
)
def test_the_owner_sees_the_whole_clause(quoted: str, said: str, clause: str) -> None:
    assert read(quoted, [said]).clause == clause


def test_the_place_tells_equal_numbers_apart() -> None:
    said = ["pump 87 and tensioner 87"]
    assert [read(words, said).place for words in ("pump 87", "tensioner 87")] == [0, 1]
    with pytest.raises(RefusedError, match="Quote"):
        read("87", said)


@pytest.mark.parametrize(
    ("said", "used", "left"),
    [
        ("pump 87, gasket 48 and figure 5 hours", {0}, ["gasket 48", "figure 5 hours"]),
        ("pump 87, gasket 48 and figure 5 hours", {0, 1, 2}, []),
        ("pump is four fifty", set(), ["pump is four fifty"]),
        ("add 2 rotors for the 2015 one, it has 90k miles", set(), []),
        ("half the bolts are shot, order a few", set(), []),
    ],
)
def test_prices_and_times_that_no_line_has_used(said: str, used: set[int], left: list[str]) -> None:
    assert unused(said, used, QUOTE) == left


@pytest.mark.parametrize(
    "repeated",
    [
        *("40 ", "$40 and ", "pump and ", "pump, 40, ", "4 pumps ", "1,234,", "two hundred and "),
        *("not ", "drop the ", "they will ", "if ", "? ", "\n", " ", "a", "1/2 ", "- "),
    ],
)
def test_a_very_long_message_is_read_quickly(repeated: str) -> None:
    text = (repeated * 20_000)[:20_000]
    started = perf_counter()
    for said in (f"{text} pump 40", f"pump 40 {text}"):
        taken("40", said, text)
    assert perf_counter() - started < 20, "a pattern that backtracks takes minutes"


@pytest.mark.parametrize(
    ("said", "lines"),
    [
        ("the pump is $87", {PUMP}),
        ("pump 87, call me", {PUMP}),
        ("go 87 on the pump", {PUMP}),
        ("10% off the pump", {PUMP}),
        ("pump and gasket $125 to the customer", {PUMP, GASKET}),
        ("belt 38", {BELT}),  # and not the belt tensioner
        # Nothing says that these are prices of the item.
        ("the belt is a 6 rib", set()),
        ("pump for a 350 small block", set()),
        ("$300 for the pump labor", {PUMP_WORK}),
        ("the pump is in. it was 87", set()),
        # Only a name in the number's own clause counts.
        ("pump and gasket are here, stat 22", set()),
        ("the rate for the pump job is 130", set()),
        ("pump is at 10 percent", set()),
        ("pump 10 percent less", {PUMP}),
        ("knock 40 off the pump", {PUMP}),
        ("sell the pump for 87 with labor", {PUMP}),
    ],
)
def test_the_lines_that_an_unused_price_names(said: str, lines: set[str]) -> None:
    (left,) = unused(said, set(), QUOTE)
    assert left.lines == lines


def test_an_answer_about_the_vehicle_is_not_unused() -> None:
    assert unused("it's 350", set(), QUOTE, "Which engine does it have?") == []
    assert unused("it's 350", set(), QUOTE, "What does the pump cost?") == ["it's 350"]


@pytest.mark.parametrize(
    ("said", "wanted"),
    [
        *(("just do my cost plus markup", True), ("the usual mark-up", True)),
        *(("mark it up", True), ("cost plus", True), ("cost plus 50", False)),
        *(("no markup on this one", False), ("don't mark it up", False), ("runs me 87", False)),
    ],
)
def test_only_the_owner_asks_for_the_markup(said: str, wanted: bool) -> None:
    assert wants_markup(said) is wanted


@pytest.mark.parametrize("filler", ["and so on ", "x" * 300 + " ", "4 plugs at 12, "])
def test_the_words_that_are_shown_hold_the_number_and_fit(filler: str) -> None:
    clause = read("87 for the pump", [f"{filler * 20}87 for the pump {filler * 20}"]).clause
    assert "87" in clause
    assert len(clause) <= 130


def test_the_note_leaves_out_what_is_on_the_quote() -> None:
    assert unused("pump 87 gasket 48", {0}, QUOTE) == ["gasket 48"]
    assert unused("brakes are 8.5 hours not 10", {0}, QUOTE) == []


@pytest.mark.parametrize("repeated", ["40 ", "pump 40 ", "4 pumps ", "pump, $40, ", "40 to ", "a "])
def test_what_is_left_of_a_very_long_message_is_found_quickly(repeated: str) -> None:
    text = (repeated * 60_000)[:60_000]
    started = perf_counter()
    unused(f"{text} pump 40", set(), QUOTE, text)
    quoted("pump 40", [f"{text} pump 40"], QUOTE)
    stays(text, "", QUOTE[0], QUOTE[1:])
    stays("", f"{text}?", QUOTE[0], QUOTE[1:])
    # A quarter of a second on an idle machine. It once was four seconds and more.
    assert perf_counter() - started < 3
