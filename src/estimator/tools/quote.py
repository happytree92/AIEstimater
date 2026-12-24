"""What the chat can do to a quote (DEVELOPER_PLAN §7.4, ADR-0039).

Results name parts, jobs and what is still missing. They never contain a price, so the
model can't repeat or change one. The quote itself is drawn by `render.block`.
"""

import json
import re
from collections.abc import Callable, Collection, Coroutine, Sequence
from decimal import Decimal
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from estimator.db.models import Estimate, Part
from estimator.engine.preview import Record
from estimator.observability.logging import get_logger
from estimator.tools.agreed import doubt
from estimator.tools.items import names, same_item
from estimator.tools.owner_words import (
    Code,
    Number,
    RefusedError,
    Unused,
    What,
    clash,
    holds,
    number_at,
    numbers,
    read,
    unused,
    wants_markup,
)
from estimator.tools.render import (
    WAITING,
    WAITING_FOR_COST,
    block,
    from_a_job,
    hide_quotes,
    missing,
    number_shown,
    price,
    shows,
)
from estimator.tools.schemas import (
    SCHEMAS,
    Accept,
    AddLines,
    ChangeLine,
    FindParts,
    FindPastJobs,
    NewLine,
    SetCardPayment,
    SetHours,
    SetJob,
    SetPrice,
    ShowQuote,
)
from estimator.workspace import approvals, build, history
from estimator.workspace.assistant import preferences
from estimator.workspace.catalogue import normalize
from estimator.workspace.documents import Document, Entry, Preferences, Said, Suggested, saved
from estimator.workspace.similar import (
    Charge,
    PastJob,
    last_charge,
    likely_hours,
    part_number,
    part_numbers,
    same_part,
    same_request,
)
from estimator.workspace.suggest import IDENTIFIER
from estimator.workspace.vehicle import Car, compare, differs, numbers_written, same_fields

log = get_logger(__name__)

__all__ = ["SCHEMAS", "Accept", "SetPrice", "Toolbox"]

YOU_WROTE = "You wrote "
AND = " · "  # between the user's words for a price and for the cost of the same line
PLUS_MARKUP = ", plus markup"


class ToolError(Exception):
    """The model can fix this or tell the user. The message goes back to it."""


# What the owner may call a line when they agree to it.
LABOR_WORDS = {"hour", "hours", "hr", "hrs", "labor", "time"}
PART_WORDS = {"part", "parts", "price", "one", "ones"}


class RefusedNumberError(ToolError):
    """The app could not use a number of the owner's for the line. `number` is None if it could
    not even be read."""

    def __init__(self, message: str, code: Code | Literal["used"], number: Number | None) -> None:
        super().__init__(message)
        self.code, self.number = code, number


# Refusals that tell of another price for the line, after it already took one from this message.
ANOTHER_PRICE = {"not_one", "change", "several", "work"}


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
        asked: Sequence[str] = (),
    ) -> None:
        """`said` are the owner's messages, and `asked` the reply before each as they saw it.

        `exchange` is the last reply as the user saw it, and what they answered.
        """
        self._sessions = sessions
        self._chat = chat_ref
        self._said = said
        self._asked = [*asked, *[""] * (len(said) - len(asked))]
        self._latest = max(len(said) - 1, 0)
        # Where the words for a quote begin, if this reply started it after another one.
        self._begun: dict[int, int] = {}
        self._reply, self._answer = exchange
        # The quote as the last reply showed it, if nothing changed before this reply.
        self._seen: tuple[int, Document] | None = None
        self._opened = False
        self._accepted: set[Decimal] = set()  # numbers in a yes, which are no new prices
        # The quote that this reply took a yes to, as it was right after that.
        self._agreed: tuple[int, int] | None = None
        self._show = False
        self.results: list[str] = []
        self.hours: set[str] = set()  # hours from records or the quote, which it may repeat
        self.names: list[str] = []  # names it may repeat, with the numbers in them
        self.counts: set[tuple[str, str]] = set()  # such as ("4", "plug")
        self.has_quote = False
        # Lines, by quote and line ID, that wait only because the model took a cost for a selling
        # price, with that number. The same number as a cost settles them.
        self._mixed_up: dict[tuple[int, str], tuple[int, int]] = {}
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
                if isinstance(exc, RefusedNumberError) and isinstance(body, SetPrice):
                    await self._hold(body, exc)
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
        if self._sessions is None:
            return None
        await self._hold_unused()
        if not self._show:
            return None
        async with self._sessions.begin() as db:
            record = await self._current(db, lock=True)
            if record is None:
                return None
            # Showing a quote is no change to it, so the date of the last change stays.
            shown = {"shown_generation": record.generation, "modified": Estimate.modified}
            await db.execute(update(Estimate).where(Estimate.id == record.id).values(shown))
            doc = saved(Document, record.document)
            return block(record.id, doc, numbers_written(self._said), self._not_used(doc))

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
        doc = await self._filled(db, saved(Document, record.document))
        if not self._opened:
            self._opened = True
            self._seen = (record.id, doc) if self._was_shown(record, doc) else None
        return record, doc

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
        before = await self._current(db, lock=True)
        record = None if body.new_quote else before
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
            if before is not None:
                self._begun[record.id] = self._latest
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
        jobs = await history.past_jobs(db, exclude_chain=await self._own(db))
        added = [
            await self._line(db, f"L{first + offset}", new, doc, jobs)
            for offset, new in enumerate(body.lines)
        ]
        for index, new in enumerate(body.lines):
            line = added[index]
            if line.kind == "labour" and new.hours_words:
                others = [other for other in (*doc.lines, *added) if other is not line]
                added[index] = self._timed(record, new.hours_words, line, others)
        # What waited for the owner's price waits again, whatever the parts list says.
        left = list(doc.unpriced)
        for index, new in enumerate(body.lines):
            again = [name for name in left if self._is_item(added[index], name, new.description)]
            if again:
                added[index] = held(added[index], self._latest)
                left = [name for name in left if name not in again]
        doc = doc.model_copy(update={"lines": (*doc.lines, *added), "unpriced": tuple(left)})
        return self._save(record, self._with_hours(doc, jobs, added))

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
        said = numbers(self._said) | numbers_written(self._said)  # "two", and "5 liters"
        if known.quantity in (None, 1, *said):
            return known.tidied()
        likely = line.suggested or Suggested()
        likely = likely.model_copy(update={"quantity": known.quantity})
        return line.model_copy(update={"quantity": None, "suggested": likely})

    @staticmethod
    def _with_hours(doc: Document, jobs: Sequence[PastJob], lines: Sequence[Entry]) -> Document:
        """The quote with likely hours on those of these labor lines that have none."""
        labor = [line for line in doc.lines if line.kind == "labour"]
        # The other lines count too: the hours of one past job go on one line.
        likely = likely_hours([ln.description for ln in labor], doc.brief, doc.car or Car(), jobs)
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
        return await self._listed(db, part.details, doc, jobs)

    async def _by_name(
        self, db: AsyncSession, item: str, doc: Document, jobs: Sequence[PastJob]
    ) -> dict[str, Any]:
        """For a part that the model didn't pick from the parts list."""
        if details := await self._with_number(db, item):
            return await self._listed(db, details, doc, jobs)
        charge = last_charge(item, doc.brief, doc.car or Car(), jobs)
        if charge is None:
            return {}
        # The invoice's own name for what was charged, not the model's.
        code = part_number(charge.line) and charge.line["item"].strip()
        known: dict[str, Any] = {"code": code, "description": clean(charge.line["description"])}
        if code and (details := await self._with_number(db, f"{code} {known['description']}")):
            return await self._listed(db, details, doc, jobs)
        return known | self._charged(charge)

    @staticmethod
    async def _with_number(db: AsyncSession, item: str) -> dict[str, Any] | None:
        """The one part in the parts list whose number is in this text."""
        if not (known := part_numbers(item)):
            return None
        fields = [Part.details[key].astext for key in ("name", "sku")]
        named = or_(*(func.lower(field).in_(known) for field in fields))
        listed = [
            details
            for details in await db.scalars(select(Part.details).where(named))
            if any(
                same_part(item, details[key], f"{details['name']} {details['description']}")
                for key in ("name", "sku")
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
                values |= self._charged(last_charge(item, doc.brief, car, jobs))
        return values

    async def _picked_again(self, db: AsyncSession, old: Document, doc: Document) -> Document:
        """The suggestions for another vehicle or work. The owner's own values stay."""
        if not doc.lines:
            return doc
        jobs = await history.past_jobs(db, exclude_chain=await self._own(db))
        lines = [await self._priced_again(db, line, old, doc, jobs) for line in doc.lines]
        doc = doc.model_copy(update={"lines": tuple(lines)})
        return self._with_hours(doc, jobs, doc.lines)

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
            before = last_charge(line.description, old.brief, old.car or Car(), jobs)
            named = before is not None and part_number(before.line) == line.code.casefold()
            code = "" if named else line.code
            item = f"{code} {line.description}" if part_numbers(code) else line.description
            values |= {"code": code} | await self._by_name(db, item, doc, jobs)
        likely = values["suggested"] or Suggested()
        quantity = line.suggested.quantity if line.suggested else None
        values["suggested"] = likely.model_copy(update={"quantity": quantity})
        return Entry.model_validate(line.model_dump() | values).tidied()

    async def _change_line(self, db: AsyncSession, body: ChangeLine) -> dict[str, Any]:
        record, doc = await self._open(db)
        line = self._find(doc, body.line)
        if body.action == "remove":
            return self._save(record, self._still_unpriced(self._replace(doc, line, None), line))
        if body.action == "customer_supplies":
            if line.kind not in ("part", "material", "customer_supplied"):
                raise ToolError("Only a part or material can be customer supplied.")
            kept = {"line_id", "description", "code", "unit", "taxable", "quantity", "suggested"}
            values = line.model_dump(include=kept) | {"kind": "customer_supplied"}
            if line.effective_quantity is None:
                values["quantity"] = Decimal(1)
            supplied = self._replace(doc, line, Entry.model_validate(values))
            return self._save(record, self._still_unpriced(supplied, line))
        if line.kind == "labour":
            raise ToolError("Use set_hours for labor.")
        try:
            changed = self._counted(line, body.quantity.strip())
        except ValidationError:
            raise ToolError("Give a quantity above zero, such as 2 or 2.5.") from None
        spot = line.cost_said if line.unit_price is None else line.said
        if line.source.startswith(YOU_WROTE) and not (spot and spot.each):
            # That price was for the old quantity. Ask again instead of multiplying it.
            source = WAITING_FOR_COST if line.unit_price is None else WAITING
            changed = held(changed, spot.message if spot else self._latest, source)
            changed = changed.model_copy(update={"cost_said": None})
        return self._save(record, self._replace(doc, line, changed))

    async def _set_price(self, db: AsyncSession, body: SetPrice) -> dict[str, Any]:
        record, doc = await self._open(db)
        line = self._find(doc, body.line)
        if not own_price(line):
            raise ToolError("Labor uses the shop rate, and customer-supplied parts have no price.")
        others = [other for other in doc.lines if other is not line]
        selling = body.meaning == "selling_price"
        kind: What = "selling_price" if selling else "supplier_cost"
        number = self._heard(record, body.words, kind, line, others)
        amount, words = self._shown(number.value, number.clause)
        spot = Said(message=number.at, number=number.place, each=number.each)
        update: dict[str, Any]
        if selling:
            # A cost already given stays beside the price. It no longer sets what is charged.
            cost = self._cost(line)
            beside = f"{AND}{YOU_WROTE}\u201c{cost.clause}\u201d" if cost else ""
            source = words + (beside if cost and cost.clause != number.clause else "")
            update = {"unit_price": amount, "markup_percent": None, "said": spot}
            update["source"] = source if len(source) <= 160 else words
            if cost and line.source == WAITING:
                update["unit_cost"] = cost.value
        elif body.meaning == "supplier_cost" and self._joins(record, line, number):
            beside = f"{AND}{words}"
            fits = beside not in f"{AND}{line.source}" and len(line.source + beside) <= 160
            update = {"unit_cost": amount, "cost_said": spot}
            update["source"] = line.source + beside if fits else line.source
        else:
            if body.meaning == "cost_plus_markup":
                self._wants_markup(line)
            prefs = await preferences(db)
            update = {
                "unit_price": None,
                "unit_cost": amount,
                "markup_percent": prefs.markup_percent,
                "source": f"{words}{PLUS_MARKUP}",
                "said": None,
                "cost_said": spot,
            }
        self._mixed_up.pop((record.id, line.line_id), None)
        return self._save(record, self._replace(doc, line, line.model_copy(update=update)))

    def _joins(self, record: Estimate, line: Entry, cost: Number) -> bool:
        """Whether a cost goes beside a price that the owner gave, instead of setting one.

        A lower cost does, and so does any cost in the message that says "sell it at $450". After
        "the kit is $285", "no, $285 is my cost" is a correction. Anything else could mean either,
        so the owner is asked.
        """
        if line.source == WAITING:
            mixed_up = self._mixed_up.get((record.id, line.line_id))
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
            price = self._number(line.said, line.unit_price)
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

    def _wants_markup(self, line: Entry) -> None:
        """Only the owner replaces a price of theirs by the markup, or ends the wait for one."""
        theirs = line.unit_price is not None and (
            not line.source or line.source.startswith(YOU_WROTE)
        )
        if not theirs and line.source != WAITING:
            return
        since = line.said.message + 1 if line.said else self._latest
        if any(wants_markup(message) for message in self._said[since:]):
            return
        if line.said and line.said.message == self._latest:
            raise ToolError(
                "The user gave a selling price in the same message, so it stays. Use "
                "supplier_cost for what the shop pays."
            )
        raise ToolError(
            "The user gave a selling price, and did not say to charge their cost plus markup "
            "instead. Ask which to charge."
        )

    async def _hold(self, body: SetPrice, refused: RefusedNumberError) -> None:
        """Every selling price that the app refused holds the line, whatever comes next.

        Until the owner gives one that it can use, only an earlier clear price of their own
        stands, never the shop's or a cost's. An exception would be a way for a price to get lost.
        """
        number, selling = refused.number, body.meaning == "selling_price"
        if self._sessions is None or not (selling or refused.code == "kind"):
            return
        try:
            async with self._sessions.begin() as db:
                record, doc = await self._open(db)
                line, key = self._find(doc, body.line), (record.id, body.line)
                if self._is_retry(line, body.words, refused):
                    return
                if number and selling and refused.code == "kind" and not number.message_sells():
                    # The model took a cost for a price. Nobody spoke of what the customer pays.
                    if line.cost_said == Said(
                        message=number.at, number=number.place, each=number.each
                    ):
                        return
                    if line.source != WAITING:
                        self._mixed_up[key] = (number.at, number.place)
                else:
                    self._mixed_up.pop(key, None)
                if line.source != WAITING and not self._theirs(line):
                    self._put_on_hold(record, doc, {line.line_id: WAITING})
        except (SQLAlchemyError, ToolError) as exc:
            log.error("hold_line_failed", error=type(exc).__name__)

    def _is_retry(self, line: Entry, words: str, refused: RefusedNumberError) -> bool:
        """Whether the line has its price from this message, and the refusal is no other price."""
        price = self._number(line.said, line.unit_price)
        if price is None or price.at != self._latest:
            return False
        return refused.code not in ANOTHER_PRICE or holds(words, price)

    def _theirs(self, line: Entry) -> bool:
        """Whether the owner gave this price earlier, in the workspace or as a selling price."""
        # A typed price has no source. One from the inventory has a catalogue ID.
        typed = line.unit_price is not None and not (line.source or line.catalogue_id)
        price = self._number(line.said, line.unit_price)
        return typed or (price is not None and price.at < self._latest and price.says_selling())

    def _put_on_hold(self, record: Estimate, doc: Document, lines: dict[str, str]) -> None:
        """Take every price off these lines, and say in their source what they wait for."""
        # A refusal alone shows no new quote, unless a price goes with it.
        shown = self._show or any(has_price(ln) for ln in doc.lines if ln.line_id in lines)
        for line in doc.lines:
            if line.line_id in lines:
                doc = self._replace(doc, line, held(line, self._latest, lines[line.line_id]))
        self._save(record, doc)
        self._show = shown

    async def _hold_unused(self) -> None:
        """A price that the model left out, or that was refused as a cost, holds the lines that it
        names. Otherwise a finished total would still show the old price."""
        if self._sessions is None or self._chat is None or not self._said:
            return
        if self._begun:
            return  # the price may be for the quote before, in the same message
        try:
            async with self._sessions.begin() as db:
                record = await self._current(db, lock=True)
                if record is None:
                    return
                doc = saved(Document, record.document)
                lines: dict[str, str] = {}
                for left in self._not_used(doc):
                    named = [line for line in doc.lines if line.line_id in left.lines]
                    # A total for several can't be finished while one of them waits for it.
                    sold = "selling_price" in left.kinds and not any(map(self._just_held, named))
                    for line in named:
                        if self._is_outdated(line, left, sold=sold):
                            waits = sold or lines.get(line.line_id) == WAITING
                            lines[line.line_id] = WAITING if waits else WAITING_FOR_COST
                if lines:
                    self._put_on_hold(record, doc, lines)
        except (SQLAlchemyError, ToolError, ValueError) as exc:
            log.error("hold_line_failed", error=type(exc).__name__)

    def _just_held(self, line: Entry) -> bool:
        return line.source == WAITING and line.said == Said(message=self._latest)

    def _is_outdated(self, line: Entry, left: Unused, *, sold: bool) -> bool:
        """Whether the line shows another price than the one that the owner just wrote for it."""
        if left.is_time or not own_price(line) or line.source == WAITING or self._theirs(line):
            return False
        if not (has_price(line) or sold):
            return False
        if left.value is not None and left.value in (line.unit_price, line.unit_cost):
            return False
        price = self._number(line.said, line.unit_price)
        cost = self._cost(line)
        if left.kinds == {"supplier_cost"} and price:
            return False  # a cost never replaces the owner's price
        fresh = (price, None if sold else cost)  # "costs me 285, sell it for 450"
        return not any(number and number.at == self._latest for number in fresh)

    def _not_used(self, doc: Document) -> list[Unused]:
        """The prices and times in the latest message that are nowhere on the quote."""
        if not self._said:
            return []
        used = {
            number.place
            for line in doc.lines
            for number in self._numbers(line)
            if number.at == self._latest
        }
        question = hide_quotes(self._asked[self._latest], by_user=False)
        texts = [doc.vehicle, doc.brief, *(f"{ln.description} {ln.code}" for ln in doc.lines)]
        known = numbers_written(texts) | self._accepted
        known |= {count for line in doc.lines if (count := line.effective_quantity) is not None}
        return [
            number
            for number in unused(self._said[self._latest], used, doc.lines, question)
            if number.value not in (self._accepted if number.is_time is False else known)
        ]

    def _still_unpriced(self, doc: Document, line: Entry) -> Document:
        """The quote after this line went. If it waited for a price, the same item still does."""
        if line.source != WAITING:
            return doc
        name = line.description[:160]
        for other in doc.lines:
            if own_price(other) and self._is_item(other, name):
                if self._theirs(other) or self._number(other.said, other.unit_price):
                    return doc
                return self._replace(doc, other, held(other, self._latest))
        return doc.model_copy(update={"unpriced": (*doc.unpriced, name)})

    @staticmethod
    def _is_item(line: Entry, name: str, called: str = "") -> bool:
        return own_price(line) and same_item(name, line.description, line.code, called)

    async def _set_hours(self, db: AsyncSession, body: SetHours) -> dict[str, Any]:
        record, doc = await self._open(db)
        line = self._find(doc, body.line)
        if line.kind != "labour":
            raise ToolError("That line is not labor.")
        others = [other for other in doc.lines if other is not line]
        changed = self._timed(record, body.words, line, others)
        return self._save(record, self._replace(doc, line, changed))

    def _timed(self, record: Estimate, words: str, line: Entry, others: Sequence[Entry]) -> Entry:
        """The labor line with the hours in these words."""
        number = self._heard(record, words, "hours", line, others)
        hours, source = self._shown(number.value, number.clause)
        spot = Said(message=number.at, number=number.place)
        values = {"quantity": hours, "hours_confirmed": True, "source": source, "said": spot}
        return line.model_copy(update=values)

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
        names, known = self._about(doc, body.lines)
        if problem := doubt(
            body.words,
            self._answer,
            customer=doc.customer,
            names=names,
            numbers=known,
            whole=not body.lines,
        ):
            raise ToolError(
                f"{problem} Nothing is accepted. Make the change they ask for, if there is one. "
                "Then ask them to check the quote and to say “looks good”."
            )
        stored = saved(Document, record.document)
        shown = self._was_shown(record, doc) or self._were_shown(record, doc, body.lines)
        if doc != stored or not (doc.accepted() or shown):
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
        self._accepted |= known
        return state

    def _were_shown(self, record: Estimate, doc: Document, line_ids: Collection[str]) -> bool:
        """Whether these lines are as the last reply showed them, whatever else this one changed.

        "Yes on the hours, and the kit is 450" is one message.
        """
        if not line_ids or self._seen is None or self._seen[0] != record.id:
            return False
        before = {line.line_id: line for line in self._seen[1].lines}
        return all(before.get(ln.line_id) == ln for ln in doc.lines if ln.line_id in line_ids)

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

    # --- The owner's words -----------------------------------------------------------

    def _since(self, quote: int) -> int:
        """The first message that counts for this quote. What was said for the car before doesn't.

        What came before the first quote counts for it: the chat may have asked for the car first.
        """
        if quote in self._begun:
            return self._begun[quote]
        shown = [number_shown(reply) for reply in self._asked]
        if quote in shown:
            first = shown.index(quote)
            return first - 1 if any(shown[:first]) else 0
        return max((at for at, other in enumerate(shown) if other), default=0)

    def _heard(
        self, record: Estimate, words: str, kind: What, line: Entry, others: Sequence[Entry]
    ) -> Number:
        """The number in the owner's words, if it can be what the model takes it for."""
        try:
            number = read(words, self._said, line.description, since=self._since(record.id))
        except RefusedError as exc:
            raise RefusedNumberError(str(exc), exc.code, None) from None
        question = hide_quotes(self._asked[number.at], by_user=False)
        if problem := clash(number, kind, line, others, question):
            raise RefusedNumberError(clean(problem), problem.code, number)
        # "Clutch and brakes, 10 hours" is not 10 hours on both, and "go 450 on that" one price.
        used = {(each.at, each.place) for other in others for each in self._numbers(other)}
        if not number.each and (number.at, number.place) in used:
            ask = "how to split them" if kind == "hours" else "what each one costs"
            raise RefusedNumberError(
                f"Another line already uses that number. Ask {ask}.", "used", number
            )
        return number

    def _number(self, spot: Said | None, value: Decimal | None) -> Number | None:
        """The owner's number behind this value, unless the value or the message changed since."""
        if spot is None or spot.number is None:
            return None
        number = number_at(self._said, spot.message, spot.number, each=spot.each)
        return number if number and number.value == value else None

    def _numbers(self, line: Entry) -> list[Number]:
        value = line.quantity if line.kind == "labour" else line.unit_price
        return [number for number in (self._number(line.said, value), self._cost(line)) if number]

    def _cost(self, line: Entry) -> Number | None:
        """The owner's number behind the cost, also while the line waits for their price."""
        spot = line.cost_said
        if line.source == WAITING and spot is not None and spot.number is not None:
            return number_at(self._said, spot.message, spot.number, each=spot.each)
        return self._number(spot, line.unit_cost)

    @staticmethod
    def _shown(value: Decimal, quoted: str) -> tuple[Decimal, str]:
        """The number for the line, and the owner's words to show beside it."""
        return value, f"{YOU_WROTE}\u201c{quoted}\u201d"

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
