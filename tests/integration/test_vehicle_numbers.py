"""The 1500 in "Silverado 1500" is no price. Any other 1500 is. Invented data only."""

from typing import Any

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_ordinary_answers import KIT, LISTED_KIT, hours, row, sell, told, waits
from tests.integration.test_quote_chat import Call, Shop, add, job, new

shop = chat.shop
SHOW: Call = ("show_quote", {})
LABOR = new("labour", "Clutch replacement", "")
TRUCK = {"year": "2018", "make": "Chevrolet", "model": "Silverado 1500", "engine": "5.3"}
RAM = {"year": "2016", "make": "Ram", "model": "2500", "engine": "6.7"}
FORD = {"year": "2012", "make": "Ford", "model": "F-250", "engine": "6.2L"}


def begin(
    shop: Shop, car: dict[str, Any], message: str, *more: Call, part: Any = LISTED_KIT
) -> str:
    return shop.say(message, [job(**car, new_quote=True), add(part), *more], "All right.")


@pytest.mark.parametrize(
    ("car", "message"),
    [
        (TRUCK, "Clutch kit on a 2018 Silverado 1500 5.3"),
        (TRUCK, "2018 Chevy Silverado 1500 clutch kit"),
        (TRUCK, "2018 Chevy Silverado 1500 5.3L, needs a clutch kit"),
        (TRUCK, "clutch kit, Silverado 1500"),
        (TRUCK | {"model": "1500"}, "clutch kit for a chevy 1500"),
        (RAM, "Clutch kit on a Ram 2500"),
        (RAM, "2016 ram 2500 6.7 clutch kit"),
        *((FORD, f"clutch kit on a 2012 {name}") for name in ("F-250", "F250", "Ford F 250 6.2")),
    ],
)
@pytest.mark.parametrize("quoted", ["nothing", "all", "the number"])
def test_the_vehicle_is_no_price(
    shop: Shop, car: dict[str, str], message: str, quoted: str
) -> None:
    number = next(size for size in ("1500", "2500", "250") if size in message)
    words = {"nothing": [], "all": [sell(message)], "the number": [sell(number)]}[quoted]
    begin(shop, car, message, *words)
    for _ in range(2):
        assert not waits(shop)
        assert f"${number}" not in row(shop).replace(",", "")
        assert "you wrote" not in row(shop)
        told(shop, "ok thanks", *(words or [SHOW]))


@pytest.mark.parametrize(
    "message",
    [
        *("Silverado 1500, clutch kit 1500", "clutch kit 1500 on a Silverado 1500"),
        *("clutch kit 1500", "Silverado 1500 clutch kit $1500", "Silverado, clutch kit is 1500"),
    ],
)
@pytest.mark.parametrize("part", [LISTED_KIT, KIT])
def test_the_same_number_elsewhere_is_a_price(
    shop: Shop, message: str, part: dict[str, str]
) -> None:
    begin(shop, TRUCK, message, part=part)
    assert waits(shop)
    assert "you wrote" in row(shop), "the AI left the price out"
    whole = "clutch kit $1500" if "$" in message else message.split(", ")[-1]
    words = whole.split(" on ")[0]
    assert told(shop, message, sell(words))[0] == [False]
    assert "$1,500.00" in row(shop)
    begin(shop, TRUCK, message, sell(words), part=part)
    assert "$1,500.00" in row(shop)


def test_another_truck_is_not_the_quotes_vehicle(shop: Shop) -> None:
    begin(shop, RAM, "clutch kit 1500, Silverado")
    assert waits(shop)


def test_the_size_of_the_engine_is_no_time(shop: Shop) -> None:
    begin(shop, TRUCK, "Silverado 1500 5.3 clutch kit", hours("5.3"), part=LABOR)
    assert "5.3 hr" not in row(shop)
    assert told(shop, "5.3 hours", hours("5.3 hours"))[0] == [False]
    assert "| 5.3 hr |" in row(shop)
