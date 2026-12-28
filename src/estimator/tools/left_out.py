"""What the similar past job had and this quote doesn't. Code names it, never the AI.

In the Owner's live test the AI saw a drive belt on the past job and left it out without a word.
The app only says so. The owner adds the part, or says no. No I/O.
"""

import re
from collections.abc import Iterable, Sequence
from typing import NamedTuple

from estimator.tools.answers import clean
from estimator.tools.items import same_item, same_noun
from estimator.workspace.documents import Declined, Document
from estimator.workspace.similar import (
    PastJob,
    SameWork,
    own_numbers,
    part_number,
    part_numbers,
    same_name,
    same_work,
    was_charged,
)
from estimator.workspace.vehicle import Car

_MONEY = re.compile(r"[$€£¥] ?\d[\d.,]*")
_LONGEST = 80  # of one name


class PastPart(NamedTuple):
    """A part or material on the invoice of a past job."""

    name: str  # as the quote and the AI may show it
    description: str
    item: str

    def is_on(self, others: Iterable[tuple[str, str]]) -> bool:
        """Whether one of these is the same part. Each has a part number and a name.

        The part's own number decides, or else the name. In doubt it is another part, and the owner
        hears of it: a drive belt is no drive belt tensioner, and "clips for SBT-88" no belt.
        """
        code = part_number({"item": self.item})
        return any(
            _is_numbered(number, called, code, self.description)
            or _names_number(called, code, self.description)
            or called.casefold() in (self.description.casefold(), self.name.casefold())
            or same_item(called, self.description, "" if code else self.item)
            for number, called in others
        )


def _is_numbered(number: str, called: str, code: str, name: str) -> bool:
    """Whether this number, from a field that is for one, is `code`, and the names can be one."""
    return code in own_numbers(number) and same_name(called, name, {code})


def _names_number(called: str, code: str, name: str) -> bool:
    """Whether a name has this number, for the same kind of part: no clips "for SBT-88"."""
    beside = called.casefold().replace(code, " ")
    return code in part_numbers(called) and same_noun(beside, name)


class AlsoHad(NamedTuple):
    job: str
    parts: list[PastPart]

    def names(self) -> list[str]:
        return [part.name for part in self.parts]


def work_on_record(doc: Document, jobs: Sequence[PastJob]) -> SameWork:
    labor = [line.description for line in doc.lines if line.kind == "labour"]
    return same_work(labor, doc.brief, doc.car or Car(), jobs)


def may_lack(doc: Document) -> bool:
    """Whether to say what the past job had: from the first line until the owner's yes."""
    return bool(doc.lines) and not doc.accepted()


def also_had(doc: Document, jobs: Sequence[PastJob]) -> AlsoHad | None:
    """What to say about the past job."""
    if not may_lack(doc):
        return None
    here = [(ln.code, ln.description) for ln in doc.lines if ln.kind not in ("labour", "service")]
    here += [(part.code, part.description) for part in doc.declined]
    for job in work_on_record(doc, jobs).newest:
        if left := [part for part in _parts(job) if not part.is_on(here)]:
            return AlsoHad(clean(job.label), left)
    return None


def _parts(job: PastJob) -> list[PastPart]:
    """The parts and materials that were charged on a job, each once."""
    found: list[PastPart] = []
    for line, kind in zip(job.lines, job.kinds, strict=True):
        if kind not in ("part", "material") or not was_charged(line):
            continue
        item = str(line.get("item", "")).strip()
        description = str(line["description"]).strip() or item
        name = " ".join(_MONEY.sub("", clean(description)).split())[:_LONGEST]
        code = part_number(line)
        is_twice = any(
            name.casefold() == part.name.casefold()
            or _is_numbered(part.item, part.description, code, description)
            for part in found
        )
        if not is_twice:
            found.append(PastPart(name, description, item))
    return found


def declined(parts: Iterable[PastPart]) -> tuple[Declined, ...]:
    return tuple(
        Declined(code=part.item[:160], description=part.description[:500]) for part in parts
    )
