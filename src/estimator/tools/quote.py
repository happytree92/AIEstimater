"""What the chat can do to a quote (DEVELOPER_PLAN §7.4, ADR-0039).

Results name parts, jobs and what is still missing. They never contain a price, so the
model can't repeat or change one. The quote itself is drawn by `render.block`.
"""

import json
import re
import time
from collections.abc import Callable, Collection, Coroutine, Mapping, Sequence, Set
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.concurrency import run_in_threadpool

from estimator.db.models import Estimate, Part, TechnicalReference
from estimator.engine.preview import Record
from estimator.ingest.cart import Cart, CartError
from estimator.observability.logging import get_logger
from estimator.tools import list_store, manuals, prose
from estimator.tools.agreed import (
    LABOR_WORDS,
    FitAnswer,
    asks_another,
    asks_by_name,
    called,
    doubt,
    fit_answer,
    is_about_it,
    is_for_something_else,
    part_asked,
    says_no_more,
)
from estimator.tools.answers import (
    AND,
    Answers,
    RefusedNumberError,
    ToolError,
    clean,
    clean_number,
    own_price,
)
from estimator.tools.big_jobs import budget, condition, own_markup
from estimator.tools.cart_lines import (
    check_vehicle,
    core_follows,
    may_be_twice,
    passes_on,
    put_on,
    vehicle_of,
)
from estimator.tools.fit import (
    BY_THE_AI,
    Records,
    after_a_change,
    called_lines,
    doubts,
    has_no_vehicle,
    is_ours,
    noted,
    numbers_on,
    taken_over,
)
from estimator.tools.held import has_value, hold, release
from estimator.tools.items import names, same_item
from estimator.tools.job_lists import (
    MOST_LINES,
    JobList,
    ListLine,
    RefusedListError,
    adds_to,
    broken_text,
    draft,
    fitting,
    for_own_car,
    for_vehicle,
    forgotten_text,
    full_text,
    has_another_name_for,
    is_blank,
    is_clear,
    made_for_text,
    maybe_twice,
    offer_text,
    saved_text,
    twice_text,
    unchanged_text,
    unclear_text,
    unknown_text,
    used_text,
    which_text,
)
from estimator.tools.job_lists import called as listed_as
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
from estimator.tools.list_store import standing_lists
from estimator.tools.list_words import read
from estimator.tools.manuals import Manual
from estimator.tools.owner_words import RefusedError, numbers
from estimator.tools.price_words import What
from estimator.tools.private import IDENTIFIER, NAME, Private
from estimator.tools.render import (
    ALSO_HAD,
    NO_VEHICLE_ENTERED,
    NOTHING_SIMILAR,
    PLUS_MARKUP,
    block,
    cell,
    from_a_job,
    missing,
    own_prose,
    price,
    shows,
)
from estimator.tools.schemas import (
    SCHEMAS,
    Accept,
    AddLines,
    ChangeLine,
    CopyQuote,
    FindParts,
    FindPastJobs,
    LeaveOut,
    LookInManuals,
    LookUp,
    NewLine,
    OwnerWords,
    SetBudget,
    SetCardPayment,
    SetHours,
    SetJob,
    SetPrice,
    SetRate,
    SetSection,
    ShowQuote,
)
from estimator.tools.searches import Job, Searches, customers
from estimator.tools.shop_words import is_parts_only, names_another_car
from estimator.workspace import approvals, build, history
from estimator.workspace.catalogue import normalize
from estimator.workspace.documents import (
    YOU_WROTE,
    Declined,
    Document,
    Doubted,
    Entry,
    Held,
    IfNeeded,
    Listed,
    OwnMarkup,
    Preferences,
    Said,
    Suggested,
    TakenOff,
    saved,
    section_name,
    with_markup,
)
from estimator.workspace.exports import Links, current_pdf
from estimator.workspace.listed import cars_left, on_other_car, without_numbers
from estimator.workspace.shop import preferences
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
from estimator.workspace.vehicle import (
    Car,
    adds_a_trim,
    compare,
    differs,
    numbers_written,
    only_adds,
    same_fields,
    same_known_engine,
    same_model,
)

log = get_logger(__name__)

__all__ = ["SCHEMAS", "Accept", "SetPrice", "Toolbox"]

LOOK_UP = "look_up"
NOT_SAID = (
    "The user's latest message doesn't plainly say so, or it is a question or a no. Nothing "
    "happened. If they want it, they can say it like this: %s my cam list."
)
# What the owner may call a line when they agree to it.
_NUMBERED = ("part", "material", "customer_supplied")
_ENGINE = re.compile(r"\b(?:engines?|motors?|liters?|litres?|cylinders?|v\d+|\d\.\d ?l?)\b")
PART_WORDS = {"part", "parts", "price", "one", "ones"}


_SPOKEN = (
    "(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven"
    "|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|an?|half an?|few|couple(?: of)?)"
)
_AMOUNT = re.compile(
    r"[$€£¥]|\d[ \t-]*(?:[a-z]+[ \t]+)?(?:hours?|hrs?)\b|\d[ \t]*(?:dollars?|bucks?|usd|cad)\b"
    r"|\b(?:costs?|prices?|priced|totals?)\b\D{0,12}\d"
    # "nineteen hundred", "two grand", "fifty bucks", "eighteen hours"
    rf"|\b{_SPOKEN}[\s-]+(?:hundred|thousand|grand(?!\s+(?:am|caravan|cherokee|marquis|national|prix"
    r"|vitara)\b)|(?:and a half )?(?:hours?|hrs?)\b)|\b(?:dollars?|bucks?)\b|\bday and a half\b"
    # 1,899 and 189.99, but not "60,000 mile service". Then 1.9k, "918 each" and "sells 1899".
    r"|(?<![\w.,])\d{1,3}(?:,\d{3})+(?!\w)(?!\s*-?\s*(?:miles?|mi|km|k|rpm|lbs?|pounds?|cc|psi)\b)"
    r"|(?<![\w.,])\d{3,}\.\d\d(?!\w)|(?<![\w.])\d+\.\d+k\b|\d\d(?:\.\d+)?\s*(?:each|apiece)\b"
    r"|\b(?:sells?|sold|selling|pays?|paid|worth)\b\D{0,12}\d\d",
    re.I,
)


def no_amounts(*texts: str) -> None:
    """The model names things. It can't put a price or hours into the quote as a name."""
    if any(_AMOUNT.search(text) for text in texts):
        raise ToolError("Leave prices and hours out of names. Use set_price or set_hours.")


_YES = re.compile(r"\s*(?:yes|yeah|yep|yup|right|correct|exactly)\b", re.I)


def _name(text: str) -> str:
    """The AI's name for a section or a version: one line, without an amount."""
    no_amounts(text)
    return clean(section_name(text))


def _item(text: str, kind: str) -> str:
    """A row's item. Ten digits are a part number only on a part. Elsewhere they can be a phone."""
    return clean_number(text) if kind in _NUMBERED else clean(text)


def _markup(doc: Document, prefs: Preferences) -> Decimal | None:
    """The markup for costs on this quote: its own, or else the shop's."""
    return prefs.markup_percent if doc.markup_percent is None else doc.markup_percent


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


def _has_work(doc: Document) -> bool:
    return any(line.kind in ("labour", "service") for line in doc.counted())


def _is_same_vehicle(seen: Document, doc: Document) -> bool:
    """Whether it says no less than before. "It fits, it's the 2.5" adds the engine first."""
    return seen.vehicle == doc.vehicle or (
        seen.car is not None and doc.car is not None and only_adds(seen.car, doc.car)
    )


def _fields(exc: ValidationError) -> str:
    fields = sorted({".".join(map(str, e["loc"])) or "input" for e in exc.errors()})
    return "Check these fields: " + ", ".join(fields)


_CHECK_THE_FIT = "Check that it fits."
_NO_LABOR = (
    "No labor is on this quote. Unless the user said that it is parts only, add a labor line now, "
    "and ask for the hours if it needs them."
)
NO_VEHICLE_IN_CART = (
    "I couldn't read the cart's vehicle. Nothing was added. Write the vehicle and the work first, "
    "then paste the cart again."
)


class Toolbox:
    """Runs the tools for one chat request, one at a time."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession] | None,
        chat_ref: str | None,
        said: Sequence[str],
        exchange: tuple[str, str] = ("", ""),
        asked: Sequence[str] = (),
        searches: Searches | None = None,
        private: Private | None = None,
        links: Links | None = None,
    ) -> None:
        """`said` are the owner's messages, and `asked` the reply before each as they saw it.

        `exchange` is the last reply as the user saw it, and what they answered.
        """
        self.searches = searches or Searches(sessions, said)
        self._private = private or Private(said)
        self._links = links  # None: the workspace is off, so there is nothing to open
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
        self._lacks_vehicle = False  # whether a similar past job has no vehicle
        self._starts = False  # whether this reply has started the quote
        # The past jobs that a quote may learn from, and whose own invoices are not among them.
        self._past: tuple[tuple[str | None, Car], Sequence[PastJob]] | None = None
        self._rates: dict[str, str] = {}  # the owner's words for each rate that this reply set
        self.results: list[str] = []
        self.hours: set[str] = set()  # hours from records or the quote, which it may repeat
        self.names: list[str] = []  # names it may repeat, with the numbers in them
        self.counts: set[tuple[str, str]] = set()  # such as ("4", "plug")
        self.has_quote = False
        self._vin: Car | None = None  # the vehicle of the VIN in this chat
        self._vin_is_new = False
        self.manual_block = ""  # pages of the shop's manuals, above the quote
        self.notes: list[str] = []  # what the app says about job lists, above the quote
        self._put: set[int] = set()  # the lists that this reply has put on the quote
        self._fresh: set[str] = set()  # the lines that this reply has added
        self._stated = list(said)  # and the vehicle of a cart that they pasted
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
            "set_budget": (SetBudget, self._set_budget),
            "copy_quote": (CopyQuote, self._copy_quote),
            "leave_out": (LeaveOut, self._leave_out),
            "save_job_list": (OwnerWords, self._save_job_list),
            "use_job_list": (OwnerWords, self._use_job_list),
            "forget_job_list": (OwnerWords, self._forget_job_list),
            "look_in_manuals": (LookInManuals, self._look_in_manuals),
            "show_quote": (ShowQuote, self._show_quote),
            "accept": (Accept, self._accept),
        }

    def use_vin(self, car: Car, *, is_new: bool) -> None:
        """The vehicle that a VIN in the chat stands for. It counts as written by the owner."""
        self._vin, self._vin_is_new = car, is_new
        self._stated.append(car.text())
        self.searches.facts.append(car.text())

    def _by_vin(self, car: Car, *, new_quote: bool) -> Car:
        """The same model with the year and engine of the VIN, which the AI may have dropped."""
        known = self._vin
        if known is None or not known.engine:
            return car
        bare = [one.model_copy(update={"year": None, "engine": ""}) for one in (known, car)]
        if compare(*bare) == "other":
            return car
        if not self._vin_is_new:
            # Later it only fills in what the AI dropped. A new quote is often for another car.
            if new_quote or car.engine or car.year not in (None, known.year):
                return car
        elif (own := set(car.sizes()) - set(known.sizes())) and any(
            size in text for size in own for text in self._stated[:-1]
        ):
            return car  # the owner wrote another engine beside the VIN
        return car.model_copy(update={"year": known.year, "engine": known.engine})

    async def manuals(self) -> tuple[list[Manual], Car | None]:
        """The shop's own manuals, and the vehicle to look for."""
        if self._sessions is None:
            return [], None
        try:
            async with self._sessions() as db:
                source = TechnicalReference
                rows = await db.execute(select(source.id, source.label, source.pages))
                record = await self._current(db)
                car = saved(Document, record.document).car if record else None
                return [Manual(*row) for row in rows], car or self._vin
        except (SQLAlchemyError, ValueError) as exc:
            log.error("manuals_unavailable", error=type(exc).__name__)
            return [], None

    async def _look_in_manuals(self, _: AsyncSession, body: LookInManuals) -> dict[str, Any]:
        every, car = await self.manuals()
        if car is None:
            raise ToolError("Ask for the vehicle first, so that no page of another one is shown.")
        hits = await run_in_threadpool(manuals.find, body.words, every, car)
        if hits and self._links:
            self.manual_block = manuals.block(hits, self._links.base)
        shown = len(hits) if self.manual_block else 0
        return {"pages_shown": shown, "note": "The user sees them below your reply. You don't."}

    async def run(self, name: str, payload: object) -> tuple[str, bool]:
        """The result for the model, and whether it is an error. Never raises for bad input."""
        error = "This tool does not exist."
        body: Record | None = None
        if name == LOOK_UP:
            return await self._looked_up(payload)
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
                error = _fields(exc)
            except SQLAlchemyError as exc:
                log.error("tool_storage_error", tool=name, error=type(exc).__name__)
                error = "The shop's records are not available right now."
        return error, True

    async def will_search(self, name: str, payload: object) -> bool:
        """Whether this call is a web search that goes out. `run` has to follow."""
        if name != LOOK_UP:
            return False
        try:
            body = LookUp.model_validate(payload)
        except ValidationError:
            return False
        return await self.searches.prepare(body, self._to_look_up)

    async def _looked_up(self, payload: object) -> tuple[str, bool]:
        """The findings of the search that `will_search` prepared. No transaction is open."""
        try:
            LookUp.model_validate(payload)
        except ValidationError as exc:
            return _fields(exc), True
        return json.dumps(await self.searches.answer(), ensure_ascii=False), False

    async def _to_look_up(self, db: AsyncSession) -> Job | None:
        record = await self._current(db)
        if record is None:
            return None
        doc = saved(Document, record.document)
        past = await self._past_jobs(db, record, doc)
        # Also one that is only offered, for the same model with another or no known engine: the
        # owner says whether to use it before a search.
        car = doc.car or Car()
        fit = fitting(await standing_lists(db), doc.brief, car)
        offered = any(same_model(one.car, car) for one in fit.offered)
        has_list = fit.itself is not None or offered
        return Job(record.id, doc, past, await customers(db, self._chat), self._chat, has_list)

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

    async def name_customer(self) -> str:
        """Put the name that the owner just gave on the quote, and return the quote's name.

        The AI never sees it (ADR-0051). "For Mike" fills an empty name, and only "customer: Mike"
        replaces one.
        """
        if self._sessions is None or self._chat is None:
            return ""
        try:
            async with self._sessions.begin() as db:
                record = await self._current(db, lock=True)
                if record is None:
                    return ""
                doc = saved(Document, record.document)
                new = self._private.sure or (self._private.latest if not doc.customer else "")
                if new and new != doc.customer and not self._starts:
                    self._show = self._show or doc.accepted()  # now there can be a PDF
                    doc = doc.model_copy(update={"customer": new})
                    await build.identities(db, record, doc)
                    await self._save(db, record, doc)
                return doc.customer
        except (SQLAlchemyError, ValueError) as exc:
            log.error("customer_not_saved", error=type(exc).__name__)
            return ""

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
            pdf = await self._pdf_link(db, record)
            # Showing a quote is no change to it, so the date of the last change stays.
            shown = {"shown_generation": record.generation, "modified": Estimate.modified}
            await db.execute(update(Estimate).where(Estimate.id == record.id).values(shown))
            doc = saved(Document, record.document)
            had = await self._also_had(db, record, doc)
            self._say(twice_text(maybe_twice(doc.lines, self._fresh)))
            # Once, so that the owner knows why everything is asked. Later replies don't say it.
            nothing = False
            if self._starts:
                jobs = await self._past_jobs(db, record, doc)
                nothing = not (await run_in_threadpool(work_on_record, doc, jobs)).is_known
            note = NO_VEHICLE_ENTERED if self._lacks_vehicle else NOTHING_SIMILAR
            return f"{note}\n\n" * nothing + block(
                record.id,
                doc,
                numbers_written(self._stated),
                self._answers.not_used(doc),
                self._rates,
                (had.job, had.names()) if had else None,
                no_labor=self._lacks_labor(doc),
                pdf=pdf,
            )

    async def _pdf_link(self, db: AsyncSession, record: Estimate) -> str:
        """A link to the PDF of an accepted quote, or "". The PDF is made here if it's not there."""
        doc = saved(Document, record.document)
        if self._links is None or not doc.accepted() or not doc.customer:
            return ""
        try:
            async with db.begin_nested():
                revision = await current_pdf(db, record, doc, await preferences(db))
            return self._links.to(record.id, revision, time.time())
        except (SQLAlchemyError, ValueError, ArithmeticError, OSError) as exc:
            log.error("pdf_not_made", error=type(exc).__name__)
            return ""

    async def add_cart(self, cart: Cart) -> None:
        """Put a pasted cart on the quote, or start one with it. All of it, or CartError."""
        if self._sessions is None or self._chat is None:
            raise CartError("The shop's records are not available. Nothing was added.")
        car = vehicle_of(cart)
        try:
            async with self._sessions.begin() as db:
                prefs = await preferences(db)
                record = await self._current(db, lock=True)
                check = ""
                if record is None:
                    if car is None:
                        raise CartError(NO_VEHICLE_IN_CART)
                    doc = Document(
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
                    self._stated.append(car.text())
                    self.notes.append("I started a quote with this cart. What work is it for?")
                else:
                    doc = await self._filled(db, saved(Document, record.document))
                    check = check_vehicle(doc.car, car, clean(doc.vehicle))
                after, notes = put_on(doc, cart, _markup(doc, prefs), datetime.now(UTC).date())
                if after is not doc:
                    await self._save(db, record, after)
                self._show = True
                self.notes += [*filter(None, [check]), *notes, *may_be_twice(after)]
        except ToolError as exc:
            raise CartError(f"{exc} Nothing was added.") from None
        except (SQLAlchemyError, ValueError) as exc:
            log.error("cart_not_added", error=type(exc).__name__)
            raise CartError("I couldn't save the cart. Nothing was added.") from None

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
        self._remember(record, doc)
        return record, doc

    def _remember(self, record: Estimate, doc: Document) -> None:
        """The quote as it was before this message changed it, and whether it was on screen."""
        if not self._opened:
            self._opened = True
            self._seen = (record.id, doc) if self._was_shown(record, doc) else None
            self._answers.before = doc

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
        self.names += [doc.vehicle, doc.version, *(line.description for line in doc.lines)]
        self.names += [line.section for line in doc.lines if line.section]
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
                    "part_number": _item(line.code, line.kind),
                    "quantity": None if count is None else f"{count:f}",
                    "status": "needs " + ", ".join(needs) if needs else settled,
                    **({"if_needed": True} if line.if_needed else {}),
                    **({"own_markup": True} if line.markup_said else {}),
                    **({"section": line.section} if line.section else {}),
                }
            )
        had = await self._also_had(db, record, doc) if may_name else None
        check = [
            {"lines": [line.line_id for _, line in lines], "why": clean(reason)}
            for reason, lines in doubts(doc)
        ]
        rates = {"enter_hourly_rate": "labor rate", "enter_markup": "markup"}
        ask = ["sales tax rate"] if doc.tax_percent is None else []
        ask += [name for issue, name in rates.items() if issue in issues]
        return {
            "quote": record.id,
            "vehicle": clean(doc.vehicle),
            "work": clean(doc.brief),
            "lines": lines,
            "card_fee": doc.card_fee is not None,
            **({"version": clean(doc.version)} if doc.version else {}),
            **({"has_budget": True} if doc.budget is not None else {}),
            "finished": totals is not None,
            "needs_acceptance": not doc.accepted(),
            **({"ask_for": ask} if ask else {}),
            **({"past_job_also_had": had.names()} if had else {}),
            **({"check_fit": check} if check else {}),
            **({"no_labor": _NO_LABOR} if self._lacks_labor(doc) else {}),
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
                    "part_number": clean_number(part.details["sku"] or part.details["name"]),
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
            candidates = [
                row
                for row in rows
                if compare(body, cars[row[0]]) == match
                and (cars[row[0]].text() or not names_another_car(reviews[row[0]]["label"], body))
            ]
            # The words of the vehicle say nothing about the work. "Turbo" in the engine box may.
            query = f"{body.model_copy(update={'engine': ''}).text()} {body.work}"
            for found in history.rank(candidates, query, for_draft=True, scope=body.work):
                review = reviews[found["id"]]
                kinds = review.get("categories") or ["unknown"] * len(review["invoice"]["lines"])
                items = [
                    {
                        "kind": kind,
                        "item": _item(line.get("item", ""), kind),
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
        self._lacks_vehicle = any(not job["vehicle"] for job in shown)
        self.hours |= {
            item["quantity"] for job in shown for item in job["billed"] if item["kind"] == "hours"
        }
        return {"jobs": shown}

    # --- Changes -------------------------------------------------------------------

    async def _set_job(self, db: AsyncSession, body: SetJob) -> dict[str, Any]:
        car = await self._with_engine(
            db, Car(year=body.year, make=body.make, model=body.model, engine=body.engine), body
        )
        car = self._by_vin(car, new_quote=body.new_quote)
        no_amounts(car.text(), body.work)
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
                # A second quote is often for somebody else, so only the latest message counts.
                customer=self._private.stated if before is None else self._private.latest,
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
            self._fresh, self._put = set(), set()
            doc = await self._start_from_list(db, record, doc)
            if before is not None:
                self._answers.begun[record.id] = self._answers.latest
        else:
            old = await self._filled(db, saved(Document, record.document))
            placed = tuple(map(self._answers.placed, old.lines))
            self._remember(record, old.model_copy(update={"lines": placed}))
            doc = old.model_copy(
                update={
                    "brief": body.work,
                    "vehicle": car.text(),
                    "car": car,
                }
            )
            doc = self._list_on_other_car(old, doc.without_outdated(old))
            await build.identities(db, record, doc)
            is_other = not same_fields(car, old.car) or not same_request(old.brief, doc.brief, car)
            if (doc.lines or doc.doubted) and (is_other or old.vehicle != doc.vehicle):
                jobs = await self._jobs_for(db, old, doc)
                if is_other:
                    # Otherwise a value that the owner cleared would come back with a name.
                    doc = await self._picked_again(db, old, doc, jobs)
                doc = await run_in_threadpool(self._checked_again, record.id, old, doc, jobs)
        self._answers.about(car, doc.brief)
        return await self._save(db, record, doc)

    async def _add_lines(self, db: AsyncSession, body: AddLines) -> dict[str, Any]:
        no_amounts(*(text for line in body.lines for text in (line.description, line.concern)))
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
        added = await self.searches.marked(db, self._chat, added)
        added = [
            await run_in_threadpool(self._with_concern, record.id, new, line, doc, jobs)
            for new, line in zip(body.lines, added, strict=True)
        ]
        added = [
            self._marked(line, new, [other for other in (*doc.lines, *added) if other is not line])
            for line, new in zip(added, body.lines, strict=True)
        ]
        added, left = self._waiting_again(doc, added, [new.description for new in body.lines])
        for index, new in enumerate(body.lines):
            line = added[index]
            if line.kind == "labour" and new.hours_words:
                others = [other for other in (*doc.lines, *added) if other is not line]
                try:
                    added[index] = self._timed(record, new.hours_words, line, others)
                except ToolError as exc:
                    if line.held is None or isinstance(exc, RefusedNumberError):
                        raise  # hours from before the hold don't end it, and the line still waits
        doc = doc.model_copy(update={"lines": (*doc.lines, *added), "taken_off": left})
        self._fresh |= {line.line_id for line in added}
        state = await self._save(db, record, await self._with_hours(doc, jobs, added))
        return state | ({"ask": self._doubts} if self._doubts else {})

    def _marked(self, line: Entry, new: NewLine, others: Sequence[Entry]) -> Entry:
        """Out of the total if the owner said "if needed". Without their words it is in it."""
        if not new.if_needed or line.kind == "customer_supplied":
            return line
        found = (condition(said, line, others) for said in reversed(self._said))
        if words := next(filter(None, found), ""):
            return line.model_copy(update={"if_needed": IfNeeded(words=clean(words))})
        self._doubts.append(f"Is {clean(line.description)} only if needed? It is in the total now.")
        return line

    def _waiting_again(
        self, doc: Document, added: Sequence[Entry], called: Sequence[str]
    ) -> tuple[list[Entry], tuple[TakenOff, ...]]:
        """What waited for the owner waits again, whatever the parts list or a past job says.

        `called` is what each line was called when it was asked for. Also returns what still waits.
        """
        left, lines = list(doc.taken_off), list(added)
        for index, name in enumerate(called):
            again = [off for off in left if self._is_same(off, lines[index], name)]
            left = [off for off in left if off not in again]
            if again:
                waits = hold(lines[index], again[-1].held)
                waits = waits.model_copy(update={"held": again[-1].held})
                lines[index] = waits.without_kept()  # that was for the line that went
        return lines, tuple(left)

    async def _line(
        self, db: AsyncSession, line_id: str, new: NewLine, doc: Document, jobs: Sequence[PastJob]
    ) -> Entry:
        values: dict[str, Any] = {
            "line_id": line_id,
            "kind": new.kind,
            "description": new.description,
            "taxable": True,
            "section": _name(new.section),
        }
        if new.kind == "labour":
            usual = (await preferences(db)).tax_labor
            values |= {"unit": "hr", "taxable": doc.taxes_labor(usual)}
        elif new.kind in ("part", "material"):
            values |= await self._known_price(db, new, doc, jobs)
        try:
            entry = Entry.model_validate(values)
            if new.kind == "labour":
                return entry
            return self._counted(entry, new.quantity.strip() or None)
        except ValidationError:
            raise ToolError(f"Check the quantity and name of “{new.description[:60]}”.") from None

    def _with_concern(
        self, quote: int, new: NewLine, line: Entry, doc: Document, jobs: Sequence[PastJob]
    ) -> Entry:
        """The new line with what to check about its fit: what code knows, and what the AI says."""
        said = " ".join(new.concern.split())
        found = self.searches.words  # the web gave these, without prices and hours
        given = " ".join([*self._said, *self.names, doc.vehicle, line.code, found])
        known = prose.known([given], codes=[line.code])
        if numbers([said]) - numbers([given]) or prose.checked(said, known, price="")[0] != said:
            said = _CHECK_THE_FIT  # a number that nobody gave doesn't show
        concern = f"{BY_THE_AI}{said}" if said else ""
        # A pick from the parts list was found for this vehicle, but not one that is in doubt.
        if line.kind in ("part", "material") and not (new.part_id and line.catalogue_id):
            concern = noted(concern, self._from_a_job(quote, line, new.description, doc, jobs))
        gone = [(off.line, off.vehicle) for off in doc.doubted]
        # The AI may add the part again before it takes the first one off.
        gone += [(old, doc.vehicle) for old in doc.lines if old.needs_review(doc.vehicle)]
        if self._answers.wrote(own_numbers(line.code), quote, self._words_of(doc, line)):
            gone = []  # the owner chose this one
        return taken_over(line.model_copy(update={"concern": concern}), gone, doc.vehicle)

    @staticmethod
    def _words_of(doc: Document, line: Entry) -> frozenset[str]:
        """The words that may stand beside a part number that the owner chooses."""
        names = [entry.description for entry in (*doc.lines, line)]
        return called(doc.vehicle, doc.customer, doc.brief, *names)

    def _records(self, line: Entry, item: str, doc: Document, jobs: Sequence[PastJob]) -> Records:
        """What the past jobs say about this part on the vehicle of this document."""
        charge = last_charge(item, doc.brief, doc.car or Car(), jobs)
        return Records(jobs, numbers_on(line, item), f"{line.description} {item}", charge)

    def _from_a_job(
        self, quote: int, line: Entry, item: str, doc: Document, jobs: Sequence[PastJob]
    ) -> str:
        """What to check about a part that nobody picked from the parts list."""
        records = self._records(line, item, doc, jobs)
        if line.kind == "material" and not records.is_part():
            return ""  # a fluid
        words = self._words_of(doc, line) | called(item)
        if records.numbers and self._answers.wrote(records.numbers, quote, words):
            return ""  # the owner's own number
        return clean(records.other_vehicle(doc.car or Car()))

    def _checked_again(
        self, quote: int, old: Document, doc: Document, jobs: Sequence[PastJob]
    ) -> Document:
        """The quote with what to check about its parts now, after a change of the vehicle or work.

        The owner's decisions name the vehicle. Another way to write it asks nothing again, and
        neither does a gap that is filled in, if the past jobs say the same about both.
        """
        lines = []
        theirs, ours = old.car or Car(), doc.car or Car()
        for before, line in zip(old.lines, doc.lines, strict=True):
            stays = same_fields(old.car, doc.car) or adds_a_trim(theirs, ours)
            if line.kind in ("part", "material") and (old.vehicle != doc.vehicle or line != before):
                records = self._records(before, before.description, old, jobs)
                stays = stays or (only_adds(theirs, ours) and records.says_the_same(theirs, ours))
                if line.kind == "part" or records.is_part():
                    found = self._from_a_job(quote, line, line.description, doc, jobs)
                    note = clean(after_a_change(before, line, old, doc, records, found))
                    line = line.model_copy(update={"concern": noted(line.concern, note)})
            decision = line.decision
            if decision and decision.vehicle == old.vehicle and stays:
                decision = decision.model_copy(update={"vehicle": doc.vehicle})
            lines.append(line.model_copy(update={"decision": decision}))
        # With a gap filled in it is the same vehicle, so what was taken off is still in doubt.
        is_same = same_fields(old.car, doc.car) or only_adds(theirs, ours)
        gone = tuple(
            off.model_copy(update={"vehicle": doc.vehicle})
            if is_same and off.vehicle == old.vehicle
            else off
            for off in doc.doubted
        )
        return doc.model_copy(update={"lines": tuple(lines), "doubted": gone})

    async def _with_engine(self, db: AsyncSession, car: Car, body: SetJob) -> Car:
        """The vehicle with the engine that it has on the quote, if the AI only left that out.

        If the latest message says anything about an engine, the AI may mean what it says.
        """
        before = None if body.new_quote else await self._current(db, lock=True)
        old = saved(Document, before.document).car if before else None
        said = self._answer.casefold()
        if car.engine or old is None or not old.engine or _ENGINE.search(said):
            return car
        if any(word in said for word in old.engine.casefold().split()):
            return car
        return car.model_copy(update={"engine": old.engine}) if only_adds(car, old) else car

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
        name = clean(item[0]) or clean_number(item[1])
        if not same_item(new.description, *item):
            raise ToolError(
                f"That part_id is “{name}”, not “{new.description}”. "
                "Search for the right part, or add the line without a part_id."
            )
        own = set().union(*map(part_numbers, item[1:]))
        # The AI often copies the list's own name, whatever that says.
        copied = new.description.casefold().split() == (item[0] or item[1]).casefold().split()
        if not copied and not same_pick(new.description, " ".join(item), own, doc.car or Car()):
            self._doubts.append(
                f"“{clean(new.description)}” has no price yet. The part_id you gave is "
                f"“{name}”. Ask the user whether it is that part. If they say yes, "
                f"remove this line and add it again as “{name}” with that part_id."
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
        code = code if clean_number(code) == code else ""  # a phone number in that column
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

    async def _picked_again(
        self, db: AsyncSession, old: Document, doc: Document, jobs: Sequence[PastJob]
    ) -> Document:
        """The suggestions for another vehicle or work. The owner's own values stay."""
        lines = [await self._priced_again(db, line, old, doc, jobs) for line in doc.lines]
        doc = doc.model_copy(update={"lines": tuple(lines)})
        return await self._with_hours(doc, jobs, doc.lines)

    async def _jobs_for(self, db: AsyncSession, old: Document, doc: Document) -> Sequence[PastJob]:
        """The past jobs on either vehicle, and those that had a part of the quote."""
        cars, own = [old.car or Car(), doc.car or Car()], await self._own(db)
        texts = [t for line in doc.lines for t in (line.catalogue_id, line.code, line.description)]
        jobs = await history.past_jobs(db, cars, texts, exclude_chain=own)
        self._past = (own, cars[1]), jobs
        return jobs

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
        if body.action == "remove":
            left = self._still_held(self._replace(doc, line, None), line)
            left = core_follows(left, line, None)
            if line.needs_review(doc.vehicle):
                off = Doubted(line=line, vehicle=doc.vehicle)
                left = left.model_copy(update={"doubted": (*left.doubted, off)})
            # "Take the belt off" is a no, so the app doesn't name it again. The AI alone says none.
            if line.kind != "labour" and is_turned_down(line.description, self._answer):
                no = Declined(code=line.code, description=line.description)
                left = left.model_copy(update={"declined": (*left.declined, no)})
            return await self._save(db, record, left)
        if body.action == "customer_supplies":
            if line.kind not in ("part", "material", "customer_supplied"):
                raise ToolError("Only a part or material can be customer supplied.")
            kept = {"line_id", "description", "code", "unit", "taxable", "quantity", "suggested"}
            kept |= {"web_number", "listed", "section"}
            values = line.model_dump(include=kept) | {"kind": "customer_supplied"}
            if line.effective_quantity is None:
                values["quantity"] = Decimal(1)
            supplied = self._replace(doc, line, Entry.model_validate(values))
            supplied = core_follows(supplied, line, None)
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
        doc = self._replace(doc, line, changed.without_kept())
        doc = core_follows(doc, line, changed.effective_quantity)
        return await self._save(db, record, doc)

    def _moved(self, doc: Document, line: Entry, body: ChangeLine) -> Document:
        """The quote with this line out of the total, or in it again. Either needs a new yes."""
        latest = self._said[-1] if self._said else ""
        others = [other for other in doc.lines if other is not line]
        words = condition(latest, line, others)
        if not words and _YES.match(latest) and condition(own_prose(self._reply)):
            words = latest  # "Is the flywheel only if it's worn?" "Yes"
        if body.action == "include":
            if words:
                raise ToolError("The user still says “if”. Ask whether it goes in the total.")
            return self._replace(doc, line, line.model_copy(update={"if_needed": None}))
        if line.kind == "customer_supplied":
            raise ToolError("A part that the customer supplies costs nothing and is on the quote.")
        if not words:
            raise ToolError("The user did not say that it is only if needed. Ask them.")
        return self._replace(
            doc, line, line.model_copy(update={"if_needed": IfNeeded(words=clean(words))})
        )

    async def _set_section(self, db: AsyncSession, body: SetSection) -> dict[str, Any]:
        record, doc = await self._open(db)
        chosen = {self._find(doc, line_id).line_id for line_id in body.lines}
        name = {"section": _name(body.section)}
        lines = [ln.model_copy(update=name) if ln.line_id in chosen else ln for ln in doc.lines]
        return await self._save(db, record, doc.model_copy(update={"lines": tuple(lines)}))

    async def _set_budget(self, db: AsyncSession, body: SetBudget) -> dict[str, Any]:
        """What the customer wants to spend. It changes no price, so a yes stays."""
        record, doc = await self._open(db)
        try:
            read_budget = budget(body.words, self._said[-1] if self._said else "")
        except RefusedError as exc:
            raise ToolError(str(exc)) from None
        self._answers.taken(read_budget.place, doc.lines)
        return await self._save(db, record, doc.model_copy(update={"budget": read_budget.value}))

    async def _copy_quote(self, db: AsyncSession, body: CopyQuote) -> dict[str, Any]:
        """A second version in the same chat. What comes next changes it, and not the first."""
        before, doc = await self._open(db)
        if not doc.lines:
            raise ToolError("This quote has no lines to copy yet.")
        doc = doc.model_copy(update={"version": _name(body.version), "needs_acceptance": True})
        parent = {"id": before.id, "revision": before.revision, "last_turn": 0}
        record = Estimate(
            generation=0,
            revision=0,
            chat_ref=self._chat,
            document=doc.model_dump(mode="json"),
            build=before.build,
            ancestors=[*(before.ancestors or []), parent],
        )
        await build.identities(db, record, doc)
        db.add(record)
        await db.flush()
        self._say(
            f"This is a new version, “{cell(doc.version)}”, copied from quote {before.id}. "
            f"Changes now go to this one. Quote {before.id} stays as it was, in the workspace."
        )
        return await self._save(db, record, doc)

    async def _set_price(self, db: AsyncSession, body: SetPrice) -> dict[str, Any]:
        record, doc = await self._open(db)
        line = self._find(doc, body.line)
        # What the shop pays for shipping and cores is passed on as it is.
        passed_on = passes_on(line)
        kind: What = "selling_price" if body.meaning == "selling_price" else "supplier_cost"
        selling = kind == "selling_price" or passed_on
        others = [other for other in doc.lines if other is not line]
        if old := self._answers.taken_back(line, body.words, kind, others):
            return await self._save(db, record, self._replace(doc, line, old))
        if not own_price(line):
            problem = "Labor uses the shop rate, and customer-supplied parts have no price."
            raise RefusedNumberError(problem, line, kind, body.words)
        markup = body.meaning == "cost_plus_markup" and not passed_on
        number = (self._answers.old_cost(line, body.words) if markup else None) or (
            self._answers.heard(record.id, body.words, kind, line, others)
        )
        if markup:
            self._answers.check_cost(line, number, others)
        before, line = line, self._answers.tried_again(line, number)
        amount, words = self._shown(number.value, self._as_written(number.clause))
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
        hours, source = self._shown(number.value, self._as_written(number.clause))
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
        doc = doc.with_rate(body.which, rate.value)
        if body.which == "labor":
            lines = tuple(
                self._answers.with_rate(line, rate.value, doc.lines) for line in doc.lines
            )
            doc = doc.model_copy(update={"lines": lines})
        state = await self._save(db, record, doc)
        self._rates[body.which] = rate.clause
        return state

    def _released(self, doc: Document, line: Entry) -> tuple[Entry, Document]:
        free = release(line)
        return free, self._replace(doc, line, free)

    async def _with_own_markup(self, db: AsyncSession, doc: Document, body: SetRate) -> Document:
        """The quote with a markup for one line, or with the usual one on it again."""
        line = self._find(doc, body.line)
        if body.which != "markup" or not own_price(line) or passes_on(line):
            raise ToolError("Only a markup can be for one line, and not for labor or shipping.")
        others = [other for other in doc.lines if other is not line]
        try:
            size = own_markup(body.words, self._said[-1] if self._said else "", line, others)
        except RefusedError as exc:
            raise ToolError(str(exc)) from None
        if line.held and "mark" in line.held.words.casefold():
            line, doc = self._released(doc, line)  # it waited for this markup
        if line.unit_price is not None:
            raise ToolError(
                "This line has a selling price, and a markup goes on what the shop pays. Ask what "
                "the line costs them."
            )
        self._answers.taken(size.place, doc.lines)
        own = None
        if size.value is not None:
            own = OwnMarkup(percent=size.value, words=clean(size.clause)[:160].strip())
        update: dict[str, Any] = {"markup_said": own, "markup_percent": None, "usual_markup": False}
        usual = _markup(doc, await preferences(db))
        return self._replace(doc, line, with_markup(line.model_copy(update=update), usual))

    # --- Job lists (ADR-0048) --------------------------------------------------------

    def _say(self, text: str) -> None:
        if text and text not in self.notes:
            self.notes.append(text)

    def _told(self, text: str) -> dict[str, Any]:
        """The app says it to the owner itself, so that the line numbers and names are right."""
        self._say(text)
        return {"the_app_shows_below_your_reply": text}

    async def _start_from_list(self, db: AsyncSession, record: Estimate, doc: Document) -> Document:
        """A new quote with the list for its work and vehicle, or word of the lists there are."""
        fit = fitting(await standing_lists(db), doc.brief, doc.car or Car())
        self._say(offer_text(fit))
        if fit.itself is None:
            return doc
        said = list(self.notes)
        try:
            filled = await self._put_on(db, record, doc, fit.itself)
            price(filled.tidied())  # an amount can be too large
        except ValueError:  # whatever is wrong with the list, the quote starts
            log.error("job_list_unusable", job_list=fit.itself.number)
            self.notes, self._fresh = said, set()
            self._say(broken_text(fit.itself))
            return doc
        return filled

    def _list_on_other_car(self, old: Document, doc: Document) -> Document:
        for car in cars_left(old, doc):
            self._say(made_for_text(car))
        return on_other_car(doc)

    async def _put_on(
        self, db: AsyncSession, record: Estimate, doc: Document, known: JobList
    ) -> Document:
        """The quote with the lines of this list that it doesn't have yet. All of them or none."""
        car = doc.car or Car()
        taken = [int(m[1]) for line in doc.lines if (m := re.fullmatch(r"L(\d+)", line.line_id))]
        first = max(taken, default=0) + 1
        doc, gone = self._without_blanks(doc, for_vehicle(known, car))
        added = adds_to(doc.lines, for_vehicle(known, car))
        if len(doc.lines) + len(added.new) > MOST_LINES:
            self._say(full_text(known))
            return doc
        texts = [text for line in added.new for text in (line.code, line.description)]
        own = approvals.chain(record)
        jobs = await history.past_jobs(db, [car], texts, exclude_chain=own)
        lines = [
            await self._from_list(db, record.id, f"L{first + offset}", line, known, doc, jobs)
            for offset, line in enumerate(added.new)
        ]
        lines, left = self._waiting_again(doc, lines, [line.description for line in added.new])
        doc = doc.model_copy(update={"lines": (*doc.lines, *lines), "taken_off": left})
        self._fresh |= {line.line_id for line in lines}
        # "Use my cam list" as the first message: it came by itself, and then nothing is new.
        if added.new or known.number not in self._put:
            self._say(used_text(known, car, added, gone))
        self._put.add(known.number)
        return await self._with_hours(doc, jobs, lines)

    def _without_blanks(
        self, doc: Document, lines: Sequence[ListLine]
    ) -> tuple[Document, tuple[str, ...]]:
        """The quote without the lines that the list has under another name, and their names.

        Only lines on which the owner has said nothing yet: no price, hours or answer.
        """
        gone = [old for old in doc.lines if is_blank(old) and has_another_name_for(old, lines)]
        left = tuple(line for line in doc.lines if line not in gone)
        return doc.model_copy(update={"lines": left}), tuple(line.description for line in gone)

    async def _from_list(
        self,
        db: AsyncSession,
        quote: int,
        line_id: str,
        line: ListLine,
        known: JobList,
        doc: Document,
        jobs: Sequence[PastJob],
    ) -> Entry:
        """One line, priced as every other. The owner hasn't accepted its quantity here yet."""
        values: dict[str, Any] = line.model_dump(exclude={"quantity", "if_needed"})
        values["taxable"] = True
        if line.if_needed:
            values["if_needed"] = IfNeeded(words=f"if needed, from {known.name}"[:160])
        if line.kind in ("part", "material"):
            priced = await self._by_name(db, line.description, doc, jobs, line.code)
            if line.code:  # its own number found it, so the owner's name for it is right
                priced |= {"description": line.description}
            values |= priced
        elif line.kind == "labour":
            values["taxable"] = doc.taxes_labor((await preferences(db)).tax_labor)
        numbered = line.code or without_numbers(line.description, ()) != line.description
        fits = same_known_engine(known.car, doc.car or Car())
        listed = Listed(
            number=known.number,
            name=known.name[:160],
            car=known.car,
            code=values["code"] if numbered else "",
            quantity=line.quantity,
            description=values["description"] if fits else "",
            cleared=not fits,
        )
        likely = values.get("suggested") or Suggested()
        likely = likely.model_copy(update={"quantity": line.quantity})
        entry = Entry.model_validate(
            values | {"line_id": line_id, "suggested": likely, "listed": listed}
        ).tidied()
        if line.kind not in ("part", "material") or values.get("catalogue_id"):
            return entry  # one from the parts list was found for this vehicle
        unsure = await run_in_threadpool(
            self._from_a_job, quote, entry, line.description, doc, jobs
        )
        return entry.model_copy(update={"concern": noted(entry.concern, unsure)})

    async def _save_job_list(self, db: AsyncSession, body: OwnerWords) -> dict[str, Any]:
        command = read("save", self._answer, body.owner_words)
        if command is None:
            raise ToolError(NOT_SAID % "save this as")
        _, doc = await self._open(db)
        counts = {
            line.line_id: line.listed.quantity
            for line in doc.lines
            if line.listed and line.listed.quantity is not None
        }
        try:
            new = draft(command, doc, counts)
        except RefusedListError as exc:
            return {"saved": False} | self._told(str(exc))
        added = await list_store.save(db, new)
        return {"saved": added} | self._told(saved_text(new) if added else unchanged_text(new))

    async def _use_job_list(self, db: AsyncSession, body: OwnerWords) -> dict[str, Any]:
        command = read("use", self._answer, body.owner_words)
        if command is None:
            raise ToolError(NOT_SAID % "use")
        record, doc = await self._open(db)
        lists = await standing_lists(db)
        found = for_own_car(listed_as(command, lists), doc.car or Car())
        if len(found) != 1:
            return self._told(which_text(found) if found else unknown_text(lists))
        if not is_clear("use", command, found[0]):
            return self._told(unclear_text(found[0], "use"))
        after = await self._put_on(db, record, doc, found[0])
        if after == doc:
            self._show = True
            return await self._state(db, record, doc)
        return await self._save(db, record, after)

    async def _forget_job_list(self, db: AsyncSession, body: OwnerWords) -> dict[str, Any]:
        command = read("forget", self._answer, body.owner_words)
        if command is None:
            raise ToolError(NOT_SAID % "forget")
        lists = await standing_lists(db)
        found = listed_as(command, lists, exactly=True)
        if len(found) != 1:
            return self._told(which_text(found, "forget") if found else unknown_text(lists))
        if not is_clear("forget", command, found[0]):
            hint = "If they mean lines on this quote, use change_line."
            return {"note": hint} | self._told(unclear_text(found[0], "forget"))
        if not await list_store.set_aside(db, found[0]):
            raise ToolError("Another chat just changed that list. Ask the user to say it again.")
        return self._told(forgotten_text(found[0]))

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
        in_doubt = [line for line in doc.lines if line.needs_review(doc.vehicle)]
        if any(line.line_id in body.lines for line in in_doubt):
            return await self._accept_fit(db, record, doc, body)
        names, known = self._about(doc, body.lines)
        if problem := doubt(
            body.words,
            self._answer,
            # "Looks good for [name]", unless that is somebody else.
            customer=NAME if not doc.customer or self._private.latest in ("", doc.customer) else "",
            names=names,
            numbers=known,
            whole=not body.lines,
            parts_only=not _has_work(doc),
        ):
            if in_doubt and not body.lines:
                return await self._accept_fit(db, record, doc, body)
            raise ToolError(
                f"{problem} Nothing is accepted. Make the change they ask for, if there is one. "
                "Then ask them to check the quote and to say “looks good”."
            )
        stored = saved(Document, record.document)
        was_shown = self._was_shown(record, doc) or self._were_shown(record, doc, body.lines)
        if doc != stored or not (was_shown or (doc.accepted() and not in_doubt)):
            raise ToolError(
                "The user has not seen the quote as it is now. Call show_quote, and ask them "
                "to check it and accept it."
            )
        waiting = body.lines or [line.line_id for line in doc.lines if line.suggested]
        about = self._about(doc, waiting)[0] if waiting else set()
        is_named = bool(body.lines) and bool(
            names & set(re.findall(r"[\w']+", body.words.casefold()))
        )
        prose = own_prose(self._reply)
        if in_doubt and not body.lines and not self._says_no_more(prose, doc, in_doubt):
            return await self._accept_fit(db, record, doc, body)
        # "Is the quote for the 2015 Mustang ready for Demo Shop?"
        about |= {*f"{doc.vehicle} {doc.customer}".casefold().split()}
        if not is_named and (
            is_for_something_else(self._answer, prose, names=about)
            or (in_doubt and body.lines and not self._says_no_more(prose, doc, in_doubt, names))
        ):
            raise ToolError(
                "That yes may answer your last question, which was about something else than the "
                "quote. Nothing is accepted. Do what they agreed to, if your tools can. Then ask "
                "only whether they accept the quote."
            )
        if not body.lines and self._lacks_labor(doc):
            raise ToolError(
                "This quote has no labor. Nothing is accepted. Ask how many hours to add, or "
                "whether it is parts only. They settle it with the words “parts only”."
            )
        try:
            after = doc.accept(body.lines, words=self._answer)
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
        if was_shown:
            self._agreed = (record.id, record.generation)
        self._answers.accepted |= known
        return state

    def _lacks_labor(self, doc: Document) -> bool:
        """Whether labor may have been forgotten: parts, no work, and no word of the owner's."""
        has_parts = any(line.kind in ("part", "material") for line in doc.counted())
        return has_parts and not _has_work(doc) and not any(map(is_parts_only, self._said))

    def _says_no_more(
        self,
        prose: str,
        doc: Document,
        in_doubt: Sequence[Entry],
        about: Set[str] = frozenset(),
    ) -> bool:
        """Whether a yes to the quote can be about the open doubts too, after this reply.

        With the words for other lines in `about`, whether a yes to those can't be about a doubt.
        """
        asks = any(not is_ours(said) for line in in_doubt for said in line.concern.splitlines())
        if asks and is_for_something_else(self._answer, "", names=set(), concerns=True):
            return False  # "Yes" may answer what the AI wants checked
        lines = called_lines(doc)
        names = frozenset[str]().union(*lines.values())
        vehicle = called(f"{doc.vehicle} {doc.customer}")
        about = about - frozenset[str]().union(*(lines[line.line_id] for line in in_doubt))
        return says_no_more(prose, names=names, vehicle=vehicle, about=about)

    async def _accept_fit(
        self, db: AsyncSession, record: Estimate, doc: Document, body: Accept
    ) -> dict[str, Any]:
        """The owner says that a part fits. It says nothing about the price or another line.

        It counts for the doubts that their words name. Without a name it counts only if one doubt
        was open, and the last reply showed it and asked about nothing else. All of this is about
        the quote that they had on screen: an earlier call for the same message, or a line that
        this one took off, changes nothing. "All parts fit" counts for those of past jobs without a
        vehicle, whatever lines the AI names. It counts for the others only if the last reply can
        have been about nothing else.
        """
        seen = self._seen[1] if self._seen and self._seen[0] == record.id else None
        lines = called_lines(seen) if seen else {}
        waiting = [line for line in seen.lines if line.needs_review(seen.vehicle)] if seen else []
        in_doubt = {line.line_id for line in waiting}
        said = fit_answer(self._answer, lines, in_doubt)
        if said is None:
            raise ToolError(
                "That is not a plain yes to the fit: it asks, changes or leaves out something. "
                "Nothing is accepted. Do what they ask for, and ask again which part fits."
            )
        fits = {*said.fits}
        if seen:
            fits = self._fits(said, seen, lines, waiting, {*body.lines})
        fits = {
            line.line_id
            for line in doc.lines
            if line.line_id in fits
            and line.needs_review(doc.vehicle)
            and self._doubt_was_shown(record, doc, line)
        }
        if not fits:
            raise ToolError(
                "Those words don't say which part fits, or the user has not seen that doubt yet. "
                "Nothing is accepted. Ask about each part in check_fit by its name."
            )
        # "The bearing fits and the hours are fine". What is fine on a line in doubt is its fit.
        shown = [
            key
            for key in body.lines
            if key in said.good - in_doubt and self._were_shown(record, doc, [key])
        ]
        after = doc.with_fit(fits, self._answer)
        for key in shown:
            try:
                after = after.accept([key])
            except ValueError:
                continue  # it isn't finished
        was_shown = self._was_shown(record, doc)
        state = await self._save(db, record, after, agreed=True)
        if was_shown:
            self._agreed = (record.id, record.generation)
        self._answers.accepted |= self._about(doc, shown)[1] if shown else set()
        return state

    def _fits(
        self,
        said: FitAnswer,
        seen: Document,
        lines: Mapping[str, Set[str]],
        waiting: Sequence[Entry],
        chosen: Set[str],
    ) -> set[str]:
        """The `waiting` lines of the quote on screen that this answer settles.

        `chosen` are those that the AI takes it for. That can only leave some out. None means
        the whole quote.
        """
        reply = own_prose(self._reply)
        in_doubt, vehicle = {line.line_id for line in waiting}, called(seen.vehicle)
        names = vehicle.union(*(lines[key] for key in in_doubt))
        asked = part_asked(reply, lines, in_doubt, vehicle)
        # A plain yes may answer what the AI wants checked, unless the question names the part.
        sure = {line.line_id for line in waiting if all(map(is_ours, line.concern.splitlines()))}
        if len(asked) == 1 and asks_by_name(reply, lines[next(iter(asked))], vehicle):
            sure |= asked
        fits = {*said.fits} | (said.fine & asked & sure)
        if said.is_bare:
            fits |= asked & sure
        elif said.is_it:
            # Without a line, the AI took it for a yes to something else.
            is_clear = bool(chosen) and is_about_it(reply, names=names)
            # "It fits" says itself what it is about, if only one part is in doubt and the reply
            # asked about the fit of no other one.
            is_one = len(in_doubt) == 1 and not asks_another(reply, names=names - vehicle)
            only = asked or (in_doubt if is_clear or is_one else set())
            fits |= only if len(only) == 1 else set()
        fits &= chosen or in_doubt
        if said.is_all and not (said.is_both and len(in_doubt) != 2):
            # After a reply about another part, a real reason to doubt needs the part's name.
            is_clear = is_about_it(reply, names=names) or not asks_another(
                reply, names=names - vehicle
            )
            fits |= {
                line.line_id
                for line in waiting
                if is_clear or (has_no_vehicle(line) and not said.is_they)
            }
        return fits

    def _doubt_was_shown(self, record: Estimate, doc: Document, line: Entry) -> bool:
        """Whether the last reply named this doubt, whatever else changed on the line since."""
        if self._seen is None or self._seen[0] != record.id:
            return False
        seen = self._seen[1]
        return _is_same_vehicle(seen, doc) and any(
            old.line_id == line.line_id and old.about_fit() == line.about_fit()
            for old in seen.lines
            if old.needs_review(seen.vehicle)
        )

    def _were_shown(self, record: Estimate, doc: Document, line_ids: Collection[str]) -> bool:
        """Whether these lines are as the last reply showed them, whatever else this one changed.

        "Yes on the hours, and the kit is 450" is one message.
        """
        if not line_ids or self._seen is None or self._seen[0] != record.id:
            return False
        seen = self._seen[1]
        before = {line.line_id: line for line in seen.lines}
        return _is_same_vehicle(seen, doc) and all(
            before.get(line.line_id) == line for line in doc.lines if line.line_id in line_ids
        )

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
        return self._agreed == now or shows(self._reply, record.id, doc, self._private.clean)

    @staticmethod
    def _shown(value: Decimal, quoted: str) -> tuple[Decimal, str]:
        """The number for the line, and the owner's words to show beside it."""
        return value, f"{YOU_WROTE}\u201c{quoted}\u201d"

    def _as_written(self, quoted: str) -> str:
        """The owner's words with their own capitals."""
        for said in reversed(self._said):
            at = said.casefold().find(quoted)
            if at >= 0 and len(said.casefold()) == len(said):
                return said[at : at + len(quoted)]
        return quoted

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
