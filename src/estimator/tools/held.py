"""A line that waits for the owner, and how the wait begins and ends (ADR-0042). No I/O."""

import re
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from estimator.tools.owner_words import names_another, plain
from estimator.tools.price_words import CHANGE
from estimator.tools.render import WAITING, WAITING_FOR_COST
from estimator.workspace.documents import YOU_WROTE, Entry, Held, Kept, Suggested

# The owner takes a new price back: "never mind", "leave it", "keep the old price".
_ENDS = r"(?= *(?:$|[.,;!]|(?:then|please|thanks)\b))"
_KEEP = re.compile(
    r"(?<!n't )(?<!dont )(?<!not )(?<!not the )(?:"
    r"\bnever ?mind\b(?: (?:that|it|about (?:it|that)"
    r"|the new price))?"
    rf"{_ENDS}|\b(?:leave|keep) (?:it|that|them){_ENDS}"
    r"|\b(?:leave|keep)(?: \w+){1,4} (?:as (?:it|is|they|was)|the same|alone)\b"
    r"|\b(?:leave|keep|use|stick with|go with|go back to)(?: \w+){0,6}"
    r" (?:old|previous|original|earlier) (?:price|hours|time|number)\b"
    r"|\b(?:just )?as (?:it|they) (?:was|were)\b|\bsame as (?:before|it was)\b"
    r"|\bold (?:price|hours) (?:stays?|stands?|(?:is|are) (?:fine|good|ok|okay|right))\b)"
    r"(?![^.,;!]*\?)"
)
# They take only the change back: "never mind the discount", "keep it without the discount".
_NO_CHANGE = re.compile(
    r"(?:(?<!n't )(?<!dont )(?<!not )\bnever ?mind"
    r"|(?:^|[.,;!]) *(?:(?:ok|okay|yes|yeah|no|nah|just|so|and|then|actually|(?:keep|leave) it)"
    r"[ ,]+)*"
    rf"(?:forget|leave out|skip|without|no)) (?:(?:the|that|any) )?{CHANGE}{_ENDS}(?![^.,;!]*\?)"
)
_STAY = re.compile(r"\b(?:keep|leave|stays?|stick|back|use)\b")
_OLD = re.compile(r"\b(?:old|previous|original|earlier|before|as (?:it|they) (?:was|were))\b")
_OR_NEW = re.compile(r"\b(?:or|not|new|change|instead|discount)\b")


def hold(line: Entry, held: Held) -> Entry:
    """The line without its price or hours, until the owner gives a clear one.

    What it said before is kept aside, to show what the owner's words were about.
    """
    if line.kind == "customer_supplied":
        return line  # it has no price to wait for
    fields = _kept_fields(line)
    if old := line.held:
        # What it waited for before is still open, also if this number finds its place elsewhere.
        again = old.message == held.message and old.numbers and held.numbers
        numbers = (*old.numbers, *held.numbers) if again else ()
        both: dict[str, Any] = {
            "kept": old.kept,
            "price": held.price or old.price,
            "numbers": numbers,
        }
        both |= {"message": max(old.message, held.message), "words": old.words or held.words}
        held = held.model_copy(update=both)
    else:
        kept = Kept.model_validate(line.model_dump(include=fields))
        held = held.model_copy(update={"kept": kept})
    values: dict[str, Any] = dict.fromkeys(fields) | {"held": held, "source": ""}
    if line.kind == "labour":
        values["hours_confirmed"] = False
    else:
        # The versions before this one know only this mark.
        values["source"] = WAITING if needs_price(held) else WAITING_FOR_COST
        likely = line.suggested or Suggested()
        values["suggested"] = likely.model_copy(update={"unit_price": None})
    return line.model_copy(update=values)


def _kept_fields(line: Entry) -> set[str]:
    return set(Kept.model_fields) - (set() if line.kind == "labour" else {"quantity"})


def needs_price(held: Held) -> bool:
    """Whether the owner named or had a selling price, so that their cost alone settles nothing."""
    kept = held.kept
    return held.price or bool(kept and kept.unit_price is not None and is_owners(kept.source))


def release(line: Entry) -> Entry:
    """The line as it was before it was held."""
    if line.held is None or line.held.kept is None:
        return line
    values = {field: getattr(line.held.kept, field) for field in _kept_fields(line)}
    confirmed = line.kind == "labour" and values["quantity"] is not None
    return line.model_copy(update=values | {"held": None, "hours_confirmed": confirmed})


def is_owners(source: str) -> bool:
    """Whether a price with this source is the owner's own. One typed in the workspace has none."""
    return not source or source.startswith(YOU_WROTE)


def has_value(line: Entry) -> bool:
    """Whether the line has a price or hours now, also if they are only suggested."""
    if line.kind == "labour":
        return line.effective_quantity is not None
    likely = line.suggested.unit_price if line.suggested else None
    return any(value is not None for value in (line.unit_price, line.unit_cost, likely))


def had_value(kept: Kept) -> bool:
    """Whether the line had a price, cost or hours before it had to wait, also a suggested one."""
    known = (kept.unit_price, kept.unit_cost, kept.quantity, kept.suggested)
    return any(value is not None for value in known)


def values(line: Entry) -> set[Decimal]:
    """Every amount and quantity on the line, also what it kept aside."""
    found = {line.effective_quantity, line.unit_price, line.unit_cost}
    if line.held and (kept := line.held.kept):
        found |= {kept.quantity, kept.unit_price, kept.unit_cost}
    return {value for value in found if value is not None}


def stays(said: str, question: str, line: Entry, others: Sequence[Entry]) -> bool:
    """Whether the owner says that the old price stays, as in "never mind" or "leave it".

    If they only said yes, `question` is what the chat asked before.
    """
    spoken = re.split(r"(?<=[.!?;])", plain(question or said))
    if question:  # only the last one counts, and only if it leaves no choice
        asked = next((text for text in reversed(spoken) if text.endswith("?")), "")
        old = _STAY.search(asked) and _OLD.search(asked) and not _OR_NEW.search(asked)
        found = [asked] if old else []
    else:
        found = [text for text in spoken if _KEEP.search(text)]
    return any(not names_another(text, line, others) for text in found)


def drops_change(said: str, line: Entry, others: Sequence[Entry]) -> bool:
    """Whether the owner takes a change back, as in "never mind the discount"."""
    spoken = re.split(r"(?<=[.!?;])", plain(said))
    return any(
        _NO_CHANGE.search(text.strip()) and not names_another(text, line, others) for text in spoken
    )
