"""Conversations in which prices change, are unclear, or meet a mistake of the AI. All invented.

Sixty messages, written after the reader, to see what still gets through. Each step has the owner's
message, what the AI does with it, and what the lines must charge then: a number, or None while the
line waits. For labor it is the hours.
"""

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_ordinary_answers import (
    cost,
    hours,
    markup,
    quantity,
    sell,
    start,
    told,
)
from tests.integration.test_quote_chat import Call, Shop, add, new
from tests.integration.test_workspace import API

shop = chat.shop

KIT, LISTED = new("part", "Clutch kit"), new("part", "Clutch kit", part_id="7001")
WHEEL, PLUGS = new("part", "Flywheel"), new("part", "Spark plugs", "8", part_id="7008")
ROTORS, PADS = new("part", "Front rotors", "2"), new("part", "Front brake pads")
CLUTCH, BRAKES = new("labour", "Replace clutch", ""), new("labour", "Front brake job", "")
CAM, SPRINGS = new("part", "Camshaft"), new("part", "Valve spring kit")
TUNE = new("service", "Dyno tune")

type Charge = str | None
type Step = tuple[str, Sequence[Call], dict[str, Charge]]


def off(line: str) -> Call:
    return "change_line", {"line": line, "action": "remove", "quantity": ""}


def charged(shop: Shop) -> dict[str, str | None]:
    """What each line charges for one, or its hours. None if it waits."""
    listed = shop.client.get(API + "/estimates").json()
    path = f"{API}/estimates/{max(quote['id'] for quote in listed)}"
    document: dict[str, Any] = shop.client.get(path).json()["document"]
    found: dict[str, str | None] = {}
    for line in document["lines"]:
        likely = line.get("suggested") or {}
        value = line["unit_price"] or likely.get("unit_price")
        if line["kind"] == "labour":
            value = line["quantity"] or likely.get("quantity")
        elif value is None and line["unit_cost"]:
            value = str(Decimal(line["unit_cost"]) * Decimal("1.25"))
        found[line["line_id"]] = None if value is None else f"{Decimal(value).normalize():f}"
    return found


TALKS: dict[str, tuple[list[dict[str, str]], list[Step]]] = {
    "a discount in two steps": (
        [LISTED, CLUTCH],
        [
            (
                "kit is 640 to him and figure 9",
                [sell("640"), hours("9", "L2")],
                {"L1": "640", "L2": "9"},
            ),
            ("he's a regular, take 40 off the kit", [sell("take 40 off")], {"L1": None, "L2": "9"}),
            ("I pay 455 for it btw", [cost("455")], {"L1": None}),
            ("so 600", [sell("600")], {"L1": "600"}),
        ],
    ),
    "the AI passes a discount as the price": (
        [LISTED],
        [
            ("give him a 60 dollar discount on the kit", [sell("60 dollar")], {"L1": None}),
            ("60 off I mean", [sell("60 off"), sell("60")], {"L1": None}),
            ("just charge 620", [sell("620")], {"L1": "620"}),
        ],
    ),
    "hours that go back and forth": (
        [KIT, CLUTCH],
        [
            ("7 n a half on the clutch", [hours("7 n a half", "L2")], {"L2": "7.5"}),
            ("add an hour for the rusty bolts", [hours("an hour", "L2")], {"L2": None}),
            ("8 to 9", [hours("8 to 9", "L2")], {"L2": None}),
            ("call it 8.5 total", [hours("8.5", "L2")], {"L2": "8.5"}),
            ("no, 8", [hours("8", "L2")], {"L2": "8"}),
        ],
    ),
    "a pair": (
        [ROTORS, PADS],
        [
            ("2 rotors at 140 for the pair", [sell("140")], {"L1": None, "L2": None}),
            # "140 for the pair" is called neither cost nor price, so a clear cost settles it.
            ("they run me 48 a rotor", [cost("48 a rotor")], {"L1": "60"}),
            ("pair is 140 so 70 each", [sell("70 each")], {"L1": "70"}),
            ("pads 65", [sell("65", "L2")], {"L1": "70", "L2": "65"}),
            ("make it 4 rotors", [quantity("4")], {"L1": "70"}),
        ],
    ),
    "plugs": (
        [PLUGS],
        [
            ("all 8 plugs for 96", [cost("96")], {"L1": None}),
            ("take em off", [off("L1")], {}),
            ("nah put the plugs back", [add(PLUGS)], {"L1": None}),
            ("12 a plug is what I pay", [cost("12 a plug")], {"L1": "15"}),
            ("sell em at 14 each", [sell("14 each")], {"L1": "14"}),
        ],
    ),
    "two prices and one name": (
        [CAM, SPRINGS, TUNE],
        [
            (
                "cam 425 springs 310 tune 500",
                [sell("425", "L2"), sell("425", "L1"), sell("310", "L2"), sell("500", "L3")],
                {"L1": "425", "L2": "310", "L3": "500"},
            ),
            ("springs went up 30", [sell("30", "L2")], {"L1": "425", "L2": None}),
            ("340 now for the springs", [sell("340", "L2")], {"L2": "340"}),
            ("knock the tune down to 450", [sell("450", "L3")], {"L3": "450"}),
            ("tune is 10% off for him", [sell("10% off", "L3")], {"L3": None}),
        ],
    ),
    "cost and price get mixed up": (
        [KIT, WHEEL],
        [
            ("kit runs me 285", [sell("285"), cost("285")], {"L1": "356.25"}),
            ("charge him 420 for it", [cost("420"), sell("420")], {"L1": "420"}),
            (
                "flywheel's 190 my cost",
                [cost("190"), cost("190", "L2")],
                {"L1": "420", "L2": "237.5"},
            ),
            ("bill 260 on the flywheel", [markup("260", "L2")], {"L2": None}),
            ("260 I said, to the customer", [sell("260", "L2")], {"L2": "260"}),
        ],
    ),
    "only the cost is passed": (
        [LISTED],
        [
            ("450 for the kit, my cost is 285", [cost("my cost is 285")], {"L1": None}),
            ("yep my cost is 285", [cost("285")], {"L1": None}),
            ("450", [sell("450")], {"L1": "450"}),
            ("cost went to 295", [cost("295")], {"L1": "450"}),
        ],
    ),
    "the AI goes back to the old price": (
        [LISTED],
        [
            ("go 610 on the kit", [sell("610")], {"L1": "610"}),
            (
                "little cheaper, like 20 less",
                [sell("20 less"), sell("go 610 on the kit")],
                {"L1": None},
            ),
            ("what did I say before?", [sell("610")], {"L1": None}),
            ("ok do 590", [sell("590")], {"L1": "590"}),
        ],
    ),
    "removed while it waits": (
        [LISTED, WHEEL],
        [
            ("kit's somewhere between 580 and 620", [sell("580 and 620")], {"L1": None}),
            ("drop the flywheel", [off("L2")], {"L1": None}),
            ("and swap the kit for a new one", [off("L1"), add(LISTED)], {"L1": None}),
            ("make it 2 kits", [quantity("2")], {"L1": None}),
            ("600 each to him", [sell("600 each")], {"L1": "600"}),
            ("no just 1", [quantity("1")], {"L1": "600"}),
        ],
    ),
    "a fixed price for the work": (
        [PADS, BRAKES],
        [
            (
                "pads 65, 1.5 on the brakes",
                [sell("65"), hours("1.5", "L2")],
                {"L1": "65", "L2": "1.5"},
            ),
            ("charge him 200 for the labor", [sell("200", "L2")], {"L1": "65", "L2": None}),
            ("fine, 2 hours then", [hours("2 hours", "L2")], {"L1": "65", "L2": "2"}),
        ],
    ),
    "markup": (
        [KIT],
        [
            ("kit is four eighty or so", [sell("four eighty")], {"L1": None}),
            # Nor is this one. The AI adds the markup, as it would for any cost.
            ("it's 285 from the dealer", [markup("285")], {"L1": "356.25"}),
            ("sell it for four eighty", [sell("four eighty")], {"L1": None}),
            ("still 285 from the dealer", [markup("285")], {"L1": None}),
            ("normal markup is fine", [markup("285")], {"L1": "356.25"}),
            ("no wait, 20 more than that", [sell("20 more")], {"L1": None}),
            ("make it 375", [sell("375")], {"L1": "375"}),
        ],
    ),
    "the AI says nothing to the app": (
        [LISTED, CLUTCH],
        [
            ("figure 9 hours", [hours("9 hours", "L2")], {"L1": "680", "L2": "9"}),
            ("sell the kit at 640", [("show_quote", {})], {"L1": None}),
            ("and the clutch is 10 hours now", [("show_quote", {})], {"L1": None, "L2": None}),
            (
                "640 on the kit, 10 hours",
                [sell("640"), hours("10 hours", "L2")],
                {"L1": "640", "L2": "10"},
            ),
        ],
    ),
}


def test_there_are_sixty_messages() -> None:
    assert sum(len(steps) for _, steps in TALKS.values()) == 60


@pytest.mark.parametrize("name", TALKS)
def test_nothing_is_charged_that_the_owner_did_not_settle(shop: Shop, name: str) -> None:
    lines, steps = TALKS[name]
    start(shop, *lines)
    for message, calls, expected in steps:
        told(shop, message, *calls)
        now = charged(shop)
        assert {line: now.get(line, "gone") for line in expected} == expected, message
