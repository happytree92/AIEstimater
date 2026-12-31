"""Which words of the AI's may go out in a search (ADR-0047). Invented data only."""

import re
import time

import pytest

from estimator.tools.look_up import ForeignError, plain, search_text
from estimator.tools.shop_words import LONGEST, is_begun, is_named, words_of

# The jobs of the repo's own conversations, as an AI would write them.
OF_THE_TRADE = (
    *("Replace clutch and pilot bearing", "Front brake pads and rotors, hardware kit"),
    *("Replace water pump, belt and coolant", "Replace spark plugs"),
    *("Replace alternator", "Stage cam swap, valve springs, dyno tune"),
    *("Rebuild engine, spun bearing, machine shop work", "Stroker build on pump gas"),
    *("Reinstall downpipe", "Powder coat valve covers", "Replace bellhousing and slave cylinder"),
    *("Replace blower motor and cabin air filter", "Oil change, top off fluids"),
    *("Replace wiper blades and bulbs", "Replace seized caliper and braided lines"),
    *("Wheel alignment, mount and balance tires", "Reman transmission, new fluid"),
)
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
        ("Change oil, customer supplied filter, end links", ""),
        ("2 wheel drive conversion", "2 wheel drive"),
        ("Fit a 2JZGTE and an SR20DET", "a 2jzgte and an sr20det"),
        *((work, "") for work in OF_THE_TRADE),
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
        ("Clutch at 12 Oak St", "at 12 Oak St"),
        ("Clutch at 12 Main St", "at 12 Main St"),
        ("Clutch at 12 Elm Drive", "at 12 Elm Drive"),
        ("Clutch 7ABC123", "plate 7ABC123"),
        ("Clutch 7ABC-123", "plate 7ABC-123"),
        ("Clutch ABC 123", "plate ABC 123"),
        ("Clutch 40", "the clutch is $40"),
        ("Clutch 40", "the clutch is 40 bucks"),
        ("clutch " * 18, ""),
    ],
)
def test_anything_else_does_not(work: str, said: str) -> None:
    assert not goes(work, said)


NUMBERS = (
    *("89", "45.50", "12.99", "350", "450", "680", "913", "1950", "1,899", "eleven", "40"),
    *("nine hundred", "nineteen fifty", "ninety", "two grand", "a thousand", "nine fifty"),
    *("four eighty", "8.99", "fifteen"),
)


@pytest.mark.parametrize("price", NUMBERS)
@pytest.mark.parametrize("said", ["the clutch kit sells at {}", "clutch kit {}", "{} for the kit"])
def test_a_price_of_the_owners_does_not_go_out(price: str, said: str) -> None:
    told = said.format(price)
    for work in ("Replace clutch kit {}", "Clutch kit sells at {}", "Replace {} clutch kit"):
        if work.format("X") == "Replace X clutch kit" and price in ("350", "eleven", "40", "1950"):
            continue  # "350 clutch kit" and "11 clutch kits" are what an owner says of a job
        assert not goes(work.format(price), told), work
    for engine in ("5.0L {}", "5.0L sell at {}", "{}"):
        vehicle = f"2015 Ford Mustang GT {engine.format(price)}"
        if engine == "{}" and price in ("350", "1950"):
            continue  # as an engine or a year would be written
        assert not goes("Replace clutch", told, vehicle=vehicle), engine


@pytest.mark.parametrize(
    ("work", "said"),
    [
        ("Clutch, PO box 12", "PO box 12"),
        ("Clutch, gate code 71", "gate code 71"),
        ("Clutch, invoice 21", "invoice 21"),
        ("Clutch 55-50-10", "55-50-10"),
        ("Clutch unit 12", "unit 12"),
        ("Fit 680 clutch kit", "the 680 clutch kit"),
        ("Fit 89 pads", "the 89 pads"),
        ("Clutch kit 2.5k", "clutch kit 2.5k"),
    ],
)
def test_a_number_that_counts_nothing_stays(work: str, said: str) -> None:
    assert not goes(work, said)


@pytest.mark.parametrize(
    ("work", "said"),
    [
        ("Replace ball joints and tie rod ends", ""),
        ("Repair instrument cluster", ""),
        ("Install 3.73 gears in rear differential", "3.73 gears please"),
        ("Rebuild 350", "rebuild the 350"),
        ("Rebuild small block 350", "small block 350"),
        ("Bore .030 over, 4.030 pistons", ".030 over, 4.030 pistons"),
        ("Fit Dana 44 rear axle", "a dana 44"),
        ("Install stage 2 clutch", "stage 2 clutch"),
        ("Diagnose misfire on cylinder 4", "misfire on cylinder 4"),
        ("Replace four struts", "all four struts"),
        ("Flush coolant, 50/50 mix", "50/50 mix"),
        ("Install 12 bolt rear end", "12 bolt"),
        ("Fit TH400 transmission", "th-400"),
        ("Fit TH 400 transmission", "a th400"),
        ("Fit head studs, 7/16 inch", "7/16 inch studs"),
        ("LS swap", ""),
        ("Replace 24 valves and 16 lug nuts", "24 valves, 16 lug nuts"),
        ("LS3 swap with T56 Magnum", ""),
        ("AFM delete, DOD delete kit", ""),
        ("Service Haldex and quattro differential", ""),
    ],
)
def test_more_ordinary_work(work: str, said: str) -> None:
    assert goes(work, said)


VEHICLES = """2013 Audi A4 2.0L TFSI
    2002 Porsche 911 Carrera 3.6L
    1967 Ford Mustang fastback 289 V8
    1995 Toyota Supra 3.0L 2JZ-GTE
    1985 Chevrolet Corvette 5.7L TPI
    1999 Mazda MX-5 Miata 1.8L
    2018 Ford Mustang GT 5.0L Coyote V8
    2005 Cadillac Escalade 6.0L LQ9
    2016 Chevrolet Camaro SS 6.2L LT1
    2019 Ram 1500 Big Horn 5.7L Hemi V8 eTorque
    2015 Dodge Challenger SRT Hellcat 6.2L supercharged
    2006 Ram 2500 5.9L Cummins 24V
    2004 Chevrolet Silverado 2500HD 6.6L Duramax LB7
    2011 Chevrolet Silverado 3500HD 6.6L Duramax LML
    2003 Ford F-250 Super Duty 6.0L Power Stroke
    2000 Ford F-350 7.3L Power Stroke diesel
    2017 Ford Explorer Sport 3.5L EcoBoost V6
    1999 GMC Sierra 1500 5.7L Vortec V8
    2008 Honda Civic Si 2.0L K20Z3 i-VTEC
    2002 Honda S2000 F20C
    1994 Honda Accord EX 2.2L VTEC
    2006 Subaru Impreza WRX STI EJ257
    2015 Subaru WRX FA20
    2005 Nissan 350Z VQ35DE
    1995 Nissan 240SX SR20DET
    2003 Toyota Tacoma 3.4L 5VZ-FE V6
    1994 Toyota 4Runner SR5 22RE
    2011 BMW 335i N55
    2008 BMW M3 S65 V8
    2016 Volkswagen Golf GTI 2.0L TSI
    2012 Volkswagen Jetta TDI 2.0L diesel
    2010 Mercedes-Benz E350 4MATIC 3.5L V6
    2013 Lexus IS 250 2.5L V6
    2009 Pontiac G8 GT 6.0L V8
    1970 Chevrolet Chevelle SS 454
    1969 Dodge Charger R/T 440 Magnum
    1970 Plymouth Barracuda 426 Hemi
    1968 Chevrolet Camaro 327 small block
    1978 Pontiac Trans Am 6.6L 400 V8
    1987 Buick Grand National 3.8L turbo V6
    1993 Jeep Grand Cherokee 4.0L inline 6
    2012 Jeep Wrangler Unlimited Rubicon 3.6L Pentastar
    2014 Chrysler 300 5.7L Hemi
    2012 Fiat 500 Abarth 1.4L turbo
    2021 Ford Bronco Badlands 2.7L EcoBoost
    2020 Chevrolet Corvette Stingray 6.2L LT2
    2016 Mini Cooper S Clubman 2.0L turbo
    2014 Hyundai Genesis Coupe 3.8L GDI
    2018 Kia Stinger GT 3.3L twin turbo
    2007 Mazdaspeed 3 2.3L DISI turbo
    2011 Mitsubishi Lancer Evolution X 4B11T
    1979 Ford F-150 351M
    1966 Ford Fairlane 390 V8
    1957 Chevrolet Bel Air 283 V8
    2010 Toyota FJ Cruiser 4.0L V6
    2022 Hyundai Palisade Calligraphy 3.8L
    2015 Volvo S60 T5
    2004 Volvo V70 R
    2019 Tesla Model Y Long Range
    2008 Saturn Vue 3.5L V6
    1998 Chevrolet Camaro Z28 5.7L LS1
    2006 Chevrolet Trailblazer SS LS2
    2012 Ford Transit Connect 2.0L
    2003 Lincoln Town Car 4.6L V8
    2005 Ford Crown Victoria Police Interceptor 4.6L
    2016 Jaguar F-Type R 5.0L supercharged
    2017 Alfa Romeo Giulia Quadrifoglio 2.9L twin turbo
    2014 Land Rover Range Rover Sport 5.0L"""


@pytest.mark.parametrize("vehicle", [line.strip() for line in VEHICLES.split("\n")])
def test_common_vehicles_go_out(vehicle: str) -> None:
    """The AI may write the engine and the trim out. A model of letters and digits is said."""
    said = " ".join(re.sub(r"\b[\d.]+L?\b", "", " ".join(vehicle.split()[1:4])).split())
    assert goes("Replace clutch", said, vehicle=vehicle)


@pytest.mark.parametrize(
    ("vehicle", "said", "fine"),
    [
        ("2008 Lexus RX 350 3.5L V6", "rack on a 2008 Lexus RX350", True),
        ("2008 Lexus RX350 3.5L V6", "rack on a 2008 Lexus RX 350", True),
        ("2008 Lexus RX-350 3.5L V6", "rack on a 2008 Lexus RX350", True),
        ("2012 Zorb Lax", "a zorblax", True),
        ("2012 Zorblax", "a zorb-lax", True),
        ("2005 Ford Mustang ABC 1234", "abc1234", False),
        ("1998 Chevrolet Camaro 5.7L 350", "", True),
        ("1998 Chevrolet Camaro 5.7L 450", "", False),
        ("2015 Porsche 911 3.8L", "ims bearing", True),
        ("2015 Ford Mustang 911", "", False),
    ],
)
def test_a_word_with_other_gaps_is_the_same(vehicle: str, said: str, fine: bool) -> None:
    assert goes("Replace clutch", said, vehicle=vehicle) is fine


OLD = words_of("2015 ford mustang gt replace clutch")
BRAKES = words_of("2010 ford f-150 replace front brake pads")


@pytest.mark.parametrize(
    ("now", "said", "fine"),
    [
        (OLD, ["yes"], False),
        (OLD, ["yes", "go ahead", "ok, replace it"], False),
        (OLD, [], False),
        (OLD, ["one more clutch"], True),
        (OLD, ["I have a new one"], True),
        (BRAKES, ["yes"], False),
        (BRAKES, ["now brakes on a 2010 F-150"], True),
        (BRAKES, ["another car"], True),
        ([*BRAKES, "zorblax"], ["now brakes on a 2010 F-150"], False),
    ],
)
def test_a_new_quote_has_to_be_named(now: list[str], said: list[str], fine: bool) -> None:
    assert is_begun(OLD, now, plain(said)) is fine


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
        ("2015 Ford Mustang 5.5 5.0 1.0 4.4", "", False),
        ("2015 Ford Mustang 2016 2017", "", False),
        ("2015 Ford Mustang 2016", "2015 or 2016", False),
        ("2015 Ford 250 350 450", "", False),
        ("2015 Ford Mustang 913", "sell the mustang kit at $913", False),
        ("2015 Ford Mustang 913", "the mustang kit is 913", False),
        ("2015 Ford Mustang 350", "the kit is $350", False),
        ("2015 Ford Mustang 350", "the kit is 350 bucks", False),
        ("2015 Ford Mustang 350", "$350 for the kit, and it has a 350 in it", True),
        ("2015 Ford Mustang 5.7L 350", "$350 for the kit", False),
        ("2015 Ford Mustang 5.5L", "the kit is $5.5", False),
        ("2015 Ford 500", "the kit is $500", False),
        ("2015 Ford Mustang 1500", "the kit is $1,500", False),
        ("2015 Ford Mustang 350", "", True),
        ("2015 Peterbilt 379", "a 2015 peterbilt 379", True),
        ("2012 Mazda 3 2.0L", "2012 mazda 3", True),
        ("2020 Tesla Model 3", "2020 tesla model 3", True),
        ("2017 Mazda CX-5 2.5L I4", "", True),
        ("2008 Chevrolet Silverado 1500 5.3L V8 4WD", "", True),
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


@pytest.mark.parametrize("piece", ["9", "9,", "ab", "sells at ", "9 ", "rx 350 ", "a-"])
def test_a_long_message_does_not_keep_it_busy(piece: str) -> None:
    start = time.perf_counter()
    goes("Replace clutch", *[(piece * 20_000)[:20_000]] * 3)
    assert time.perf_counter() - start < 5
