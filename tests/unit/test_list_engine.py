"""When a part number for one vehicle also fits the other (ADR-0048). Invented data only."""

import pytest

from estimator.workspace.vehicle import Car, knows_engine, same_known_engine


def car(engine: str, model: str = "Camaro", year: int | None = 2010) -> Car:
    return Car(year=year, make="Chevrolet", model=model, engine=engine)


@pytest.mark.parametrize("engine", ["6.2L", "6.2", "5L", "LS3", "V8 6.2L", "LT1 V8"])
def test_a_size_or_a_code_names_the_engine(engine: str) -> None:
    assert knows_engine(car(engine))


@pytest.mark.parametrize("engine", ["", "V8", "v6 turbo", "unknown", "not sure", "diesel", "?"])
def test_these_words_leave_the_engine_open(engine: str) -> None:
    assert not knows_engine(car(engine))


def test_the_size_may_stand_behind_the_model() -> None:
    assert knows_engine(car("", "Camaro 6.2"))


@pytest.mark.parametrize(
    ("one", "other"),
    [
        (car("6.2L"), car("6.2L", year=2012)),
        (car("6.2L"), car("6.2", year=None)),
        (car("6.2L"), car("6.2L V8")),
        (car("LS3"), car("ls3")),
        (car("6.2L"), Car(make="Chevy", model="camaro", engine="6.2 liter")),
    ],
)
def test_the_same_engine_whatever_the_year(one: Car, other: Car) -> None:
    assert same_known_engine(one, other)
    assert same_known_engine(other, one)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        (car("6.2L"), car("3.6L")),
        (car("6.2L"), car("")),
        (car(""), car("")),
        (car("V8"), car("V8")),
        (car("6.2L"), car("6.2L supercharged")),
        (car("6.2L"), car("LS3")),
        (car("6.2L"), car("6.2L", "Corvette")),
        (car("6.2L"), Car(make="Ford", model="Camaro", engine="6.2L")),
        (car("6.2L"), Car(engine="6.2L")),
    ],
)
def test_another_or_an_open_engine(one: Car, other: Car) -> None:
    assert not same_known_engine(one, other)
    assert not same_known_engine(other, one)
