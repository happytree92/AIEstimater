"""Parts that may not fit the vehicle of the quote. Code raises the doubt, the owner settles it.

A part that comes from a job on another vehicle was right for that one, and so was a part that
stays on the quote when its vehicle changes. The doubt is in `Entry.concern`, one sentence on each
line, beside what the owner or the AI wrote there. No I/O.
"""

from collections.abc import Collection, Iterable, Iterator, Sequence

from estimator.workspace.documents import Document, Entry
from estimator.workspace.similar import Charge, PastJob, job_cars, part_numbers
from estimator.workspace.vehicle import Car, compare, only_adds

# How the app's own sentences begin. Each names a vehicle, and nothing that can get out of date.
FROM_A_JOB = "It comes from a job on another vehicle"
PICKED_FOR = "It was picked for another vehicle"
BY_THE_AI = "The assistant says: "


def numbers_on(line: Entry, item: str = "") -> set[str]:
    """What can be a part number on this line, or in the words that the AI used for it."""
    return part_numbers(f"{line.code} {line.description} {item}")


def on_record(numbers: Collection[str], jobs: Sequence[PastJob]) -> dict[str, list[Car]]:
    """The numbers that a past job had, with the vehicles of those jobs, the newest first."""
    found = {number: job_cars(number, jobs) for number in sorted(numbers)}
    return {number: cars for number, cars in found.items() if cars}


def was_on(numbers: Collection[str], car: Car, jobs: Sequence[PastJob]) -> bool:
    """Whether jobs on this vehicle had the part. With two numbers on the line, both count."""
    known = on_record(numbers, jobs).values()
    return bool(known) and all(_has(cars, car) for cars in known)


def _has(cars: Sequence[Car], car: Car) -> bool:
    return any(compare(car, other) == "same" for other in cars)


def other_vehicle(
    numbers: Collection[str], charge: Charge | None, car: Car, jobs: Sequence[PastJob]
) -> str:
    """What to check about a part with one of these numbers, or one that `charge` found by name."""
    if was_on(numbers, car, jobs):
        return ""
    cars = [charge.car] if charge and charge.car and not _has([charge.car], car) else []
    cars += [had[0] for had in on_record(numbers, jobs).values() if not _has(had, car)]
    if not cars:
        return ""
    return f"{FROM_A_JOB}: {cars[0].text() or 'nobody entered which'}."


def noted(concern: str, note: str) -> str:
    """The concern with this sentence of the app's in place of an earlier one."""
    others = [said for said in concern.splitlines() if not _is_ours(said)]
    return "\n".join(filter(None, [note, *others]))[:1200]


def _is_ours(sentence: str) -> bool:
    return sentence.startswith((FROM_A_JOB, PICKED_FOR))


def after_a_change(
    before: Entry, line: Entry, old: Document, doc: Document, jobs: Sequence[PastJob], found: str
) -> str:
    """The app's sentence for a part when the vehicle or the work of its quote has changed.

    `found` is what to check if the app has just picked the part again for the new vehicle.
    """
    ours, theirs = doc.car or Car(), old.car or Car()
    now = next(filter(_is_ours, before.concern.splitlines()), "")
    numbers, picked = numbers_on(line), f"{PICKED_FOR}: {old.vehicle}."
    is_filled = only_adds(theirs, ours) if old.car else old.vehicle in ("", doc.vehicle)
    is_open = line.unit_price is None and line.unit_cost is None and line.held is None
    if is_open and not line.catalogue_id:
        # A name alone was never a part of the old vehicle. A number was.
        stays = line.code and line.code == before.code
        now = found or (now if is_filled else picked) if stays else found
    elif not is_filled:
        now = now or picked
    elif was_on(numbers, theirs, jobs):  # such as a 5.0L job, and now it is the 5.2L
        now = now or other_vehicle(numbers, None, ours, jobs)
    is_back = now == f"{PICKED_FOR}: {doc.vehicle}."
    return "" if is_back or was_on(numbers, ours, jobs) else now


def doubts(doc: Document) -> Iterator[tuple[str, list[tuple[int, Entry]]]]:
    """What the owner still has to settle, each with the lines that it is about."""
    found: dict[str, list[tuple[int, Entry]]] = {}
    for position, line in enumerate(doc.lines, 1):
        if line.needs_review(doc.vehicle):
            found.setdefault(why(line), []).append((position, line))
    yield from found.items()


def why(line: Entry) -> str:
    """The concern as one paragraph."""
    other = line.expected_code and line.code.casefold() != line.expected_code.casefold()
    said = [f"The reference has part number {line.expected_code}."] if other else []
    return " ".join(_ended([*said, *line.concern.splitlines()]))


def _ended(sentences: Iterable[str]) -> Iterator[str]:
    for said in filter(None, map(str.strip, sentences)):
        yield said if said[-1] in ".!?" else f"{said}."
