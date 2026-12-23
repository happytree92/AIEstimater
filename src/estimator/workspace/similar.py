"""Which past job a suggested value may come from (ADR-0042). Pure: no database and no clock.

Code picks, never the AI. A missing value costs one question, and a value from another kind of
job can cost the shop money. So both sides must name the same work or part, word for word, and
anything unclear gets nothing.
"""

import re
from collections.abc import Sequence
from decimal import Decimal
from typing import Any, NamedTuple

from estimator.engine.comparison import historical_hours
from estimator.engine.preview import CENT
from estimator.workspace.terms import vocabulary
from estimator.workspace.vehicle import Car, compare, without


class PastJob(NamedTuple):
    """An approved job, with the rows of its invoice and what the owner said each one is."""

    label: str
    car: Car
    lines: list[dict[str, Any]]
    kinds: list[str]


class Likely(NamedTuple):
    hours: Decimal
    source: list[PastJob]  # one job that took exactly this long, or the two on either side
    agree: int  # how many similar jobs took exactly this long


class Charge(NamedTuple):
    price: Decimal | None  # for one. None if the records know the part, and no clear price
    job: PastJob
    line: dict[str, Any]  # the row that names the part
    car: Car | None  # that row's vehicle, if only the name says that it is the same part


class Work(NamedTuple):
    """One thing that a text names, such as "front pads"."""

    words: frozenset[str]
    ends: frozenset[str]  # front, rear, or both
    sides: frozenset[str]  # left, right, or both
    several: bool  # "bearings", or left and right

    @property
    def one_side(self) -> bool:
        return len(self.sides) == 1


# --- Reading what a text names ------------------------------------------------------------

# Replacing something is the usual job, so these say nothing about which. "Rebuild", "adjust",
# "service" or "flush" is other work, and so is any word that is not here.
_USUAL = {
    *("a", "an", "the", "of", "for", "to", "in", "on", "my", "his", "her", "their", "this"),
    *("need", "needs", "want", "wants", "please", "do", "new", "side", "hour", "hours", "hr"),
    *("replace", "replaced", "replacing", "replacement", "install", "installed", "installing"),
    *("installation", "change", "swap", "job", "work", "labor", "labour", "shop", "time", "hrs"),
    *("invoice", "estimate", "quote"),
}
_REMOVE_AND_REPLACE = re.compile(
    r"\br ?(?:&|/|\+|and) ?r\b"
    r"|\bremoved? ?(?:&|/|\+|and) ?(?:replaced?|(?:re)?install(?:ed)?)\b"
)
_NUMBER_OF_JOB = re.compile(r"\b(?:job|invoice|estimate|quote|no\.?|#)[ #-]*\d+\b|#\d+\b")
_NEXT = re.compile(r"\bw/|[,;:()\n&+\u2013\u2014]|[/.](?!\d)|\s-+\s|\b(?:and|with|plus)\b")
_WORD = re.compile(r"(?<!\S)[+-]\d+(?:\.\d+)?|\d+(?:[./]\d+)+|[^\W_]+")
_SPOTS = {
    **{"front": {"front"}, "frt": {"front"}, "rear": {"rear"}},
    **{word: {"left"} for word in ("left", "lh", "driver", "drivers")},
    **{word: {"right"} for word in ("right", "rh", "passenger", "passengers")},
    **{"lf": {"left", "front"}, "rf": {"right", "front"}},
    **{"lr": {"left", "rear"}, "rr": {"right", "rear"}},
}
_BRAKES = {"pad", "rotor", "caliper"}


def _singular(word: str) -> str:
    if len(word) < 4 or not word.endswith("s") or word.endswith(("ss", "us", "is")):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-2] if word.endswith(("ches", "shes", "sses", "xes")) else word[:-1]


def _work(text: str, usual: set[str]) -> Work:
    """The words of the text. Where it is on the car is kept apart."""
    said = [word for word in _WORD.findall(text.replace("'", "")) if word not in usual]
    spots = {spot for word in said for spot in _SPOTS.get(word, ())}
    named = [word for word in said if word not in _SPOTS]
    sides = frozenset(spots & {"left", "right"})
    several = len(sides) > 1 or any(word != _singular(word) for word in named)
    words = frozenset(map(_singular, named))
    return Work(words, frozenset(spots & {"front", "rear"}), sides, several)


def _together(works: Sequence[Work]) -> Work:
    """The same thing, named more than once: "front pads and rear rotors" are brakes."""
    ends = frozenset[str]().union(*(work.ends for work in works))
    sides = frozenset[str]().union(*(work.sides for work in works))
    several = len(sides) > 1 or any(work.several for work in works)
    return works[0]._replace(ends=ends, sides=sides, several=several)


def _works(text: str, car: Car) -> list[Work]:
    """Each work that the text names, in order. Empty if it says no more than "Labor"."""
    text = _REMOVE_AND_REPLACE.sub(" replace ", vocabulary(without(text, car)))
    found: dict[frozenset[str], Work] = {}
    loose: list[Work] = []  # "front" in "front and rear brakes"
    for part in _NEXT.split(text):
        work = _work(part, _USUAL)
        words = frozenset("brake" if word in _BRAKES else word for word in work.words)
        if not any(word.isalpha() for word in words):
            loose.append(work)
        elif found and words & {"manual", "automatic"}:
            continue  # "clutch, manual transmission" tells about the car
        else:
            same = [found[words]] if words in found else []
            found[words] = _together([work._replace(words=words), *same, *loose])
            loose = []
    works = list(found.values())
    return [*works[:-1], _together([works[-1], *loose])] if works else []


def _placed(work: Work, *hints: Sequence[Work]) -> Work:
    """The work with its end of the car, from the first of these texts that tells it."""
    for known in hints:
        if not work.ends:
            same = [other for other in known if other.words == work.words]
            ends = frozenset[str]().union(*(other.ends for other in same or known))
            work = work._replace(ends=ends)
    return work


# --- Comparing two of them ----------------------------------------------------------------


def _fits(ours: Work, theirs: Work) -> bool:
    """The same words, and not the other end of the car, or one side against both."""
    if ours.words != theirs.words:
        return False
    # "Front" may be a job that says no end. "Front and rear" is more than such a job.
    if ours.ends != theirs.ends and ours.ends and (theirs.ends or len(ours.ends) > 1):
        return False
    if ours.one_side != theirs.one_side:
        return not (theirs if ours.one_side else ours).several
    return True


def _same_work(ours: Sequence[Work], theirs: Sequence[Work]) -> bool:
    """The first work named is the same, and the past job did everything else that we name.

    What it did besides doesn't matter: an alternator job often has a belt.
    """
    if not ours or not theirs or not _fits(ours[0], theirs[0]):
        return False
    return all(any(_fits(work, other) for other in theirs) for work in ours[1:])


def _unclear(ours: Work, theirs: Sequence[Work]) -> bool:
    """Nobody said front or rear, and the records have more than one answer."""
    return not ours.ends and len({work.ends for work in theirs if work.ends}) > 1


def _same_model(vehicle: Car, jobs: Sequence[PastJob]) -> list[PastJob]:
    """Jobs on the same make and model, the closest first: same, other year, other engine."""
    order = ("same", "other_year", "other_engine", "other")
    ranked = [(order.index(compare(vehicle, job.car)), job) for job in jobs]
    near = [row for row in ranked if row[0] < order.index("other")]
    return [job for _, job in sorted(near, key=lambda row: row[0])]


# --- Hours --------------------------------------------------------------------------------


def _labor(job: PastJob) -> list[tuple[list[Work], Decimal]]:
    """What each labor row was for, and its hours.

    A row that only says "Labor" was for the one work in the title. If the title names none, as
    "Invoice 1042", it was for the most expensive part.
    """
    rows = list(zip(job.lines, job.kinds, strict=True))
    parts = [line for line, kind in rows if kind == "part"]
    title = _works(_NUMBER_OF_JOB.sub(" ", job.label.casefold().replace("_", " ")), job.car)
    whole = title if len(title) == 1 else []
    if not title and parts:
        dearest = max(parts, key=lambda line: Decimal(line["amount"]))
        whole = _works(dearest["description"], job.car)[:1]
    fitted = [work for line in parts for work in _works(line["description"], job.car)]

    def placed(works: Sequence[Work]) -> list[Work]:
        return [
            _placed(work, title, [part for part in fitted if part.words == work.words])
            for work in works
        ]

    billed = [(line, Decimal(line["quantity"])) for line, kind in rows if kind == "hours"]
    if not billed:
        return [(placed(whole), Decimal(0))]  # no hours to give, and still a similar job
    return [(placed(_named_by(line, job.car) or whole), hours) for line, hours in billed]


def _named_by(line: dict[str, Any], car: Car) -> list[Work]:
    """The work in a labor row: its description, or else an item name like "Labor:Brakes"."""
    item = "" if part_number(line) else str(line.get("item", ""))
    return _works(line["description"], car) or _works(item, car)


def similar_jobs(work: str, vehicle: Car, jobs: Sequence[PastJob]) -> list[PastJob]:
    """The past jobs for the same work on the same model, the closest vehicle first."""
    ours = _works(work, vehicle)
    return [
        job
        for job in _same_model(vehicle, jobs)
        if any(_same_work(ours, theirs) for theirs, _ in _labor(job))
    ]


def likely_hours(
    lines: Sequence[str], work: str, vehicle: Car, jobs: Sequence[PastJob]
) -> list[Likely | None]:
    """The likely hours for each labor line of a quote. `jobs` come with the newest first.

    A line that only says "Labor" is for the work of the quote. The hours of one past row go on
    one line, so all labor lines are needed here, also those that have their hours already.
    """
    billed = [(job, _labor(job)) for job in _same_model(vehicle, jobs)]
    whole = _works(work, vehicle)
    found: list[Likely | None] = []
    for line in lines:
        ours = [_placed(own, whole) for own in _works(line, vehicle)] or whole
        taken: list[tuple[PastJob, Decimal]] = []
        matched: list[Work] = []
        for place, (job, rows) in enumerate(billed):
            fit = [row for row in rows if _same_work(ours, row[0])]
            billed[place] = job, [row for row in rows if row not in fit]
            matched += [theirs[0] for theirs, _ in fit]
            if total := sum(hours for _, hours in fit):
                taken.append((job, total))
        unclear = not taken or _unclear(ours[0], matched)
        found.append(None if unclear else _middle(taken))
    return found


def _middle(taken: Sequence[tuple[PastJob, Decimal]]) -> Likely | None:
    """The middle of what the jobs took, so one odd job changes little."""
    every = [hours for _, hours in taken]
    middle = every[0]
    if len(every) > 1:
        stats = historical_hours([[hours] for hours in every])
        if stats is None:
            return None  # with more decimals than a quote can hold
        middle = stats.hours
    beside = {middle}
    if middle not in every:
        beside = {
            max(hours for hours in every if hours < middle),
            min(hours for hours in every if hours > middle),
        }
    source = [next(job for job, hours in taken if hours == one) for one in sorted(beside)]
    return Likely(middle, source, every.count(middle))


# --- Prices -------------------------------------------------------------------------------

_BROUGHT = re.compile(
    r"\b(?:customer|client|owner)\b.*\b(?:suppl\w+|provided|brought|own)\b"
    r"|\b(?:supplied|provided|brought) by\b"
)
_YEAR = re.compile(r"\d{1,4}")
type Row = tuple[PastJob, dict[str, Any]]


def part_number(line: dict[str, Any]) -> str:
    """The item name when it looks like a catalogue code, such as QVX-30110."""
    item = str(line.get("item", "")).strip()
    return item.casefold() if re.fullmatch(r"(?=.*\d)\S+", item) else ""


def _part(text: str, car: Car) -> Work:
    """A part by its name. Left and right count as words, because they are two parts."""
    part = _work(without(text, car), {"a", "an", "the", "of", "for", "and"})
    words = part.words | part.sides
    return part._replace(words=words - {"brake"} if words & _BRAKES else words)


def part_numbers(item: str) -> set[str]:
    """What can be a part number in this text. A short number without a letter can be a year."""
    words = {word.strip("()[],.;:#") for word in item.casefold().split()}
    return {word for word in words if part_number({"item": word}) and not _YEAR.fullmatch(word)}


def same_part(item: str, code: str, name: str) -> bool:
    """Whether the item holds this part number, and doesn't call it something else than `name`."""
    code = code.strip().casefold()
    if code not in part_numbers(item):
        return False
    others = [word for word in item.casefold().split() if code not in word]
    ours, theirs = (_part(text, Car()).words for text in (" ".join(others), name))
    return not ours or not theirs or bool(ours & theirs)


def _with_number(item: str, jobs: Sequence[PastJob]) -> list[Row]:
    if not (known := part_numbers(item)):
        return []
    return [
        (job, line)
        for job in jobs
        for line, kind in zip(job.lines, job.kinds, strict=True)
        # Jobs approved before rows had kinds have only "unknown". The number is enough.
        if kind in ("part", "material", "unknown")
        and (code := part_number(line)) in known
        and same_part(item, code, line["description"])
    ]


def _with_name(item: str, work: str, vehicle: Car, jobs: Sequence[PastJob]) -> list[Row]:
    """The rows for this part by name, on the same model and engine, the closest year first."""
    ours = _placed(_part(item, vehicle), _works(work, vehicle))
    if not any(word.isalpha() for word in ours.words):
        return []
    found: list[Row] = []
    matched: list[Work] = []
    any_year = vehicle.model_copy(update={"year": None})
    for job in _same_model(vehicle, jobs):
        if compare(any_year, job.car) != "same":
            continue
        for line, kind in zip(job.lines, job.kinds, strict=True):
            if kind not in ("part", "material"):
                continue
            theirs = _part(line["description"], job.car)
            if ours.words != theirs.words:
                continue
            if kind == "part":
                theirs = _placed(theirs, _works(job.label, job.car))
            if _fits(ours, theirs):
                found.append((job, line))
                matched.append(theirs)
    return [] if _unclear(ours, matched) else found


def _was_charged(line: dict[str, Any]) -> bool:
    """A free part, or one that the customer brought, says nothing about its price."""
    paid = Decimal(line["quantity"]) and Decimal(line["amount"])
    return bool(paid) and not _BROUGHT.search(line["description"].casefold())


def last_charge(item: str, work: str, vehicle: Car, jobs: Sequence[PastJob]) -> Charge | None:
    """What the shop last charged for one of this part. `jobs` come with the newest first.

    The part number in the item decides, whatever the vehicle. Without one, the name has to be
    the same on the same model and engine, and the closest year counts. Then the number on that
    row finds the newest charge.
    """
    rows, car = _with_number(item, jobs), None
    if not rows:
        rows = _with_name(item, work, vehicle, jobs)
        rows = [row for row in rows if _was_charged(row[1])] or rows
        numbers = {part_number(line) for job, line in rows if job is rows[0][0]}
        if len(numbers) != 1:
            return None  # none, or two parts of one job
        car = rows[0][0].car
    named = rows[0]
    if code := part_number(named[1]):
        rows = _with_number(f"{code} {named[1]['description']}", jobs)
    charged = [row for row in rows if _was_charged(row[1])]
    if not charged:
        return Charge(None, *named, car)
    job = charged[0][0]
    each = {Decimal(row["amount"]) / Decimal(row["quantity"]) for one, row in charged if one is job}
    price = each.pop()
    # An older price would look right and be out of date.
    clear = not each and price == price.quantize(CENT)
    return Charge(price.quantize(CENT) if clear else None, job, named[1], car)
