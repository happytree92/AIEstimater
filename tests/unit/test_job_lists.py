"""What a job list keeps, which one fits, and what code says about it (ADR-0048).

Invented data only.
"""

import contextlib
import time
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

import pytest

from estimator.tools.held import hold
from estimator.tools.job_lists import (
    _TIME,
    Draft,
    JobList,
    ListLine,
    RefusedListError,
    adds_to,
    called,
    covers,
    draft,
    fitting,
    for_own_car,
    for_vehicle,
    forgotten_text,
    is_clear,
    maybe_twice,
    offer_text,
    same_draft,
    saved_text,
    standing,
    unclear_text,
    used_text,
    which_text,
)
from estimator.tools.list_words import Command, read
from estimator.workspace.documents import Document, Entry, Held, Listed, Suggested
from estimator.workspace.listed import cars_left, on_other_car, without_numbers
from estimator.workspace.vehicle import Car
from tests.unit.test_quickbooks import AREA_PHONE, PHONE, VIN

CAMARO = Car(year=2010, make="Chevrolet", model="Camaro", engine="6.2L")
MUSTANG = Car(year=2015, make="Ford", model="Mustang", engine="5.0L")
CAM = Command("cam list", "")


def entry(description: str, kind: Any = "part", **values: Any) -> Entry:
    known: dict[str, Any] = {"line_id": "L1", "kind": kind, "taxable": True, "quantity": "1"}
    return Entry.model_validate(known | {"description": description} | values)


def quote(
    *lines: Entry, work: str = "Cam swap", car: Car | None = CAMARO, customer: str = ""
) -> Document:
    vehicle = car.text() if car else "Some car"
    return Document(brief=work, vehicle=vehicle, car=car, customer=customer, lines=lines)


def make(doc: Document, command: Command = CAM) -> Draft:
    return draft(command, doc, {})


def kept(line: Entry, **listed: Decimal) -> ListLine:
    (found,) = draft(CAM, quote(line), listed).lines
    return found


def part(description: str, code: str = "", quantity: str | None = "1") -> ListLine:
    count = None if quantity is None else Decimal(quantity)
    return ListLine(kind="part", description=description, code=code, quantity=count)


def job_list(
    name: str = "cam list",
    work: str = "Cam swap",
    car: Car = CAMARO,
    lines: Sequence[ListLine] = (part("Camshaft XCM-228", "XCM-228"), part("Lifters", "", "16")),
    number: int = 1,
    *,
    aside: bool = False,
) -> JobList:
    return JobList(number, name, work, car, tuple(lines), aside)


# --- What is kept of a line ------------------------------------------------------------


def test_only_these_fields_are_kept() -> None:
    line = entry(
        "Rear main seal",
        code="GKT-7781",
        unit="ea",
        quantity="2",
        unit_price="31.00",
        unit_cost="18.00",
        markup_percent="25",
        source="You wrote \u201c31\u201d",
        catalogue_id="7003",
        reference="R",
        concern="C",
    )
    assert kept(line).model_dump(mode="json") == {
        "kind": "part",
        "description": "Rear main seal",
        "code": "GKT-7781",
        "unit": "ea",
        "quantity": "2",
    }


@pytest.mark.parametrize("quantity", ["16", "16.0", "2.5000", "10"])
def test_a_quantity_is_written_in_one_way(quantity: str) -> None:
    written = kept(entry("Lifters", quantity=quantity)).model_dump(mode="json")["quantity"]
    assert written == quantity.rstrip("0").rstrip(".") if "." in quantity else quantity


def test_a_suggested_quantity_is_left_blank_and_named() -> None:
    line = entry("Spark plug", quantity=None, suggested=Suggested(quantity=Decimal(8)))
    found = make(quote(line))
    assert found.lines[0].quantity is None
    assert found.blank == ("Spark plug",)


def test_a_quantity_from_a_list_is_kept_while_it_is_the_same() -> None:
    line = entry("Spark plug", quantity=None, suggested=Suggested(quantity=Decimal(8)))
    assert kept(line, L1=Decimal("8.0")).quantity == 8
    assert kept(line, L1=Decimal(6)).quantity is None
    assert kept(line, L2=Decimal(8)).quantity is None


def test_labor_and_hours_have_no_quantity() -> None:
    work = entry("Install camshaft", "labour", unit="hr", quantity="18.25", hours_confirmed=True)
    assert kept(work).quantity is None
    for unit in ("hr", "HRS", "Hours", "hour", "h", "Flat hours", "hrs."):
        assert kept(entry("Dyno", "service", unit=unit, quantity="3")).quantity is None, unit
    for unit in ("ea", "qt", "shaft", ""):
        assert kept(entry("Dyno", "service", unit=unit, quantity="3")).quantity == 3, unit
    assert make(quote(work)).blank == (), "hours are never kept, so nothing is missing"


def test_a_part_that_the_customer_supplied_is_an_ordinary_one() -> None:
    found = make(quote(entry("Seal", "customer_supplied")))
    assert found.lines[0].kind == "part"
    assert found.supplied == ("Seal",)


def test_a_fee_is_not_kept() -> None:
    found = make(quote(entry("Disposal", "fee"), entry("Seal")))
    assert [line.description for line in found.lines] == ["Seal"]


def test_a_line_that_waits_keeps_nothing_of_the_price() -> None:
    held = Held(words="44 to 46", message=0)
    assert "44" not in kept(entry("Seal", held=held)).model_dump_json()


# --- What is refused -------------------------------------------------------------------


def refusal(*lines: Entry, command: Command = CAM, **values: Any) -> str:
    with pytest.raises(RefusedListError) as caught:
        draft(command, quote(*lines, **values), {})
    return str(caught.value)


@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("Springs $450", "a price"),
        ("Springs 450 dollars", "a price"),
        ("Springs 450-dollar", "a price"),
        ("Springs, four hundred bucks", "a price"),
        ("Springs \u20ac450", "a price"),
        ("Springs 2 grand", "a price"),
        ("Springs cost 450", "a price"),
        ("Springs price: 450", "a price"),
        ("Springs sold for 450", "a price"),
        ("Springs @ 450", "a price"),
        ("Springs 1,250.00", "a price"),
        ("Springs 450.00 each", "a price"),
        ("Springs, MSRP 450", "a price"),
        ("Fit springs 18 hrs", "working time"),
        ("Fit springs 18.25hr", "working time"),
        ("Fit springs 18HR", "working time"),
        ("Fit springs 280 hr", "working time"),
        ("Fit springs 18.25h", "working time"),
        ("Fit springs, eighteen hours", "working time"),
        ("Fit springs, an hour and a half", "working time"),
        ("Fit springs, half an hour", "working time"),
        ("Fit springs 90 minutes", "working time"),
        ("Fit springs two days", "working time"),
        ("Fit springs, hours: 18", "working time"),
        ("Cam swap labor 18.25", "working time"),
        ("Fit springs 18 h", "working time"),
        ("Fit springs, 18 h labor", "working time"),
        ("Fit springs, 18 book hours", "working time"),
        ("Fit springs (18 flat-rate hrs)", "working time"),
        ("Fit springs 18 (hours)", "working time"),
        ("Fit springs, eighteen shop hours", "working time"),
        ("Fit springs 18 book", "working time"),
        ("18 h, fit springs", "working time"),
        ("Fit springs 10-12 hrs", "working time"),
        (f"Springs for {VIN}", "a VIN"),
        (f"Springs for {VIN.lower()}", "a VIN"),
        ("Springs quillax@example.com", "an email address"),
        ("Springs quillax@example", "an email address"),
        (f"Springs {PHONE}", "a phone number"),
        (f"Springs {AREA_PHONE}", "a phone number"),
        ("Springs " + "555" * 2 + "0142", "a phone number"),
        ("Springs for Quillax Example", "the customer's name"),
        ("QUILLAX springs", "the customer's name"),
        ("quillax\u2019s springs", "the customer's name"),
        ("Quillaxs springs", "the customer's name"),
        ("Springs (Qu\u00edllax)", "the customer's name"),
        ("Springs Quillax-2", "the customer's name"),
    ],
)
def test_a_private_name_is_refused_with_its_line_and_reason(name: str, why: str) -> None:
    said = refusal(entry("Seal"), entry(name), customer="Quillax Example")
    assert "line 2" in said.casefold()
    assert why in said
    assert "quillax" not in said.casefold(), "the message doesn't repeat it"


@pytest.mark.parametrize(
    "name",
    [
        "Total seal ring set 4.030",
        "Gears 3.73",
        "5W-30 engine oil",
        "Valve springs 130 lb @ 1.800 in",
        "Dyno tune @ 22 psi",
        "Hour meter",
        "Camshaft XR282HR",
        "Camshaft XR282HR-10",
        "Camshaft XR-282HR",
        "Camshaft XR2.5HR",
        "Camshaft 280HR",
        "Camshaft 280HR-10",
        "Tire 225/45R17 91H",
        "Bulb H7 55W",
        "2 book holders",
        "1999 Grand Cherokee mount",
        "Bolts, 8 cad plated",
        "5 minute epoxy",
        "Head studs 7/16",
        "12 point bolts",
        "Pushrods 7.400",
        "Camshaft 228/236 .588",
        "Time slip holder",
        "408 stroker kit",
        "Cost effective pads",
        "Labor, remove 2 heads",
        "Pay attention: torque to yield bolts",
    ],
)
def test_sizes_and_other_numbers_are_fine(name: str) -> None:
    assert kept(entry(name)).description == name


@pytest.mark.parametrize("code", ["XR282HR", "XR282HR-10", "XR-282HR"])
def test_a_cam_number_is_no_working_time(code: str) -> None:
    assert kept(entry(f"Camshaft {code}", code=code)).code == code


def test_a_part_number_may_look_like_a_phone_number() -> None:
    number = "555" * 2 + "0142"
    line = kept(entry(f"Gasket {number}", code=number))
    assert (line.description, line.code) == (f"Gasket {number}", number)
    assert kept(entry("Gasket", code=PHONE)).code == PHONE


@pytest.mark.parametrize("code", ["quillax@example.com", "$450", "18.25 hours", VIN, "Quillax-1"])
def test_other_private_things_in_a_part_number(code: str) -> None:
    assert "line 1" in refusal(entry("Seal", code=code), customer="Quillax Example").casefold()


@pytest.mark.parametrize(
    "piece",
    ["1 ", "a@", "quillax ", "half ", "( ", "-", "12-", "a.", "for ", "the ab ", "1,", "labor "],
)
def test_long_texts_take_no_time(piece: str) -> None:
    start = time.perf_counter()
    text = (piece * 1200)[:1199] + "!"
    name = (piece * 500)[:500]
    customer = ("quillax the ab for " * 9)[:160]
    with contextlib.suppress(RefusedListError):
        draft(CAM, quote(entry(name), work="Cam " + text[:1100], customer=customer), {})
    without_numbers(name, ["XCM-228", "1-2-3-4-5"])
    for_vehicle(job_list(lines=[part(name or "x", "XCM-228")]), MUSTANG)
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize(
    "piece",
    [
        "1,,",
        "18 book ",
        "18 (",
        "1h",
        "xr-1",
        "one ",
        "the one ",
        ", for ",
        "and ",
        "for the ",
        "-",
    ],
)
def test_very_long_texts_take_no_time_either(piece: str) -> None:
    text = piece * (100_000 // len(piece))
    start = time.perf_counter()
    with contextlib.suppress(RefusedListError):
        draft(Command(text, ""), quote(entry("Seal")), {})
    _TIME.search(text)
    for action in ("use", "forget"):
        is_clear(action, Command("cam list", text), job_list())
    assert time.perf_counter() - start < 1


def test_the_unit_is_read_too() -> None:
    assert "line 1" in refusal(entry("Seal", unit="$450")).casefold()


def test_the_vehicle_and_the_work_are_no_customer() -> None:
    """A Ford is still a Ford if the customer's name is Ford."""
    lines = entry("Ford seal"), entry("Cam bolts"), entry("Seal for Chevy")
    found = make(quote(*lines, car=MUSTANG, customer="Ford Cam"))
    assert [line.description for line in found.lines] == [
        "Ford seal",
        "Cam bolts",
        "Seal for Chevy",
    ]
    chevy = refusal(entry("Chevy seal"), car=MUSTANG, customer="Chevy Example")
    assert "customer" in chevy


def test_small_words_of_a_name_mean_nothing() -> None:
    line = entry("Kit for the rear and shop supplies")
    assert make(quote(line, customer="The Quillax and Sons Shop LLC")).lines
    assert make(quote(entry("Customer pads"), customer="Demo Customer")).lines


@pytest.mark.parametrize(
    ("work", "customer", "stored"),
    [
        ("Cam swap for Quillax", "Quillax", "Cam swap"),
        ("Cam swap for Quillax Example", "Quillax Example", "Cam swap"),
        ("Cam swap for Mr. Quillax", "Quillax Example", "Cam swap"),
        ("Quillax's cam swap", "Quillax Example", "cam swap"),
        ("Quillax cam swap", "Quillax Example", "cam swap"),
        ("Cam swap (Quillax), lifters", "Quillax", "Cam swap, lifters"),
        ("Cam swap for Cam", "Cam Example", "Cam swap"),
        ("Cam swap", "Cam Example", "Cam swap"),
        ("Cam swap", "", "Cam swap"),
        ("Cam swap for the Quillax and Sons shop", "Quillax and Sons", "Cam swap shop"),
        ("Quillax cam swap", "Quillax Cam", "cam swap"),
        ("Cam swap for the race car", "The Quillax", "Cam swap for the race car"),
    ],
)
def test_the_customer_is_taken_out_of_the_work(work: str, customer: str, stored: str) -> None:
    assert make(quote(entry("Seal"), work=work, customer=customer)).work == stored


@pytest.mark.parametrize("work", ["Cam swap, $4,215", "Cam swap in 18 hours", f"Cam, {PHONE}", ""])
def test_the_work_holds_nothing_private(work: str) -> None:
    said = refusal(entry("Seal"), work=work)
    assert "work" in said


@pytest.mark.parametrize(
    "name", ["$4,215 cam list", "eighteen hours cam list", "Quillax's cam list", f"{PHONE} list"]
)
def test_the_name_of_the_list_holds_nothing_private(name: str) -> None:
    said = refusal(entry("Seal"), command=Command(name, ""), customer="Quillax Example")
    assert "name" in said
    assert name not in said


@pytest.mark.parametrize(
    "values", [{"model": "Camaro Quillax"}, {"engine": "6.2L Quillax's"}, {"make": "Quillax GM"}]
)
def test_the_vehicle_holds_no_customer(values: dict[str, str]) -> None:
    said = refusal(entry("Seal"), car=CAMARO.model_copy(update=values), customer="Quillax Example")
    assert "vehicle" in said
    assert "customer" in said
    assert "quillax" not in said.casefold()


def test_a_customer_with_the_name_of_the_vehicle_can_have_a_list() -> None:
    dakota = Car(year=2004, make="Dodge", model="Dakota", engine="4.7L")
    assert make(quote(entry("Seal"), car=dakota, customer="Dakota Example")).lines
    assert make(quote(entry("Seal"), car=MUSTANG, customer="Ford Example")).lines


def test_a_name_that_is_too_long_is_refused() -> None:
    assert make(quote(entry("Seal")), Command("x" * 155 + " list", "")).lines
    said = refusal(entry("Seal"), command=Command("x" * 156 + " list", ""))
    assert "160" in said


def test_other_reasons_to_save_nothing() -> None:
    assert "name" in refusal(entry("Seal"), command=Command("list", ""))
    assert "nothing" in refusal().casefold()
    assert "nothing" in refusal(entry("Disposal", "fee")).casefold()
    assert "vehicle" in refusal(entry("Seal"), car=None)
    assert "vehicle" in refusal(entry("Seal"), car=Car(year=2010, engine="6.2L"))
    assert "Line 2 has no name" in refusal(entry("Seal"), entry(""))
    many = [entry("Clip", line_id=f"L{n}") for n in range(201)]
    assert "200" in refusal(*many)


# --- Which rows count ------------------------------------------------------------------


def test_the_newest_of_a_name_and_vehicle_counts() -> None:
    old, new = job_list(number=1), job_list("Cam List", lines=[part("Seal")], number=2)
    later = job_list(car=CAMARO.model_copy(update={"year": 2012}), number=3)
    other = job_list(car=MUSTANG, number=4)
    unknown = job_list(car=CAMARO.model_copy(update={"engine": ""}), number=5)
    assert standing([new, old]) == [new]
    assert standing([old, new]) == [new], "whatever the order"
    assert standing([later, new, old]) == [later], "the year doesn't make another list"
    assert standing([unknown, other, new]) == [unknown, other, new]


def test_a_list_set_aside_doesnt_bring_the_older_one_back() -> None:
    old, gone = job_list(number=1), job_list(number=2, aside=True)
    assert standing([gone, old]) == []
    back = job_list(number=3)
    assert standing([back, gone, old]) == [back]


def test_the_same_list_again() -> None:
    known = job_list()
    again = Draft("Cam List", "Camshaft swap", CAMARO, known.lines)
    assert same_draft(again, known)
    assert not same_draft(again._replace(lines=known.lines[:1]), known)
    assert not same_draft(again._replace(work="Cam and lifters"), known)
    assert not same_draft(again._replace(car=MUSTANG), known)
    assert not same_draft(again._replace(name="big cam list"), known)


# --- Which list fits -------------------------------------------------------------------


def test_the_same_work_and_vehicle_comes_by_itself() -> None:
    cam = job_list()
    for car in (CAMARO, CAMARO.model_copy(update={"year": 2012})):
        fit = fitting([cam], "Camshaft swap", car)
        assert (fit.itself, fit.offered) == (cam, ())


@pytest.mark.parametrize(
    "car",
    [
        CAMARO.model_copy(update={"engine": "3.6L"}),
        CAMARO.model_copy(update={"engine": ""}),
        CAMARO.model_copy(update={"model": "Corvette"}),
        MUSTANG,
    ],
)
def test_another_vehicle_gets_an_offer(car: Car) -> None:
    fit = fitting([job_list()], "Cam swap", car)
    assert (fit.itself, len(fit.offered)) == (None, 1)


def test_an_unknown_engine_on_both_gets_an_offer() -> None:
    unknown = CAMARO.model_copy(update={"engine": ""})
    fit = fitting([job_list(car=unknown)], "Cam swap", unknown)
    assert (fit.itself, len(fit.offered)) == (None, 1)


def test_two_that_fit_are_both_offered() -> None:
    lists = [job_list(), job_list("budget cam list", number=2)]
    fit = fitting(lists, "Cam swap", CAMARO)
    assert fit.itself is None
    assert fit.offered == tuple(lists)


def test_similar_work_gets_an_offer_and_other_work_none() -> None:
    lists = [job_list()]
    assert fitting(lists, "Cam and lifters", CAMARO).offered == tuple(lists)
    assert fitting(lists, "Front brakes", CAMARO).offered == ()
    assert fitting(lists, "Transmission swap", CAMARO).offered == (), "a swap of what"
    assert fitting(lists, "Camaro front brakes", CAMARO).offered == ()
    assert fitting([job_list("brake list", "Labor")], "Labor", CAMARO).itself is None


# --- Which list the owner means --------------------------------------------------------


def test_the_words_of_the_owner_find_the_list() -> None:
    cam, budget = job_list(), job_list("budget cam list", number=2)
    mustang = job_list(car=MUSTANG, number=3)

    def means(lists: list[JobList], name: str, about: str = "", *, exactly: bool = False) -> Any:
        return called(Command(name, about), lists, exactly=exactly)

    assert means([cam, budget], "Cam list") == [cam], "its very name"
    assert means([cam, budget], "budget cam list") == [budget]
    assert means([budget], "cam list") == [budget], "the only one with that word"
    assert means([budget], "cam list", exactly=True) == [], "to forget one takes its name"
    assert means([cam], "header list") == []
    assert means([cam, mustang], "cam list") == [cam, mustang]
    assert means([cam, mustang], "cam list", "for the Camaro") == [cam]
    assert means([cam, mustang], "Mustang cam list") == [mustang]
    assert means([cam, mustang], "Mustang cam list", exactly=True) == [mustang]
    assert means([cam, mustang], "cam list", "for the Tahoe") == [cam, mustang]
    assert means([cam], "list") == [cam]
    assert means([cam], "list", exactly=True) == []
    small = job_list(car=CAMARO.model_copy(update={"engine": "3.6L"}), number=4)
    assert means([cam, small], "cam list", "for the 3.6 Camaro") == [small]
    assert means([cam, small], "cam list", "for the Camaro") == [cam, small]


TAHOE = "for the Tahoe"


@pytest.mark.parametrize(
    "about",
    ["", "please", "thanks, for good", "for the Camaro", "for the 2010 Chevy Camaro 6.2L, please"],
)
def test_words_that_are_only_about_this_list_are_clear(about: str) -> None:
    for action in ("use", "forget"):
        assert is_clear(action, Command("cam list", about), job_list()), about


@pytest.mark.parametrize(
    "about",
    [
        "parts",
        "I'll type the parts myself",
        TAHOE,
        "for the 3.6 Camaro",
        "from the Camaro",
        "and the seals",
        "lifters",
        "go ahead",
        "just",
        "so",
    ],
)
def test_forgetting_takes_nothing_else(about: str) -> None:
    assert not is_clear("forget", Command("cam list", about), job_list())


@pytest.mark.parametrize(
    ("about", "clear"),
    [
        (TAHOE, False),
        ("for the 3.6 Camaro", False),
        ("from the Mustang", False),
        ("please, for the Tahoe", False),
        ("and add 2 seals", True),
        ("without the lifters", True),
        ("for this cam swap", True),
        ("on this quote", True),
        ("for the Camaro and add 2 seals", True),
        ("for the 2012 Camaro", True),
    ],
)
def test_using_a_list_takes_no_other_vehicle(about: str, clear: bool) -> None:
    assert is_clear("use", Command("cam list", about), job_list()) is clear


def test_the_example_that_the_app_gives_is_clear() -> None:
    truck = Car(year=2015, make="Ford", model="F-150 XLT", engine="5.0L Coyote V8")
    known = job_list(car=truck)
    for action in ("use", "forget"):
        said = f"{action} my cam list for the {truck.text()}"
        assert f"“{said}”" in unclear_text(known, action)
        command = read(action, said, said)
        assert command is not None
        assert is_clear(action, command, known)


# --- What changes for another vehicle --------------------------------------------------


def test_the_same_engine_keeps_the_part_numbers() -> None:
    known = job_list()
    assert for_vehicle(known, CAMARO.model_copy(update={"year": 2013})) == known.lines


def test_another_vehicle_loses_them_also_in_the_names() -> None:
    lines = [part("Camshaft XCM-228", "XCM-228"), part("Bolts for xcm 228"), part("Lifters")]
    found = for_vehicle(job_list(lines=lines), MUSTANG)
    assert [line.description for line in found] == ["Camshaft", "Bolts", "Lifters"]
    assert {line.code for line in found} == {""}
    assert [line.quantity for line in found] == [1, 1, 1]


@pytest.mark.parametrize(
    ("name", "codes", "after"),
    [
        ("Camshaft XCM-228", ["XCM-228"], "Camshaft"),
        ("Camshaft xcm228, billet", ["XCM-228"], "Camshaft, billet"),
        ("Camshaft (P/N XCM-228)", ["XCM-228"], "Camshaft"),
        ("Camshaft part number XCM-228", ["XCM-228"], "Camshaft"),
        ("Camshaft - XCM-228", ["XCM-228"], "Camshaft"),
        ("Gasket QVX30110", [], "Gasket"),
        ("Gasket 12611384", [], "Gasket"),
        ("Gasket #88-10234", [], "Gasket"),
        ("Bearing PB-77", [], "Bearing"),
        ("Camshaft", ["CAMSHAFT"], "Camshaft"),
        ("16 lifters", ["16"], "16 lifters"),
        ("XCM-228", ["XCM-228"], "Part without a name"),
    ],
)
def test_part_numbers_leave_a_name(name: str, codes: list[str], after: str) -> None:
    assert without_numbers(name, codes) == after


@pytest.mark.parametrize(
    "name",
    [
        "5W-30 engine oil",
        "Total seal ring set 4.030",
        "LS7 lifters",
        "DOT 4 fluid",
        "R134a refrigerant",
        "2010-2015 mount",
        "16-valve gasket set",
        "Head studs 7/16-14",
        "3000rpm converter",
        "4L80E pan",
        "Stage-2 clutch",
        "10mm bolts (long)",
        "Tire 225/45R17",
        "SAE-30 oil",
    ],
)
def test_sizes_and_grades_stay_in_a_name(name: str) -> None:
    assert without_numbers(name, []) == name


# --- Lines that are already there ------------------------------------------------------


def test_the_same_number_or_name_is_skipped() -> None:
    lines = [part("Rear main seal", "GKT-7781"), part("Valve spring kit"), part("Lifters")]
    there = [
        entry("Main seal, rear", code="gkt 7781"),
        entry("valve  spring kit."),
        entry("Hydraulic lifters"),
    ]
    found = adds_to(there, lines)
    assert [line.description for line in found.new] == ["Lifters"]
    assert found.skipped == ("Rear main seal", "Valve spring kit")


def test_work_and_a_part_with_the_same_name_are_two_things() -> None:
    work = ListLine(kind="labour", description="Camshaft")
    found = adds_to([entry("Camshaft")], [work])
    assert (found.new, found.skipped) == ((work,), ())


def test_a_part_that_may_be_there_twice_is_named_once() -> None:
    listed = Listed(name="cam list", car=CAMARO)
    lifters = entry("Lifters", line_id="L1", listed=listed)
    springs = entry("Valve springs", line_id="L2", listed=listed)
    other = entry("Hydraulic lifters", line_id="L3")
    lines = [lifters, springs, other]
    assert maybe_twice(lines, {"L3"}) == ["Lifters"]
    assert maybe_twice(lines, {"L1"}) == ["Lifters"]
    assert maybe_twice(lines, {"L2"}) == [], "said when one of the two was added"
    assert maybe_twice([lifters, entry("Lifters", "labour", line_id="L3")], {"L3"}) == []


def test_lines_of_two_lists_are_compared() -> None:
    cam = Listed(number=1, name="cam list", car=CAMARO)
    other = Listed(number=2, name="top end list", car=CAMARO)
    lifters = entry("Lifters", line_id="L1", listed=cam)
    hydraulic = entry("Hydraulic lifters", line_id="L2", listed=other)
    assert maybe_twice([lifters, hydraulic], {"L2"}) == ["Hydraulic lifters"]
    assert maybe_twice([lifters, hydraulic], {"L3"}) == [], "said before"
    newer = hydraulic.model_copy(update={"listed": cam.model_copy(update={"number": 3})})
    assert maybe_twice([lifters, newer], {"L2"}), "the same list, corrected and used again"
    same = hydraulic.model_copy(update={"listed": cam})
    assert maybe_twice([lifters, same], {"L1", "L2"}) == [], "the owner put both on it"


# --- A part number from the web ---------------------------------------------------------


def test_the_mark_of_the_web_stays_on_the_list() -> None:
    web = entry("Seal", code="GKT-7781", web_number="gkt7781")
    found = make(quote(web, entry("Lifters")))
    assert [line.web_number for line in found.lines] == ["gkt7781", ""]
    assert "web_number" not in found.lines[1].model_dump()
    assert "from the web, check that it fits: Seal." in saved_text(found)
    assert "from the web" not in saved_text(make(quote(entry("Seal", code="GKT-7781"))))
    old = entry("Seal", code="GKT-9000", web_number="gkt7781")
    assert kept(old).web_number == "", "the owner has put another number there"
    (elsewhere,) = for_vehicle(job_list(lines=found.lines[:1]), MUSTANG)
    assert (elsewhere.code, elsewhere.web_number) == ("", "")


# --- The vehicle is corrected ----------------------------------------------------------


def from_list(description: str, code: str = "", **values: Any) -> Entry:
    listed = Listed(name="cam list", car=CAMARO, code=code, quantity=Decimal(1))
    listed = listed.model_copy(update={"description": description})
    return entry(description, code=code, listed=listed, **values)


LISTED_PRICE = {"unit_price": "31.00", "source": "Parts list", "catalogue_id": "7003"}


def corrected(line: Entry, car: Car = MUSTANG) -> Entry:
    (after,) = on_other_car(quote(line, car=car)).lines
    return after


def test_a_price_from_the_parts_list_goes_with_the_number() -> None:
    after = corrected(from_list("Seal GKT-7781", "GKT-7781", **LISTED_PRICE))
    assert (after.description, after.code, after.catalogue_id) == ("Seal", "", "")
    assert after.unit_price is after.unit_cost is None
    assert after.source == ""
    assert after.listed is not None
    assert after.listed.quantity == 1
    assert corrected(after) == after, "once is enough"


def test_a_number_that_the_owner_adds_afterwards_stays() -> None:
    """The page saves the whole quote each time, so this runs again and again."""
    after = corrected(from_list("Seal GKT-7781", "GKT-7781", web_number="gkt7781"))
    assert after.web_number == ""
    typed = after.model_copy(update={"description": "Seal GKT-9000"})
    assert corrected(typed) == typed


def test_the_same_engine_changes_nothing() -> None:
    line = from_list("Seal", "GKT-7781", **LISTED_PRICE)
    assert corrected(line, CAMARO.model_copy(update={"year": 2012})) == line


def test_a_number_that_the_owner_typed_into_the_name_stays() -> None:
    line = from_list("Camshaft XCM-228", "XCM-228")
    typed = line.model_copy(update={"description": "Camshaft XCM-777"})
    after = corrected(typed)
    assert (after.description, after.code) == ("Camshaft XCM-777", "")
    both = line.model_copy(update={"description": "Camshaft XCM-777, was XCM-228"})
    assert corrected(both).description == "Camshaft XCM-777, was", "the list's own still goes"
    unchanged = corrected(from_list("Gasket QVX30110"))
    assert unchanged.description == "Gasket"
    assert unchanged.listed is not None
    assert "QVX30110" not in unchanged.model_dump_json(), "nor is it remembered"


@pytest.mark.parametrize(
    ("typed", "after"),
    [
        ("Bolts QVX30110, long", "Bolts, long"),
        ("Long bolts (qvx-30110)", "Long bolts"),
        ("Bolts QVX30999", "Bolts QVX30999"),
        ("Bolts QVX30999, not QVX30110", "Bolts QVX30999, not"),
        ("Bolts QVX30110-B", "Bolts QVX30110-B"),
        ("Bolts 4-QVX30110", "Bolts 4-QVX30110"),
    ],
)
def test_a_changed_name_loses_only_the_numbers_of_the_list(typed: str, after: str) -> None:
    line = from_list("Bolts QVX30110").model_copy(update={"description": typed})
    assert corrected(line).description == after


@pytest.mark.parametrize("source", ["You wrote \u201c44\u201d", ""])
def test_the_owners_price_stays(source: str) -> None:
    values = {"unit_price": "44.00", "source": source, "catalogue_id": "7003"}
    after = corrected(from_list("Seal", "GKT-7781", **values))
    assert (after.code, after.unit_price, after.source) == ("", Decimal("44.00"), source)


def test_a_number_that_the_owner_put_there_instead_stays() -> None:
    line = from_list("Seal", "GKT-7781", **LISTED_PRICE).model_copy(update={"code": "GKT-9000"})
    assert corrected(line) == line


def test_a_line_that_waits_cant_get_the_old_price_back() -> None:
    line = hold(from_list("Seal", "GKT-7781", **LISTED_PRICE), Held(message=0, words="44 to 46"))
    after = corrected(line)
    assert after.held is not None
    assert after.held.kept is None


def test_a_line_that_is_not_from_a_list_stays() -> None:
    line = entry("Seal", code="GKT-7781", **LISTED_PRICE)
    assert corrected(line) == line


def test_it_is_said_when_the_correction_takes_the_list_away() -> None:
    line = from_list("Seal", "GKT-7781")
    before, after = quote(line), quote(line, car=MUSTANG)
    assert cars_left(before, after) == [CAMARO]
    assert cars_left(after, after) == []
    assert cars_left(after, before) == []


def test_a_list_for_this_very_job_covers_it() -> None:
    lists = [job_list()]
    assert covers(lists, "Cam swap", CAMARO.model_copy(update={"year": 2012}))
    assert not covers(lists, "Cam and lifters", CAMARO)
    assert not covers(lists, "Cam swap", CAMARO.model_copy(update={"engine": ""}))
    assert not covers(lists, "Cam swap", MUSTANG)
    assert not covers([], "Cam swap", CAMARO)


def test_the_list_for_the_quotes_own_vehicle_is_preferred() -> None:
    cam, mustang = job_list(), job_list(car=MUSTANG, number=2)
    assert for_own_car([cam, mustang], MUSTANG) == [mustang]
    unknown = MUSTANG.model_copy(update={"engine": ""})
    assert for_own_car([cam, mustang], unknown) == [cam, mustang]
    both = [cam, job_list("big cam list", number=3)]
    assert for_own_car(both, CAMARO) == both


def test_empty_part_numbers_are_not_the_same() -> None:
    assert adds_to([entry("Seal")], [part("Gasket")]).new
    assert adds_to([entry("Seal", code="-")], [part("Gasket", "-")]).new


# --- What code says --------------------------------------------------------------------


def test_the_reply_shows_every_line_that_it_saved() -> None:
    lines = [
        entry("Camshaft", code="XCM-228"),
        entry("Spark plug", quantity=None, suggested=Suggested(quantity=Decimal(8))),
        entry("Seal", "customer_supplied", quantity="2"),
        entry("Install", "labour"),
    ]
    said = saved_text(make(quote(*lines)))
    assert "cam list" in said
    assert "2010 Chevrolet Camaro 6.2L" in said
    for shown in ("Camshaft (XCM-228)", "Spark plug", "2 x Seal", "Install"):
        assert shown in said, shown
    assert "quantity" in said
    assert "suppl" in said


def test_every_text_is_free_of_amounts_and_questions() -> None:
    cam, other = job_list(), job_list(car=MUSTANG, number=2)
    added = adds_to([entry("Lifters")], cam.lines)
    texts = [
        saved_text(make(quote(entry("Seal")))),
        used_text(cam, MUSTANG, added),
        offer_text(fitting([cam, other], "Cam swap", Car(make="Ford", model="F-150"))),
        offer_text(fitting([cam], "Front brakes", CAMARO)),
        which_text([cam, other]),
        forgotten_text(cam),
    ]
    for said in texts:
        assert said
        assert "$" not in said
        assert "?" not in said
        assert "\u2014" not in said


def test_a_list_for_another_vehicle_says_so() -> None:
    cam = job_list()
    made = "This list was made for a 2010 Chevrolet Camaro 6.2L, check what fits."
    added = adds_to([], cam.lines)
    assert made in used_text(cam, MUSTANG, added)
    assert "made for" not in used_text(cam, CAMARO, added)
    acura = cam._replace(car=Car(make="Acura", model="NSX"))
    assert "for an Acura NSX" in used_text(acura, MUSTANG, added)


def test_what_is_offered() -> None:
    cam = job_list()
    said = offer_text(fitting([cam], "Cam swap", MUSTANG))
    assert "\u201cuse my cam list\u201d" in said
    assert "2010 Chevrolet Camaro 6.2L" in said
    assert "no saved list for this work" in offer_text(fitting([cam], "Front brakes", CAMARO))
    assert offer_text(fitting([], "Cam swap", CAMARO)) == ""
    many = [job_list(f"cam {word} list", number=n) for n, word in enumerate("abcdefghijkl")]
    assert "and 4 more" in offer_text(fitting(many, "Cam swap", CAMARO))


def test_names_cant_draw_in_the_reply() -> None:
    line = entry("Seal | **free** <b>")
    said = saved_text(make(quote(line)))
    assert "**free**" not in said
    assert "<b>" not in said
