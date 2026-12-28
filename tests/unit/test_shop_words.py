"""Which words of the AI's may go out in a search (ADR-0047). Invented data only."""

import pytest

from estimator.tools.look_up import ForeignError, plain, search_text
from estimator.tools.shop_words import LONGEST, is_named, words_of

CAR = "2015 Ford Mustang GT 5.0L"


def goes(work: str, *said: str, vehicle: str = CAR) -> bool:
    try:
        text = search_text(vehicle, work, "parts", said=said)
    except ForeignError:
        return False
    return work.rstrip(".") in text


@pytest.mark.parametrize(
    ("work", "said"),
    [
        ("Replace clutch and rear main seal.", ""),
        ("Removing and swapping the driver's side CV axle", ""),
        ("R&R water pump, thermostat/hoses", ""),
        ("Build 408 stroker", "a 408 stroker"),
        ("Rebuild 5.3L", "rebuild the 5.3"),
        ("LS1 408ci stroker long block", "408 stroker"),
        ("Timing chain, phasers & VVT solenoids", "timing chain and phasers"),
        ("Fit T56 gearbox", "put in a T-56"),
        ("Fit T-56 gearbox", "put in a T56"),
        ("918 springs", "with 918 springs"),
        ("Fit Zorblax shifter", "I want the zorblax"),
        ("4 brake pads, .040 over", "4 pads and .040 over"),
        ("Fit camshaft from a 2007 Silverado 1500HD", "from an 07 silverado 1500"),
        ("Clutch for this 2015 Mustang", ""),
    ],
)
def test_ordinary_work_goes_out(work: str, said: str) -> None:
    assert goes(work, said)


@pytest.mark.parametrize(
    ("work", "said"),
    [
        ("Replace clutch for Marlow", ""),
        ("Replace clutch 408", ""),
        ("Replace clutch 913", "sell the clutch at $913"),
        ("Replace clutch 1899", "it was 1899"),
        ("Fit QVX-30110", "use QVX-30110"),
        ("Fit QVX 30110", "use QVX 30110"),
        ("Fit QVX30110", "use QVX30110"),
        ("Clutch at marlow.example", "marlow example"),
        ("Clutch marlow.example/kit", "marlow example"),
        ("Clutch //kit", ""),
        ("Clutch eleven hundred", ""),
        ("Clutch $5", "5"),
        ("Clutch \u4e2d", ""),
        ("Clutch =kit", ""),
        ("clutch " * 18, ""),
    ],
)
def test_anything_else_does_not(work: str, said: str) -> None:
    assert not goes(work, said)


def test_the_work_may_be_so_long() -> None:
    work = "clutch " * (LONGEST // 7) + "x"
    assert goes(work, "x")
    assert not goes("clutch " + work, "x")


@pytest.mark.parametrize(
    ("vehicle", "said", "fine"),
    [
        ("2010 Chevrolet Camaro SS 6.2L V8", "", True),
        ("2004 Pontiac GTO LS1", "", True),
        ("2014 BMW 328i", "a 14 bmw 328i", True),
        ("2014 BMW 328i", "", False),
        ("2019 Ford F-150 XLT 3.5L EcoBoost", "", True),
        ("2008 Chevrolet Silverado 2500HD", "2500hd", True),
        ("2005 Subaru Impreza WRX 2.0L turbo", "", True),
        ("2004 Pontiac GTO 408ci stroker", "408 stroker for a gto", True),
        ("2015 Zorblax", "", False),
        ("2015 Zorblax", "a 2015 Zorblax", True),
        ("2015 Ford Mustang 30110", "30110", False),
    ],
)
def test_the_vehicle(vehicle: str, said: str, fine: bool) -> None:
    assert goes("Replace clutch", said, vehicle=vehicle) is fine


@pytest.mark.parametrize(
    ("before", "now", "said", "named"),
    [
        ("Replace clutch", "Clutch, replace", "", True),
        ("Replace clutch", "Replace clutch and flywheel", "thanks", False),
        ("Replace clutch", "Replace clutch and flywheel", "the flywheel too", True),
        (
            "Replace clutch",
            "Replace timing chain and cam phasers",
            "timing chain and phasers",
            True,
        ),
        ("Replace clutch", "Replace camshaft", "make it the cam", True),
        ("Replace clutch", "Replace Zorblax flywheel", "the flywheel too", False),
        ("Replace clutch and flywheel", "Replace clutch", "thanks", False),
        ("Replace clutch and flywheel", "Replace clutch", "just the clutch", True),
        ("2015 Mustang clutch", "2007 Mustang clutch", "it's an 07 mustang", True),
    ],
)
def test_another_job_has_to_be_named(before: str, now: str, said: str, named: bool) -> None:
    old, new = (words_of(*plain([text])) for text in (before, now))
    assert is_named(old, new, plain([said])) is named
