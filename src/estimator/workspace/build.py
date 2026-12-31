"""Local build decisions and invoice evidence. Never included in provider messages."""

import re
from collections import defaultdict
from decimal import Decimal
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from estimator.db.models import AssistantEvent, Customer, Estimate, Reconciliation, Vehicle
from estimator.engine.comparison import historical_hours
from estimator.engine.preview import Money, Record
from estimator.workspace.documents import Document, Notes, Short, saved
from estimator.workspace.history import description_key, work_terms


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


async def labour(
    db: AsyncSession, matches: list[dict[str, Any]], number: int, doc: Document
) -> list[dict[str, Any]]:
    """Only confirmed units and one observation per independent job."""
    draft: dict[str, list[int]] = defaultdict(list)
    for i, line in enumerate(doc.lines):
        if line.kind == "labour":
            draft[description_key(line.description)].append(i)
    groups: dict[str, list[tuple[str, list[Decimal]]]] = defaultdict(list)
    labels = {}
    seen = set()
    stmt = (
        select(
            Reconciliation.id,
            Reconciliation.estimate_id,
            Reconciliation.review,
            Reconciliation.hour_rows,
        )
        .where(
            Reconciliation.approved_chain.is_not(None),
            Reconciliation.id.in_([m["id"] for m in matches]),
            Reconciliation.hour_rows.is_not(None),
        )
        .order_by(Reconciliation.id.desc())
    )
    for key, job, review, indices in await db.execute(stmt):
        if job is not None:
            if job == number or job in seen:
                continue
            seen.add(job)
        rows: dict[str, list[Decimal]] = defaultdict(list)
        for i in indices or []:
            line = review["invoice"]["lines"][i]
            task = description_key(line["description"])
            labels[task] = line["description"]
            rows[task].append(Decimal(line["quantity"]))
        for task, parts in rows.items():
            groups[task].append((f"{review['label']} · #{key}", parts))
    results = []
    for task, samples in groups.items():
        stats = historical_hours([parts for _, parts in samples])
        if stats is None:
            continue
        results.append(
            {
                "description": labels[task],
                "hours": str(stats.hours),
                "indices": draft[task],
                "low": str(stats.low),
                "high": str(stats.high),
                "sources": [
                    f"{label} · {v} h"
                    for (label, _), v in zip(samples, stats.observations, strict=True)
                ],
            }
        )
    return results[:20]


def revisions(doc: Document, message: str) -> list[dict[str, Any]]:
    """Offer local targets from the owner's words, with explicit resolution of ambiguity."""
    changes = []
    for part in re.split(r"[;\n]|\band then\b", message, flags=re.I)[:20]:
        match = re.fullmatch(
            r"(?:please )?(remove|delete|drop|replace|swap|make|customer supplies)\s+(.+)",
            part.strip().rstrip("."),
            re.I,
        )
        if not match:
            continue
        verb, target = match.groups()
        action = verb.lower()
        replacement = ""
        if action in {"replace", "swap"}:
            pair = re.split(r"\s+(?:with|for)\s+", target, maxsplit=1, flags=re.I)
            if len(pair) != 2:
                continue
            target, replacement = pair
            action = "replace"
        elif action == "make":
            cleaned = re.sub(r"\s+customer[- ]supplied$", "", target, flags=re.I)
            if cleaned == target:
                continue
            target = cleaned
            action = "supply"
        elif action == "customer supplies":
            action = "supply"
        else:
            action = "remove"
        target = re.sub(r"^the\s+", "", target, flags=re.I)
        if len(replacement) > 500:
            continue
        changes.append(change(doc, action, target, replacement))
    return changes


def change(doc: Document, action: str, target: str, replacement: str) -> dict[str, Any]:
    numbered = re.fullmatch(r"line (\d+)", target, re.I)
    terms = set() if numbered else work_terms(target)
    choices = []
    for i, line in enumerate(doc.lines, 1):
        if target.casefold() in {
            line.code.casefold(),
            line.description.casefold(),
            f"line {i}",
        } or (terms and terms <= work_terms(line.description)):
            choices.append(i - 1)
    return {"action": action, "target": target, "replacement": replacement, "choices": choices}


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


def since_export(snapshot: dict[str, Any], doc: Document, decisions: Decisions) -> list[str]:
    """Explain scope changes locally without treating deleted work as a new request."""
    original = saved(Document, snapshot["document"])
    before = {line.line_id: line for line in original.lines}
    after = {line.line_id: line for line in doc.lines}
    changes = []
    if doc.brief != original.brief:
        changes.append("Job brief changed")
    if doc.vehicle != original.vehicle:
        changes.append("Vehicle changed. Recheck fitment.")
    if "decisions" in snapshot:
        previous = saved(Decisions, snapshot["decisions"])
        for field, label in (
            ("purpose", "Build purpose"),
            ("installed", "Already installed"),
            ("supplied", "Customer supplied"),
            ("include", "Required work"),
            ("exclude", "Exclusions"),
            ("pending", "Open questions"),
        ):
            if getattr(previous, field) != getattr(decisions, field):
                changes.append(label + " updated")
    for key, old in before.items():
        if key not in after:
            changes.append("Removed · " + old.description)
        elif old != after[key]:
            new = after[key]
            description = (
                new.description
                if new.description == old.description
                else old.description + " → " + new.description
            )
            changes.append("Edited · " + description)
    changes.extend(
        "Added · " + line.description for key, line in after.items() if key not in before
    )
    return changes
