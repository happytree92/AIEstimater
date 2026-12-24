"""Local owner decisions on immutable estimate and invoice pairs."""

from typing import Annotated, Any, Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from estimator.db.models import AssistantEvent, Estimate, Export, Reconciliation
from estimator.engine.preview import Record
from estimator.workspace.documents import saved
from estimator.workspace.history import classified
from estimator.workspace.vehicle import Car


class Decision(Record):
    version: int = Field(ge=0)
    action: Literal["approve_pair", "reject"]


def eligible_export() -> Any:
    return (
        select(Reconciliation.id)
        .where(
            Reconciliation.approved_chain.is_not(None),
            Reconciliation.estimate_id == Export.estimate_id,
            Reconciliation.revision == Export.revision,
        )
        .exists()
    )


def unclassified(row: Reconciliation) -> list[int]:
    """The invoice rows nobody has sorted yet, counted from 1."""
    kinds = classified(row.review, row.hour_rows)
    return [number for number, kind in enumerate(kinds, 1) if kind == "unknown"]


def summary(row: Reconciliation) -> dict[str, Any]:
    return {
        "id": row.id,
        "version": row.decision,
        "status": "approved"
        if row.approved_chain
        else "pending"
        if row.decision == row.review.get("edition", 0)
        else "rejected",
        "estimate_id": row.estimate_id,
        "revision": row.revision,
        "label": row.review["label"],
        "estimate": row.review["estimate"]["ref"],
        "invoice": row.review["invoice"]["ref"],
        # Pairs that an earlier version approved may have some. They work, and the queue says so.
        "unclassified": len(unclassified(row)),
        "car": saved(Car, row.car).model_dump() if row.car else None,
    }


def chain(job: Estimate) -> str:
    root = job.ancestors[0]["id"] if job.ancestors else job.id
    return f"job:{root}"


async def decide(db: AsyncSession, key: int, body: Decision) -> dict[str, Any]:
    row = await db.get(Reconciliation, key, with_for_update=True)
    if row is None:
        raise HTTPException(404, "Pair not found.")
    if body.version != row.decision:
        raise HTTPException(409, "Decision changed. Review this pair again.")
    if body.action == "approve_pair":
        if rows := unclassified(row):
            named = f"rows {', '.join(map(str, rows))} are" if rows[1:] else f"row {rows[0]} is"
            raise HTTPException(
                409, f"Invoice {named} unclassified. Choose a type for every row, then approve."
            )
        ref = row.review["estimate"]["ref"].strip().casefold()
        if row.estimate_id is None:
            row.approved_chain = f"import:{ref}"
        else:
            job = await db.get(Estimate, row.estimate_id)
            if job is None:
                raise HTTPException(409, "Original job unavailable.")
            row.approved_chain = chain(job)
    else:
        row.approved_chain = None
    row.decision += 1
    db.add(
        AssistantEvent(
            estimate_id=row.estimate_id,
            kind="pair_decision",
            data={
                "pair": key,
                "version": row.decision,
                "action": body.action,
            },
        )
    )
    try:
        await db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Withdraw the previous approval for this job first.") from exc
    return summary(row)


async def enter_car(db: AsyncSession, key: int, car: Car) -> dict[str, Any]:
    """Which vehicle it was can be entered at any time. An approval is about the documents."""
    row = await db.get(Reconciliation, key, with_for_update=True)
    if row is None:
        raise HTTPException(404, "Pair not found.")
    entered = car.model_dump() if car.text() else None
    if entered != row.car:
        change = {"pair": key, "before": row.car, "after": entered}
        db.add(AssistantEvent(estimate_id=row.estimate_id, kind="pair_vehicle", data=change))
        row.car = entered
    return summary(row)


async def without_vehicle(db: AsyncSession) -> list[int]:
    """The approved jobs whose make or model is missing, newest first."""
    unnamed = (
        func.coalesce(Reconciliation.car[name].as_string(), "") == "" for name in ("make", "model")
    )
    stmt = select(Reconciliation.id).where(Reconciliation.approved_chain.is_not(None))
    return list(await db.scalars(stmt.where(or_(*unnamed)).order_by(Reconciliation.id.desc())))


class Template(Record):
    estimate_id: int = Field(gt=0, le=2**63 - 1)
    revision: int = Field(gt=0, le=2**31 - 1)


class PairSource(Record):
    id: int = Field(gt=0, le=2**63 - 1)
    edition: int = Field(ge=0)


class Sources(Record):
    template: Template | None = None
    pairs: list[Annotated[int, Field(gt=0, le=2**63 - 1)] | PairSource] = Field(
        default_factory=list, max_length=50
    )


async def recheck(db: AsyncSession, sources: Sources) -> None:
    requested = [PairSource(id=p, edition=0) if isinstance(p, int) else p for p in sources.pairs]
    keys = [p.id for p in requested]
    if sources.template:
        key = await db.scalar(
            select(Reconciliation.id).where(
                Reconciliation.estimate_id == sources.template.estimate_id,
                Reconciliation.revision == sources.template.revision,
            )
        )
        if key is None:
            raise HTTPException(409, "Template unavailable. Refresh suggestions.")
        keys.append(key)
    if keys:
        rows = await db.execute(
            select(Reconciliation.id, Reconciliation.review["edition"].as_integer())
            .where(Reconciliation.id.in_(keys), Reconciliation.approved_chain.is_not(None))
            .order_by(Reconciliation.id)
            .with_for_update(read=True)
        )
        current = {key: edition or 0 for key, edition in rows}
        if set(current) != set(keys) or any(current[p.id] != p.edition for p in requested):
            raise HTTPException(409, "History changed. Refresh suggestions before adding work.")
