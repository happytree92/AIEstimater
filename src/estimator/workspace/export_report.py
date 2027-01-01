"""Read the ordinary QuickBooks Online exports as if they had the app's own headings.

Two kinds: a report with one row for each line of a sale, such as Sales by Product/Service Detail,
and a list of invoices with their lines. Pure: text in, rows out. The customer's column is never
picked up, and the name of a group only if it is surely a product (`_products`). Messages name only
places, because a cell may hold a name.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from contextlib import suppress
from datetime import datetime
from decimal import Decimal, InvalidOperation

from estimator.workspace.vehicle import Car

type Row = tuple[int, list[str]]

# What QuickBooks calls each column, without spaces, signs and capitals.
_CALLED = {
    "invoice_number": "num no number invoiceno invoicenumber invoicenum transactionnumber",
    "invoice_date": "date invoicedate transactiondate txndate",
    "transaction_type": "transactiontype type txntype",
    "product_service": "productservice productservicefullname productservicename productfullname"
    " item itemproductservice itemname",
    "description": "memodescription description descriptionmemo linedescription itemdescription"
    " productservicedescription memo",
    "quantity": "qty quantity itemquantity",
    "rate": "salesprice rate unitprice price itemrate",
    "amount": "amount itemamount lineamount",
}
_NAMES = {called: name for name, all_of in _CALLED.items() for called in all_of.split()}
_MUST = ("invoice_number", "invoice_date", "amount")
_LOOK = 15  # A report has the company, its name and the dates above the headings.
_DAYS = ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%b %d, %Y", "%B %d, %Y")
HEADINGS = [
    "invoice_number",
    "invoice_date",
    "transaction_type",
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


def headings_at(rows: Sequence[Row]) -> tuple[int, dict[str, int]] | None:
    """Which of the first rows holds QuickBooks' headings, and where each column is."""
    for at, (_, row) in enumerate(rows[:_LOOK]):
        if "invoice_number" in row:
            return None  # the app's own headings
        found: dict[str, int] = {}
        called = [re.sub("[^a-z]", "", cell.casefold()) for cell in row]
        # A memo is often a note to the customer. It counts only if nothing else says the work.
        for place in sorted(range(len(row)), key=lambda at: called[at] == "memo"):
            name = _NAMES.get(called[place])
            if name:
                found.setdefault(name, place)
        if all(name in found for name in _MUST) and found.keys() & {
            "product_service",
            "description",
        }:
            return at, found
    return None


def own_layout(rows: Sequence[Row], at: int, columns: dict[str, int]) -> Iterator[Row]:
    """The same invoices under the app's own headings. The sums are before tax.

    Rows of groups and totals have no date. An amount that isn't a number stays as it is, so that
    the reader refuses that invoice and not the file.
    """
    yield rows[at][0], list(HEADINGS)
    products = {} if "product_service" in columns else _products(rows, at, columns)
    lines = _lines(rows[at + 1 :], columns)
    for place, cells in lines:
        if place in products:
            cells["product_service"] = products[place]
    sums: defaultdict[str, Decimal] = defaultdict(Decimal)
    for _, cells in lines:
        for name in ("quantity", "rate", "amount"):
            cells[name] = _plain(cells.get(name, ""))
        cells["invoice_date"] = _day(cells["invoice_date"])
        cells.update(_counted(cells["quantity"], cells["rate"], cells["amount"]))
        with suppress(InvalidOperation):
            sums[cells["invoice_number"].casefold()] += Decimal(cells["amount"] or 0)
    count: Counter[str] = Counter()
    for place, cells in lines:
        key = cells["invoice_number"].casefold()
        count[key] += 1
        total = str(sums[key])
        values = {name: cells.get(name, "") for name in HEADINGS} | {
            "line_number": str(count[key]),
            "invoice_subtotal": total,
            "invoice_tax": "0",
            "invoice_total": total,
        }
        yield place, list(values.values())


def _products(rows: Sequence[Row], at: int, columns: dict[str, int]) -> dict[int, str]:
    """The product of each row, where a report names it only above its group.

    In another report, or in this one grouped by customer, such a name is the customer's. So the
    title has to say products, and the customer has to stand in every row and never in such a name.
    The column of the customer is only compared here.
    """
    title = " ".join(cell for _, row in rows[:at] for cell in row)
    called = [re.sub("[^a-z]", "", cell.casefold()) for cell in rows[at][1]]
    who = [i for i, name in enumerate(called) if name.startswith("customer") or name == "name"]
    if "productservice" not in re.sub("[^a-z]", "", title.casefold()) or not who or called[0]:
        return {}
    found: dict[int, str] = {}
    customers: set[str] = set()
    group = ""
    for place, row in rows[at + 1 :]:
        if _cell(row, columns["invoice_date"]):
            names = [_cell(row, column).casefold() for column in who]
            if not all(names):
                return {}
            customers.update(part.strip() for name in names for part in (name, *name.split(":")))
            found[place] = group
        elif first := _cell(row, 0):
            group = "" if first.casefold().startswith("total") or any(row[1:]) else first
    return {} if any(name.casefold() in customers for name in found.values() if name) else found


def _lines(rows: Sequence[Row], columns: dict[str, int]) -> list[tuple[int, dict[str, str]]]:
    """The rows of sales. A list of invoices may name the invoice only on its first row."""
    found: list[tuple[int, dict[str, str]]] = []
    for place, row in rows:
        cells = {name: _cell(row, column) for name, column in columns.items()}
        said = [cells.get("product_service", ""), cells.get("description", "")]
        if not cells["invoice_date"]:
            is_total = any(text.casefold().startswith("total") for text in (row[0], *said))
            if not found or is_total or cells["invoice_number"] or not any(said):
                continue
            if not cells["amount"] and sum(map(bool, row)) < 2:  # the name of a group
                continue
            first = found[-1][1]
            cells |= {name: first[name] for name in ("invoice_number", "invoice_date")}
        found.append((place, cells))
    return found


def _cell(row: list[str], column: int) -> str:
    return row[column].strip() if column < len(row) else ""


def _plain(text: str) -> str:
    """1234.56 for $1,234.56, and -12 for (12.00)."""
    found = re.fullmatch(r"(\()?(-)?\$? ?(-)?(\d[\d,]*(?:\.\d+)?|\.\d+)(?(1)\))", text)
    if not found:
        return text
    number = found[4].replace(",", "")
    less = bool(found[1]) != bool(found[2] or found[3])
    return f"{'-' if less else ''}{'0' if number.startswith('.') else ''}{number}"


def _day(text: str) -> str:
    for way in _DAYS:
        with suppress(ValueError):
            return datetime.strptime(text, way).date().isoformat()  # noqa: DTZ007 -- a day has no zone
    return text


def _counted(quantity: str, rate: str, amount: str) -> dict[str, str]:
    """A line may have only an amount. Then it is one at that price, as QuickBooks prints it."""
    if not amount or (quantity and rate):
        return {}
    with suppress(InvalidOperation, ZeroDivisionError):
        if quantity:
            each = (Decimal(amount) / Decimal(quantity)).quantize(Decimal("1.0000000000"))
            return {"rate": f"{each.normalize():f}"}
        if rate:
            many = Decimal(amount) / Decimal(rate)
            if many == many.quantize(Decimal("1.0000")):
                return {"quantity": f"{many.normalize():f}"}
        return {"quantity": "1", "rate": amount}
    return {}


# --- The vehicle, where an ordinary text says it --------------------------------------------------

_MAKES = {
    name.replace("_", " "): name.replace("_", " ")
    for name in [
        "acura",
        "audi",
        "bmw",
        "buick",
        "cadillac",
        "chevrolet",
        "chrysler",
        "dodge",
        "ford",
        "gmc",
        "honda",
        "hyundai",
        "infiniti",
        "jeep",
        "kia",
        "land_rover",
        "lexus",
        "lincoln",
        "mazda",
        "mercedes-benz",
        "mercury",
        "mitsubishi",
        "nissan",
        "oldsmobile",
        "plymouth",
        "pontiac",
        "porsche",
        "ram",
        "saturn",
        "scion",
        "subaru",
        "suzuki",
        "tesla",
        "toyota",
        "volkswagen",
        "volvo",
    ]
} | {"chevy": "chevrolet", "vw": "volkswagen", "mercedes": "mercedes-benz"}
# Models that only one make has, and that people write without it.
_MODELS = {
    "ford": "mustang ranger explorer expedition escape bronco f-150 f150 f-250 f250 f-350 f350",
    "chevrolet": "camaro corvette silverado tahoe suburban colorado malibu impala chevelle",
    "gmc": "sierra yukon canyon",
    "dodge": "challenger charger durango dakota",
    "jeep": "wrangler",
    "toyota": "tacoma tundra camry corolla 4runner prius highlander rav4",
    "honda": "civic accord cr-v odyssey",
    "subaru": "outback forester impreza wrx crosstrek",
    "nissan": "altima frontier titan sentra",
}
_MAKE_OF = {model: make for make, models in _MODELS.items() for model in models.split()}
_WRITTEN = {"bmw": "BMW", "gmc": "GMC", "f150": "F-150", "f250": "F-250", "f350": "F-350"}
_MAKE = "|".join(sorted(map(re.escape, _MAKES), key=len, reverse=True))
# Not the years that a part fits: 2011-2014 Mustang.
_CAR = re.compile(
    rf"(?<![\w./-])(?<!\d to )(?<!\d - )((?:19|20)\d\d) (?:({_MAKE}) ([a-z0-9][\w-]*)"
    rf"|({'|'.join(map(re.escape, _MAKE_OF))}))(?![\w-])"
    r"(?: (gt|ss|rs|srt|z71|lt|ls|ltz|xlt|lariat|sti|type r))?(?![\w-])"
    r"(?:,? (\d\.\d ?l)\b)?",
    re.I,
)
_NOT_A_MODEL = {
    "and",
    "for",
    "with",
    "engine",
    "clutch",
    "brake",
    "brakes",
    "oil",
    "parts",
    "truck",
    "credit",
    "motor",
    "motors",
}


def car_named(texts: Sequence[str]) -> Car | None:
    """The one vehicle that these texts name by its year and model. None if there are two."""
    found: dict[tuple[str, str, str], Car] = {}
    for text in texts:
        for year, make, model, alone, trim, size in _CAR.findall(" ".join(text.split())):
            name = (model or alone).casefold()
            if name in _NOT_A_MODEL:
                continue
            maker = _MAKES[make.casefold()] if make else _MAKE_OF[name]
            engine = " ".join(
                part for part in (trim.upper(), size.replace(" ", "").upper()) if part
            )
            car = Car(
                year=int(year),
                make=_WRITTEN.get(maker, maker.title()),
                model=_WRITTEN.get(name, name.title()),
                engine=engine,
            )
            key = year, maker, name.replace("-", "")
            before = found.get(key)
            if before is None or len(car.engine) > len(before.engine):
                found[key] = car
    return next(iter(found.values())) if len(found) == 1 else None
