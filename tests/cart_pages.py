"""Invented supplier carts for tests, as the page holds them. Every name and number is made up.

The markup follows the supplier's page in general terms: the same elements in the same order. What
the chat window makes of a copied cart is in `tests/fixtures/pasted_carts.json`.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from html import escape

LINK = "https://www.example.com/en/catalog/demo,2015"
VEHICLE = "2015 DEMOCAR ROADSTER 5.0L V8"


@dataclass(frozen=True)
class Item:
    """One part in an invented cart, with the amounts as the page writes them."""

    category: str = "Brake & Wheel Hub : Brake Pad"
    brand: str = "SAMPLEBRAND"
    number: str = "SB1234"
    name: str = "Ceramic"
    price: str = "42.50"
    quantity: str = "2"
    core: str = "0.00"
    total: str | None = None  # worked out if not given
    notes: tuple[str, ...] = ("Front; With Sport Package",)
    advert: str = ""
    related: tuple[str, ...] = ()
    rebate: str = ""
    multiple: str = "1"  # how many go into one order
    alternate: bool = False

    def amount(self, *, with_core: bool = True) -> Decimal:
        """What the row comes to. A price that is broken on purpose counts as nothing."""
        core = Decimal(self.core) if with_core else Decimal(0)
        try:
            return (Decimal(self.price) + core) * Decimal(self.quantity)
        except InvalidOperation:
            return Decimal(0)


@dataclass(frozen=True)
class Page:
    items: tuple[Item, ...] = (Item(),)
    vehicles: tuple[str, ...] = (VEHICLE,)
    subtotal: str | None = None
    currency: str = "USD"
    symbol: str = "$"
    totals: tuple[tuple[str, str], ...] = ()  # more rows below the subtotal
    core_in_total: bool = True  # whether the total of a row includes its core charge

    def with_item(self, at: int, item: Item) -> Page:
        return replace(self, items=(*self.items[:at], item, *self.items[at + 1 :]))

    def total_of(self, item: Item) -> str:
        return item.total or money(item.amount(with_core=self.core_in_total))

    def sum(self) -> str:
        return self.subtotal or money(sum((item.amount() for item in self.items), Decimal(0)))


def money(value: Decimal) -> str:
    return f"{value:,.2f}"


def _amount(kind: str, at: int, symbol: str, value: str) -> str:
    return (
        f'<span id="d{kind}[{at}][td]"><span class="ra-formatted-amount listing-{kind} ">'
        f'<span id="d{kind}[{at}][v]">{symbol}{value}</span></span></span>'
    )


def _notes(notes: Sequence[str]) -> str:
    if len(notes) < 2:
        return f'<span class="listing-footnote-text">{escape("".join(notes))}</span>'
    words = ("Fits", *["or"] * (len(notes) - 1))
    return "<br>".join(
        f'<span class="listing-footnote-fitsor">{word}</span> '
        f'<span class="listing-footnote-text">{escape(note)}</span>'
        for word, note in zip(words, notes, strict=True)
    )


def _item(at: int, item: Item, page: Page, *, core_shown: bool) -> str:
    hidden = "" if core_shown else "ra-hide "
    related = "".join(f"<option>{escape(name)}</option>" for name in item.related)
    listed = "".join(f"<li><div>{escape(name)}</div></li>" for name in item.related)
    menu = (
        '<span class="show-if-js"><select name="cart_rel_parts">'
        f'<option>Related Parts</option>{related}</select><div class="ra-hide"><ul>{listed}</ul>'
        "</div></span>"
        if item.related
        else ""
    )
    name = f'<span class="span-link-underline-remover">{escape(item.name)}</span>'
    advert = (
        '<div class="listing-shoppingcartmessages"><b><span class="shop-cart-message">'
        f'{escape(item.advert)} <a href="{LINK}">Other Part</a> ?</span></b><br></div>'
        if item.advert
        else ""
    )
    line = {
        "line-number": str(at + 1),
        "cart-quantity": item.quantity,
        "order-multiple": item.multiple,
        "is-alternate": item.alternate,
        "alternate-id": None,
    }
    return f"""
<tr class="pt"><td><span class="pt"><a href="{LINK}">{escape(item.category)}</a></span>{menu}</td>
<td></td><td></td></tr>
<tbody class="listing-inner altrow-a-{at % 2}" id="listingcontainer[{at}]"><tr>
<td class="listing-border-top-line listing-inner-content">
<div class="listing-text-row-moreinfo-truck"><span style="float: right;"><span class="truck">
<span class="listing-shipwh-truck-label">A</span></span></span><span
class="listing-final-manufacturer ">{escape(item.brand)}</span> <span
class="listing-final-partnumber  as-link-if-js" id="vew_partnumber[{at}]"
>{escape(item.number)}</span>  {name if item.name else ""}
<a class="ra-btn ra-btn-moreinfo" href="{LINK}">Info</a></div>
<div class="listing-text-row"><span>{_notes(item.notes)}</span></div>
{advert}<input type="hidden" id="listing_data[{at}]" value="{{&quot;partkey&quot;:&quot;7&quot;}}">
<input type="hidden" id="mdl_cartlinenumber[{at}][0-0-0-1]" value="{escape(json.dumps(line))}">
</td>
<td class="listing-border-top-line"><img class="listing-inline-image" alt=""></td>
<td id="listingtd[{at}][price]" class="listing-border-top-line">
{_amount("price", at, page.symbol, item.price)}
</td>
<td id="listingtd[{at}][core]" class="{hidden}listing-border-top-line">
{_amount("core", at, page.symbol, item.core)}
</td>
<td id="listingtd[{at}][quantity]" class="listing-border-top-line">
<label style="display:none;">Quantity</label>
<input type="text" class="input-quantity" id="raquantity[{at}]" value="{item.quantity}">
</td>
<td id="listingtd[{at}][total]" class="listing-border-top-line">
{_amount("total", at, page.symbol, page.total_of(item))}
</td>
<td class="listing-border-top-line"><input type="image" alt="Remove" title="Remove"></td></tr>
<tr class="listing-rebate-row{"" if item.rebate else " ra-hide"}">
<td class="listing-rebate-desc">{escape(item.rebate)}</td><td></td></tr></tbody>"""


def html(page: Page) -> str:
    """The page as the supplier's site sends it, with some of what stands around the cart."""
    core_shown = any(Decimal(item.core) for item in page.items)
    rows = []
    share = max(1, -(-len(page.items) // max(1, len(page.vehicles))))
    for at, item in enumerate(page.items):
        if at % share == 0 and at // share < len(page.vehicles):
            vehicle = escape(page.vehicles[at // share])
            rows.append(f'<tr class="car"><td><img alt=""><a href="{LINK}">{vehicle}</a></td></tr>')
        rows.append(_item(at, item, page, core_shown=core_shown))
    more = "".join(
        f'<tr class="totals"><td>{escape(name)}</td><td>{escape(value)}</td></tr>'
        for name, value in page.totals
    )
    core = "" if core_shown else " ra-hide"
    return f"""<!DOCTYPE html><html><head><title>Demo Parts</title>
<script>var cart = "<tr class='car'>";</script><style>.ra-hide {{display: none}}</style></head>
<body><nav><a href="#">Help</a> <a href="#">Order Status</a></nav>
<div>Your last order: $99.99</div>
<form id="checkoutform_maincart" method="post"><input type="hidden" name="token" value="abc">
<div><table><tr><td class="tacenter bold"><div class="dk-checkout-header">Shopping Cart</div>
<span>Part</span></td><td>&nbsp;</td><td class="bold">Price</td>
<td class="bold{core}"><a>Core</a></td><td class="bold">Quantity</td><td class="bold">Total</td>
<td><input type="submit" value="Update Cart"></td></tr>{"".join(rows)}</table></div>
<div><table class="cart-bottom-totals"><tr class="totals subtotal"><td>Subtotal</td>
<td>{page.symbol}{page.sum()}</td></tr>{more}
<tr class="totals ra-hide" id="pay_later_note"><td>Pay in 4 payments of $9.99</td></tr></table>
</div><div class="dk-checkout-header">Payment Information</div>
<input type="hidden" id="newpaycurrency_maincart" name="newpaycurrency" value="{page.currency}">
<table><tr><td><label>Street Address</label><input type="text" name="address1" value=""></td>
</tr></table></form><div>Copyright</div></body></html>"""


PASTED = {
    "three": Page(
        (
            Item(),
            Item(
                "Belt Drive : Serpentine Belt",
                "MOCK / PARTS HOUSE",
                "K0601",
                "",
                "18.25",
                "1",
                notes=("Without A/C; 60 in.",),
                advert="Do you also need a",
                related=("Demo Tensioner", "Demo Pulley"),
            ),
            Item(
                "Cooling System : Water Pump",
                "DEMOCO",
                "77-104",
                "With Gasket",
                "1061.20",
                "12",
                notes=("Front", "To Build Date 03/2015; Tag 2: B12 x 1.5; 1/2 in."),
            ),
        )
    ),
    "one": Page((Item(notes=()),)),
    "core": Page((Item(core="15.00"), Item(price="9.99", number="SB7", name="", quantity="1"))),
}


def _lines(at: int, item: Item, *, table: bool) -> list[str]:
    """What stands above the amounts of a part, as the browser copies it."""
    names = " ".join(filter(None, (f"A{item.brand}", item.number, item.name, "Info")))
    if len(item.notes) > 1:
        first, *others = item.notes
        notes = [f"Fits {first}", *(f"or {note}" for note in others)]
    else:
        notes = list(item.notes)
    if item.advert:
        advert = f"{item.advert} Other Part ?"
        notes.append(f"**{advert}**" if table else advert)
    return [names, *notes]


def copied(page: Page, *, table: bool) -> str:
    """The cart as the chat window sends it after a paste: formatted (a table), or plain.

    `tests/unit/test_cart_text.py` compares this with what the real editor made of `PASTED`.
    """
    core = any(Decimal(item.core) for item in page.items)
    head = ["Price", *(["Core"] if core else []), "Quantity", "Total"]
    width = len(head) + 3
    rows: list[str] = []

    def row(*cells: str) -> None:
        rows.append("| " + " | ".join([*cells, *[""] * (width - len(cells))]) + " |")

    if table:
        row("Shopping Cart<br>Part", "", *head)
        rows.append("| " + " | ".join(["---"] * width) + " |")
        row(page.vehicles[0])
    else:
        rows += ["Shopping Cart", " ".join(["Part", *head]), page.vehicles[0]]
    for at, item in enumerate(page.items):
        money_cells = [page.symbol + item.price, *([page.symbol + item.core] if core else [])]
        total = page.symbol + page.total_of(item)
        above = _lines(at, item, table=table)
        if table:
            related = "Related Parts" + "".join(item.related) if item.related else ""
            row(item.category + related)
            row("<br>".join(above), "", *money_cells, "", total)
        else:
            rows += [item.category, *(["Related Parts"] if item.related else []), *above]
            rows += [" ".join(money_cells), item.quantity, f"{total} RemoveRemove"]
    sums = [("Subtotal", page.symbol + page.sum()), *page.totals]
    if table:
        rows += ["", f"| {sums[0][0]} | {sums[0][1]} |", "| --- | --- |"]
        rows += [f"| {name} | {value} |" for name, value in sums[1:]]
    else:
        rows += [f"{name} {value}" for name, value in sums]
    return "\n".join(rows)


BRANDS = ("SAMPLEBRAND", "DEMOCO", "TESTLINE PRO", "MOCK / PARTS HOUSE", "INVENTED")
PARTS = (
    ("Brake & Wheel Hub : Brake Pad", "Ceramic"),
    ("Belt Drive : Serpentine Belt", ""),
    ("Cooling System : Water Pump", "With Gasket"),
    ("Engine : Oil Filter", "Extra Guard"),
    ("Electrical-Bulb : Headlight Bulb", ""),
)


@dataclass
class _Numbers:
    """The same invented numbers at each run."""

    state: int = field(default=7)

    def next(self, most: int) -> int:
        self.state = (self.state * 1103515245 + 12345) % 2**31
        return (self.state >> 8) % most


def cart(rows: int, *, cores: bool = False) -> Page:
    """An invented cart with this many rows, no two of them alike."""
    numbers = _Numbers(rows)
    items = []
    for at in range(rows):
        category, name = PARTS[at % len(PARTS)]
        cents = 199 + numbers.next(40000)
        items.append(
            Item(
                category=category,
                brand=BRANDS[numbers.next(len(BRANDS))],
                number=f"X{at}Z{1000 + numbers.next(9000)}",
                name=name,
                price=money(Decimal(cents) / 100),
                quantity=str(1 + numbers.next(8)),
                core=money(Decimal(numbers.next(3) * 1050) / 100) if cores else "0.00",
                notes=(("Front", "Rear; To Build Date 03/2015"), ("Front; 12 mm",), ())[at % 3],
                advert="Do you also need a" if at % 4 == 1 else "",
                related=("Brake Caliper", "Brake Hose") if at % 2 else (),
            )
        )
    return Page(tuple(items))


# The ten carts of the acceptance test, from 1 to 40 rows.
TEN = tuple(cart(rows) for rows in (1, 2, 3, 5, 8, 12, 17, 24, 33, 40))
