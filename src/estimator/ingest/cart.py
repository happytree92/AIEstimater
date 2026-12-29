"""Read a supplier's cart page (ADR-0049). No I/O: HTML comes in, a cart or a refusal goes out.

The cart is closed: it is read whole or not at all. Anything this file doesn't know refuses it, and
no refusal repeats an amount, a link or a name. Names are kept letter by letter, so whoever shows
one has to escape it. `cart_text.py` reads the same cart from copied text;
`check` decides for both.
"""

import json
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from html.parser import HTMLParser
from typing import NoReturn, override

from estimator.engine.preview import Money, Quantity, Record

MOST_CHARACTERS = 2_000_000
MOST_ROWS = 100
MOST_DEPTH = 200  # elements inside each other
MOST_IN_A_NAME = 300
MOST_IN_THE_NOTES = 2_000

NOTHING = " Nothing was added."
COLUMNS = "I don't know the columns of this cart." + NOTHING
AROUND = (
    "Something around the cart could change its sum. Paste only the cart, without other words. "
    "If the cart has a discount or shipping, enter its parts by hand." + NOTHING
)
TOO_LONG = "That is too long for a cart." + NOTHING
NO_CART = "I couldn't read a cart in this." + NOTHING
TOO_MANY = "The cart has too many rows." + NOTHING
CUT_SHORT = "Part of the cart is missing. Copy all of it, down to the subtotal." + NOTHING
VEHICLES = "Send one cart for one vehicle." + NOTHING
NOT_DOLLARS = "I can read only prices in US dollars." + NOTHING
UNKNOWN_ROW = (
    "The cart has a row I don't know, like a discount or shipping. Enter these parts by hand."
    + NOTHING
)
DOES_NOT_ADD_UP = "The cart doesn't add up." + NOTHING


def unreadable(row: int) -> str:
    return f"I couldn't read row {row} of the cart." + NOTHING


def no_quantity(row: int) -> str:
    return f"I couldn't tell the quantity in row {row} of the cart." + NOTHING


def packs(row: int) -> str:
    return (
        f"Row {row} of the cart is sold in packs, and I can't tell what its price is for." + NOTHING
    )


class CartError(Exception):
    """The cart isn't read. The message is for the owner and holds nothing from the cart."""


class CartLine(Record):
    """One part. Copied text doesn't show where the brand ends: then `name` holds all of it."""

    row: int
    category: str
    brand: str
    number: str
    name: str
    notes: tuple[str, ...]  # one of them has to fit
    price: Money
    core: Money
    quantity: Quantity
    worked_out: bool  # the quantity is total / price, because the copy had none
    total: Money


class Cart(Record):
    vehicle: str
    lines: tuple[CartLine, ...]
    subtotal: Money


@dataclass
class RawRow:
    """The words of one row, before any check. None is a cell that wasn't there."""

    category: str = ""
    brand: str = ""
    number: str = ""
    name: str = ""
    notes: list[str] = field(default_factory=list)
    price: str | None = None
    core: str | None = None
    quantity: str | None = None
    total: str | None = None
    known: bool = True


@dataclass
class RawCart:
    vehicles: list[str] = field(default_factory=list)
    rows: list[RawRow] = field(default_factory=list)
    subtotal: str = ""


def refuse(message: str) -> NoReturn:
    raise CartError(message)


# --- words ---

VEHICLE = re.compile(r"(?:19|20)\d\d [^\s:].*", re.ASCII)
CATEGORY = re.compile(r"\S.* : \S.*")
_LINK = re.compile(r"://|\bwww\.|\.(?:com|net|org|ca)\b|\b[0-9a-f]{32}\b", re.IGNORECASE)
_MONEY_WORDS = re.compile(r"\d\s?(?:usd|cad|dollars?|bucks|cents?)\b|\b(?:usd|cad)\s?\d", re.I)
_CENTS = re.compile(r"(?<![\d.,])\d[\d,]{0,12}\.\d\d(?![\d.])", re.ASCII)
# What makes a number with two decimals a size.
_SIZE = re.compile(
    r"\s?(?:in\.|inch|mm\b|cm\b|ft\.|qts?\b|gal\b|[\"\u2033]|ratio\b)", re.IGNORECASE
)
_PACKS = re.compile(
    r"\b(?:order(?:ed)? (?:multiple|in)|sold (?:in|by|per|as)|priced? (?:is|per|each|for)|per each"
    r"|(?:per|each) (?:pair|pack|set|box)|in packs?|packs of|multiples? of"
    r"|minimum (?:order|quantity))\b",
    re.IGNORECASE,
)
_COUNT = re.compile(
    r"[^\w#]*\d[\d.,]*\s*(?:[^\w\"\u2033'\u00b0]*|(?:pcs|pieces?|units?|each|ea)\b\W*)"
    r"|\W*(?:x\s?\d+|\d+\s?x|(?:count|pieces|pcs|units|ordered)\W+\d+)\W*",
    re.IGNORECASE,
)
_ONE_TO_TWELVE = (
    r"(?:\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
    r"|(?:an? )?(?:pair|couple|dozen)|both)"
)
_QUANTITY_WORD = re.compile(
    r"\b(?:qty|quantity)\b(?!\W{0,5}(?:per|required|needed)\b)"
    rf"|\b(?:need|want|order|buy|get) (?:\w{{1,20}} ){{0,2}}?{_ONE_TO_TWELVE}\b"
    rf"|\b{_ONE_TO_TWELVE} of (?:these|them|those|this|each)\b|\A\W*{_ONE_TO_TWELVE}\W*\Z",
    re.IGNORECASE,
)
_DISCOUNT = re.compile(
    r"\bdiscounted\b|\bget \w{1,20} free\b|\bsaved?\W*\d"
    r"|\b(?:discount|coupon|rebate|promo|promotion|promotional|savings?|you saved?|gift card"
    r"|store credit|refund)s?\b|% off\b|\boff at\b|[-\u2212]\s?\d[\d.]*\s?%",
    re.IGNORECASE,
)
# Outside the rows, and in a row, where "Total Length 10 in." is a fine note.
_SUMS = re.compile(
    r"\b(?:shipping|handling|tax|total|fees?|surcharge|core charge|deposit|balance)\b",
    re.IGNORECASE,
)
_CUT = re.compile(r"\d\s?%|(?<!\S)[-\u2212]\d")
# Two entries of the site's own menu, bare: a copy of the whole page holds them.
_MENU_WORDS = re.compile(r"\b(?:Promotions|Rebates)\b")
_HOURS = re.compile(r"\s?(?:hours?|hrs?)\b", re.IGNORECASE)
_SUMS_IN_A_ROW = re.compile(
    r"\b(?:shipping|handling|tax|order total|fees?|surcharge|core charge|deposit)\b\W*\d",
    re.IGNORECASE,
)
_OTHER_MONEY = re.compile(
    r"\b(?:cad|cdn|aud|eur|gbp|mxn|nzd|hkd|sgd|jpy|cny|chf|inr|sek|nok|dkk|pln|brl|krw|zar)\b"
    r"|\b(?:euros?|pesos?|pounds sterling|yen|rupees?|francs?|kron(?:er|or|a)|zloty|lira)\b"
    r"|\b(?:canadian|australian|mexican|new zealand|hong kong|singapore)"
    r" (?:(?:dollars?|funds|currency|pric(?:es?|ing))\b|\$)"
    r"|\b(?:in|(?:prices?|amounts?) (?:is|are)) (?:canadian|australian|mexican)\b"
    r"|\b(?:prices?|amounts?)\b[^.]{0,30}?(?:\bin|:)\s(?!(?i:usd|all)\b)(?-i:[A-Z]{3})\b"
    r"|\bcurrency\s?(?::|is\b|in\b)\s?(?!(?:the )?u\.?s)"
    r"|\b(?:c|ca|a|au|mx|nz|hk)\$",
    re.IGNORECASE,
)
_ADVERT = re.compile(
    r"Do you also need (?:an?|some) (?P<one>[^?.:$]{1,200}?)(?: for \$\d+\.\d\d)? ?\?"
    r"|An? (?P<two>[^?.:$\d]{1,200}) will allow you to (?P<three>[^?.:$\d]{1,200})\."
)
_NO_ADVERT = re.compile(r"\b(?:price[sd]?|each|pairs?|packs?|sold|core|qty|quantity|used)\b", re.I)
# A vehicle's heading: the year and the make, in capitals.
_NEXT_VEHICLE = re.compile(r"(?:19|20)\d\d [A-Z]{2}[A-Z0-9-]* [A-Z0-9]", re.ASCII)


def squeeze(text: str) -> str:
    return " ".join(text.split())


def has_currency(text: str) -> bool:
    return any(unicodedata.category(one) == "Sc" for one in text)


def other_money(text: str) -> bool:
    """Whether the words name another currency than the US dollar."""
    return bool(_OTHER_MONEY.search(text))


def is_advert(text: str) -> bool:
    """The two adverts that the site is known to put into a row. Any other message can matter."""
    return bool(_ADVERT.fullmatch(text)) and not (_NO_ADVERT.search(text) or _DISCOUNT.search(text))


def is_vehicle(text: str) -> bool:
    return bool(_NEXT_VEHICLE.match(text))


def changes_the_sum(text: str) -> bool:
    """Whether words outside the cart's rows hold an amount, a discount or another sum."""
    # Nothing that long is a line of the page.
    return len(text) > MOST_IN_THE_NOTES or bool(
        has_currency(text)
        or _names_a_discount(text)
        or _CUT.search(text)
        or ((sums := _SUMS.search(text)) and re.search(r"\d", text[sums.end() :]))
        or any(not _HOURS.match(text, found.end()) for found in _CENTS.finditer(text))
        or "subtotal" in text.casefold()
    )


def _names_a_discount(text: str) -> bool:
    """Whether words outside the rows name a discount, other than the entries of the site's menu."""
    bare = not re.search(r"[\d$%]", text)
    return bool(_DISCOUNT.search(_MENU_WORDS.sub("", text) if bare else text))


def _is_quantity(text: str) -> bool:
    """Whether a line of a row is only a number, or names a quantity."""
    return bool(_QUANTITY_WORD.search(text) or (len(text) < 60 and _COUNT.fullmatch(text)))


def _readable(text: str) -> bool:
    """Whether every sign of the text can be seen. A name is kept as it is or refused."""
    # Cc, Cf, Co, Cs, Cn: control and format characters, and those with no meaning.
    return "\ufffd" not in text and all(unicodedata.category(one)[0] != "C" for one in text)


def _plain(text: str, amounts: frozenset[Decimal]) -> bool:
    """Whether the words hold no amount and no link."""
    if has_currency(text) or _MONEY_WORDS.search(text) or _LINK.search(text):
        return False
    return not any(
        Decimal(found[0].replace(",", "")) in amounts and not _SIZE.match(text, found.end())
        for found in _CENTS.finditer(text)
    )


# --- amounts ---

_AMOUNT = re.compile(r"\$(0|[1-9]\d{0,6}|[1-9]\d{0,2}(?:,\d{3}){1,2})\.(\d\d)", re.ASCII)
_QUANTITY = re.compile(r"[1-9]\d{0,2}", re.ASCII)


def _cents(text: str | None) -> int | None:
    found = _AMOUNT.fullmatch(text or "")
    return int(found[1].replace(",", "") + found[2]) if found else None


def _in_dollars(text: str | None) -> bool:
    """False if the amount has another sign than a plain $. Other mistakes are found later."""
    return not text or not re.search(r"[^\d\s$.,+-]", text[:50])


@dataclass(frozen=True)
class _Amounts:
    price: int
    core: int
    quantity: int | None
    total: int


def _amounts(at: int, row: RawRow) -> _Amounts:
    price, total = _cents(row.price), _cents(row.total)
    core = 0 if row.core is None else _cents(row.core)
    if not row.known or not price or not total or core is None:
        refuse(unreadable(at))
    if row.quantity is not None and not _QUANTITY.fullmatch(row.quantity):
        refuse(no_quantity(at))
    return _Amounts(price, core, None if row.quantity is None else int(row.quantity), total)


def _reading(
    rows: Sequence[_Amounts], subtotal: int, *, core_in_total: bool
) -> tuple[list[int], bool, set[int]]:
    """The quantities if the cart is read this way, whether it adds up, and the rows without one."""
    quantities: list[int] = []
    without: set[int] = set()
    fits, due = True, 0
    for at, row in enumerate(rows, 1):
        each = row.price + (row.core if core_in_total else 0)
        quantity, rest = divmod(row.total, each)
        # With a core charge the total can fit two quantities, one for each way to read it.
        both = row.core and not row.total % row.price and not row.total % (row.price + row.core)
        if row.quantity is not None:
            quantity = row.quantity
        elif rest or not 1 <= quantity <= 999 or both:
            without.add(at)
        quantities.append(quantity)
        fits = fits and row.total == each * quantity
        due += row.total + (0 if core_in_total else row.core * quantity)
    return quantities, fits and not without and due == subtotal, without


def _quantities(rows: Sequence[_Amounts], subtotal: int) -> list[int]:
    """The quantity of each row, if there is a way to read the cart in which all of it adds up.

    No page was seen that tells whether a row's total includes its core charge, so both ways are
    tried. With a core charge at most one of them fits, because the subtotal always includes it.
    """
    first, fits, without = _reading(rows, subtotal, core_in_total=True)
    if fits:
        return first
    second, fits, also = _reading(rows, subtotal, core_in_total=False)
    if fits:
        return second
    neither = without & also
    refuse(no_quantity(min(neither)) if neither else DOES_NOT_ADD_UP)


def _money(cents: int) -> Decimal:
    return Decimal(cents).scaleb(-2)


def check(raw: RawCart) -> Cart:
    """The cart, if every row is known and it adds up to the cent. Otherwise CartError."""
    if not raw.rows:
        refuse(NO_CART)
    if len(raw.rows) > MOST_ROWS:
        refuse(TOO_MANY)
    seen = [raw.subtotal, *(x for row in raw.rows for x in (row.price, row.core, row.total))]
    if not all(_in_dollars(text) for text in seen):
        refuse(NOT_DOLLARS)
    subtotal = _cents(raw.subtotal)
    if subtotal is None:
        refuse(CUT_SHORT)
    vehicles = {squeeze(text) for text in raw.vehicles}
    vehicle = vehicles.pop() if len(vehicles) == 1 else ""
    if len(vehicle) > MOST_IN_A_NAME or not VEHICLE.fullmatch(vehicle) or not _readable(vehicle):
        refuse(VEHICLES)

    rows = [_amounts(at, row) for at, row in enumerate(raw.rows, 1)]
    amounts = frozenset(
        _money(value) for row in rows for value in (row.price, row.core, row.total) if value
    ) | {_money(subtotal)}
    if not _plain(vehicle, amounts):
        refuse(VEHICLES)
    words = [_words(at, row, amounts) for at, row in enumerate(raw.rows, 1)]
    return Cart(
        vehicle=vehicle,
        lines=tuple(
            CartLine(
                row=at,
                category=said.category,
                brand=said.brand,
                number=said.number,
                name=said.name,
                notes=tuple(said.notes),
                price=_money(row.price),
                core=_money(row.core),
                quantity=Decimal(quantity),
                worked_out=row.quantity is None,
                total=_money(row.total),
            )
            for at, (said, row, quantity) in enumerate(
                zip(words, rows, _quantities(rows, subtotal), strict=True), 1
            )
        ),
        subtotal=_money(subtotal),
    )


def _words(at: int, row: RawRow, amounts: frozenset[Decimal]) -> RawRow:
    """The names and notes of a row. They go to the AI later, so nothing else may hide in them."""
    names = [row.category, row.brand, row.number, row.name]
    if max(map(len, names)) > MOST_IN_A_NAME or sum(map(len, row.notes)) > MOST_IN_THE_NOTES:
        refuse(unreadable(at))
    category, brand, number, name = map(squeeze, names)
    notes = [note for note in map(squeeze, row.notes) if note]
    if not CATEGORY.fullmatch(category) or not (name or (brand and number)):
        refuse(unreadable(at))
    everything = (category, brand, number, name, *notes)
    if not all(_readable(text) and _plain(text, amounts) for text in everything):
        refuse(unreadable(at))
    if any(other_money(text) for text in everything):
        refuse(NOT_DOLLARS)
    if any(map(is_vehicle, (name, *notes))):
        refuse(VEHICLES)
    if any(_DISCOUNT.search(text) or _SUMS_IN_A_ROW.search(text) for text in everything):
        refuse(UNKNOWN_ROW)
    if row.quantity is None and any(map(_is_quantity, (name, *notes))):
        refuse(no_quantity(at))
    if any(_PACKS.search(text) for text in everything):
        refuse(packs(at))
    return RawRow(category, brand, number, name, notes)


# --- the page ---

_FORM = "checkoutform_maincart"
_CURRENCY = "newpaycurrency_maincart"
_HEADINGS = frozenset({"Shopping Cart", "Part", "Price", "Core", "Quantity", "Total"})
# Elements without an end tag.
_EMPTY = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta"}) | {
    "param",
    "source",
    "track",
    "wbr",
}
_UNSEEN = frozenset({"script", "style", "template", "noscript", "select", "head"})
_AMOUNT_ID = re.compile(r"d(price|core|total)\[\d{1,4}\]\[v\]", re.ASCII)
_QUANTITY_ID = re.compile(r"raquantity\[\d{1,4}\]", re.ASCII)
_LINE_ID = re.compile(r"mdl_cartlinenumber\[\d{1,4}\]\[[\d-]{1,40}\]", re.ASCII)
_WORDS = {
    "listing-final-manufacturer": "brand",
    "listing-final-partnumber": "number",
    "span-link-underline-remover": "name",
}
# Seen on the page, but no part of the cart. Each may hold only these words: the letter of the place
# it ships from, a button, "or", the menu of related parts, and an advert.
_ASIDE = {
    "listing-shipwh-truck-label": re.compile(r"[A-Z]?"),
    "ra-btn-moreinfo": re.compile("(?:Info)?"),
    "listing-footnote-fitsor": re.compile("(?:Fits|or)?"),
    "show-if-js": re.compile("(?:Related Parts)?"),
    "listing-shoppingcartmessages": None,
}
_CART_PARTS = frozenset({"listing-inner", "cart-bottom-totals", "listing-final-partnumber"})


@dataclass
class _PageRow:
    """What the page says of one part. Each list holds the pieces of one text."""

    category: list[str] | None
    texts: dict[str, list[str]] = field(default_factory=dict)
    notes: list[list[str]] = field(default_factory=list)
    other: list[str] = field(default_factory=list)  # words that this reader doesn't know
    quantities: list[str] = field(default_factory=list)
    line: list[str] = field(default_factory=list)
    asides: list[tuple[str, list[str]]] = field(default_factory=list)
    twice: bool = False

    def new(self, name: str) -> list[str]:
        self.twice |= name in self.texts
        return self.texts.setdefault(name, [])


@dataclass
class _Open:
    """An open element: where the words in it go, and the row it is in."""

    tag: str
    seen: bool
    into: list[str] | None = None
    row: _PageRow | None = None
    place: str = ""  # "", "form" or "totals"


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.open = [_Open("", True)]
        self.count: Counter[str] = Counter()
        self.forms = 0
        self.closed = False
        self.vehicles: list[list[str]] = []
        self.category: list[str] | None = None
        self.rows: list[_PageRow] = []
        self.totals: list[list[str]] = []  # the words of each subtotal row
        self.other: list[str] = []  # words in the cart that this reader doesn't know
        self.currency: list[str] = []
        self.asides: list[tuple[str, list[str]]] = []
        self.around: list[str] = []  # what the page shows outside the cart's form
        self.below: list[str] = []  # and in the form after the subtotal
        self.stray = False  # a piece of a cart that isn't in the form
        self.open[0].into = self.around

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        got = {name: value or "" for name, value in reversed(attrs)}  # the first one counts
        now = self.open[-1]
        if tag == "input":
            self._input(got, now)
        if tag in _EMPTY:
            return
        if len(self.open) > MOST_DEPTH:
            refuse(NO_CART)
        classes = frozenset(got.get("class", "").split())
        seen = now.seen and not (
            tag in _UNSEEN
            or "ra-hide" in classes
            or "hidden" in got
            or re.search(r"display\s?:\s?none", got.get("style", "")[:500])
        )
        new = _Open(tag, seen, now.into, now.row, now.place)
        self.open.append(new)
        self.count[tag] += 1
        if got.get("id") == _FORM:
            self.forms += 1
            new.place, new.into = "form", self.other
        elif new.place:
            self._place(new, tag, got.get("id", ""), classes)
        elif classes & _CART_PARTS:
            self.stray |= new.seen

    def _place(self, new: _Open, tag: str, name: str, classes: frozenset[str]) -> None:
        if tag == "table" and "cart-bottom-totals" in classes:
            new.place, new.into = "totals", self.other
        elif new.place == "totals":
            if tag == "tr":
                new.into = [] if "subtotal" in classes else self.other
                if "subtotal" in classes:
                    self.totals.append(new.into)
        elif tag == "tbody" and "listing-inner" in classes:
            new.row = None
            if new.seen:
                new.row = _PageRow(self.category)
                new.into = new.row.other
                self.rows.append(new.row)
                self.category = None
                if len(self.rows) > MOST_ROWS:
                    refuse(TOO_MANY)
        elif new.row is not None:
            self._cell(new, new.row, tag, name, classes)
        elif tag == "tr" and "car" in classes and new.seen:
            new.into = []
            self.vehicles.append(new.into)
        elif tag == "span" and "pt" in classes and new.seen:
            if self.category is not None:
                self.other.append("?")  # a category without a part
            new.into = self.category = []
        else:
            self._aside(new, self.asides, classes)

    @staticmethod
    def _aside(new: _Open, asides: list[tuple[str, list[str]]], classes: frozenset[str]) -> bool:
        for one in _ASIDE.keys() & classes:
            new.into = []
            asides.append((one, new.into))
            return True
        return False

    def _cell(
        self, new: _Open, row: _PageRow, tag: str, name: str, classes: frozenset[str]
    ) -> None:
        amount = _AMOUNT_ID.fullmatch(name)
        if amount:
            # Also in a hidden column: a core charge that isn't zero has to count.
            new.seen, new.into = True, row.new(amount[1])
        elif tag == "tr" and "listing-rebate-row" in classes:
            new.into = self.other
        elif self._aside(new, row.asides, classes):
            pass
        elif "listing-footnote-text" in classes and new.seen:
            new.into = []
            row.notes.append(new.into)
        else:
            for one in _WORDS.keys() & classes if new.seen else ():
                new.into = row.new(_WORDS[one])

    def _input(self, got: dict[str, str], now: _Open) -> None:
        name, value = got.get("id", ""), got.get("value", "")
        if now.place and name == _CURRENCY:
            self.currency.append(value)
        elif now.row is not None and _QUANTITY_ID.fullmatch(name):
            now.row.quantities.append(value.strip())
        elif now.row is not None and _LINE_ID.fullmatch(name):
            now.row.line.append(value)

    @override
    def handle_endtag(self, tag: str) -> None:
        if not self.count[tag]:
            return
        while True:
            last = self.open.pop()
            self.count[last.tag] -= 1
            if last.place and not self.open[-1].place:
                self.closed = True
            if last.place == "totals" and self.open[-1].place == "form":
                # The cart ends here. Below it stand the address and the ways to pay.
                for one in self.open:
                    one.into = self.below if one.place else one.into
            if last.tag == tag:
                return

    @override
    def handle_data(self, data: str) -> None:
        now = self.open[-1]
        if now.seen and now.into is not None:
            now.into.append(data)


def _one(pieces: list[str] | None) -> str:
    return squeeze("".join(pieces or []))


def _known(asides: list[tuple[str, list[str]]]) -> bool:
    """Whether the small places on the page hold only what this reader knows."""
    for name, pieces in asides:
        text, form = _one(pieces), _ASIDE[name]
        if not (form.fullmatch(text) if form else not text or is_advert(text)):
            return False
    return True


def _page_row(at: int, row: _PageRow) -> RawRow:
    if len(row.quantities) != 1 or len(row.line) != 1:
        refuse(unreadable(at))
    try:
        line = json.loads(row.line[0]) if len(row.line[0]) < 1000 else None
    except ValueError, RecursionError:
        line = None
    if not isinstance(line, dict) or line.get("is-alternate") is not False:
        refuse(unreadable(at))
    quantity, multiple = row.quantities[0], line.get("order-multiple")
    if (
        line.get("cart-quantity") != quantity
        or not isinstance(multiple, str)
        or not _QUANTITY.fullmatch(multiple)
        or not _QUANTITY.fullmatch(quantity)
        or int(quantity) % int(multiple)
    ):
        refuse(no_quantity(at))
    texts = {name: _one(pieces) for name, pieces in row.texts.items()}
    return RawRow(
        category=_one(row.category),
        brand=texts.get("brand", ""),
        number=texts.get("number", ""),
        name=texts.get("name", ""),
        notes=[_one(note) for note in row.notes],
        price=texts.get("price"),
        core=texts.get("core", ""),
        quantity=quantity,
        total=texts.get("total"),
        # On the page brand and number have places of their own, so both must be there.
        known=not (row.twice or _one(row.other))
        and _known(row.asides)
        and bool(texts.get("brand") and texts.get("number")),
    )


def read_page(text: str) -> Cart:
    """The cart on the supplier's page, or CartError."""
    if len(text) > MOST_CHARACTERS:
        refuse(TOO_LONG)
    page = _Page()
    broken = False
    try:
        page.feed(text)
        page.close()
    except ValueError, AssertionError:  # a number or a mark that Python's parser can't take
        broken = True
    if broken:
        refuse(NO_CART)
    if not page.forms:
        refuse(NO_CART)
    if not page.closed or (page.rows and not page.totals):
        refuse(CUT_SHORT)
    if not page.rows:
        refuse(NO_CART)
    other = [squeeze(piece) for piece in page.other]
    subtotal = [_one(pieces) for pieces in page.totals]
    below = [squeeze(piece) for piece in page.below]
    for pieces in (page.around, page.below, page.other):
        # Together as well: the words of one sentence can stand in several elements.
        if any(
            other_money(squeeze(piece)) for piece in (*pieces, "".join(pieces), " ".join(pieces))
        ):
            refuse(NOT_DOLLARS)
    if (
        page.forms > 1
        or page.category is not None
        or len(subtotal) > 1
        or not subtotal[0].startswith("Subtotal")
        or any(piece and piece not in _HEADINGS for piece in other)
        or not _known(page.asides)
        or page.stray
        or any(changes_the_sum(piece) or piece in _HEADINGS for piece in below)
        or any(map(_names_a_discount, page.around))
    ):
        refuse(UNKNOWN_ROW)
    if page.currency != ["USD"]:
        refuse(NOT_DOLLARS)
    return check(
        RawCart(
            vehicles=[_one(pieces) for pieces in page.vehicles],
            rows=[_page_row(at, row) for at, row in enumerate(page.rows, 1)],
            subtotal=subtotal[0].removeprefix("Subtotal").removeprefix(":").strip(),
        )
    )
