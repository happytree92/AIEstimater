"""What the chat can do to a quote (DEVELOPER_PLAN §7.4, ADR-0039).

Results name parts, jobs and what is still missing. They never contain a price, so the
model can't repeat or change one. The quote itself is drawn by `render.block`.
"""

import json
import re
from collections.abc import Callable, Coroutine, Sequence
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.concurrency import run_in_threadpool

from estimator.db.models import Estimate, Part
from estimator.engine.preview import CENT, Kind, Record
from estimator.observability.logging import get_logger
from estimator.tools.agreed import doubt
from estimator.tools.meant import names, same_item, says_selling, wrong_line, wrong_meaning
from estimator.tools.render import (
    WAITING,
    WAITING_FOR_COST,
    block,
    from_a_job,
    missing,
    price,
    shows,
)
from estimator.tools.stated import About, numbers, stated_hours, stated_price, times_said
from estimator.workspace import approvals, build, history
from estimator.workspace.assistant import preferences
from estimator.workspace.catalogue import normalize
from estimator.workspace.documents import Document, Entry, Preferences, Short, Suggested, saved
from estimator.workspace.similar import (
    Charge,
    PastJob,
    last_charge,
    likely_hours,
    own_numbers,
    part_number,
    part_numbers,
    row_name,
    same_name,
    same_part,
    same_pick,
    same_request,
    same_size,
)
from estimator.workspace.suggest import IDENTIFIER
from estimator.workspace.vehicle import Car, compare, differs, same_fields, short_years

log = get_logger(__name__)

type Text = Annotated[str, Field(min_length=1, max_length=500)]
type LineId = Annotated[str, Field(min_length=1, max_length=64)]


YOU_WROTE = "You wrote "
AND = " · "  # between the user's words for a price and for the cost of the same line
PLUS_MARKUP = ", plus markup"


class ToolError(Exception):
    """The model can fix this or tell the user. The message goes back to it."""


# What the owner may call a line when they agree to it.
LABOR_WORDS = {"hour", "hours", "hr", "hrs", "labor", "time"}
PART_WORDS = {"part", "parts", "price", "one", "ones"}


class UnreadPriceError(ToolError):
    """The app could not use a selling price for the line. `cost` is the number, if the words
    call it a cost: then the model may just have mixed up the two."""

    def __init__(self, message: str, cost: Decimal | None = None) -> None:
        super().__init__(message)
        self.cost = cost


class FindParts(Record):
    query: Annotated[str, Field(min_length=1, max_length=160)]


class FindPastJobs(Car):
    work: Text


class SetJob(Car):
    work: Annotated[str, Field(min_length=1, max_length=1200)]
    customer: Short
    new_quote: bool


class NewLine(Record):
    kind: Kind
    description: Text
    quantity: Annotated[str, Field(max_length=16)]
    part_id: Short
    hours_words: Annotated[str, Field(max_length=200)]


class AddLines(Record):
    lines: list[NewLine] = Field(min_length=1, max_length=40)


class ChangeLine(Record):
    line: LineId
    action: Literal["remove", "customer_supplies", "set_quantity"]
    quantity: Annotated[str, Field(max_length=16)]


class SetPrice(Record):
    line: LineId
    words: Annotated[str, Field(min_length=1, max_length=4000)]
    meaning: Literal["supplier_cost", "selling_price", "cost_plus_markup"]


class SetHours(Record):
    line: LineId
    words: Annotated[str, Field(min_length=1, max_length=200)]


class SetCardPayment(Record):
    by_card: bool


class ShowQuote(Record):
    pass


class Accept(Record):
    lines: list[LineId] = Field(max_length=200)
    words: Annotated[str, Field(max_length=4000)]


def _text(description: str, **extra: Any) -> dict[str, Any]:
    return {"type": "string", "description": description, **extra}


def _tool(name: str, description: str, **properties: Any) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


_CAR = {
    "year": _text("Model year, such as 2015. Empty if unknown."),
    "make": _text("Make, such as Ford. Empty if unknown."),
    "model": _text("Model without the trim, such as Mustang or F-150. Empty if unknown."),
    "engine": _text("Engine and trim, such as GT 5.0L. Only what the user said, or empty."),
}
_LINE = _text("The line's ID, such as L2, from the latest quote result.")
_KINDS = ["part", "labour", "service", "material", "fee", "customer_supplied"]
_NEW_LINE = {
    "type": "object",
    "properties": {
        "kind": _text(
            "part, material (fluids and consumables), labour (hours at the shop rate), service "
            "(fixed-price work such as an alignment), fee, or customer_supplied.",
            enum=_KINDS,
        ),
        "description": _text("Short name of the part or work. No prices."),
        "quantity": _text("How many, such as 1 or 2.5. Empty for labor or if unknown."),
        "part_id": _text("The part_id from find_parts for exactly this part, else empty."),
        "hours_words": _text("Labor only: the user's exact words giving the hours, else empty."),
    },
    "required": ["kind", "description", "quantity", "part_id", "hours_words"],
    "additionalProperties": False,
}
SCHEMAS: dict[str, dict[str, Any]] = {
    tool["name"]: tool
    for tool in (
        _tool(
            "find_parts",
            "Search the shop's parts list by part number or name. Use it before adding a part or "
            "material. The first results match best, but a shared word is not proof of fit.",
            query=_text("A part number, or one or two words such as clutch kit."),
        ),
        _tool(
            "find_past_jobs",
            "Find the shop's approved past jobs for similar work, with the items and hours that "
            "were billed and what was added after quoting. Use it once at the start of a quote. "
            "If same_vehicle is false, tell the user what differs.",
            work=_text("The work, such as replace clutch."),
            **_CAR,
        ),
        _tool(
            "set_job",
            "Start the quote for this chat, or correct its vehicle, work or customer. Call it "
            "before adding lines. Give the whole vehicle each time.",
            **_CAR,
            work=_text("The work the user asked for, in a few words."),
            customer=_text("The customer's name if the user gave it, else empty."),
            new_quote={
                "type": "boolean",
                "description": "True only to start a separate quote for a different job.",
            },
        ),
        _tool(
            "add_lines",
            "Add parts, materials, labor, services or fees. The app prices each line, and fills in "
            "likely hours and prices from past jobs for the same work.",
            lines={"type": "array", "items": _NEW_LINE, "description": "The lines to add."},
        ),
        _tool(
            "change_line",
            "Remove a line, mark that the customer supplies the part, or set a quantity.",
            line=_LINE,
            action=_text("What to do.", enum=["remove", "customer_supplies", "set_quantity"]),
            quantity=_text("The new quantity for set_quantity, else empty."),
        ),
        _tool(
            "set_price",
            "Use a price the user gave for one item. You never pass the number: quote the user's "
            "exact words and the app reads it. If they gave a total for several, a discount or "
            "a change to a price, ask for the price of one instead.",
            line=_LINE,
            words=_text("The few exact words the user wrote around the one number."),
            meaning=_text(
                "supplier_cost if it is what the shop pays (the app adds the markup), or "
                "selling_price if it is what the customer pays. Ask if unclear. A price the user "
                "wants to charge stays when they also give their cost. Use cost_plus_markup only "
                "when they said to charge their cost plus markup instead of a price they gave.",
                enum=["supplier_cost", "selling_price", "cost_plus_markup"],
            ),
        ),
        _tool(
            "set_hours",
            "Set the total labor hours the user gave for this line. Quote the user's exact words "
            "and the app reads the number. If they gave a change, or hours for each of several, "
            "ask for the total hours instead.",
            line=_LINE,
            words=_text("The few exact words the user wrote around the one number."),
        ),
        _tool(
            "set_card_payment",
            "Add or remove the shop's card fee.",
            by_card={"type": "boolean", "description": "True if the customer pays by card."},
        ),
        _tool("show_quote", "Show the current quote again without changing it."),
        _tool(
            "accept",
            "Call this when the user says yes to the quote that your last reply showed, or to "
            "suggested values on it. A yes to another question of yours is not a yes to the quote. "
            "Without it there is no PDF.",
            lines={
                "type": "array",
                "items": {"type": "string"},
                "description": "Empty for the whole quote. Line IDs if they only accept those.",
            },
            words=_text("The exact words in the user's latest message that say yes."),
        ),
    )
}


_AMOUNT = re.compile(
    r"[$€£¥]|\d[ \t-]*(?:[a-z]+[ \t]+)?(?:hours?|hrs?)\b|\d[ \t]*(?:dollars?|bucks?|usd|cad)\b"
    r"|\b(?:costs?|prices?|priced|totals?)\b\D{0,12}\d",
    re.I,
)


def no_amounts(*texts: str) -> None:
    """The model names things. It can't put a price or hours into the quote as a name."""
    if any(_AMOUNT.search(text) for text in texts):
        raise ToolError("Leave prices and hours out of names. Use set_price or set_hours.")


def clean(text: str) -> str:
    """Drop anything shaped like a VIN, phone number or email from a shop record."""
    return IDENTIFIER.sub("[removed]", text)


def tidy(car: Car) -> Car:
    """The vehicle of a past job, without a VIN that somebody typed into it."""
    fields = ("make", "model", "engine")
    return car.model_copy(update={key: clean(getattr(car, key))[:50] for key in fields})


def from_jobs(
    jobs: Sequence[PastJob],
    agree: int,
    *,
    quantity: Decimal | None = None,
    unit_price: Decimal | None = None,
) -> Suggested | None:
    """A likely value, with the one or two past jobs that it comes from.

    None if no quote can hold the value, as after a typing mistake on an invoice.
    """
    cars = tuple(tidy(job.car) for job in jobs)
    room = 160 // len(jobs) - 5  # for the " and " between two names
    labels = [job.label[:room] if len(jobs) > 1 else job.label[:160] for job in jobs]
    try:
        return Suggested(
            source=" and ".join(labels),
            jobs=agree,
            differs=" and ".join(dict.fromkeys(car.text() for car in cars))[:160],
            cars=cars,
            quantity=quantity,
            unit_price=unit_price,
        )
    except ValidationError:
        return None


def readable(line: Entry, doc: Document) -> Entry:
    """The line without a past price or hours that are too large to count, as after a typing
    mistake on an invoice. That is no reason to refuse what the user asks for."""
    if line.suggested is None or not from_a_job(line):
        return line
    try:
        price(doc.model_copy(update={"lines": (line,)}))
    except ValueError:
        count = None if line.kind == "labour" else line.suggested.quantity
        return line.model_copy(update={"suggested": Suggested(quantity=count)}).tidied()
    return line


class Toolbox:
    """Runs the tools for one chat request, one at a time."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession] | None,
        chat_ref: str | None,
        said: Sequence[str],
        exchange: tuple[str, str] = ("", ""),
    ) -> None:
        """`exchange` is the last reply as the user saw it, and what they answered."""
        self._sessions = sessions
        self._chat = chat_ref
        self._said = said
        self._reply, self._answer = exchange
        # The quote that this reply took a yes to, as it was right after that.
        self._agreed: tuple[int, int] | None = None
        self._show = False
        self.results: list[str] = []
        self.hours: set[str] = set()  # hours from records or the quote, which it may repeat
        self.names: list[str] = []  # names it may repeat, with the numbers in them
        self.counts: set[tuple[str, str]] = set()  # such as ("4", "plug")
        self.has_quote = False
        self._doubts: list[str] = []  # what to ask about the parts that the AI just picked
        # Lines, by quote and line ID, whose selling price this reply refused or took. For the
        # refused ones, the costs that their words named, and None if there was another reason.
        self._unread: dict[tuple[int, str], set[Decimal | None]] = {}
        self._sold_at: set[tuple[int, str]] = set()
        self._handlers: dict[
            str,
            tuple[type[Record], Callable[[AsyncSession, Any], Coroutine[Any, Any, dict[str, Any]]]],
        ] = {
            "find_parts": (FindParts, self._find_parts),
            "find_past_jobs": (FindPastJobs, self._find_past_jobs),
            "set_job": (SetJob, self._set_job),
            "add_lines": (AddLines, self._add_lines),
            "change_line": (ChangeLine, self._change_line),
            "set_price": (SetPrice, self._set_price),
            "set_hours": (SetHours, self._set_hours),
            "set_card_payment": (SetCardPayment, self._set_card_payment),
            "show_quote": (ShowQuote, self._show_quote),
            "accept": (Accept, self._accept),
        }

    async def run(self, name: str, payload: object) -> tuple[str, bool]:
        """The result for the model, and whether it is an error. Never raises for bad input."""
        error = "This tool does not exist."
        body: Record | None = None
        if name in self._handlers:
            model, handler = self._handlers[name]
            try:
                if self._sessions is None:
                    raise ToolError("The shop's records are not available.")
                body = model.model_validate(payload)
                async with self._sessions.begin() as db:
                    result = json.dumps(await handler(db, body), ensure_ascii=False)
                self.results.append(result)
                return result, False
            except ToolError as exc:
                error = str(exc)
                if isinstance(exc, UnreadPriceError) and isinstance(body, SetPrice):
                    await self._reopen(body.line, exc.cost)
            except ValidationError as exc:
                fields = sorted({".".join(map(str, e["loc"])) or "input" for e in exc.errors()})
                error = "Check these fields: " + ", ".join(fields)
            except SQLAlchemyError as exc:
                log.error("tool_storage_error", tool=name, error=type(exc).__name__)
                error = "The shop's records are not available right now."
        return error, True

    async def current(self) -> str | None:
        """The chat's quote as the model may see it, to start each reply with."""
        if self._sessions is None or self._chat is None:
            return None
        try:
            async with self._sessions() as db:
                record = await self._current(db)
                if record is None:
                    return None
                doc = await self._filled(db, saved(Document, record.document))
                state = self._state(record.id, doc)
        except (SQLAlchemyError, ValueError) as exc:
            # The chat can still answer. A tool call reports the problem if one is needed.
            log.error("current_quote_unavailable", error=type(exc).__name__)
            return None
        text = json.dumps(state, ensure_ascii=False)
        self.results.append(text)
        return text

    async def quote_block(self) -> str | None:
        """The quote to show under this reply, if a tool changed it or was asked to show it."""
        if not self._show or self._sessions is None:
            return None
        async with self._sessions.begin() as db:
            record = await self._current(db, lock=True)
            if record is None:
                return None
            # Showing a quote is no change to it, so the date of the last change stays.
            shown = {"shown_generation": record.generation, "modified": Estimate.modified}
            await db.execute(update(Estimate).where(Estimate.id == record.id).values(shown))
            doc = saved(Document, record.document)
            return block(record.id, doc, numbers(self._said) | short_years(self._said))

    # --- Quote storage -------------------------------------------------------------

    async def _current(self, db: AsyncSession, *, lock: bool = False) -> Estimate | None:
        if self._chat is None:
            return None
        newest = (
            select(Estimate)
            .where(Estimate.chat_ref == self._chat)
            .order_by(Estimate.id.desc())
            .limit(1)
        )
        found: Estimate | None = await db.scalar(newest.with_for_update() if lock else newest)
        return found

    async def _open(self, db: AsyncSession) -> tuple[Estimate, Document]:
        record = await self._current(db, lock=True)
        if record is None:
            raise ToolError("There is no quote yet. Call set_job first.")
        return record, await self._filled(db, saved(Document, record.document))

    @staticmethod
    async def _filled(db: AsyncSession, doc: Document) -> Document:
        """Settings the quote was waiting for, once they exist. Values it has never change."""
        prefs = await preferences(db)
        lines = tuple(
            line.model_copy(update={"markup_percent": prefs.markup_percent})
            if line.kind not in ("labour", "customer_supplied")
            and line.unit_cost is not None
            and line.unit_price is None
            and line.markup_percent is None
            else line
            for line in doc.lines
        )
        rate = prefs.hourly_rate if doc.hourly_rate is None else doc.hourly_rate
        tax = prefs.tax_percent if doc.tax_percent is None else doc.tax_percent
        return doc.model_copy(update={"lines": lines, "hourly_rate": rate, "tax_percent": tax})

    def _save(self, record: Estimate, doc: Document, *, agreed: bool = False) -> dict[str, Any]:
        """What the chat changes needs the owner's yes, unless only the customer's name did."""
        doc = doc.tidied()
        doc = doc.model_copy(update={"lines": tuple(readable(ln, doc) for ln in doc.lines)})
        same = agreed or doc.same_offer(saved(Document, record.document))
        if not same:
            doc = doc.model_copy(update={"needs_acceptance": True})
        elif record.shown_generation == record.generation:
            record.shown_generation = record.generation + 1  # still what the owner saw
        try:
            state = self._state(record.id, doc)
        except ValueError:
            raise ToolError("An amount is too large. Check the quantity or price.") from None
        record.document = doc.model_dump(mode="json")
        record.generation += 1
        self._show = True
        return state

    def _state(self, number: int, doc: Document) -> dict[str, Any]:
        """The quote as the model sees it: no prices, only what is settled or missing."""
        priced, totals, _ = price(doc)
        counts = {line.line_id: line.effective_quantity for line in doc.lines}
        self.hours |= {
            f"{count:f}"
            for ln in doc.lines
            if ln.kind == "labour" and (count := counts[ln.line_id])
        }
        self.has_quote = True
        self.names += [doc.vehicle, *(line.description for line in doc.lines)]
        self.counts |= {
            (f"{count:f}", word)
            for line in doc.lines
            if line.kind != "labour" and (count := counts[line.line_id]) is not None
            for word in names(line.description)
        }
        lines = []
        for line in doc.lines:
            needs, count = missing(line, priced.get(line.line_id)), counts[line.line_id]
            settled = "suggested" if line.suggested else "priced"
            lines.append(
                {
                    "line": line.line_id,
                    "kind": line.kind,
                    "description": clean(line.description),
                    "part_number": clean(line.code),
                    "quantity": None if count is None else f"{count:f}",
                    "status": "needs " + ", ".join(needs) if needs else settled,
                }
            )
        return {
            "quote": number,
            "vehicle": clean(doc.vehicle),
            "work": clean(doc.brief),
            "lines": lines,
            "card_fee": doc.card_fee is not None,
            "finished": totals is not None,
            "needs_acceptance": not doc.accepted(),
        }

    # --- Lookups -------------------------------------------------------------------

    async def _find_parts(self, db: AsyncSession, body: FindParts) -> dict[str, Any]:
        words = [word for word in map(normalize, body.query.split()) if len(word) > 1]
        whole = normalize(body.query)
        ranked = []
        for part in await db.scalars(select(Part)):
            names = {normalize(part.details["name"]), normalize(part.details["sku"])}
            hits = sum(word in part.lookup for word in words)
            if hits or whole in names:
                ranked.append((whole not in names, -hits, part.lookup, part))
        ranked.sort(key=lambda row: row[:3])
        self.names += [clean(row[3].details["description"]) for row in ranked[:8]]
        return {
            "parts": [
                {
                    "part_id": part.external_id,
                    "part_number": clean(part.details["sku"] or part.details["name"]),
                    "description": clean(part.details["description"]),
                    "unit": part.details["unit"],
                    "all_words_match": -hits == len(words),
                }
                for _, hits, _, part in ranked[:8]
            ]
        }

    async def _own(self, db: AsyncSession) -> str | None:
        """This quote's own invoices, which it must not learn from."""
        record = await self._current(db)
        return None if record is None else approvals.chain(record)

    async def _find_past_jobs(self, db: AsyncSession, body: FindPastJobs) -> dict[str, Any]:
        rows = await history.records(db, exclude_chain=await self._own(db))
        cars = {row[0]: Car() for row in rows} | await history.vehicles(db)
        reviews = {key: review for key, _, _, review in rows}
        jobs: list[dict[str, Any]] = []
        for match in ("same", "other_year", "other_engine", "other"):
            candidates = [row for row in rows if compare(body, cars[row[0]]) == match]
            # The words of the vehicle say nothing about the work. "Turbo" in the engine box may.
            query = f"{body.model_copy(update={'engine': ''}).text()} {body.work}"
            for found in history.rank(candidates, query, for_draft=True, scope=body.work):
                review = reviews[found["id"]]
                kinds = review.get("categories") or ["unknown"] * len(review["invoice"]["lines"])
                items = [
                    {
                        "kind": kind,
                        "item": clean(line.get("item", "")),
                        "description": clean(line["description"]),
                        "quantity": line["quantity"],
                    }
                    for line, kind in zip(review["invoice"]["lines"], kinds, strict=True)
                    if kind != "fee"
                ]
                jobs.append(
                    {
                        "job": clean(found["label"]),
                        "vehicle": clean(cars[found["id"]].text()),
                        "same_vehicle": match == "same",
                        "differs": clean(differs(body, cars[found["id"]])),
                        "billed": items[:40],
                        "added_after_quoting": [clean(text) for text in found["unmatched"][:12]],
                    }
                )
        shown = jobs[:3]
        self.hours |= {
            item["quantity"] for job in shown for item in job["billed"] if item["kind"] == "hours"
        }
        return {"jobs": shown}

    # --- Changes -------------------------------------------------------------------

    async def _set_job(self, db: AsyncSession, body: SetJob) -> dict[str, Any]:
        car = Car(year=body.year, make=body.make, model=body.model, engine=body.engine)
        no_amounts(car.text(), body.work, body.customer)
        if not car.text():
            raise ToolError("Ask the user for the year, make and model first.")
        if IDENTIFIER.search(car.text()):
            raise ToolError(
                "The vehicle is only its year, make, model and engine. Leave out the rest."
            )
        if self._chat is None:
            raise ToolError("Quotes need the chat window to send its chat ID. Tell the user.")
        record = None if body.new_quote else await self._current(db, lock=True)
        if record is None:
            prefs = await preferences(db)
            if prefs.tax_percent is None:
                raise ToolError(
                    "No sales tax rate is set, so a quote can't start. Tell the user that an "
                    "administrator must enter it in the workspace under Administration."
                )
            doc = Document(
                brief=body.work,
                customer=body.customer,
                vehicle=car.text(),
                car=car,
                tax_percent=prefs.tax_percent,
                hourly_rate=prefs.hourly_rate,
                needs_acceptance=True,
            )
            record = Estimate(generation=0, revision=0, chat_ref=self._chat, document={})
            await build.identities(db, record, doc)
            db.add(record)
            record.document = doc.model_dump(mode="json")
            await db.flush()
        else:
            old = await self._filled(db, saved(Document, record.document))
            doc = old.model_copy(
                update={
                    "brief": body.work,
                    "vehicle": car.text(),
                    "car": car,
                    "customer": body.customer or old.customer,
                }
            )
            await build.identities(db, record, doc)
            if not same_fields(car, old.car) or not same_request(old.brief, doc.brief, car):
                # Otherwise a value that the owner cleared would come back with a customer's name.
                doc = await self._picked_again(db, old, doc)
        return self._save(record, doc)

    async def _add_lines(self, db: AsyncSession, body: AddLines) -> dict[str, Any]:
        no_amounts(*(line.description for line in body.lines))
        record, doc = await self._open(db)
        if len(doc.lines) + len(body.lines) > 200:
            raise ToolError("A quote holds up to 200 lines.")
        taken = [int(m[1]) for line in doc.lines if (m := re.fullmatch(r"L(\d+)", line.line_id))]
        first = max(taken, default=0) + 1
        texts = [text for line in body.lines for text in (line.part_id, line.description)]
        own = await self._own(db)
        jobs = await history.past_jobs(db, [doc.car or Car()], texts, exclude_chain=own)
        self._doubts = []
        added = [
            await self._line(db, f"L{first + offset}", new, doc, jobs)
            for offset, new in enumerate(body.lines)
        ]
        for index, line in enumerate(added):
            if line.hours_confirmed:
                self._unused_hours(line.source, (*doc.lines, *added[:index]))
                about = self._hours(body.lines[index].hours_words, line.description)[2]
                others = [other for other in (*doc.lines, *added) if other is not line]
                self._belongs(wrong_line(about, line, others, doc.vehicle))
        doc = doc.model_copy(update={"lines": (*doc.lines, *added)})
        state = self._save(record, await self._with_hours(doc, jobs, added))
        return state | ({"ask": self._doubts} if self._doubts else {})

    async def _line(
        self, db: AsyncSession, line_id: str, new: NewLine, doc: Document, jobs: Sequence[PastJob]
    ) -> Entry:
        values: dict[str, Any] = {
            "line_id": line_id,
            "kind": new.kind,
            "description": new.description,
            "taxable": True,
        }
        if new.kind == "labour":
            values["unit"] = "hr"
            if new.hours_words:
                hours, words, _ = self._hours(new.hours_words, new.description)
                values |= {"quantity": hours, "hours_confirmed": True, "source": words}
        elif new.kind in ("part", "material"):
            values |= await self._known_price(db, new, doc, jobs)
        try:
            entry = Entry.model_validate(values)
            if new.kind == "labour":
                return entry
            return self._counted(entry, new.quantity.strip() or None)
        except ValidationError:
            raise ToolError(f"Check the quantity and name of “{new.description[:60]}”.") from None

    def _counted(self, line: Entry, quantity: str | None) -> Entry:
        """The line with this many. A number that the user never wrote is only suggested."""
        known = Entry.model_validate(line.model_dump() | {"quantity": quantity})
        if known.quantity in (None, 1, *numbers(self._said)):
            return known.tidied()
        likely = line.suggested or Suggested()
        likely = likely.model_copy(update={"quantity": known.quantity})
        return line.model_copy(update={"quantity": None, "suggested": likely})

    @staticmethod
    async def _with_hours(
        doc: Document, jobs: Sequence[PastJob], lines: Sequence[Entry]
    ) -> Document:
        """The quote with likely hours on those of these labor lines that have none."""
        labor = [line for line in doc.lines if line.kind == "labour"]
        # The other lines count too: the hours of one past job go on one line.
        # In a thread, because thousands of past jobs would hold up everyone else.
        likely = await run_in_threadpool(
            likely_hours, [line.description for line in labor], doc.brief, doc.car or Car(), jobs
        )
        found = {line.line_id: hours for line, hours in zip(labor, likely, strict=True)}
        changed = {
            line.line_id: line.model_copy(
                update={
                    "suggested": from_jobs(own.source, own.agree, quantity=own.hours)
                    if (own := found[line.line_id])
                    else None
                }
            )
            for line in lines
            if line.kind == "labour" and line.quantity is None
        }
        after = tuple(changed.get(line.line_id, line) for line in doc.lines)
        return doc.model_copy(update={"lines": after})

    async def _known_price(
        self, db: AsyncSession, new: NewLine, doc: Document, jobs: Sequence[PastJob]
    ) -> dict[str, Any]:
        """The shop's own price: the parts list first, then the last invoice for the same part."""
        if not new.part_id:
            return await self._by_name(db, new.description, doc, jobs)
        part = await db.get(Part, new.part_id)
        if part is None:
            raise ToolError("That part_id is not in the parts list. Search again.")
        item = [part.details[key] for key in ("description", "name", "sku")]
        if not same_item(new.description, *item):
            raise ToolError(
                f"That part_id is “{clean(item[0] or item[1])}”, not “{new.description}”. "
                "Search for the right part, or add the line without a part_id."
            )
        own = set().union(*map(part_numbers, item[1:]))
        # The AI often copies the list's own name, whatever that says.
        name = item[0] or item[1]
        copied = new.description.casefold().split() == name.casefold().split()
        if not copied and not same_pick(new.description, " ".join(item), own, doc.car or Car()):
            self._doubts.append(
                f"“{clean(new.description)}” has no price yet. The part_id you gave is "
                f"“{clean(name)}”. Ask the user whether it is that part. If they say yes, "
                f"remove this line and add it again as “{clean(name)}” with that part_id."
            )
            return {}
        return await self._listed(db, part.details, doc, jobs)

    async def _by_name(
        self, db: AsyncSession, item: str, doc: Document, jobs: Sequence[PastJob], code: str = ""
    ) -> dict[str, Any]:
        """For a part that the model didn't pick from the parts list. `code` is surely its own."""
        own, vehicle = own_numbers(code), doc.car or Car()
        if details := await self._with_number(db, item, own, vehicle):
            return await self._listed(db, details, doc, jobs)
        charge = await run_in_threadpool(last_charge, item, doc.brief, vehicle, jobs, own)
        if charge is None:
            return {}
        # The invoice's own name for what was charged, not the model's.
        code = part_number(charge.line) and charge.line["item"].strip()
        name = clean(row_name(charge.line))[:500]
        details = await self._with_number(db, name, own_numbers(code), vehicle) if code else None
        if details and same_size(item, f"{details['name']} {details['description']}"):
            return await self._listed(db, details, doc, jobs)
        known = {"code": code} | ({"description": name} if name else {})
        return known | self._charged(charge)

    @staticmethod
    async def _with_number(
        db: AsyncSession, item: str, own: set[str], car: Car
    ) -> dict[str, Any] | None:
        """The one part in the parts list with its own number, or else with the one in this text."""
        if not (known := own or part_numbers(item)):
            return None
        fields = [Part.details[key].astext for key in ("name", "sku")]
        named = or_(*(func.lower(field).in_(known) for field in fields))
        listed = [
            details
            for details in await db.scalars(select(Part.details).where(named))
            for name in [f"{details['name']} {details['description']}"]
            for codes in [(details["name"], details["sku"])]
            if (
                same_name(item, name, own)
                if own
                else any(same_part(item, code, name, *codes, car=car) for code in codes)
            )
        ]
        return listed[0] if len(listed) == 1 else None

    @staticmethod
    def _charged(charge: Charge | None) -> dict[str, Any]:
        """A past price is only suggested, and only if there is a clear one."""
        if charge is None or charge.price is None:
            return {}
        if not (likely := from_jobs([charge.job], 1, unit_price=charge.price)):
            return {}
        # A part number is the same part on any vehicle. A name has to be checked.
        cars = tuple(map(tidy, [charge.car])) if charge.car else ()
        shown = {"differs": cars[0].text() if cars else "", "cars": cars}
        return {"suggested": likely.model_copy(update=shown), "one_set": charge.one_set}

    async def _listed(
        self, db: AsyncSession, details: dict[str, Any], doc: Document, jobs: Sequence[PastJob]
    ) -> dict[str, Any]:
        # Parts priced on each invoice are often listed at 0.00. That is not a price.
        price, cost = (v if v and Decimal(v) else None for v in (details["price"], details["cost"]))
        values = {
            "code": details["sku"] or details["name"],
            "unit": details["unit"],
            "taxable": details["taxable"],
            "catalogue_id": details["external_id"],
            "unit_price": price,
            "unit_cost": cost,
            "source": "Parts list",
        }
        if details["description"]:
            # The shop's own name for what is being charged, not the model's.
            values["description"] = details["description"]
        if price is None:
            prefs: Preferences = await preferences(db)
            values["markup_percent"] = prefs.markup_percent if cost else None
            values["source"] = "Parts list cost plus markup" if cost else ""
            if not cost:
                item = " ".join(details[key] for key in ("name", "sku", "description"))
                if not part_numbers(item):
                    item = details["description"] or details["name"]
                car = doc.car or Car()
                own = own_numbers(details["name"], details["sku"])
                charge = await run_in_threadpool(last_charge, item, doc.brief, car, jobs, own)
                values |= self._charged(charge)
        return values

    async def _picked_again(self, db: AsyncSession, old: Document, doc: Document) -> Document:
        """The suggestions for another vehicle or work. The owner's own values stay."""
        if not doc.lines:
            return doc
        cars = [old.car or Car(), doc.car or Car()]
        texts = [t for line in doc.lines for t in (line.catalogue_id, line.code, line.description)]
        jobs = await history.past_jobs(db, cars, texts, exclude_chain=await self._own(db))
        lines = [await self._priced_again(db, line, old, doc, jobs) for line in doc.lines]
        doc = doc.model_copy(update={"lines": tuple(lines)})
        return await self._with_hours(doc, jobs, doc.lines)

    async def _priced_again(
        self, db: AsyncSession, line: Entry, old: Document, doc: Document, jobs: Sequence[PastJob]
    ) -> Entry:
        priced = line.unit_price is not None or line.unit_cost is not None
        waits = line.source in (WAITING, WAITING_FOR_COST)
        if line.kind not in ("part", "material") or priced or waits:
            return line
        values: dict[str, Any] = {"suggested": None, "one_set": False}
        if line.catalogue_id:
            if part := await db.get(Part, line.catalogue_id):
                values |= await self._listed(db, part.details, doc, jobs)
                values = {key: values[key] for key in ("suggested", "one_set")}
        else:
            # A number that only the name gave, on the vehicle before, says nothing any more.
            before = await run_in_threadpool(
                last_charge, line.description, old.brief, old.car or Car(), jobs
            )
            named = before is not None and part_number(before.line) == line.code.casefold()
            code = "" if named else line.code
            values |= {"code": code} | await self._by_name(db, line.description, doc, jobs, code)
        likely = values["suggested"] or Suggested()
        quantity = line.suggested.quantity if line.suggested else None
        values["suggested"] = likely.model_copy(update={"quantity": quantity})
        return Entry.model_validate(line.model_dump() | values).tidied()

    async def _change_line(self, db: AsyncSession, body: ChangeLine) -> dict[str, Any]:
        record, doc = await self._open(db)
        line = self._find(doc, body.line)
        if body.action == "remove":
            return self._save(record, self._replace(doc, line, None))
        if body.action == "customer_supplies":
            if line.kind not in ("part", "material", "customer_supplied"):
                raise ToolError("Only a part or material can be customer supplied.")
            kept = {"line_id", "description", "code", "unit", "taxable", "quantity", "suggested"}
            values = line.model_dump(include=kept) | {"kind": "customer_supplied"}
            if line.effective_quantity is None:
                values["quantity"] = Decimal(1)
            return self._save(record, self._replace(doc, line, Entry.model_validate(values)))
        if line.kind == "labour":
            raise ToolError("Use set_hours for labor.")
        try:
            changed = self._counted(line, body.quantity.strip())
        except ValidationError:
            raise ToolError("Give a quantity above zero, such as 2 or 2.5.") from None
        if line.source.startswith(YOU_WROTE) and not re.search(
            r"\b(?:each|ea|apiece)\b", line.source.partition(AND)[0]
        ):
            # That price was for the old quantity. Ask again instead of multiplying it.
            source = WAITING_FOR_COST if line.unit_price is None else WAITING
            blank = {"unit_price": None, "unit_cost": None, "markup_percent": None}
            changed = changed.model_copy(update=blank | {"source": source})
        return self._save(record, self._replace(doc, line, changed))

    async def _set_price(self, db: AsyncSession, body: SetPrice) -> dict[str, Any]:
        record, doc = await self._open(db)
        line = self._find(doc, body.line)
        if line.kind in ("labour", "customer_supplied"):
            raise ToolError("Labor uses the shop rate, and customer-supplied parts have no price.")
        others = [other for other in doc.lines if other is not line]
        meaning = "selling_price" if body.meaning == "selling_price" else "supplier_cost"
        # Every refused selling price holds the line, whatever the reason. An exception would be
        # a way for the price to get lost.
        refusal = UnreadPriceError if meaning == "selling_price" else ToolError
        try:
            amount, words, each, about = self._price(body.words, line.description)
        except ToolError as exc:
            raise refusal(str(exc)) from None
        if problem := wrong_line(about, line, others, doc.vehicle, each=each):
            raise refusal(clean(problem))
        if problem := wrong_meaning(about, meaning):
            if meaning == "supplier_cost":
                raise ToolError(clean(problem))
            is_cost = wrong_meaning(about, "supplier_cost") is None
            raise UnreadPriceError(clean(problem), amount if is_cost else None)
        if not each and self._used_up(words, others):
            # "$900 for the kit and flywheel" can't be charged on both.
            raise refusal("Another line already uses that price. Ask what each one costs.")
        if line.quantity != 1 and not each:
            # "4 plugs for $48" is not $48 each. Only the user can say which it is.
            raise refusal(
                "This line has more than one. Ask the user for the price of one, written "
                "with each, such as $12 each."
            )
        update: dict[str, Any]
        price, _, cost = line.source.partition(AND)
        if meaning == "selling_price":
            # A cost already given stays beside the price. It no longer sets what is charged.
            if line.unit_price is None and price.startswith(YOU_WROTE):
                cost = price.removesuffix(PLUS_MARKUP)
            update = {"unit_price": amount, "markup_percent": None}
            update["source"] = f"{words}{AND}{cost}"[:160] if cost else words
            self._unread.pop((record.id, line.line_id), None)
            self._sold_at.add((record.id, line.line_id))
        elif self._unread.get((record.id, line.line_id), {amount}) != {amount} or (
            line.source == WAITING
            and body.meaning == "supplier_cost"
            and (record.id, line.line_id) not in self._unread
        ):
            raise ToolError(
                "The user named a selling price for this line that the app could not use, so its "
                "cost alone can't price it. Leave the line open and ask what to charge: a price, "
                "such as “$450 each”, or their cost plus markup."
            )
        elif body.meaning == "supplier_cost" and self._charges_their_price(line, price, amount):
            update = {"unit_cost": amount, "source": f"{price}{AND}{words}"[:160]}
        else:
            sold = self._sold(line, price)
            if body.meaning == "cost_plus_markup" and sold and not sold.replies:
                raise ToolError(
                    "The user gave a selling price in the same message, so it stays. Use "
                    "supplier_cost for what the shop pays."
                )
            prefs = await preferences(db)
            update = {
                "unit_price": None,
                "unit_cost": amount,
                "markup_percent": prefs.markup_percent,
                "source": f"{words}{PLUS_MARKUP}"[:160],
            }
        return self._save(record, self._replace(doc, line, line.model_copy(update=update)))

    async def _reopen(self, line_id: str, cost: Decimal | None) -> None:
        """The user named a selling price that the app could not use. Until they give one that it
        can, only an earlier clear price of their own stands, never the shop's or a cost's."""
        if self._sessions is None:
            return
        waiting: dict[str, Any] = {"unit_price": None, "unit_cost": None, "markup_percent": None}
        try:
            async with self._sessions.begin() as db:
                record, doc = await self._open(db)
                line = self._find(doc, line_id)
                key = (record.id, line_id)
                if key in self._sold_at or (cost is not None and cost == line.unit_cost):
                    return  # it took a price, or this very cost, a moment ago
                known = self._unread.setdefault(key, {None} if line.source == WAITING else set())
                known.add(cost)
                # A typed price has no source. One from the inventory has a catalogue ID.
                typed = line.unit_price is not None and not (line.source or line.catalogue_id)
                theirs = typed or self._sold(line, line.source.partition(AND)[0])
                if not theirs and line.source != WAITING:
                    likely = line.suggested or Suggested()
                    waiting["source"] = WAITING
                    waiting["suggested"] = likely.model_copy(update={"unit_price": None})
                    # A refusal alone shows no new quote, unless a price goes with it.
                    prices = (line.unit_price, line.unit_cost, likely.unit_price)
                    shown = self._show or any(value is not None for value in prices)
                    self._save(record, self._replace(doc, line, line.model_copy(update=waiting)))
                    self._show = shown
        except (SQLAlchemyError, ToolError) as exc:
            log.error("reopen_line_failed", error=type(exc).__name__)

    def _sold(self, line: Entry, quoted: str) -> About | None:
        """What the user wrote about this line's price, if it says that the customer pays it."""
        if line.unit_price is None or not quoted.startswith(YOU_WROTE):
            return None
        try:
            about = self._price(quoted.removeprefix(YOU_WROTE).strip("“”"), line.description)[3]
        except ToolError:
            return None
        return about if says_selling(about) else None

    def _charges_their_price(self, line: Entry, quoted: str, cost: Decimal) -> bool:
        """Whether the customer pays a price the user gave, now that they also give a cost.

        "Sell it at $450" stays when they add a lower cost, or any cost in the same message.
        After "the kit is $285", "no, $285 is my cost" is a correction. Anything else could mean
        either, so the user is asked.
        """
        typed = not line.source  # in the workspace, where a new price has no source
        if line.unit_price is None or not (typed or quoted.startswith(YOU_WROTE)):
            return False
        sold = self._sold(line, quoted)
        if sold and (cost < line.unit_price or not sold.replies):
            return True
        if not sold and not typed and cost == line.unit_price:
            return False
        raise ToolError(
            "The user already gave a price for this line. Ask which to charge, and to answer in "
            "words: that price, or their cost plus markup. Then use cost_plus_markup with the "
            "same words as now, or leave the price as it is."
        )

    async def _set_hours(self, db: AsyncSession, body: SetHours) -> dict[str, Any]:
        record, doc = await self._open(db)
        line = self._find(doc, body.line)
        if line.kind != "labour":
            raise ToolError("That line is not labor.")
        hours, words, about = self._hours(body.words, line.description)
        others = [other for other in doc.lines if other is not line]
        self._unused_hours(words, others)
        self._belongs(wrong_line(about, line, others, doc.vehicle))
        update = {"quantity": hours, "hours_confirmed": True, "source": words}
        return self._save(record, self._replace(doc, line, line.model_copy(update=update)))

    async def _set_card_payment(self, db: AsyncSession, body: SetCardPayment) -> dict[str, Any]:
        record, doc = await self._open(db)
        fee = (await preferences(db)).card_fee if body.by_card else None
        if body.by_card and fee is None:
            raise ToolError("No card fee is set. An administrator can add it in the workspace.")
        return self._save(record, doc.model_copy(update={"card_fee": fee}))

    async def _show_quote(self, db: AsyncSession, body: ShowQuote) -> dict[str, Any]:
        record, doc = await self._open(db)
        if doc != saved(Document, record.document):
            return self._save(record, doc)  # a setting it was waiting for has arrived
        self._show = True
        return self._state(record.id, doc)

    async def _accept(self, db: AsyncSession, body: Accept) -> dict[str, Any]:
        """The owner says yes. It counts only for the quote that they had in front of them."""
        record, doc = await self._open(db)
        self._show = True  # also after a refusal, so that the next yes is about what is on screen
        names, numbers = self._about(doc, body.lines)
        if problem := doubt(
            body.words,
            self._answer,
            customer=doc.customer,
            names=names,
            numbers=numbers,
            whole=not body.lines,
        ):
            raise ToolError(
                f"{problem} Nothing is accepted. Make the change they ask for, if there is one. "
                "Then ask them to check the quote and to say “looks good”."
            )
        stored = saved(Document, record.document)
        if doc != stored or not (doc.accepted() or self._was_shown(record, doc)):
            raise ToolError(
                "The user has not seen the quote as it is now. Call show_quote, and ask them "
                "to check it and accept it."
            )
        try:
            after = doc.accept(body.lines)
        except ValueError as exc:
            raise ToolError(clean(str(exc))) from None
        state = (
            self._state(record.id, doc)
            if after == stored
            else self._save(record, after, agreed=True)
        )
        self._agreed = (record.id, record.generation)
        return state

    @staticmethod
    def _about(doc: Document, line_ids: Sequence[str]) -> tuple[set[str], set[Decimal]]:
        """The words and numbers that a yes to these lines, or to the whole quote, may hold."""
        if not line_ids:
            totals = price(doc)[1]
            return set(), {totals.total} if totals else set()
        names: set[str] = set()
        numbers: set[Decimal] = set()
        for line in doc.lines:
            if line.line_id not in line_ids:
                continue
            names |= set(re.findall(r"[\w']+", line.description.casefold()))
            names |= LABOR_WORDS if line.kind == "labour" else PART_WORDS
            if line.effective_quantity is not None:
                numbers.add(line.effective_quantity)
        return names, numbers

    def _was_shown(self, record: Estimate, doc: Document) -> bool:
        """Whether the last reply had this quote below it, and nothing changed since.

        The reply is compared too: in an older branch of the chat, another version is on screen.
        """
        if record.shown_generation != record.generation:
            return False
        now = (record.id, record.generation)
        return self._agreed == now or shows(self._reply, record.id, doc)

    def _price(self, words: str, line: str) -> tuple[Decimal, str, bool, About]:
        """A price the user wrote, the words shown beside it, whether for each, and the topic."""
        try:
            value, quoted, each, about = stated_price(words, self._said, line)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        return *self._shown(value, quoted), each, about

    def _hours(self, words: str, line: str) -> tuple[Decimal, str, About]:
        """Hours the user wrote, the words shown beside them, and what they were about."""
        try:
            value, quoted, about = stated_hours(words, self._said, line)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        return *self._shown(value, quoted), about

    @staticmethod
    def _belongs(problem: str | None) -> None:
        if problem:
            raise ToolError(clean(problem))

    def _used_up(self, words: str, others: Sequence[Entry]) -> bool:
        """Whether as many lines already use these words as the user wrote them."""
        quoted = words.removeprefix(YOU_WROTE).strip("\u201c\u201d")
        return sum(words in other.source for other in others) >= times_said(quoted, self._said)

    def _unused_hours(self, words: str, others: Sequence[Entry]) -> None:
        """ "Clutch and brakes, 10 hours" must not become 10 hours on both."""
        if self._used_up(words, [other for other in others if other.kind == "labour"]):
            raise ToolError("Another labor line already uses those hours. Ask how to split them.")

    @staticmethod
    def _shown(value: Decimal, quoted: str) -> tuple[Decimal, str]:
        if not 0 < value < 10_000_000 or value != value.quantize(CENT):
            raise ToolError("Ask for an amount above zero with at most two decimals.")
        return value, f"{YOU_WROTE}\u201c{quoted}\u201d"[:140]

    @staticmethod
    def _find(doc: Document, line_id: str) -> Entry:
        for line in doc.lines:
            if line.line_id == line_id:
                return line
        raise ToolError("There is no line with that ID. Use an ID from the latest quote result.")

    @staticmethod
    def _replace(doc: Document, old: Entry, new: Entry | None) -> Document:
        lines = [new if line is old else line for line in doc.lines]
        return doc.model_copy(update={"lines": tuple(line for line in lines if line is not None)})
