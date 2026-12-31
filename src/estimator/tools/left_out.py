"""What the similar past job had and this quote doesn't. Code names it, never the AI.

In the Owner's live test the AI saw a drive belt on the past job and left it out without a word.
The app only says so. The owner adds the part, or says no. No I/O.
"""

import re
from collections.abc import Iterable, Sequence, Set
from decimal import Decimal
from typing import Any, NamedTuple

from estimator.tools.agreed import clause_with, clauses, no_doubt
from estimator.tools.answers import clean, clean_number
from estimator.tools.items import (
    every_word,
    known_as,
    names,
    noun,
    same_item,
    same_noun,
    word_set,
)
from estimator.tools.render import ALSO_HAD, MOST_PARTS, hide_quotes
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

# An invoice row often has its price in the name: "Drive belt 46.00", "Drive belt @ 46".
_SUM = r"\d[\d,]*(?:\.\d+)?"
_MONEY = re.compile(
    rf"[$€£¥] ?\d[\d.,]*|(?<![\w.,/-])(?:\d[\d,]*\.\d\d(?![\w.,/-]*\w| ?(?:in|inch|mm|qt|oz|l)\b)"
    rf"|(?:@|\bat\b) ?{_SUM}(?![\w-])|(?:usd|cad) ?{_SUM}"
    rf"|{_SUM} ?(?:dollars?|bucks?|usd|cad|each|ea)\b)",
    re.I,
)
_ALONE = re.compile(r"(?<![\w.,/-])[1-9][\d,]*(?:\.\d+)?(?![\w/-]|[.,]\d)")
_NO_NAME = "A part without a name"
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
            or self._has_words_of(called, "" if code else self.item)
            for number, called in others
        )

    def _has_words_of(self, called: str, item: str) -> bool:
        """Whether one of the two names has every word of the other, for the same thing.

        A valve cover gasket is no timing cover gasket. Each could be meant by "gasket".
        """
        ours, theirs = every_word(self.description), every_word(called)
        return (
            same_item(called, self.description, item)
            and same_noun(called, self.description)
            and (ours <= theirs or theirs <= ours)
        )


def _is_numbered(number: str, called: str, code: str, name: str) -> bool:
    """Whether this number, from a field that is for one, is `code`, and the names can be one."""
    return code in own_numbers(number) and same_name(called, name, {code})


def _names_number(called: str, code: str, name: str) -> bool:
    """Whether a name has this number, for the same kind of part: no clips "for SBT-88"."""
    beside = called.casefold().replace(code, " ")
    has_no_name = name.casefold() == code  # some invoices have only the number
    return code in part_numbers(called) and (has_no_name or same_noun(beside, name))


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


def _without_prices(name: str, line: dict[str, Any]) -> str:
    """The name on an invoice row, without the amounts in it. The AI must not see them."""
    amount, quantity = Decimal(line["amount"]), Decimal(line["quantity"])

    def is_charged(found: re.Match[str]) -> bool:
        number = Decimal(found[0].replace(",", ""))
        return number in (amount, amount / quantity)  # was_charged: the quantity is above zero

    left = _MONEY.sub(" ", name)
    left = _ALONE.sub(lambda found: " " if is_charged(found) else found[0], left)
    return " ".join(left.split()).strip(" ,;:@-")


def _parts(job: PastJob) -> list[PastPart]:
    """The parts and materials that were charged on a job, each once."""
    found: list[PastPart] = []
    for line, kind in zip(job.lines, job.kinds, strict=True):
        if kind not in ("part", "material") or not was_charged(line):
            continue
        item = str(line.get("item", "")).strip()
        description = str(line["description"]).strip() or item
        if description == item:
            shown = clean_number(item)
        else:
            shown = clean(_without_prices(description, line))
        name = shown[:_LONGEST].strip() or _NO_NAME
        code = part_number(line)
        is_twice = any(
            name.casefold() == part.name.casefold()
            or _is_numbered(part.item, part.description, code, description)
            for part in found
        )
        if not is_twice:
            found.append(PastPart(name, description, item))
    return found


# --- The owner's no ---------------------------------------------------------------------------


class NotNamedError(Exception):
    """The owner's words are no plain no to parts that they surely mean."""


_QUESTION = re.compile(r"[^.!?\n]*\?")
# "Should I leave the belt off?" and then "no" means that they want it.
_ADDS = re.compile(r"\b(?:add|want|need|include|put|like|belongs?)\b")
_LEAVES = re.compile(r"\b(?:leave|skip|without|off|out|drop|remove|delete|not|no)\b|n't\b")
_ASKS = word_set(
    "do does did should shall would could can you i we me he she they it want need like to add "
    "include put any some of these those them that this parts part the a an on in quote estimate "
    "for him her too also as well and or both all either job belong here is there"
)
_AND = re.compile(r",|\b(?:and|or|nor)\b|[&+/]")


def _named(text: str, parts: Sequence[PastPart]) -> list[PastPart]:
    """The parts that a text names one by one: by what they are, and by more words if two are.

    "No belt" with two of them is unclear, and "no belts" is a no to both.
    """
    found = list[PastPart]()
    for each in _AND.split(text.casefold()):
        said = names(each)
        fits = [(len(said & names(p.description)), p) for p in parts if noun(p.description) in said]
        most = max((count for count, _ in fits), default=0)
        best = [part for count, part in fits if count == most]
        several = {known_as(word) for word in re.findall(r"[a-z]+s\b", each)}
        if len(best) == 1 or all(noun(part.description) in several for part in best):
            found += best
    return found


def shown(had: AlsoHad, reply: str) -> list[PastPart]:
    """The parts that a reply has named below the quote. "And 3 more" names none of them."""

    def plain(text: str) -> str:
        return f" {' '.join(re.findall(r'\w+', text.casefold()))} "

    said = plain(reply.rpartition(ALSO_HAD)[2].partition("\n")[0]) if ALSO_HAD in reply else ""
    return [part for part in had.parts if plain(part.name) in said][:MOST_PARTS]


def _asked_about(had: AlsoHad, reply: str) -> list[PastPart]:
    """The parts that a "no" alone turns down: those of the one question, or else all shown."""
    questions = _QUESTION.findall(hide_quotes(reply, by_user=False).casefold())
    if not questions:
        return shown(had, reply)
    if len(questions) > 1 or _LEAVES.search(questions[0]) or not _ADDS.search(questions[0]):
        return []
    if parts := _named(questions[0].replace("?", " "), had.parts):
        return parts
    return shown(had, reply) if {*re.findall(r"[\w']+", questions[0])} <= _ASKS else []


def turned_down(
    had: AlsoHad,
    items: Sequence[str],
    quoted: str,
    message: str,
    reply: str,
    *,
    on_quote: Set[str],
) -> list[PastPart]:
    """The parts that the owner's words leave out. Raises NotNamedError if that is unclear.

    `items` are the names that the AI gave. They can only make it fewer. `quoted` are the words of
    the `message` that answers `reply`, and `on_quote` the words that name the lines of the quote.
    """
    every = {word for part in had.parts for word in names(part.description)}
    meant = _asked_about(had, reply)
    problem = no_doubt(
        quoted,
        message,
        items=every,
        lines=on_quote - every,
        asked=ALSO_HAD in reply and bool(meant),
    )
    if problem:
        raise NotNamedError(problem)
    clause = clause_with(quoted, message)
    if names(clause) & every:
        meant = _named(clause, had.parts)
    chosen = [part for part in meant if not items or part.is_on(("", item) for item in items)]
    if not chosen:
        raise NotNamedError("The user did not name these parts one by one.")
    return chosen


def is_turned_down(description: str, message: str) -> bool:
    """Whether the message says no to this line in plain words: "Take the belt off"."""
    words, own = names(description), noun(description)
    return any(
        own in names(clause)
        and not no_doubt(clause, message, items=words, lines=frozenset(), asked=False)
        for clause in clauses(message)
    )


def declined(parts: Iterable[PastPart]) -> tuple[Declined, ...]:
    return tuple(
        Declined(code=part.item[:160], description=part.description[:500]) for part in parts
    )
