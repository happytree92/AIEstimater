"""Which vehicle a job is for. Compared by its fields, never by a label (docs/workspace.md)."""

import re
from collections.abc import Iterable
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Literal, NamedTuple

from pydantic import AfterValidator, BeforeValidator, Field

from estimator.engine.preview import Record

# "other_engine" is also another trim, and a longer model name such as Transit Connect.
type Match = Literal["same", "other_year", "other_engine", "other"]
# Three of these and a year always fit in the 160 characters of the vehicle on a quote.
type Name = Annotated[str, Field(max_length=50)]


class Car(Record):
    # The page and the AI send an empty box as an empty text.
    year: Annotated[
        int | None,
        Field(ge=1900, le=2049),
        BeforeValidator(lambda value: None if value == "" else value),
    ] = None
    make: Name = ""
    model: Name = ""  # with the trim, if known, such as Mustang GT
    engine: Name = ""

    def text(self) -> str:
        """The vehicle as the quote shows it."""
        return " ".join(
            str(part) for part in (self.year, self.make, self.model, self.engine) if part
        )

    def sizes(self) -> list[str]:
        """The size of the engine, in whichever box it is."""
        return _SIZE.findall(f"{self.model.casefold()} {_liters(self.engine)}")


# Four empty boxes are no vehicle.
type Entered = Annotated[
    Car | None, AfterValidator(lambda car: car if car and car.text() else None)
]

_MAKES = {"chevy": "chevrolet", "vw": "volkswagen", "mercedes": "mercedesbenz"}
_SIZE = re.compile(r"(?<![\d.])(\d\.\d)(?!\d)(?: ?l(?:it(?:er|re)s?)?\b)?")
_SHORT_YEAR = re.compile(r"['\u2019](\d\d)\b|(?<![\w.,$/-])(0\d|1[3-9]|[2-9]\d)(?=\s+[A-Za-z])")
_CYLINDERS = re.compile(r"[vil]\d{1,2}")
# Trims that people write behind the model, and that never name another one, as Sport, XL and
# Limited do.
_TRIM = re.compile(
    "base|se|sel|le|xle|xse|lx|ex|exl|premium|platinum|xlt|lariat|lt|ls|ltz"
    "|slt|sle|laramie|denali|gt|z71|4x4|[24a]wd"
)
# Those that say nothing about the engine or the brakes. A GT or a 4x4 may need other parts.
_LOOKS = frozenset(["premium", "xlt", "lariat", "slt", "sle"])

# In a model name they also name the part: a hybrid battery is not any battery.
_ALSO_PARTS = {"hybrid", "electric", "diesel", "turbo"}


class _Read(NamedTuple):
    make: str
    model: list[str]  # word by word
    trims: set[str]
    sizes: set[str]  # of the engine
    engine: set[str]  # every other word in the last box


def numbers_written(messages: Iterable[str]) -> set[Decimal]:
    """Every number that may be a year or an engine size, however it is written.

    5.0, 5.0L and 5L are the same size. "08 Silverado" and "'10 Mustang" hold a year. A bare 10
    could be hours.
    """
    text = "\n".join(messages)
    years = [int(quoted or bare) for quoted, bare in _SHORT_YEAR.findall(text)]
    found = {Decimal(year + (2000 if year < 50 else 1900)) for year in years}
    return found | {Decimal(number) for number in re.findall(r"\d+(?:\.\d+)?", text)}


def _words(text: str) -> list[str]:
    return [word for part in text.casefold().split() if (word := re.sub(r"[\W_]", "", part))]


def _liters(engine: str) -> str:
    return re.sub(r"(?<![\w.])\d(?= ?l\b)", r"\g<0>.0", engine.casefold())  # 5L is 5.0L


@lru_cache(maxsize=4096)  # a quote is compared with every past job, line by line
def _read(car: Car) -> _Read:
    make = "".join(_words(car.make))
    make = _MAKES.get(make, make)
    engine = _liters(car.engine)
    model = _words(_SIZE.sub(" ", re.sub(r"(?<=[05]0)(?<!1500) ?hd\b", "", car.model.casefold())))
    if not make and len(model) > 1:
        make = _MAKES.get(model[0], model[0])
    for count in (2, 1):  # "Ford F-150" in the model box
        first = "".join(model[:count])
        if len(model) > count and _MAKES.get(first, first) == make:
            model = model[count:]
    if model and make and re.fullmatch(re.escape(make) + r"\d+", model[0]):
        model[0] = model[0].removeprefix(make)  # Mazda3
    rest = _words(_SIZE.sub(" ", engine))
    trims = {word for word in (*model[1:], *rest) if _TRIM.fullmatch(word)}
    model = model[:1] + [word for word in model[1:] if word not in trims]
    return _Read(make, model, trims, set(car.sizes()), {*rest} - trims)


def without(text: str, car: Car, instead: str = " ") -> str:
    """The text in lower case, without the year, make, model, trim and engine size of this car.

    Other words of the engine stay. In "Replace turbo" they are the work. `instead` takes the place
    of each word that goes.
    """
    text = text.casefold().replace("_", " ")
    said = _said(car)
    return said.sub(instead, text) if said else text


@lru_cache(maxsize=4096)
def _said(car: Car) -> re.Pattern[str] | None:
    """The ways to write this vehicle, or None if nothing is known of it."""
    make, model = car.make.casefold(), car.model.casefold()
    alike = [short for short, full in _MAKES.items() if full == "".join(_words(make))]
    engine = [word for word in _words(car.engine) if _CYLINDERS.fullmatch(word)]
    told = [make, *alike, *(_MAKES.get(word, "") for word in make.split())]
    told += [*model.split(), *_read(car).trims, *engine]
    names = "|".join(
        r"[\W_]?".join(re.findall(r"[^\W\d_]+|\d+", word))  # F-150 is also F150 and F 150
        for word in sorted(set(told) - _ALSO_PARTS, key=len, reverse=True)
        # A lone 3 or S also counts or measures something.
        if len(_words(word)) == 1 and len(word) > 1
    )
    found = [rf"{re.escape(size)} ?(?:l|lit(?:er|re)s?)?" for size in car.sizes()]
    found += [names] if names else []
    if car.year:
        found += [str(car.year)]
        found += [rf"'?{car.year % 100:02}(?=[\W_]+(?:{names})(?![^\W_]))"] if names else []
    pattern = "|".join(found)
    return re.compile(rf"(?<![^\W_])(?:{pattern})(?![^\W_])") if found else None


_NO_MAKE = (
    r"(?:for|on|in|at|to|of|off|an?|the|this|that|his|her|my|is|and|or|each|ea|per|less|more"
    r"|bucks|dollars|percent|hours?|hrs?)\b"
)


def places_named(text: str, car: Car) -> list[tuple[int, int]]:
    """Where a text in lower case names this vehicle with two words or more: "silverado 1500".

    A "1500" by itself may be a price, and so may the second one in "silverado 1500 1500".
    """
    runs: list[list[re.Match[str]]] = []
    for word in said.finditer(text) if (said := _said(car)) else ():
        run = runs[-1] if runs else []
        beside = run and text[run[-1].end() : word.start()] in (" ", "-", " '")
        if beside and word[0] not in [one[0] for one in run]:
            run.append(word)
        else:
            runs.append([word])
    spans = [(run[0].start(), run[-1].end()) for run in runs]
    if car.year:  # "16 dodge ram 2500": they may write another make than the quote
        starts = {start for start, _ in spans}
        short = re.compile(rf"(?<![\w.,$/-])'?{car.year % 100:02} (?!{_NO_MAKE})[a-z]+ ")
        spans += [one.span() for one in short.finditer(text) if one.end() in starts]
    names = [re.sub(r"[\d.]+ ?l(?:it(?:er|re)s?)?\b", "", text[slice(*span)]) for span in spans]
    return [span for span, name in zip(spans, names, strict=True) if re.search("[a-z]", name)]


def _longer(one: list[str], other: list[str]) -> bool:
    """Whether the second name only adds to the first, such as Transit and Transit Connect.

    A number that stands alone is the size of a truck or the class of a car: another model.
    """
    name = "".join(one)
    ends = ["".join(other[:count]) for count in range(1, len(other))]
    return name in ends and not any(word.isdigit() for word in other[ends.index(name) + 1 :])


def _agree(one: set[str], other: set[str]) -> bool:
    return one <= other or other <= one


def _same_engine(one: _Read, other: _Read) -> bool:
    """Whether the trim and engine can be the same. What only one side says is a gap."""
    if one.sizes and other.sizes:
        same = not one.sizes.isdisjoint(other.sizes)
        return same and _agree(one.trims, other.trims) and _agree(one.engine, other.engine)
    return _agree(*(car.trims | car.sizes | car.engine for car in (one, other)))


def compare(quote: Car, job: Car) -> Match:
    """What is unknown on one side is a gap, except the make and model: those must match."""
    ours, theirs = _read(quote), _read(job)
    if not (ours.make and ours.model and theirs.model) or ours.make != theirs.make:
        return "other"
    same = "".join(ours.model) == "".join(theirs.model)
    if not (same or _longer(ours.model, theirs.model) or _longer(theirs.model, ours.model)):
        return "other"
    if quote.year and job.year and quote.year != job.year:
        return "other_year"
    return "same" if same and _same_engine(ours, theirs) else "other_engine"


# These alone don't say which engine it is: a model often has two different V8s.
_LOOSE_ENGINE = {
    *("gas", "petrol", "gasoline", "diesel", "hybrid", "electric", "turbo", "turbocharged"),
    *("supercharged", "twin", "ecoboost", "hemi", "vortec", "engine", "motor", "cylinder", "cyl"),
    *("small", "big", "block", "inline", "flex", "fuel", "stock", "original", "oem"),
    *("not", "sure", "unknown", "known", "none", "na", "tbd", "idk"),
}


def knows_engine(car: Car) -> bool:
    """Whether its engine is named by a size or a code, and not only as a V8."""
    read = _read(car)
    loose = {word for word in read.engine if _CYLINDERS.fullmatch(word) or len(word) < 2}
    return bool(read.sizes or read.engine - loose - _LOOSE_ENGINE)


def same_model(one: Car, other: Car) -> bool:
    """Whether make, model and engine can be the same, whatever the year."""
    return compare(*(car.model_copy(update={"year": None}) for car in (one, other))) == "same"


def same_known_engine(one: Car, other: Car) -> bool:
    """The same make and model with the same engine, known on both, whatever the year.

    Only then does a part number for one fit the other. What only one side says of the engine is
    no gap here: a supercharged 6.2L takes other parts.
    """
    ours, theirs = _read(one), _read(other)
    return (
        knows_engine(one)
        and knows_engine(other)
        and same_model(one, other)
        and not (_names(ours, theirs) or _names(theirs, ours))
    )


def same_fields(one: Car | None, other: Car | None) -> bool:
    """Whether two ways to write a vehicle are the same one: "5.0" and "5.0L"."""
    if one is None or other is None:
        return one is other
    return one.year == other.year and _read(one) == _read(other)


def only_adds(old: Car, new: Car) -> bool:
    """Whether the second vehicle is the first with a gap filled in, or another way to write it.

    What is taken away counts as a change. Otherwise a 5.0L becomes a 5.2L in two steps.
    """
    ours, theirs = _read(old), _read(new)
    kept = ours.sizes <= theirs.sizes and ours.trims <= theirs.trims and not _names(ours, theirs)
    return compare(old, new) == "same" and kept and (not old.year or bool(new.year))


def adds_a_trim(old: Car, new: Car) -> bool:
    """Whether the second is the first with only a harmless trim added: "Mustang GT Premium"."""
    ours, theirs = _read(old), _read(new)
    same = old.year == new.year and ours._replace(trims=theirs.trims) == theirs
    return same and ours.trims < theirs.trims and theirs.trims - ours.trims <= _LOOKS


def differs(quote: Car, job: Car) -> str:
    """What to know about the past job's vehicle, such as "2014, not 2016". Empty if nothing."""
    ours, theirs = _read(quote), _read(job)
    match = compare(quote, job)
    if not (theirs.make and theirs.model):
        return "make or model not entered" if job.text() else "vehicle not entered"
    if not (ours.make and ours.model):
        return "make and model of this quote not known yet"
    if match == "other_year":
        return f"{job.year}, not {quote.year}"
    names = [car.model_copy(update={"year": None, "make": ""}).text() for car in (job, quote)]
    if match == "other_engine":
        return ", not ".join(names)
    if match == "other":
        if ours.make != theirs.make:
            names = [f"{car.make} {car.model}".strip() for car in (job, quote)]
        return ", not ".join(names)
    unsure = ["year"] if quote.year and not job.year else []
    if ours.sizes | ours.engine and not theirs.sizes | theirs.engine:
        unsure.append("engine")
    said = [" and ".join(unsure) + " not entered"] if unsure else []
    more = theirs.sizes - ours.sizes or _names(theirs, ours) or theirs.trims - ours.trims
    if more or (_names(ours, theirs) and "engine" not in unsure):
        said.append(f"{names[0]}, and this quote says {names[1]}")
    return "; ".join(said)


def _names(one: _Read, other: _Read) -> set[str]:
    """The words that only one side has for the engine, such as TDI. A size settles a V8."""
    words = one.engine - other.engine
    if one.sizes & other.sizes:
        words = {word for word in words if not _CYLINDERS.fullmatch(word)}
    return words
