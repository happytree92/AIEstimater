"""What the app keeps from the AI company (ADR-0051). Invented names only."""

import time

import pytest

from estimator.tools.private import Private, unmarked


def sent(*said: str, known: tuple[str, ...] = ()) -> str:
    """The last message as the AI gets it."""
    return Private(said, known).clean(said[-1])


@pytest.mark.parametrize(
    ("message", "goes", "customer"),
    [
        ("Clutch for Mike Quill, 2015 Mustang", "Clutch for [name], 2015 Mustang", "Mike Quill"),
        ("customer: tom quill, brakes", "customer: [name], brakes", "tom quill"),
        (
            "Customer is Zeb Quillfeather. 2 hours",
            "Customer is [name]. 2 hours",
            "Zeb Quillfeather",
        ),
        ("the customer named Pam Quill", "the customer named [name]", "Pam Quill"),
        ("Customer name is Ana de la Quill", "Customer name is [name]", "Ana de la Quill"),
        ("customer: Example Brakes LLC, pads", "customer: [name], pads", "Example Brakes LLC"),
        ("Mr. Quill wants brakes", "[name] wants brakes", "Mr. Quill"),
        ("mikes mustang needs a clutch", "[name]s mustang needs a clutch", "mike"),
        ("Quillfeather's Silverado", "[name]'s Silverado", "Quillfeather"),
        ("Rebuild for Al & Mary Quill's truck", "Rebuild for [name]'s truck", "Al & Mary Quill"),
        (
            "quote for Mark, 2015 GT. Mark it up 25%",
            "quote for [name], 2015 GT. Mark it up 25%",
            "Mark",
        ),
        ("Quote for Xavier Quill on a 2014 Ram", "Quote for [name] on a 2014 Ram", "Xavier Quill"),
        ("clutch for Quill on his 2015 F-150", "clutch for [name] on his 2015 F-150", "Quill"),
        ("for Zeb Quill with a 2012 Camry", "for [name] with a 2012 Camry", "Zeb Quill"),
        ("clutch for mike quill, 2015 GT", "clutch for [name], 2015 GT", "mike quill"),
        ("customer is mike smith", "customer is [name]", "mike smith"),
        ("customer mike quill", "customer [name]", "mike quill"),
        ("for mike asap", "for [name] asap", "mike"),
        ("for mike replacing the clutch", "for [name] replacing the clutch", "mike"),
        ("customer: Mike Quill drives a Ram", "customer: [name] drives a Ram", "Mike Quill"),
        ("customer: Mike Quill phone", "customer: [name] phone", "Mike Quill"),
        ("customer: A1 Towing, brakes", "customer: [name], brakes", "A1 Towing"),
        ("for Dana, 2015 Mustang", "for [name], 2015 Mustang", "Dana"),
        (
            "customer: Sam Quill, same price as for Mike",
            "customer: [name], same price as for [name]",
            "Sam Quill",
        ),
        # Somebody, but not surely the customer.
        ("mike quill wants a clutch", "[name] wants a clutch", ""),
        ("same price as for Mike", "same price as for [name]", ""),
        ("Mike says 3 hours", "[name] says 3 hours", ""),
    ],
)
def test_a_name_stays_here_and_goes_on_the_quote(message: str, goes: str, customer: str) -> None:
    assert sent(message) == goes
    assert Private([message]).latest == customer


@pytest.mark.parametrize(
    "message",
    [
        "customer is waiting, kit is 450",
        "customer is supplying the kit",
        "the customer's price is 250",
        "the customer wants it done by Friday",
        "owner supplied parts",
        "Mark it up 25%",
        "Bill him for 2 hours",
        "Kit for Brembo calipers is 300",
        "water pump for a 2008 Silverado, pump is 189 from Summit",
        "4 Dr Silverado, 2 dr coupe",
        "The pump for LS3 is 189",
        "Use 2 hours for Labor on the Timing Chain",
        "call it 250 for Saturday",
        "part number 2105551234 is 45",
        "it fits, use my cam list",
        "Gear set for Dana 44, 2008 Wrangler",
        "Allison transmission for the truck, Victor Reinz gasket",
        "the part number is 12677185 and it is 45.50",
        "part number is 267-7185",
        "2015 Silverado 4 Wheel Drive",
        "2015 silverado 4 wheel drive, 2 hour road test",
        "the pump for Ls3 is 189",
        "3 front drive shafts",
        "Plugs, 8@5.00",
        "pistons 45 each, rings 12.50, gasket set 210, total 1400.00",
    ],
)
def test_ordinary_shop_words_go_as_they_are(message: str) -> None:
    assert sent(message) == message
    assert Private([message]).latest == ""


def test_numbers_that_lead_to_a_person_stay_here() -> None:
    phone, vin = "-".join(["234", "9876"]), "1" + "Z" * 9 + "0" * 7
    said = f"Call (555) {phone} or 555-{phone}, pat@example.com, VIN {vin}"
    assert sent(said) == "Call [phone] or [phone], [email], VIN [VIN]"
    assert sent("cell 234 9876, pads are 90") == "cell [phone], pads are 90"
    for said in (f"her cell is {phone}", f"phone number {phone}", f"phone: {phone}, 45.50"):
        assert phone not in sent(said)
    assert sent(f"cell {phone} 45.50") == "cell [phone] 45.50"
    assert sent("He lives at 12 Example Street") == "He lives at [address]"
    assert sent("he lives at 1420 elm street") == "he lives at [address]"


def test_a_name_that_was_given_once_is_kept_back_in_every_message() -> None:
    first = "customer: Zeb Quillfeather, 2015 Mustang"
    assert sent(first, "quillfeather says go ahead") == "[name] says go ahead"
    assert sent("Quillfeather, Zeb is here", known=("Zeb Quillfeather",)) == "[name] is here"
    assert Private([first, "add a clutch"]).stated == "Zeb Quillfeather"
    assert Private([first, "add a clutch"]).latest == ""


def test_the_customer_counts_more_than_somebody_else() -> None:
    first = "customer: Sam Quill, clutch on a 2015 Mustang"
    assert Private([first, "same hours as for Mike", "yes"]).stated == "Sam Quill"
    assert Private([first, "the kit for Mike, 2015 GT"]).stated == "Sam Quill"


def test_a_line_never_shows_a_mark() -> None:
    assert unmarked("[name] 44 gear set") == "44 gear set"
    assert unmarked("Clutch kit for [name]'s truck") == "Clutch kit truck"


def test_the_work_stays_when_a_business_is_named_after_it() -> None:
    first = "front brakes for Example Brakes, 2015 Mustang"
    assert sent(first) == "front brakes for [name], 2015 Mustang"
    known = "customer: Quillfeather Towing"
    assert sent(known, "the towing was 90 for Quillfeather") == "the towing was 90 for [name]"


def test_records_keep_their_part_numbers() -> None:
    private = Private(["for Zeb Quillfeather"])
    told = '{"part_number": "2105551234", "job": "Clutch, Quillfeather"}'
    assert private.names_out(told) == '{"part_number": "2105551234", "job": "Clutch, [name]"}'


def test_the_owner_reads_the_name() -> None:
    private = Private(["for Zeb Quillfeather"])
    assert private.shown("For [name].") == "For Zeb Quillfeather."
    assert private.shown("For [name].", "Pat Example") == "For Pat Example."
    assert Private(["hi"]).shown("For [name].") == "For the customer."


@pytest.mark.parametrize(
    "piece", ["for Mike ", "Customer: ", "Mr. ", "A. ", "1 Ab ", "a@", "555-", "x'"]
)
def test_a_long_message_takes_bounded_time(piece: str) -> None:
    text = piece * (60_000 // len(piece))
    started = time.perf_counter()
    Private([text]).clean(text)
    assert time.perf_counter() - started < 8
