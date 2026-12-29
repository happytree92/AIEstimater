"""Which past job a suggested value may come from (ADR-0042). Pure: no database and no clock.

Code picks, never the AI. A missing value costs one question, and a value from another kind of
job can cost the shop money. So both sides must name the same work or part, word for word, and
anything unclear gets nothing.
"""

import re
from collections.abc import Callable, Collection, Sequence
from decimal import Decimal
from functools import cached_property, lru_cache
from typing import Any, NamedTuple

from estimator.engine.comparison import historical_hours
from estimator.engine.preview import CENT
from estimator.workspace.row_kinds import RATE
from estimator.workspace.terms import vocabulary
from estimator.workspace.vehicle import Car, compare, without


class PastJob(NamedTuple):
    """A job that was billed, with the rows of its invoice and what each one is."""

    label: str
    car: Car
    lines: list[dict[str, Any]]
    kinds: list[str]
    before_kinds: bool = False  # approved before the app asked what each row is
    title: str | None = None  # what names the work, if the label doesn't. LF-7 is only a number


class Likely(NamedTuple):
    hours: Decimal
    source: list[PastJob]  # one job that took exactly this long, or the two on either side
    agree: int  # how many similar jobs took exactly this long


class Charge(NamedTuple):
    price: Decimal | None  # for one. None if the records know the part, and no clear price
    job: PastJob
    line: dict[str, Any]  # the row that names the part
    car: Car | None  # that row's vehicle, if only the name says that it is the same part
    one_set: bool = False  # "Spark plugs" or "Engine oil", billed as one


class SameWork(NamedTuple):
    """The past jobs that did the work of a quote."""

    is_known: bool  # whether there is any, also one that is not clear enough to lend its hours
    newest: list[PastJob]  # one for each labor line that has a clear one


class Work(NamedTuple):
    """One thing that a text names, such as "front pads"."""

    words: frozenset[str]
    ends: frozenset[str]  # front, rear, or both
    sides: frozenset[str]  # left, right, or both
    several: bool  # "bearings", or left and right
    pads: frozenset[str]  # "pad", "rotor" or both, where `words` has "brake"


# --- Reading what a text names ------------------------------------------------------------

# Replacing something is the usual job, so these say nothing about which. "Rebuild", "adjust",
# "service" or "flush" is other work, and so is any word that is not here.
_USUAL = {
    *("a", "an", "the", "of", "for", "to", "in", "on", "my", "his", "her", "their", "this"),
    *("need", "needs", "want", "wants", "please", "do", "new", "side", "hour", "hours", "hr"),
    *("replace", "replaced", "replacing", "replacement", "install", "installed", "installing"),
    *("installation", "change", "job", "labor", "labour", "shop", "time", "hrs"),
    *("invoice", "estimate", "quote"),
}
_JUST_LABOR = re.compile(rf"\b(?:{RATE})")  # "Mechanic rate"
_REMOVE_AND_REPLACE = re.compile(
    r"\br ?(?:&|/|\+|and) ?r\b"
    r"|\bremoved? ?(?:&|/|\+|and) ?(?:replaced?|(?:re)?install(?:ed)?)\b"
)
_NUMBER_OF_JOB = re.compile(
    r"\b(?:job|invoice|estimate|quote|no\.?|#)[ #-]*\d+\b|#\d+\b|^\W*\d+(?!\w|\.\d)"
    r"|(?<=[^\W\d]) \d+\s*$"
)
_TIED = re.compile(r"\b(?:a/(?=c\b)|[a-z]-(?=[a-z]))")  # A/C and U-joint are one word
_GEARBOX = re.compile(r"[,(] *(?:manual|automatic) gearbox\b")  # after the work: about the car
_NEXT = re.compile(r"\s-+\s|\bw/|[,;:()\n&+\u2013\u2014]|[/.](?!\d)|\b(?:and|with|plus)\b")
_GRADE = re.compile(r"\b(\d{1,2}w)-?(\d{2,3})\b")  # 5W-30 is also 5W30
_WORD = re.compile(r"(?<!\S)[+-]\d+(?:\.\d+)?|\d+(?:[./]\d+)+|[^\W_]+")
_SPOTS = {
    **{"front": {"front"}, "frt": {"front"}, "rear": {"rear"}},
    **{word: {"left"} for word in ("left", "lh", "driver", "drivers")},
    **{word: {"right"} for word in ("right", "rh", "passenger", "passengers")},
    **{"lf": {"left", "front"}, "rf": {"right", "front"}},
    **{"lr": {"left", "rear"}, "rr": {"right", "rear"}},
}
_BRAKES = {"pad", "rotor"}  # and not the caliper, which is work of its own


def _singular(word: str) -> str:
    if len(word) < 4 or not word.endswith("s") or word.endswith(("ss", "us", "is")):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-2] if word.endswith(("ches", "shes", "sses", "xes")) else word[:-1]


def _work(text: str, usual: set[str]) -> Work:
    """The words of the text. Where it is on the car is kept apart."""
    text = _GRADE.sub(r"\1\2", text.replace("'", ""))
    said = [word for word in _WORD.findall(text) if word not in usual]
    spots = {spot for word in said for spot in _SPOTS.get(word, ())}
    named = [word for word in said if word not in _SPOTS]
    sides = frozenset(spots & {"left", "right"})
    several = len(sides) > 1 or any(word != _singular(word) for word in named)
    words = frozenset(map(_singular, named))
    if words & {*_BRAKES, "caliper"}:
        words -= {"brake"}  # they are always for the brakes
    return Work(words, frozenset(spots & {"front", "rear"}), sides, several, words & _BRAKES)


def _together(works: Sequence[Work]) -> Work:
    """The first work, with what the others add: "front pads and rear rotors" are brakes."""
    ends, sides, pads = (
        frozenset[str]().union(*(getattr(work, field) for work in works))
        for field in ("ends", "sides", "pads")
    )
    several = len(sides) > 1 or any(work.several for work in works)
    return works[0]._replace(ends=ends, sides=sides, several=several, pads=pads)


def _kept[T](read: Callable[[str, Car], T]) -> Callable[[str, Car], T]:
    """Each message reads the same rows again. Nobody may change the result. Long texts are rare."""
    known = lru_cache(maxsize=4096)(read)
    return lambda text, car: known(text, car) if len(text) <= 200 else read(text, car)


@_kept
def _works(text: str, car: Car) -> list[Work]:
    """Each work that the text names, in order. Empty if it says no more than "Labor"."""
    text = _REMOVE_AND_REPLACE.sub(" replace ", vocabulary(without(text, car)))
    text = _TIED.sub(lambda tied: tied[0][0], _JUST_LABOR.sub(" ", _GEARBOX.sub(",", text)))
    found: dict[frozenset[str], Work] = {}
    loose: list[Work] = []  # "front" in "front and rear brakes"
    for part in _NEXT.split(text):
        work = _work(part, _USUAL)
        words = frozenset("brake" if word in _BRAKES else word for word in work.words)
        # A brake job is for both wheels, however it is written. "Coil (8)" is several too.
        count = re.fullmatch(r"\s*(?:[2-9]|[1-9]\d)\s*", part)
        several = work.several or words == {"brake"} or bool(count)
        work = work._replace(words=words, several=several)
        if any(word.isalpha() and len(word) > 1 for word in words):  # "Job B" names nothing
            same = [found[words]] if words in found else []
            found[words] = _together([work, *same, *loose])
            loose = []
        else:
            loose.append(work)
    works = list(found.values())
    return [*works[:-1], _together([works[-1], *loose])] if works else []


def says_more(text: str, than: str, car: Car) -> bool:
    """Whether a text has any word or place on the car that the other one doesn't have."""
    more, known = (_work(vocabulary(without(said, car)), {*_USUAL, "and"}) for said in (text, than))
    return more.several > known.several or not (
        more.words | more.ends | more.sides <= known.words | known.ends | known.sides
    )


def same_request(one: str, other: str, car: Car) -> bool:
    """Whether two ways to write the work of a quote name the same: "Clutch", "Replace clutch"."""
    return _works(one, car) == _works(other, car)


def _joined(one: list[Work], other: list[Work], car: Car) -> list[Work]:
    """Everything that two texts name together.

    A shorter name for the same thing is no extra work: "Replace axle" beside "CV axle, LF".
    """
    works, named = [*one], {work.words for work in other}
    # The number or letter in "Clutch B" and the engine in "EcoBoost clutch" say nothing.
    noise = {*_WORD.findall(car.text().casefold())}
    for work in other:
        same = [old for old in works if old.words == work.words] or [
            old
            for old in works
            if old.words not in named and (old.words < work.words or old.words > work.words)
        ]
        if len(same) == 1:
            more = {w for w in same[0].words - work.words if w.isalpha() and len(w) > 1} - noise
            words = same[0].words if more else work.words
            works[works.index(same[0])] = _together([*same, work])._replace(words=words)
        elif not same or any(old.words < work.words for old in same):
            works.append(work)
    return works


def _placed(work: Work, *hints: Sequence[Work]) -> Work:
    """The work with its place on the car, from the first of these texts that tells it."""
    for known in hints:
        same = [other for other in known if other.words == work.words]
        if not work.ends:
            ends = frozenset[str]().union(*(other.ends for other in same or known))
            work = work._replace(ends=ends)
        if not work.sides:
            # "Wheel bearing" under "Front wheel bearings" was for both.
            sides = _together([work, *same])
            work = work._replace(sides=sides.sides, several=sides.several)
    return work


# --- Comparing two of them ----------------------------------------------------------------


def _same_work(ours: Sequence[Work], theirs: Sequence[Work]) -> bool:
    """Both name the same works, in any order, at the same end of the car, and as much of them."""
    return 0 < len(ours) == len(theirs) and all(
        any(_as_much(work, other) for other in theirs) for work in ours
    )


def _as_much(ours: Work, theirs: Work) -> bool:
    """Not one for several, one side for both, or only the pads for pads and rotors."""
    return (
        (ours.words, ours.ends, ours.several) == (theirs.words, theirs.ends, theirs.several)
        and (not ours.pads or not theirs.pads or ours.pads == theirs.pads)
        and (not ours.several or (len(ours.sides) == 1) == (len(theirs.sides) == 1))
    )


def _counts(line: dict[str, Any]) -> bool:
    """A row that was free, or that took something back, says nothing."""
    return Decimal(line["quantity"]) > 0 and Decimal(line["amount"]) > 0


def _same_model(vehicle: Car, jobs: Sequence[PastJob]) -> list[PastJob]:
    """Jobs on the same make and model, the closest first: same, other year, other engine."""
    order = ("same", "other_year", "other_engine", "other")
    ranked = [(order.index(compare(vehicle, job.car)), job) for job in jobs]
    near = [row for row in ranked if row[0] < order.index("other")]
    return [job for _, job in sorted(near, key=lambda row: row[0])]


def _same_engine(vehicle: Car, job: Car) -> bool:
    """Whether they can have the same engine and trim, whatever the year."""
    return compare(vehicle.model_copy(update={"year": None}), job) == "same"


def _torn(vehicle: Car, jobs: Sequence[PastJob]) -> bool:
    """Whether the engine of the quote is not known, and these jobs were on different ones."""
    known = vehicle.engine or vehicle.sizes()
    cars = {job.car for job in jobs}
    return not known and any(not _same_engine(one, other) for one in cars for other in cars)


# --- Hours --------------------------------------------------------------------------------


type Lender = tuple[PastJob, list[Work], Decimal]  # a job, what its labor was for, and its hours


def _title(job: PastJob) -> str:
    return job.label if job.title is None else job.title


def _labor(job: PastJob) -> tuple[list[Work], Decimal] | None:
    """What the labor of a job was for, and its hours. Only a job with one labor row lends them.

    That row was for everything that the title and the row name together. With several rows,
    nobody knows which of them holds what.
    """
    rows = list(zip(job.lines, job.kinds, strict=True))
    billed = [line for line, kind in rows if kind == "hours"]
    if len(billed) != 1 or not _counts(line := billed[0]):
        return None
    title = _works(_NUMBER_OF_JOB.sub(" ", _title(job).casefold().replace("_", " ")), job.car)
    # An item such as "Diagnostic labor" says as much as the description beside it.
    item = "" if part_number(line) else str(line.get("item", ""))
    row = _joined(_works(item, job.car), _works(line["description"], job.car), job.car)
    named = _joined(title, row, job.car)
    words = {work.words for work in named}
    parts = [
        work._replace(several=work.several or Decimal(line["quantity"]) > 1)
        for line, kind in rows
        if kind == "part"
        for work in _works(line["description"], job.car)
        if work.words in words
    ]
    works = [
        _placed(work, title, [part for part in parts if part.words == work.words]) for work in named
    ]
    return works, Decimal(line["quantity"])


def likely_hours(
    lines: Sequence[str], work: str, vehicle: Car, jobs: Sequence[PastJob]
) -> list[Likely | None]:
    """The likely hours for each labor line of a quote. `jobs` come with the newest first.

    A line that only says "Labor" is for the work of the quote. The hours of one past job go on
    one line, so all labor lines are needed here, also those that have their hours already.
    """
    left = _with_hours(vehicle, jobs)
    whole = _works(work, vehicle)
    found: list[Likely | None] = []
    for line in lines:
        ours = _named(line, whole, vehicle)
        same = [row for row in left if _same_work(ours, row[1])]
        gone = {id(row) for row in same}  # there can be thousands
        left = [row for row in left if id(row) not in gone]
        taken = _closest(ours, vehicle, same)
        unclear = not taken or _torn(vehicle, [job for job, _, _ in taken])
        found.append(None if unclear else _middle([(job, hours) for job, _, hours in taken]))
    return found


def _with_hours(vehicle: Car, jobs: Sequence[PastJob]) -> list[Lender]:
    if isinstance(jobs, PastJobs):
        return jobs.lenders(vehicle)
    return [(job, *labor) for job in _same_model(vehicle, jobs) if (labor := _labor(job))]


def _named(line: str, whole: list[Work], vehicle: Car) -> list[Work]:
    """The works of a labor line, or those of the quote if it only says "Labor"."""
    return [_placed(own, whole) for own in _works(line, vehicle)] or whole


def _closest(ours: Sequence[Work], vehicle: Car, same: list[Lender]) -> list[Lender]:
    """Another engine counts only if there is no other job, and so does the other side."""
    any_year = vehicle.model_copy(update={"year": None})
    taken = [row for row in same if compare(any_year, row[0].car) == "same"] or same
    sides = _sides(ours)
    return [row for row in taken if _sides(row[1]) == sides] or taken


def _sides(works: Sequence[Work]) -> frozenset[str]:
    return frozenset[str]().union(*(work.sides for work in works))


def same_work(lines: Sequence[str], work: str, vehicle: Car, jobs: Sequence[PastJob]) -> SameWork:
    """The past jobs that count as similar for hours. `jobs` come with the newest first.

    `lines` are the labor lines of the quote. Without one, the work of the quote counts.
    One reply asks several times about the same quote, so `PastJobs` keeps the answer.
    """
    if not isinstance(jobs, PastJobs):
        return _same_work_as(lines, work, vehicle, jobs)
    about = (tuple(lines), work, vehicle)
    if about not in jobs.alike:
        jobs.alike[about] = _same_work_as(lines, work, vehicle, jobs)
    return jobs.alike[about]


def _same_work_as(
    lines: Sequence[str], work: str, vehicle: Car, jobs: Sequence[PastJob]
) -> SameWork:
    lenders, whole = _with_hours(vehicle, jobs), _works(work, vehicle)
    near: list[list[Work]] | None = None  # read only if no job lends its hours
    is_known, newest = False, list[PastJob]()
    for line in lines or [""]:
        ours = _named(line, whole, vehicle)
        same = _closest(ours, vehicle, [row for row in lenders if _same_work(ours, row[1])])
        taken = [job for job, _, _ in same]
        is_known = is_known or bool(taken)
        if not is_known:
            if near is None:
                near = [_named_works(job) for job in _same_model(vehicle, jobs)]
            is_known = any(_overlap(ours, theirs) for theirs in near)
        if not _torn(vehicle, taken):
            similar = {id(job) for job in taken}
            newest += [next(job for job in jobs if id(job) in similar)] if similar else []
    return SameWork(is_known, newest)


def _named_works(job: PastJob) -> list[Work]:
    """Each work that the title or a labor row of a job names, alone."""
    title = _NUMBER_OF_JOB.sub(" ", _title(job).casefold().replace("_", " "))
    rows = zip(job.lines, job.kinds, strict=True)
    texts = [title, *(line["description"] for line, kind in rows if kind == "hours")]
    return [work for text in texts for work in _works(text, job.car)]


def _overlap(ours: Sequence[Work], theirs: Sequence[Work]) -> bool:
    """Whether both name one work, however much either says about it."""
    return any(
        one.words and other.words and (one.words <= other.words or other.words <= one.words)
        for one in ours
        for other in theirs
    )


def _middle(taken: Sequence[tuple[PastJob, Decimal]]) -> Likely | None:
    """The middle of what the jobs took, so one odd job changes little."""
    every = [hours for _, hours in taken]
    middle = every[0]
    if len(every) > 1:
        stats = historical_hours([[hours] for hours in every])
        if stats is None:
            return None  # with more decimals than a quote can hold
        middle = stats.hours
    beside = {max(h for h in every if h <= middle), min(h for h in every if h >= middle)}
    source = [taken[every.index(one)][0] for one in sorted(beside)]
    return Likely(middle, source, every.count(middle))


# --- Prices -------------------------------------------------------------------------------

_BROUGHT = re.compile(
    r"\b(?:customer|client|owner)\b.*\b(?:suppl\w+|provided|brought|own)\b"
    r"|\b(?:supplied|provided|brought) by\b"
)
_YEAR = re.compile(r"\d{1,4}|(?:19|20)\d\d-(?:19|20)\d\d")  # also 2011-2017
_YEARS = re.compile(r"\b((?:19|20)\d\d-(?:19|20)\d\d)\b")
_AROUND = "()[],.;:#"  # what can stand next to a part number
_CODE = re.compile(r"(?=.*\d)\S+")
_SIZE = re.compile(r"\d{1,2}w-?\d{2,3}|\d\.\dl")  # 5W-30 oil, a 5.0L engine
_COUNT = re.compile(r"^\s*(?:\d{1,2}(?: ?x)?|\(\d{1,2}\)|qty \d{1,2})\s+")  # "8 spark plugs"
_LABEL = re.compile(r"\b(?:part (?:no|number|(?=#))|p/n|pn)[\s:.#]+(?=\S*\d)")  # "P/N BP-501"
# "For my F-150", with the vehicle as \0. "Gasket for F-150 water pump" is for the pump.
_FOR_CAR = re.compile(r"\bfor\s+(?:(?:a|an|the|my)\s+)?\0\W*$")
_FOR_IT = re.compile(r"\bfor\s+(?:(?:a|an|the|my)\s+)?#")  # "clips for BP-501", with that as "#"
_SMALL = {"a", "an", "the", "of", "and"}
type Row = tuple[PastJob, dict[str, Any]]


def part_number(line: dict[str, Any]) -> str:
    """The item name when it looks like a catalogue code, such as QVX-30110."""
    item = str(line.get("item", "")).strip()
    return item.casefold() if _CODE.fullmatch(item) else ""


@_kept
def _part(text: str, car: Car) -> Work:
    """A part by its name. Left and right count as words, because they are two parts."""
    part = _work(without(text, car), {*_SMALL, "for"})
    return part._replace(words=part.words | part.sides)


def part_numbers(item: str, car: Car | None = None) -> set[str]:
    """What can be a part number in this text. A short number without a letter can be a year.

    A count, a size and the words of this vehicle, such as F-150, are none.
    """
    text = _COUNT.sub("", item.casefold())
    words = {word.strip(_AROUND) for word in _LABEL.sub(" ", text).split()}
    return {
        word
        for word in words
        if part_number({"item": word})
        and not (_YEAR.fullmatch(word) or _SIZE.fullmatch(word))
        and (car is None or without(word, car).strip())
    }


def own_numbers(*cells: str) -> set[str]:
    """The part numbers in columns that are for one. There a number is surely the part's own."""
    return {number for cell in cells if len(cell.split()) == 1 for number in part_numbers(cell)}


def _beside(text: str, numbers: Collection[str]) -> str:
    """What the text says besides these part numbers. Each of them leaves a "#"."""
    words = _LABEL.sub(" ", text.casefold()).split()
    return " ".join("#" if word.strip(_AROUND) in numbers else word for word in words)


def _pairs(text: str) -> set[tuple[str, str]]:
    """Each word of the text with the one before it. Plural or not is the same there."""
    words = [word.strip(_AROUND) for word in text.split()]
    return set(zip(["", *map(_singular, words)], words, strict=False))


def same_size(one: str, other: str) -> bool:
    """Whether the second text, if it names oil grades, engine sizes or years, has the first's."""
    for shape in (_GRADE, _YEARS, re.compile(r"\b(\d\.\d) ?l\b")):
        ours, theirs = (set(shape.findall(text.casefold())) for text in (one, other))
        if theirs and not ours <= theirs:
            return False
    return True


def same_part(item: str, code: str, name: str, *also: str, car: Car | None = None) -> bool:
    """Whether this number in a text is the part's own. `also` can hold others of the same part.

    "Pad clips, fits BP-501" has it too, and no list holds every way to say that. So it counts only
    if the name on record has every other word of the text, also "for". The number of another part
    has to be there after the same word: "PB-90 bearing, replaces PB-76" is not PB-76, which
    replaces PB-90. A count before the text and the quote's own vehicle say nothing about the part.
    """
    own, car = own_numbers(code, *also), car or Car()
    said, known = _beside(_COUNT.sub("", item.casefold()), own), _beside(name, own)
    mentioned = {number for _, number in _pairs(said) & _pairs(known)}
    if (
        code.strip().casefold() not in part_numbers(item)
        or part_numbers(item, car) - own - mentioned
        or not same_size(item, name)
        or _FOR_IT.search(said)
    ):
        return False
    return _has_all(known, said, car)


def _has_all(name: str, said: str, car: Car) -> bool:
    """Whether the name on record has every word that was said, except those of the vehicle."""
    said = _FOR_CAR.sub(" ", without(said, car, "\0"))
    ours, theirs = _work(said, _SMALL), _work(name, _SMALL)
    return ours.words | ours.ends | ours.sides <= theirs.words | theirs.ends | theirs.sides


def same_pick(item: str, name: str, own: Collection[str], car: Car) -> bool:
    """Whether a line can be the part that the AI picked for it. `own` are that part's numbers.

    Without a number in the line, the pick stands. "H11 headlight bulb" for "Headlight bulb H11" has
    one that is not a part number. The words before it on record tell. The line needs all of them:
    "Pilot bearing PB-76" doesn't say "replaces", as the part does that replaces PB-76.
    """
    numbers = part_numbers(item, car)
    if not same_size(item, name):
        return False
    if not numbers.isdisjoint(own):
        return any(same_part(item, number, name, *own, car=car) for number in own)
    said, known = _beside(_COUNT.sub("", item.casefold()), ()), _beside(name, own)
    words = known.split()
    mentioned = {
        word.strip(_AROUND)
        for place, word in enumerate(words)
        if word.strip(_AROUND) in numbers and _has_all(said, " ".join(words[:place]), car)
    }
    return not numbers or (numbers <= mentioned and _has_all(known, said, car))


def same_name(one: str, other: str, own: Collection[str]) -> bool:
    """Whether two names for a part that surely has these numbers don't disagree entirely."""
    ours, theirs = (_part(_beside(name, own), Car()).words for name in (one, other))
    return same_size(one, other) and (not ours or not theirs or bool(ours & theirs))


def row_name(line: dict[str, Any]) -> str:
    """What the row calls the part. Empty if it only repeats the part number."""
    name = str(line["description"])
    own = own_numbers(str(line.get("item", "")))
    return "" if {word.strip(_AROUND) for word in name.casefold().split()} <= own else name


class PastJobs(tuple[PastJob, ...]):
    """Past jobs whose rows are read once, for all lines of a quote. There can be thousands."""

    @cached_property
    def numbered(self) -> list[list[str]]:
        """The part number of each row of each job. Empty if it has none, or is no part."""
        return [
            [
                # Jobs approved before rows had kinds have only "unknown". The number is enough.
                part_number(line)
                if kind in ("part", "material") or (kind == "unknown" and job.before_kinds)
                else ""
                for line, kind in zip(job.lines, job.kinds, strict=True)
            ]
            for job in self
        ]

    @cached_property
    def named(self) -> dict[int, list[Work]]:
        """What each row of a job calls its part, by the id of the job."""
        return {
            id(job): [_part(line["description"], job.car) for line in job.lines] for job in self
        }

    @cached_property
    def _texts(self) -> list[str]:
        """Everything that the rows of each job say, to search them all at once."""
        return [
            "\n".join(
                f"{line.get('item', '')} {line['description']}" for line in job.lines
            ).casefold()
            for job in self
        ]

    def mentions(self, number: str) -> list[Row]:
        """The rows with this part number in any column, whatever else they say. The newest first.

        It may be the part's own number, or that of the part it goes with. So this can raise a
        doubt, and never finds a price.
        """
        return [
            (job, line)
            for job, text in zip(self, self._texts, strict=True)
            if number in text
            for line, kind in zip(job.lines, job.kinds, strict=True)
            if kind in ("part", "material", "unknown")
            and number in part_numbers(f"{line.get('item', '')} {line['description']}")
        ]

    @cached_property
    def charges(self) -> dict[tuple[str, str, Car, frozenset[str]], Charge | None]:
        """What `last_charge` found. One reply asks for the same part several times."""
        return {}

    @cached_property
    def _lenders(self) -> dict[Car, list[Lender]]:
        return {}

    @cached_property
    def alike(self) -> dict[tuple[tuple[str, ...], str, Car], SameWork]:
        """The answers of `same_work`."""
        return {}

    def lenders(self, vehicle: Car) -> list[Lender]:
        """The jobs on this model that can lend hours. One reply asks for them several times."""
        if vehicle not in self._lenders:
            self._lenders[vehicle] = _with_hours(vehicle, tuple(self))
        return self._lenders[vehicle]


def _with_number(numbers: Collection[str], jobs: PastJobs) -> list[Row]:
    wanted = set(numbers) - {""}
    return [
        (job, line)
        for job, codes in zip(jobs, jobs.numbered, strict=True)
        if not wanted.isdisjoint(codes)
        for line, code in zip(job.lines, codes, strict=True)
        if code in wanted
    ]


def _with_name(item: str, work: str, vehicle: Car, jobs: PastJobs) -> list[Row]:
    """The rows for this part by name, on the same model and engine, the closest year first."""
    ours = _part(item, vehicle)
    if not any(word.isalpha() for word in ours.words):
        return []
    found: list[Row] = []
    for job in _same_model(vehicle, jobs):
        if not _same_engine(vehicle, job.car):
            continue
        for line, kind, theirs in zip(job.lines, job.kinds, jobs.named[id(job)], strict=True):
            if theirs.words != ours.words or kind not in ("part", "material"):
                continue
            mine = ours
            if kind == "part":  # a fluid is the same at both ends
                mine = _placed(ours, _works(work, vehicle))
                theirs = _placed(theirs, _works(_title(job), job.car))
            if mine.ends == theirs.ends:
                found.append((job, line))
    return [] if _torn(vehicle, [job for job, _ in found]) else found


def was_charged(line: dict[str, Any]) -> bool:
    """A free part, or one that the customer brought, says nothing about its price."""
    said = f"{line.get('item', '')} {line['description']}".casefold()
    return _counts(line) and not _BROUGHT.search(said)


def last_charge(
    item: str, work: str, vehicle: Car, jobs: Sequence[PastJob], own: Collection[str] = ()
) -> Charge | None:
    """What the shop last charged for one of this part. `jobs` come with the newest first.

    The part number decides, whatever the vehicle: one of `own`, which are surely the part's, or one
    in the item that `same_part` takes for its own. Without one, the name has to be the same on the
    same model and engine, and the closest year counts. Then the number on that row finds the
    newest charge. If that has another name, nobody knows which part it was, and an older price
    would look right and be out of date.
    """
    jobs = jobs if isinstance(jobs, PastJobs) else PastJobs(jobs)
    key = item, work, vehicle, frozenset(own)
    if key not in jobs.charges:
        jobs.charges[key] = _last_charge(item, work, vehicle, jobs, own)
    return jobs.charges[key]


def _last_charge(
    item: str, work: str, vehicle: Car, jobs: PastJobs, own: Collection[str]
) -> Charge | None:
    known, car = own or part_numbers(item), None
    mine: set[str] = set()

    def fits(line: dict[str, Any], sure: Collection[str]) -> bool:
        name = row_name(line)
        if sure:
            return same_name(item, name, sure)
        return same_part(item, part_number(line), name, car=vehicle)

    if not own:
        # "PB-90, replaces PB-76" has two. The newest row of its own number has every word.
        newest = [_with_number({number}, jobs)[:1] for number in known]
        mine = {part_number(line) for rows in newest for _, line in rows if fits(line, own)}
        known = mine if len(mine) == 1 else known
    rows = _with_number(known, jobs)
    doubt = bool(rows) and (len(mine) > 1 or not fits(rows[0][1], own))
    if doubt or not rows:
        if own:
            return None
        rows = _with_name(item, work, vehicle, jobs)
        rows = [row for row in rows if was_charged(row[1])] or rows
        numbers = {part_number(line) for job, line in rows if job is rows[0][0]}
        if len(numbers) != 1 or (doubt and not numbers.isdisjoint({"", *known})):
            return None  # none, two parts of one job, or the one that is in doubt
        car = rows[0][0].car
    named = rows[0]
    code = part_number(named[1])
    if code and not _SIZE.fullmatch(code):
        rows = _with_number(part_numbers(code), jobs)
    charged = [row for row in rows if was_charged(row[1])]
    if not charged:
        return Charge(None, *named, car)
    job = charged[0][0]
    sold = [row for one, row in charged if one is job]
    sure = own or ({code} if car else ())
    if code and not all(
        fits(row, sure) and same_name(row_name(named[1]), row_name(row), {code})
        for row in (rows[0][1], *sold)
    ):
        return Charge(None, *named, car)
    ones = [row for row in sold if Decimal(row["quantity"]) == 1]
    plural = any(_part(row["description"], job.car).several for row in ones)
    if plural and car and not _part(item, vehicle).several:
        return None  # "Spark plug" is one of them
    # "Engine oil" billed as one is all of the oil, not a quart. Unsorted rows could be oil.
    kinds = {job.kinds[job.lines.index(row)] for row in ones}
    # So may be a row with only a part number.
    unnamed = not all(map(row_name, ones))
    one_set = plural or unnamed or bool(kinds & {"material", "unknown"})
    each = {Decimal(row["amount"]) / Decimal(row["quantity"]) for row in sold}
    price = each.pop()
    # An older price would look right and be out of date.
    unclear = any(row.get("unclear") for row in sold)
    clear = not each and not unclear and price == price.quantize(CENT)
    return Charge(price.quantize(CENT) if clear else None, job, named[1], car, one_set)
