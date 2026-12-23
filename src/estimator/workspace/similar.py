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

# Replacing something is the usual job, so these say nothing about which. Any word that is not
# here can make it other work.
_REPLACE = {
    *("replace", "replaced", "replacing", "replacement", "install", "installed", "installing"),
    *("installation", "change", "swap"),
}
_USUAL = {
    *_REPLACE,
    *("a", "an", "the", "of", "for", "to", "in", "on", "my", "his", "her", "their", "this"),
    *("need", "needs", "want", "wants", "please", "do", "new", "side", "hour", "hours", "hr"),
    *("job", "work", "labor", "labour", "shop", "time", "hrs", "invoice", "estimate", "quote"),
}
# "Clutch, adjust" is no new clutch. "Replace clutch and adjust" is one, and more.
_OTHER_WORK = re.compile(
    r"(?:adjust|bleed|bled|check|clean|diag|drain|flush|inspect|machin|program|rebuild|rebuilt"
    r"|remov|repair|reseal|resurfac|servic|test|tighten)(?:e|e?s|e?d|ing|ment|ion|nos\w+)?"
)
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
    text = _TIED.sub(lambda tied: tied[0][0], _JUST_LABOR.sub(" ", text))
    verbs = [w for w in _WORD.findall(text) if w in _REPLACE or _OTHER_WORK.fullmatch(w)]
    about = {*verbs[:1]} - _REPLACE  # what more is said about the first work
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
        elif found and key & {"manual", "automatic"}:
            continue  # "clutch, manual transmission" tells about the car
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
    """The first work named is the same, and the past job did everything else that we name.

    What it did besides doesn't matter: an alternator job often has a belt.
    """
    if not ours or not theirs:
        return False
    pairs = [(ours[0], theirs[:1]), *((work, theirs) for work in ours[1:])]
    return all(
        any(_fits(work, other) and _as_much(work, other) for other in others)
        for work, others in pairs
    )


def _unclear(ours: Work, theirs: Sequence[Work]) -> bool:
    """Nobody said front or rear, and the records have more than one answer."""
    return not ours.ends and len({work.ends for work in theirs if work.ends}) > 1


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
    text: str  # what it says itself
    says: frozenset[str]  # the words of that


class Taken(NamedTuple):
    job: PastJob
    hours: Decimal
    more: str


def _labor(job: PastJob) -> list[Labor]:
    """What each labor row was for, and its hours.

    A row that only says "Labor" was for the one work in the title. If the title names none, as
    "Invoice 1042", it was for the most expensive part of a small job. In a big one, the dearest
    part says little: the hours of a cam swap are not for its pulley.
    """
    rows = list(zip(job.lines, job.kinds, strict=True))
    parts = [line for line, kind in rows if kind == "part"]
    title = _works(_NUMBER_OF_JOB.sub(" ", job.label.casefold().replace("_", " ")), job.car)
    whole = title if len(title) == 1 else []
    if not title and 0 < len(parts) <= 5 and job.kinds.count("hours") == 1:
        dearest = max(parts, key=lambda line: Decimal(line["amount"]))
        whole = _works(dearest["description"], job.car)[:1]
    fitted = [
        work._replace(several=work.several or Decimal(line["quantity"]) > 1)
        for line in parts
        for work in _works(line["description"], job.car)
    ]
    found = []
    for line in (line for line, kind in rows if kind == "hours"):
        text = _own_words(line, job.car)
        own = _works(text, job.car)
        works = [
            _placed(work, title, [part for part in fitted if part.words == work.words])
            for work in (_in_title(own, title, job.car) if own else whole)
        ]
        found.append(Labor(works, Decimal(line["quantity"]), text, _said(own)))
    return found


def _said(works: Sequence[Work]) -> frozenset[str]:
    return frozenset[str]().union(*(work.said for work in works))


def _in_title(own: list[Work], title: list[Work], car: Car) -> list[Work]:
    """What a labor row was for, if the title says more: "Replace axle" under "CV axle, LF"."""
    row = _together(own)
    words = frozenset[str]().union(*(work.words for work in own))
    known = {*words, *_WORD.findall(car.text().casefold())}
    more = [
        work
        for work in title
        # The letter in "Clutch B" says nothing.
        if words < work.words and any(w.isalpha() and len(w) > 1 for w in work.words - known)
    ]
    if not more:
        return own
    # Only a title for one work, with the same place on the car, says it for sure.
    sure = len(title) == 1 and row.ends <= title[0].ends and row.sides <= title[0].sides
    return title if sure else []


def _own_words(line: dict[str, Any], car: Car) -> str:
    """What a labor row says: its description, or else an item name like "Labor:Brakes"."""
    text, item = str(line["description"]), "" if part_number(line) else str(line.get("item", ""))
    if not _works(text, car):
        return item
    # An item called "Service" or "Repairs" is just labor. "Diagnostic" is other work.
    verbs = [word for word in _WORD.findall(item.casefold()) if _OTHER_WORK.fullmatch(word)]
    return ": ".join([text, *(word for word in verbs if not word.startswith(("serv", "repair")))])


def _one_side(ours: Work, rows: Sequence[Labor]) -> list[Labor]:
    """The rows for our side, or else for either one. Left and right are never added up."""
    sides: dict[frozenset[str], list[Labor]] = {}
    for row in rows:
        sides.setdefault(row.works[0].sides, []).append(row)
    if ours.sides in sides:
        return sides[ours.sides]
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
        taken: list[Taken] = []
        matched: list[Work] = []
        for place, (job, rows) in enumerate(billed):
            alike = [row for row in rows if _same_work(ours, row.works)]
            matched += [row.works[0] for row in alike]
            fit = _one_side(ours[0], alike) if alike else []
            billed[place] = job, [row for row in rows if row not in fit]
            if total := sum(row.hours for row in fit):
                # "Clutch and flywheel" took longer than a clutch. The owner has to see that.
                more = [row.text for row in fit if row.says - _said(ours) - {"brake"}]
                taken.append(Taken(job, total, "; ".join(more)))
        # Jobs on another engine count only if there is no other.
        taken = [row for row in taken if _same_engine(vehicle, row.job.car)] or taken
        unclear = not taken or _unclear(ours[0], matched)
        found.append(None if unclear else _middle(taken))
    return found


def _middle(taken: Sequence[Taken]) -> Likely | None:
    """The middle of what the jobs took, so one odd job changes little."""
    every = [row.hours for row in taken]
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
    named = [next(row for row in taken if row.hours == one) for one in sorted(beside)]
    source, rows = [row.job for row in named], [row.more for row in named]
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
