"""What the app keeps from the AI company (ADR-0051). Invented names only."""

import time

import pytest

from estimator.tools.private import Private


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
        # Somebody, but not surely the customer.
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
    assert sent("He lives at 12 Example Street") == "He lives at [address]"


def test_a_name_that_was_given_once_is_kept_back_in_every_message() -> None:
    first = "customer: Zeb Quillfeather, 2015 Mustang"
    assert sent(first, "quillfeather says go ahead") == "[name] says go ahead"
    assert sent("Quillfeather, Zeb is here", known=("Zeb Quillfeather",)) == "[name] is here"
    assert Private([first, "add a clutch"]).stated == "Zeb Quillfeather"
    assert Private([first, "add a clutch"]).latest == ""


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
