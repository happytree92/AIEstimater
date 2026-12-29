"""What the owner's answers in the chat mean for the lines of a quote (ADR-0042).

`owner_words` reads one number from the owner's words. This decides which of their messages and
numbers count for the current quote, and which lines have to wait for a clear one. No I/O.

One rule keeps a price from getting lost: whatever the app refuses for a line holds that line,
readable or not, until the owner settles it. The only exceptions are words that say how many, that
are about the vehicle or the shop's rate, or that the owner never wrote.
"""

import re
from collections.abc import Sequence, Set
from decimal import Decimal

from estimator.tools.agreed import doubt
from estimator.tools.held import (
    drops_change,
    had_value,
    hold,
    release,
    stays,
    values,
)
from estimator.tools.if_needed_words import (
    Shown,
    leaves_alone,
    not_included,
    not_marked,
    speaks_of,
)
from estimator.tools.items import names
from estimator.tools.line_markup import LineMarkup, line_markups, read_line_markup
from estimator.tools.owner_words import (
    Number,
    Quoted,
    RefusedError,
    Told,
    Unused,
    VehicleError,
    clash,
    number_at,
    numbers,
    quoted,
    read,
    rejected,
    unused,
    without_sizes,
)
from estimator.tools.price_words import (
    What,
    asks_whole,
    is_on_it,
    kinds_in,
    picks_whole,
    says_whole,
    takes_off,
    wants_markup,
)
from estimator.tools.rate_words import (
    Known,
    Rate,
    Which,
    is_said_as_rate,
    may_be_labor_rate,
    rate_places,
    read_rate,
)
from estimator.tools.render import ALSO_HAD, WAITING, hide_quotes, number_shown
from estimator.workspace.documents import (
    Document,
    Entry,
    Held,
    Kept,
    Said,
    Suggested,
    is_owners,
    needs_price,
)
from estimator.workspace.suggest import IDENTIFIER
from estimator.workspace.vehicle import Car, numbers_written

AND = " · "  # between the user's words for a price and for the cost of the same line

_CAR_WORD = re.compile(r"[a-z0-9][a-z0-9.-]*")


class ToolError(Exception):
    """The model can fix this or tell the user. The message goes back to it."""


class RefusedNumberError(ToolError):
    """The app could not use the owner's words for this line."""

    def __init__(
        self,
        message: str,
        line: Entry,
        kind: What,
        words: str,
        *,
        holds: bool = True,
        beside: Sequence[Unused] = (),
    ) -> None:
        super().__init__(message)
        self.line, self.kind, self.words, self.holds = line, kind, words, holds
        self.beside = beside  # what the AI passed over in the same message


def clean(text: str) -> str:
    """Drop anything shaped like a VIN, phone number or email from a shop record."""
    return IDENTIFIER.sub("[removed]", text)


def own_price(line: Entry) -> bool:
    """Whether this kind of line has a price of its own. Labor and customer parts don't."""
    return line.kind not in ("labour", "customer_supplied")


def _names(lines: Sequence[Entry]) -> list[str]:
    return [line.description for line in lines]


class Answers:
    """The owner's messages in one chat, and the reply before each as they saw it."""

    def __init__(self, said: Sequence[str], asked: Sequence[str]) -> None:
        self.said = said
        self._asked = [*asked, *[""] * (len(said) - len(asked))]
        self.latest = max(len(said) - 1, 0)
        # Where the words for a quote begin, if this reply started it after another one.
        self.begun: dict[int, int] = {}
        # What this reply refused: the quote, the line, what holds it, and the prices in the words.
        self._refused: list[tuple[int, Entry, Held, list[Unused]]] = []
        self._not_said: set[str] = set()  # lines for which the AI quoted other words
        self._work: frozenset[str] = frozenset()  # the words that name the work of the quote
        self._rates: set[int] = set()  # the numbers in the latest message that are now a rate
        self._line_markups: set[int] = set()  # those that are now the markup of one line
        self.accepted: set[Decimal] = set()  # numbers in a yes, which are no new prices
        self._car: frozenset[str] = frozenset()  # the words of its vehicle
        self.numbered: Sequence[Entry] = ()  # the lines as the last reply showed them, if still so
        self.before: Document | None = None  # the quote as it was when this reply began

    def about(self, car: Car | None, work: str = "") -> None:
        """Read the messages for this vehicle and work. Numbers in the car's name are no prices."""
        self._work = frozenset(names(work))
        self._car = frozenset(_CAR_WORD.findall(car.text().casefold())) if car else frozenset()
        told = [Told(said) for said in self.said]
        for said in told:
            said.car = car
        self.said = told

    def placed(self, line: Entry) -> Entry:
        """The line, with a hold that has no message in this chat as one from before the latest.

        0.11.0 left only a mark on a line that waits for a selling price. And the owner may have
        edited an earlier message, which ends the chat there.
        """
        held, before = line.held, max(self.latest - 1, 0)
        if held is None and line.source == WAITING and own_price(line):
            if line.unit_price is None and line.unit_cost is None:
                return line.model_copy(update={"held": Held(message=before, price=True)})
        elif held and held.message > self.latest:
            moved = held.model_copy(update={"message": before, "numbers": ()})
            line = line.model_copy(update={"held": moved})
        return line.without_kept() if self._is_rejected(line) else line

    def _is_rejected(self, line: Entry) -> bool:
        """Whether the owner took back what a waiting line kept: "skip the 450"."""
        if line.held is None or (kept := line.held.kept) is None:
            return False
        spots = [spot.message for spot in (kept.said, kept.cost_said) if spot]
        later = self.said[min(spots, default=-1) + 1 :]
        return any(
            rejected(said) & {kept.quantity, kept.unit_price, kept.unit_cost} for said in later
        )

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
        if self.said and doubt(words, self.said[-1]) is None:
            raise ToolError("That is a yes, and no number. Use accept, or ask.")
        try:
            number = read(words, self.said, line.description, since=self._since(quote))
        except VehicleError as exc:
            raise ToolError(str(exc)) from None  # nothing was said about this line
        except RefusedError as exc:
            raise RefusedNumberError(str(exc), line, kind, words) from None
        if self._use((number.at, number.place), [line, *others]) == "rate":
            raise ToolError(
                "That number is a rate for the whole quote, and no price or hours of a line."
            )
        # An answer to "What sales tax rate should I use?" is no price, unless its words say so.
        # "130 is what we charge" can be the rate, so that word says nothing here.
        own = names(number.clause) & names(line.description) or kinds_in(
            number.clause.replace("charge", " ")
        )
        is_time = kind == "hours" and number.message.amounts[number.place].kind == "hours"
        asked = self._asked[number.at]
        on_quote = set().union(*(names(one.description) for one in (line, *others)))
        if not (own or is_time) and is_said_as_rate(
            self.said[number.at], asked, number.place, items=on_quote
        ):
            raise ToolError("That answers a question about a rate. Ask what this line costs.")
        if number.value in rejected(self.said[number.at]):
            raise RefusedNumberError(
                "The user rejects that number in the same message. Ask what it is now.",
                line,
                kind,
                words,
            )
        whole = self._is_whole(line, number, kind, others)
        if whole is False:
            raise RefusedNumberError(
                f"The user wanted a change on this line before, so that number may be the "
                f"new {'time' if kind == 'hours' else 'price'} or the size of the change. Ask "
                f"one question, without the number: \u201cIs that the new "
                f"{'time' if kind == 'hours' else 'price'} or the amount off?\u201d",
                line,
                kind,
                words,
            )
        if not whole and self._is_withdrawn(line, number, others):
            raise ToolError(
                "That number is a change that the user spoke of before, and not what this line "
                "costs or takes. Ask for the whole price or time."
            )
        question = hide_quotes(self._asked[number.at], by_user=False)
        if problem := clash(number, kind, line, others, question):
            raise RefusedNumberError(clean(problem), line, kind, words, holds=problem.holds)
        # "Clutch and brakes, 10 hours" is not 10 hours on both, and "go 450 on that" one price.
        used = any((number.at, number.place) in self._places(other) for other in others)
        if used and not number.each:
            ask = "how to split it" if kind == "hours" else "what each one costs"
            sentence = f"Another line already uses that number. Ask {ask}."
            raise RefusedNumberError(sentence, line, kind, words)
        if line.held and number.at < line.held.message:
            raise ToolError(
                "The user said something else about this line since then. Ask what it is now."
            )
        if not self._is_picked(number) and self._is_unsettled(line, number, kind, others):
            raise ToolError(
                "In that message the user wrote something else about this line too, and it is "
                "still open. If their latest message gives the number, quote that one. Otherwise "
                "ask for the one number that counts now."
            )
        return number

    def rate(self, doc: Document, which: Which, words: str, *, is_set: bool) -> Rate:
        """The tax rate, labor rate or markup in the owner's latest message."""
        known = self._known(self.latest, doc.lines)
        try:
            rate = read_rate(words, self.said, which, self._asked, is_set=is_set, known=known)
        except RefusedError as exc:
            raise ToolError(str(exc)) from None
        if any(self._use((self.latest, place), doc.lines) == "line" for place in rate.places):
            raise ToolError("That number is a price or the hours of a line. Ask for the rate.")
        self._rates |= rate.places
        return rate

    def line_markup(self, doc: Document, line: Entry, words: str) -> LineMarkup:
        """The markup for this line alone in the owner's latest message."""
        if not self.said:
            raise ToolError("The user gave no markup. Ask.")
        said, reply, taken = self.said[-1], self._asked[self.latest], self._taken(doc.lines)
        try:
            own = read_line_markup(words, said, reply, line, doc.lines, taken)
        except RefusedError as exc:
            raise ToolError(clean(str(exc))) from None
        if own.places & self._rates:
            raise ToolError("That number is the markup of the whole quote. Ask for this line's.")
        self._line_markups |= own.places
        return own

    def is_only_markup(self, held: Held, lines: Sequence[Entry]) -> bool:
        """Whether a line waits for nothing but the markup that it has by now."""
        return bool(held.numbers) and self._markup_places(held.message, lines) >= {*held.numbers}

    def is_if_needed(
        self, quote: int, words: str, line: Entry, others: Sequence[Entry], *, is_first: bool
    ) -> bool:
        """Whether the owner said that a new line is only if needed.

        The latest message says so. When the quote `is_first` made, the message that named the line
        first may say so too: the chat had to ask for the car. Then the app has to understand every
        message after it, and none may be about the line. Once there is a quote, old words don't
        count, because the owner may have put the line in the total since.
        """
        name, rest, shown = line.description, _names(others), self._shown(line)
        first = self._since(quote) if is_first else self.latest
        for at in range(first, len(self.said)):
            said, reply = self.said[at], hide_quotes(self._asked[at], by_user=False)
            if at == self.latest or speaks_of(said, name, rest, reply):
                return not_marked(words, said, name, rest, reply, shown) is None and all(
                    leaves_alone(
                        self.said[later],
                        name,
                        rest,
                        hide_quotes(self._asked[later], by_user=False),
                        shown,
                    )
                    for later in range(at + 1, len(self.said))
                )
        return False

    def moves(self, words: str, line: Entry, others: Sequence[Entry], *, marks: bool) -> str | None:
        """Why the latest message doesn't mark this line, or put it in the total. None if so."""
        check = not_marked if marks else not_included
        reply = hide_quotes(self._asked[self.latest], by_user=False) if self._asked else ""
        said = self.said[self.latest] if self.said else ""
        return check(words, said, line.description, _names(others), reply, self._shown(line))

    def _shown(self, line: Entry) -> Shown:
        """The lines by their number as the owner last saw them, and the number of this one.

        There are no numbers if the quote has changed since, as on the page.
        """
        seen = self.numbered
        number = next((at for at, one in enumerate(seen, 1) if one.line_id == line.line_id), None)
        return Shown({at: one.description for at, one in enumerate(seen, 1)}, number, self._car)

    # --- One use for each number ------------------------------------------------------

    def _use(self, spot: tuple[int, int], lines: Sequence[Entry]) -> str:
        """What a number of the owner's is used for: "rate", "line" or nothing.

        The one place that decides it. A number has one use in all messages of the chat, whichever
        tool comes first. Whatever takes a number asks here before, and a new use is added here.
        """
        at, place = spot
        if any(spot in self._places(line) for line in lines):
            return "line"
        if place in self._markup_places(at, lines, is_read=True):
            return "line"
        return "rate" if place in self._rate_places(at, lines) else ""

    def _rate_places(self, at: int, lines: Sequence[Entry]) -> frozenset[int]:
        """The numbers of message `at` that are a rate, also before the AI has set it."""
        now = frozenset(self._rates) if at == self.latest else frozenset()
        return now | rate_places(self.said[at], self._asked[at], self._known(at, lines))

    def _taken(self, lines: Sequence[Entry], at: int | None = None) -> dict[int, str]:
        """Which line has each price or time of a message."""
        at = self.latest if at is None else at
        return {n.place: line.line_id for line in lines for n in self._numbers(line) if n.at == at}

    def _markup_places(
        self, at: int, lines: Sequence[Entry], *, is_read: bool = False
    ) -> frozenset[int]:
        """The numbers of message `at` that are the markup of one line.

        In the latest message only those that are set by now, or all of them if `is_read`.
        """
        own = {
            ln.markup_said.number for ln in lines if ln.markup_said and ln.markup_said.message == at
        }
        if at == self.latest:
            own |= self._line_markups
        if at != self.latest or is_read:
            found = line_markups(self.said[at], self._asked[at], lines, self._taken(lines, at))
            own |= {place for one in found for place in one.places}
        return frozenset(own)

    def _known(self, at: int, lines: Sequence[Entry]) -> Known:
        """What the app has understood of message `at`."""
        said, reply = self.said[at], self._asked[at]
        offered = reply.rpartition(ALSO_HAD)[2].partition("\n")[0] if ALSO_HAD in reply else ""
        return Known(
            places=frozenset(n.place for ln in lines for n in self._numbers(ln) if n.at == at),
            markups=self._markup_places(at, lines),
            items=frozenset().union(*(names(line.description) for line in lines)),
            parts=self._parts(lines),
            work=self._work,
            offered=frozenset(names(offered.partition(". Say")[0])),
            car=said.car if isinstance(said, Told) else None,
        )

    @staticmethod
    def _parts(lines: Sequence[Entry]) -> frozenset[str]:
        """The words that name a part, and nothing that could have a labor rate of its own."""
        parts, work = set[str](), set[str]()
        labor = [line for line in lines if line.kind == "labour"]
        for line in lines:
            if line.kind in ("part", "material"):
                parts |= names(line.description)
            elif line.kind != "labour" or len(labor) > 1:
                work |= names(line.description)
        return frozenset(parts - work)

    def _is_unsettled(
        self, line: Entry, number: Number, kind: What, others: Sequence[Entry]
    ) -> bool:
        """Whether the message that holds the line says more about it than this older number.

        In the reply to that message the line is held for the rest anyway. Later, the number alone
        would end the wait without the owner.
        """
        held = line.held
        if held is None or number.at != held.message or number.at == self.latest:
            return False
        if held.words and not held.numbers:
            return True  # for words without a number, or for an older message too
        used = {n.place for other in others for n in self._numbers(other) if n.at == number.at}
        used.add(number.place)
        if kind == "selling_price" and (kept := held.kept):
            paid = self.number(kept.cost_said, kept.unit_cost)
            used |= {paid.place} if paid and paid.at == number.at else set()
        question = hide_quotes(self._asked[number.at], by_user=False)
        found = unused(self.said[number.at], used, [line, *others], question)
        left = [one for one in found if self._may_be_for(line, one, number.at)]
        sizes = self._changes(line, others, self.latest)
        old = {one.amount for one in unused(self.said[number.at], set(), ())} | sizes
        if self._drops(line, others, self.latest, sizes) and not self._more(line, others, old):
            left = [one for one in left if not one.changes]
        if kind == "supplier_cost" and self._wants_markup(held):
            left = [one for one in left if one.may_be_cost]
        # "It costs me 285, sell it for 450": one clear cost leaves the price as it is.
        only_cost = kind == "selling_price" and len(left) == 1 and left[0].is_clear_cost
        return bool(left) and not only_cost

    def _changes(self, line: Entry, others: Sequence[Entry], end: int) -> set[Decimal]:
        """What the owner wanted on or off this line since its price or hours, before `end`."""
        changes = [one for one in self._since_given(line, others, end) if one.changes]
        return {size for one in changes for size in one.sizes}

    def _beside_changes(self, line: Entry, others: Sequence[Entry], end: int) -> list[Unused]:
        """The other numbers since then. One that only repeats a change is none."""
        sizes = self._changes(line, others, end)
        since = self._since_given(line, others, end)
        return [one for one in since if not one.changes and one.value not in sizes]

    def _since_given(self, line: Entry, others: Sequence[Entry], end: int) -> list[Unused]:
        """The numbers that may be for this line since it had a price or hours of the owner's."""
        was = line.held.kept if line.held and line.held.kept else line
        given = max((spot.message for spot in (was.said, was.cost_said) if spot), default=0)
        return [
            one
            for at in range(given, end)
            for one in self._left(at, [line, *others])
            if self._may_be_for(line, one, at)
        ]

    def _drops(self, line: Entry, others: Sequence[Entry], at: int, sizes: Set[Decimal]) -> bool:
        """Whether message `at` takes a change back, also by its size: "never mind the 40"."""
        said = without_sizes(self.said[at], sizes)
        return stays(said, "", line, others) or drops_change(said, line, others)

    def _is_withdrawn(self, line: Entry, number: Number, others: Sequence[Entry]) -> bool:
        """Whether the number only repeats a change, so that it is no price: "the 40 I said"."""
        sizes = self._changes(line, others, number.at)
        if number.value not in sizes:
            return False
        # "Add 450 for the kit" changes nothing if the kit has no price. Then "450" may be one.
        kept = line.held.kept if line.held else None
        beside = self._beside_changes(line, others, number.at)
        waits = line.held is not None and bool(beside or (kept and had_value(kept)))
        return waits or self._drops(line, others, number.at, sizes)

    def _is_whole(
        self, line: Entry, number: Number, kind: What, others: Sequence[Entry]
    ) -> bool | None:
        """Whether a number after a change is the whole price or time. "Make it 30" may be neither.

        None if there was no change. True if either meaning gives the same.
        """
        lines = [line, *others]
        was = line.held.kept if line.held and line.held.kept else line
        likely = was.suggested or Suggested()
        base = [was.unit_price, was.unit_cost, likely.unit_price]
        if line.kind == "labour":
            base = [was.quantity, likely.quantity]
        old = [value for value in base if value is not None][:1]
        if not old and line.held is None:
            return None  # nothing that could change
        before = [
            (at, one)
            for at in range(number.at)
            for one in self._left(at, lines)
            if self._may_be_for(line, one, at)
        ]
        changes = [(at, one) for at, one in before if one.changes]
        if not changes:
            return None
        last, change = changes[-1]
        # "Kit is 450 with a $50 discount". Any other number may be for something else.
        beside = [one for at, one in before if at == last and line.line_id in one.lines]
        old += [one.value for one in beside if one.value and not one.changes]
        cut = change.value if takes_off(change) else None
        if cut is not None and any(number.value == value - cut for value in old):
            return True
        found = unused(self.said[number.at], set(), lines)
        own = next((one for one in found if number.place in one.places), None)
        if own is None or own.changes or self._says_whole(line, number, own, kind, changes):
            return None
        # Nobody takes four fifths of a price off. A percentage is at most 100.
        size = Decimal(50) if change.value is None else change.value
        near = any(number.value * 5 >= value * 4 for value in old)
        if near and number.value >= size * 2:
            return None
        if not old and number.value == change.value and not takes_off(change):
            return None  # "add 450 for the kit" was its first price
        return False

    def _is_picked(self, number: Number) -> bool:
        """Whether "the new price" answers the question about the one number just before it."""
        if number.at != self.latest - 1 or len(unused(self.said[number.at], set(), ())) != 1:
            return False
        return picks_whole(hide_quotes(self._asked[self.latest], by_user=False), self.said[-1])

    def _says_whole(
        self,
        line: Entry,
        number: Number,
        own: Unused,
        kind: What,
        changes: Sequence[tuple[int, Unused]],
    ) -> bool:
        """Whether the owner's words, or the question before them, say that it is the whole."""
        asked = hide_quotes(self._asked[self.latest], by_user=False)
        # "What is the new price?" leaves "make it 30" open, but "is the new price 30?" doesn't.
        if number.at == self.latest and number.value in numbers([asks_whole(asked)]):
            return True
        if self._is_picked(number):
            return True
        sizes = {size for _, one in changes for size in one.sizes}
        least = Decimal(1 if kind == "hours" else 50)
        if is_on_it(own) and number.value < 4 * max(sizes | {least}):
            return False  # "30 on the kit"
        if rejected(self.said[number.at]) & sizes:
            return False  # "make it 30, not 40"
        each = number.each and not any("each" in one for _, one in changes)
        named = line.line_id in own.named or (kind == "hours" and "labor" in own)
        return each or says_whole(own, named=named) or kind in own.kinds

    @staticmethod
    def _may_be_for(line: Entry, one: Unused, at: int) -> bool:
        """Whether a number in message `at` that no line has may be for this. In doubt it may."""
        if one.is_time and line.kind != "labour":
            return False
        held = line.held
        holds = held and held.message == at and not one.places.isdisjoint(held.numbers)
        return not one.named or line.line_id in one.named or bool(holds and not one.lines)

    def _wants_markup(self, held: Held) -> bool:
        return any(wants_markup(message) for message in self.said[held.message + 1 :])

    def tried_again(self, line: Entry, number: Number) -> Entry:
        """The line as it was before the AI's own first try with this number was refused."""
        held = line.held
        first = held and held.message == number.at and number.place in held.numbers
        return release(line) if first else line

    def old_cost(self, line: Entry, words: str) -> Number | None:
        """The owner's cost from before the hold, for "just do my cost plus markup"."""
        held = line.held
        if held is None or held.kept is None or "supplier_cost" in kinds_in(held.words):
            return None
        said = quoted(words, self.said, ())
        newer = said and said.at >= held.message and any(one.value for one in said.prices)
        if newer or not self._wants_markup(held):
            return None
        return self.number(held.kept.cost_said, held.kept.unit_cost)

    def check_cost(self, line: Entry, cost: Number, others: Sequence[Entry]) -> None:
        """While the line waits, cost plus markup is for the latest cost that the owner gave."""
        if line.held and self._has_newer_cost(line, line.held, cost, others, len(self.said)):
            raise ToolError(
                "The user wrote another number since then that may be their cost for this line. "
                "If it is for another line, set that line first and try again. Otherwise quote "
                "that number, or ask what the item costs them now."
            )

    def _has_newer_cost(
        self, line: Entry, held: Held, cost: Number, others: Sequence[Entry], end: int
    ) -> bool:
        """Whether a message after this cost, and before `end`, may have another for the line."""
        for at in range(cost.at + 1, end):
            for one in self._left(at, [line, *others]):
                if not self._may_be_for(line, one, at) or not one.may_be_cost:
                    continue
                # "Knock 50 off the kit" holds a price. That is what the markup replaces.
                is_price = held.price and "supplier_cost" not in one.kinds
                if is_price and at == held.message and one.places <= {*held.numbers}:
                    continue
                if one.changes or one.value != cost.value:
                    return True
        return False

    def taken_back(
        self, line: Entry, words: str, kind: What, others: Sequence[Entry]
    ) -> Entry | None:
        """The line with its old price, if the owner says that it stays and nothing more for it."""
        if not self.said or not self.said[-1]:
            return None
        question = hide_quotes(self._asked[self.latest], by_user=False)
        yes = doubt(words, self.said[-1]) is None
        theirs = quoted(words, self.said, (), since=self.latest)
        sizes = self._changes(line, others, self.latest)
        last = without_sizes(self.said[-1], sizes)
        keeps = stays(last, question if yes else "", line, others)
        drops = not yes and drops_change(last, line, others)
        if not theirs or not (keeps or drops):
            return None
        held = line.held
        now = held is not None and held.message == self.latest
        old: set[Decimal | str] = {*sizes} if drops or held else set()
        again = self._left(self.latest, [line, *others])
        if held and not now:
            # "450, leave the rest the same" may give the price. "Never mind the 450" rejects it.
            before = unused(self.said[held.message], set(), ())
            gone = {one.amount for one in again if one.rejected}
            gone -= {one.amount for one in again if not one.rejected}
            old |= {one.amount for one in before if one.changes or (keeps and one.amount in gone)}
        # After "450 less 25 for the core" a plain 450 is no old change.
        old -= {one.amount for one in again if not (one.rejected or one.changes)}
        more = self._more(line, others, old)
        # "Leave it. Call me at 5" is no price, also if the AI quotes all of it.
        both = stays(without_sizes(words, sizes), "", line, others)
        if more and (both or not theirs.prices):
            raise RefusedNumberError(
                "The user wants something kept, but the same message has a number that may be for "
                "this line. If it is the new one, quote only the words with that number. If not, "
                "set the line that it is for. In doubt, ask.",
                line,
                kind,
                words,
                beside=more,
            )
        if more or (held and now and not held.numbers):
            return None  # "leave it, but take 20 off"
        if held is None:
            return line
        if held.kept is None:
            raise ToolError(
                "The old price or hours don't count any more: the user rejected that number, or "
                "it was for another quantity, item or vehicle. Ask what it is now."
            )
        if not keeps and self._is_open_beside_change(line, held.kept, others):
            raise ToolError(
                "The user takes the change back, but gave another number for this line with it. "
                "Quote that one if it is clear, or ask what counts now."
            )
        cost = self.number(held.kept.cost_said, held.kept.unit_cost)
        if cost and held.kept.unit_price is None:
            since = cost._replace(at=held.message)
            if self._has_newer_cost(line, held, since, others, self.latest):
                raise ToolError("The user gave another cost since then. Ask what to charge now.")
        if not now:
            self._refused = [one for one in self._refused if one[1].line_id != line.line_id]
            self.accepted |= {value for value in old if isinstance(value, Decimal)}
        return release(line)

    def _is_open_beside_change(self, line: Entry, kept: Kept, others: Sequence[Entry]) -> bool:
        """Whether more than a change held the line: "kit is 450 with a $50 discount".

        One clear number is no reason to wait if the line had no other price before.
        """
        rest = self._beside_changes(line, others, self.latest)
        return bool(rest) and (had_value(kept) or len(rest) > 1 or rest[0].value is None)

    def _more(self, line: Entry, others: Sequence[Entry], old: Set[Decimal | str]) -> list[Unused]:
        """What the latest message has for this line, beside "keep it" or "never mind".

        The `old` numbers, which are taken back, don't count: "never mind the $50 off".
        """
        left = self._left(self.latest, [line, *others])
        return [
            one
            for one in left
            if one.amount not in old and self._may_be_for(line, one, self.latest)
        ]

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

    # --- Whose price it is ------------------------------------------------------------

    def joins(self, line: Entry, cost: Number, words: str) -> bool:
        """Whether a cost goes beside a price that the owner gave, instead of setting one.

        It does beside one typed in the workspace, a higher one, and "sell it at $450" in the same
        message. After "the kit is $285", "no, $285 is my cost" is a correction. Anything else could
        mean either, so the owner is asked.
        """
        if line.held:
            if not needs_price(line.held):
                return False
            raise ToolError(
                "The user has not settled what to charge for this line, so its cost alone can't "
                "price it. Leave the line open. Ask which to charge: a price, such as "
                "\u201c$450 each\u201d, or their cost plus markup."
            )
        if line.unit_price is None or not is_owners(line.source):
            return False
        price = self.number(line.said, line.unit_price)
        sold = price is not None and "selling_price" in kinds_in(price.clause)
        if not line.source or cost.value < line.unit_price:
            return True
        if price and sold and price.at == cost.at:
            return True
        if cost.value == line.unit_price and not sold:
            return False
        raise RefusedNumberError(
            "The user already gave a price for this line. Ask which to charge: that price, or "
            "their cost plus markup. Then use cost_plus_markup with the same words as now.",
            line,
            "supplier_cost",
            words,
        )

    def check_markup(self, line: Entry) -> None:
        """Only the owner replaces a price of theirs by the markup, or ends the wait for one."""
        waits = line.held is not None and needs_price(line.held)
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
        # An earlier answer to "What markup should I use?" is no newer price for a line.
        used |= self._rates if at == self.latest else self._rate_places(at, lines)
        used |= self._markup_places(at, lines)
        question = hide_quotes(self._asked[at], by_user=False)
        found = unused(self.said[at], used, lines, question)
        for one in found:
            if one.places <= may_be_labor_rate(self.said[at], self._asked[at]):
                one.is_rate, one.named, one.lines = True, frozenset(), frozenset()
        return found

    def refused(self, quote: int, lines: Sequence[Entry], no: RefusedNumberError) -> Held | None:
        """What the line has to wait for now, whatever was refused. None for the exceptions."""
        said = quoted(no.words, self.said, lines, since=self._since(quote)) if no.holds else None
        if said and no.beside:
            is_price = any(one.is_price for one in no.beside)
            said = Quoted(self.latest, no.beside[0], list(no.beside), is_price)
        if said is None and no.holds:
            self._not_said.add(no.line.line_id)
        if said is None:
            return None
        rates = self._rate_places(said.at, lines)
        rates |= may_be_labor_rate(self.said[said.at], self._asked[said.at])
        prices = [one for one in said.prices if not (one.is_rate or one.places <= rates)]
        if said.prices and not prices:
            return None
        said = said._replace(prices=prices)
        changes = no.kind == "selling_price" and any(one.changes for one in said.prices)
        held = Held(
            words=said.clause[:160],
            message=said.at,
            numbers=tuple(sorted({place for one in said.prices for place in one.places})),
            price=no.kind != "hours" and (said.is_price or changes),
        )
        self._refused.append((quote, no.line, held, said.prices))
        return held

    def _freed(self, line: Entry, lines: Sequence[Entry]) -> Entry:
        """The line without its hold, if every number that holds it has its place by now.

        Also if the owner said it again for another line: "go 320 on that" was tried on the kit,
        and then "the flywheel is 320".
        """
        held = line.held
        if held is None or not held.numbers or held.message >= len(self.said):
            return line
        taken = [number for other in lines for number in self._numbers(other)]
        if {n.place for n in taken if n.at == held.message}.issuperset(held.numbers):
            return release(line)
        words = unused(self.said[held.message], set(), lines)
        waits = [one for one in words if one.places & {*held.numbers}]
        later = {n.value for n in taken if n.at > held.message}
        if any(o.value not in later or o.changes or line.line_id in o.named for o in waits):
            return line
        return release(line) if waits else line

    def _still_refused(self, quote: int, line: Entry, lines: Sequence[Entry]) -> Entry:
        """The line, held for what this reply refused if any of it is still open."""
        refused = [
            (held, prices)
            for of_quote, one, held, prices in self._refused
            if (of_quote, one.line_id, one.description) == (quote, line.line_id, line.description)
        ]
        if not refused or (line.held and not line.held.numbers):
            return line
        line = release(line)
        price, cost = self._is_fresh(line), self._is_fresh(line, cost=True)
        taken = [number for other in lines for number in self._numbers(other)]
        for held, prices in refused:
            used = {number.place for number in taken if number.at == held.message}
            if held.price and cost and not price and line.cost_said:
                used -= {line.cost_said.number}  # "it costs me $285, sell it at that"
            left = [one for one in prices if not one.places <= used]
            only_cost = price and all(one.kinds == {"supplier_cost"} for one in left)
            if not prices or (left and not only_cost):
                beside = held.price or (cost and not price)
                line = hold(line, held.model_copy(update={"price": beside}))
        return line

    def not_used(self, doc: Document) -> list[Unused]:
        """The prices and times in the latest message that are nowhere on the quote."""
        if not self.said:
            return []
        before = {line.line_id: line for line in (self.before or doc).lines}
        names = [doc.brief, *(f"{line.description} {line.code}" for line in doc.lines)]
        of_car = numbers_written([doc.vehicle])
        known = of_car | numbers(names)  # "kit for a 350 small block"

        def is_known(one: Unused) -> bool:
            if one.value is None or one.value in self.accepted:
                return one.value is not None
            if one.changes and " too " not in one:  # "is 450 too much?" names the price itself
                return False
            # Its place in "Silverado 1500" says so already, but "water pump 1500" is a price.
            priced = doc.car is not None and one.named and one.value in of_car
            if one.is_time is None and one.value in known and not one.no_count and not priced:
                return True
            if not one.named and one.value in {ln.effective_quantity for ln in doc.lines}:
                return True
            # "10 is too much, do 8" repeats the old hours. "Is the kit still 450?"
            lines = [
                line
                for line in doc.lines
                if line.line_id in one.named
                or (not one.named and values(line) != values(before.get(line.line_id, line)))
            ]
            old = (before[line.line_id] for line in lines if line.line_id in before)
            if one.no_count:  # the AI may have taken the price of one item for how many of another
                return any(one.value in (ln.unit_price, ln.unit_cost) for ln in (*lines, *old))
            return any(one.value in values(line) for line in (*lines, *old))

        return [one for one in self._left(self.latest, doc.lines) if not is_known(one)]

    def settled(self, quote: int, doc: Document) -> Document:
        """The quote at the end of a reply.

        A line is free if the number that held it found its place after all. A fresh price doesn't
        excuse what was refused beside it, and what the AI left out holds the lines that it names.
        """
        lines = {
            line.line_id: self._freed(self._still_refused(quote, line, doc.lines), doc.lines)
            for line in doc.lines
        }
        doc = doc.model_copy(update={"lines": tuple(lines.values())})
        if self.begun:
            return doc  # the price may be for the quote before, in the same message
        for one in self.not_used(doc):
            named = self._held_by(one, doc.lines)
            # A total for several can't be finished while one of them waits for it.
            waits = any(
                ln.held and ln.held.price and ln.held.message == self.latest for ln in named
            )
            for line in named:
                if self._is_outdated(line, one):
                    # "450 for the kit, my cost is 285": then the 450 is the price.
                    price = one.is_price or one.changes or self._is_fresh(line, cost=True)
                    held = Held(
                        words=str(one)[:160],
                        message=self.latest,
                        numbers=tuple(sorted(one.places)),
                        price=price and not waits and line.kind != "labour",
                    )
                    lines[line.line_id] = hold(line, held)
        return doc.model_copy(update={"lines": tuple(lines.values())})

    def _held_by(self, left: Unused, lines: Sequence[Entry]) -> list[Entry]:
        """The lines that wait for a price or time that nothing took."""
        if left.lines:
            return [line for line in lines if line.line_id in left.lines]
        if left.corrects or left.changes:
            # "Kit is 450 with a $50 discount", or "with a $50 discount the kit is 450".
            for place in (min(left.places) - 1, max(left.places) + 1):
                if beside := [ln for ln in lines if (self.latest, place) in self._places(ln)]:
                    return beside
        return [line for line in lines if line.line_id in self._not_said and not left.named]

    def _places(self, line: Entry) -> set[tuple[int, int]]:
        return {(number.at, number.place) for number in self._numbers(line)}

    def _is_fresh(self, line: Entry, *, cost: bool = False) -> bool:
        """Whether the owner gave the price or hours, or the cost, in the latest message."""
        value = line.quantity if line.kind == "labour" else line.unit_price
        spot, value = (line.cost_said, line.unit_cost) if cost else (line.said, value)
        number = self.number(spot, value)
        return number is not None and number.at == self.latest

    def _is_outdated(self, line: Entry, left: Unused) -> bool:
        """Whether the line has another price or time than the one the owner just wrote for it."""
        if line.kind == "customer_supplied" or (line.held and line.held.message == self.latest):
            return False
        if left.corrects or left.changes:
            return True
        if self._is_fresh(line):
            return False
        if left.kinds != {"supplier_cost"}:
            return True
        # A cost never replaces the owner's price, nor the cost that the message gave.
        theirs = line.unit_price is not None and is_owners(line.source)
        waits = line.held is not None and needs_price(line.held)
        return not (theirs or waits or self._is_fresh(line, cost=True))
