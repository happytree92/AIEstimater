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
from estimator.workspace.extract import extract
from estimator.workspace.history import Reviewed, increases, part_number, title, unmatched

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
    assert (data["subtotal"], data["total"]) == (totals["Subtotal"], totals["Total"])
    # The lines add up and can be saved without retyping, zero placeholders included.
    review = Reviewed.model_validate({k: v for k, v in data.items() if k != "kind"})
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


def test_unclear_columns_are_left_for_review() -> None:
    """Never guess where an item name ends when it runs into the description."""
    page = Page()
    page.put((X["#"], "Invoice no.: 1"))
    page.heading()
    merged = "A very long item name that runs straight into the text"
    page.put(
        (X["#"], "1."),
        (X["item"], merged),
        (X["qty"], "1"),
        (X["rate"], "$5.00"),
        (X["amount"], "$5.00"),
    )
    line = page.read()["lines"][0]
    assert (line["item"], line["description"]) == ("", merged)


def test_history_compares_part_numbers_before_wording() -> None:
    def line(item: str, description: str, quantity: str = "1") -> dict[str, str]:
        return {"item": item, "description": description, "quantity": quantity}

    assert part_number(line("QVX-30110", "Clutch kit")) == "qvx-30110"
    assert part_number(line("5% Card fee", "Card processing fee")) == ""
    assert title(line("Flywheel resurface", "Outside machine shop")) == (
        "Flywheel resurface: Outside machine shop"
    )
    assert title(line("Belt", "Belt")) == "Belt"
    assert title({"description": "Saved before item names existed"}).startswith("Saved")
    review = {
        "estimate": {
            "lines": [line("QVX-1", "Clutch kit"), line("Flywheel resurface", "If needed", "0")]
        },
        "invoice": {
            "lines": [
                line("qvx-1", "Clutch kit with bearing"),
                line("Flywheel resurface", "If needed"),
                line("Flywheel resurface", "Outside machine shop"),
            ]
        },
    }
    assert unmatched(review) == ["Flywheel resurface: Outside machine shop"]
    assert increases(review) == [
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
