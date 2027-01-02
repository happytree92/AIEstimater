"""Read hours and part numbers from a page of repair information, by code alone (ADR-0053).

Nothing here is guessed. A row whose number could mean two things is left out and counted, and the
owner types it. The page goes to no AI and is never saved.
"""

import re
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal, NamedTuple

from estimator.tools.shop_words import MAKES
from estimator.workspace.vehicle import Car, compare

type Part = Literal["labour", "part", "material"]


class PageError(ValueError):
    """Why nothing of the page can be used, in words for the owner."""


@dataclass
class Row:
    kind: Part
    name: str
    words: str  # as printed, without prices
    hours: Decimal | None = None
    quantity: Decimal | None = None
    unit: str = ""
    code: str = ""
    includes: list[str] = field(default_factory=list)
    once: bool = False  # the page says to put in a new one


@dataclass
class Page:
    vehicle: str  # as printed
    rows: list[Row]
    left_out: int = 0  # for another vehicle or engine
    unread: int = 0


# In a row, a size needs its L or V8. Otherwise 4.6 hours would be an engine.
_SIZE = r"(?<![\d.])\d\.\d(?!\d)"
_ENGINE = re.compile(
    rf"[vil]\d{{1,2}}[ -]{_SIZE}(?: ?l\b|[ -]?liters?)?|{_SIZE}(?: ?l\b|[ -]?liters?)", re.I
)
_ENGINE_ONLY = re.compile(
    r"(?:(?:engine|with|w/|the|eng|turbo(?:charged)?|supercharged|diesel|gas|hybrid|dohc|sohc|ohv"
    r"|ecoboost|hemi|[vilh]-?\d{1,2}|\d-?cyl(?:inders?)?|\d\.\d ?l?(?:iters?)?)[\s,:()/-]*)+",
    re.I,
)
_DASH = "\u2013"  # a long one, as in 2015\u20132017
_YEARS = rf"(?P<first>(?:19|20)\d\d)(?:\s*(?:-|{_DASH}|to)\s*(?P<last>(?:19|20)?\d\d))?"
_TWO_WORDS = ("alfa romeo", "aston martin", "land rover", "mercedes[ -]benz")
_MAKE = "|".join([*_TWO_WORDS, *sorted(MAKES.split(), key=len, reverse=True)])
_VEHICLE = re.compile(rf"(?<!\d){_YEARS}\s+(?P<make>{_MAKE})\s+(?P<rest>[^|;:]+)", re.I)
_YEAR_LAST = re.compile(rf"\b(?P<make>{_MAKE})\s+(?P<rest>[^|;:]+?)\s*[,(]?\s*{_YEARS}(?!\d)", re.I)
_FIELD = re.compile(r"(?:^|\s{2,})(year|make|model|engine)\s*:\s*(\S+(?:\s\S+)*)", re.I)
_BODY = re.compile(
    r"\b(?:coupe|sedan|convertible|wagon|pickup|hatchback|suv|van|crew cab|regular cab|super ?cab"
    r"|extended cab|[24]d(?:oor)?|[24]-door|rwd|fwd|awd|4wd|2wd|automatic|manual)\b",
    re.I,
)
# "V6" or "4WD" above some rows or in front of a time: which cars the rows are for.
_SOME = re.compile(
    r"(?:(?:with|w/|for|engines?|models?|[24]wd|[24]x[24]|awd|rwd|fwd|[vil]-?\d{1,2}"
    r"|\d{1,2}[ -]?cyl(?:inders?)?)[\s,:()/-]*)+",
    re.I,
)
_HOW_MANY = re.compile(r"\b(?:[vil]-?(\d{1,2})|(\d{1,2})[ -]?cyl)", re.I)
_CYLINDERS = re.compile(r"\b(?:[vilh]-?\d{1,2}|\d-?cyl(?:inders?)?)\b", re.I)

# A heading has only words like these. "Oil pan gasket, replace" is an operation.
_OF_HEADINGS = """parts part list required needed related recommended gaskets gasket seals seal
    components labor times time operations operation flat rate hours standard fluids fluid
    capacities capacity lubricants refill specifications specification and or service information
    one-time-use one-time use single-use single do not reuse re-use always replace replacement
    items description name"""
_HEADING_WORDS = frozenset(_OF_HEADINGS.split())
_HEADINGS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("once", re.compile(r"one-time|single|re-?use|always", re.I)),
    ("fluids", re.compile(r"fluids?|capacit|lubricants|refill", re.I)),
    ("labor", re.compile(r"labou?r|operations?|times?|flat rate|hours", re.I)),
    ("parts", re.compile(r"parts?|gaskets?|seals?|components|items", re.I)),
)
_ONCE = re.compile(
    r"one[- ]time[- ]use|single[- ]use|do not re-?use|(?:always|must be) replaced?", re.I
)
_HOURS = re.compile(r"(\d{1,3}(?:\.\d{1,2})?)\s*(hrs?\.?|hours?|h)?", re.I)
_PRICE = re.compile(r"\$\s*[\d,]+(?:\.\d\d)?")
_CODE = re.compile(r"(?=[A-Z0-9./-]*\d)[A-Z0-9][A-Z0-9./-]{4,23}")
_COUNT = re.compile(
    r"\((?:x\s*)?(\d{1,2})(?:\s*(?:x|required|needed|pcs?|each))?\)|^(\d{1,2})\s?x\s"
    r"|\bqty\.?:?\s*(\d{1,2})\b|\b(\d{1,2}) required\b",
    re.I,
)
_CAPACITY = re.compile(
    r"(?<![\d.])(\d{1,2}(?:\.\d{1,3})?)\s*(quarts?|qts?|liters?|l|gallons?|gal|pints?|pts?"
    r"|ounces?|oz|lbs?|ml)\b\.?",
    re.I,
)
_UNITS = {"q": "qt", "li": "L", "l": "L", "g": "gal", "p": "pt", "o": "oz", "lb": "lb", "m": "mL"}
_INCLUDES = re.compile(
    r"\s*(?:\(?\s*)(?:includes?|included|including)(?: the following| in this)?\s*[:\-]?\s*(.+)",
    re.I,
)
_ADDS = re.compile(r"\s*(?:\+|add\b|additional\b|if equipped|with\b|w/)", re.I)
_USUAL, _OTHER = (
    re.compile(rf"\b(?:{words})\b", re.I)
    for words in ("standard|std|customer|retail|normal", "warranty|factory|oem|oe|severe")
)
_A_TIME = re.compile(r"\b(?:hours?|hrs?|time|standard|std|warranty|retail|normal|labou?r)\b", re.I)
_COLUMN = re.compile(r"(?:qty|quan|req|part n|number|hours?$|time$)", re.I)
_BULLET = re.compile(r"^\s*(?:[•●▪*·-]|\d{1,2}[.)])\s+")
_COPYRIGHT = re.compile(r"©|\(c\)|copyright|all rights", re.I)
_MORE = re.compile(r"^(?:see|note|refer|caution|warning|page|torque)\b", re.I)


class Cell(NamedTuple):
    start: int
    text: str

    @property
    def middle(self) -> float:
        return self.start + len(self.text) / 2


def _cells(line: str) -> list[Cell]:
    return [Cell(one.start(), one[0]) for one in re.finditer(r"\S+(?:\s\S+)*", line)]


# --- The vehicle ------------------------------------------------------------------------------


def _year_in(quote: int | None, first: str, last: str | None) -> bool:
    start = int(first)
    end = start if last is None else int(last) if len(last) == 4 else start // 100 * 100 + int(last)
    return quote is not None and start <= quote <= end


def _as_car(quote: Car, make: str, rest: str, engine: str, *, year_fits: bool, first: int) -> Car:
    text = re.split(rf",| [-{_DASH}] |\s{{2,}}", rest.strip())[0]
    sizes = " ".join(re.findall(_SIZE, f"{rest} {engine}", re.I))
    cylinders = " ".join(_CYLINDERS.findall(f"{rest} {engine}"))
    model = _CYLINDERS.sub(" ", _ENGINE.sub(" ", _BODY.sub(" ", text)))
    model = re.sub(
        r"(?i)\b(?:ecoboost|turbo(?:charged)?|supercharged|diesel|dohc|sohc|ohv)\b", " ", model
    )
    model = re.sub(r"[()]|(?<!\w)[-/]|[-/](?!\w)", " ", model)
    return Car(
        year=quote.year if year_fits else first,
        make=make[:50],
        model=" ".join(model.split())[:50],
        engine=" ".join(f"{sizes}{'L' if sizes else ''} {cylinders}".split())[:50],
    )


def _named(line: str, quote: Car) -> tuple[str, Car] | None:
    """The vehicle that this line names, as printed and as fields."""
    if _COPYRIGHT.search(line):
        return None
    for pattern in (_VEHICLE, _YEAR_LAST):
        if found := pattern.search(line):
            fits = _year_in(quote.year, found["first"], found["last"])
            shown = " ".join(re.split(r"\s{2,}", found[0].strip())[0].split())
            car = _as_car(
                quote, found["make"], found["rest"], "", year_fits=fits, first=int(found["first"])
            )
            return shown, car
    return None


def _labelled(lines: Iterable[str], quote: Car) -> tuple[str, Car] | None:
    """Year, make, model and engine that each stand behind their own label."""
    told: dict[str, str] = {}
    for line in lines:
        for label, value in _FIELD.findall(line):
            told.setdefault(label.casefold(), value)
    year = re.fullmatch(_YEARS, told.get("year", "").strip())
    if year is None or not told.get("make") or not told.get("model"):
        return None
    fits = _year_in(quote.year, year["first"], year["last"])
    engine = told.get("engine", "")
    car = _as_car(
        quote, told["make"], told["model"], engine, year_fits=fits, first=int(year["first"])
    )
    shown = " ".join([told["year"], told["make"], told["model"], engine]).strip()
    return shown, car


def _fits(quote: Car, car: Car) -> bool:
    return compare(quote, car) == "same"


# --- The rows ---------------------------------------------------------------------------------


def _sizes(text: str) -> set[str]:
    return {size for name in _ENGINE.findall(text) for size in re.findall(_SIZE, name)}


def _section(text: str) -> str:
    """Which list a heading starts, or "" if the text is no heading."""
    words = re.findall(r"[a-z][a-z-]*", text.casefold())
    if not words or re.search(r"\d", text) or not _HEADING_WORDS.issuperset(words):
        return ""
    return next((name for name, pattern in _HEADINGS if pattern.search(text)), "")


def _same_cylinders(text: str, quote: Car) -> bool | None:
    """Whether "V6" is the quote's engine. None if one of them doesn't say."""
    told, ours = (
        {int(one or two) for one, two in _HOW_MANY.findall(where)} for where in (text, quote.text())
    )
    return not told.isdisjoint(ours) if told and ours else None


class _Reader:
    def __init__(self, quote: Car, vehicle: str) -> None:
        self.page = Page(vehicle, [])
        self._quote = quote
        self._section = ""
        self._operation = ""  # the heading above rows that only name an engine
        self._engine_fits = True
        self._some = ""  # "4WD", above rows for such cars only
        self._columns: list[Cell] = []  # the headings of columns with a time or a quantity
        self._last: Row | None = None
        self._open = False  # whether a list of what is included may go on in the next line
        self.fits = True

    def read(self, line: str) -> None:
        cells = _cells(line)
        if not cells:
            self._open = False
            return
        if self._include(line) or self._heading(cells):
            return
        text = _PRICE.sub(" ", _BULLET.sub("", line.strip()))
        if _MORE.match(text) or _COPYRIGHT.search(text):
            return
        row = {"labor": self._labor, "fluids": self._fluid}.get(self._section, self._part)(
            cells, text
        )
        if row is None:
            return
        sizes = _sizes(row.name if row.kind == "material" else row.words)
        ours = set(self._quote.sizes())
        other = row.kind == "labour" and _same_cylinders(row.name, self._quote) is False
        if self._some and self._some not in row.name:
            row.name = f"{row.name} ({self._some})"
        if (
            not self.fits
            or other
            or (sizes and sizes.isdisjoint(ours))
            or not (sizes or self._engine_fits)
        ):
            self.page.left_out += 1
            self._last = None
            return
        self.page.rows.append(row)
        self._last = row

    def _include(self, line: str) -> bool:
        if found := _INCLUDES.fullmatch(line):
            words = found[1]
        elif self._open and len(_cells(line)) == 1 and not re.search(r"\d\.\d", line):
            words = line.strip()
        else:
            self._open = False
            return False
        if self._last is not None and self._last.kind == "labour":
            more = [one.strip(" .()") for one in re.split(r"[,;•]", words)]
            self._last.includes += [one for one in more if one]
        self._open = words.rstrip().endswith((",", ";", "and"))
        return True

    def _heading(self, cells: Sequence[Cell]) -> bool:
        first = cells[0].text
        if len(cells) == 1 and _ENGINE_ONLY.fullmatch(first) and (sizes := _sizes(first)):
            self._engine_fits, self._some = not sizes.isdisjoint(self._quote.sizes()), ""
            return True
        if len(cells) == 1 and _SOME.fullmatch(first) and re.search(r"\d|wd", first, re.I):
            fits = _same_cylinders(first, self._quote)
            # If the quote can't tell, the rows say what they are for.
            self._engine_fits, self._some = fits is not False, "" if fits else first.strip(" :")
            return True
        if any(re.search(r"\d", cell.text) for cell in cells):
            return False
        timed = any(_A_TIME.search(cell.text) for cell in cells[1:])
        if section := _section(first):
            # "Description   Part number   Qty" only names the columns of the list above it.
            if len(cells) == 1 or timed or section == "labor" or not self._section:
                self._section = "labor" if timed else section
                self._operation, self._engine_fits, self._last = "", True, None
                self._some = ""
            self._columns = list(cells[1:])
            return True
        if any(_COLUMN.match(cell.text) for cell in cells[1:]):
            self._columns = list(cells[1:])
            return True
        if len(cells) == 1 and self._section == "labor":
            self._operation = first
            self._engine_fits = self._engine_fits if self._some else True
            return True
        return False

    def _labor(self, cells: Sequence[Cell], text: str) -> Row | None:
        times = [
            (cell, found) for cell in cells[1:] if (found := _HOURS.fullmatch(cell.text.strip()))
        ]
        if not times:  # "Replace clutch .... 4.6 hr", with one space or dots
            if found := re.fullmatch(
                r"(.*?[a-z)])[\s.:]+(\d{1,3}\.\d{1,2}|\d{1,3}(?= ?h))\s*(?:hrs?\.?|hours?|h)?",
                text.strip(),
                re.I,
            ):
                return self._operation_row(found[1], Decimal(found[2]), text)
            self.page.unread += bool(re.search(r"\d\.\d", _ENGINE.sub("", text)))
            return None
        hours = self._usual_time(times)
        if hours is None or not 0 < hours < 200:
            self.page.unread += 1
            return None
        return self._operation_row(cells[0].text, hours, text)

    def _usual_time(self, times: Sequence[tuple[Cell, re.Match[str]]]) -> Decimal | None:
        """The time the shop charges. With more than one, the heading has to say which."""
        under = []
        for cell, found in times:
            above = min(self._columns, key=lambda one: abs(one.middle - cell.middle), default=None)
            under.append((above.text if above else "", Decimal(found[1])))
        if len(under) == 1:
            return None if _OTHER.search(under[0][0]) else under[0][1]
        usual = [hours for heading, hours in under if _USUAL.search(heading)]
        if not usual:
            usual = [hours for heading, hours in under if heading and not _OTHER.search(heading)]
        return usual[0] if len(usual) == 1 else None

    def _operation_row(self, name: str, hours: Decimal, text: str) -> Row | None:
        name = _BULLET.sub("", name).strip(" .:")
        only = _ENGINE_ONLY.fullmatch(name) or _SOME.fullmatch(name)
        if only and not self._operation:
            self.page.unread += 1
            return None
        if self._operation and (only or _ADDS.match(name)):
            name = f"{self._operation}, {name}"
        elif _ADDS.match(name) and self._last is not None and self._last.kind == "labour":
            name = f"{self._last.name.split(', ')[0]}, {name}"
        return Row("labour", " ".join(name.split())[:160], _tidy(text), hours=hours)

    def _part(self, cells: Sequence[Cell], text: str) -> Row | None:
        once = self._section == "once" or bool(_ONCE.search(text))
        codes = [cell for cell in cells if _CODE.fullmatch(cell.text)]
        if len(codes) > 1 or (not codes and not (once or self._section == "parts")):
            self.page.unread += len(codes) > 1
            return None
        code = codes[0].text if codes else ""
        quantity = self._count(cells, text.replace(code, " ") if code else text)
        names = [
            cell.text
            for cell in cells
            if cell not in codes and re.search(r"[A-Za-z]{3}", cell.text) and "$" not in cell.text
        ]
        name = _ONCE.sub(" ", _COUNT.sub(" ", _BULLET.sub("", names[0]))) if names else ""
        if not code:
            inside = re.fullmatch(rf"(.+?)\s+({_CODE.pattern})", name.strip())
            if inside and not _ENGINE.search(inside[2]):
                name, code = inside[1], inside[2]
        name = re.sub(r"\(\s*\)", " ", name).strip(" .,:;()-" + _DASH)
        if not re.search(r"[A-Za-z]{3}", name) or len(name.split()) > 10:
            return None  # a sentence, or a number without a name
        return Row(
            "part",
            " ".join(name.split())[:160],
            _tidy(text),
            quantity=quantity,
            code=code,
            once=once,
        )

    def _count(self, cells: Sequence[Cell], text: str) -> Decimal | None:
        columns = [one for one in self._columns if re.match(r"qty|quan|req", one.text, re.I)]
        for cell in cells[1:] if columns else ():
            near = abs(cell.middle - columns[0].middle) < 8
            if near and re.fullmatch(r"[1-9]\d?", cell.text):
                return Decimal(cell.text)
        if found := _COUNT.search(text):
            return Decimal(next(one for one in found.groups() if one))
        return None

    def _fluid(self, cells: Sequence[Cell], text: str) -> Row | None:
        """An amount in a column of its own, or the only one. "Oil, 5.3L" alone is an engine."""
        where = "  ".join(cell.text for cell in cells[1:]) if len(cells) > 1 else text
        found = list(_CAPACITY.finditer(re.sub(r"\([^)]*\)", " ", where)))
        one = [each for each in found if each[2].casefold().startswith("q")] or found
        if len(one) != 1:
            self.page.unread += bool(one)
            return None
        name = cells[0].text if len(cells) > 1 else text[: text.find(one[0][0])]
        name = " ".join(name.split()).strip(" .:,(-" + _DASH)
        if not re.search(r"[A-Za-z]{3}", name):
            return None
        said = one[0][2].casefold()
        unit = next(short for start, short in _UNITS.items() if said.startswith(start))
        amount = Decimal(one[0][1])
        return Row("material", name[:160], _tidy(text), quantity=amount, unit=unit)


def _tidy(text: str) -> str:
    return " ".join(text.split())[:140]


def read(pages: Sequence[str], quote: Car | None) -> Page:
    """The rows for this vehicle. Raises PageError if the page is for another one, or can't say."""
    if quote is None or not (quote.year and quote.make and quote.model):
        raise PageError("Enter the year, make and model of the quote first.")
    lines = [line.replace("\0", " ").rstrip() for page in pages for line in page.split("\n")]
    if not any(re.search(r"[A-Za-z]{3}", line) for line in lines):
        raise PageError("This PDF has no text, as in a scan. Type the hours and parts instead.")
    named = [_named(line, quote) for line in lines]
    cars = [one for one in named if one]
    if not cars and (labelled := _labelled(lines, quote)):
        cars = [labelled]
    if not cars:
        raise PageError("The page doesn't name a vehicle that can be read, so nothing was used.")
    right = [one for one in cars if _fits(quote, one[1])]
    if not right:
        raise PageError(f"This page is for {cars[0][0]}, not for {quote.text()}. Nothing was used.")
    text = "\n".join(lines)
    if (_sizes(text) or any(one[1].sizes() for one in right)) and not quote.sizes():
        raise PageError(
            "The page is for a certain engine. Enter the engine size of the quote first."
        )
    reader = _Reader(quote, right[0][0])
    all_fit = len(right) == len(cars)
    reader.fits = all_fit
    for line, car in zip(lines, named, strict=True):
        if car:
            reader.fits = all_fit or _fits(quote, car[1])
        else:
            reader.read(line)
    page = reader.page
    page.rows = list(_once_each(page.rows))
    if not page.rows:
        raise PageError("No hours, parts or fluids for this vehicle could be read on the page.")
    return page


def _once_each(rows: Iterable[Row]) -> Iterator[Row]:
    """A part that stands in two lists counts once, with what each says about it."""
    parts: dict[tuple[str, frozenset[str]], Row] = {}
    for row in rows:
        key = (row.kind, frozenset(name_words(row.name)))
        first = parts.get(key)
        if row.kind == "labour" or first is None or (row.code and first.code not in ("", row.code)):
            parts.setdefault(key, row)
            yield row
            continue
        first.once |= row.once
        first.code = first.code or row.code
        first.quantity = first.quantity if first.quantity is not None else row.quantity


_FILLERS = """r&r r&i remove removal install installation replace replacement renew and the a of
    with for to assembly assy set new one all unit"""
_FILLER_WORDS = frozenset(_FILLERS.split())


def name_words(name: str) -> set[str]:
    """What a part or an operation is about: "Clutch assembly, replace" is "Replace clutch"."""
    words = re.findall(r"[a-z0-9&]+", name.casefold().replace("r & ", "r&"))
    return {word.removesuffix("s") if len(word) > 3 else word for word in words} - _FILLER_WORDS


def includes(row: Row, name: str) -> bool:
    """Whether the page says that this operation already holds the other one."""
    wanted = name_words(name)
    return bool(wanted) and any(name_words(one) == wanted for one in row.includes)


def twice(rows: Sequence[Row], chosen: Collection[int]) -> tuple[int, int] | None:
    """Two chosen operations of which the first includes the second."""
    for one in chosen:
        for other in chosen:
            if one != other and includes(rows[one], rows[other].name):
                return one, other
    return None
