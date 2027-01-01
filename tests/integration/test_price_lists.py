"""Several prices in one message land on the right lines (roadmap 3.4, ADR-0042).

A scripted model plays the AI. It says which line each price is for, and quotes the owner. When
it mixes the lines up, the app refuses. Invented data only.
"""

import json
from decimal import Decimal
from typing import Any

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_ordinary_answers import cost, row, sell, start, told
from tests.integration.test_quote_chat import Call, Shop, new

shop = chat.shop

# Ten parts with prices that all differ. No price is a year, a size or a count of anything.
PRICES = {
    "Clutch kit": "508",
    "Flywheel": "349.99",
    "Water pump": "128",
    "Thermostat": "24.50",
    "Radiator": "265",
    "Alternator": "310",
    "Camshaft": "455",
    "Oil pump": "189",
    "Timing chain": "96",
    "Head gasket": "72",
}
PARTS = list(PRICES)
LAYOUTS = {
    "one per line": "\n".join(f"{part} {price}" for part, price in PRICES.items()),
    "commas": ", ".join(f"{part.lower()} {price}" for part, price in PRICES.items()),
    "part - price": "\n".join(f"{part} - {price}" for part, price in PRICES.items()),
    "part: $price": "\n".join(f"{part}: ${price}" for part, price in PRICES.items()),
    "bullets": "\n".join(f"- {part} ${price}" for part, price in PRICES.items()),
    "round bullets": "\n".join(f"\u2022 {part}: {price}" for part, price in PRICES.items()),
    "prices first": "\n".join(f"${price} {part}" for part, price in PRICES.items()),
    "prices first, commas": ", ".join(f"{price} {part.lower()}" for part, price in PRICES.items()),
}


def pieces(layout: str) -> list[str]:
    """What the owner wrote for each part, in order."""
    return LAYOUTS[layout].split(", " if "commas" in layout else "\n")


def ten_lines(shop: Shop) -> None:
    start(shop, *(new("part", part) for part in PARTS), said="Engine work, 2015 Mustang GT")


def together(shop: Shop, message: str, *calls: Call) -> tuple[list[str], str]:
    """Answer with all the calls at once, as an AI does. Each problem or "", and the reply."""
    reply = shop.say(message, list(calls), "All right.")
    results = shop.script.requests[-1].messages[-1]["content"]
    answers = [_answer(each["content"]) for each in results if each["type"] == "tool_result"]
    assert len(answers) == len(calls)
    return [str(answer.get("error", "")) for answer in answers], reply


def _answer(content: str) -> dict[str, Any]:
    try:
        answer: dict[str, Any] = json.loads(content)
    except ValueError:
        return {"error": content}
    return answer


def rows(shop: Shop) -> list[str]:
    """Every line as the quote shows it now."""
    reply = shop.say("Show me the quote", [("show_quote", {})], "Here it is.")
    return [line for line in reply.splitlines() if line[:3].strip("| ").isdigit()]


def assert_ten_prices(shop: Shop) -> None:
    shown = rows(shop)
    assert len(shown) == len(PARTS)
    for position, (line, (part, price)) in enumerate(zip(shown, PRICES.items(), strict=True), 1):
        amount = f"${Decimal(price):.2f}"
        assert line.startswith(f"| {position} | {part} | 1 | {amount} | {amount} |"), line


# --- Ten prices, ten lines ---------------------------------------------------------------------


@pytest.mark.parametrize("words", ["the whole piece", "only the number"])
@pytest.mark.parametrize("layout", LAYOUTS)
def test_ten_prices_land_on_ten_lines(shop: Shop, layout: str, words: str) -> None:
    ten_lines(shop)
    quotes = pieces(layout) if words == "the whole piece" else list(PRICES.values())
    calls = [sell(quote, f"L{number}") for number, quote in enumerate(quotes, 1)]
    problems, reply = together(shop, LAYOUTS[layout], *calls)
    assert problems == [""] * 10
    # 2397.49 plus 10 % tax, 239.75.
    assert "**Total $2,637.24**" in reply
    assert_ten_prices(shop)


@pytest.mark.parametrize("words", ["the whole piece", "only the number"])
@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("shift", [1, -1])
def test_prices_shifted_by_one_line_are_all_refused(
    shop: Shop, layout: str, words: str, shift: int
) -> None:
    ten_lines(shop)
    quotes = pieces(layout) if words == "the whole piece" else list(PRICES.values())
    shifted = quotes[shift:] + quotes[:shift]
    calls = [sell(quote, f"L{number}") for number, quote in enumerate(shifted, 1)]
    problems, reply = together(shop, LAYOUTS[layout], *calls)
    assert [number for number, problem in enumerate(problems, 1) if not problem] == []
    assert "**Total" not in reply
    for line, part in zip(rows(shop), PARTS, strict=True):
        assert f"| {part} | 1 |  | **needs your price** |" in line, "still open, without a price"


@pytest.mark.parametrize("layout", ["one per line", "commas", "prices first"])
def test_a_shift_never_swaps_prices_that_were_there(shop: Shop, layout: str) -> None:
    """A line keeps its own price or is asked about again. It never gets its neighbour's."""
    ten_lines(shop)
    given = [sell(quote, f"L{number}") for number, quote in enumerate(pieces("commas"), 1)]
    assert together(shop, LAYOUTS["commas"], *given)[0] == [""] * 10
    quotes = pieces(layout)
    calls = [sell(q, f"L{number}") for number, q in enumerate(quotes[1:] + quotes[:1], 1)]
    problems, _ = together(shop, LAYOUTS[layout], *calls)
    assert all(problems)
    for line, (part, price) in zip(rows(shop), PRICES.items(), strict=True):
        charged = f"${Decimal(price):.2f}"
        assert part in line
        assert f"| {charged} | {charged} |" in line or "**needs your price**" in line, line


def test_the_same_list_gives_costs(shop: Shop) -> None:
    ten_lines(shop)
    message = "my costs: " + LAYOUTS["commas"]
    calls = [cost(quote, f"L{number}") for number, quote in enumerate(pieces("commas"), 1)]
    assert together(shop, message, *calls)[0] == [""] * 10
    assert "| $635.00 | $635.00 |" in row(shop, 1), "508 plus 25 %"
    assert "| $90.00 | $90.00 |" in row(shop, 10), "72 plus 25 %"


# --- One of them is unclear ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "unclear",
    ["oil pump 180 or 190", "oil pump 180-190", "oil pump 20 off", "oil pump ???"],
)
@pytest.mark.parametrize("layout", ["one per line", "commas"])
def test_one_unclear_price_is_asked_about_and_nine_land(
    shop: Shop, layout: str, unclear: str
) -> None:
    ten_lines(shop)
    quotes = pieces(layout)
    quotes[7] = unclear
    message = ("\n" if layout == "one per line" else ", ").join(quotes)
    calls = [sell(quote, f"L{number}") for number, quote in enumerate(quotes, 1)]
    problems, reply = together(shop, message, *calls)
    refused = {number for number, problem in enumerate(problems, 1) if problem}
    # "189, oil pump 20 off, 96" may also take something off its neighbours, so the chat asks.
    may_be = {7, 8, 9} if layout == "commas" and unclear.endswith("off") else {8}
    assert 8 in refused
    assert refused <= may_be
    assert "**Total" not in reply
    for number, (line, price) in enumerate(zip(rows(shop), PRICES.values(), strict=True), 1):
        if number in refused:
            assert "$" not in line.split("needs your price")[0]
            assert "**needs your price**" in line
        else:
            assert f"| ${Decimal(price):.2f} |" in line


# --- Short lists ------------------------------------------------------------------------------


@pytest.mark.parametrize("quote", ["8 pistons 80 each", "80 each", "80"])
def test_a_count_and_a_price_for_each(shop: Shop, quote: str) -> None:
    start(shop, new("part", "Pistons", "8"), said="Rebuild, 2015 Mustang GT")
    refused, reply = told(shop, "8 pistons 80 each", sell(quote))
    assert refused == [False]
    assert "| 1 | Pistons | 8 | $80.00 | $640.00 |" in reply


@pytest.mark.parametrize("quote", ["8 pistons", "8", "pistons 8"])
@pytest.mark.parametrize("message", ["8 pistons 80 each", "8 pistons", "pistons 8, rings 45"])
def test_a_count_is_never_a_price(shop: Shop, message: str, quote: str) -> None:
    lines = [new("part", "Pistons", "8"), new("part", "Piston rings")]
    start(shop, *lines, said="Rebuild, 2015 Mustang GT")
    refused, reply = told(shop, message, sell(quote))
    assert refused == [True]
    assert "$8.00" not in reply
    assert "**needs your price**" in row(shop)


def test_counts_in_a_list_of_prices(shop: Shop) -> None:
    lines = [new("part", "Pistons", "8"), new("part", "Lifters", "16"), new("part", "Oil pump")]
    start(shop, *lines, said="Rebuild, 2015 Mustang GT")
    message = "8 pistons 80 each, 16 lifters 11 each, oil pump 189"
    quotes = message.split(", ")
    calls = [sell(quote, f"L{number}") for number, quote in enumerate(quotes, 1)]
    problems, reply = together(shop, message, *calls)
    assert problems == [""] * 3
    assert "| 1 | Pistons | 8 | $80.00 | $640.00 |" in reply
    assert "| 2 | Lifters | 16 | $11.00 | $176.00 |" in reply
    assert "| 3 | Oil pump | 1 | $189.00 | $189.00 |" in reply


RODS = [new("part", "Rods"), new("part", "Rod bearings")]


@pytest.mark.parametrize("message", ["rods 400, rod bearings 72", "rods 400\nrod bearings 72"])
@pytest.mark.parametrize("quotes", [("rods 400", "rod bearings 72"), ("400", "72")])
def test_rods_and_rod_bearings(shop: Shop, message: str, quotes: tuple[str, str]) -> None:
    """One name is inside the other."""
    start(shop, *RODS, said="Rebuild, 2015 Mustang GT")
    problems, reply = together(shop, message, sell(quotes[0], "L1"), sell(quotes[1], "L2"))
    assert problems == ["", ""]
    assert "| 1 | Rods | 1 | $400.00 |" in reply
    assert "| 2 | Rod bearings | 1 | $72.00 |" in reply


@pytest.mark.parametrize("quotes", [("rods 400", "rod bearings 72"), ("400", "72")])
def test_rods_and_rod_bearings_the_wrong_way_round(shop: Shop, quotes: tuple[str, str]) -> None:
    start(shop, *RODS, said="Rebuild, 2015 Mustang GT")
    calls = [sell(quotes[1], "L1"), sell(quotes[0], "L2")]
    problems, _ = together(shop, "rods 400, rod bearings 72", *calls)
    assert all(problems)
    assert all("**needs your price**" in line for line in rows(shop))


@pytest.mark.parametrize(
    "message",
    ["water pump 60, thermostat 60, radiator 265", "water pump 60\nthermostat 60\nradiator 265"],
)
def test_the_same_price_twice(shop: Shop, message: str) -> None:
    names = ("Water pump", "Thermostat", "Radiator")
    start(shop, *(new("part", name) for name in names))
    calls = [sell("water pump 60", "L1"), sell("thermostat 60", "L2"), sell("radiator 265", "L3")]
    problems, reply = together(shop, message, *calls)
    assert problems == [""] * 3
    assert "| 1 | Water pump | 1 | $60.00 |" in reply
    assert "| 2 | Thermostat | 1 | $60.00 |" in reply
    # 385.00 plus 10 % tax.
    assert "**Total $423.50**" in reply


def test_the_same_price_twice_and_only_the_number_quoted(shop: Shop) -> None:
    """The bare number stands in two places. It may be refused, but it never charges a third."""
    names = ("Water pump", "Thermostat", "Radiator")
    start(shop, *(new("part", name) for name in names))
    calls = [sell("60", line) for line in ("L1", "L2", "L3")]
    problems, _ = together(shop, "water pump 60, thermostat 60, radiator 265", *calls)
    assert problems[2]
    assert "**needs your price**" in row(shop, 3)
