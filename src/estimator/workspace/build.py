"""Local build decisions and invoice evidence. Never included in provider messages."""

import re
from typing import Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from estimator.db.models import AssistantEvent, Customer, Estimate, Reconciliation, Vehicle
from estimator.engine.preview import Money, Record
from estimator.workspace.documents import Document, Notes, Short
from estimator.workspace.history import work_terms


class Decisions(Record):
    purpose: Short = ""
    installed: Notes = ""
    supplied: Notes = ""
    include: Notes = ""
    exclude: Notes = ""
    pending: Notes = ""


class Memory(Record):
    scope: Literal["rule", "preference"]
    note: str = Field(min_length=1, max_length=300, pattern=r"^[^\r\n]+$")


class Hours(Record):
    rows: list[int] = Field(max_length=500)


class Offer(Record):
    supplier: str = Field(min_length=1, max_length=80)
    price: Money
    shipping: Money | None = None
    availability: Short = ""


class Comparison(Record):
    offers: list[Offer] = Field(min_length=1, max_length=6)


async def identities(db: AsyncSession, record: Estimate, doc: Document) -> None:
    # Start isolated. Neither a matching name nor a vehicle description proves identity.
    if record.customer_id is not None:
        existing = await db.get(Customer, record.customer_id)
        if existing:
            if existing.label and existing.label != doc.customer:
                # The chat's web search keeps this name back too (ADR-0047).
                was = {"customer": existing.label}
                db.add(AssistantEvent(estimate_id=record.id, kind="customer", data=was))
            existing.label = doc.customer
    elif doc.customer:
        customer = Customer(label=doc.customer)
        db.add(customer)
        await db.flush()
        record.customer_id = customer.id
    if record.vehicle_id is not None:
        prior = await db.get(Vehicle, record.vehicle_id)
        if prior:
            prior.label = doc.vehicle
    elif doc.vehicle:
        vehicle = Vehicle(label=doc.vehicle)
        db.add(vehicle)
        await db.flush()
        record.vehicle_id = vehicle.id


async def confirm_hours(db: AsyncSession, key: int, body: Hours) -> Hours:
    row = await db.get(Reconciliation, key, with_for_update=True)
    if not row or row.approved_chain is None:
        raise HTTPException(404, "Pair not found.")
    if "categories" in row.review:
        raise HTTPException(
            409, "Withdraw approval and edit classifications in Review invoice pairs."
        )
    if any(i < 0 or i >= len(row.review["invoice"]["lines"]) for i in body.rows):
        raise HTTPException(400, "Choose a valid invoice row.")
    row.hour_rows = sorted(set(body.rows))
    return Hours(rows=row.hour_rows)


def conflicts(doc: Document, decisions: Decisions) -> list[str]:
    checks = []
    if decisions.pending:
        checks.append("Still open · " + decisions.pending)
    for field, label in (
        (decisions.exclude, "excluded"),
        (decisions.supplied, "customer supplied"),
    ):
        if not field:
            continue
        targets = [work_terms(item) for item in re.split(r"[,;\n]", field)]
        for i, line in enumerate(doc.lines, 1):
            if label == "customer supplied" and line.kind == "customer_supplied":
                continue
            words = work_terms(line.description)
            if any(terms and terms <= words for terms in targets):
                checks.append(f"Line {i} · check against {label} scope")
    return checks
