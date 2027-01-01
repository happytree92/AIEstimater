"""Delete what is saved about a customer, for good, after an administrator has seen it (ADR-0051).

Backups and the QuickBooks file aren't touched. A later import can bring an invoice back.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

from fastapi import HTTPException
from pydantic import Field
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy import Text, cast, delete, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from estimator.db.models import (
    AssistantEvent,
    Customer,
    Estimate,
    Export,
    ImportedInvoice,
    LlmCall,
    Reconciliation,
)
from estimator.engine.preview import Record
from estimator.observability.logging import get_logger
from estimator.tools.private import Private

log = get_logger(__name__)

# Plain reading still works meanwhile.
_LOCK = text(
    "LOCK TABLE estimates, estimate_exports, reconciliations, past_invoices "
    "IN SHARE ROW EXCLUSIVE MODE"
)
_CHANGED = "Something changed since you looked. Look again, then confirm."


class Query(Record):
    query: str = Field(min_length=2, max_length=160)


class Named(Record):
    name: str = Field(min_length=2, max_length=160)


class Confirmed(Named):
    check: str = Field(pattern=r"^[0-9a-f]{64}$")


class Invoice(Record):
    ref: str = Field(min_length=1, max_length=64)


class PairVersion(Record):
    version: int = Field(ge=0)


@dataclass
class Saved:
    """Everything that holds the customer, by its keys."""

    quotes: list[int] = field(default_factory=list)
    mentions: list[int] = field(default_factory=list)  # quotes of others with the name in them
    others: list[str] = field(default_factory=list)  # customers with a longer name, who stay
    chats: list[str] = field(default_factory=list)
    exports: list[tuple[int, int]] = field(default_factory=list)
    pairs: list[int] = field(default_factory=list)
    invoices: list[str] = field(default_factory=list)
    calls: list[int] = field(default_factory=list)
    events: list[int] = field(default_factory=list)
    unread: list[int] = field(default_factory=list)  # pairs with a PDF that can't be searched
    # A name of one word is looked for only where a customer's name stands.
    whole_name: bool = True

    def check(self) -> str:
        """Changes when there is more or less to delete than the administrator saw."""
        seen = [self.quotes, self.mentions, self.exports, self.pairs, self.invoices]
        return hashlib.sha256(json.dumps(seen).encode()).hexdigest()

    def told(self, name: str) -> dict[str, Any]:
        return {
            "name": name,
            "quotes": self.quotes,
            "mentions": self.mentions,
            "others": self.others,
            "pdfs": len(self.exports),
            "pairs": self.pairs,
            "invoices": self.invoices,
            "messages": len(self.calls) + len(self.events),
            "unread": self.unread,
            "whole_name": self.whole_name,
            "check": self.check(),
        }


def _same(name: str) -> str:
    return " ".join(name.split()).casefold()


def _text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _pdf_holds(data: bytes, holds: Callable[[str], bool]) -> bool:
    pages = PdfReader(BytesIO(data)).pages
    return any(holds(" ".join(page.extract_text().split())) for page in pages)


async def customers(db: AsyncSession, body: Query) -> list[dict[str, Any]]:
    """The customers on saved quotes whose name holds these words."""
    name = Estimate.document["customer"].astext
    words = [name.icontains(word, autoescape=True) for word in body.query.split()[:8]]
    stmt = select(name, func.count()).where(name != "", *words).group_by(name).order_by(name)
    return [{"name": row[0], "quotes": row[1]} for row in await db.execute(stmt.limit(20))]


async def _find(db: AsyncSession, name: str) -> Saved:
    private, wanted = Private((), [name]), _same(name)
    saved = Saved(whole_name=private.knows_whole)
    # "John Smith Towing" is another customer than "John Smith", and keeps everything.
    known = [
        *await db.scalars(select(Estimate.document["customer"].astext).distinct()),
        *await db.scalars(select(Customer.label)),
    ]
    longer = {one for one in known if one and _same(one) != wanted and private.holds(one)}
    saved.others = sorted(longer)
    rest = Private((), longer)

    def holds(text: str) -> bool:
        return private.holds(rest.without_whole(text))

    chats = set[str | None]()
    for quote in await db.scalars(select(Estimate).order_by(Estimate.id)):
        customer = _same(quote.document.get("customer", ""))
        about = {key: value for key, value in quote.document.items() if key != "customer"}
        if customer == wanted or (not customer and holds(_text([about, quote.build]))):
            saved.quotes.append(quote.id)
            chats.add(quote.chat_ref)
        elif holds(_text([about, quote.build])):
            saved.mentions.append(quote.id)
    theirs = set(saved.quotes)
    event = AssistantEvent
    for row in await db.scalars(select(event).where(event.kind == "customer")):
        if _same(row.data["customer"]) == wanted:
            saved.events.append(row.id)
            number = row.estimate_id
            chats.add(await db.scalar(select(Estimate.chat_ref).where(Estimate.id == number)))
    turns = select(event.id).where(event.kind == "turn", event.estimate_id.in_(saved.quotes))
    saved.events += await db.scalars(turns)
    saved.chats = sorted(chat for chat in chats if chat)
    exports = select(Export.estimate_id, Export.revision, Export.snapshot).order_by(
        Export.estimate_id, Export.revision
    )
    for number, revision, snapshot in await db.execute(exports):
        document = snapshot["document"]
        customer = _same(document.get("customer", ""))
        if customer == wanted or (not customer and (number in theirs or holds(_text(snapshot)))):
            saved.exports.append((number, revision))
    gone = set(saved.exports)
    for key in [*await db.scalars(select(Reconciliation.id).order_by(Reconciliation.id))]:
        pair = await db.get_one(Reconciliation, key)
        found = (pair.estimate_id, pair.revision) in gone or holds(_text(pair.review))
        if not found and private.knows_whole:
            try:
                for data in filter(None, (pair.invoice, pair.original)):
                    found = found or await run_in_threadpool(_pdf_holds, data, holds)
            except PyPdfError, ValueError, KeyError, TypeError, AttributeError:
                saved.unread.append(key)
        if found:
            saved.pairs.append(key)
        db.expunge(pair)  # its PDFs are large
    invoice = ImportedInvoice
    for row_ in await db.scalars(select(invoice).order_by(invoice.id)):
        if holds(_text([row_.lines, row_.notes, row_.vehicle_text])):
            saved.invoices.append(row_.ref)
    call = LlmCall
    sent = or_(call.conversation_ref.in_(saved.chats), call.estimate_id.in_(saved.quotes))
    if private.knows_whole:
        request = func.lower(cast(call.request, Text))
        sent = or_(sent, request.contains(wanted, autoescape=True))
    saved.calls = [*await db.scalars(select(call.id).where(sent))]
    return saved


async def look(db: AsyncSession, body: Named) -> dict[str, Any]:
    return (await _find(db, body.name)).told(body.name)


def _without(value: Any, private: Private) -> Any:
    if isinstance(value, str):
        return private.names_out(value)
    if isinstance(value, list):
        return [_without(item, private) for item in value]
    if isinstance(value, dict):
        return {key: _without(item, private) for key, item in value.items()}
    return value


async def _drop_pairs(db: AsyncSession, keys: list[int]) -> None:
    kinds = ("pair_revision", "pair_decision", "pair_vehicle")
    about = AssistantEvent.data["pair"].as_integer().in_(keys)
    await db.execute(
        delete(AssistantEvent)
        .where(AssistantEvent.kind.in_(kinds), about)
        .execution_options(synchronize_session=False)
    )
    await db.execute(delete(Reconciliation).where(Reconciliation.id.in_(keys)))


async def remove(db: AsyncSession, body: Confirmed) -> dict[str, Any]:
    """Delete it all. The quotes stay without the customer, because prices are no one's details."""
    # Nobody adds a quote, a PDF or a pair in between.
    await db.execute(_LOCK)
    saved = await _find(db, body.name)
    if saved.check() != body.check:
        raise HTTPException(409, _CHANGED)
    private, wanted = Private((), [body.name]), _same(body.name)
    await _drop_pairs(db, saved.pairs)
    for number, revision in saved.exports:
        here = Export.estimate_id == number, Export.revision == revision
        await db.execute(delete(Export).where(*here))
    await db.execute(delete(AssistantEvent).where(AssistantEvent.id.in_(saved.events)))
    await db.execute(delete(LlmCall).where(LlmCall.id.in_(saved.calls)))
    await db.execute(delete(ImportedInvoice).where(ImportedInvoice.ref.in_(saved.invoices)))
    both = [*saved.quotes, *saved.mentions]
    for quote in await db.scalars(select(Estimate).where(Estimate.id.in_(both))):
        document = _without(quote.document, private)
        if quote.id in saved.mentions:
            document |= {key: quote.document[key] for key in ("customer", "address")}
        elif _same(quote.document.get("customer", "")) == wanted:
            document |= {"customer": "", "address": "", "notes": ""}
        quote.document = document
        quote.build = _without(quote.build, private)
        quote.generation += 1  # an open page must not save the old one over it
    await db.flush()
    labels = await db.execute(select(Customer.id, Customer.label))
    rows = [key for key, label in labels if _same(label) == wanted]
    await db.execute(
        update(Estimate).where(Estimate.customer_id.in_(rows)).values(customer_id=None)
    )
    await db.execute(delete(Customer).where(Customer.id.in_(rows)))
    told = saved.told(body.name)
    log.info(
        "customer_deleted",
        quotes=len(saved.quotes),
        pdfs=len(saved.exports),
        pairs=len(saved.pairs),
        invoices=len(saved.invoices),
        messages=told["messages"],
    )
    return told


async def remove_invoice(db: AsyncSession, body: Invoice) -> dict[str, str]:
    """One saved invoice from a QuickBooks file."""
    stmt = delete(ImportedInvoice).where(func.lower(ImportedInvoice.ref) == body.ref.lower())
    ref = await db.scalar(stmt.returning(ImportedInvoice.ref))
    if ref is None:
        raise HTTPException(404, "There is no saved invoice with this number.")
    log.info("invoice_deleted")
    return {"ref": ref}


async def remove_pair(db: AsyncSession, key: int, body: PairVersion) -> dict[str, int]:
    """One estimate and its invoice, with their PDFs. A PDF that the app made itself stays."""
    row = await db.get(Reconciliation, key, with_for_update=True)
    if row is None:
        raise HTTPException(404, "Pair not found.")
    if row.decision != body.version:
        raise HTTPException(409, _CHANGED)
    await _drop_pairs(db, [key])
    log.info("pair_deleted")
    return {"id": key}
