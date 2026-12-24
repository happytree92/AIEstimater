"""What the owner's answers in the chat mean for the lines of a quote (ADR-0042).

`owner_words` reads one number from the owner's words. This decides which of their messages and
numbers count for the current quote, and which lines have to wait for a clear one. No I/O.

One rule keeps a price from getting lost: every price or time that the app couldn't use holds the
lines that it was for, whatever they had before, until the owner gives a clear one.
"""

from collections.abc import Sequence
from decimal import Decimal
from typing import Any, Literal

from estimator.tools.owner_words import (
    Code,
    Number,
    RefusedError,
    Unused,
    What,
    clash,
    number_at,
    numbers,
    places,
    read,
    unused,
    wants_markup,
)
from estimator.tools.render import WAITING, WAITING_FOR_COST, hide_quotes, number_shown
from estimator.workspace.documents import (
    YOU_WROTE,
    Document,
    Entry,
    Held,
    Kept,
    Said,
    Suggested,
)
from estimator.workspace.suggest import IDENTIFIER
from estimator.workspace.vehicle import numbers_written

AND = " · "  # between the user's words for a price and for the cost of the same line
PLUS_MARKUP = ", plus markup"


class ToolError(Exception):
    """The model can fix this or tell the user. The message goes back to it."""


class RefusedNumberError(ToolError):
    """The app could not use a number of the owner's for this line."""

    def __init__(
        self, message: str, code: Code | Literal["used"], line: Entry, kind: What, words: str
    ) -> None:
        super().__init__(message)
        self.code, self.line, self.kind, self.words = code, line, kind, words


def clean(text: str) -> str:
    """Drop anything shaped like a VIN, phone number or email from a shop record."""
    return IDENTIFIER.sub("[removed]", text)


def hold(line: Entry, held: Held) -> Entry:
    """The line without its price or hours, until the owner gives a clear one.

    What it said before is kept aside, to show what the owner's words were about.
    """
    if old := line.held:
        # What it waited for before is still open, also if this number finds its place elsewhere.
        again = old.message == held.message and old.numbers and held.numbers
        numbers = (*old.numbers, *held.numbers) if again else ()
        both = {"kept": old.kept, "price": held.price or old.price, "numbers": numbers}
        held = held.model_copy(update=both | {"words": old.words or held.words})
    fields = set(Kept.model_fields) - (set() if line.kind == "labour" else {"quantity"})
    if line.held is None:
        kept = Kept.model_validate(line.model_dump(include=fields))
        theirs = line.unit_price is not None and is_owners(line.source)
        held = held.model_copy(update={"kept": kept, "price": held.price or theirs})
    values: dict[str, Any] = dict.fromkeys(fields) | {"held": held, "source": ""}
    if line.kind == "labour":
        values["hours_confirmed"] = False
    else:
        # The versions before this one know only this mark.
        values["source"] = WAITING if held.price else WAITING_FOR_COST
        likely = line.suggested or Suggested()
        values["suggested"] = likely.model_copy(update={"unit_price": None})
    return line.model_copy(update=values)


def release(line: Entry) -> Entry:
    """The line as it was before it was held."""
    if line.held is None or line.held.kept is None:
        return line
    fields = set(Kept.model_fields) - (set() if line.kind == "labour" else {"quantity"})
    values = {field: getattr(line.held.kept, field) for field in fields}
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


def own_price(line: Entry) -> bool:
    """Whether this kind of line has a price of its own. Labor and customer parts don't."""
    return line.kind not in ("labour", "customer_supplied")


def _values(line: Entry) -> set[Decimal]:
    """Every amount and quantity on the line, also what it kept aside."""
    found = {line.effective_quantity, line.unit_price, line.unit_cost}
    if line.held and (kept := line.held.kept):
        found |= {kept.quantity, kept.unit_price, kept.unit_cost}
    return {value for value in found if value is not None}


class Answers:
    """The owner's messages in one chat, and the reply before each as they saw it."""

    def __init__(self, said: Sequence[str], asked: Sequence[str]) -> None:
        self.said = said
        self._asked = [*asked, *[""] * (len(said) - len(asked))]
        self.latest = max(len(said) - 1, 0)
        # Where the words for a quote begin, if this reply started it after another one.
        self.begun: dict[int, int] = {}
        self.accepted: set[Decimal] = set()  # numbers in a yes, which are no new prices
        self.before: Document | None = None  # the quote as it was when this reply began

    # --- Reading ---------------------------------------------------------------------

    def _since(self, quote: int) -> int:
        """The first message that counts for this quote. What was said for the car before doesn't.

        What came before the first quote counts for it: the chat may have asked for the car first.
        """
        if quote in self.begun:
            return self.begun[quote]
        shown = [number_shown(reply) for reply in self._asked]
        if quote in shown:
            first = shown.index(quote)
            return first - 1 if any(shown[:first]) else 0
        return max((at for at, other in enumerate(shown) if other), default=0)

    def heard(
        self, quote: int, words: str, kind: What, line: Entry, others: Sequence[Entry]
    ) -> Number:
        """The number in the owner's words, if it can be what the model takes it for."""
        try:
            number = read(words, self.said, line.description, since=self._since(quote))
        except RefusedError as exc:
            raise RefusedNumberError(str(exc), exc.code, line, kind, words) from None
        question = hide_quotes(self._asked[number.at], by_user=False)
        if problem := clash(number, kind, line, others, question):
            raise RefusedNumberError(clean(problem), problem.code, line, kind, words)
        # "Clutch and brakes, 10 hours" is not 10 hours on both, and "go 450 on that" one price.
        used = {(each.at, each.place) for other in others for each in self._numbers(other)}
        if not number.each and (number.at, number.place) in used:
            ask = "how to split it" if kind == "hours" else "what each one costs"
            sentence = f"Another line already uses that number. Ask {ask}."
            raise RefusedNumberError(sentence, "used", line, kind, words)
        if line.held and number.at < line.held.message:
            raise ToolError(
                "The user said something else about this line since then. Ask what it is now."
            )
        return number

    def number(self, spot: Said | None, value: Decimal | None) -> Number | None:
        """The owner's number behind this value, unless the value or the message changed since."""
        if spot is None:
            return None
        number = number_at(self.said, spot.message, spot.number, each=spot.each)
        return number if number and number.value == value else None

    def _numbers(self, line: Entry) -> list[Number]:
        """The owner's numbers on this line, also those that it kept aside."""
        value = line.quantity if line.kind == "labour" else line.unit_price
        found = [self.number(line.said, value), self.number(line.cost_said, line.unit_cost)]
        if line.held and (kept := line.held.kept):
            value = kept.quantity if line.kind == "labour" else kept.unit_price
            found += [self.number(kept.said, value), self.number(kept.cost_said, kept.unit_cost)]
        return [number for number in found if number]

    def _is_fresh(self, number: Number | None) -> bool:
        return number is not None and number.at == self.latest

    # --- Whose price it is ------------------------------------------------------------

    def joins(self, line: Entry, cost: Number) -> bool:
        """Whether a cost goes beside a price that the owner gave, instead of setting one.

        It does beside one typed in the workspace, a higher one, and "sell it at $450" in the same
        message. After "the kit is $285", "no, $285 is my cost" is a correction. Anything else could
        mean either, so the owner is asked.
        """
        if line.held:
            if not line.held.price:
                return False
            raise ToolError(
                "The user named a selling price for this line that the app could not use, so its "
                "cost alone can't price it. Leave the line open and ask what to charge: a price, "
                "such as \u201c$450 each\u201d, or their cost plus markup."
            )
        if line.unit_price is None or not is_owners(line.source):
            return False
        price = self.number(line.said, line.unit_price)
        sold = price is not None and price.says_selling()
        if not line.source or cost.value < line.unit_price:
            return True
        if price and sold and price.at == cost.at:
            return True
        if cost.value == line.unit_price and not sold:
            return False
        raise ToolError(
            "The user already gave a price for this line. Ask which to charge: that price, or "
            "their cost plus markup. Then use cost_plus_markup with the same words as now, or "
            "leave the price as it is."
        )

    def check_markup(self, line: Entry) -> None:
        """Only the owner replaces a price of theirs by the markup, or ends the wait for one."""
        waits = line.held is not None and line.held.price
        if not waits and (line.unit_price is None or not is_owners(line.source)):
            return
        last = line.held or line.said
        since = last.message + 1 if last else self.latest
        if any(wants_markup(message) for message in self.said[since:]):
            return
        if since > self.latest:
            raise ToolError(
                "The user gave a selling price in the same message, so it stays. Use "
                "supplier_cost for what the shop pays."
            )
        raise ToolError(
            "The user gave a selling price, and did not say to charge their cost plus markup "
            "instead. Ask which to charge."
        )

    # --- What no line could take -------------------------------------------------------

    def _left(self, at: int, lines: Sequence[Entry]) -> list[Unused]:
        """The prices and times in a message that no line has."""
        used = {n.place for line in lines for n in self._numbers(line) if n.at == at}
        question = hide_quotes(self._asked[at], by_user=False)
        return unused(self.said[at], used, lines, question)

    def refused(
        self, quote: int, lines: Sequence[Entry], no: RefusedNumberError
    ) -> dict[str, Held]:
        """The lines that a refused price or time was for, and what each has to wait for.

        None if its words hold only numbers that have their place on the quote, as after a second
        try by the model, or none that is a price or a time.
        """
        if not self.said:
            return {}
        found = places(no.words, self.said, since=self._since(quote))
        at, inside = found or (self.latest, None)
        left = [one for one in self._left(at, lines) if inside is None or one.places & inside]
        selling = no.kind == "selling_price"
        if not left and no.code == "kind" and selling and inside:
            left = self._sold_at_cost(at, inside, no.line, lines)
        if not left:
            return {}
        price = any(one.is_price for one in left) or (no.code == "change" and selling)
        is_cost = not selling or all(one.kinds == {"supplier_cost"} for one in left)
        theirs = no.line.unit_price is not None and is_owners(no.line.source)
        if is_cost and theirs and not price:
            return {}  # what the owner charges doesn't depend on it
        held = Held(
            words=" ".join(dict.fromkeys(left))[:160],
            message=self.latest,
            numbers=tuple(sorted(frozenset[int]().union(*(one.places for one in left))))
            if at == self.latest
            else (),
            price=price and no.kind != "hours",
        )
        named = frozenset[str]().union(*(one.named for one in left))
        # "The flywheel costs me $300" is not for the kit, and $48 is no time.
        other_unit = no.code in ("hours", "money") and no.line.line_id not in named
        ids = named if no.code == "line" or other_unit else frozenset[str]()
        if not other_unit and (not ids or (price and selling)):
            ids |= {no.line.line_id}
        return {line.line_id: held for line in lines if line.line_id in ids}

    def _sold_at_cost(
        self, at: int, inside: set[int], line: Entry, lines: Sequence[Entry]
    ) -> list[Unused]:
        """ "It costs me $285, sell it at that": the number of the cost is the price too."""
        words = unused(self.said[at], set(), lines)
        fresh = self._is_fresh(self.number(line.said, line.unit_price))
        return [one for one in words if one.places & inside and one.sells and not fresh]

    def not_used(self, doc: Document) -> list[Unused]:
        """The prices and times in the latest message that are nowhere on the quote."""
        if not self.said:
            return []
        before = {line.line_id: line for line in (self.before or doc).lines}
        names = [doc.brief, *(f"{line.description} {line.code}" for line in doc.lines)]
        # "Kit for a 350 small block". And a quantity that the quote has.
        known = numbers_written([doc.vehicle]) | numbers(names)
        known |= {n for line in doc.lines if (n := line.effective_quantity) is not None}

        def is_known(one: Unused) -> bool:
            if one.value is None:
                return False
            if one.value in self.accepted or (one.is_time is not False and one.value in known):
                return True
            # "10 is too much, do 8" repeats the old hours. "Is the kit still 450?"
            lines = [
                line
                for line in doc.lines
                if line.line_id in one.named
                or (not one.named and _values(line) != _values(before.get(line.line_id, line)))
            ]
            old = (before[line.line_id] for line in lines if line.line_id in before)
            return any(one.value in _values(line) for line in (*lines, *old))

        return [one for one in self._left(self.latest, doc.lines) if not is_known(one)]

    def settled(self, doc: Document) -> Document:
        """The quote at the end of a reply.

        A line that was held for a number is free if the number found its place after all. A price
        or time that the model left out holds the lines that it names.
        """
        used = {n.place for line in doc.lines for n in self._numbers(line) if n.at == self.latest}
        lines = {
            line.line_id: release(line)
            if line.held
            and line.held.message == self.latest
            and line.held.numbers
            and used.issuperset(line.held.numbers)
            else line
            for line in doc.lines
        }
        doc = doc.model_copy(update={"lines": tuple(lines.values())})
        if self.begun:
            return doc  # the price may be for the quote before, in the same message
        for left in self.not_used(doc):
            named = [lines[line] for line in left.lines]
            if left.corrects and not named:  # "sell the kit for 300, no, make it four fifty"
                named = [line for line in lines.values() if self._is_after(left, line)]
            # A total for several can't be finished while one of them waits for it.
            price = left.is_price and not any(self._waits_now(line) for line in named)
            for line in named:
                if self._is_outdated(line, left):
                    # "450 for the kit, my cost is 285": then the 450 is the price.
                    beside = self._is_fresh(self.number(line.cost_said, line.unit_cost))
                    held = Held(
                        words=str(left)[:160],
                        message=self.latest,
                        numbers=tuple(sorted(left.places)),
                        price=(price or beside) and line.kind != "labour",
                    )
                    lines[line.line_id] = hold(line, held)
        return doc.model_copy(update={"lines": tuple(lines.values())})

    def _is_after(self, left: Unused, line: Entry) -> bool:
        return any(
            number.at == self.latest and number.place == min(left.places) - 1
            for number in self._numbers(line)
        )

    def _waits_now(self, line: Entry) -> bool:
        return line.held is not None and line.held.message == self.latest and line.held.price

    def _is_outdated(self, line: Entry, left: Unused) -> bool:
        """Whether the line has another price or time than the one the owner just wrote for it."""
        if line.held and line.held.message == self.latest:
            return False
        if line.kind == "customer_supplied":
            return False
        if left.corrects:
            return True
        value = line.quantity if line.kind == "labour" else line.unit_price
        if self._is_fresh(self.number(line.said, value)):
            return False
        if left.kinds != {"supplier_cost"}:
            return True
        # A cost never replaces the owner's price, nor the cost that the message gave.
        theirs = line.unit_price is not None and is_owners(line.source)
        waits = line.held is not None and line.held.price
        return not (theirs or waits or self._is_fresh(self.number(line.cost_said, line.unit_cost)))
