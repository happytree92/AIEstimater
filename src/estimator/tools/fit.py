"""Parts that may not fit the vehicle of the quote. Code raises the doubt, the owner settles it.

A part that comes from a job on another vehicle was right for that one, and so was a part that
stays on the quote when its vehicle changes. The doubt is in `Entry.concern`, one sentence on each
line, beside what the owner or the AI wrote there. No I/O.
"""

from collections.abc import Collection, Iterable, Iterator, Sequence

from estimator.tools.agreed import LABOR_WORDS, called
from estimator.tools.items import same_item
from estimator.workspace.documents import Document, Entry, is_owners
from estimator.workspace.similar import Charge, PastJob, PastJobs, part_number, part_numbers
from estimator.workspace.vehicle import Car, adds_a_trim, compare, only_adds

# How the app's own sentences begin. Each names a vehicle, and nothing that can get out of date.
FROM_A_JOB = "It comes from a job on another vehicle"
PICKED_FOR = "It was picked for another vehicle"
# Most jobs from QuickBooks are like this, so one answer can settle all of them.
NO_VEHICLE = "It comes from a past job where nobody entered the vehicle."
_ALSO_NONE = ", from a past job where nobody entered one"
BY_THE_AI = "The assistant says: "


class Records:
    """What the past jobs say about one part: its numbers, and the job that its name finds."""

    def __init__(
        self, jobs: Sequence[PastJob], numbers: Collection[str], name: str, charge: Charge | None
    ) -> None:
        past = jobs if isinstance(jobs, PastJobs) else PastJobs(jobs)
        rows = {number: past.mentions(number) for number in sorted(numbers)}
        self._rows = {number: found for number, found in rows.items() if found}
        self._name, self.charge = name, charge

    @property
    def numbers(self) -> set[str]:
        """The numbers that any past job had."""
        return {*self._rows}

    def is_part(self) -> bool:
        """Whether a past job had it as a part, and not as a fluid. The AI may call it either."""
        rows = [row for found in self._rows.values() for row in found]
        if self.charge:
            rows.append((self.charge.job, self.charge.line))
        return any(
            kind in ("part", "unknown")
            for job, row in rows
            for line, kind in zip(job.lines, job.kinds, strict=True)
            if line is row
        )

    def was_on(self, car: Car) -> bool:
        """Whether jobs on this vehicle had the part. With two numbers on the line, both count."""
        return bool(self._rows) and all(
            any(
                compare(car, job.car) == "same" and self._is_own(number, line)
                for job, line in found
            )
            for number, found in self._rows.items()
        )

    def _is_own(self, number: str, line: dict[str, object]) -> bool:
        """Whether the row is surely for the part with this number. "Clips, fit BP-501" is not."""
        said = _words(f"{line.get('item', '')} {line['description']}")
        return part_number(line) == number or said <= _words(self._name) | {number, *_LABELS}

    def other_vehicle(self, car: Car) -> str:
        """What to check about the part on this vehicle, or nothing."""
        if self.was_on(car):
            return ""
        others = [had for had in self.cars() if compare(car, had) != "same"]
        # A job on a known vehicle says more than one that nobody entered a vehicle for.
        known = next((text for had in others if (text := had.text())), "")
        return f"{FROM_A_JOB}: {known}." if known else NO_VEHICLE if others else ""

    def cars(self) -> list[Car]:
        """The vehicles that the part was for, first that of the job that its name finds."""
        cars = [self.charge.car] if self.charge and self.charge.car else []
        return cars + [job.car for found in self._rows.values() for job, _ in found]

    def says_the_same(self, old: Car, new: Car) -> bool:
        """Whether these jobs are as close to the second vehicle as to the first."""
        ours, theirs = (car.model_copy(update={"year": None}) for car in (old, new))
        return all(
            compare(old, car) == compare(new, car) and compare(ours, car) == compare(theirs, car)
            for car in self.cars()
        )


_LABELS = ("part", "parts", "pn", "p/n", "")


def _words(text: str) -> set[str]:
    return {word.strip("()[],.;:#") for word in text.casefold().split()}


def numbers_on(line: Entry, item: str = "") -> set[str]:
    """What can be a part number on this line, or in the words that the AI used for it."""
    return part_numbers(f"{line.code} {line.description} {item}")


def noted(concern: str, note: str) -> str:
    """The concern with this sentence of the app's in place of an earlier one."""
    others = [said for said in concern.splitlines() if not is_ours(said)]
    return "\n".join(filter(None, [note, *others]))[:1200]


def is_ours(sentence: str) -> bool:
    return sentence.startswith((FROM_A_JOB, PICKED_FOR, NO_VEHICLE))


def has_no_vehicle(line: Entry) -> bool:
    """Whether the only doubt is that the past job doesn't say its vehicle."""
    return line.concern == NO_VEHICLE and not _is_other_number(line)


def _is_other_number(line: Entry) -> bool:
    return bool(line.expected_code) and line.code.casefold() != line.expected_code.casefold()


def called_lines(doc: Document) -> dict[str, frozenset[str]]:
    """The words that may name each line of a quote."""
    return {
        line.line_id: called(line.description, line.code)
        | (LABOR_WORDS if line.kind == "labour" else frozenset())
        for line in doc.lines
    }


def after_a_change(
    before: Entry, line: Entry, old: Document, doc: Document, records: Records, found: str
) -> str:
    """The app's sentence for a part when the vehicle or the work of its quote has changed.

    `records` are those for the old vehicle, and `found` is what to check if the app has just picked
    the part again for the new one.
    """
    ours, theirs = doc.car or Car(), old.car or Car()
    now = next(filter(is_ours, before.concern.splitlines()), "")
    picked = f"{PICKED_FOR}: {old.vehicle}{_ALSO_NONE if now == NO_VEHICLE else ''}."
    is_filled = only_adds(theirs, ours) if old.car else old.vehicle in ("", doc.vehicle)
    is_open = line.unit_price is None and line.unit_cost is None and line.held is None
    if adds_a_trim(theirs, ours) and (line.code, line.catalogue_id) == (
        before.code,
        before.catalogue_id,
    ):
        return now  # it says nothing new about a part
    if is_open and not line.catalogue_id:
        # A name alone was never a part of the old vehicle. A number was.
        stays = line.code and line.code == before.code
        now = found or (now if is_filled else picked) if stays else found
    elif not is_filled:
        now = picked if now in ("", NO_VEHICLE) else now
    elif not records.says_the_same(theirs, ours) or (
        # Found by its name alone. A name with a price of the owner's own came from no job.
        not records.numbers and (line.code or line.catalogue_id or not is_owners(line.source))
    ):
        now = now or records.other_vehicle(ours)  # such as a 5.0L job, and now it is the 5.2L
    if records.was_on(ours) or now == f"{PICKED_FOR}: {doc.vehicle}.":
        return ""
    return NO_VEHICLE if now == f"{PICKED_FOR}: {doc.vehicle}{_ALSO_NONE}." else now


def taken_over(line: Entry, gone: Sequence[tuple[Entry, str]], vehicle: str) -> Entry:
    """The line with the open doubts about the same part that went, unless it has them already.

    Taking a part off and adding it again settles nothing.
    """
    for old, of_vehicle in gone:
        if of_vehicle != vehicle or not _is_same_part(old, line):
            continue
        now = next(filter(is_ours, line.concern.splitlines()), "")
        note = now or next(filter(is_ours, old.concern.splitlines()), "")
        said = [*line.concern.splitlines(), *old.concern.splitlines()]
        concern = noted("\n".join(dict.fromkeys(said)), note)
        line = line.model_copy(update={"concern": concern})
    return line


def _is_same_part(old: Entry, line: Entry) -> bool:
    if old.code and line.code:
        return old.code.casefold() == line.code.casefold()
    return same_item(old.description, line.description, line.code)


def doubts(doc: Document) -> Iterator[tuple[str, list[tuple[int, Entry]]]]:
    """What the owner still has to settle, each with the lines that it is about."""
    found: dict[str, list[tuple[int, Entry]]] = {}
    for position, line in enumerate(doc.lines, 1):
        if line.needs_review(doc.vehicle):
            found.setdefault(why(line), []).append((position, line))
    yield from found.items()


def why(line: Entry) -> str:
    """The concern as one paragraph."""
    said = (
        [f"The reference has part number {line.expected_code}."] if _is_other_number(line) else []
    )
    return " ".join(_ended([*said, *line.concern.splitlines()]))


def _ended(sentences: Iterable[str]) -> Iterator[str]:
    for said in filter(None, map(str.strip, sentences)):
        yield said if said[-1] in ".!?" else f"{said}."
