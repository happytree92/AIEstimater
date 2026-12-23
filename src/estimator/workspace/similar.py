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
    before_kinds: bool = False  # approved before the app asked what each row is


class Likely(NamedTuple):
    hours: Decimal
    source: list[PastJob]  # one job that took exactly this long, or the two on either side
    agree: int  # how many similar jobs took exactly this long
    rows: list[str]  # for each source, its labor row if that says more than the work, or ""


class Charge(NamedTuple):
    price: Decimal | None  # for one. None if the records know the part, and no clear price
    job: PastJob
    line: dict[str, Any]  # the row that names the part
    car: Car | None  # that row's vehicle, if only the name says that it is the same part
    one_set: bool = False  # "Spark plugs", billed as one


class Work(NamedTuple):
    """One thing that a text names, such as "front pads"."""

    words: frozenset[str]
    ends: frozenset[str]  # front, rear, or both
    sides: frozenset[str]  # left, right, or both
    several: bool  # "bearings", or left and right
    said: frozenset[str]  # the words as they were written, with "pad" where `words` has "brake"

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
# What shops call their labor on an invoice.
_JUST_LABOR = re.compile(
    r"\b(?:mechanic|technician|tech|shop|labou?r|hourly)(?:'?s)? (?:labou?r |hourly )?rates?\b"
)
_REMOVE_AND_REPLACE = re.compile(
    r"\br ?(?:&|/|\+|and) ?r\b"
    r"|\bremoved? ?(?:&|/|\+|and) ?(?:replaced?|(?:re)?install(?:ed)?)\b"
)
_NUMBER_OF_JOB = re.compile(
    r"\b(?:job|invoice|estimate|quote|no\.?|#)[ #-]*\d+\b|#\d+\b|^\W*\d+(?!\w|\.\d)"
)
_TIED = re.compile(r"\b(?:a/(?=c\b)|[a-z]-(?=[a-z]))")  # A/C and U-joint are one word
_GEARBOX = re.compile(r"[,(] *(?:manual|automatic) gearbox\b")  # after the work: about the car
# What stands behind the first kind of sign tells about the first work. The others start a new one.
_NEXT = re.compile(r"(\s-+\s|[:(\u2013\u2014])|\bw/|[,;)\n&+]|[/.](?!\d)|\b(?:and|with|plus)\b")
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
    said = [word for word in _WORD.findall(text.replace("'", "")) if word not in usual]
    spots = {spot for word in said for spot in _SPOTS.get(word, ())}
    named = [word for word in said if word not in _SPOTS]
    sides = frozenset(spots & {"left", "right"})
    several = len(sides) > 1 or any(word != _singular(word) for word in named)
    words = frozenset(map(_singular, named))
    if words & {*_BRAKES, "caliper"}:
        words -= {"brake"}  # they are always for the brakes
    return Work(words, frozenset(spots & {"front", "rear"}), sides, several, words)


def _together(works: Sequence[Work]) -> Work:
    """The first work, with what the others add: "front pads and rear rotors" are brakes."""
    ends, sides, said = (
        frozenset[str]().union(*(getattr(work, field) for work in works))
        for field in ("ends", "sides", "said")
    )
    several = len(sides) > 1 or any(work.several for work in works)
    return works[0]._replace(ends=ends, sides=sides, several=several, said=said)


def _works(text: str, car: Car) -> list[Work]:
    """Each work that the text names, in order. Empty if it says no more than "Labor"."""
    text = _REMOVE_AND_REPLACE.sub(" replace ", vocabulary(without(text, car)))
    text = _TIED.sub(lambda tied: tied[0][0], _JUST_LABOR.sub(" ", _GEARBOX.sub(",", text)))
    about = frozenset[str]()  # what "Clutch - adjust" says about the first work
    found: dict[frozenset[str], Work] = {}
    loose: list[Work] = []  # "front" in "front and rear brakes"
    parts = _NEXT.split(text)
    for sign, part in zip([None, *parts[1::2]], parts[::2], strict=True):
        work = _work(part, _USUAL)
        key = frozenset("brake" if word in _BRAKES else word for word in work.words)
        # A brake job is for both wheels, however it is written.
        work = work._replace(words=key, several=work.several or key == {"brake"})
        if not any(word.isalpha() for word in key):
            loose.append(work)
        else:
            if found and sign:
                key, about = next(iter(found)), about | key
            known = [found[key]] if key in found else []
            found[key] = _together([*known, work, *loose])
            loose = []
    if not (works := list(found.values())):
        return []
    works[-1] = _together([works[-1], *loose])
    return [works[0]._replace(words=works[0].words | about), *works[1:]]


def same_request(one: str, other: str, car: Car) -> bool:
    """Whether two ways to write the work of a quote name the same: "Clutch", "Replace clutch"."""
    return _works(one, car) == _works(other, car)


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


def _fits(ours: Work, theirs: Work) -> bool:
    """The same words, and not the other end of the car."""
    if ours.words != theirs.words:
        return False
    # "Front" may be a job that says no end. "Front and rear" is more than such a job.
    return ours.ends == theirs.ends or not ours.ends or not (theirs.ends or len(ours.ends) > 1)


def _as_much(ours: Work, theirs: Work) -> bool:
    """Not one for several, one side for both, or only the pads for pads and rotors."""
    done = theirs.said & _BRAKES
    if ours.several != theirs.several or (done and not ours.said & _BRAKES <= done):
        return False
    return ours.one_side == theirs.one_side or not ours.several


def _same_work(ours: Sequence[Work], theirs: Sequence[Work]) -> bool:
    """Both name the same works, in any order. The hours of a job that did more are for more."""
    return 0 < len(ours) == len(theirs) and all(
        any(_fits(work, other) and _as_much(work, other) for other in theirs) for work in ours
    )


def _unclear(ours: Work, theirs: Sequence[Work]) -> bool:
    """Nobody said front or rear, and the records have more than one answer."""
    ends = {work.ends for work in theirs if work.ends and work.words == ours.words}
    return not ours.ends and len(ends) > 1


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


# --- Hours --------------------------------------------------------------------------------


class Labor(NamedTuple):
    works: list[Work]  # what the row was for
    hours: Decimal
    text: str  # what it says itself, or "" for no more than "Labor"


def _labor(job: PastJob) -> list[Labor]:
    """What each labor row was for, and its hours.

    A row that only says "Labor" was for the one work in the title. If the title names none, as
    "Invoice 1042", nobody knows. The hours of a cam swap are not for its dearest part.
    """
    rows = list(zip(job.lines, job.kinds, strict=True))
    title = _works(_NUMBER_OF_JOB.sub(" ", job.label.casefold().replace("_", " ")), job.car)
    fitted = [
        work._replace(several=work.several or Decimal(line["quantity"]) > 1)
        for line, kind in rows
        if kind == "part"
        for work in _works(line["description"], job.car)
    ]
    found = []
    for line in (line for line, kind in rows if kind == "hours" and _counts(line)):
        # Its description, or else an item name like "Labor:Brakes".
        item = "" if part_number(line) else str(line.get("item", ""))
        text = next((text for text in (line["description"], item) if _works(text, job.car)), "")
        own = _works(text, job.car)
        works = [
            _placed(work, title, [part for part in fitted if part.words == work.words])
            for work in _in_title(own, title, job.car)
        ]
        found.append(Labor(works, Decimal(line["quantity"]), text))
    return found


def _in_title(own: list[Work], title: list[Work], car: Car) -> list[Work]:
    """What a labor row was for, if the title says more: "Replace axle" under "CV axle, LF"."""
    words = frozenset[str]().union(*(work.words for work in own))
    known = {*words, *_WORD.findall(car.text().casefold())}
    more = [
        work
        for work in title
        # The letter in "Clutch B" says nothing.
        if words < work.words and any(w.isalpha() and len(w) > 1 for w in work.words - known)
    ]
    if own and not more:
        return own
    # Only a title for one work, with the same place on the car, says it for sure.
    row = _together([*own, *title]) if len(title) == 1 else None
    return title if row and (row.ends, row.sides) == (title[0].ends, title[0].sides) else []


def _one_side(ours: Sequence[Work], rows: Sequence[Labor]) -> list[Labor]:
    """The rows for our side, or else for either one. Left and right are never added up."""
    sides: dict[frozenset[str], list[Labor]] = {}
    for row in rows:
        sides.setdefault(_together(row.works).sides, []).append(row)
    if (our := _together(ours).sides) in sides:
        return sides[our]
    alike = len({sum(row.hours for row in found) for found in sides.values()}) == 1
    return next(iter(sides.values())) if alike else []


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
        taken: list[tuple[PastJob, Decimal, str]] = []
        matched: list[Work] = []
        for place, (job, rows) in enumerate(billed):
            alike = [row for row in rows if _same_work(ours, row.works)]
            matched += [work for row in alike for work in row.works]
            fit = _one_side(ours, alike) if alike else []
            billed[place] = job, [row for row in rows if row not in fit]
            if fit:
                # "Pads and rotors" take longer than pads. The owner has to see that.
                asked = _together(ours).said
                more = [row.text for row in fit if (_together(row.works).said - asked) & _BRAKES]
                total = sum((row.hours for row in fit), Decimal(0))
                taken.append((job, total, "; ".join(filter(None, more))))
        # Jobs on another engine count only if there is no other.
        taken = [row for row in taken if _same_engine(vehicle, row[0].car)] or taken
        unclear = not taken or any(_unclear(work, matched) for work in ours)
        found.append(None if unclear else _middle(taken))
    return found


def _middle(taken: Sequence[tuple[PastJob, Decimal, str]]) -> Likely | None:
    """The middle of what the jobs took, so one odd job changes little."""
    every = [hours for _, hours, _ in taken]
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
    named = [taken[every.index(one)] for one in sorted(beside)]
    source, rows = [job for job, _, _ in named], [more for _, _, more in named]
    return Likely(middle, source, every.count(middle), rows)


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
    return part._replace(words=part.words | part.sides)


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


def _before_kinds(job: PastJob) -> bool:
    return job.before_kinds or set(job.kinds) == {"unknown"}


def _with_number(item: str, jobs: Sequence[PastJob]) -> list[Row]:
    if not (known := part_numbers(item)):
        return []
    return [
        (job, line)
        for job in jobs
        for line, kind in zip(job.lines, job.kinds, strict=True)
        # Jobs approved before rows had kinds have only "unknown". The number is enough.
        if (kind in ("part", "material") or (kind == "unknown" and _before_kinds(job)))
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
    for job in _same_model(vehicle, jobs):
        if not _same_engine(vehicle, job.car):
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
    cars = [job.car for job, _ in found]
    # Without the engine of the quote, parts for two engines are two parts.
    torn = not vehicle.engine and any(not _same_engine(a, b) for a in cars for b in cars)
    return [] if torn or _unclear(ours, matched) else found


def _was_charged(line: dict[str, Any]) -> bool:
    """A free part, or one that the customer brought, says nothing about its price."""
    return _counts(line) and not _BROUGHT.search(line["description"].casefold())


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
    sold = [row for one, row in charged if one is job]
    one_set = any(
        Decimal(row["quantity"]) == 1 and _part(row["description"], job.car).several for row in sold
    )
    if one_set and car and not _part(item, vehicle).several:
        return None  # "Spark plug" is one of them
    each = {Decimal(row["amount"]) / Decimal(row["quantity"]) for row in sold}
    price = each.pop()
    # An older price would look right and be out of date.
    clear = not each and price == price.quantize(CENT)
    return Charge(price.quantize(CENT) if clear else None, job, named[1], car, one_set)
