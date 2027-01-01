"""What the live test of 0.14.0 found, replayed with a scripted AI. Invented data only."""

from typing import Any

from tests.integration import test_quote_chat as chat
from tests.integration.test_quote_chat import Call, Shop, add, job, new, noting

shop = chat.shop

LOOKS_GOOD: Call = ("accept", {"lines": [], "words": "looks good"})
MUSTANG = {"year": "2015", "make": "Ford", "model": "Mustang GT"}
OUTBACK = {"year": "2010", "make": "Subaru", "model": "Outback"}


def price(line: str, words: str) -> Call:
    return "set_price", {"line": line, "words": words, "meaning": "supplier_cost"}


def hours(line: str, words: str) -> Call:
    return "set_hours", {"line": line, "words": words}


def test_a_quote_without_labor_says_so_and_waits(shop: Shop) -> None:
    told: list[dict[str, Any]] = []
    reply = shop.say(
        "4 spark plugs for a 2015 Mustang GT, they cost me $12 each",
        [job(**MUSTANG, work="Spark plugs"), add(new("part", "Spark plug", "4"))],
        [price("L1", "$12 each")],
        noting(told, "Added."),
    )
    assert "**No labor on this quote.**" in reply
    assert "looks good" not in reply
    seen: list[dict[str, Any]] = []
    reply = shop.say("looks good", [LOOKS_GOOD], noting(seen, "How many hours?"))
    assert "no labor" in seen[0]["error"]
    assert "**No labor on this quote.**" in reply
    reply = shop.say(
        "1 hour", [add(new("labour", "Replace spark plugs", hours_words="1 hour"))], "OK."
    )
    assert "No labor" not in reply
    assert "say “looks good”" in reply
    shop.say("looks good", [LOOKS_GOOD], noting(seen, "Done."))
    assert "error" not in seen[1]


def test_parts_only_is_an_answer(shop: Shop) -> None:
    shop.say(
        "4 spark plugs for a 2015 Mustang GT, they cost me $12 each",
        [job(**MUSTANG, work="Spark plugs"), add(new("part", "Spark plug", "4"))],
        [price("L1", "$12 each")],
        "Added.",
    )
    reply = shop.say("parts only", [("show_quote", {})], "Do you accept it?")
    assert "No labor" not in reply
    seen: list[dict[str, Any]] = []
    shop.say("looks good", [LOOKS_GOOD], noting(seen, "Done."))
    assert "error" not in seen[0]


def test_it_fits_beside_the_price_and_the_engine(shop: Shop) -> None:
    shop.say(
        "Alternator on a 2010 Outback",
        [
            job(**OUTBACK, work="Replace alternator"),
            add(
                new("part", "Alternator", concern="Verify the 2.5i or 3.6R engine"),
                new("labour", "Replace alternator"),
            ),
        ],
        "The alternator needs a price. Does the alternator fit the engine in this Outback?",
    )
    words = "the alternator costs me $180, 1.5 hours. it fits, it's the 2.5"
    yes: Call = ("accept", {"lines": ["L1"], "words": "it fits, it's the 2.5"})
    seen: list[dict[str, Any]] = []
    reply = shop.say(
        words,
        [job(**OUTBACK, engine="2.5", work="Replace alternator")],
        [price("L1", "the alternator costs me $180"), hours("L2", "1.5 hours")],
        [yes],
        noting(seen, "Done."),
    )
    assert "error" not in seen[0]
    assert "Check the fit" not in reply
    assert "$412.50" in reply  # $225 and $150, and 10 % tax
    assert "You wrote “the alternator costs me $180”, your cost" in reply
    assert "You wrote “1.5 hours" in reply


def test_a_part_by_the_short_name_fits(shop: Shop) -> None:
    shop.say(
        "thermostat on a 2011 Honda Fit, the thermostat costs me $40 and it's 1.2 hours",
        [
            job(year="2011", make="Honda", model="Fit", work="Replace thermostat"),
            add(
                new("part", "Thermostat with seal", concern="Confirm the seal is included"),
                new("material", "Premixed coolant", concern="Check the Honda specification"),
                new("labour", "Replace thermostat", hours_words="1.2 hours"),
            ),
        ],
        [price("L1", "the thermostat costs me $40")],
        "Does the thermostat fit?",
    )
    off: Call = ("change_line", {"line": "L2", "action": "remove", "quantity": ""})
    yes: Call = ("accept", {"lines": ["L1"], "words": "the thermostat fits"})
    seen: list[dict[str, Any]] = []
    reply = shop.say("skip the coolant. the thermostat fits", [off], [yes], noting(seen, "Done."))
    assert "error" not in seen[0]
    assert "Check the fit" not in reply


def test_a_number_that_nobody_gave_goes_without_an_error(shop: Shop) -> None:
    seen: list[dict[str, Any]] = []
    reply = shop.say(
        "Alternator on a 2010 Outback",
        [
            job(**OUTBACK, work="Alternator"),
            add(new("part", "Alternator", concern="Needs 130 amps")),
        ],
        noting(seen, "Does it fit?"),
    )
    assert "error" not in seen[0]
    assert "130" not in reply
    assert "Check that it fits." in reply
