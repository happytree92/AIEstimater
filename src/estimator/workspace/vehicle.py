"""Which vehicle a job is for. Compared by its fields, never by a label (docs/workspace.md)."""

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BeforeValidator, Field

from estimator.engine.preview import Record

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


# Four empty boxes are no vehicle.
type Entered = Annotated[
    Car | None, AfterValidator(lambda car: car if car and car.text() else None)
]

_MAKES = {"chevy": "chevrolet", "vw": "volkswagen", "mercedes": "mercedesbenz"}
_SIZE = re.compile(r"(?<![\d.])(\d\.\d)(?!\d)(?: ?l(?:it(?:er|re)s?)?\b)?")


def _letters(name: str) -> list[str]:
    return re.findall(r"[^\W_]", name.casefold())


def _make(car: Car) -> str:
    make = "".join(_letters(car.make))
    return _MAKES.get(make, make)


def _model(car: Car) -> tuple[str, str]:
    """The model's name, and the engine. An engine size in the model box is still the engine."""
    model, engine = car.model.casefold(), car.engine.casefold()
    engine = re.sub(r"(?<![\w.])\d(?= ?l\b)", r"\g<0>.0", engine)  # 5L is 5.0L
    return _SIZE.sub(" ", model), " ".join((*_SIZE.findall(model), engine))


def _beyond(name: str, longer: str) -> str | None:
    """What the longer name adds, such as LE for Camry LE. None if it is another name."""
    letters = _letters(name)
    end = r"(?!\d)" if letters[-1].isdigit() else r"(?![^\W\d_])"
    found = re.match(r"[\W_]*" + r"[\W_]*".join(letters) + end, longer)
    # A longer number is the size of the truck or the class of the car, never only a trim.
    numbers = [re.findall(r"\d{2,}", text) for text in (name, longer)]
    return longer[found.end() :] if found and numbers[0] == numbers[1] else None


def _same_engine(one: str, other: str) -> bool:
    """The same size, or no size on one side and nothing that speaks against the other."""
    sizes = [set(_SIZE.findall(text)) for text in (one, other)]
    if all(sizes):
        return not sizes[0].isdisjoint(sizes[1])
    words = [
        size | set(re.findall(r"[^\W_]+", _SIZE.sub(" ", text).replace("-", "")))
        for size, text in zip(sizes, (one, other), strict=True)
    ]
    return words[0] <= words[1] or words[1] <= words[0]


def _known(car: Car) -> bool:
    return bool(_make(car) and _letters(_model(car)[0]))


def compare(quote: Car, job: Car) -> Match:
    """What is unknown on one side is a gap, except the make and model: those must match."""
    if not (_known(quote) and _known(job)) or _make(quote) != _make(job):
        return "other"
    (model, engine), (job_model, job_engine) = _model(quote), _model(job)
    # One name may hold a trim that the other leaves out, or has in the engine box.
    if (trim := _beyond(model, job_model)) is not None:
        job_engine += " " + trim
    elif (trim := _beyond(job_model, model)) is not None:
        engine += " " + trim
    else:
        return "other"
    if quote.year and job.year and quote.year != job.year:
        return "other_year"
    return "same" if _same_engine(engine, job_engine) else "other_engine"


def differs(quote: Car, job: Car) -> str:
    """What is different about the past job, such as "2014, not 2016". Empty if it is the same."""
    match = compare(quote, job)
    if match == "same":
        return ""
    if not _known(job):
        return "vehicle not entered"
    if not _known(quote):
        return "make and model of this quote not known yet"
    if match == "other_year":
        return f"{job.year}, not {quote.year}"
    if match == "other_engine":
        theirs, ours = (car.model_copy(update={"year": None, "make": ""}) for car in (job, quote))
        return f"{theirs.text()}, not {ours.text()}"
    if _make(quote) == _make(job):
        return f"{job.model}, not {quote.model}"
    return f"{job.make} {job.model}, not {quote.make} {quote.model}"
