"""What the owner's answers in the chat mean for the lines of a quote (ADR-0042).

`owner_words` reads one number from the owner's words. This decides which of their messages and
numbers count for the current quote, and which price of a line is theirs. No I/O.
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
    holds,
    number_at,
    read,
    unused,
    wants_markup,
)
from estimator.tools.render import WAITING, WAITING_FOR_COST, hide_quotes, number_shown
from estimator.workspace.documents import Document, Entry, Said, Suggested
from estimator.workspace.suggest import IDENTIFIER
from estimator.workspace.vehicle import numbers_written

YOU_WROTE = "You wrote "
AND = " · "  # between the user's words for a price and for the cost of the same line
PLUS_MARKUP = ", plus markup"


class ToolError(Exception):
    """The model can fix this or tell the user. The message goes back to it."""


class RefusedNumberError(ToolError):
    """The app could not use a number of the owner's for the line. `number` is None if it could
    not even be read."""

    def __init__(self, message: str, code: Code | Literal["used"], number: Number | None) -> None:
        super().__init__(message)
        self.code, self.number = code, number


# Refusals that tell of another price for the line, after it already took one from this message.
ANOTHER_PRICE = {"not_one", "change", "several", "work"}


def clean(text: str) -> str:
    """Drop anything shaped like a VIN, phone number or email from a shop record."""
    return IDENTIFIER.sub("[removed]", text)


def held(line: Entry, message: int, source: str = WAITING) -> Entry:
    """The line without any price, until the owner gives one that the app can use.

    Where their cost was read from stays, so that it comes back beside the price.
    """
    likely = line.suggested or Suggested()
    values: dict[str, Any] = {"unit_price": None, "unit_cost": None, "markup_percent": None}
    values |= {"source": source, "said": Said(message=message)}
    values["suggested"] = likely.model_copy(update={"unit_price": None})
    return line.model_copy(update=values)


def has_price(line: Entry) -> bool:
    """Whether the line has any price now, also one that is only suggested."""
    likely = line.suggested.unit_price if line.suggested else None
    return any(value is not None for value in (line.unit_price, line.unit_cost, likely))


def own_price(line: Entry) -> bool:
    """Whether this kind of line has a price of its own. Labor and customer parts don't."""
    return line.kind not in ("labour", "customer_supplied")


class Answers:
    """The owner's messages in one chat, and the reply before each as they saw it."""

    def __init__(self, said: Sequence[str], asked: Sequence[str]) -> None:
        self.said = said
        self._asked = [*asked, *[""] * (len(said) - len(asked))]
        self.latest = max(len(said) - 1, 0)
        # Where the words for a quote begin, if this reply started it after another one.
        self.begun: dict[int, int] = {}
        self.accepted: set[Decimal] = set()  # numbers in a yes, which are no new prices
        # Lines, by quote and line ID, that wait only because the model took a cost for a selling
        # price, with that number. The same number as a cost settles them.
        self.mixed_up: dict[tuple[int, str], tuple[int, int]] = {}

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
            raise RefusedNumberError(str(exc), exc.code, None) from None
        question = hide_quotes(self._asked[number.at], by_user=False)
        if problem := clash(number, kind, line, others, question):
            raise RefusedNumberError(clean(problem), problem.code, number)
        # "Clutch and brakes, 10 hours" is not 10 hours on both, and "go 450 on that" one price.
        used = {(each.at, each.place) for other in others for each in self._numbers(other)}
        if not number.each and (number.at, number.place) in used:
            ask = "how to split it" if kind == "hours" else "what each one costs"
            raise RefusedNumberError(
                f"Another line already uses that number. Ask {ask}.", "used", number
            )
        return number

    def number(self, spot: Said | None, value: Decimal | None) -> Number | None:
        """The owner's number behind this value, unless the value or the message changed since."""
        if spot is None or spot.number is None:
            return None
        number = number_at(self.said, spot.message, spot.number, each=spot.each)
        return number if number and number.value == value else None

    def _numbers(self, line: Entry) -> list[Number]:
        value = line.quantity if line.kind == "labour" else line.unit_price
        return [number for number in (self.number(line.said, value), self.cost(line)) if number]

    def cost(self, line: Entry) -> Number | None:
        """The owner's number behind the cost, also while the line waits for their price."""
        spot = line.cost_said
        if line.source == WAITING and spot is not None and spot.number is not None:
            return number_at(self.said, spot.message, spot.number, each=spot.each)
        return self.number(spot, line.unit_cost)

    # --- Whose price it is ------------------------------------------------------------

    def is_theirs(self, line: Entry) -> bool:
        """Whether the owner gave this price earlier, in the workspace or as a selling price."""
        # A typed price has no source. One from the inventory has a catalogue ID.
        typed = line.unit_price is not None and not (line.source or line.catalogue_id)
        price = self.number(line.said, line.unit_price)
        return typed or (price is not None and price.at < self.latest and price.says_selling())

    def is_retry(self, line: Entry, words: str, refused: RefusedNumberError) -> bool:
        """Whether the line has its price from this message, and the refusal is no other price."""
        price = self.number(line.said, line.unit_price)
        if price is None or price.at != self.latest:
            return False
        return refused.code not in ANOTHER_PRICE or holds(words, price)

    def joins(self, quote: int, line: Entry, cost: Number) -> bool:
        """Whether a cost goes beside a price that the owner gave, instead of setting one.

        A lower cost does, and so does any cost in the message that says "sell it at $450". After
        "the kit is $285", "no, $285 is my cost" is a correction. Anything else could mean either,
        so the owner is asked.
        """
        if line.source == WAITING:
            mixed_up = self.mixed_up.get((quote, line.line_id))
            if mixed_up == (cost.at, cost.place):
                return False
            raise ToolError(
                "The user named a selling price for this line that the app could not use, so its "
                "cost alone can't price it. Leave the line open and ask what to charge: a price, "
                "such as \u201c$450 each\u201d, or their cost plus markup."
            )
        typed = not line.source  # in the workspace, where a new price has no source
        if line.unit_price is None or not (typed or line.source.startswith(YOU_WROTE)):
            return False
        if not typed:
            price = self.number(line.said, line.unit_price)
            sold = price is not None and price.says_selling()
            if cost.value < line.unit_price or (price and sold and price.at == cost.at):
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
        theirs = line.unit_price is not None and (
            not line.source or line.source.startswith(YOU_WROTE)
        )
        if not theirs and line.source != WAITING:
            return
        since = line.said.message + 1 if line.said else self.latest
        if any(wants_markup(message) for message in self.said[since:]):
            return
        if line.said and line.said.message == self.latest:
            raise ToolError(
                "The user gave a selling price in the same message, so it stays. Use "
                "supplier_cost for what the shop pays."
            )
        raise ToolError(
            "The user gave a selling price, and did not say to charge their cost plus markup "
            "instead. Ask which to charge."
        )

    # --- What no line took -------------------------------------------------------------

    def not_used(self, doc: Document) -> list[Unused]:
        """The prices and times in the latest message that are nowhere on the quote."""
        if not self.said:
            return []
        used = {
            number.place
            for line in doc.lines
            for number in self._numbers(line)
            if number.at == self.latest
        }
        question = hide_quotes(self._asked[self.latest], by_user=False)
        texts = [doc.vehicle, doc.brief, *(f"{ln.description} {ln.code}" for ln in doc.lines)]
        known = numbers_written(texts) | self.accepted
        known |= {count for line in doc.lines if (count := line.effective_quantity) is not None}
        return [
            number
            for number in unused(self.said[self.latest], used, doc.lines, question)
            if number.value not in (self.accepted if number.is_time is False else known)
        ]

    def outdated(self, doc: Document) -> dict[str, str]:
        """The lines that the unused prices name, and what each has to wait for now."""
        lines: dict[str, str] = {}
        for left in self.not_used(doc) if not self.begun else ():
            # After a new quote in this message, the price may be for the one before.
            named = [line for line in doc.lines if line.line_id in left.lines]
            # A total for several can't be finished while one of them waits for it.
            sold = "selling_price" in left.kinds and not any(map(self._just_held, named))
            for line in named:
                if self._is_outdated(line, left, sold=sold):
                    waits = sold or lines.get(line.line_id) == WAITING
                    lines[line.line_id] = WAITING if waits else WAITING_FOR_COST
        return lines

    def _just_held(self, line: Entry) -> bool:
        return line.source == WAITING and line.said == Said(message=self.latest)

    def _is_outdated(self, line: Entry, left: Unused, *, sold: bool) -> bool:
        """Whether the line shows another price than the one that the owner just wrote for it."""
        if left.is_time or not own_price(line) or line.source == WAITING or self.is_theirs(line):
            return False
        if not (has_price(line) or sold):
            return False
        if left.value is not None and left.value in (line.unit_price, line.unit_cost):
            return False
        price = self.number(line.said, line.unit_price)
        cost = self.cost(line)
        if left.kinds == {"supplier_cost"} and price:
            return False  # a cost never replaces the owner's price
        fresh = (price, None if sold else cost)  # "costs me 285, sell it for 450"
        return not any(number and number.at == self.latest for number in fresh)
