"""Two vehicles are compared by their fields, never by a label (docs/ROADMAP.md, change 2.3)."""

import re
from decimal import Decimal
from itertools import permutations

import pytest
from pydantic import ValidationError

from estimator.workspace.vehicle import Car, Match, compare, differs, numbers_written


def car(year: int | None, make: str, model: str, engine: str = "") -> Car:
    return Car(year=year, make=make, model=model, engine=engine)


TRUCK = car(2016, "Ford", "F-150", "5.0L")


@pytest.mark.parametrize(
    ("one", "other"),
    [
        # Case, spaces and hyphens say nothing.
        (car(2016, "Ford", "F-150"), car(2016, "Ford", "F150")),
        (car(2016, "Ford", "F-150"), car(2016, " FORD ", "f 150")),
        (car(2015, "Mercedes-Benz", "C300"), car(2015, "mercedes benz", "C 300")),
        # Two names for one make.
        (car(2016, "Chevy", "Silverado 1500"), car(2016, "Chevrolet", "Silverado 1500")),
        (car(2012, "VW", "Jetta"), car(2012, "Volkswagen", "Jetta")),
        # The trim in either box.
        (car(2015, "Ford", "Mustang", "GT"), car(2015, "Ford", "Mustang GT")),
        (car(2016, "Ford", "F-150 XLT", "5.0L"), car(2016, "Ford", "F-150", "XLT 5.0L")),
        # The make in the model box, or only there.
        (car(2016, "Ford", "Ford F-150"), car(2016, "Ford", "F-150")),
        (car(2016, "", "Ford F-150"), car(2016, "Ford", "F-150")),
        (car(2016, "Ram", "Ram 1500"), car(2016, "Ram", "1500")),
        (car(2016, "Mazda", "Mazda3"), car(2016, "Mazda", "3")),
        (car(2016, "Chevy", "Silverado 2500"), car(2016, "Chevy", "Silverado 2500HD")),
        (car(2016, "Chevy", "Silverado 2500 HD"), car(2016, "Chevy", "Silverado 2500HD")),
        (car(2008, "GMC", "Sierra 4500"), car(2008, "GMC", "Sierra 4500HD")),
        (car(2016, "Chevrolet", "Chevy Silverado 1500"), car(2016, "Chevy", "Silverado 1500")),
        # One engine, written in different ways.
        (car(2015, "Ford", "Mustang", "5.0"), car(2015, "Ford", "Mustang", "5.0L")),
        (car(2015, "Ford", "Mustang", "5.0"), car(2015, "Ford", "Mustang", "5.0L V8")),
        (car(2015, "Ford", "Mustang", "5.0L"), car(2015, "Ford", "Mustang", "5.0 l v8")),
    ],
)
def test_the_same_vehicle_written_in_two_ways(one: Car, other: Car) -> None:
    for quote, job in permutations((one, other)):
        assert compare(quote, job) == "same"
        assert differs(quote, job) == ""


@pytest.mark.parametrize(
    ("quote", "job", "said"),
    [
        # What only the past job says. The quote may turn out to be another one.
        (car(2018, "Toyota", "Camry"), car(2018, "Toyota", "Camry LE"), "LE"),
        (car(2015, "Ford", "Mustang"), car(2015, "Ford", "Mustang", "2.3L"), "2.3L"),
        (car(2015, "Ford", "Mustang"), car(None, "Ford", "Mustang"), "year not entered"),
        (car(2015, "Ford", "Mustang", "V8"), car(2015, "Ford", "Mustang"), "engine not entered"),
        (car(2022, "Ford", "F-150", "Lightning"), car(2022, "Ford", "F-150"), "engine not entered"),
        (
            car(2015, "Ford", "Mustang", "5.0L"),
            car(None, "Ford", "Mustang"),
            "year and engine not entered",
        ),
        # One size, and a word that names another engine.
        (car(2018, "VW", "Jetta", "2.0"), car(2018, "VW", "Jetta", "2.0 TDI"), "2.0 TDI"),
        (
            car(2020, "Chevy", "Silverado 2500", "6.6L Duramax"),
            car(2020, "Chevy", "Silverado 2500", "6.6L"),
            "6.6L Duramax",
        ),
        (car(2016, "Chevy", "Silverado 1500"), car(2016, "Chevy", "Silverado 1500 Z71"), "Z71"),
        (car(2022, "Ford", "F-150"), car(2022, "Ford", "F-150", "Lightning"), "Lightning"),
        (
            car(2015, "Ford", "Mustang", "5.0L V8"),
            car(2015, "Ford", "Mustang GT", "5.0L"),
            "GT",
        ),
    ],
)
def test_what_is_not_certain_is_said(quote: Car, job: Car, said: str) -> None:
    assert compare(quote, job) == compare(job, quote) == "same"
    assert said in differs(quote, job)
    assert ", not " not in differs(quote, job), "that would claim to know"


def test_what_only_the_quote_says_needs_no_word() -> None:
    """A common trim, or the number of cylinders of an engine whose size is known."""
    known = car(2015, "Ford", "Mustang GT", "5.0L")
    assert differs(known, car(2015, "Ford", "Mustang", "5.0L")) == ""
    assert differs(car(2015, "Ford", "Mustang GT"), car(2015, "Ford", "Mustang")) == ""
    assert differs(known, car(2015, "Ford", "Mustang", "5.0L V8")) == "", "the size settles it"


@pytest.mark.parametrize(
    ("quote", "job", "expected", "said"),
    [
        (TRUCK, car(2014, "Ford", "F-150", "5.0L"), "other_year", ("2014", "2016")),
        # The year is said even when the engine differs too.
        (TRUCK, car(2014, "Ford", "F150", "3.5L"), "other_year", ("2014", "2016")),
        (
            car(2015, "Ford", "Mustang", "5.0L V8"),
            car(2015, "Ford", "Mustang", "2.3L"),
            "other_engine",
            ("2.3L", "5.0L"),
        ),
        # A trim in the model box still speaks against another engine.
        (
            car(2015, "Ford", "Mustang GT"),
            car(2015, "Ford", "Mustang", "2.3L EcoBoost"),
            "other_engine",
            ("EcoBoost", "GT"),
        ),
        # A longer name may be a trim that the app doesn't know, or another model.
        (
            car(2015, "Toyota", "Camry"),
            car(2015, "Toyota", "Camry Solara"),
            "other_engine",
            ("Camry Solara", "Camry"),
        ),
        (
            car(2016, "Ford", "Transit"),
            car(2016, "Ford", "Transit Connect"),
            "other_engine",
            ("Transit Connect", "Transit"),
        ),
        # These trims also name longer models.
        (
            car(2016, "GMC", "Yukon XL"),
            car(2016, "GMC", "Yukon"),
            "other_engine",
            ("Yukon", "Yukon XL"),
        ),
        # One size, and two names for the engine.
        (
            car(2016, "Ford", "F-150", "3.5L V6"),
            car(2016, "Ford", "F-150", "3.5L EcoBoost"),
            "other_engine",
            ("3.5L EcoBoost", "3.5L V6"),
        ),
        (
            car(2012, "VW", "Jetta", "2.0 TDI"),
            car(2012, "VW", "Jetta", "2.0 gas"),
            "other_engine",
            ("2.0 gas", "2.0 TDI"),
        ),
        # Two trims, in the model box or beside it.
        (
            car(2016, "Ford", "F-150 XLT"),
            car(2016, "Ford", "F-150 Lariat"),
            "other_engine",
            ("Lariat", "XLT"),
        ),
        (
            car(2018, "Toyota", "Camry LE"),
            car(2018, "Toyota", "Camry", "SE"),
            "other_engine",
            ("SE", "LE"),
        ),
        (car(2016, "Tesla", "Model S"), car(2016, "Tesla", "Model X"), "other", ("X", "S")),
        (
            car(2004, "Chevy", "Silverado 1500"),
            car(2004, "Chevy", "Silverado 1500HD"),
            "other",
            ("1500HD", "1500"),
        ),
        (
            car(2016, "Jeep", "Grand Cherokee"),
            car(2016, "Jeep", "Cherokee"),
            "other",
            ("Cherokee", "Grand Cherokee"),
        ),
        (TRUCK, car(2016, "Ford", "F-250", "5.0L"), "other", ("F-250", "F-150")),
        (TRUCK, car(2014, "Ford", "F-250", "5.0L"), "other", ("F-250", "F-150")),
        (car(2016, "Ford", "E-350"), car(2016, "Ford", "F-350"), "other", ("F-350", "E-350")),
        (
            car(2016, "Chevrolet", "Silverado 1500"),
            car(2016, "Chevrolet", "Silverado 2500"),
            "other",
            ("2500", "1500"),
        ),
        # The number is the size of the truck, so a missing one is not only a trim.
        (
            car(2016, "Chevrolet", "Silverado 1500"),
            car(2016, "Chevrolet", "Silverado"),
            "other",
            ("Silverado", "1500"),
        ),
        (car(2016, "Ram", "1500"), car(2016, "GMC", "1500"), "other", ("GMC", "Ram")),
    ],
)
def test_what_differs_is_said_in_words(
    quote: Car, job: Car, expected: Match, said: tuple[str, str]
) -> None:
    """The past job comes first, such as "2014, not 2016"."""
    assert compare(quote, job) == compare(job, quote) == expected
    of_job, of_quote = map(re.escape, said)
    assert re.search(f"{of_job}.*, not .*{of_quote}", differs(quote, job))
    assert re.search(f"{of_quote}.*, not .*{of_job}", differs(job, quote))
    if expected == "other_year":
        assert differs(quote, job) == "2014, not 2016"


@pytest.mark.parametrize(
    "gap", [car(None, "", ""), car(2016, "", ""), car(2016, "Ford", ""), car(2016, "", "F-150")]
)
def test_an_empty_field_is_never_the_same_vehicle(gap: Car) -> None:
    """Without a make and a model there is nothing to compare, not even with itself."""
    for quote, job in ((TRUCK, gap), (gap, TRUCK), (gap, gap)):
        assert compare(quote, job) != "same"
        assert differs(quote, job)


def test_a_half_filled_vehicle_is_not_called_empty() -> None:
    assert differs(TRUCK, car(None, "", "")) == "vehicle not entered"
    assert differs(TRUCK, car(2016, "", "F-150")) == "make or model not entered"
    assert differs(TRUCK, car(2016, "Ford", "")) == "make or model not entered"


@pytest.mark.parametrize(
    ("vehicle", "text"),
    [
        (car(2015, "Ford", "Mustang GT", "5.0L"), "2015 Ford Mustang GT 5.0L"),
        (car(2015, " Ford", "Mustang ", "GT 5.0L"), "2015 Ford Mustang GT 5.0L"),
        (car(2016, "Ford", "F-150"), "2016 Ford F-150"),
        (car(None, "Ford", "F-150"), "Ford F-150"),
        (car(None, "", ""), ""),
    ],
)
def test_the_display_text_leaves_out_what_is_unknown(vehicle: Car, text: str) -> None:
    assert vehicle.text() == text


def test_a_year_must_be_a_real_model_year() -> None:
    for year in (1932, 2027):
        assert car(year, "Ford", "Coupe").year == year
    for year in (0, 15, 2099, 20155):
        with pytest.raises(ValidationError):
            car(year, "Ford", "Coupe")


@pytest.mark.parametrize(
    ("said", "number"),
    [
        *(("the 5.0", "5.0"), ("the 5.0L V8", "5.0"), ("a 5.0 l", "5.0"), ("5L", "5.0")),
        *(("2015 Mustang", "2015"), ("08 Silverado", "2008"), ("my '98 Camry", "1998")),
    ],
)
def test_a_year_or_engine_is_given_however_it_is_written(said: str, number: str) -> None:
    assert Decimal(number) in numbers_written([said])
