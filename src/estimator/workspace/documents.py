"""Persist incomplete drafts, but only export fully priced documents."""

import re
import unicodedata
from base64 import b64decode
from collections.abc import Collection
from decimal import Decimal
from struct import unpack
from typing import Annotated, Any, Literal

from pydantic import (
    BeforeValidator,
    Field,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    StrictBool,
    ValidationInfo,
    field_validator,
    model_serializer,
    model_validator,
)

from estimator.engine.preview import (
    OTHER,
    CardFee,
    Draft,
    Kind,
    Line,
    Money,
    Percent,
    Preview,
    PricedLine,
    Quantity,
    Record,
    preview,
)
from estimator.workspace.vehicle import Car, Entered, only_adds, same_fields

Short = Annotated[str, Field(max_length=160)]
Notes = Annotated[str, Field(max_length=1200)]


def section_name(text: str) -> str:
    """A section's name on one line, without control characters. "Other" is no section."""
    plain = "".join(" " if unicodedata.category(sign)[0] == "C" else sign for sign in text)
    name = " ".join(plain.split())
    return "" if name.casefold() == OTHER.casefold() else name


def _spelled_once(lines: tuple[Entry, ...]) -> tuple[Entry, ...]:
    """ "Short block" and "short block" are one section, written as the first line has it."""
    first: dict[str, str] = {}
    for line in lines:
        first.setdefault(line.section.casefold(), line.section)
    return tuple(
        line
        if line.section == (name := first[line.section.casefold()])
        else line.model_copy(update={"section": name})
        for line in lines
    )


Tax = Annotated[Percent, Field(le=100)]


def saved[T: Record](kind: type[T], values: object) -> T:
    """Read a record from the database, without fields that only a newer version knows."""
    return kind.model_validate(values, extra="ignore")


def _site(text: str) -> str:
    """ "https://www.Example.com/page" is the site example.com."""
    return re.sub(r"^(?:https?://)?(?:www\.)?|[/?#].*$", "", text.strip().casefold())


type Site = Annotated[
    str,
    BeforeValidator(lambda value: _site(value) if isinstance(value, str) else value),
    Field(max_length=100, pattern=r"^[a-z0-9-]+(\.[a-z0-9-]+)+$"),
]


class Preferences(Record):
    business: Short = ""
    contact: Notes = ""
    # No default: a wrong rate would look right on a quote. Left out while unset, so that
    # earlier versions can still read the settings.
    tax_percent: Tax | None = Field(default=None, exclude_if=lambda value: value is None)
    hourly_rate: Money | None = None
    guidance: Notes = ""
    knowledge: Notes = ""
    # Suggested when a cost is entered on a part that is not in the inventory.
    markup_percent: Percent | None = None
    card_fee: CardFee | None = None
    # Left out while on, like the tax rate. An earlier version always taxes labor.
    tax_labor: StrictBool = Field(default=True, exclude_if=lambda value: value)
    # How the PDF looks. The logo is a small PNG as base64, which the browser made.
    logo: Annotated[str, Field(max_length=400_000)] = Field(default="", exclude_if=lambda v: not v)
    terms: Annotated[str, Field(max_length=3000)] = Field(default="", exclude_if=lambda v: not v)
    valid_days: Annotated[int, Field(ge=1, le=365)] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    show_codes: StrictBool = Field(default=True, exclude_if=lambda value: value)
    # Web sites whose findings count as checked, such as that of a parts maker (ADR-0054).
    trusted_sites: Annotated[tuple[Site, ...], Field(max_length=20)] = Field(
        default=(), exclude_if=lambda value: not value
    )
    provider: Literal["auto", "anthropic", "openai", "local"] = "auto"
    monthly_calls: int = Field(default=100, ge=0, le=10000)

    @field_validator("logo")
    @classmethod
    def _is_small_png(cls, logo: str) -> str:
        """Only the header is read here. The PDF library reads the rest when it is saved."""
        if not logo:
            return ""
        try:
            data = b64decode(logo, validate=True)
        except ValueError:
            raise ValueError("The logo is not a picture.") from None
        if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR" or len(data) < 24:
            raise ValueError("The logo has to be a PNG picture.")
        if not all(0 < side <= 1200 for side in unpack(">II", data[16:24])):
            raise ValueError("The logo is too large.")
        return logo


LAST_CHARGED = "Last charged on"  # the start of the source of an accepted past price
YOU_WROTE = "You wrote "  # the same for a price or hours in the owner's words


NOTHING_COUNTS = "Every line is only “if needed”. Include one in the total first."


class FitmentDecision(Record):
    vehicle: Short
    kind: Kind
    code: Short
    description: str = Field(max_length=500)
    reference: Short
    expected_code: Short
    concern: Notes
    reason: str = Field(min_length=1, max_length=500)


class Suggested(Record):
    """Likely values that the owner has not accepted (ADR-0042). The real fields stay empty."""

    quantity: Quantity | None = None
    unit_price: Money | None = None
    source: Short = ""  # the past job they come from
    jobs: int = Field(default=0, ge=0)  # how many similar jobs agree
    differs: Short = ""  # the vehicle of that job, such as "2014 Ford F-150"
    # The same as fields. They are compared when the quote is drawn, because its own vehicle may
    # be corrected later. Two if the value is between two jobs. An earlier version ignores them.
    cars: tuple[Car, ...] = Field(default=(), exclude_if=lambda value: not value)


class Said(Record):
    """Which number of the owner's in the chat a value was read from."""

    message: int = Field(ge=0)
    number: int = Field(ge=0)  # its place in that message
    each: StrictBool = False  # the price of one, so another quantity keeps it


class Kept(Record):
    """What a line said before it had to wait. The real fields stay empty meanwhile."""

    quantity: Quantity | None = None  # of labor
    unit_price: Money | None = None
    unit_cost: Money | None = None
    markup_percent: Percent | None = None
    usual_markup: StrictBool = Field(default=False, exclude_if=lambda value: not value)
    source: Short = ""
    said: Said | None = None
    cost_said: Said | None = None
    suggested: Suggested | None = None


class Held(Record):
    """A price or time of the owner's that the app couldn't use. The line waits for a clear one."""

    words: Short = ""
    message: int = Field(ge=0)
    numbers: tuple[int, ...] = ()  # their places in that message
    # Only a price or "cost plus markup" settles it. Otherwise their cost does too.
    price: StrictBool = False
    kept: Kept | None = None


def bare_code(number: str) -> str:
    """A part number without its dashes and the like, to compare with: QVX-30110 is QVX30110."""
    return re.sub(r"[\W_]", "", number.casefold())


class OwnMarkup(Record):
    """A markup that the owner gave for one line in the chat (ADR-0050).

    It outlives a change of the quote's markup, a new cost, and a wait for another price.
    """

    percent: Percent
    words: Short = ""  # the owner's


class IfNeeded(Record):
    """The mark of work that may turn out to be needed (ADR-0050). It has a price and no total.

    In the app the line keeps its price in the usual fields. In the database they are empty, and
    the values are in here, so that 0.13.0 finds no price instead of adding it to the total.
    """

    words: Short = ""  # the owner's, if the chat set the mark


# What a saved "if needed" line has inside its mark. Of the quantity only hours, which 0.13.0 would
# multiply by the labor rate.
_SET_ASIDE = (*Kept.model_fields, "held")
FOR_PAGE = {"page": True}  # the context to dump a document with for the browser


def is_owners(source: str) -> bool:
    """Whether a price with this source is the owner's own. One typed in the workspace has none."""
    return not source or source.startswith(YOU_WROTE)


def needs_price(held: Held) -> bool:
    """Whether the owner named or had a selling price, so that their cost alone settles nothing."""
    kept = held.kept
    return held.price or bool(kept and kept.unit_price is not None and is_owners(kept.source))


def with_markup[T: (Entry, Kept)](line: T, percent: Decimal | None, *, again: bool = False) -> T:
    """The line with this markup on its cost, if it has none yet.

    `again` also replaces one that came from the settings or the chat, and never one that the owner
    typed for this line. A draft of 0.13.0 or earlier doesn't say which it is. There a line with a
    source has it from the chat, and any other line keeps its markup.
    """
    if line.unit_cost is None or line.unit_price is not None:
        return line
    own: OwnMarkup | None = getattr(line, "markup_said", None)  # `Kept` has none
    if own:
        return line.model_copy(update={"markup_percent": own.percent, "usual_markup": False})
    if line.markup_percent is not None and not (again and (line.usual_markup or line.source)):
        return line
    if line.markup_percent == percent:
        return line
    return line.model_copy(update={"markup_percent": percent, "usual_markup": percent is not None})


class Listed(Record):
    """What a saved job list gave a line (ADR-0048), to tell what the owner changed since."""

    number: int = 0  # the row of the list
    name: Short  # of the list
    car: Car  # the vehicle it was made for
    code: Short = ""  # the part number that came with it. It goes if the vehicle is another
    quantity: Quantity | None = None
    # The name that came with it, to see whether somebody changed it. Gone with the number.
    description: str = Field(default="", max_length=500, exclude_if=lambda value: not value)
    # The number has gone, or never came along. What stands there since then is somebody else's.
    cleared: StrictBool = Field(default=False, exclude_if=lambda value: not value)


class Entry(Record):
    line_id: str = Field(min_length=1, max_length=64)
    kind: Kind
    description: str = Field(default="", max_length=500)
    code: Short = ""
    unit: str = Field(default="", max_length=24)
    quantity: Quantity | None = None
    unit_price: Money | None = None
    unit_cost: Money | None = None
    markup_percent: Percent | None = None
    # The markup is that of the quote or the shop, so a correction of it reaches this line. Not set
    # if the owner typed one for the line. Left out when not set, and an earlier version ignores it.
    usual_markup: StrictBool = Field(default=False, exclude_if=lambda value: not value)
    taxable: StrictBool
    hours_confirmed: StrictBool = False
    catalogue_id: Short = ""
    reference: Short = ""
    expected_code: Short = ""
    concern: Notes = ""
    # Where a price set in the chat came from. Left out when unused, like `card_fee`.
    source: Short = Field(default="", exclude_if=lambda value: not value)
    # What the price or the hours were read from, and the cost. An earlier version ignores both.
    said: Said | None = Field(default=None, exclude_if=lambda value: value is None)
    cost_said: Said | None = Field(default=None, exclude_if=lambda value: value is None)
    # The markup is for this line alone, in the owner's words. An earlier version ignores this and
    # reads `markup_percent`, which has the same number as soon as the line has a cost.
    markup_said: OwnMarkup | None = Field(default=None, exclude_if=lambda value: value is None)
    # While it is there the line has no price, or no hours. An earlier version asks for them too.
    held: Held | None = Field(default=None, exclude_if=lambda value: value is None)
    decision: FitmentDecision | None = None
    # Left out when there is none. An earlier version ignores it and asks for the value.
    suggested: Suggested | None = Field(default=None, exclude_if=lambda value: value is None)
    # The past price is for a whole set, such as "Spark plugs" or "Engine oil" billed as one.
    one_set: StrictBool = Field(default=False, exclude_if=lambda value: not value)
    # Shown with its price and counted nowhere. An earlier version ignores it and finds no price.
    if_needed: IfNeeded | None = Field(default=None, exclude_if=lambda value: value is None)
    # Lines with one name have a subtotal together. Left out when empty. 0.13.0 ignores it.
    section: Short = Field(default="", exclude_if=lambda value: not value)

    @field_validator("section", mode="before")
    @classmethod
    def _one_line_name(cls, value: Any) -> Any:
        return section_name(value) if isinstance(value, str) else value

    @model_validator(mode="before")
    @classmethod
    def _take_back(cls, values: Any) -> Any:
        """What a saved line has inside its mark goes back to the usual fields."""
        mark = values.get("if_needed") if isinstance(values, dict) else None
        if not isinstance(mark, dict):
            return values
        inside = {
            key: mark[key] for key in _SET_ASIDE if key in mark and values.get(key) in (None, "")
        }
        left = {key: value for key, value in mark.items() if key not in _SET_ASIDE}
        return values | inside | {"if_needed": left}

    @model_serializer(mode="wrap")
    def _set_aside(
        self, dump: SerializerFunctionWrapHandler, info: SerializationInfo
    ) -> dict[str, Any]:
        """The other way round, for everything that is saved."""
        values: dict[str, Any] = dump(self)
        mark = values.get("if_needed")
        if info.mode != "json" or mark is None or info.context == FOR_PAGE:
            return values
        moved = {key for key in _SET_ASIDE if key != "quantity" or self.kind == "labour"}
        inside = {key: values.pop(key) for key in moved & values.keys()}
        empty = dict.fromkeys(("quantity", "unit_price", "unit_cost", "markup_percent"))
        inside = {key: value for key, value in inside.items() if value is not None}
        return empty | values | {"if_needed": mark | inside}

    @property
    def counts(self) -> bool:
        """Whether the line is in the total. What the customer brings costs nothing either way."""
        return self.if_needed is None or self.kind == "customer_supplied"

    # The part number that only a web page named (ADR-0047). It is on the line, or no longer counts.
    web_number: Short = Field(default="", exclude_if=lambda value: not value)

    listed: Listed | None = Field(default=None, exclude_if=lambda value: value is None)

    @property
    def number_is_from_the_web(self) -> bool:
        written = bare_code(f"{self.code} {self.description}")
        return bool(self.web_number) and self.web_number in written

    @property
    def effective_quantity(self) -> Decimal | None:
        """The quantity that counts now: the real one, or else the suggested one."""
        if self.quantity is not None or self.suggested is None:
            return self.quantity
        return self.suggested.quantity

    def tidied(self) -> Entry:
        """Without a suggested value that can't count: the real one is there, or no price fits."""
        if self.if_needed and self.kind == "customer_supplied":  # it costs nothing either way
            return self.model_copy(update={"if_needed": None}).tidied()
        if self.one_set and self.effective_quantity not in (None, 1):
            return self._without_set_price().tidied()
        is_marked_up = self.unit_cost is not None and self.unit_price is None
        if is_marked_up and self.markup_said and self.markup_said.percent != self.markup_percent:
            # Another one was typed on the page.
            return self.model_copy(update={"markup_said": None}).tidied()
        if self.usual_markup and self.markup_percent is None:  # taken off on the page
            return self.model_copy(update={"usual_markup": False}).tidied()
        if self.held and (
            self.kind == "customer_supplied"
            or self.unit_price is not None
            or self.unit_cost is not None
            or (self.kind == "labour" and self.quantity is not None)
        ):
            return self.model_copy(update={"held": None}).tidied()  # settled in the workspace
        if self.suggested is None:
            return self
        fixed = self.kind in ("labour", "customer_supplied")
        priced = fixed or self.unit_price is not None or self.unit_cost is not None
        quantity = self.suggested.quantity if self.quantity is None else None
        price = None if priced else self.suggested.unit_price
        left = self.suggested.model_copy(update={"quantity": quantity, "unit_price": price})
        empty = quantity is None and price is None
        return self.model_copy(update={"suggested": None if empty else left})

    def without_kept(self) -> Entry:
        """While it waits: what it said before was for something else, and can't come back."""
        if self.held is None or self.held.kept is None:
            return self
        held = self.held.model_copy(update={"kept": None, "price": needs_price(self.held)})
        return self.model_copy(update={"held": held})

    def _without_set_price(self) -> Entry:
        """The price of a set is not the price of each piece, also after the owner said yes."""
        values: dict[str, Any] = {"one_set": False}
        if self.suggested:
            values["suggested"] = self.suggested.model_copy(update={"unit_price": None})
        if self.source.startswith(LAST_CHARGED):  # and not a price of the owner's own
            values |= {"unit_price": None, "source": ""}
        return self.model_copy(update=values)

    def accept(self) -> Entry:
        """The same line with its suggested values as real ones, and where they came from."""
        line = self.tidied()
        if line.suggested is None:
            return line
        found, source = line.suggested, ""
        values: dict[str, Any] = {"suggested": None}
        if found.quantity is not None:
            values["quantity"] = found.quantity
            if line.kind == "labour":
                values["hours_confirmed"], source = True, "Hours from"
        if found.unit_price is not None:
            values["unit_price"], source = found.unit_price, LAST_CHARGED
        if source and found.source:
            values["source"] = f"{source} {found.source}"[:160]
        return line.model_copy(update=values)

    def for_engine(self) -> Line:
        """What the engine needs to know. It never hears where a value comes from."""
        line = self.tidied()
        likely = line.suggested or Suggested()
        values = line.model_dump(include=set(Line.model_fields))
        # A blank description is fine while typing. The gate before the PDF checks it.
        values["description"] = self.description or "Pending"
        values["suggested_quantity"] = likely.quantity
        values["suggested_unit_price"] = likely.unit_price
        values["if_needed"] = line.if_needed is not None
        return Line.model_validate(values)

    def confirmed(self, vehicle: str, words: str) -> Entry:
        """The line after the owner's yes to its fit, if there was a doubt."""
        if not self.needs_review(vehicle):
            return self
        reason = f"{YOU_WROTE}\u201c{words[:400]}\u201d in the chat"
        decision = FitmentDecision(vehicle=vehicle, reason=reason, **self.about_fit())
        return self.model_copy(update={"decision": decision})

    def needs_review(self, vehicle: str) -> bool:
        mismatch = self.expected_code and self.code.upper() != self.expected_code.upper()
        if not (mismatch or self.concern):
            return False
        decision = self.decision
        return (
            decision is None
            or decision.vehicle != vehicle
            or any(getattr(decision, key) != value for key, value in self.about_fit().items())
        )

    def about_fit(self) -> dict[str, Any]:
        """What the owner's decision on the fit is about."""
        about = ("kind", "code", "description", "reference", "expected_code", "concern")
        return {key: getattr(self, key) for key in about}


class TakenOff(Record):
    description: str = Field(max_length=500)
    labor: StrictBool = False
    held: Held


class Doubted(Record):
    """A line that the chat took off while it was in doubt whether the part fits."""

    line: Entry
    vehicle: Short = ""


class Declined(Record):
    """A part of the similar past job that the owner doesn't want on this quote."""

    code: Short = ""
    description: str = Field(max_length=500)


class Document(Record):
    brief: Notes = ""
    customer: Short = ""
    address: Notes = ""
    vehicle: Short = ""
    # The same vehicle as fields, to compare with past jobs. Left out when unknown.
    car: Entered = Field(default=None, exclude_if=lambda value: value is None)
    notes: Notes = ""
    # Empty only in a saved draft that has to wait for the rate.
    tax_percent: Tax | None = None
    hourly_rate: Money | None = None
    # The markup that the owner gave for this quote alone. Without one the shop's setting counts.
    markup_percent: Percent | None = Field(default=None, exclude_if=lambda value: value is None)
    # Copied from the settings when chosen, so later changes never alter an estimate.
    # Left out when unused, so earlier versions can still open the draft.
    card_fee: CardFee | None = Field(default=None, exclude_if=lambda value: value is None)
    # What the customer wants to spend. It is for the shop: it changes no price and is on no PDF.
    budget: Money | None = Field(default=None, exclude_if=lambda value: value is None)
    # The shop's own name for this version of the quote, such as "Stock heads". Not on the PDF.
    version: Short = Field(default="", exclude_if=lambda value: not value)
    lines: tuple[Entry, ...] = Field(default=(), max_length=500)
    # Lines that the chat took off while they waited. They wait again if they come back.
    taken_off: tuple[TakenOff, ...] = Field(default=(), exclude_if=lambda value: not value)
    # The same for a doubt about the fit. An earlier version ignores it.
    doubted: tuple[Doubted, ...] = Field(default=(), exclude_if=lambda value: not value)
    # The app doesn't name these again below the quote. An earlier version ignores them.
    declined: tuple[Declined, ...] = Field(default=(), exclude_if=lambda value: not value)
    # Set when the chat changes the quote, until the owner accepts it. Left out when not set.
    needs_acceptance: StrictBool = Field(default=False, exclude_if=lambda value: not value)

    @field_validator("lines")
    @classmethod
    def _one_spelling(cls, lines: tuple[Entry, ...]) -> tuple[Entry, ...]:
        return _spelled_once(lines)

    @field_validator("version", mode="before")
    @classmethod
    def _one_line_version(cls, value: Any) -> Any:
        return section_name(value) if isinstance(value, str) else value

    @field_validator("car")
    @classmethod
    def match_vehicle(cls, car: Car | None, info: ValidationInfo) -> Car | None:
        """A vehicle typed over in the workspace never keeps the old fields."""
        return car if car and car.text() == info.data.get("vehicle") else None

    def taxes_labor(self, usual: bool) -> bool:
        """Whether more labor is taxed: like the labor on the quote, or else as `usual`."""
        here = {line.taxable for line in self.lines if line.kind == "labour"}
        return here.pop() if len(here) == 1 else usual

    def calculate(self) -> Preview | None:
        if not self.lines:
            return None
        known = [row for row in self.lines if row.effective_quantity is not None]
        if not known or any(row.effective_quantity is None for row in self.counted()):
            return None
        result = preview(
            Draft(
                lines=tuple(row.for_engine() for row in known),
                hourly_rate=self.hourly_rate,
                tax_percent=self.tax_percent or Decimal(0),
                card_fee=self.card_fee,
                budget=self.budget,
            )
        )
        priced = {line.line_id: line for line in result.lines}
        # An "if needed" line without a quantity has no amount, and stops nothing.
        open_line = PricedLine(line_id="", unit_price=None, amount=None, basis=None, issues=())
        lines = [
            priced.get(row.line_id, open_line.model_copy(update={"line_id": row.line_id}))
            for row in self.lines
        ]
        result = result.model_copy(update={"lines": tuple(lines)})
        if self.tax_percent is None or not self.counted():
            # The lines don't depend on the tax rate. The totals do, so there are none. Nor is
            # there a total of 0.00 for work that is all only "if needed".
            return result.model_copy(update={"totals": None, "sections": ()})
        return result

    def counted(self) -> tuple[Entry, ...]:
        """The lines that are in the total: all but those that are only "if needed"."""
        return tuple(row for row in self.lines if row.counts)

    def by_section(self) -> list[tuple[str, list[tuple[int, Entry]]]]:
        """The lines in the total with their numbers, by section, in the order of the engine.

        One group without a name if there are no sections.
        """
        groups: dict[str, list[tuple[int, Entry]]] = {}
        other = OTHER if any(line.section for line in self.counted()) else ""
        for at, line in enumerate(self.lines, 1):
            if line.counts:
                groups.setdefault(line.section or other, []).append((at, line))
        return list(groups.items())

    def ready(self) -> bool:
        return bool(
            self.customer
            and self.vehicle
            and self.lines
            and all(row.description for row in self.lines)
        )

    def priced(self) -> dict[str, PricedLine]:
        """The lines that have a quantity, by ID, even while others are still open."""
        counted = tuple(line for line in self.lines if line.effective_quantity is not None)
        result = self.model_copy(update={"lines": counted}).calculate()
        return {line.line_id: line for line in result.lines} if result else {}

    def tidied(self) -> Document:
        """Without suggested values that can no longer count. Done on every save."""
        lines = _spelled_once(tuple(line.tidied() for line in self.lines))
        return self.model_copy(update={"lines": lines})

    def without_outdated(self, before: Document) -> Document:
        """Without what a waiting line kept aside, if that was for another item or quantity.

        The page sends its own copy at each save, so only what the saved line still has counts.
        """
        old = {line.line_id: line for line in before.lines}

        def about(line: Entry, doc: Document) -> tuple[object, ...]:
            kept = line.held.kept if line.held else None
            # A suggested value is for this vehicle, and suggested hours for this work.
            work = doc.brief if line.kind == "labour" else ""
            job = (doc.vehicle, work) if kept and kept.suggested else ()
            return kept, job, line.kind, line.description, line.code, line.effective_quantity

        def is_same(line: Entry) -> bool:
            was = old.get(line.line_id)
            return was is not None and about(line, self) == about(was, before)

        lines = tuple(line if is_same(line) else line.without_kept() for line in self.lines)
        return self.model_copy(update={"lines": lines})

    def without_typed_marks(self, before: Document, usual: Decimal | None) -> Document:
        """Only a markup that was there, or the `usual` one, can be marked as the quote's.

        A tab from before an update sends the mark back with a markup that the owner has typed. Such
        a line has no source, as on the page.
        """
        old = {line.line_id: line for line in before.lines}
        usual = usual if self.markup_percent is None else self.markup_percent

        def is_usual(line: Entry) -> bool:
            was = old.get(line.line_id)
            same = (
                was is not None and was.usual_markup and was.markup_percent == line.markup_percent
            )
            return same or line.markup_percent == usual

        lines = tuple(
            line
            if not line.usual_markup or is_usual(line)
            else line.model_copy(update={"usual_markup": False, "source": ""})
            for line in self.lines
        )
        return self.model_copy(update={"lines": lines})

    def with_rate(self, which: Literal["tax", "labor", "markup"], value: Decimal) -> Document:
        """The quote with a rate of its own. Prices that the owner gave stay as they are."""
        if which != "markup":
            field = "tax_percent" if which == "tax" else "hourly_rate"
            return self.model_copy(update={field: value})
        lines = [with_markup(line, value, again=True) for line in self.lines]
        for at, line in enumerate(lines):
            if line.markup_said:
                continue
            if line.held and line.held.kept:  # the cost that comes back when the wait ends
                kept = with_markup(line.held.kept, value, again=True)
                held = line.held.model_copy(update={"kept": kept})
                lines[at] = line.model_copy(update={"held": held})
        return self.model_copy(update={"markup_percent": value, "lines": tuple(lines)})

    def keeps_vehicle(self, before: Document) -> bool:
        """Whether it is the vehicle of before, written another way or with a gap filled in."""
        said, was = (doc.vehicle.casefold().split() for doc in (self, before))
        if not was or said == was:
            return True
        old, new = before.car, self.car
        if old is None or new is None:
            return False
        return same_fields(old, new) or only_adds(old, new)

    def same_offer(self, other: Document) -> bool:
        """Whether the customer gets and pays the same. The name and the sections may differ."""

        def lines(doc: Document) -> list[Entry]:
            return [line.model_copy(update={"section": ""}) for line in doc.lines]

        fields = ("vehicle", "tax_percent", "hourly_rate", "card_fee")
        same = all(getattr(self, field) == getattr(other, field) for field in fields)
        return same and lines(self) == lines(other)

    def moves_a_line(self, before: Document) -> bool:
        """Whether a line of the quote went into the total or out of it, by its "if needed".

        A line that comes back under another ID is the same one if its name or its code is.
        """
        was = {line.line_id: line.counts for line in before.lines}
        ids = {line.line_id for line in self.lines}
        gone = [line for line in before.lines if line.line_id not in ids]

        def is_back(line: Entry) -> bool:
            return line.line_id not in was and any(
                line.counts != old.counts
                and (
                    (line.code != "" and line.code.casefold() == old.code.casefold())
                    or line.description.casefold().split() == old.description.casefold().split()
                )
                for old in gone
            )

        return any(
            was.get(line.line_id, line.counts) != line.counts or is_back(line)
            for line in self.lines
        )

    def accepted(self) -> bool:
        """Whether the owner has seen and agreed to every value on the quote."""
        return not self.needs_acceptance and not any(line.suggested for line in self.lines)

    def with_fit(self, line_ids: Collection[str], words: str) -> Document:
        """The owner says that the parts on these lines fit. Everything else stays as it is."""
        lines = (
            line.confirmed(self.vehicle, words) if line.line_id in line_ids else line
            for line in self.lines
        )
        return self.model_copy(update={"lines": tuple(lines)})

    def accept(self, line_ids: Collection[str] = (), *, words: str = "") -> Document:
        """The owner says yes, to the whole quote or to these lines.

        All or nothing: it raises ValueError if one of them is not there or not finished. Their
        `words` also settle a doubt about the fit. Without them it has to be settled first.
        """
        lines = {line.line_id: line for line in self.lines}
        if unknown := [key for key in line_ids if key not in lines]:
            raise ValueError(f"There is no line {unknown[0]} on this quote.")
        priced = self.priced()
        unfinished = {
            line.line_id: f"line {position}"
            + (f" ({line.description})" if line.description else "")
            for position, line in enumerate(self.lines, 1)
            if not line.description
            or line.line_id not in priced
            or priced[line.line_id].amount is None
        }
        if not line_ids:  # an "if needed" line may stay open, and is not on the PDF then
            unfinished = {
                line.line_id: unfinished[line.line_id]
                for line in self.lines
                if line.line_id in unfinished and (line.counts or not line.description)
            }
        chosen = set(line_ids) or set(lines)
        if waiting := [name for key, name in unfinished.items() if key in chosen]:
            raise ValueError(f"Finish {' and '.join(waiting)} first.")
        if not line_ids and self.tax_percent is None:
            raise ValueError("Enter the sales tax rate first.")
        if not lines:
            raise ValueError("Add at least one line first.")
        if not line_ids and not self.counted():
            raise ValueError(NOTHING_COUNTS)
        for position, line in enumerate(self.lines, 1):
            if line.line_id in chosen and line.needs_review(self.vehicle) and not words:
                raise ValueError(f"Line {position}: check that this part fits, under Details.")
        after = tuple(
            line.accept().confirmed(self.vehicle, words) if line.line_id in chosen else line
            for line in self.lines
        )
        # A yes to some lines says nothing on the others, even if nothing is suggested there.
        waits = self.needs_acceptance and bool(line_ids)
        return self.model_copy(update={"lines": after, "needs_acceptance": waits})

    def for_customer(self) -> Preview:
        """The gate. Every PDF and every frozen export starts here, wherever it is asked for.

        Raises ValueError with the first thing that the owner still has to do.
        """
        priced = self.priced()
        for position, line in enumerate(self.lines, 1):
            alone = priced.get(line.line_id)  # an "if needed" line without a price isn't shown
            is_shown = line.counts or (alone is not None and alone.amount is not None)
            if is_shown and line.needs_review(self.vehicle):
                then = "" if self.accepted() else " Then accept the quote."
                raise ValueError(
                    f"Line {position}: check that this part fits, under Details.{then}"
                )
        if self.tax_percent is None:
            raise ValueError("Enter the sales tax rate before exporting.")
        if self.lines and not self.counted():
            raise ValueError(NOTHING_COUNTS)
        result = self.calculate()
        if not self.ready() or result is None or result.totals is None:
            raise ValueError("Complete the customer, vehicle, descriptions, pricing and hours.")
        if not self.accepted():
            raise ValueError("Accept this quote first. Check it, then press “Accept this quote”.")
        return result
