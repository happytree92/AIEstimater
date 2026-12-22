"""Read a whole inventory snapshot without retaining the source file."""

import csv
import re
from io import StringIO
from typing import Any

from pydantic import Field, ValidationError

from estimator.engine.preview import Money, Record
from estimator.workspace.documents import Short

# "Sold by the quart" and similar notes. The CSV has no unit column.
UNITS = {
    "ft": r"foot|feet|ft",
    "qt": r"quarts?|qt",
    "gal": r"gallons?|gal",
    "bottle": r"bottles?",
    "pair": r"pairs?",
    "set": r"sets?",
}
UNIT = re.compile(
    r"\b(?:by|per|(?:sold|priced) (?:by|in|as|per))\s+(?:(?:the|a|an)\s+)?(?:"
    + "|".join(f"(?P<{unit}>{words})" for unit, words in UNITS.items())
    + r")\b",
    re.I,
)
HEADERS = {"QuickBooks Item ID", "Item Name", "Sales Price", "Taxable"}


class Product(Record):
    external_id: Short = Field(min_length=1)
    name: Short = Field(min_length=1)
    sku: Short
    description: str = Field(max_length=500)
    unit: Short
    price: Money | None
    cost: Money | None
    taxable: bool


def normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def unit(*notes: str) -> str:
    """The first stated unit. Otherwise "ea", which still needs checking for sets and pairs."""
    for note in notes:
        if match := UNIT.search(note):
            return str(match.lastgroup)
    return "ea"


def read_catalogue(content: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(StringIO(content.lstrip("\ufeff"), newline=""), strict=True)
    fields = reader.fieldnames or []
    if not HEADERS.issubset(fields) or len(set(fields)) != len(fields) or "\x00" in content:
        raise ValueError("Expected Item Name, QuickBooks Item ID, Sales Price and Taxable columns.")
    products: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(reader, 2):
        if None in row or any(v is None for v in row.values()):
            raise ValueError(f"Column count mismatch at record {index}.")
        clean = {key: v.strip() for key, v in row.items()}
        if not any(clean.values()):
            continue
        if not clean["Item Name"] and re.fullmatch(
            r"TOTAL \(\d+ items?\)", clean.get("Category", ""), re.I
        ):
            continue
        tax = clean["Taxable"].lower()
        if tax not in ("yes", "no", "true", "false"):
            raise ValueError(f"Check the taxable flag at record {index}.")
        description = clean.get("Description", "")
        try:
            product = Product.model_validate(
                {
                    "external_id": clean["QuickBooks Item ID"],
                    "name": clean["Item Name"],
                    "sku": clean.get("SKU", ""),
                    "description": description,
                    "unit": unit(description, clean.get("SKU", "")),
                    "price": clean["Sales Price"] or None,
                    "cost": clean.get("Purchase Cost") or None,
                    "taxable": tax in ("yes", "true"),
                }
            )
        except ValidationError:
            raise ValueError(f"Check ID, item name, length and prices at record {index}.") from None
        if product.external_id in products:
            raise ValueError(f"Duplicate item ID at record {index}.")
        if len(products) >= 10000:
            raise ValueError("Import at most 10,000 records at once.")
        products[product.external_id] = {
            "external_id": product.external_id,
            "lookup": " ".join(normalize(v) for v in (product.name, product.sku, description)),
            "details": product.model_dump(mode="json"),
        }
    if not products:
        raise ValueError("No inventory items found.")
    return list(products.values())
