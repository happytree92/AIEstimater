"""Which vehicle a job is for. Compared by its fields, never by a label (docs/workspace.md)."""

import re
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
        return _SIZE.findall(f"{self.model} {self.engine}".casefold())


# Four empty boxes are no vehicle.
type Entered = Annotated[
    Car | None, AfterValidator(lambda car: car if car and car.text() else None)
]

_MAKES = {"chevy": "chevrolet", "vw": "volkswagen", "mercedes": "mercedesbenz"}
_SIZE = re.compile(r"(?<![\d.])(\d\.\d)(?!\d)(?: ?l(?:it(?:er|re)s?)?\b)?")
# Trims that people write behind the model. "Sport" and "S" also name other models.
_TRIM = re.compile(
    "base|se|sel|le|xle|xse|lx|ex|exl|limited|touring|premium|platinum|xl|xlt|lariat|lt|ls|ltz"
    "|slt|sle|laramie|denali|gt|z71|4x4|[24a]wd"
)


class _Read(NamedTuple):
    make: str
    model: list[str]  # word by word
    trims: set[str]
    sizes: set[str]  # of the engine
    engine: set[str]  # every other word in the last box


def _words(text: str) -> list[str]:
    return [word for part in text.casefold().split() if (word := re.sub(r"[\W_]", "", part))]


def _read(car: Car) -> _Read:
    make = "".join(_words(car.make))
    make = _MAKES.get(make, make)
    engine = re.sub(r"(?<![\w.])\d(?= ?l\b)", r"\g<0>.0", car.engine.casefold())  # 5L is 5.0L
    sizes = set(_SIZE.findall(f"{car.model.casefold()} {engine}"))
    model = _words(_SIZE.sub(" ", car.model.casefold()))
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
    return _Read(make, model, trims, sizes, {*rest} - trims)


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
    unsure = [] if job.year or not quote.year else ["year not entered"]
    # An engine of the same size needs no other word.
    engine = theirs.sizes - ours.sizes or (not ours.sizes and theirs.engine - ours.engine)
    if theirs.trims - ours.trims or engine:
        unsure.append(f"{names[0]}, and this quote says {names[1]}")
    return "; ".join(unsure)
