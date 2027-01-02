"""Owner-only workspace behind the private gateway. Never exposes the internal API key."""

import csv
import hmac
import secrets
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, SecretStr
from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer
from starlette.concurrency import run_in_threadpool

from estimator.api.services import Services
from estimator.db.models import AssistantEvent as Event
from estimator.db.models import (
    Estimate,
    Export,
    Part,
    Reconciliation,
    Shop,
    TechnicalReference,
)
from estimator.engine.comparison import delivered
from estimator.engine.preview import Preview, Record
from estimator.settings import Environment, Settings
from estimator.workspace import (
    approvals,
    build,
    past_invoices,
    references,
    removal,
    repair_page,
    shop,
)
from estimator.workspace import history as evidence
from estimator.workspace.catalogue import normalize, read_catalogue
from estimator.workspace.documents import FOR_PAGE, Document, Preferences, saved
from estimator.workspace.exports import PDF_PATH, Links, write_pdf
from estimator.workspace.listed import on_other_car
from estimator.workspace.pdf import read_logo, sample
from estimator.workspace.shop import preferences
from estimator.workspace.vehicle import Car

ROOT = "/workspace"
STATIC = Path(__file__).parent / "static"
SESSION = "estimator_workspace"
TTL = 8 * 3600
WRONG_PASSWORDS, LOCKED = 5, 15 * 60  # then nobody at that address signs in for 15 minutes
NO_PDF = (
    "<!doctype html><html lang=en><meta charset=utf-8>"
    "<meta name=viewport content='width=device-width,initial-scale=1'><title>Estimator</title>"
    "<body style='font:18px/1.5 system-ui;margin:3rem auto;max-width:26rem;padding:0 1rem'>"
    "<h1 style='font-size:1.4rem'>This link no longer works</h1>"
    "<p>A link to a PDF works for 24 hours. Write <b>show the quote</b> in its chat for a new one."
    "</p></body></html>"
)
router = APIRouter(prefix=ROOT + "/api")
public = APIRouter()


class Login(Record):
    password: SecretStr = Field(max_length=512)


def session(request: Request, response: Response) -> bool:
    response.headers["Cache-Control"] = "no-store"
    token = request.cookies.get(SESSION, "")
    expiry, admin = request.app.state.workspace_sessions.get(token, (0, False))
    if expiry <= time.monotonic():
        raise HTTPException(401, "Sign in to the workspace.")
    return bool(admin)


def admin(allowed: Annotated[bool, Depends(session)]) -> None:
    if not allowed:
        raise HTTPException(403, "Administrator sign-in required.")


async def connection(request: Request) -> AsyncIterator[AsyncSession]:
    services: Services = request.app.state.services
    if services.sessions is None:
        raise HTTPException(503, "Storage unavailable.")
    async with services.sessions.begin() as db:
        yield db


DB = Annotated[AsyncSession, Depends(connection, scope="function")]
private = APIRouter(dependencies=[Depends(session)])


@router.post("/login")
async def login(body: Login, request: Request, response: Response) -> dict[str, bool]:
    settings: Settings = request.app.state.settings
    now = time.monotonic()
    # In memory, like the sign-ins. Behind a proxy everybody has its address, and is locked out
    # together: a header that says otherwise can be made up.
    wrong: dict[str, tuple[int, float]] = request.app.state.workspace_wrong
    for address, (_, forgotten) in list(wrong.items()):
        if forgotten <= now:
            del wrong[address]
    caller = request.client.host if request.client else ""
    count = wrong.get(caller, (0, 0.0))[0]
    if count >= WRONG_PASSWORDS:
        raise HTTPException(429, "Too many wrong passwords. Try again in 15 minutes.")
    supplied = body.password.get_secret_value().encode()

    def matches(value: SecretStr | None) -> bool:
        return value is not None and hmac.compare_digest(
            value.get_secret_value().encode(), supplied
        )

    elevated = matches(settings.admin_password)
    if not (matches(settings.workspace_password) or elevated):
        wrong[caller] = count + 1, now + LOCKED
        raise HTTPException(401, "Check your workspace password.")
    if elevated:  # or somebody with the other password could go on guessing this one
        wrong.pop(caller, None)
    tokens: dict[str, tuple[float, bool]] = request.app.state.workspace_sessions
    for key, (expiry, _) in list(tokens.items()):
        if expiry <= now or key == request.cookies.get(SESSION):
            del tokens[key]
    token = secrets.token_urlsafe(32)
    tokens[token] = (now + TTL, elevated)
    response.set_cookie(
        SESSION,
        token,
        max_age=TTL,
        path=ROOT,
        httponly=True,
        samesite="strict",
        secure=settings.env == Environment.PROD,
    )
    return {"admin": elevated}


@router.post("/logout")
async def logout(request: Request, response: Response) -> None:
    request.app.state.workspace_sessions.pop(request.cookies.get(SESSION, ""), None)
    response.delete_cookie(SESSION, path=ROOT)


@private.get("/start")
async def start(
    request: Request, db: DB, elevated: Annotated[bool, Depends(session)]
) -> dict[str, Any]:
    prefs = await preferences(db)
    return {
        "admin": elevated,
        "local_only": request.app.state.settings.local_only,
        "settings": prefs.model_dump(mode="json"),
        "parts": await db.scalar(select(func.count()).select_from(Part)),
    }


@private.put("/settings", dependencies=[Depends(admin)])
async def update_settings(body: Preferences, db: DB) -> Preferences:
    # Keep the legacy JSON readable on rollback, including after an admin edit.
    separate = {"knowledge", "provider", "monthly_calls"}
    pricing = {"markup_percent", "card_fee", "tax_labor"}
    pricing |= {"logo", "terms", "valid_days", "show_codes", "trusted_sites"}
    previous = await preferences(db)
    kept = (separate | pricing) - body.model_fields_set
    body = body.model_copy(update={key: getattr(previous, key) for key in kept})
    if body.logo and body.logo != previous.logo:
        try:
            await run_in_threadpool(read_logo, body.logo)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
    row = await db.get(Shop, 1)
    # Nothing reads the instructions for the older assistant now. Version 0.15.0 finds them again.
    unread = {"guidance": row.preferences.get("guidance", "") if row else ""}
    if previous.knowledge != body.knowledge:
        db.add(Event(kind="instructions", data=unread | {"knowledge": previous.knowledge}))
    await db.merge(
        Shop(
            id=1,
            preferences=unread | body.model_dump(mode="json", exclude=separate | pricing),
            assistant=body.model_dump(mode="json", include=separate),
            pricing=body.model_dump(mode="json", include=pricing),
        )
    )
    return body


@private.get("/settings/sample", dependencies=[Depends(admin)])
async def sample_pdf(db: DB) -> Response:
    """An invented quote with the saved settings, to see how the PDF looks."""
    pdf = await run_in_threadpool(sample, datetime.now(UTC).date(), await preferences(db))
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": "inline; filename=sample.pdf", "Cache-Control": "no-store"},
    )


@private.get("/settings/usage", dependencies=[Depends(admin)])
async def usage(db: DB) -> dict[str, Any]:
    return await shop.usage(db)


class Inventory(Record):
    content: str = Field(min_length=1, max_length=5_000_000)
    confirm: bool = False


@private.post("/inventory", dependencies=[Depends(admin)])
async def inventory(body: Inventory, db: DB) -> dict[str, int]:
    try:
        values = await run_in_threadpool(read_catalogue, body.content)
    except (ValueError, csv.Error) as exc:
        raise HTTPException(
            400, str(exc) if isinstance(exc, ValueError) else "Invalid CSV."
        ) from None
    previous = {item.external_id: item.details for item in (await db.scalars(select(Part))).all()}
    new = sum(v["external_id"] not in previous for v in values)
    changed = [v for v in values if previous.get(v["external_id"]) != v["details"]]
    if body.confirm:
        for i in range(0, len(changed), 500):
            stmt = insert(Part).values(changed[i : i + 500])
            await db.execute(
                stmt.on_conflict_do_update(
                    index_elements=[Part.external_id],
                    set_={"details": stmt.excluded.details, "lookup": stmt.excluded.lookup},
                )
            )
    return {
        "new": new,
        "updated": len(changed) - new,
        "unchanged": len(values) - len(changed),
        "omitted": len(previous.keys() - {v["external_id"] for v in values}),
    }


@private.post("/past-invoices", dependencies=[Depends(admin)])
async def import_invoices(body: past_invoices.Upload, db: DB) -> dict[str, Any]:
    return await past_invoices.load(db, body)


@private.get("/past-invoices", dependencies=[Depends(admin)])
async def saved_invoices(
    db: DB,
    show: past_invoices.Show = "all",
    page: Annotated[int, Query(ge=1, le=10_000_000)] = 1,
    query: Annotated[str, Query(max_length=160)] = "",
) -> dict[str, Any]:
    return await past_invoices.listed(db, show, page, query)


@private.put("/past-invoices/vehicle", dependencies=[Depends(admin)])
async def enter_invoice_vehicle(body: past_invoices.Vehicle, db: DB) -> dict[str, Any]:
    return await past_invoices.enter_vehicle(db, body)


@private.put("/past-invoices", dependencies=[Depends(admin)])
async def leave_invoice_out(body: past_invoices.Choice, db: DB) -> dict[str, Any]:
    return await past_invoices.leave_out(db, body)


class Search(Record):
    query: str = Field(default="", max_length=160)
    offset: int = Field(default=0, ge=0, le=10000000)


@private.post("/parts")
async def parts(body: Search, db: DB) -> list[dict[str, Any]]:
    query = body.query.strip().lower()
    words = [word for word in map(normalize, query.split()) if word]
    stmt = select(Part.details)
    if query and not words:
        return []
    for word in words:
        stmt = stmt.where(Part.lookup.contains(word))
    if words:
        sku = func.lower(Part.details["sku"].astext)
        name = func.lower(Part.details["name"].astext)
        exact = normalize(query)
        stmt = stmt.order_by(
            case(
                (sku == query, 0),
                (name == query, 1),
                (func.regexp_replace(sku, "[^a-z0-9]", "", "g") == exact, 2),
                (func.regexp_replace(name, "[^a-z0-9]", "", "g") == exact, 3),
                else_=4,
            )
        )
    return list(
        await db.scalars(stmt.order_by(Part.lookup, Part.external_id).offset(body.offset).limit(40))
    )


@private.post("/templates")
async def templates(body: Search, db: DB) -> list[dict[str, Any]]:
    doc = Export.snapshot["document"]
    stmt = select(
        Export.estimate_id,
        Export.revision,
        doc["vehicle"].astext.label("vehicle"),
        doc["brief"].astext.label("brief"),
    ).where(approvals.eligible_export())
    for term in body.query.lower().split():
        stmt = stmt.where(
            func.lower(
                func.concat_ws(" ", doc["vehicle"].astext, doc["brief"].astext, Export.estimate_id)
            ).contains(term, autoescape=True)
        )
    rows = await db.execute(
        stmt.order_by(Export.created.desc(), Export.estimate_id.desc(), Export.revision.desc())
        .offset(body.offset)
        .limit(40)
    )
    return [dict(row) for row in rows.mappings()]


@private.get("/templates/{number}/{revision}")
async def assembly(number: int, revision: int, db: DB) -> list[dict[str, Any]]:
    snapshot = await db.scalar(
        select(Export.snapshot).where(
            Export.estimate_id == number, Export.revision == revision, approvals.eligible_export()
        )
    )
    if not snapshot:
        raise HTTPException(404, "Revision not found.")
    lines = saved(Document, snapshot["document"]).lines
    ids = {line.catalogue_id for line in lines if line.catalogue_id}
    products = {
        item.external_id: item.details
        for item in await db.scalars(select(Part).where(Part.external_id.in_(ids)))
    }
    result = []
    for line in lines:
        item = products.get(line.catalogue_id)
        if item and (
            line.kind != "part"
            or (item["sku"] or item["name"]) != line.code
            or item["unit"] != line.unit
        ):
            item = None
        # Copy only the reusable work. Never carry pricing decisions or fitment approval.
        result.append(
            {
                "kind": line.kind,
                "description": line.description,
                "code": line.code,
                "quantity": None if line.quantity is None else str(line.quantity),
                "unit": line.unit,
                "taxable": line.taxable,
                "product": item,
                "unresolved": bool(line.catalogue_id and not item),
                "review": bool(line.reference or line.expected_code or line.concern or line.code),
                "if_needed": line.if_needed is not None,
                "section": line.section,
            }
        )
    return result


class Save(approvals.Sources):
    generation: int = Field(ge=0)
    document: Document
    decisions: build.Decisions | None = None


def calculate(document: Document) -> Preview | None:
    try:
        return document.calculate()
    except ValueError:
        raise HTTPException(400, "Check pricing inputs, duplicate IDs and amount limits.") from None


@private.post("/progress")
async def progress(body: Document) -> dict[str, Any]:
    """Show a priced subtotal while keeping final totals behind the export checks."""
    whole = calculate(body)
    if whole and whole.totals:
        return whole.model_dump(mode="json")
    complete = tuple(row for row in body.lines if row.effective_quantity is not None)
    priced = calculate(body.model_copy(update={"lines": complete}))
    if not priced:
        return {"lines": [None] * len(body.lines), "totals": None}
    valid = {line.line_id: line for line in priced.lines if line.amount is not None}
    lines = iter(priced.lines)
    output = [
        next(lines).model_dump(mode="json") if row.effective_quantity is not None else None
        for row in body.lines
    ]
    counted = tuple(row for row in body.counted() if row.line_id in valid)
    # The subtotal is before tax, so it doesn't need the rate.
    ready = {
        "lines": counted,
        "tax_percent": body.tax_percent or Decimal(0),
    }
    subset = calculate(body.model_copy(update=ready))
    return {
        "lines": output,
        "totals": None,
        "count": len(counted),
        "partial": str(subset.totals.subtotal) if subset and subset.totals else None,
    }


@private.post("/calculate")
async def calculate_draft(body: Document) -> Preview | None:
    return calculate(body)


def detail(record: Estimate) -> dict[str, Any]:
    # The browser sends this back, so it gets only what this version accepts.
    return {
        "id": record.id,
        "generation": record.generation,
        "revision": record.revision,
        "modified": record.modified,
        "document": saved(Document, record.document).model_dump(mode="json", context=FOR_PAGE),
        "parent": record.ancestors[-1] if record.ancestors else None,
        "decisions": saved(build.Decisions, record.build or {}).model_dump(),
    }


@private.get("/estimates")
async def recent(db: DB) -> list[dict[str, Any]]:
    stmt = select(
        Estimate.id,
        Estimate.revision,
        Estimate.modified,
        Estimate.document["customer"].astext.label("customer"),
        Estimate.document["vehicle"].astext.label("vehicle"),
        Estimate.document["version"].astext.label("version"),
    ).order_by(Estimate.modified.desc())
    return [dict(row) for row in (await db.execute(stmt)).mappings()]


async def find(db: AsyncSession, number: int, generation: int | None = None) -> Estimate:
    record = await db.get(Estimate, number, with_for_update=generation is not None)
    if record is None:
        raise HTTPException(404, "Estimate not found.")
    if generation is not None and generation != record.generation:
        raise HTTPException(409, "Another tab changed this estimate. Reload or save a copy.")
    return record


@private.get("/estimates/{number}")
async def load(number: int, db: DB) -> dict[str, Any]:
    record = await find(db, number)
    return detail(record)


@private.post("/estimates")
async def create(body: Document, db: DB) -> dict[str, Any]:
    calculate(body)
    doc = on_other_car(body.tidied())
    record = Estimate(generation=1, revision=0, document=doc.model_dump(mode="json"))
    await build.identities(db, record, doc)
    db.add(record)
    await db.flush()
    return detail(record)


@private.put("/estimates/{number}")
async def save(number: int, body: Save, db: DB) -> dict[str, Any]:
    calculate(body.document)
    record = await find(db, number, body.generation)
    await approvals.recheck(db, body)
    before = saved(Document, record.document)
    doc = on_other_car(body.document.tidied().without_outdated(before))
    if any(line.usual_markup for line in doc.lines):
        doc = doc.without_typed_marks(before, (await preferences(db)).markup_percent)
    # What the page says about it never counts. A yes in the chat was for that vehicle, and so was
    # one to the quote that this one is a copy of.
    is_agreed = bool(record.chat_ref or record.ancestors)
    moved = doc.moves_a_line(before) or (is_agreed and not doc.keeps_vehicle(before))
    waits = before.needs_acceptance or moved  # a line went into the total, or out of it
    doc = doc.model_copy(update={"needs_acceptance": waits})
    await build.identities(db, record, doc)
    if body.decisions is not None:
        record.build = body.decisions.model_dump()
    return await store(db, record, doc)


async def store(db: AsyncSession, record: Estimate, doc: Document) -> dict[str, Any]:
    record.document = doc.model_dump(mode="json")
    record.generation += 1
    await db.flush()
    await db.refresh(record)
    return detail(record)


class Version(Record):
    generation: int


@private.post("/estimates/{number}/accept")
async def accept(number: int, body: Version, db: DB) -> dict[str, Any]:
    """The owner accepts the quote as the page shows it. Nothing changes if it isn't finished."""
    record = await find(db, number, body.generation)
    try:
        doc = saved(Document, record.document).accept()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    return await store(db, record, doc)


def download(number: int, revision: int, data: bytes) -> Response:
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="estimate-{number:04d}-r{revision}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )


@private.post("/estimates/{number}/export")
async def export(number: int, body: Version, db: DB) -> Response:
    record = await find(db, number, body.generation)
    doc = saved(Document, record.document)
    calculate(doc)  # says so if an amount is too large
    try:
        result = doc.for_customer()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    prefs = await preferences(db)
    revision, pdf = await write_pdf(db, record, doc, result, prefs)
    record.generation += 1
    return download(number, revision, pdf)


@public.get(PDF_PATH + "{token}", include_in_schema=False)
async def shared_pdf(token: str, request: Request) -> Response:
    """The PDF behind a link from the chat (ADR-0052). Only what the link names."""
    request.state.log_path = PDF_PATH + "…"  # who reads the log can't open it
    settings: Settings = request.app.state.settings
    sessions = request.app.state.services.sessions
    named = Links(settings.api_key, settings.workspace_url).read(token, time.time())
    data = None
    if named and sessions:
        async with sessions() as db:
            data = await db.scalar(
                select(Export.pdf).where(
                    Export.estimate_id == named[0], Export.revision == named[1]
                )
            )
    if named is None or data is None:
        response: Response = HTMLResponse(NO_PDF, status_code=404)
    else:
        response = download(*named, data)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex"
    return response


@private.get("/estimates/{number}/revisions")
async def history(number: int, db: DB) -> list[dict[str, Any]]:
    stmt = (
        select(
            Export.revision,
            Export.created,
            Export.snapshot["pricing"]["totals"]["total"].astext.label("total"),
        )
        .where(Export.estimate_id == number)
        .order_by(Export.revision.desc())
    )
    return [dict(row) for row in (await db.execute(stmt)).mappings()]


@private.post("/estimates/{number}/revisions/{revision}/branch")
async def branch(number: int, revision: int, body: Version, db: DB) -> dict[str, Any]:
    source = await find(db, number, body.generation)
    snapshot = await db.scalar(
        select(Export.snapshot).where(Export.estimate_id == number, Export.revision == revision)
    )
    if not snapshot:
        raise HTTPException(404, "Revision not found.")
    # Nothing reads `last_turn` any more, but version 0.15.0 needs it to open the branch.
    parent = {"id": number, "revision": revision, "last_turn": snapshot.get("last_turn", 0)}
    # An export holds no mark. While the quote itself waits for the owner, so does a copy of it.
    waits = not saved(Document, source.document).accepted()
    job = Estimate(
        generation=1,
        revision=0,
        document=snapshot["document"] | ({"needs_acceptance": True} if waits else {}),
        build=snapshot.get("decisions", {}),
        ancestors=[*(source.ancestors or []), parent],
    )
    await build.identities(db, job, saved(Document, job.document))
    db.add(job)
    await db.flush()
    return detail(job)


@private.get("/estimates/{number}/revisions/{revision}")
async def revision_pdf(number: int, revision: int, db: DB) -> Response:
    row = await db.get(Export, (number, revision))
    if not row:
        raise HTTPException(404, "Revision not found.")
    return download(number, revision, row.pdf)


@private.post("/customers", dependencies=[Depends(admin)])
async def find_customers(body: removal.Query, db: DB) -> list[dict[str, Any]]:
    """A POST, so that no name ends up in a web address or a log."""
    return await removal.customers(db, body)


@private.post("/customers/saved", dependencies=[Depends(admin)])
async def saved_about_customer(body: removal.Named, db: DB) -> dict[str, Any]:
    return await removal.look(db, body)


@private.post("/customers/delete", dependencies=[Depends(admin)])
async def delete_customer(body: removal.Confirmed, db: DB) -> dict[str, Any]:
    return await removal.remove(db, body)


@private.post("/past-invoices/delete", dependencies=[Depends(admin)])
async def delete_past_invoice(body: removal.Invoice, db: DB) -> dict[str, str]:
    return await removal.remove_invoice(db, body)


@private.post("/pairs/{key}/delete", dependencies=[Depends(admin)])
async def delete_pair(key: int, body: removal.PairVersion, db: DB) -> dict[str, int]:
    return await removal.remove_pair(db, key, body)


@private.post("/references", dependencies=[Depends(admin)])
async def upload_reference(body: references.Upload, db: DB) -> dict[str, Any]:
    return await references.store_reference(db, body)


@private.post("/references/search")
async def search_references(body: references.Query, db: DB) -> list[dict[str, Any]]:
    return await references.lookup(db, body)


@private.post("/repair-page")
async def read_repair_page(body: repair_page.Question) -> dict[str, Any]:
    """Nothing is saved: it has no database."""
    return await repair_page.answer(body)


@private.get("/references/{key}")
async def reference_pdf(key: int, db: DB) -> Response:
    data = await db.scalar(select(TechnicalReference.pdf).where(TechnicalReference.id == key))
    if not data:
        raise HTTPException(404, "Reference not found.")
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="reference-{key}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )


@private.post("/pairs", dependencies=[Depends(admin)])
async def pair_documents(body: evidence.Pair, db: DB) -> dict[str, Any]:
    return await evidence.reconcile(body, db)


@private.get("/pairs/{key}/extract", dependencies=[Depends(admin)])
async def reparse_pair(key: int, version: int, db: DB) -> dict[str, Any]:
    return await evidence.reparse(db, key, version)


@private.put("/pairs/{key}", dependencies=[Depends(admin)])
async def revise_pair(key: int, body: evidence.Correction, db: DB) -> dict[str, Any]:
    return await evidence.correct(db, key, body)


@private.put("/pairs/{key}/car", dependencies=[Depends(admin)])
async def enter_vehicle(key: int, body: Car, db: DB) -> dict[str, Any]:
    return await approvals.enter_car(db, key, body)


@private.get("/pairs/{key}/previous", dependencies=[Depends(admin)])
async def previous_reviews(key: int, db: DB, before: int | None = None) -> list[dict[str, Any]]:
    rows = await db.execute(
        select(Event.id, Event.created, Event.data)
        .where(
            Event.kind == "pair_revision",
            Event.data["pair"].as_integer() == key,
            Event.id < before if before is not None else Event.id > 0,
        )
        .order_by(Event.id.desc())
        .limit(1)
    )
    return [dict(data, cursor=i, created=created) for i, created, data in rows]


@private.post("/from-history")
async def from_history(body: Save, db: DB) -> dict[str, Any]:
    if body.generation or not (body.template or body.pairs):
        raise HTTPException(400, "Choose history for a new estimate.")
    await approvals.recheck(db, body)
    return await create(body.document, db)


@private.get("/approvals")
async def approval_queue(db: DB, before: int | None = None) -> list[dict[str, Any]]:
    stmt = select(Reconciliation).options(
        defer(Reconciliation.original), defer(Reconciliation.invoice)
    )
    if before is not None:
        stmt = stmt.where(Reconciliation.id < before)
    rows = await db.scalars(stmt.order_by(Reconciliation.id.desc()).limit(25))
    return [approvals.summary(row) for row in rows]


@private.get("/without-vehicle")
async def without_vehicle(db: DB) -> list[int]:
    return await approvals.without_vehicle(db)


@private.get("/approvals/{key}")
async def approval_review(key: int, db: DB) -> dict[str, Any]:
    row = await db.get(Reconciliation, key)
    if row is None:
        raise HTTPException(404, "Pair not found.")
    review = {**row.review, "estimate": evidence.frozen(row).model_dump(mode="json")}
    return {"pair": approvals.summary(row), "review": review, "hours": row.hour_rows or []}


@private.put("/approvals/{key}")
async def decide_pair(key: int, body: approvals.Decision, db: DB) -> dict[str, Any]:
    return await approvals.decide(db, key, body)


@private.post("/history-check", dependencies=[Depends(admin)])
async def history_check(db: DB) -> dict[str, int]:
    rows = await evidence.records(db, evidence.SAMPLE)
    return await run_in_threadpool(evidence.measure, rows)


@private.post("/comparisons")
async def comparisons(body: evidence.Lookup, db: DB) -> list[dict[str, Any]]:
    return await evidence.matches(db, body.query)


@private.post("/checks")
async def checks(body: evidence.DraftLookup, db: DB) -> list[dict[str, Any]]:
    return await evidence.matches(db, body.query, for_draft=True, scope=body.scope, car=body.car)


@private.get("/comparisons/{key}")
async def comparison(key: int, db: DB) -> dict[str, Any]:
    return await evidence.detail(db, key)


@private.get("/comparisons/{key}/hours")
async def hour_units(key: int, db: DB) -> build.Hours:
    row = await db.get(Reconciliation, key)
    if row is None or row.approved_chain is None:
        raise HTTPException(404, "Pair not found.")
    return build.Hours(rows=row.hour_rows or [])


@private.put("/comparisons/{key}/hours", dependencies=[Depends(admin)])
async def mark_hours(key: int, body: build.Hours, db: DB) -> build.Hours:
    return await build.confirm_hours(db, key, body)


@private.post("/offers")
async def offers(body: build.Comparison) -> list[dict[str, Any]]:
    return [
        {
            "supplier": offer.supplier,
            "availability": offer.availability,
            "delivered": delivered(offer.price, offer.shipping),
        }
        for offer in body.offers
    ]


@private.post("/remember")
async def remember(body: build.Memory, db: DB) -> dict[str, str]:
    row = await db.get(Shop, 1, with_for_update=True)
    if row is None:
        raise HTTPException(409, "Have an administrator save shop settings first.")
    prefs = await preferences(db)
    line = f"[{body.scope}] {body.note}"
    if line not in prefs.knowledge.splitlines():
        knowledge = (prefs.knowledge + "\n" + line).strip()
        if len(knowledge) > 1200:
            raise HTTPException(400, "Checklist full. Edit it in Administration.")
        prefs = await update_settings(prefs.model_copy(update={"knowledge": knowledge}), db)
    return {"knowledge": prefs.knowledge}


@private.get("/estimates/{number}/scope")
async def scope_review(number: int, db: DB) -> list[str]:
    record = await find(db, number)
    prefs = await preferences(db)
    rules = [line for line in prefs.knowledge.splitlines() if line.startswith("[rule] ")]
    return rules + build.conflicts(
        saved(Document, record.document), saved(build.Decisions, record.build or {})
    )


def install(app: FastAPI) -> None:
    app.state.workspace_sessions = {}
    app.state.workspace_wrong = {}
    app.include_router(router)
    app.include_router(public)
    app.include_router(private, prefix=ROOT + "/api")
    app.mount(ROOT + "/static", StaticFiles(directory=STATIC), name="workspace_assets")

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    @app.get(ROOT + "/", include_in_schema=False)
    async def page() -> FileResponse:
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})
