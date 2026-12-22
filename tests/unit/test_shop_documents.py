"""Read invented shop documents laid out like accounting software prints them."""

import csv
import json
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any

import pytest
from reportlab.pdfgen.canvas import Canvas

from estimator.workspace.catalogue import read_catalogue, unit
from estimator.workspace.extract import extract, parse
from estimator.workspace.history import (
    HistoricalLine,
    Reviewed,
    increases,
    part_number,
    title,
    unmatched,
)

DATA = json.loads((Path(__file__).parents[1] / "fixtures" / "shop_jobs.json").read_text())
JOBS: dict[str, dict[str, Any]] = {job["name"]: job for job in DATA["jobs"]}
DOCUMENTS = [(name, kind) for name in JOBS for kind in ("quote", "invoice")]
X = {"#": 40, "item": 60, "description": 170, "qty": 390, "rate": 430, "amount": 500}


class Page:
    def __init__(self) -> None:
        self.buffer = BytesIO()
        self.pdf = Canvas(self.buffer)
        self.new()

    def new(self) -> None:
        self.pdf.setFont("Helvetica", 8)
        self.y = 780

    def put(self, *cells: tuple[int, str], step: int = 16) -> None:
        for x, value in cells:
            self.pdf.drawString(x, self.y, value)
        self.y -= step

    def heading(self) -> None:
        names = ("#", "Product or service", "Description", "Qty", "Rate", "Amount")
        self.put(*zip(X.values(), names, strict=True))

    def row(self, cells: list[str], width: int = 32) -> None:
        text, wrapped = cells[2], []
        while len(text) > width:
            cut = text.rfind(" ", 0, width)
            wrapped.append(text[:cut])
            text = text[cut + 1 :]
        first, *rest = [*wrapped, text]
        self.put(*zip(X.values(), [*cells[:2], first, *cells[3:]], strict=True), step=11)
        for more in rest:
            self.put((X["description"], more), step=11)
        self.y -= 6

    def read(self) -> dict[str, Any]:
        self.pdf.save()
        return extract(self.buffer.getvalue())


def document(name: str, kind: str) -> Page:
    page = Page()
    page.put((X["#"], f"{'Estimate' if kind == 'quote' else 'Invoice'} no.: 9{name[1]}"))
    page.heading()
    for cells in JOBS[name][kind]["rows"]:
        page.row(cells)
    for label, amount in JOBS[name][kind]["totals"]:
        page.put((X["qty"], label), (X["amount"], amount))
    page.y -= 30
    page.put((X["item"], "Note to customer"))
    page.put((X["item"], "Customer supplied the flywheel. Shop does not warranty it."))
    return page


@pytest.mark.parametrize(("name", "kind"), DOCUMENTS)
def test_reads_every_column_of_a_shop_document(name: str, kind: str) -> None:
    data = document(name, kind).read()
    expected = [
        {
            "item": item,
            "description": description or item,
            "quantity": quantity,
            "amount": amount.strip("$").replace(",", ""),
        }
        for number, item, description, quantity, _, amount in JOBS[name][kind]["rows"]
        if number  # section subtotals have none
    ]
    assert data["lines"] == expected
    totals = {key: value.strip("$").replace(",", "") for key, value in JOBS[name][kind]["totals"]}
    assert data["check"] == []
    assert (data["subtotal"], data["total"]) == (totals["Subtotal"], totals["Total"])
    # The lines add up and can be saved without retyping, zero placeholders included.
    review = Reviewed.model_validate({k: v for k, v in data.items() if k not in ("kind", "check")})
    assert sum(line.amount for line in review.lines) == Decimal(totals["Subtotal"])


def test_row_split_by_a_page_break() -> None:
    page = Page()
    page.put((X["#"], "Invoice no.: 1"))
    page.heading()
    page.row(["1.", "QVX-1", "Clutch kit", "1", "$5.00", "$5.00"])
    page.put((X["#"], "2."))
    page.put((X["item"], "Page 1 of 2"))
    page.pdf.showPage()
    page.new()
    page.heading()
    page.row(
        ["", "Shop labour", "Fit clutch and road test the finished car", "1.5", "$4.00", "$6.00"]
    )
    page.put((X["qty"], "Subtotal"), (X["amount"], "$11.00"))
    lines = page.read()["lines"]
    assert [(line["item"], line["description"]) for line in lines] == [
        ("QVX-1", "Clutch kit"),
        ("Shop labour", "Fit clutch and road test the finished car"),
    ]


def test_wrapped_item_names_and_hyphens() -> None:
    page = Page()
    page.put((X["#"], "Invoice no.: 1"))
    page.heading()
    page.put(
        *zip(X.values(), ["1.", "QVX-", "Front and rear", "1", "$5.00", "$5.00"], strict=True),
        step=11,
    )
    page.put((X["item"], "30110"), (X["description"], "brake pads, 0W-"), step=11)
    page.put((X["description"], "40 oil"))
    assert page.read()["lines"][0]["item"] == "QVX-30110"
    page = Page()
    page.put((X["#"], "Invoice no.: 1"))
    page.heading()
    page.put(*zip(X.values(), ["1.", "Belt", "Long", "1", "$5.00", "$5.00"], strict=True), step=60)
    page.put((X["description"], "Unrelated text far below the table"))
    assert page.read()["lines"][0]["description"] == "Long"


def table(
    *lines: str, heading: str = "#   Product or service   Description                Qty"
) -> Any:
    """Lay text out by character column, as the PDF reader returns it."""
    text = "Invoice no.: 1\n" + heading + "     Rate    Amount\n" + "\n".join(lines)
    return parse(text)


def cells(item: str, text: str, quantity: str = "", rate: str = "", amount: str = "") -> str:
    return f"{item:<21}{text:<27}{quantity:<8}{rate:<8}{amount}"


def fields(data: Any) -> list[tuple[str, ...]]:
    return [tuple(line.values()) for line in data["lines"]]


def test_unclear_columns_are_left_for_review() -> None:
    """Never guess where an item name ends when it runs into the description."""
    merged = "A very long item name that runs on"
    row = "1.  " + f"{merged:<48}" + "1       $5.00   $5.00"
    assert fields(table(row)) == [("", merged, "1", "5.00")]
    # A wrapped line cannot turn an uncertain item into a part number, in either order.
    after = table(row, "    " + cells("30110", "with bolts"))
    assert fields(after) == [("", merged + " 30110 with bolts", "1", "5.00")]
    before = table("1.  " + cells("QVX-", "Clutch", "1", "$5.00", "$5.00"), "    " + merged)
    assert fields(before)[0][0] == ""


@pytest.mark.parametrize(
    ("description", "rate"),
    [
        ("Hose end size 62", "$24.50"),  # size 6 and quantity 2, run together
        ("Hose end size 6", "$24.50"),  # the quantity is missing
        ("Hose end size 1", "$49.00"),  # missing too, though 1 x 49.00 looks right
    ],
)
def test_doubtful_quantities_are_left_blank(description: str, rate: str) -> None:
    """Digits from a description must never be saved as a quantity."""
    data = table("1.  " + cells("FTG-0690", description, "", rate, "$49.00"))
    assert fields(data) == [("FTG-0690", description, "", "49.00")]
    with pytest.raises(ValueError, match="quantity"):
        HistoricalLine.model_validate(data["lines"][0])


def test_no_charge_quantities_need_their_own_cell() -> None:
    """Any quantity multiplies to zero, so only its position can confirm it."""
    free = ("$0.00", "$0.00")
    assert fields(table("1.  " + cells("Bolt", "Kept by customer", "4", *free)))[0][2] == "4"
    joined = f"{'Hose':<21}{'Braided hose fittings size 62':<35}$0.00   $0.00"
    assert fields(table("1.  " + joined))[0][1:3] == ("Braided hose fittings size 62", "")
    bare = parse("Invoice no.: 1\n1. Hose end size 6 $0.00 $0.00")
    assert fields(bare) == [("", "Hose end size 6", "", "0.00")]


@pytest.mark.parametrize("number", ["No.", "No", "Line", "Date"])
def test_rows_survive_other_number_headings(number: str) -> None:
    heading = f"{number:<6}Product or service   Description                Qty"
    data = table("1.    " + cells("QVX-1", "Kit", "1", "$5.00", "$5.00"), heading=heading)
    item, *rest = fields(data)[0]
    if number == "Date":  # not a number heading, so the item stays uncertain
        assert (item, rest) == ("", ["QVX-1 Kit", "1", "5.00"])
        assert data["check"]
    else:
        assert (item, rest) == ("QVX-1", ["Kit", "1", "5.00"])
        assert data["check"] == []


def test_numbers_printed_in_the_item_column() -> None:
    """No layout may come back empty without an explanation."""
    heading = "Item   Description                             Qty"
    data = table(
        "1.     Clutch kit                              1       $5.00   $5.00", heading=heading
    )
    assert fields(data) == [("", "Clutch kit", "1", "5.00")]
    assert table("Nothing numbered here")["check"] == [
        "Page 1: no rows could be read from the table."
    ]


def test_everything_left_out_is_named() -> None:
    data = table(
        "1.  " + cells("Flywheel", "Machine work", "1", "$5.00", "$5.00"),
        "    and clutch",
        "    alignment",
        "2.  " + cells("Belt", "", "1", "$5.00", "$5.00"),
        "    " + cells("", "less deposit", "", "", "$2.00"),
    )
    assert data["check"] == [
        "Row 1: not included, “and clutch”",
        "Row 1: not included, “alignment”",
        "Row 2: not included, “less deposit $2.00”",
    ]
    data = parse("Invoice no.: 1\n4. Alignment  Price to follow")
    assert data["lines"] == []
    assert data["check"] == ["Page 1: not included, “4. Alignment Price to follow”"]


def test_incomplete_rows_are_kept_for_review() -> None:
    data = table(
        "1.  " + cells("Belt", "", "1", "$5.00", "$5.00"),
        "2.  " + cells("Resurface", "Only if needed", "", "$72.00", "$0.00"),
        "3.  " + cells("Alignment", "Price to follow"),
        "4.",
        "5.  " + cells("Tune", "", "2", "$3.00", "$6.00"),
        "6.",
        " " * 52 + "Subtotal   $11.00",
    )
    assert fields(data) == [
        ("Belt", "Belt", "1", "5.00"),
        ("Resurface", "Only if needed", "", "0.00"),
        ("Alignment", "Price to follow", "", ""),
        ("", "", "", ""),
        ("Tune", "Tune", "2", "6.00"),
        ("", "", "", ""),
    ]


def test_wrapped_text_keeps_amounts_and_numbers() -> None:
    data = table(
        "1.  " + cells("Shop labour", "Fit clutch,", "3", "$45.00", "$135.00"),
        "    " + cells("", "3 h at $45.00 per hour"),
        "    " + cells("", "28."),
        "    " + cells("", "Road test"),
    )
    assert fields(data)[0][1] == "Fit clutch, 3 h at $45.00 per hour 28. Road test"
    assert data["check"] == []


def test_text_near_the_table_is_reported_not_added() -> None:
    data = table(
        "1.  " + cells("FLT-118", "Oil filter", "1", "$14.00", "$14.00"),
        "    Labour",
        "2.  " + cells("Shop labour", "", "1", "$45.00", "$45.00"),
    )
    assert [line[0] for line in fields(data)] == ["FLT-118", "Shop labour"]
    assert data["check"] == ["Row 1: not included, “Labour”"]


def test_unfamiliar_columns_never_become_part_numbers() -> None:
    heading = "#   Date      Product or service   Description                Qty"
    data = table("1.  01/02/33  " + cells("QVX-1", "Kit", "1", "$5.00", "$5.00"), heading=heading)
    assert fields(data) == [("", "01/02/33 QVX-1 Kit", "1", "5.00")]
    assert data["check"] == ["Page 1: unfamiliar columns. Enter the part numbers."]
    data = parse("Invoice no.: 1\n1. QVX-1 Kit 1 $5.00 $5.00")
    assert data["check"][0].startswith("Page 1: no column headings.")


def test_history_compares_part_numbers_before_wording() -> None:
    def line(item: str, description: str, quantity: str = "1") -> dict[str, str]:
        return {"item": item, "description": description, "quantity": quantity}

    def pair(quoted: list[dict[str, str]], billed: list[dict[str, str]]) -> dict[str, Any]:
        return {"estimate": {"lines": quoted}, "invoice": {"lines": billed}}

    assert part_number(line("QVX-30110", "Clutch kit")) == "qvx-30110"
    assert part_number(line("5% Card fee", "Card processing fee")) == ""
    assert title(line("Belt", "Belt")) == "Belt"
    assert title({"description": "Saved before item names existed"}).startswith("Saved")

    kit = line("QVX-1", "Clutch kit")
    # The same part under different wording is not new work, but more of it is an increase.
    more = pair([kit], [line("qvx-1", "Clutch kit with bearing", "3")])
    assert unmatched(more) == []
    assert increases(more) == [{"description": "clutch kit", "quoted": "1", "billed": "3"}]
    # A different part under the same wording is a change, never an increase.
    changed = pair([kit], [line("QVX-2", "Clutch kit", "3")])
    assert unmatched(changed) == ["Clutch kit (QVX-2)"]
    assert increases(changed) == []
    # An exact part number wins over an earlier line that only shares the wording.
    mixed = [line("", "Clutch kit"), line("QVX-2", "Clutch kit")]
    for same in (mixed, mixed[::-1]):
        assert increases(pair(same, same)) == []
    # Without a part number on one side, the wording decides.
    unnumbered = pair([line("", "Clutch kit")], [line("QVX-2", "Clutch kit", "2")])
    assert unmatched(unnumbered) == []
    assert len(increases(unnumbered)) == 1

    placeholder = line("Flywheel resurface", "If needed", "0")
    services = pair(
        [placeholder],
        [placeholder | {"quantity": "1"}, line("Flywheel resurface", "Outside machine shop")],
    )
    assert unmatched(services) == ["Flywheel resurface: Outside machine shop"]
    assert increases(services) == [
        {"description": "flywheel resurface: if needed", "quoted": "0", "billed": "1"}
    ]


def parts_csv() -> str:
    """The columns the import reads, ending with the total row such exports carry."""
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "QuickBooks Item ID",
            "Item Name",
            "SKU",
            "Description",
            "Sales Price",
            "Taxable",
            "Purchase Cost",
            "Category",
        ]
    )
    for part in DATA["parts"]:
        keys = ("id", "name", "sku", "description", "price", "taxable", "cost")
        writer.writerow([*(part[key] for key in keys), "Uncategorized"])
    writer.writerow([*[""] * 7, f"TOTAL ({len(DATA['parts'])} items)"])
    return output.getvalue()


def test_parts_list_import() -> None:
    items = {row["details"]["name"]: row["details"] for row in read_catalogue(parts_csv())}
    assert len(items) == 15  # the TOTAL row is not an item
    assert items["QVX-30110"]["price"] == "680.00"
    assert {name: item["unit"] for name, item in items.items() if item["unit"] != "ea"} == {
        "RBX-204": "bottle",
        "OIL-5W30-Q": "qt",
        "OIL-0W40-Q": "qt",
        "GRO-75W": "qt",
        "HSE-06": "ft",
        "WIR-16-BLK": "ft",
        "WIR-16-RED": "ft",
    }


@pytest.mark.parametrize(
    ("note", "expected"),
    [
        ("Sold as a pair", "pair"),
        ("Pads, sold in sets", "set"),
        ("Coolant, per gallon", "gal"),
        ("Sold individually", "ea"),
        ("Fits 2 quart housings", "ea"),
        ("Oil pan set screw", "ea"),
        ("Hose by the foot", "ft"),
    ],
)
def test_units_come_only_from_a_selling_note(note: str, expected: str) -> None:
    assert unit(note) == expected
