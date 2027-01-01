"""The shop's own job lists: what is kept, which one fits, and what code says (ADR-0048).

Pure: no database and no clock. A list never holds a price, hours, a customer or the owner's
words. The names on it come from the quote, so each one is read before it is saved, and one with
something private in it stops the saving. The texts have no amounts, because the AI reads them in
the next message, and no question, because a "yes" to it could be taken for accepting the quote.
"""

import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Literal, NamedTuple

from pydantic import Field, StrictBool, field_serializer

from estimator.engine.preview import Quantity, Record
from estimator.tools.items import known_as, names, same_item, word_set
from estimator.tools.list_words import Action, Command, plain
from estimator.tools.render import cell
from estimator.workspace.documents import Document, Entry, Short
from estimator.workspace.listed import space, without_numbers
from estimator.workspace.quickbooks import has_phone
from estimator.workspace.row_kinds import LAST_WORD, WORK
from estimator.workspace.similar import same_request
from estimator.workspace.suggest import IDENTIFIER
from estimator.workspace.terms import ALIASES
from estimator.workspace.vehicle import (
    Car,
    knows_engine,
    same_known_engine,
    same_model,
    without,
)

MOST_LINES = 200  # a quote from the chat holds no more
_MOST_NAMED = 8
_LONGEST_NAME = 160  # what a line of a quote can remember of it


class ListLine(Record):
    """One line of a list, and every field that it may have."""

    kind: Literal["part", "labour", "service", "material"]
    description: str = Field(min_length=1, max_length=500)
    code: Short = ""
    unit: str = Field(default="", max_length=24)
    quantity: Quantity | None = None  # never hours
    # The part number, if only a web page named it (ADR-0047). The next quote says so again.
    web_number: Short = Field(default="", exclude_if=lambda value: not value)
    # Only "if needed", so that it starts outside the total again.
    if_needed: StrictBool = Field(default=False, exclude_if=lambda value: not value)

    @field_serializer("quantity")
    def _written(self, quantity: Decimal | None) -> str | None:
        return None if quantity is None else f"{quantity.normalize():f}"


class JobList(NamedTuple):
    """A row of the table."""

    number: int
    name: str
    work: str
    car: Car
    lines: tuple[ListLine, ...]
    set_aside: bool = False


class Draft(NamedTuple):
    """What would be saved, and what the owner has to know about it."""

    name: str
    work: str
    car: Car
    lines: tuple[ListLine, ...]
    blank: tuple[str, ...] = ()  # names of lines whose quantity nobody accepted
    supplied: tuple[str, ...] = ()  # and of those that this customer brought


class RefusedListError(ValueError):
    """Why nothing is saved, in words for the owner. It names lines, and never what they say."""


# --- What may not be on a list ---------------------------------------------------------

_SPELLED = (
    r"one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven"
    r"|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|hundred|thousand|half|couple|few"
)
_COUNT = rf"(?:\d[\d.,/]*|\b(?:{_SPELLED}|an?)\b)"
_MONEY = re.compile(
    rf"""[$\u20ac\u00a3\u00a5\u00a2]|\b(?:dollars?|bucks?|usd|euros?)\b
    |\d[ -]?(?:cents|cad\b(?![ ]plat))|{_COUNT}\ (?:and\ a\ half\ )?grand\b
      (?!\ (?:am|prix|caravan|cherokee|commander|marquis|national|sport|touring|vitara|voyager
        |wagoneer)\b)
    |\b(?:costs?|prices?|priced|totals?|charged?|charges|sells?|sold|pays?|paid)\b[ :=]*
      (?:(?:is|was|are|at|of|for|to|about|around)\b[ :=]*)*\d
    |@\ ?\d[\d.,]*(?=\ *(?:$|each\b|ea\b|[,;)]))
    |\d\.\d\d\ ?(?:/|(?:each|ea|apiece|per)\b)|\d,\d{{3}}\.\d\d\b
    |\bmsrp\b|\d\d\.00\b(?!\ ?(?:mm|cm|in|inch|x)\b|")""",
    re.X | re.I,
)
# Not the 282 in the cam XR282HR or XR-282HR. A cam called 280HR takes no 280 hours either.
_START = r"(?<![^\W_])(?<!\d[.,/])(?<!\b[a-z]-)(?<!\b[a-z]{2}-)"
_MANY = rf"(?:{_START}(?!\d{{3}}hr\b)\d[\d.,/]{{0,12}}|\b(?:{_SPELLED}|an?)\b)"
_TIME = re.compile(
    rf"""{_MANY}[ (-]{{0,2}}(?:(?:book|labou?r|shop|flat|rate|billable|billed|work|working|man|total
        |extra|full|clock|standard|std)[ -]){{0,3}}(?:hours?|hrs?)\b
    |{_MANY}[ -](?:book|flat[ -]?rate)(?:\ time)?(?=\ *(?:$|[,;)]))
    |{_START}(?<!r\d\d\ )(?:\d{{1,3}}|\d+\.\d+)\ ?h\b|\b(?:{_SPELLED})\ h\b
    |{_MANY}[ -]?(?:minutes|mins|days)\b|{_START}\d\d+[ -]?min\b
    |\b(?:hours?|hrs?|time)\b[ :=-]*\d|\blabou?r[ :=-]*\d+(?:\.\d+)?(?=\ *(?:$|[,;)]))""",
    re.X | re.I,
)
_EMAIL = re.compile(r"\S@[^\W\d]|[^\W\d][^\s@]*@\d[^\s@]*\.[^\W\d]")
_HOURS = re.compile(r"\b(?:h|hrs?|hours?|mins?|minutes?)\b", re.I)
_WORDS = re.compile(r"[^\W_]+")
# In the name of a customer these name nobody.
_NOBODY = word_set(
    "the and of for a an at by in on llc inc ltd co corp company sons auto automotive shop garage "
    "motors motorsports racing performance service services parts repair customer client cash walk "
    "demo mr mrs ms miss dr jr sr"
)
_WORK_WORDS = word_set(
    "engine stroker swap build blower boost bottom top end long short block timing tune dyno "
    "steering exhaust intake transfer case wheel body frame oil fuel"
)
_FOR = r"(?:\b(?:for|by|from)\s+)(?:(?:mr|mrs|ms|miss|dr|the)\b\.?\s+)?"


def _fold(text: str) -> str:
    """For comparing: small letters without accents."""
    marked = unicodedata.normalize("NFKD", plain(text).casefold())
    return "".join(c for c in marked if not unicodedata.combining(c))


def _is_work(word: str) -> bool:
    """Whether a shop uses this word for a part or for work, so that it isn't only a name."""
    kinds = any(LAST_WORD[kind].match(word) for kind in ("part", "material", "service"))
    return word in _WORK_WORDS or word in ALIASES or kinds or WORK.fullmatch(word) is not None


class _Customer:
    """The words that stand for the customer of a quote."""

    def __init__(self, name: str, car: Car, work: str) -> None:
        self._every = [word for word in _WORDS.findall(_fold(name)) if len(word) > 1]
        make = Car(make=car.make)
        named = {word for word in self._every if word not in _NOBODY and word.isalpha()}
        named = {word for word in named if without(word, make).strip()}
        self.words = named
        left = self._without_person(plain(work))
        # "Cam swap" for somebody called Cam is still a cam swap.
        said = set(_WORDS.findall(_fold(left)))
        self.words = {word for word in self.words if not (word in said and _is_work(word))}
        self.work = self._without_words(left)
        # The Dakota of somebody called Dakota is one word. "Camaro Quillax" says whose it is.
        model = "" if len(_WORDS.findall(car.model)) == 1 else car.model
        parts = _WORDS.findall(_fold(f"{car.make} {model} {car.engine}"))
        self.in_vehicle = any(w in named or w.removesuffix("s") in named for w in parts)

    def _without_person(self, work: str) -> str:
        """The work without "for Quillax" and "Quillax's"."""
        if not self.words:
            return work
        every = "|".join(map(re.escape, self._every))
        # One run of the words of the name, so that there is one way to read it.
        run = rf"(?P<run>\b(?:{every})\b(?:[ .,&-]{{1,3}}(?:{every})\b)*)"

        def out(found: re.Match[str]) -> str:
            person = found["by"] or found["of"]
            return " " if person and self.is_in(found["run"]) else found[0]

        return _tidy(work, re.sub(rf"(?P<by>{_FOR})?{run}(?P<of>'s\b)?", out, work, flags=re.I))

    def _without_words(self, work: str) -> str:
        words = "|".join(map(re.escape, sorted(self.words)))
        out = rf"\b(?:{words})(?:'?s)?\b"
        return _tidy(work, re.sub(out, " ", work, flags=re.I)) if words else work

    def is_in(self, text: str) -> bool:
        said = _WORDS.findall(_fold(text))
        return any(word in self.words or word.removesuffix("s") in self.words for word in said)


def _tidy(before: str, after: str) -> str:
    """The text without what a name leaves behind: "( )", two spaces, a comma at the end."""
    if after == before:
        return before
    after = re.sub(r"\([\s,]*\)", " ", after)
    return re.sub(r"\s+", space, after).strip(" ,;:-")


def _identifies(text: str) -> str:
    found = [match[0] for match in IDENTIFIER.finditer(text)]
    if any(len(one) == 17 and one.isalnum() for one in found):
        return "a VIN"
    if _EMAIL.search(text):
        return "an email address"
    return "a phone number" if has_phone(text) or any(one != "@" for one in found) else ""


def _private(text: str, customer: _Customer) -> str:
    """What a name holds that no list may keep, or an empty text."""
    text = plain(text)
    if found := _identifies(text):
        return found
    if _MONEY.search(text):
        return "a price"
    if _TIME.search(text):
        return "working time"
    return "the customer's name" if customer.is_in(text) else ""


def _private_line(line: Entry, customer: _Customer) -> str:
    """Why this line can't be kept, such as "has a price in its name"."""
    if not line.description:
        return "has no name"
    name = plain(line.description)
    if code := plain(line.code):
        # The part's own number in its name may look like a phone number too.
        name = re.sub(re.escape(code), " ", name, flags=re.I)
        found = _private(code, customer)
        if found and found != "a phone number":
            return f"has {found} in its part number"
    if found := _private(name, customer):
        return f"has {found} in its name"
    found = _private(line.unit, customer)
    return f"has {found} in its unit" if found else ""


# --- What is kept ----------------------------------------------------------------------


def _quantity(line: Entry, listed: Decimal | None) -> Decimal | None:
    """The quantity that the owner stands behind: accepted, typed, or saved before."""
    if line.kind == "labour" or _HOURS.search(line.unit):
        return None
    if line.quantity is not None:
        return line.quantity
    count = line.effective_quantity
    return count if count is not None and count == listed else None


def draft(command: Command, doc: Document, listed: Mapping[str, Decimal]) -> Draft:
    """The list that this quote makes. Raises RefusedListError if it can't be saved.

    `listed` are the quantities that a saved list gave, by the ID of the line. One that hasn't
    changed since is still the owner's.
    """
    car = doc.car or Car()
    if not (car.make and car.model) or _identifies(car.text()) or _MONEY.search(car.text()):
        raise RefusedListError(
            "Nothing was saved. The vehicle on this quote needs its make and model, and nothing "
            "but its year, make, model and engine."
        )
    customer = _Customer(doc.customer, car, doc.brief)
    if customer.in_vehicle:
        raise RefusedListError(
            "Nothing was saved. The vehicle on this quote has the customer's name in it. Take it "
            "out, then save the list again."
        )
    if not customer.work:
        raise RefusedListError("Nothing was saved. Say in a few words what the work is.")
    if found := _private(customer.work, customer):
        raise RefusedListError(
            f"Nothing was saved. The work on this quote has {found} in it. Say in a few words "
            "what the work is."
        )
    if _key(command.name) == ("list",):
        raise RefusedListError(
            "Nothing was saved. Give the list a name, such as “save this as my cam list”."
        )
    if len(command.name) > _LONGEST_NAME:
        raise RefusedListError(
            f"Nothing was saved. The name of the list is over {_LONGEST_NAME} characters. "
            "Give it a shorter one."
        )
    if found := _private(command.name, customer):
        raise RefusedListError(
            f"Nothing was saved. The name of the list has {found} in it. Give it another name."
        )
    kept = [(at, line) for at, line in enumerate(doc.lines, 1) if line.kind != "fee"]
    if not kept:
        raise RefusedListError("Nothing was saved. There are no parts or work on this quote yet.")
    if problems := [f"Line {at} {why}." for at, ln in kept if (why := _private_line(ln, customer))]:
        more = f" So do {len(problems) - _MOST_NAMED} more lines." * (len(problems) > _MOST_NAMED)
        raise RefusedListError(
            f"Nothing was saved. {' '.join(problems[:_MOST_NAMED])}{more} Change that, then save "
            "the list again."
        )
    if len(kept) > MOST_LINES:
        raise RefusedListError(f"Nothing was saved. A list holds up to {MOST_LINES} lines.")
    lines, blank, supplied = [], [], []
    for _, line in kept:
        name = " ".join(line.description.split())
        quantity = _quantity(line, listed.get(line.line_id))
        if quantity is None and line.kind != "labour" and not _HOURS.search(line.unit):
            blank.append(name)
        if line.kind == "customer_supplied":
            supplied.append(name)
        values = {"description": name, "code": line.code, "unit": line.unit, "quantity": quantity}
        values["web_number"] = line.web_number if line.number_is_from_the_web else ""
        kind = "part" if line.kind == "customer_supplied" else line.kind
        lines.append(
            ListLine.model_validate(values | {"kind": kind, "if_needed": bool(line.if_needed)})
        )
    return Draft(command.name, customer.work, car, tuple(lines), tuple(blank), tuple(supplied))


# --- Which rows count ------------------------------------------------------------------


def _key(name: str) -> tuple[str, ...]:
    return tuple(_WORDS.findall(_fold(name)))


def _same_place(one: tuple[str, Car], other: tuple[str, Car]) -> bool:
    """Whether a list replaces the other: the same name for the same make, model and engine."""
    cars = one[1], other[1]
    if _key(one[0]) != _key(other[0]):
        return False
    if any(map(knows_engine, cars)):
        return same_known_engine(*cars)
    return same_model(*cars)


def standing(rows: Iterable[JobList]) -> list[JobList]:
    """The newest list of each name and vehicle, newest first, without those set aside."""
    newest: list[JobList] = []
    for row in sorted(rows, key=lambda row: row.number, reverse=True):
        if not any(_same_place((row.name, row.car), (one.name, one.car)) for one in newest):
            newest.append(row)
    return [row for row in newest if not row.set_aside]


def replaced(new: Draft, lists: Iterable[JobList]) -> JobList | None:
    """The list whose place this one takes, if there is one."""
    return next((o for o in lists if _same_place((new.name, new.car), (o.name, o.car))), None)


def same_draft(new: Draft, known: JobList) -> bool:
    """Whether saving would add nothing. Another year is no other list."""
    return (
        _same_place((new.name, new.car), (known.name, known.car))
        and new.lines == known.lines
        and (_fold(new.work) == _fold(known.work) or _same_work(known, new.work, new.car))
    )


# --- Which list fits -------------------------------------------------------------------


class Fit(NamedTuple):
    itself: JobList | None  # code puts it on the quote
    offered: tuple[JobList, ...] = ()
    nothing: bool = False  # there are lists, but none is for this work


# They don't say which work it is.
_ANY_WORK = word_set(
    "swap rebuild build upgrade kit set package list big small budget new custom full complete "
    "stage performance usual standard front rear left right upper lower inner outer"
)


def _same_work(known: JobList, work: str, car: Car) -> bool:
    ours = without(work, car)
    if same_request(ours, "", Car()):
        return False  # it says no more than "Labor"
    return same_request(without(known.work, known.car), ours, Car())


def _named_work(text: str, car: Car) -> set[str]:
    return names(without(text, car)) - _ANY_WORK


def fitting(lists: Sequence[JobList], work: str, car: Car) -> Fit:
    """Which of the standing lists is for a new quote, and which the owner may ask for."""
    if not lists:
        return Fit(None)
    same = [one for one in lists if _same_work(one, work, car)]
    if exact := [one for one in same if same_known_engine(one.car, car)]:
        return Fit(exact[0]) if len(exact) == 1 else Fit(None, tuple(exact))
    ours = _named_work(work, car)
    near = [
        one
        for one in lists
        if one in same or ours & (_named_work(one.work, one.car) | _named_work(one.name, one.car))
    ]
    return Fit(None, tuple(near), nothing=not near)


def for_own_car(lists: Sequence[JobList], car: Car) -> list[JobList]:
    """Of the lists that the owner may mean, the one for the quote's own vehicle if there is one."""
    own = [one for one in lists if same_known_engine(one.car, car)]
    return own if len(own) == 1 else list(lists)


def _said_words(text: str) -> set[str]:
    return set(re.findall(r"\d+\.\d+|[^\W_]{2,}", _fold(text))) - {"list"}


def _about_car(words: Iterable[str], car: Car) -> set[str]:
    return {word for word in words if not without(word, car).strip()}


def called(command: Command, lists: Sequence[JobList], *, exactly: bool = False) -> list[JobList]:
    """The lists that these words can mean. With more than one, the owner has to say which.

    `exactly` is for setting one aside: then one word of its name is not enough.
    """
    said = _said_words(command.name)

    def rest(one: JobList) -> tuple[set[str], set[str]]:
        ours, theirs = said - _about_car(said, one.car), _said_words(one.name)
        return ({known_as(w) for w in ours}, {known_as(w) for w in theirs})

    found = [one for one in lists if said and _key(one.name) == _key(command.name)]
    found = found or [one for one in lists if said for a, b in [rest(one)] if a == b]
    if not found and not exactly:
        found = [one for one in lists for a, b in [rest(one)] if a <= b]
    words = said | _said_words(command.about)
    hints = [(one, _about_car(words, one.car)) for one in found]
    if any(hint for _, hint in hints):
        found = [one for one, hint in hints if hint and not any(hint < more for _, more in hints)]
    return found


# Words that change nothing.
_POLITE = word_set(
    "please pls thanks thank you ok okay yes yep yeah sure great good perfect nice looks right hi "
    "hey done and then too also again now completely entirely permanently forever altogether "
    "anymore the my our a an for made one s l"
)
# "Use my cam list on this job" is clear. "Forget my cam list on this job" isn't.
_THIS_QUOTE = word_set(
    "this that these it here is was from of on in to at with as start base instead first today "
    "quote estimate job car truck vehicle all just go ahead so"
)
_ASIDE = re.compile(r"[,;]|\b(?:and|then|plus|but|minus|except|with|without)\b", re.I)
_WHICH_ONE = re.compile(r"\s*(?:for|from|of|made|the\b.*\bone)\b", re.I)


def is_clear(action: Action, command: Command, known: JobList) -> bool:
    """Whether what else they say fits this list, and is nothing more than that.

    To forget it, every word counts: "delete the cam list parts" is about lines of a quote. To use
    it, only words that say which list: with "for the Tahoe" they don't mean the Camaro's.
    """
    texts, fine = [command.about], _POLITE
    if action != "forget":
        first, *more = _ASIDE.split(command.about)
        texts = [first, *filter(_WHICH_ONE.match, more)]
        fine = _POLITE | _THIS_QUOTE | set(_WORDS.findall(_fold(f"{known.name} {known.work}")))
    fine = fine | set(_WORDS.findall(_fold(known.car.text())))
    left = _WORDS.findall(" ".join(without(_fold(text), known.car) for text in texts))
    # A list is for every year of its model.
    return all(word in fine or re.fullmatch(r"(?:19|20)\d\d", word) for word in left)


# --- Another vehicle -------------------------------------------------------------------


def for_vehicle(known: JobList, car: Car) -> tuple[ListLine, ...]:
    """The lines for a quote on this vehicle. Part numbers stay only for the same known engine."""
    if same_known_engine(known.car, car):
        return known.lines
    codes = [line.code for line in known.lines if line.code]
    return tuple(
        line.model_copy(
            update={
                "code": "",
                "web_number": "",
                "description": without_numbers(line.description, codes),
            }
        )
        for line in known.lines
    )


# --- Lines that are already there ------------------------------------------------------


class Added(NamedTuple):
    new: tuple[ListLine, ...]
    skipped: tuple[str, ...] = ()


def _same_code(one: str, other: str) -> bool:
    ours, theirs = ("".join(_WORDS.findall(_fold(code))) for code in (one, other))
    return bool(ours) and ours == theirs


def adds_to(there: Sequence[Entry], lines: Iterable[ListLine]) -> Added:
    """What is new for a quote. Work and a part with the same name are two things."""
    new, skipped = [], []
    for line in lines:
        if any(_is_same(line, old) for old in there):
            skipped.append(line.description)
        else:
            new.append(line)
    return Added(tuple(new), tuple(skipped))


def _alike(one: ListLine | Entry, other: ListLine | Entry) -> bool:
    return (one.kind == "labour") == (other.kind == "labour")


def _is_same(one: ListLine | Entry, other: ListLine | Entry) -> bool:
    names_same = _key(one.description) == _key(other.description)
    return _alike(one, other) and (names_same or _same_code(one.code, other.code))


def _may_be_same(one: ListLine | Entry, other: ListLine | Entry) -> bool:
    return _is_same(one, other) or (
        _alike(one, other)
        and (
            same_item(one.description, other.description, other.code)
            or same_item(other.description, one.description, one.code)
        )
    )


def is_blank(line: Entry) -> bool:
    """Whether nobody has given this line a price, hours, a count or an answer yet."""
    given = (line.unit_price, line.unit_cost, line.held, line.markup_said, line.if_needed)
    return (
        line.kind in ("part", "material", "labour")
        and line.listed is None
        and not line.source
        and not line.code
        and not line.hours_confirmed
        and line.suggested is None
        and all(value is None for value in given)
        and line.quantity in (None, 1)
    )


def has_another_name_for(line: Entry, lines: Iterable[ListLine]) -> bool:
    """Whether the list has this very work or part, but not by the same name."""
    lines = list(lines)
    return not any(_is_same(one, line) for one in lines) and any(
        _may_be_same(line, one) for one in lines
    )


def maybe_twice(lines: Sequence[Entry], fresh: Collection[str]) -> list[str]:
    """Lines of a list that may be there under another name too, also from another list.

    Only pairs with a `fresh` line, by its ID, so that each one is said once. Two lines of one list
    are both meant to be there.
    """

    def origin(line: Entry) -> tuple[object, ...] | None:
        return (line.listed.number, line.listed.name, line.listed.car) if line.listed else None

    found = []
    for at, line in enumerate(lines):
        for later in lines[at + 1 :]:
            if line.line_id not in fresh and later.line_id not in fresh:
                continue
            if origin(line) != origin(later) and _may_be_same(line, later):
                found.append((later if later.listed else line).description)
    return list(dict.fromkeys(found))


# --- What code says --------------------------------------------------------------------


def _named(texts: Sequence[str]) -> str:
    more = len(texts) - _MOST_NAMED
    return ", ".join(map(cell, texts[:_MOST_NAMED])) + (f", and {more} more" if more > 0 else "")


def _lists(lists: Sequence[JobList]) -> str:
    shown = [f"“{cell(one.name)}” ({cell(one.car.text())})" for one in lists[:_MOST_NAMED]]
    more = len(lists) - _MOST_NAMED
    return ", ".join(shown) + (f", and {more} more" if more > 0 else "")


def _a(vehicle: str) -> str:
    return f"{'an' if vehicle[:1].casefold() in 'aeiou' else 'a'} {cell(vehicle)}"


def _row(line: ListLine) -> str:
    count = "" if line.quantity is None else f"{line.quantity.normalize():f} x "
    return f"- {count}{cell(line.description)}" + (f" ({cell(line.code)})" if line.code else "")


def saved_text(new: Draft) -> str:
    rows = [f"**Saved as “{cell(new.name)}”** for {_a(new.car.text())}.", ""]
    rows += [f"The work: {cell(new.work)}", ""]
    rows += [_row(line) for line in new.lines]
    if web := [line.description for line in new.lines if line.web_number]:
        rows += ["", f"Part number from the web, check that it fits: {_named(web)}."]
    if new.blank:
        rows += [
            "",
            f"Saved without a quantity, because you didn't confirm it: {_named(new.blank)}.",
        ]
    if new.supplied:
        rows += [
            "",
            f"This customer supplies it, but the list has it as a part: {_named(new.supplied)}.",
        ]
    if apart := [line.description for line in new.lines if line.if_needed]:
        rows += ["", f"Only if needed, outside the total: {_named(apart)}."]
    return "\n".join([*rows, "", "Prices and hours are never saved in a list."])


def unchanged_text(new: Draft) -> str:
    return f"Your “{cell(new.name)}” for {_a(new.car.text())} already holds these lines."


def made_for_text(car: Car) -> str:
    """For a list that was made for another vehicle, or without a known engine."""
    return f"This list was made for {_a(car.text())}, check what fits."


def used_text(known: JobList, car: Car, added: Added, gone: Sequence[str] = ()) -> str:
    name = cell(known.name)
    said = [
        f"**Used your “{name}”.** Check its lines on the quote."
        if added.new
        else f"Everything on your “{name}” is already on this quote."
    ]
    if not same_known_engine(known.car, car):
        said.append(made_for_text(known.car))
    if gone:
        said.append(f"It took the place of these open lines: {_named(gone)}.")
    if added.new and added.skipped:
        said.append(f"Left out, because it is already on the quote: {_named(added.skipped)}.")
    return " ".join(said)


def twice_text(found: Sequence[str]) -> str:
    return f"**This may be on the quote twice:** {_named(found)}." if found else ""


def full_text(known: JobList) -> str:
    return (
        f"Nothing was added. With your “{cell(known.name)}” this quote would have more than "
        f"{MOST_LINES} lines."
    )


def offer_text(fit: Fit) -> str:
    """What the chat says once when a quote starts. Empty if there is nothing to say."""
    if fit.nothing:
        return "You have no saved list for this work."
    if not fit.offered:
        return ""
    lists = "a saved list" if len(fit.offered) == 1 else "saved lists"
    example = f"“use my {cell(fit.offered[0].name)}”"
    return f"You have {lists} for work like this: {_lists(fit.offered)}. Say {example} to add it."


def which_text(lists: Sequence[JobList], verb: str = "use") -> str:
    example = f"{verb} my {cell(lists[0].name)} for the {cell(lists[0].car.text())}"
    return (
        f"Nothing changed, because more than one list fits: {_lists(lists)}. Say which one, such "
        f"as “{example}”."
    )


def unclear_text(known: JobList, action: Action) -> str:
    """When the words may mean something else than this one list."""
    name, vehicle = cell(known.name), known.car.text()
    said = f"“{action} my {name} for the {cell(vehicle)}”"
    if action == "forget":
        return (
            f"Nothing changed. “{name}” for {_a(vehicle)} is still saved. To set it aside for "
            f"good, say only {said}."
        )
    return (
        f"Nothing was added, because it isn't clear that you mean “{name}” for {_a(vehicle)}. To "
        f"add it, say {said}."
    )


def broken_text(known: JobList) -> str:
    return f"Your “{cell(known.name[:_LONGEST_NAME])}” couldn't be added to this quote."


def unknown_text(lists: Sequence[JobList]) -> str:
    known = f"Your lists: {_lists(lists)}." if lists else "There are no saved lists."
    return f"Nothing changed, because no saved list has that name. {known}"


def forgotten_text(known: JobList) -> str:
    return (
        f"“{cell(known.name)}” for {_a(known.car.text())} is set aside. It won't be used or "
        "offered any more."
    )
