"""The vehicle behind a VIN (ADR-0054). Invented answers in the form of the real service."""

import asyncio
import json
from collections.abc import Callable

import httpx2
import pytest

from estimator.ingest import vin
from estimator.workspace.vehicle import Car

GASOLINE = {"FuelTypePrimary": "Gasoline", "ErrorCode": "0"}


def with_check_digit(number: int) -> str:
    """An invented VIN with a right check digit. Written so that no whole one stands in a file."""
    plain = "ZZZ" + "AB" + "12C" + "0" + "FA" + f"{number:06d}"
    for digit in "0123456789X":
        made = plain[:8] + digit + plain[9:]
        if vin.is_valid(made):
            return made
    raise AssertionError


def answer(**row: str) -> bytes:
    return json.dumps({"Count": 1, "Results": [GASOLINE | row]}).encode()


def row(year: str, make: str, model: str, size: str, count: str, shape: str, **more: str) -> bytes:
    engine = {"DisplacementL": size, "EngineCylinders": count, "EngineConfiguration": shape}
    return answer(**({"ModelYear": year, "Make": make, "Model": model} | engine | more))


TEN = {
    "2015 Ford Mustang GT 5.0L V8": row(
        "2015", "FORD", "Mustang", "5.0", "8", "V-Shaped", Trim="GT"
    ),
    "2012 Chevrolet Silverado 5.3L V8": row(
        "2012", "CHEVROLET", "Silverado", "5.3", "8", "V-Shaped"
    ),
    "2010 Honda Civic LX 1.8L I4": row("2010", "HONDA", "Civic", "1.8", "4", "In-Line", Trim="LX"),
    "2017 Ford F-150 3.5L V6 turbo": row(
        "2017", "FORD", "F-150", "3.5", "6", "V-Shaped", Turbo="Yes", Trim="SuperCrew"
    ),
    "2011 GMC Sierra 6.6L V8 diesel turbo": row(
        "2011", "GMC", "Sierra", "6.599", "8", "V-Shaped", FuelTypePrimary="Diesel", Turbo="Yes"
    ),
    "2018 Subaru Outback 2.5L 4-cylinder": row(
        "2018", "SUBARU", "Outback", "2.5", "4", "Horizontally opposed (boxer)"
    ),
    "2014 Toyota Camry 2.5L I4": row("2014", "TOYOTA", "Camry", "2.494", "4", "In-Line"),
    "1998 Jeep Wrangler 4.0L I6": row("1998", "JEEP", "Wrangler", "4.0", "6", "In-Line"),
    "2020 BMW 330i 2.0L I4 turbo": row("2020", "BMW", "330i", "2.0", "4", "In-Line", Turbo="Yes"),
    "2019 Nissan Altima 2.5L": row("2019", "NISSAN", "Altima", "2.5", "", ""),
}


@pytest.mark.parametrize("vehicle", TEN)
def test_the_engine_is_right_for_ten(vehicle: str) -> None:
    car = vin.read(TEN[vehicle])
    assert car is not None
    assert car.text() == vehicle


def test_there_are_ten() -> None:
    assert len(TEN) == 10


@pytest.mark.parametrize(
    "body",
    [
        b"<html>",
        b"[]",
        b'{"Results": []}',
        b'{"Results": [1]}',
        b'{"Results": null}',
        answer(ModelYear="2015", Make="FORD"),
        answer(ModelYear="", Make="FORD", Model="Mustang"),
        answer(ModelYear="2015", Make="FORD", Model="Mustang", ErrorCode="1,400"),
        answer(ModelYear="2015", Make="FORD", Model="[click](http://x)"),
    ],
)
def test_an_answer_without_a_vehicle_is_no_vehicle(body: bytes) -> None:
    assert vin.read(body) is None


def test_the_check_digit() -> None:
    good = with_check_digit(1234)
    assert vin.is_valid(good)
    assert not vin.is_valid(good[:-1] + ("5" if good[-1] != "5" else "6"))
    assert not vin.is_valid(good[:-1])
    assert not vin.is_valid(good.replace("A", "O"))
    assert vin.is_valid("1" * 17)  # the known example: all ones


def service(handle: Callable[[httpx2.Request], httpx2.Response]) -> vin.VinService:
    return vin.VinService(httpx2.MockTransport(handle))


def ask(from_: vin.VinService, *numbers: str) -> list[Car | None]:
    async def all_of_them() -> list[Car | None]:
        return [await from_(number) for number in numbers]

    return asyncio.run(all_of_them())


def test_only_the_vin_goes_out_and_only_once() -> None:
    seen: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, content=TEN["2014 Toyota Camry 2.5L I4"])

    good = with_check_digit(77)
    wrong = good[:-1] + ("5" if good[-1] != "5" else "6")
    cars = ask(service(handle), good, good, wrong)
    assert [car.text() if car else None for car in cars] == ["2014 Toyota Camry 2.5L I4"] * 2 + [
        None
    ]
    assert [str(one.url) for one in seen] == [f"{vin.ADDRESS}{good}?format=json"]
    assert not seen[0].content
    assert "cookie" not in seen[0].headers


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(503),
        httpx2.Response(302, headers={"location": "https://elsewhere.example/"}),
        httpx2.Response(200, content=b"x" * (vin.MOST_BYTES + 1)),
    ],
)
def test_a_failure_is_no_answer_and_the_next_message_tries_again(response: httpx2.Response) -> None:
    calls: list[int] = []

    def handle(_: httpx2.Request) -> httpx2.Response:
        calls.append(1)
        if len(calls) == 1:
            return response
        return httpx2.Response(200, content=TEN["2014 Toyota Camry 2.5L I4"])

    good = with_check_digit(5)
    first, second = ask(service(handle), good, good)
    assert first is None
    assert second is not None


def test_no_connection_is_no_answer() -> None:
    def handle(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("no way", request=request)

    assert ask(service(handle), with_check_digit(6)) == [None]
