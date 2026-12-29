"""What the chat can do to a quote (DEVELOPER_PLAN §7.4, ADR-0039).

Results name parts, jobs and what is still missing. They never contain a price, so the
model can't repeat or change one. The quote itself is drawn by `render.block`.
"""

import json
import re
from collections.abc import Callable, Collection, Coroutine, Sequence
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.concurrency import run_in_threadpool

from estimator.db.models import Estimate, Part
from estimator.engine.preview import Record
from estimator.observability.logging import get_logger
from estimator.tools.agreed import doubt, is_for_something_else
from estimator.tools.answers import (
    AND,
    Answers,
    RefusedNumberError,
    ToolError,
    clean,
    own_price,
)
from estimator.tools.held import has_value, hold, release
from estimator.tools.if_needed_words import is_listed_choice, not_marked
from estimator.tools.items import names, same_item
from estimator.tools.left_out import (
    AlsoHad,
    NotNamedError,
    also_had,
    declined,
    is_turned_down,
    may_lack,
    shown,
    turned_down,
    work_on_record,
)
from estimator.tools.owner_words import numbers, spelled
from estimator.tools.price_words import What
from estimator.tools.render import (
    ALSO_HAD,
    NOTHING_SIMILAR,
    PLUS_MARKUP,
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
    LeaveOut,
    NewLine,
    SetCardPayment,
    SetHours,
    SetJob,
    SetPrice,
    SetRate,
    SetSection,
    ShowQuote,
)
from estimator.workspace import approvals, build, history
from estimator.workspace.assistant import preferences
from estimator.workspace.catalogue import normalize
from estimator.workspace.documents import (
    YOU_WROTE,
    Declined,
    Document,
    Entry,
    Held,
    IfNeeded,
    OwnMarkup,
    Preferences,
    Said,
    Suggested,
    TakenOff,
    saved,
    section_name,
    with_markup,
)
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
from estimator.workspace.vehicle import Car, compare, differs, numbers_written, same_fields

log = get_logger(__name__)

__all__ = ["SCHEMAS", "Accept", "SetPrice", "Toolbox"]

# What the owner may call a line when they agree to it.
LABOR_WORDS = {"hour", "hours", "hr", "hrs", "labor", "time"}
PART_WORDS = {"part", "parts", "price", "one", "ones"}


_AMOUNT = re.compile(
    r"[$€£¥]|\d[ \t-]*(?:[a-z]+[ \t]+)?(?:hours?|hrs?)\b|\d[ \t]*(?:dollars?|bucks?|usd|cad)\b"
    r"|\b(?:costs?|prices?|priced|totals?)\b\D{0,12}\d",
    re.I,
)


def no_amounts(*texts: str) -> None:
    """The model names things. It can't put a price or hours into the quote as a name."""
    if any(_AMOUNT.search(text) for text in texts):
        raise ToolError("Leave prices and hours out of names. Use set_price or set_hours.")


def _section(name: str, said: Sequence[str]) -> str:
    """The name of a section. A number in it has to be the user's own: "Stage 3"."""
    no_amounts(name)
    name = clean(section_name(name))
    has_number = any(char.isnumeric() for char in name) or any(
        spelled(word) for word in name.casefold().split()
    )
    own = re.compile(rf"(?<![\w.,]){re.escape(name)}(?![\w%]|[.,]\d)", re.I)
    if has_number and not any(own.search(section_name(text)) for text in said):
        raise ToolError("Leave numbers out of a section's name, unless the user wrote it so.")
    return name


def _markup(doc: Document, prefs: Preferences) -> Decimal | None:
    """The markup for costs on this quote: its own, or else the shop's."""
    return prefs.markup_percent if doc.markup_percent is None else doc.markup_percent


def _same_name(one: str, other: str) -> bool:
    return "".join(one.casefold().split()) == "".join(other.casefold().split())


def _may_be(name: str, line: Entry, called: str) -> bool:
    """Whether this line may be the one with that name, also under another name or kind."""
    return any(same_item(name, own) or same_item(own, name) for own in (line.description, called))


def _mark(words: str) -> IfNeeded:
    return IfNeeded(words=clean(" ".join(words.split()))[:160].strip())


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
        asked: Sequence[str] = (),
    ) -> None:
        """`said` are the owner's messages, and `asked` the reply before each as they saw it.

        `exchange` is the last reply as the user saw it, and what they answered.
        """
        self._sessions = sessions
        self._chat = chat_ref
        self._said = said
        self._asked = asked
        self._answers = Answers(said, asked)
        self._reply, self._answer = exchange
        # The quote as the last reply showed it, if nothing changed before this reply.
        self._seen: tuple[int, Document] | None = None
        self._opened = False
        # The quote that this reply took a yes to, as it was right after that.
        self._agreed: tuple[int, int] | None = None
        self._show = False
        self._called: dict[str, str] = {}  # what the AI called the lines that this reply added
        self._gone: list[Entry] = []  # the "if needed" lines that this reply took off
        self._starts = False  # whether this reply has started the quote
        # The past jobs that a quote may learn from, and whose own invoices are not among them.
        self._past: tuple[tuple[str | None, Car], Sequence[PastJob]] | None = None
        self._rates: dict[str, str] = {}  # the owner's words for each rate that this reply set
        self.results: list[str] = []
        self.hours: set[str] = set()  # hours from records or the quote, which it may repeat
        self.names: list[str] = []  # names it may repeat, with the numbers in them
        self.counts: set[tuple[str, str]] = set()  # such as ("4", "plug")
        self.has_quote = False
        self._doubts: list[str] = []  # what to ask about the parts that the AI just picked
        self._handlers: dict[
            str,
            tuple[type[Record], Callable[[AsyncSession, Any], Coroutine[Any, Any, dict[str, Any]]]],
        ] = {
            "find_parts": (FindParts, self._find_parts),
            "find_past_jobs": (FindPastJobs, self._find_past_jobs),
            "set_job": (SetJob, self._set_job),
            "add_lines": (AddLines, self._add_lines),
            "change_line": (ChangeLine, self._change_line),
            "set_section": (SetSection, self._set_section),
            "set_price": (SetPrice, self._set_price),
            "set_hours": (SetHours, self._set_hours),
            "set_rate": (SetRate, self._set_rate),
            "set_card_payment": (SetCardPayment, self._set_card_payment),
            "leave_out": (LeaveOut, self._leave_out),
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
                if isinstance(exc, RefusedNumberError):
                    await self._hold(exc)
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
                # What no reply has said needs no answer. A result of a tool names it anyway.
                was_named = any(ALSO_HAD in reply for reply in self._asked)
                state = await self._state(db, record, doc, may_name=was_named)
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
        await self._settle()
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
            had = await self._also_had(db, record, doc)
            # Once, so that the owner knows why everything is asked. Later replies don't say it.
            nothing = False
            if self._starts:
                jobs = await self._past_jobs(db, record, doc)
                nothing = not (await run_in_threadpool(work_on_record, doc, jobs)).is_known
            return f"{NOTHING_SIMILAR}\n\n" * nothing + block(
                record.id,
                doc,
                numbers_written(self._said),
                self._answers.not_used(doc),
                self._rates,
                (had.job, had.names()) if had else None,
            )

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
        doc = doc.model_copy(update={"lines": tuple(map(self._answers.placed, doc.lines))})
        if not self._opened:
            self._opened = True
            self._seen = (record.id, doc) if self._was_shown(record, doc) else None
            self._answers.before = doc
            if self._is_on_screen(record, doc):
                self._answers.numbered = doc.lines
        return record, doc

    async def _past_jobs(
        self, db: AsyncSession, record: Estimate, doc: Document
    ) -> Sequence[PastJob]:
        """The past jobs on this vehicle, without this quote's own invoices. Read once a reply.

        `add_lines` and another vehicle read more of them, for the prices, and leave them here.
        """
        key = approvals.chain(record), doc.car or Car()
        if self._past is None or self._past[0] != key:
            jobs = await history.past_jobs(db, [key[1]], (), exclude_chain=key[0])
            self._past = key, jobs
        return self._past[1]

    async def _also_had(self, db: AsyncSession, record: Estimate, doc: Document) -> AlsoHad | None:
        """What the similar past job had and this quote lacks. A quote that needs no answer to
        that reads no invoice. In a thread, as there can be thousands."""
        if not may_lack(doc):
            return None
        return await run_in_threadpool(also_had, doc, await self._past_jobs(db, record, doc))

    async def _filled(self, db: AsyncSession, doc: Document) -> Document:
        """Settings the quote was waiting for, once they exist. Values it has never change."""
        self._answers.about(doc.car, doc.brief)
        prefs = await preferences(db)
        markup = _markup(doc, prefs)
        lines = tuple(with_markup(ln, markup) if own_price(ln) else ln for ln in doc.lines)
        rate = prefs.hourly_rate if doc.hourly_rate is None else doc.hourly_rate
        tax = prefs.tax_percent if doc.tax_percent is None else doc.tax_percent
        return doc.model_copy(update={"lines": lines, "hourly_rate": rate, "tax_percent": tax})

    async def _save(
        self, db: AsyncSession, record: Estimate, doc: Document, *, agreed: bool = False
    ) -> dict[str, Any]:
        """What the chat changes needs the owner's yes, unless only the customer's name did."""
        doc = doc.tidied()
        doc = doc.model_copy(update={"lines": tuple(readable(ln, doc) for ln in doc.lines)})
        same = agreed or doc.same_offer(saved(Document, record.document))
        if not same:
            doc = doc.model_copy(update={"needs_acceptance": True})
        elif record.shown_generation == record.generation:
            record.shown_generation = record.generation + 1  # still what the owner saw
        try:
            state = await self._state(db, record, doc)
        except ValueError:
            raise ToolError("An amount is too large. Check the quantity or price.") from None
        record.document = doc.model_dump(mode="json")
        record.generation += 1
        self._show = True
        return state

    async def _state(
        self, db: AsyncSession, record: Estimate, doc: Document, *, may_name: bool = True
    ) -> dict[str, Any]:
        """The quote as the model sees it: no prices, only what is settled or missing."""
        priced, totals, _ = price(doc)
        counts = {line.line_id: line.effective_quantity for line in doc.lines}
        self.hours |= {
            f"{count:f}"
            for ln in doc.lines
            if ln.kind == "labour" and (count := counts[ln.line_id])
        }
        self.has_quote = True
        self.names += [
            doc.vehicle,
            *(text for ln in doc.lines for text in (ln.description, ln.section)),
        ]
        self.counts |= {
            (f"{count:f}", word)
            for line in doc.lines
            if line.kind != "labour" and (count := counts[line.line_id]) is not None
            for word in names(line.description)
        }
        lines = []
        issues = set[str]()
        for line in doc.lines:
            needs, count = missing(line, priced.get(line.line_id)), counts[line.line_id]
            issues.update(needs)
            settled = "suggested" if line.suggested else "priced"
            lines.append(
                {
                    "line": line.line_id,
                    "kind": line.kind,
                    "description": clean(line.description),
                    "part_number": clean(line.code),
                    "quantity": None if count is None else f"{count:f}",
                    "status": "needs " + ", ".join(needs) if needs else settled,
                    **({"if_needed": True} if line.if_needed else {}),
                    **({"own_markup": True} if line.markup_said else {}),
                    **({"section": clean(line.section)} if line.section else {}),
                }
            )
        had = await self._also_had(db, record, doc) if may_name else None
        rates = {"enter_hourly_rate": "labor rate", "enter_markup": "markup"}
        ask = ["sales tax rate"] if doc.tax_percent is None else []
        ask += [name for issue, name in rates.items() if issue in issues]
        return {
            "quote": record.id,
            "vehicle": clean(doc.vehicle),
            "work": clean(doc.brief),
            "lines": lines,
            "card_fee": doc.card_fee is not None,
            "finished": totals is not None,
            "needs_acceptance": not doc.accepted(),
            **({"ask_for": ask} if ask else {}),
            **({"past_job_also_had": had.names()} if had else {}),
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
            self._starts, self._rates = True, {}  # the rates were for the quote before
            if before is not None:
                self._answers.begun[record.id] = self._answers.latest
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
            doc = doc.without_outdated(old)
            await build.identities(db, record, doc)
            if not same_fields(car, old.car) or not same_request(old.brief, doc.brief, car):
                # Otherwise a value that the owner cleared would come back with a customer's name.
                doc = await self._picked_again(db, old, doc)
        self._answers.about(car, doc.brief)
        return await self._save(db, record, doc)

    async def _add_lines(self, db: AsyncSession, body: AddLines) -> dict[str, Any]:
        no_amounts(*(line.description for line in body.lines))
        record, doc = await self._open(db)
        if len(doc.lines) + len(body.lines) > 200:
            raise ToolError("A quote holds up to 200 lines.")
        taken = [int(m[1]) for line in doc.lines if (m := re.fullmatch(r"L(\d+)", line.line_id))]
        first = max(taken, default=0) + 1
        texts = [text for line in body.lines for text in (line.part_id, line.description)]
        own, car = approvals.chain(record), doc.car or Car()
        jobs = await history.past_jobs(db, [car], texts, exclude_chain=own)
        self._past = (own, car), jobs
        self._doubts = []
        added = [
            await self._line(db, f"L{first + offset}", new, doc, jobs)
            for offset, new in enumerate(body.lines)
        ]
        self._called |= {
            ln.line_id: new.description for ln, new in zip(added, body.lines, strict=True)
        }
        for index, new in enumerate(body.lines):
            others = [*doc.lines, *(ln for ln in added if ln is not added[index])]
            doc, added[index] = self._if_needed(record, doc, added[index], new, others)
        # What waited for the owner waits again, whatever the parts list or a past job says.
        left = list(doc.taken_off)
        for index, new in enumerate(body.lines):
            again = [off for off in left if self._is_same(off, added[index], new.description)]
            left = [off for off in left if off not in again]
            if again:
                waits = hold(added[index], again[-1].held)
                waits = waits.model_copy(update={"held": again[-1].held})
                added[index] = waits.without_kept()  # that was for the line that went
        for index, new in enumerate(body.lines):
            line = added[index]
            if line.kind == "labour" and new.hours_words:
                others = [other for other in (*doc.lines, *added) if other is not line]
                try:
                    added[index] = self._timed(record, new.hours_words, line, others)
                except ToolError as exc:
                    if line.held is None or isinstance(exc, RefusedNumberError):
                        raise  # hours from before the hold don't end it, and the line still waits
        doc = doc.model_copy(update={"lines": (*doc.lines, *added), "taken_off": tuple(left)})
        state = await self._save(db, record, await self._with_hours(doc, jobs, added))
        return state | ({"ask": self._doubts} if self._doubts else {})

    async def _line(
        self, db: AsyncSession, line_id: str, new: NewLine, doc: Document, jobs: Sequence[PastJob]
    ) -> Entry:
        values: dict[str, Any] = {
            "line_id": line_id,
            "kind": new.kind,
            "description": new.description,
            "taxable": True,
            "section": _section(new.section, self._said),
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
        if known.quantity in (None, 1, *numbers(self._said)):
            return known.tidied()
        likely = line.suggested or Suggested()
        likely = likely.model_copy(update={"quantity": known.quantity})
        return line.model_copy(update={"quantity": None, "suggested": likely})

    def _if_needed(
        self,
        record: Estimate,
        doc: Document,
        line: Entry,
        new: NewLine,
        others: Sequence[Entry],
    ) -> tuple[Document, Entry]:
        """The new line with the mark, if the owner said so. Otherwise it is in the total.

        The chat asks about it if the AI meant another thing, or if it may be a line that was
        "if needed" before the chat took it off.
        """
        before = [name for name in doc.removed if _may_be(name, line, new.description)]
        doc = doc.model_copy(
            update={"removed": tuple(name for name in doc.removed if name not in before)}
        )
        if line.kind == "customer_supplied":
            return doc, line
        words = new.if_needed_words
        if words and self._answers.is_if_needed(
            record.id, words, line, others, is_first=self._starts
        ):
            return doc, line.model_copy(update={"if_needed": _mark(words)})
        if words or before:
            line = self._marked_as(
                [gone for gone in self._gone if gone.description in before], line, others
            )
        return doc, line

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
            if line.kind == "labour" and line.quantity is None and line.held is None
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
            values["markup_percent"] = _markup(doc, await preferences(db)) if cost else None
            values["usual_markup"] = values["markup_percent"] is not None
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
        own = await self._own(db)
        jobs = await history.past_jobs(db, cars, texts, exclude_chain=own)
        self._past = (own, cars[1]), jobs
        lines = [await self._priced_again(db, line, old, doc, jobs) for line in doc.lines]
        doc = doc.model_copy(update={"lines": tuple(lines)})
        return await self._with_hours(doc, jobs, doc.lines)

    async def _priced_again(
        self, db: AsyncSession, line: Entry, old: Document, doc: Document, jobs: Sequence[PastJob]
    ) -> Entry:
        priced = line.unit_price is not None or line.unit_cost is not None
        if line.kind not in ("part", "material") or priced or line.held:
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
        self._doubts = []
        if body.action == "remove":
            left = self._still_held(self._replace(doc, line, None), line)
            left = self._without_mark(left, line)
            # "Take the belt off" is a no, so the app doesn't name it again. The AI alone says none.
            if line.kind != "labour" and is_turned_down(line.description, self._answer):
                off = Declined(code=line.code, description=line.description)
                left = left.model_copy(update={"declined": (*left.declined, off)})
            state = await self._save(db, record, left)
            return state | ({"ask": self._doubts} if self._doubts else {})
        if body.action == "customer_supplies":
            if line.kind not in ("part", "material", "customer_supplied"):
                raise ToolError("Only a part or material can be customer supplied.")
            kept = {"line_id", "description", "code", "unit", "taxable", "quantity", "suggested"}
            values = line.model_dump(include=kept | {"section"}) | {"kind": "customer_supplied"}
            if line.effective_quantity is None:
                values["quantity"] = Decimal(1)
            supplied = self._replace(doc, line, Entry.model_validate(values))
            return await self._save(db, record, self._still_held(supplied, line))
        if body.action in ("if_needed", "include"):
            return await self._save(db, record, self._moved(doc, line, body))
        if line.kind == "labour":
            raise ToolError("Use set_hours for labor.")
        try:
            changed = self._counted(line, body.quantity.strip())
        except ValidationError:
            raise ToolError("Give a quantity above zero, such as 2 or 2.5.") from None
        spot = line.cost_said if line.unit_price is None else line.said
        if line.source.startswith(YOU_WROTE) and not (spot and spot.each):
            # That price was for the old quantity. Ask again instead of multiplying it.
            since = spot.message if spot else self._answers.latest
            changed = hold(changed, Held(message=since, price=line.unit_price is not None))
        return await self._save(db, record, self._replace(doc, line, changed.without_kept()))

    def _moved(self, doc: Document, line: Entry, body: ChangeLine) -> Document:
        """The quote with this line out of the total, or in it. Only the owner's words do that."""
        marks = body.action == "if_needed"
        if marks and line.kind == "customer_supplied":
            raise ToolError("A part that the customer supplies costs nothing and is on the quote.")
        if marks == (line.if_needed is not None):
            return doc
        rest = [other for other in doc.lines if other is not line]
        if problem := self._answers.moves(body.words, line, rest, marks=marks):
            raise ToolError(clean(problem))
        mark = _mark(body.words) if marks else None
        return self._replace(doc, line, line.model_copy(update={"if_needed": mark}))

    async def _set_section(self, db: AsyncSession, body: SetSection) -> dict[str, Any]:
        record, doc = await self._open(db)
        chosen = {self._find(doc, line_id).line_id for line_id in body.lines}
        update = {"section": _section(body.section, self._said)}
        lines = [ln.model_copy(update=update) if ln.line_id in chosen else ln for ln in doc.lines]
        return await self._save(db, record, doc.model_copy(update={"lines": tuple(lines)}))

    async def _set_price(self, db: AsyncSession, body: SetPrice) -> dict[str, Any]:
        record, doc = await self._open(db)
        line = self._find(doc, body.line)
        selling = body.meaning == "selling_price"
        kind: What = "selling_price" if selling else "supplier_cost"
        others = [other for other in doc.lines if other is not line]
        if old := self._answers.taken_back(line, body.words, kind, others):
            return await self._save(db, record, self._replace(doc, line, old))
        if not own_price(line):
            problem = "Labor uses the shop rate, and customer-supplied parts have no price."
            raise RefusedNumberError(problem, line, kind, body.words)
        markup = body.meaning == "cost_plus_markup"
        number = (self._answers.old_cost(line, body.words) if markup else None) or (
            self._answers.heard(record.id, body.words, kind, line, others)
        )
        if markup:
            self._answers.check_cost(line, number, others)
        before, line = line, self._answers.tried_again(line, number)
        amount, words = self._shown(number.value, number.clause)
        spot = Said(message=number.at, number=number.place, each=number.each)
        update: dict[str, Any]
        if selling:
            # A cost already given stays beside the price. It no longer sets what is charged.
            was = line.held.kept if line.held and line.held.kept else line
            cost = self._answers.number(was.cost_said, was.unit_cost)
            beside = f"{AND}{YOU_WROTE}\u201c{cost.clause}\u201d" if cost else ""
            source = words + (beside if cost and cost.clause != number.clause else "")
            update = {"unit_price": amount, "markup_percent": None, "said": spot}
            update["usual_markup"] = False
            update["source"] = source if len(source) <= 160 else words
            update |= {"unit_cost": was.unit_cost, "cost_said": was.cost_said}
        elif body.meaning == "supplier_cost" and self._answers.joins(line, number, body.words):
            beside = f"{AND}{words}" if line.source else ""  # one typed in the workspace has none
            fits = beside not in f"{AND}{line.source}" and len(line.source + beside) <= 160
            update = {"unit_cost": amount, "cost_said": spot}
            update["source"] = line.source + beside if fits else line.source
        else:
            if markup:
                self._answers.check_markup(line)
            own, usual = line.markup_said, _markup(doc, await preferences(db))
            update = {
                "unit_price": None,
                "unit_cost": amount,
                "markup_percent": own.percent if own else usual,
                "usual_markup": own is None and usual is not None,
                "source": f"{words}{PLUS_MARKUP}",
                "said": None,
                "cost_said": spot,
            }
        update["held"] = None
        return await self._save(
            db, record, self._replace(doc, before, line.model_copy(update=update))
        )

    async def _hold(self, refused: RefusedNumberError) -> None:
        """Whatever the app refused for a line holds it, whatever comes next."""
        if self._sessions is None:
            return
        try:
            async with self._sessions.begin() as db:
                record, doc = await self._open(db)
                own = refused.line
                held = self._answers.refused(record.id, doc.lines, refused)
                if held is None:
                    return
                if own.line_id in {line.line_id for line in doc.lines}:
                    lines = [
                        hold(ln, held) if ln.line_id == own.line_id else ln for ln in doc.lines
                    ]
                    doc = doc.model_copy(update={"lines": tuple(lines)})
                else:  # a labor line that isn't added now. It waits when it is.
                    off = TakenOff(description=own.description, labor=True, held=held)
                    doc = doc.model_copy(update={"taken_off": (*doc.taken_off, off)})
                await self._save_holds(db, record, doc)
        except (SQLAlchemyError, ToolError) as exc:
            log.error("hold_line_failed", error=type(exc).__name__)

    async def _settle(self) -> None:
        """At the end of a reply: hold what the model left out, and free what it put right."""
        if self._sessions is None or self._chat is None:
            return
        try:
            async with self._sessions.begin() as db:
                if await self._current(db):
                    record, doc = await self._open(db)
                    doc = self._answers.settled(record.id, doc)
                    await self._save_holds(db, record, doc)
                    # A change that was passed over is said below the quote, and so is a price
                    # for a line that still charges the old one.
                    old = {line.line_id for line in doc.lines if has_value(line)}
                    left = self._answers.not_used(doc)
                    self._show = self._show or any(one.changes or one.named & old for one in left)
        except (SQLAlchemyError, ToolError, ValueError) as exc:
            log.error("settle_failed", error=type(exc).__name__)

    async def _save_holds(self, db: AsyncSession, record: Estimate, doc: Document) -> None:
        """Nothing new is shown for a hold alone, unless a price or hours went with it."""
        before = saved(Document, record.document)
        held = {line.line_id: line.held for line in before.lines}
        if (
            any(line.held != held.get(line.line_id) for line in doc.lines)
            or doc.taken_off != before.taken_off
        ):
            gone = {line.line_id for line in before.lines if has_value(line)}
            gone -= {line.line_id for line in doc.lines if has_value(line)}
            show = self._show or bool(gone)
            await self._save(db, record, doc)
            self._show = show

    def _still_held(self, doc: Document, line: Entry) -> Document:
        """The quote after this line went. If it waited for the owner, the same item still does."""
        if line.held is None:
            return doc
        labor = line.kind == "labour"
        off = TakenOff(description=line.description, labor=labor, held=line.held)
        for other in doc.lines:
            if self._is_same(off, other):
                # A line with a price or hours that the owner gave is settled.
                value = other.quantity if labor else other.unit_price
                said = other.held or self._answers.number(other.said, value)
                return doc if said else self._replace(doc, other, hold(other, line.held))
        return doc.model_copy(update={"taken_off": (*doc.taken_off, off)})

    def _without_mark(self, doc: Document, line: Entry) -> Document:
        """The quote after an "if needed" line went. The same line in the same reply is marked."""
        if line.if_needed is None:
            return doc
        self._gone.append(line)
        for other in doc.lines:
            called = self._called.get(other.line_id)
            if called and other.if_needed is None and _may_be(line.description, other, called):
                rest = [one for one in doc.lines if one is not other]
                return self._replace(doc, other, self._marked_as([line], other, rest))
        return doc.model_copy(update={"removed": (*doc.removed, line.description)})

    def _marked_as(self, gone: Sequence[Entry], line: Entry, others: Sequence[Entry]) -> Entry:
        """The line with the mark of the one that it surely replaces. Otherwise the chat asks.

        A mark that is wrong takes a price out of the total, so a name that is only alike is not
        enough. The owner's own words come first: "the flywheel goes in now".
        """
        if self._answers.moves(self._answer, line, others, marks=False) is None:
            return line
        called = self._called[line.line_id]
        if len(gone) == 1 and self._takes_the_place(gone[0], line, called):
            return line.model_copy(update={"if_needed": gone[0].if_needed})
        self._doubts.append(
            clean(not_marked("", "", line.description, ()) or "")  # says what to ask
        )
        return line

    def _takes_the_place(self, gone: Entry, line: Entry, called: str) -> bool:
        if gone.kind != line.kind:
            return False
        if _same_name(gone.description, line.description):
            return True
        # The part from the shop's list has the list's name.
        return bool(line.catalogue_id) and (
            is_listed_choice(self._answer, line.code) and _may_be(gone.description, line, called)
        )

    @staticmethod
    def _is_same(off: TakenOff, line: Entry, called: str = "") -> bool:
        kind = line.kind == "labour" if off.labor else own_price(line)
        return kind and same_item(off.description, line.description, line.code, called)

    async def _set_hours(self, db: AsyncSession, body: SetHours) -> dict[str, Any]:
        record, doc = await self._open(db)
        line = self._find(doc, body.line)
        if line.kind != "labour":
            problem = "That line is not labor."
            raise RefusedNumberError(problem, line, "hours", body.words)
        others = [other for other in doc.lines if other is not line]
        if old := self._answers.taken_back(line, body.words, "hours", others):
            return await self._save(db, record, self._replace(doc, line, old))
        changed = self._timed(record, body.words, line, others)
        return await self._save(db, record, self._replace(doc, line, changed))

    def _timed(self, record: Estimate, words: str, line: Entry, others: Sequence[Entry]) -> Entry:
        """The labor line with the hours in these words."""
        number = self._answers.heard(record.id, words, "hours", line, others)
        hours, source = self._shown(number.value, number.clause)
        spot = Said(message=number.at, number=number.place)
        values = {"quantity": hours, "hours_confirmed": True, "source": source, "said": spot}
        return line.model_copy(update=values | {"held": None})

    async def _set_rate(self, db: AsyncSession, body: SetRate) -> dict[str, Any]:
        """A rate in the owner's words, for this quote only. The settings never change here."""
        record, doc = await self._open(db)
        if body.line:
            return await self._save(db, record, await self._with_own_markup(db, doc, body))
        rates = {"tax": doc.tax_percent, "labor": doc.hourly_rate}
        rates["markup"] = _markup(doc, await preferences(db))
        old = rates[body.which]
        rate = self._answers.rate(doc, body.which, body.words, is_set=old is not None)
        if not rate.is_step_from(old):
            raise ToolError("That goes the other way than the rate on the quote. Ask what it is.")
        state = await self._save(db, record, doc.with_rate(body.which, rate.value))
        self._rates[body.which] = rate.clause
        return state

    async def _with_own_markup(self, db: AsyncSession, doc: Document, body: SetRate) -> Document:
        """The quote with a markup for one line, or with the usual one on it again."""
        line = self._find(doc, body.line)
        if body.which != "markup" or not own_price(line):
            raise ToolError("Only a markup can be for one line, and labor has none.")
        read = self._answers.line_markup(doc, line, body.words)
        if line.held and self._answers.is_only_markup(line.held, doc.lines):
            changed = release(line)
        elif line.held or line.unit_price is not None:
            raise ToolError(
                "This line has or waits for a selling price, and a markup goes on what the shop "
                "pays. If the user gave their cost, set that first. Use cost_plus_markup if it "
                "replaces a price of theirs. Otherwise ask what the line costs them."
            )
        else:
            changed = line
        own, usual = None, _markup(doc, await preferences(db))
        if read.percent is not None:
            words = clean(" ".join(read.words.split()))[:160].strip()
            place = min(read.places)
            own = OwnMarkup(
                percent=read.percent, words=words, message=self._answers.latest, number=place
            )
        update: dict[str, Any] = {"markup_said": own, "markup_percent": None, "usual_markup": False}
        return self._replace(doc, line, with_markup(changed.model_copy(update=update), usual))

    async def _set_card_payment(self, db: AsyncSession, body: SetCardPayment) -> dict[str, Any]:
        record, doc = await self._open(db)
        fee = (await preferences(db)).card_fee if body.by_card else None
        if body.by_card and fee is None:
            raise ToolError("No card fee is set. An administrator can add it in the workspace.")
        return await self._save(db, record, doc.model_copy(update={"card_fee": fee}))

    async def _leave_out(self, db: AsyncSession, body: LeaveOut) -> dict[str, Any]:
        """The owner says no to parts that the past job had. Only the sentence about them goes."""
        record, doc = await self._open(db)
        had = await self._also_had(db, record, doc)
        if had is None:  # such as a second "no belt"
            self._show = True
            return await self._state(db, record, doc)
        if any(not any(p.is_on([("", item)]) for p in had.parts) for item in body.items):
            raise ToolError("Use names from past_job_also_had in the latest quote result.")
        lines = {word for line in doc.lines for word in names(line.description)}
        try:
            chosen = turned_down(
                had, body.items, body.words, self._answer, self._reply, on_quote=lines
            )
        except NotNamedError as exc:
            raise ToolError(f"{exc} Ask whether these parts belong on the quote.") from None
        off = (*doc.declined, *declined(chosen))
        return await self._save(db, record, doc.model_copy(update={"declined": off}))

    async def _show_quote(self, db: AsyncSession, body: ShowQuote) -> dict[str, Any]:
        record, doc = await self._open(db)
        if doc != saved(Document, record.document):
            return await self._save(db, record, doc)  # a setting it was waiting for has arrived
        self._show = True
        return await self._state(db, record, doc)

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
        was_shown = self._was_shown(record, doc) or self._were_shown(record, doc, body.lines)
        if doc != stored or not (doc.accepted() or was_shown):
            raise ToolError(
                "The user has not seen the quote as it is now. Call show_quote, and ask them "
                "to check it and accept it."
            )
        waiting = body.lines or [line.line_id for line in doc.lines if line.suggested]
        about = self._about(doc, waiting)[0] if waiting else set()
        is_named = bool(body.lines) and bool(
            names & set(re.findall(r"[\w']+", body.words.casefold()))
        )
        prose = hide_quotes(self._reply, by_user=False)
        # "Is the quote for the 2015 Mustang ready for Demo Shop?"
        about |= {*f"{doc.vehicle} {doc.customer}".casefold().split()}
        if not is_named and is_for_something_else(self._answer, prose, names=about):
            raise ToolError(
                "That yes may answer your last question, which was about something else than the "
                "quote. Nothing is accepted. Do what they agreed to, if your tools can. Then ask "
                "only whether they accept the quote."
            )
        try:
            after = doc.accept(body.lines)
        except ValueError as exc:
            raise ToolError(clean(str(exc))) from None
        if not body.lines and (had := await self._also_had(db, record, doc)):
            # They said yes to the quote without these.
            after = after.model_copy(
                update={"declined": (*doc.declined, *declined(shown(had, self._reply)))}
            )
        state = (
            await self._state(db, record, doc)
            if after == stored
            else await self._save(db, record, after, agreed=True)
        )
        self._agreed = (record.id, record.generation)
        self._answers.accepted |= known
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

    def _is_on_screen(self, record: Estimate, doc: Document) -> bool:
        """Whether the last quote in this chat has these lines, also some replies ago."""
        drawn = next((text for text in reversed(self._asked) if number_shown(text)), "")
        is_same = record.shown_generation == record.generation
        return is_same and shows(drawn, record.id, doc)

    def _was_shown(self, record: Estimate, doc: Document) -> bool:
        """Whether the last reply had this quote below it, and nothing changed since.

        The reply is compared too: in an older branch of the chat, another version is on screen.
        """
        if record.shown_generation != record.generation:
            return False
        now = (record.id, record.generation)
        return self._agreed == now or shows(self._reply, record.id, doc)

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
