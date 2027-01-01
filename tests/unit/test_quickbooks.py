"""Past invoices from one CSV file with QuickBooks records (docs/ROADMAP.md, the import).

The reader is pure: text in, invoices out, and in plain words why something was refused. Every
name, part, number and price here is invented. For the builder, `estimator.workspace.quickbooks`:

`read_invoices(content: str) -> Reading`. A file that can't be used raises `ValueError`, as in
`read_catalogue`. The messages are for the owner. They name the invoice, the heading and the place
of a row, and never repeat another cell or an unknown heading. All results are frozen `Record`s.

- `Reading`: `invoices` and `refused` (tuples, by where each invoice first appears in the file) and
  `duplicates` (a tuple of tuples of invoice numbers with the same day, rows and total. All load).
- `Refused`: `ref` (the invoice number, or empty if there is none that looks like one) and `reason`.
- `PastInvoice`: `ref`, `day` (a date), `rows` (by line number), `car` (a `Car` or None),
  `vehicle_text`, `notes`, `estimates` (their numbers), `subtotal`, `tax`, `total`, `off` (the
  total is zero or less: nothing to learn from), `flags` and `digest` (SHA-256 in hex, of the
  values that are read, after cleaning. Not of kinds, flags or other invoices: a new
  version of the app or a neighbor in the file must not make an old invoice look changed).
  Its flags: "removed" (from vehicle_text, a note or an estimate number), "vehicle" (its
  columns contradict each other or are no vehicle, so what they say is left out)
  and "estimate" (more than one number, or a number that another invoice in the file has too).
- `InvoiceRow`: `line`, `item` (product_service), `description`, `quantity`, `rate`, `amount`,
  `kind` (from `guess_kind`, imported by name) and `flags`: "amount" (quantity times rate, rounded
  to a cent either way, is something else), "negative", "zero" and "removed" (from the item
  or description).

The number, date, line, product, description, quantity, rate, amount, subtotal, tax and total are
needed. The vehicle columns, estimate_number and transaction_type may be missing. Nothing else is
read. Limits: 20,000,000 characters and 100,000 rows in a file, 500 rows in an invoice, 12 digits,
4 decimals in a quantity and 2 in money, 16 digits with 10 decimals in a rate,
4,000 characters in a description or about the vehicle, 160 in other texts and 21 in an invoice
number.
"""

import csv
import re
import time
import traceback
from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from estimator.workspace import quickbooks
from estimator.workspace.export_report import car_named
from estimator.workspace.quickbooks import PastInvoice, Reading, read_invoices
from estimator.workspace.row_kinds import guess_kind
from estimator.workspace.suggest import IDENTIFIER
from estimator.workspace.vehicle import Car

HEADINGS = [
    "invoice_number",
    "invoice_date",
    "transaction_type",
    "line_number",
    "product_service",
    "sku",
    "description",
    "quantity",
    "rate",
    "amount",
    "taxable",
    "vehicle_year",
    "vehicle_make",
    "vehicle_model",
    "vehicle_engine",
    "vehicle_text",
    "estimate_number",
    "invoice_subtotal",
    "invoice_tax",
    "invoice_total",
    "customer_id",
    "customer_name",
    "customer_phone",
    "customer_email",
    "customer_street",
    "customer_city",
    "customer_state",
    "customer_zip",
]
NEEDED = [
    "invoice_number",
    "invoice_date",
    "line_number",
    "product_service",
    "description",
    "quantity",
    "rate",
    "amount",
    "invoice_subtotal",
    "invoice_tax",
    "invoice_total",
]
CUSTOMER = {
    "customer_id": "CUST-4477",
    "customer_name": "Quillax Example",
    "customer_phone": "555-0142",
    "customer_email": "quillax@example.com",
    "customer_street": "1 Example Street",
    "customer_city": "Exampletown",
    "customer_state": "Exampleland",
    "customer_zip": "00000-0042",
}
OTHER_CUSTOMER = {
    "customer_id": "CUST-8",
    "customer_name": "Example Company 008",
    "customer_phone": "555-0108",
    "customer_email": "",
    "customer_street": "2 Example Street\nBay 4",
    "customer_city": "",
    "customer_state": "",
    "customer_zip": "",
}
# Joined here, because the repository refuses anything that looks like a real one.
PHONE = "-".join(["555", "555", "0142"])
AREA_PHONE = "(555) " + "-".join(["555", "0100"])
POWER = "@".join(["640whp", "7200.rpm"])
DIGIT_ADDRESS = "@".join(["quillax", "7.example.com"])
VIN = "1EXAMPLE" + "0" * 8 + "1"

type Cells = dict[str, str]
type Line = tuple[str, str, str, str, str]  # product_service, description, quantity, rate, amount

LINES: list[Line] = [
    ("QVX-30110", "Clutch kit with release bearing", "1", "680.00", "680.00"),
    ("Shop labor", "Fit clutch and road test", "6.5", "120.00", "780.00"),
    ("Card fee", "", "1", "44.10", "44.10"),
]


def invoice(number: str = "T-1", lines: list[Line] = LINES, **cells: str) -> list[Cells]:
    """The rows of one invoice, which adds up. Cells replace what every row says."""
    subtotal = sum((Decimal(line[4]) for line in lines), Decimal(0))
    tax = Decimal(cells.get("invoice_tax", "0.00"))
    shared = {
        "invoice_number": number,
        "invoice_date": "2026-03-04",
        "transaction_type": "Invoice",
        "taxable": "yes",
        "invoice_subtotal": str(subtotal),
        "invoice_tax": str(tax),
        "invoice_total": str(subtotal + tax),
        **CUSTOMER,
    }
    names = ("product_service", "description", "quantity", "rate", "amount")
    return [
        dict.fromkeys(HEADINGS, "")
        | shared
        | dict(zip(names, line, strict=True))
        | {"line_number": str(index)}
        | cells
        for index, line in enumerate(lines, 1)
    ]


def write(*invoices: list[Cells], headings: list[str] = HEADINGS) -> str:
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(headings)
    writer.writerows([row.get(name, "") for name in headings] for rows in invoices for row in rows)
    return output.getvalue()


def only(reading: Reading) -> PastInvoice:
    assert not reading.refused
    (found,) = reading.invoices
    return found


def refusal(rows: list[Cells]) -> str:
    """Why this invoice was refused, after checking that its neighbors in the file loaded."""
    reading = read_invoices(write(invoice("T-0"), rows, invoice("T-2", LINES[:1])))
    assert [found.ref for found in reading.invoices] == ["T-0", "T-2"]
    (refused,) = reading.refused
    assert refused.ref == rows[0]["invoice_number"]
    return refused.reason


# 1. A good file


def test_a_good_file_gives_each_invoice_once_with_its_exact_values() -> None:
    vehicle = {
        "vehicle_year": "2015",
        "vehicle_make": "Orion",
        "vehicle_model": "Coupe",
        "vehicle_engine": "5.0L",
        "vehicle_text": "Orion coupe, bay 2",
    }
    first = invoice("T-1001", estimate_number="E-7", invoice_tax="90.25")
    first = [row | vehicle for row in first]
    second = invoice("T-1002", [("Belt", "", "2", "0.105", "0.21")], invoice_date="2026-11-30")
    reading = read_invoices(write(first, second))

    assert (reading.refused, reading.duplicates) == ((), ())
    one, two = reading.invoices
    assert (one.ref, one.day, one.estimates) == ("T-1001", date(2026, 3, 4), ("E-7",))
    assert one.car == Car(year=2015, make="Orion", model="Coupe", engine="5.0L")
    assert one.vehicle_text == "Orion coupe, bay 2"
    assert [str(value) for value in (one.subtotal, one.tax, one.total)] == [
        "1504.10",
        "90.25",
        "1594.35",
    ]
    assert [(row.line, row.item, row.description) for row in one.rows] == [
        (1, "QVX-30110", "Clutch kit with release bearing"),
        (2, "Shop labor", "Fit clutch and road test"),
        (3, "Card fee", ""),
    ]
    assert [(row.quantity, row.rate, row.amount) for row in one.rows] == [
        (Decimal(1), Decimal(680), Decimal(680)),
        (Decimal("6.5"), Decimal(120), Decimal(780)),
        (Decimal(1), Decimal("44.10"), Decimal("44.10")),
    ]
    assert [row.kind for row in one.rows] == ["part", "hours", "fee"]
    assert not one.off
    assert one.flags == ()
    assert all(row.flags == () for row in one.rows)
    assert re.fullmatch(r"[0-9a-f]{64}", one.digest)

    assert (two.ref, two.day, two.car, two.vehicle_text) == ("T-1002", date(2026, 11, 30), None, "")
    assert (two.estimates, two.tax, two.total) == ((), Decimal(0), Decimal("0.21"))
    assert [(row.quantity, row.rate) for row in two.rows] == [(Decimal(2), Decimal("0.105"))]
    assert two.digest != one.digest


def test_kinds_are_the_guesses_that_the_rest_of_the_app_makes() -> None:
    lines: list[Line] = [
        (item, text, "1", "5.00", "5.00")
        for item, text in [
            ("Labor", ""),
            ("BPD-410", "Front brake pads"),
            ("Shop supplies", ""),
            ("Alignment", "Four wheel"),
            ("Freight", ""),
            ("Job", "As discussed"),
            ("Services", "Labor to replace the alternator"),  # only the description says it
        ]
    ]
    kinds = [row.kind for row in only(read_invoices(write(invoice(lines=lines)))).rows]
    assert kinds == [guess_kind(line[0], line[1]) for line in lines]
    assert set(kinds) == {"hours", "part", "material", "service", "fee", "unknown"}


def test_lines_are_in_the_order_of_their_numbers_and_not_of_their_digits() -> None:
    lines: list[Line] = [(f"Belt {n}", "", "1", "5.00", "5.00") for n in range(1, 13)]
    found = only(read_invoices(write(invoice(lines=lines)[::-1])))
    assert [row.line for row in found.rows] == list(range(1, 13))
    assert [row.item for row in found.rows] == [line[0] for line in lines]


def test_the_result_can_not_be_changed() -> None:
    found = only(read_invoices(write(invoice())))
    with pytest.raises(ValidationError, match="frozen"):
        setattr(found, "total", Decimal(1))  # noqa: B010 - mypy would refuse the assignment


# 2. Customers


def secrets_in(text: str) -> list[str]:
    values = [*CUSTOMER.values(), "Quillax"]
    return [value for value in values if value.casefold() in text.casefold()]


CUSTOMER_HEADINGS_FIRST = HEADINGS[-8:] + HEADINGS[:-8]


@pytest.mark.parametrize(
    "rows",
    [
        invoice(),
        invoice(customer_name="=Quillax Example", customer_street="1 Example Street\nExampletown"),
        # Each of these is refused, and says why.
        invoice(invoice_total="5.00"),
        invoice(invoice_subtotal="5.00"),
        invoice(invoice_date="3/4/2026"),
        invoice(quantity="Quillax"),
        invoice(line_number="1"),
        invoice()[:2] + invoice(invoice_date="2026-03-05")[2:],
        invoice(number=""),
        invoice(transaction_type="Quillax Example"),
        invoice(vehicle_year="Quillax"),
        invoice(vehicle_year="2015", vehicle_make=f"Orion, call {CUSTOMER['customer_email']}"),
    ],
)
def test_customers_never_come_out_of_a_file_that_is_read(
    rows: list[Cells], caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(0)
    content = write(rows, headings=[*CUSTOMER_HEADINGS_FIRST, "memo"])
    reading = read_invoices(content.replace("CUST-4477", "CUST-4477 Quillax"))
    assert len(reading.invoices) + len(reading.refused) == 1
    said = [
        repr(reading),
        str(reading),
        reading.model_dump_json(),
        caplog.text,
        *capsys.readouterr(),
    ]
    assert secrets_in("\n".join(said)) == []


GOOD = write(invoice(), headings=CUSTOMER_HEADINGS_FIRST)


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(
            GOOD.replace("Quillax Example", '"Quillax "Ace" Example"'), id="quotes in quotes"
        ),
        pytest.param(GOOD.replace("Quillax Example", '"Quillax Example'), id="quote never closed"),
        pytest.param(
            GOOD.replace("Quillax Example", "Example, Quillax"), id="comma without quotes"
        ),
        pytest.param(GOOD.replace("Quillax Example", "Quillax Ex\ufffdmple"), id="wrong encoding"),
        pytest.param(GOOD.replace("Quillax Example", "Quillax\x00Example"), id="null character"),
        pytest.param(GOOD.replace("Quillax Example", "Quillax Example" * 100_000), id="huge cell"),
        pytest.param(GOOD.split("\r\n", 1)[1], id="no headings, so a customer comes first"),
        pytest.param(GOOD.replace("invoice_total", "Quillax Example"), id="customer as a heading"),
        pytest.param(GOOD.replace("sku", "rate"), id="a heading twice"),
    ],
)
def test_customers_never_come_out_of_a_file_that_is_refused(
    content: str, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(0)
    with pytest.raises(ValueError, match=r"\w") as caught:
        read_invoices(content)
    said = [*traceback.format_exception(caught.value), repr(caught.value), caplog.text]
    assert secrets_in("\n".join([*said, *capsys.readouterr()])) == []


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        (f"Fit clutch, call {PHONE} first", "Fit clutch, call [removed] first"),
        (f"Fit clutch\n{VIN}", "Fit clutch\n[removed]"),
        # The whole address. The pattern itself finds only the @ in it.
        ("Fit clutch, write to quillax@example.com", "Fit clutch, write to [removed]"),
        (f"{PHONE} or {VIN}", "[removed] or [removed]"),
        (f"Fit clutch, call {AREA_PHONE} first", "Fit clutch, call [removed] first"),
        # As a word processor writes it.
        (PHONE.replace("-", "\u2011"), "[removed]"),
        (f"{AREA_PHONE},quillax@example.com", "[removed]"),
        # A domain may start with a digit.
        (f"Write to {DIGIT_ADDRESS}", "Write to [removed]"),
        (f"Write to (quillax.{DIGIT_ADDRESS.replace('@', '@shop.')})", "Write to [removed]"),
        ("Call " + "+1" + "555" * 2 + "0100" + " first", "Call [removed] first"),
        ("Call " + "1" + "555" * 2 + "0100" + " first", "Call [removed] first"),
        (f"Call +1 {AREA_PHONE} or 1-{PHONE}", "Call [removed] or [removed]"),
        (f"Call {PHONE}x12 or {PHONE} ext. 3", "Call [removed] or [removed]"),
        (f"Call {PHONE.replace('-', '/')}", "Call [removed]"),
        (f"Call {PHONE.replace('-', '_')}", "Call [removed]"),
        # A letter may touch it.
        (f"Call {PHONE}c", "Call [removed]c"),
        (f"C{PHONE}", "C[removed]"),
        (f"Call{PHONE.replace('-', '.')}cell", "Call[removed]cell"),
        (f"C{AREA_PHONE}c", "C[removed]c"),
        (f"Tel+1 {PHONE}x12c", "Tel[removed]c"),
    ],
)
def test_what_identifies_someone_is_replaced_in_free_text(text: str, kept: str) -> None:
    lines: list[Line] = [LINES[0], ("Shop labor", text, "1", "5.00", "5.00")]
    reading = read_invoices(write(invoice(lines=lines)))
    found = only(reading)
    assert [row.description for row in found.rows] == [LINES[0][1], kept]
    assert [row.flags for row in found.rows] == [(), ("removed",)]
    assert found.flags == ()

    reading = read_invoices(write(invoice(vehicle_text=text)))
    assert only(reading).vehicle_text == kept
    assert only(reading).flags == ("removed",)
    assert all(row.flags == () for row in only(reading).rows)


def test_a_number_of_seven_digits_is_kept() -> None:
    """Many part numbers look like a phone number without its area code."""
    lines: list[Line] = [("Bolts", "QVX 555-0100", "1", "5.00", "5.00")]
    (row,) = only(read_invoices(write(invoice(lines=lines)))).rows
    assert (row.description, row.flags) == ("QVX 555-0100", ())


@pytest.mark.parametrize(
    "text",
    [
        "Belt C5555550142",
        "Belt 5555550142C",
        "Belt QVX5555550142-A2",
        "Belt C555-5550142",
        # More digits on either side are another number.
        f"Belt 7{PHONE}",
        f"Belt {PHONE}7",
        f"Belt C77{PHONE}77C",
    ],
)
def test_digits_that_look_like_a_part_number_are_kept(text: str) -> None:
    """Without separators between the groups, letters around ten digits make a part number."""
    (row,) = only(read_invoices(write(invoice(lines=[("Belt", text, "1", "5", "5")])))).rows
    assert (row.description, row.flags) == (text, ())


@pytest.mark.parametrize(
    "text",
    ["4 tires @ $25", "Dyno tune @ 22 psi", "Pull @6500rpm", "Plugs, 8@5.00", POWER],
)
def test_an_at_sign_without_an_address_is_kept(text: str) -> None:
    found = only(read_invoices(write(invoice(lines=[("Belt", text, "1", "5", "5")]))))
    assert (found.rows[0].description, found.rows[0].flags) == (text, ())
    assert only(read_invoices(write(invoice(vehicle_text=text)))).vehicle_text == text


def test_an_address_in_an_estimate_number_is_replaced() -> None:
    found = only(read_invoices(write(invoice(estimate_number="quillax@example.com"))))
    assert (found.estimates, found.flags) == (("[removed]",), ("removed",))


@pytest.mark.parametrize(
    "number",
    [
        "quillax@example.com",
        "Quillax",
        "T 1",
        "INVOI 1",
        "INV A 1",
        "INV A",
        "9" * 22,
        "T-1\u200b",
        "\u0665",
    ],
)
def test_a_number_that_does_not_look_like_one_is_not_repeated(number: str) -> None:
    """With shifted columns it may be a name."""
    reading = read_invoices(write(invoice(), invoice(number)))
    assert [found.ref for found in reading.invoices] == ["T-1"]
    (refused,) = reading.refused
    assert refused.ref == ""
    assert refused.reason == "Row 5: The invoice_number doesn't look like a number."


@pytest.mark.parametrize("number", ["9" * 21, "INV/2026.04-7#b", "INV 1001", "in 7"])
def test_other_ways_to_number_invoices(number: str) -> None:
    assert only(read_invoices(write(invoice(number)))).ref == number


@pytest.mark.parametrize(
    ("item", "kept", "flags"),
    [
        ("Belt for quillax@example.com", "Belt for [removed]", ("removed",)),
        (PHONE, PHONE, ()),
        (VIN, VIN, ()),
        ("2 @ 5", "2 @ 5", ()),
    ],
)
def test_only_an_address_is_replaced_in_a_product(
    item: str, kept: str, flags: tuple[str, ...]
) -> None:
    (row,) = only(read_invoices(write(invoice(lines=[(item, "", "1", "5.00", "5.00")])))).rows
    assert (row.item, row.flags) == (kept, flags)


def test_numbers_of_ten_digits_that_are_no_phone_are_kept() -> None:
    """Part, invoice and estimate numbers connect records. They are never cleaned."""
    lines: list[Line] = [("5550001234", "Belt", "1", "5.00", "5.00")]
    found = only(read_invoices(write(invoice("2026000142", lines, estimate_number="2026000077"))))
    assert (found.ref, found.estimates) == ("2026000142", ("2026000077",))
    assert (found.rows[0].item, found.rows[0].flags) == ("5550001234", ())


# 3. Refused as a whole


@pytest.mark.parametrize(
    "content",
    [
        "Date,Name,Amount\r\n2026-03-04,Belt,5.00\r\n",
        GOOD.split("\r\n", 1)[1],
        GOOD.replace(",", ";"),
        "%PDF\n1 0 obj\n",
    ],
    ids=["another report", "no headings", "semicolons", "not a table"],
)
def test_a_file_without_known_headings_is_refused(content: str) -> None:
    with pytest.raises(ValueError, match=r"(?i)heading"):
        read_invoices(content)


@pytest.mark.parametrize("missing", [[name] for name in NEEDED] + [NEEDED[1:4], NEEDED[1:]])
def test_all_missing_headings_are_named_and_no_others(missing: list[str]) -> None:
    content = write(invoice(), headings=[name for name in HEADINGS if name not in missing])
    with pytest.raises(ValueError, match=r"(?i)heading") as caught:
        read_invoices(content)
    assert [name for name in HEADINGS if re.search(rf"\b{name}\b", str(caught.value))] == [
        name for name in HEADINGS if name in missing
    ]


def test_columns_that_are_not_needed_may_be_missing() -> None:
    found = only(read_invoices(write(invoice(), headings=NEEDED)))
    assert (found.car, found.vehicle_text, found.estimates, found.flags) == (None, "", (), ())
    assert found.digest == only(read_invoices(write(invoice()))).digest


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        pytest.param(GOOD.replace("sku", "Rate"), r"\brate\b", id="a heading twice"),
        pytest.param(GOOD.replace("Fit", "Fit \ufffd"), "UTF-8", id="wrong encoding"),
        pytest.param(GOOD.replace("Fit", "Fit \x00"), r"\w", id="null character"),
        pytest.param(GOOD.replace("Fit", '"Fit "the" '), "(?i)quot", id="quotes in quotes"),
        pytest.param(GOOD.replace("Fit", '"Fit'), "(?i)quot", id="quote never closed"),
        # The headings are row 1.
        pytest.param(GOOD.replace("Fit", "Fit, "), r"(?i)row 3\b", id="a cell too many"),
        pytest.param(GOOD + "T-9,2026-03-04\r\n", r"(?i)row 5\b", id="cells missing"),
        pytest.param(GOOD.replace("Fit", "a" * 20_000_000), "20 MB", id="too large"),
        pytest.param("", "(?i)empty|no invoices", id="empty"),
        pytest.param("\ufeff\r\n \r\n", "(?i)empty|no invoices", id="only blank lines"),
        pytest.param(write(), "(?i)empty|no invoices", id="only headings"),
        pytest.param(write([{}, {}]), "(?i)empty|no invoices", id="only blank rows"),
    ],
)
def test_a_file_that_can_not_be_trusted_is_refused(content: str, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        read_invoices(content)


def test_a_file_with_too_many_rows_is_refused() -> None:
    headings, row = write(invoice(lines=LINES[:1]), headings=NEEDED).splitlines(keepends=True)
    with pytest.raises(ValueError, match="100,000 rows"):
        read_invoices(headings + row * 100_001)


def test_the_headings_in_the_guide_are_those_that_are_read() -> None:
    guide = (Path(__file__).parents[2] / "docs" / "workspace.md").read_text(encoding="utf-8")
    (headings,) = re.findall(r"^invoice_number,.*$", guide, re.M)
    assert sorted(headings.split(",")) == sorted(quickbooks.READ)
    assert only(read_invoices(write(invoice(), headings=headings.split(",")))).ref == "T-1"


@pytest.mark.parametrize("mark", [";", "\t"])
@pytest.mark.parametrize("quote", ["", '"'])
def test_a_file_with_other_separators_says_what_to_do(mark: str, quote: str) -> None:
    headings, rows = GOOD.split("\r\n", 1)
    headings = mark.join(f"{quote}{name}{quote}" for name in headings.split(","))
    with pytest.raises(ValueError, match=r"Save the file with commas between the columns\."):
        read_invoices(f"{headings}\r\n{rows.replace(',', mark)}")


@pytest.mark.parametrize(
    "second",
    [
        write(invoice("T-2")),
        "\ufeff" + write(invoice("T-2"), headings=NEEDED).upper(),
        write(invoice("T-2"), headings=HEADINGS[::-1]),
        "," + write(invoice("T-2")),
    ],
    ids=["same columns", "other columns", "other order", "a cell further"],
)
def test_two_files_in_one_are_refused(second: str) -> None:
    with pytest.raises(ValueError, match=r"Row 5 .*headings again"):
        read_invoices(write(invoice()) + second)


@pytest.mark.parametrize("heading", NEEDED)
def test_a_text_that_reads_like_a_heading_is_only_a_text(heading: str) -> None:
    lines: list[Line] = [(heading, heading.upper(), "1", "5.00", "5.00")]
    found = only(read_invoices(write(invoice(lines=lines, vehicle_text=heading))))
    (row,) = found.rows
    assert (row.item, row.description) == (heading, heading.upper())
    assert found.vehicle_text == heading


def test_two_texts_that_read_like_headings_are_only_texts() -> None:
    lines: list[Line] = [("Quantity", "invoice_number", "1", "5.00", "5.00")]
    (row,) = only(read_invoices(write(invoice(lines=lines)))).rows
    assert (row.item, row.description) == ("Quantity", "invoice_number")


@pytest.mark.parametrize("missing", NEEDED)
def test_a_second_file_without_one_of_the_headings_is_refused(missing: str) -> None:
    """Its rows would be read under the first headings, and a customer become a description."""
    headings = ["customer_name" if name == missing else name for name in NEEDED]
    for shift in range(len(NEEDED)):
        second = write(invoice("T-2"), headings=headings[shift:] + headings[:shift])
        with pytest.raises(ValueError, match=r"Row 5 .*headings again") as caught:
            read_invoices(write(invoice(), headings=NEEDED) + second)
        assert secrets_in(str(caught.value)) == []


@pytest.mark.parametrize(
    ("cells", "again"),
    [
        ([""] * 5 + NEEDED[5:], True),
        ([""] * 6 + NEEDED[6:], False),
        ([NEEDED[-1]] * 11, False),
        (['\ufeff"Invoice_Number"', *[""] * 10], True),
        (["", "invoice_number", *[""] * 9], False),
    ],
    ids=["six", "five", "one of them often", "in its own column", "in another column"],
)
def test_half_of_the_headings_or_the_first_in_its_place_are_headings(
    cells: list[str], again: bool
) -> None:
    content = write(
        invoice(), [dict(zip(NEEDED, cells, strict=True))], invoice("T-2"), headings=NEEDED
    )
    if again:
        with pytest.raises(ValueError, match=r"Row 5 .*headings again"):
            read_invoices(content)
        return
    reading = read_invoices(content)
    assert [(found.ref, len(found.rows), found.notes) for found in reading.invoices] == [
        ("T-1", 3, ()),
        ("T-2", 3, ()),
    ]
    assert len(reading.refused) == 1


def test_headings_that_are_cut_off_are_refused_too() -> None:
    for count in range(1, len(HEADINGS)):
        with pytest.raises(ValueError, match=r"Row 5 has"):
            read_invoices(write(invoice()) + ",".join(HEADINGS[-count:]) + "\r\n")


# 4. Refused as one invoice


def changed(index: int, **cells: str) -> list[Cells]:
    rows = invoice()
    rows[index] |= cells
    return rows


@pytest.mark.parametrize(
    ("rows", "heading"),
    [
        pytest.param(invoice()[:2], "invoice_subtotal", id="a row is missing"),
        pytest.param(
            invoice(invoice_subtotal="1504.11", invoice_total="1504.11"),
            "invoice_subtotal",
            id="a cent more than the rows",
        ),
        pytest.param(
            [row | {"invoice_total": "1594.36"} for row in invoice(invoice_tax="90.25")],
            "invoice_total",
            id="a cent more than with tax",
        ),
        pytest.param(changed(1, invoice_date="2026-03-05"), "invoice_date", id="two dates"),
        pytest.param(changed(2, invoice_total="1504.11"), "invoice_total", id="two totals"),
        pytest.param(changed(2, invoice_subtotal="9.00"), "invoice_subtotal", id="two subtotals"),
        pytest.param(changed(0, invoice_tax="9.00"), "invoice_tax", id="two taxes"),
        pytest.param(changed(2, invoice_total=""), "invoice_total", id="a total on some rows"),
        pytest.param(changed(2, line_number="2"), "line_number", id="a line twice"),
        pytest.param(changed(2, line_number="02"), "line_number", id="a line twice, as 02"),
        pytest.param(invoice() * 2, "line_number", id="the invoice twice"),
        pytest.param(changed(1, product_service="a" * 161), "product_service", id="long product"),
        pytest.param(changed(1, description="a" * 4001), "description", id="long description"),
        pytest.param(invoice(estimate_number="1" * 161), "estimate_number", id="long estimate"),
        pytest.param(invoice(vehicle_text="a" * 4001), "vehicle_text", id="long vehicle"),
        # An estimate has the same columns. Its hours are only what somebody expected.
        pytest.param(invoice(transaction_type="Estimate"), "transaction_type", id="an estimate"),
    ],
)
def test_one_bad_invoice_is_refused_and_the_others_load(rows: list[Cells], heading: str) -> None:
    assert re.search(rf"\b{heading}\b", refusal(rows))


@pytest.mark.parametrize(
    "text",
    [
        "3/4/2026",
        "03/04/2026",
        "04.03.2026",
        "2026-3-4",
        "20260304",
        "2026-W10-3",
        "2026-03-04 00:00:00",
        "Mar 4, 2026",
        "46085",  # the same day in a spreadsheet
        "2026-02-30",
        "２０２６-03-04",  # noqa: RUF001 - digits of another script on purpose
        "",
    ],
)
def test_a_date_is_year_month_and_day(text: str) -> None:
    reason = refusal(invoice(invoice_date=text))
    assert "invoice_date" in reason
    assert "YYYY-MM-DD" in reason
    assert not text or text not in reason


@pytest.mark.parametrize(
    ("day", "good"),
    [("1949-12-31", False), ("1950-01-01", True), ("2099-12-31", True), ("2100-01-01", False)],
)
def test_a_date_is_between_1950_and_2099(day: str, good: bool) -> None:
    rows = invoice(invoice_date=day)
    if good:
        assert only(read_invoices(write(rows))).day == date.fromisoformat(day)
    else:
        assert re.search(r"invoice_date.*1950.*2099", refusal(rows))


def single(heading: str, value: str) -> list[Cells]:
    """An invoice of one row that adds up while this heading has this value."""
    line = ("Belt", "", "1", value, value) if heading == "rate" else ("Belt", "", value, "1", value)
    return invoice(lines=[line], invoice_tax=value if heading == "invoice_tax" else "0")


NUMBERS = ["quantity", "rate", "amount", "invoice_subtotal", "invoice_tax", "invoice_total"]


@pytest.mark.parametrize("heading", [*NUMBERS, "line_number"])
@pytest.mark.parametrize(
    ("text", "value"),
    [
        # What a careless reader would make of it. The rest of the invoice agrees with that.
        ("1e1", "10"),
        ("1E+01", "10"),
        ("1,250.00", "1250.00"),
        ("$5.00", "5.00"),
        ("(5.00)", "-5.00"),
        ("+5", "5"),
        ("=5", "5"),
        ("1_000", "1000"),
        ("\u0665", "5"),  # an Arabic five
        ("0000000000001", "1"),
        ("NaN", "1"),
        ("sNaN", "1"),
        ("Infinity", "1"),
        ("-inf", "1"),
        ("five", "5"),
        ("", "0"),
        pytest.param("9" * 5000, "1", id="5000 digits"),
    ],
)
def test_a_number_that_is_not_a_plain_one(heading: str, text: str, value: str) -> None:
    reason = refusal([row | {heading: text} for row in single(heading, value)])
    assert re.search(rf"\b{heading}\b", reason)
    assert not text or text not in reason


@pytest.mark.parametrize("heading", NUMBERS)
@pytest.mark.parametrize("value", ["5", " 5.00 ", "1250.00", "-5.00", "4999999999.99"])
def test_plain_numbers_load(heading: str, value: str) -> None:
    rows = single(heading, value.strip())
    found = only(read_invoices(write([row | {heading: value} for row in rows])))
    row = found.rows[0]
    values = (row.quantity, row.rate, row.amount, found.subtotal, found.tax, found.total)
    assert dict(zip(NUMBERS, values, strict=True))[heading] == Decimal(value)


def test_money_has_no_fractions_of_a_cent() -> None:
    lines: list[Line] = [
        ("Belt", "", "1", "2.505", "2.505"),
        ("Clip", "", "1", "2.495", "2.495"),
    ]
    assert re.search(r"\bamount\b", refusal(invoice(lines=lines)))


@pytest.mark.parametrize("heading", [name for name in NUMBERS if name != "rate"] + ["line_number"])
def test_only_a_rate_has_more_than_4_decimals(heading: str) -> None:
    assert heading in refusal([row | {heading: "1.00000"} for row in single(heading, "1")])


def test_a_number_has_at_most_12_digits_with_its_decimals() -> None:
    assert refusal(single("amount", "99999999999.99"))


def test_an_invoice_has_at_most_500_rows() -> None:
    lines: list[Line] = [("Belt", "", "1", "5.00", "5.00")] * 501
    assert "500 rows" in refusal(invoice(lines=lines))
    assert len(only(read_invoices(write(invoice(lines=lines[:500])))).rows) == 500


def test_rows_without_an_invoice_number_are_listed_once() -> None:
    """Such as a row with a grand total below the table."""
    reading = read_invoices(write(invoice(), invoice("", LINES[:1]), invoice("", LINES[1:])))
    assert [found.ref for found in reading.invoices] == ["T-1"]
    (refused,) = reading.refused
    assert refused.ref == ""
    assert "invoice_number" in refused.reason


def test_refused_invoices_are_listed_in_the_order_of_the_file() -> None:
    bad = [invoice(number, invoice_date="") for number in ("T-9", "T-3", "T-5")]
    reading = read_invoices(write(bad[0], invoice("T-4"), bad[1], bad[2]))
    assert [refused.ref for refused in reading.refused] == ["T-9", "T-3", "T-5"]
    assert [found.ref for found in reading.invoices] == ["T-4"]


@pytest.mark.parametrize("kind", ["Invoice", "INVOICE", " invoice ", ""])
def test_an_invoice_may_say_so_or_nothing(kind: str) -> None:
    assert only(read_invoices(write(invoice(transaction_type=kind)))).ref == "T-1"


# 5. Loaded and flagged


def test_a_row_with_only_a_description_is_a_note() -> None:
    rows = invoice()
    empty = {"line_number": "", "product_service": "", "quantity": "", "rate": "", "amount": ""}
    notes = [rows[0] | empty | {"description": text} for text in ("Cam swap", f"Call {PHONE}")]
    plain = only(read_invoices(write(rows)))
    found = only(read_invoices(write(rows[:1] + notes[:1] + rows[1:])))
    assert (plain.notes, found.notes, found.flags) == ((), ("Cam swap",), ())
    assert found.rows == plain.rows
    assert found.digest != plain.digest
    both = only(read_invoices(write(rows + notes)))
    assert (both.notes, both.flags) == (("Cam swap", "Call [removed]"), ("removed",))
    assert both.digest == digest(*notes[::-1], *rows)
    for heading in ("description", "quantity", "rate", "amount"):
        filled = notes[0] | {heading: "" if heading == "description" else "1"}
        assert refusal([*rows, filled | {"line_number": "9"}])


def test_a_rate_is_kept_as_it_is_written() -> None:
    lines: list[Line] = [("Labor", "", "1.5", "133.3333333333", "200.00")]
    (row,) = only(read_invoices(write(invoice(lines=lines)))).rows
    assert (str(row.rate), row.flags) == ("133.3333333333", ())
    lines = [("Labor", "", "1.5", "133.33333333333", "200.00")]
    assert "rate" in refusal(invoice(lines=lines))


@pytest.mark.parametrize("end", ["flat rate", "$450 total"])
def test_the_kind_comes_from_the_whole_description(end: str) -> None:
    lines: list[Line] = [("Labor", text, "1", "5.00", "5.00") for text in ("", "Fit it. " * 99)]
    lines += [
        (item, text + end, quantity, rate, amount) for item, text, quantity, rate, amount in lines
    ]
    rows = only(read_invoices(write(invoice(lines=lines)))).rows
    assert [row.kind for row in rows] == ["hours", "hours", "unknown", "unknown"]


@pytest.mark.parametrize(
    "work", ["Sub-let: " * 9, "Fit it: " * 12 + "sub-let", "Fit it - " * 12 + "sub-let"]
)
def test_a_dash_inside_a_word_separates_nothing(work: str) -> None:
    """The kind reads only so many names, and "sub let" would count as labor."""
    lines: list[Line] = [("Labor", work, "1", "5.00", "5.00")]
    (row,) = only(read_invoices(write(invoice(lines=lines)))).rows
    assert row.kind == guess_kind("Labor", work) == "unknown"


@pytest.mark.parametrize(
    ("quantity", "rate", "amount", "flags"),
    [
        ("2", "10.00", "20.00", set()),
        ("2", "10.00", "20.01", {"amount"}),
        ("1", "10.00", "25.00", {"amount"}),
        # Half a cent, rounded either way.
        ("0.5", "10.01", "5.01", set()),
        ("0.5", "10.01", "5.00", set()),
        ("1.3333", "120.00", "160.00", set()),
        ("1", "-50.00", "-50.00", {"negative"}),
        ("-1", "50.00", "-50.00", {"negative"}),
        ("-1", "-50.00", "50.00", {"negative"}),
        ("1", "0.00", "0.00", {"zero"}),
        ("0", "120.00", "0.00", {"zero"}),
        ("0", "120.00", "60.00", {"zero", "amount"}),
        ("-1", "50.00", "50.00", {"negative", "amount"}),
    ],
)
def test_a_row_to_look_at_is_loaded_as_it_is_and_flagged(
    quantity: str, rate: str, amount: str, flags: set[str]
) -> None:
    lines: list[Line] = [LINES[0], ("Shop labor", "", quantity, rate, amount)]
    good, row = only(read_invoices(write(invoice(lines=lines)))).rows
    assert (row.quantity, row.rate, row.amount) == tuple(map(Decimal, (quantity, rate, amount)))
    assert set(row.flags) == flags
    assert len(row.flags) == len(flags)
    assert good.flags == ()


@pytest.mark.parametrize(
    ("lines", "off"),
    [
        ([("Belt", "", "0", "0", "0.00")], True),
        ([LINES[0], ("Credit", "", "1", "-680.00", "-680.00")], True),
        ([("Refund", "", "1", "-5.00", "-5.00")], True),
        ([("Belt", "", "1", "0.01", "0.01")], False),
    ],
)
def test_an_invoice_with_nothing_to_pay_is_off(lines: list[Line], off: bool) -> None:
    assert only(read_invoices(write(invoice(lines=lines)))).off is off


@pytest.mark.parametrize(
    "rows",
    [
        invoice(vehicle_year="08-14", vehicle_make="Orion"),
        invoice(vehicle_year="15", vehicle_make="Orion"),
        invoice(vehicle_make="Orion", vehicle_model="a" * 51),
        invoice(vehicle_make="Orion", vehicle_model=f"Coupe {VIN}"),
        [
            row | {"vehicle_make": make}
            for row, make in zip(invoice(), ["Orion", "Vela", ""], strict=True)
        ],
    ],
    ids=["years", "short year", "too long", "with a VIN", "two makes"],
)
def test_a_vehicle_that_can_not_be_told_is_left_out_and_flagged(rows: list[Cells]) -> None:
    """The prices are still good, so the invoice loads."""
    found = only(read_invoices(write(rows)))
    assert (found.car, found.flags) == (None, ("vehicle",))
    assert len(found.rows) == 3


def test_a_vehicle_or_estimate_number_on_some_of_the_rows_counts_for_the_invoice() -> None:
    rows = changed(1, vehicle_make="Orion", vehicle_text="Orion coupe")
    rows[2] |= {"vehicle_model": "Coupe", "estimate_number": "E-7"}
    found = only(read_invoices(write(rows)))
    assert found.car == Car(make="Orion", model="Coupe")
    assert (found.vehicle_text, found.estimates, found.flags) == ("Orion coupe", ("E-7",), ())


@pytest.mark.parametrize("nothing", ["N/A", "none", "None", "-", " UNKNOWN ", "nan", "NULL", "NA"])
def test_a_cell_that_says_there_is_nothing_is_empty(nothing: str) -> None:
    columns = [*HEADINGS[11:16], "estimate_number"]
    filled = dict.fromkeys(columns, nothing)
    lines: list[Line] = [(nothing, nothing, "1", "5.00", "5.00")]
    rows = [[row | filled for row in made] for made in (invoice(lines=lines), invoice("T-2"))]
    reading = read_invoices(write(*rows))
    found = reading.invoices[0]
    assert (found.car, found.vehicle_text, found.estimates, found.flags) == (None, "", (), ())
    assert (found.rows[0].item, found.rows[0].description) == (nothing.strip(),) * 2
    assert found.digest == only(read_invoices(write(invoice(lines=lines)))).digest
    # Next to a row that says something, it doesn't contradict.
    some = changed(1, vehicle_make="Orion", estimate_number="E-7")
    some[0] |= filled
    found = only(read_invoices(write(some)))
    assert (found.car, found.estimates, found.flags) == (Car(make="Orion"), ("E-7",), ())


def test_two_vehicle_texts_or_estimate_numbers_on_one_invoice() -> None:
    rows = invoice(vehicle_text="Orion coupe", estimate_number="E-7")
    rows[1] |= {"vehicle_text": "Vela wagon", "estimate_number": "E-8"}
    found = only(read_invoices(write(rows)))
    assert (found.vehicle_text, found.estimates) == ("", ("E-7", "E-8"))
    assert set(found.flags) == {"vehicle", "estimate"}


# 6. The digest


def digest(*rows: Cells, headings: list[str] = HEADINGS) -> str:
    return only(read_invoices(write(list(rows), headings=headings))).digest


def test_the_digest_stays_while_nothing_that_is_read_changes() -> None:
    rows = invoice(vehicle_make="Orion", estimate_number="E-7")
    same = digest(*rows)
    assert digest(*rows, headings=HEADINGS[::-1]) == same
    assert digest(*rows, headings=[*HEADINGS, "memo"]) == same
    assert digest(*rows[::-1]) == same
    assert digest(*(row | OTHER_CUSTOMER for row in rows)) == same
    assert digest(*(row | {"sku": "Z-1", "taxable": "no"} for row in rows)) == same
    # The same values in other digits, as another export may write them.
    assert digest(rows[0] | {"quantity": "1.00", "rate": "680"}, *rows[1:]) == same
    assert digest(*(row | {"invoice_tax": "0", "invoice_total": "1504.1"} for row in rows)) == same


def test_the_digest_ignores_capitals_in_an_estimate_number_and_line_endings() -> None:
    assert digest(*invoice(estimate_number="e-7")) == digest(*invoice(estimate_number="E-7"))
    texts = [f"Fit clutch{end}Road test" for end in ("\n", "\r\n", "\r")]
    made = {digest(*changed(1, description=text, vehicle_text=text)) for text in texts}
    assert len(made) == 1


def test_the_digest_changes_when_a_contradiction_is_corrected() -> None:
    def some(heading: str, *values: str) -> str:
        rows = invoice()
        for row, value in zip(rows, values, strict=False):
            row[heading] = value
        return digest(*rows)

    for heading in HEADINGS[11:17]:
        made = [some(heading, *values) for values in (("V-1", "V-2"), ("V-1", "V-3"), ("",))]
        assert len(set(made)) == 3
        assert some(heading, "V-2", "V-1") == made[0]
    assert some("vehicle_year", "08-14") != some("vehicle_year", "08-15")


def test_a_new_digest_needs_a_new_version() -> None:
    """If this fails, raise READER_VERSION. Saved digests would make every invoice look changed."""
    row = invoice(vehicle_make="Orion", estimate_number="E-7", vehicle_text=f"Call {PHONE}")
    assert (quickbooks.READER_VERSION, digest(*row)) == (
        2,
        "749cf2c4de852161259d68bf28c5f98077a244724a5d2fe42a6e1ef243935d66",
    )


def test_the_digest_holds_nothing_about_the_customer() -> None:
    """Someone could try all phone numbers until the digest fits."""
    one, other = (
        digest(*changed(1, description=f"Call {'-'.join(['555', '555', end])}"))
        for end in ("0142", "0143")
    )
    assert one == other


def test_the_digest_stays_when_the_app_guesses_better(monkeypatch: pytest.MonkeyPatch) -> None:
    before = only(read_invoices(write(invoice())))
    monkeypatch.setattr(quickbooks, "guess_kind", lambda item, description: "unknown")
    after = only(read_invoices(write(invoice())))
    assert {row.kind for row in after.rows} == {"unknown"}
    assert after.digest == before.digest


def test_the_digest_stays_next_to_other_invoices() -> None:
    rows = invoice(estimate_number="E-7")
    found = read_invoices(write(rows, invoice("T-2", estimate_number="E-7"))).invoices[0]
    assert found.flags == ("estimate",)
    assert found.digest == digest(*rows)


def test_the_digest_changes_with_every_value_that_is_read() -> None:
    cheaper: list[Line] = [("QVX-30110", LINES[0][1], "1", "680.00", "679.00"), *LINES[1:]]
    versions = [
        invoice(),
        invoice(invoice_date="2026-03-05"),
        invoice(estimate_number="E-7"),
        invoice(vehicle_year="2015"),
        invoice(vehicle_make="Orion"),
        invoice(vehicle_model="Orion"),
        invoice(vehicle_engine="Orion"),
        invoice(vehicle_text="Orion"),
        invoice(invoice_tax="1.00"),
        invoice(lines=cheaper),
        invoice(lines=[LINES[1], LINES[0], LINES[2]]),
        changed(0, product_service="QVX-30111"),
        changed(0, description="Clutch kit"),
        changed(0, quantity="2"),
        changed(0, rate="681.00"),
        # The same words in another cell.
        changed(2, product_service="Card", description="fee"),
        changed(2, product_service="", description="Card fee"),
    ]
    assert len({digest(*rows) for rows in versions}) == len(versions)


# 7. Other ways to write the same table


@pytest.mark.parametrize(
    "content",
    [
        write(invoice(), headings=HEADINGS[::-1]),
        write(invoice(), headings=["memo", *HEADINGS, "", ""]),
        write(invoice()).replace(",".join(HEADINGS), ", ".join(HEADINGS).upper()),
        "\ufeff" + write(invoice()),
        write(invoice()).replace("\r\n", "\n"),
        write(invoice()).replace("\r\n", "\r\n\r\n") + "," * 27 + "\r\n , " + "," * 26,
        write(invoice()[::-1]),
    ],
    ids=["other order", "extra", "upper case", "mark", "newlines", "blank rows", "rows reversed"],
)
def test_another_way_to_write_the_same_table(content: str) -> None:
    assert read_invoices(content) == read_invoices(write(invoice()))
    assert len(only(read_invoices(content)).rows) == 3


def test_a_cell_that_a_spreadsheet_would_run_is_plain_text() -> None:
    texts = [
        "=1+1",
        "+Belt",
        "-Belt",
        "@Belt",
        '=HYPERLINK("https://example.com")',
        "- front\n- rear",
    ]
    lines: list[Line] = [(text, "", "1", "5.00", "5.00") for text in texts]
    rows = only(read_invoices(write(invoice(lines=lines)))).rows
    assert [row.item for row in rows] == texts
    lines = [("Belt", text, "1", "5.00", "5.00") for text in texts if "@" not in text]
    rows = only(read_invoices(write(invoice(lines=lines)))).rows
    assert [row.description for row in rows] == [text for text in texts if "@" not in text]


def test_rows_of_one_invoice_need_not_be_next_to_each_other() -> None:
    first, second = invoice("T-1"), invoice("T-2", LINES[:2])
    mixed = [first[2], second[1], first[0], second[0], first[1]]
    reading = read_invoices(write(mixed))
    assert reading == read_invoices(write(first, second))
    assert [len(found.rows) for found in reading.invoices] == [3, 2]


def test_an_invoice_number_in_capitals_or_not_is_the_same_invoice() -> None:
    rows = invoice("t-1")
    rows[1]["invoice_number"] = "T-1"
    found = only(read_invoices(write(rows)))
    assert (found.ref, len(found.rows)) == ("t-1", 3)
    assert found.digest == only(read_invoices(write(invoice("T-1")))).digest
    (refused,) = read_invoices(write(invoice("T-1"), invoice("t-1"))).refused
    assert (refused.ref, "line_number" in refused.reason) == ("T-1", True)
    reading = read_invoices(write(invoice("1001"), invoice("1001.0")))
    assert [found.ref for found in reading.invoices] == ["1001", "1001.0"]


# 8. Invoices that belong together


def test_the_same_content_under_another_number_is_a_possible_duplicate() -> None:
    reading = read_invoices(
        write(
            invoice("T-1"),
            invoice("T-2", LINES[:2]),
            invoice("T-3"),
            invoice("T-4", invoice_date="2026-03-05"),
            invoice("T-5", invoice_tax="1.00"),
            invoice("T-6", LINES[:2]),
            [
                row | OTHER_CUSTOMER
                for row in invoice("T-7", estimate_number="E-7", vehicle_make="Orion")
            ],
            [row | {"description": "Other"} for row in invoice("T-8")],
            invoice("T-9", invoice_total="1.00"),  # refused
        )
    )
    assert reading.duplicates == (("T-1", "T-3", "T-7"), ("T-2", "T-6"))
    assert [found.ref for found in reading.invoices] == [f"T-{n}" for n in range(1, 9)]


def test_invoices_that_share_an_estimate_are_flagged() -> None:
    """Each may hold only some of the hours."""
    reading = read_invoices(
        write(
            invoice("T-1", estimate_number="E-7"),
            invoice("T-2", LINES[:1], estimate_number="E-8"),
            invoice("T-3", LINES[:2], estimate_number="E-7"),
            invoice("T-4", LINES[1:]),
            invoice("T-5", LINES[1:2]),
            invoice("T-6", LINES[2:], estimate_number="E-9"),
            # The other half of the job is missing, whatever is wrong with this invoice.
            invoice("T-7", estimate_number="E-9", invoice_date=""),
        )
    )
    capitals = write(invoice("T-1", estimate_number="E-7"), invoice("T-2", estimate_number="e-7"))
    assert {found.flags for found in read_invoices(capitals).invoices} == {("estimate",)}
    flagged = {found.ref: found.flags for found in reading.invoices}
    shared = ("estimate",)
    assert flagged == {"T-1": shared, "T-2": (), "T-3": shared, "T-4": (), "T-5": (), "T-6": shared}


# 9. Large and hostile files


def test_2000_invoices_with_40000_rows_are_read_in_seconds() -> None:
    lines: list[Line] = LINES * 6 + LINES[:2]
    content = write(*(invoice(f"T-{n}", lines, estimate_number=f"E-{n}") for n in range(2000)))
    started = time.perf_counter()
    reading = read_invoices(content)
    assert time.perf_counter() - started < 10
    assert len(reading.invoices) == 2000
    assert sum(len(found.rows) for found in reading.invoices) == 40_000


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(GOOD.replace("Fit", "a" * 10_000_000), id="one huge cell"),
        pytest.param(GOOD + "T-9" + "," * 1_000_000, id="a million commas"),
        pytest.param("memo" + "," * 1_000_000 + "\r\n" + GOOD, id="a million headings"),
        pytest.param(GOOD.replace("Fit", '"' * 100_001), id="100,001 quotes"),
        pytest.param(GOOD + '"' * 100_001, id="100,001 quotes at the end"),
        pytest.param(";" * 130_000 + "\r\n" + GOOD, id="130,000 semicolons as a heading"),
    ],
)
def test_a_hostile_file_is_refused_at_once(content: str) -> None:
    started = time.perf_counter()
    with pytest.raises(ValueError, match=r"\w") as caught:
        read_invoices(content)
    assert time.perf_counter() - started < 5
    assert len(str(caught.value)) < 1000


def test_an_invoice_with_100000_quotes_is_refused_at_once() -> None:
    started = time.perf_counter()
    assert "description" in refusal(changed(1, description='"' * 100_000))
    assert time.perf_counter() - started < 5


@pytest.mark.parametrize("text", ["a" * 3998 + " @", "@" * 4000, "1" * 4000, "a.-" * 1333])
def test_a_file_full_of_long_descriptions_does_not_hang(text: str) -> None:
    """Looking for an address must not try every letter of a long word as its beginning."""
    line: Line = ("Belt", text, "1", "5.00", "5.00")
    content = write(*(invoice(f"T-{n}", [line] * 10, **OTHER_CUSTOMER) for n in range(200)))
    started = time.perf_counter()
    assert len(read_invoices(content).invoices) == 200
    assert time.perf_counter() - started < 10


def test_labor_with_thousands_of_empty_lines_does_not_hang() -> None:
    """The guess of the kind looks for "parts" behind every line break."""
    line: Line = ("Labor", "a" + "\n" * 3998 + "x", "1", "5.00", "5.00")
    content = write(*(invoice(f"T-{n}", [line] * 10) for n in range(200)))
    started = time.perf_counter()
    reading = read_invoices(content)
    assert time.perf_counter() - started < 10
    assert {row.kind for found in reading.invoices for row in found.rows} == {"hours"}
    assert reading.invoices[0].rows[0].description == line[1]


@pytest.mark.parametrize("text", [":" * 200, "- " * 400, ":-" * 200])
def test_descriptions_full_of_separators_do_not_hang(text: str) -> None:
    """Each one starts another name to guess from."""
    line: Line = ("Labor", text, "1", "5.00", "5.00")
    content = write(*(invoice(f"T-{n}", [line] * 100) for n in range(200)))
    started = time.perf_counter()
    assert len(read_invoices(content).invoices) == 200
    assert time.perf_counter() - started < 6


def test_no_value_is_shown_when_a_result_is_printed() -> None:
    """A description can hold a name that nothing recognizes."""
    reading = read_invoices(write(invoice(vehicle_text="Orion of Quillax", vehicle_make="Orion")))
    refused = read_invoices(write(invoice(invoice_date="")))
    for shown in (reading, reading.invoices[0], reading.invoices[0].rows[0], refused):
        assert not re.search("Orion|Clutch|680|T-1", f"{shown!r} {shown}")
    assert "T-1" not in f"{refused.refused[0]!r}"
    row = reading.invoices[0].rows[0]
    for record, values in ((row, {"line": "Quillax"}), (reading, {"refused": "Quillax"})):
        with pytest.raises(ValidationError) as caught:
            type(record).model_validate(values)
        assert "Quillax" not in str(caught.value)


def test_20000_invoices_that_all_look_alike_do_not_hang() -> None:
    line = write(invoice("T-0", LINES[:1], estimate_number="E-7")).split("\r\n")
    rows = [line[1].replace("T-0", f"T-{n}") for n in range(20_000)]
    started = time.perf_counter()
    reading = read_invoices("\r\n".join([line[0], *rows]))
    assert time.perf_counter() - started < 10
    assert reading.duplicates == (tuple(f"T-{n}" for n in range(20_000)),)
    assert all(found.flags == ("estimate",) for found in reading.invoices)


# 10. Whatever is written comes back

# Without what is refused or replaced on purpose, and without blanks at the ends.
WORDS = (
    st.text(
        st.characters(exclude_categories=["Cs", "Cc"], exclude_characters="\ufffd")
        | st.sampled_from('\n",;=+-'),
        max_size=40,
    )
    .map(str.strip)
    .filter(lambda text: not IDENTIFIER.search(text))
)
NUMBER = st.text("ABCabc0123456789-/", min_size=1, max_size=12)


def says_something(text: str) -> bool:
    return text.casefold() not in quickbooks.NOTHING


def decimals(places: int) -> st.SearchStrategy[Decimal]:
    return st.integers(-(10**8), 10**8).map(lambda value: Decimal(value).scaleb(-places))


ROW = st.tuples(WORDS, WORDS, decimals(4), decimals(10), decimals(2))
INVOICE = st.tuples(
    NUMBER.filter(lambda text: any(map(str.isdigit, text))),
    st.dates(date(1950, 1, 1), date(2099, 12, 31)),
    NUMBER.filter(says_something) | st.just(""),
    WORDS.filter(says_something),
    decimals(2),
    st.dictionaries(st.integers(1, 10**6), ROW, min_size=1, max_size=5),
)


@settings(deadline=None)
@given(
    st.lists(INVOICE, min_size=1, max_size=5, unique_by=lambda made: made[0].casefold()),
    st.permutations(HEADINGS),
    st.randoms(use_true_random=False),
    st.sampled_from([csv.QUOTE_ALL, csv.QUOTE_MINIMAL]),
)
def test_any_invoices_in_this_layout_come_back_exactly(
    made: list[tuple[str, date, str, str, Decimal, dict[int, tuple[Any, ...]]]],
    headings: list[str],
    shuffle: Any,
    quoting: Any,
) -> None:
    rows = []
    for ref, day, estimate, vehicle, tax, lines in made:
        subtotal = sum((line[4] for line in lines.values()), Decimal(0))
        rows += [
            CUSTOMER
            | {
                "invoice_number": ref,
                "invoice_date": day.isoformat(),
                "estimate_number": estimate,
                "vehicle_text": vehicle,
                "line_number": str(number),
                "product_service": item,
                "description": description,
                "quantity": f"{quantity:f}",
                "rate": f"{rate:f}",
                "amount": f"{amount:f}",
                "invoice_subtotal": f"{subtotal:f}",
                "invoice_tax": f"{tax:f}",
                "invoice_total": f"{subtotal + tax:f}",
            }
            for number, (item, description, quantity, rate, amount) in lines.items()
        ]
    shuffle.shuffle(rows)
    output = StringIO(newline="")
    writer = csv.DictWriter(output, headings, restval="", quoting=quoting)
    writer.writeheader()
    writer.writerows(rows)

    reading = read_invoices(output.getvalue())

    assert reading.refused == ()
    first = list(dict.fromkeys(row["invoice_number"] for row in rows))
    assert [found.ref for found in reading.invoices] == first
    by_ref = {found.ref: found for found in reading.invoices}
    for ref, day, estimate, vehicle, tax, lines in made:
        found = by_ref[ref]
        assert (found.day, found.vehicle_text) == (day, vehicle)
        assert found.estimates == ((estimate,) if estimate else ())
        assert {
            row.line: (row.item, row.description, row.quantity, row.rate, row.amount)
            for row in found.rows
        } == lines
        assert [row.line for row in found.rows] == sorted(lines)
        assert found.tax == tax
        assert found.total == found.subtotal + tax
        assert found.subtotal == sum(line[4] for line in lines.values())


# --- QuickBooks' own export ---------------------------------------------------------------

ORDINARY = """Demo Shop,,,,,,,,,
Sales by Product/Service Detail,,,,,,,,,
"January 1 - December 31, 2026",,,,,,,,,
,,,,,,,,,
,Transaction date,Transaction type,Num,Customer,Memo/Description,Quantity,Sales price,Amount,Balance
Clutch kit,,,,,,,,,
,03/04/2026,Invoice,1001,Quillax Example,2015 Ford Mustang GT clutch kit,1,680.00,680.00,680.00
,04/09/2026,Invoice,1002,Example Company 008,Kit 2011-2014 Mustang,1,"$1,280.50","$1,280.50",1960.50
Total for Clutch kit,,,,,,2,,"$1,960.50",
Labor,,,,,,,,,
,03/04/2026,Invoice,1001,Quillax Example,Replace clutch,6.5,120.00,780.00,780.00
,04/09/2026,Invoice,1002,Example Company 008,Diagnosis,,,90.00,870.00
Total for Labor,,,,,,6.5,,$870.00,
TOTAL,,,,,,,,"$2,830.50",
"Accrual Basis Friday, January 1, 2027",,,,,,,,,
"""


def test_the_ordinary_export_of_quickbooks_is_read_as_it_is() -> None:
    reading = read_invoices(ORDINARY)
    assert reading.ordinary
    assert reading.refused == ()
    first, second = reading.invoices
    assert (first.ref, first.day, first.total) == ("1001", date(2026, 3, 4), Decimal("1460.00"))
    assert [(row.quantity, row.rate, row.amount) for row in first.rows] == [
        (Decimal(1), Decimal(680), Decimal(680)),
        (Decimal("6.5"), Decimal(120), Decimal(780)),
    ]
    assert first.car is not None
    assert first.car.text() == "2015 Ford Mustang GT"
    assert second.car is None, "the years that a part fits are no vehicle"
    assert second.total == Decimal("1370.50")
    assert (second.rows[1].quantity, second.rows[1].rate) == (Decimal(1), Decimal(90)), (
        "only an amount is one"
    )
    assert "Quillax" not in reading.model_dump_json()
    assert "Example Company" not in reading.model_dump_json()


def _items(content: str) -> set[str]:
    return {row.item for one in read_invoices(content).invoices for row in one.rows}


def test_the_heading_of_a_group_is_the_product() -> None:
    """The report has no column for it. Without it, no hours are known from "Labor"."""
    first = read_invoices(ORDINARY).invoices[0]
    assert [(row.item, row.kind) for row in first.rows] == [
        ("Clutch kit", "part"),
        ("Labor", "hours"),
    ]


@pytest.mark.parametrize(
    "content",
    [
        ORDINARY.replace("Clutch kit,,", "Quillax Example,,"),
        ORDINARY.replace("Quillax Example", "Example Fleet:Quillax").replace(
            "Clutch kit,,", "Quillax,,"
        ),
        ORDINARY.replace("Quillax Example", ""),
        ORDINARY.replace("Num,Customer", "Num,Salesperson"),
        ORDINARY.replace("Product/Service Detail", "Customer Detail"),
    ],
    ids=["by customer", "by a part of the name", "no customer", "no such column", "other report"],
)
def test_a_heading_that_may_be_a_customer_is_never_used(content: str) -> None:
    assert _items(content) == {""}


def test_a_memo_is_no_description_if_there_is_one() -> None:
    (found,) = read_invoices(
        "Invoice no,Customer,Invoice date,Memo,Item description,Qty,Rate,Amount\n"
        "1003,Quillax Example,2026-05-01,Thanks Quillax,Front pads,1,80,80\n"
    ).invoices
    assert found.rows[0].description == "Front pads"


def test_a_list_of_invoices_names_each_only_once() -> None:
    reading = read_invoices(
        "Invoice no,Customer,Invoice date,Product/Service,Description,Qty,Rate,Amount\n"
        "1003,Quillax Example,2026-05-01,Labor,Brakes,2,120,240\n"
        ",,,Pads,Front pads,1,80,80\n"
        "1004,Quillax Example,not a day,Pads,Front pads,1,80,80\n"
    )
    (found,) = reading.invoices
    assert (found.ref, found.total, len(found.rows)) == ("1003", Decimal(320), 2)
    assert [one.ref for one in reading.refused] == ["1004"]


@pytest.mark.parametrize(
    ("texts", "named"),
    [
        (["2014 chevy silverado 5.3L, water pump"], "2014 Chevrolet Silverado 5.3L"),
        (["2012 F-150 xlt", "2012 Ford F150 brakes"], "2012 Ford F-150 XLT"),
        (["2015 Mustang", "2011 Ranger"], ""),
        (["Fits 2010 to 2014 Mustang"], ""),
        (["Mustang clutch", "2015 clutch kit", "Paid 2026 Ford Credit"], ""),
    ],
)
def test_a_vehicle_is_read_where_the_text_says_one(texts: list[str], named: str) -> None:
    car = car_named(texts)
    assert (car.text() if car else "") == named
