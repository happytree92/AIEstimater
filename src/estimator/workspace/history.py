"""Pair original documents locally. Only approved comparisons inform other jobs."""

import base64
import hashlib
import json
import re
import subprocess
import sys
from collections.abc import Iterable
from datetime import UTC, date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import HTTPException
from pydantic import BeforeValidator, Field, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from estimator.db.models import AssistantEvent, Export, Reconciliation
from estimator.engine.preview import Money, Record, exact_decimal
from estimator.workspace import past_invoices
from estimator.workspace.documents import Document, Notes, saved
from estimator.workspace.row_kinds import guess_kind as guess_kind
from estimator.workspace.similar import PastJob, PastJobs
from estimator.workspace.similar import part_number as part_number
from estimator.workspace.terms import PHRASES, vocabulary
from estimator.workspace.vehicle import Car, Entered, compare

type FileData = Annotated[str, Field(min_length=1, max_length=6_666_668)]
type Label = Annotated[str, Field(min_length=1, max_length=160)]


# A quote can hold a zero-quantity placeholder for work that is not priced yet.
type BilledQuantity = Annotated[
    Decimal, Field(ge=0, max_digits=12, decimal_places=4), BeforeValidator(exact_decimal)
]


class HistoricalLine(Record):
    # The item name printed on the document. For stock it is the part number.
    item: str = Field(default="", max_length=160)
    description: str = Field(min_length=1, max_length=500)
    quantity: BilledQuantity
    amount: Money


class Reviewed(Record):
    ref: Label
    total: Money
    subtotal: Money
    lines: list[HistoricalLine] = Field(min_length=1, max_length=500)
    # Reader notes from the preview. Accepted when a preview is sent back, never stored.
    check: list[str] = Field(default_factory=list, max_length=600, exclude=True)

    @model_validator(mode="after")
    def check_sum(self) -> Reviewed:
        if sum(line.amount for line in self.lines) != self.subtotal:
            raise ValueError("Line amounts must match subtotal")
        return self


class Confirmation(Record):
    verified: Literal[True]
    label: Label
    estimate: Reviewed
    invoice: Reviewed
    note: Notes = ""


type Categories = Annotated[
    list[Literal["unknown", "part", "material", "hours", "service", "fee"]], Field(max_length=500)
]


def hours(categories: Categories, review: Confirmation) -> list[int]:
    if len(categories) != len(review.invoice.lines):
        raise HTTPException(422, "Choose a classification for each invoice row.")
    return [i for i, kind in enumerate(categories) if kind == "hours"]


def classified(review: dict[str, Any], marked: list[int] | None) -> list[str]:
    """The kind of each invoice row. Older pairs only have the hours that were marked by hand."""
    return review.get("categories") or by_hand(review["invoice"]["lines"], marked)


def by_hand(lines: list[dict[str, Any]], marked: list[int] | None) -> list[str]:
    return ["hours" if i in (marked or []) else "unknown" for i in range(len(lines))]


class Pair(Record):
    categories: Categories | None = None
    original: FileData | None = None
    estimate_id: int | None = Field(default=None, gt=0, le=2**63 - 1)
    revision: int | None = Field(default=None, gt=0, le=2**31 - 1)
    invoice: FileData
    confirmation: Confirmation | None = None
    car: Entered = None

    @model_validator(mode="after")
    def check_source(self) -> Pair:
        if (self.original is None) != (self.estimate_id is not None) or (
            self.estimate_id is None
        ) != (self.revision is None):
            raise ValueError("Choose one estimate source")
        return self


def read(encoded: str, kind: str) -> tuple[bytes, dict[str, Any]]:
    try:
        source = base64.b64decode(encoded, validate=True)
        if len(source) > 5_000_000:
            raise ValueError
        # Fixed interpreter and module path. Only PDF bytes cross stdin, no inherited credentials.
        result = subprocess.run(  # noqa: S603
            [sys.executable, "-I", str(Path(__file__).with_name("extract.py")), kind],
            input=source,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={},
            timeout=10,
            check=True,
        )
        values: dict[str, Any] = json.loads(result.stdout)
        if values.pop("kind") != kind:
            raise HTTPException(
                400, f"Wrong document type. Check the {kind} file or swap the PDFs."
            )
        if len(values.get("lines", [])) > 500:
            raise ValueError
        return source, values
    except ValueError, subprocess.SubprocessError:
        if kind in ("technical", "repair"):
            raise HTTPException(
                400, "Use an unencrypted PDF of at most 20 pages and 5 MB."
            ) from None
        raise HTTPException(
            400,
            f"Check the {kind} PDF. Use a numbered QuickBooks text PDF up to 20 pages and 5 MB.",
        ) from None


def exported(row: Export) -> dict[str, Any]:
    snapshot = row.snapshot
    pricing = snapshot["pricing"]
    return {
        "ref": f"#{row.estimate_id} R{row.revision}",
        "subtotal": pricing["totals"]["subtotal"],
        "total": pricing["totals"]["total"],
        "lines": [
            {
                "item": line.get("code", ""),
                "quantity": line["quantity"],
                "description": line["description"],
                "amount": price["amount"],
            }
            for line, price in zip(snapshot["document"]["lines"], pricing["lines"], strict=True)
            if line.get("if_needed") is None  # no part of the total, so it was not quoted as work
        ],
    }


def guesses(invoice: dict[str, Any], export: Export | None) -> list[str]:
    """What each invoice row is. A line from our own quote keeps the kind it had there."""
    names = {"labour": "hours", "customer_supplied": "part"}
    quote = export.snapshot["document"] if export else {"lines": []}
    quoted = [
        ({"item": line.get("code", ""), "description": line["description"]}, line["kind"])
        for line in quote["lines"]
    ]
    rate = any(kind == "labour" for _, kind in quoted) and quote["hourly_rate"]
    kinds = []
    for row in invoice["lines"]:
        ours = {names.get(kind, kind) for line, kind in quoted if counterpart(row, [line])}
        # The same words can name a part and the work to fit it. Then the quote can't tell.
        kind = ours.pop() if len(ours) == 1 else guess_kind(row["item"], row["description"])
        if kind == "hours" and rate and not _hourly(row, Decimal(rate)):
            kind = "unknown"  # quoted by the hour and billed as one price
        kinds.append(kind)
    return kinds


def _hourly(row: dict[str, Any], rate: Decimal) -> bool:
    """Whether the row bills its quantity at this rate."""
    if not (row["quantity"] and row["amount"]):
        return False
    return abs(Decimal(row["quantity"]) * rate - Decimal(row["amount"])) <= Decimal("0.01")


def printed(document: dict[str, Any]) -> dict[str, Any]:
    """The values read from a document, without the reader's notes for the review."""
    return {key: value for key, value in document.items() if key != "check"}


def comparison(review: Confirmation) -> dict[str, Any]:
    return {
        **review.model_dump(mode="json", exclude={"verified"}),
        "variance": f"{review.invoice.total - review.estimate.total:.2f}",
    }


async def reconcile(pair: Pair, db: AsyncSession) -> dict[str, Any]:
    invoice, actual = await run_in_threadpool(read, pair.invoice, "invoice")
    row: Export | None = None
    car = pair.car
    if pair.original is not None:
        original, quoted = await run_in_threadpool(read, pair.original, "estimate")
        estimate_data = original
    else:
        row = await db.get(Export, (pair.estimate_id, pair.revision))
        if not row:
            raise HTTPException(404, "Exported revision not found.")
        quoted = exported(row)
        estimate_data = row.pdf
        original = None
        car = car or saved(Document, row.snapshot["document"]).car
    ih = hashlib.sha256(invoice).hexdigest()
    eh = hashlib.sha256(estimate_data).hexdigest()
    review = pair.confirmation
    if not review:
        exists = await db.scalar(
            select(Reconciliation.id).where(
                (Reconciliation.estimate_hash == eh) | (Reconciliation.invoice_hash == ih)
            )
        )
        if exists:
            raise HTTPException(
                409, f"Document already in pair #{exists}. Open Review invoice pairs to correct it."
            )
        return {
            "estimate": quoted,
            "invoice": actual,
            "categories": guesses(actual, row),
            "car": car.model_dump() if car else None,
        }
    if original is None and review.estimate != Reviewed.model_validate(quoted):
        raise HTTPException(409, "A frozen export cannot be changed.")
    if not review.note and (
        review.invoice.model_dump(mode="json") != printed(actual)
        or review.estimate.model_dump(mode="json") != printed(quoted)
    ):
        raise HTTPException(409, "Explain the correction before confirming this pair.")
    result = comparison(review)
    indices = None
    if pair.categories is not None:
        indices = hours(pair.categories, review)
        result["categories"] = pair.categories
    # ON CONFLICT also handles two admins confirming concurrently.
    key = await db.scalar(
        insert(Reconciliation)
        .values(
            estimate_id=pair.estimate_id,
            revision=pair.revision,
            original=original,
            invoice=invoice,
            invoice_hash=ih,
            estimate_hash=eh,
            invoice_ref=review.invoice.ref.casefold(),
            review=result,
            hour_rows=indices,
            car=car.model_dump() if car else None,
        )
        .on_conflict_do_nothing()
        .returning(Reconciliation.id)
    )
    if key is None:
        raise HTTPException(409, "Document, invoice number or revision already paired.")
    return {"id": key, **result}


class Correction(Record):
    version: int = Field(ge=0)
    confirmation: Confirmation
    categories: Categories
    car: Entered = None  # left alone if it is not sent


async def reopen(db: AsyncSession, key: int, version: int, *, lock: bool) -> Reconciliation:
    row = await db.get(Reconciliation, key, with_for_update=lock)
    if row is None:
        raise HTTPException(404, "Pair not found.")
    if row.decision != version or row.approved_chain is not None:
        raise HTTPException(409, "Refresh the pair and withdraw any approval before correcting it.")
    return row


def frozen(row: Reconciliation) -> Reviewed:
    """The saved estimate. The browser sends one from an export back exactly as it got it."""
    return saved(Reviewed, row.review["estimate"])


async def reparse(db: AsyncSession, key: int, version: int) -> dict[str, Any]:
    row = await reopen(db, key, version, lock=False)

    async def parse_pdf(data: bytes, kind: str) -> dict[str, Any]:
        return (await run_in_threadpool(read, base64.b64encode(data).decode(), kind))[1]

    invoice = await parse_pdf(row.invoice, "invoice")
    export = None
    if row.estimate_id is not None:
        export = await db.get(Export, (row.estimate_id, row.revision))
    return {
        "estimate": await parse_pdf(row.original, "estimate")
        if row.original is not None
        else frozen(row).model_dump(mode="json"),
        "invoice": invoice,
        "categories": guesses(invoice, export),
        "car": row.car,
    }


async def correct(db: AsyncSession, key: int, body: Correction) -> dict[str, Any]:
    row = await reopen(db, key, body.version, lock=True)
    review = body.confirmation
    if not review.note:
        raise HTTPException(422, "Explain why you are revising this pair.")
    if row.estimate_id is not None and review.estimate != frozen(row):
        raise HTTPException(409, "A frozen export cannot be changed.")
    indices = hours(body.categories, review)
    db.add(
        AssistantEvent(
            estimate_id=row.estimate_id,
            kind="pair_revision",
            data={
                "pair": key,
                "version": row.decision,
                "review": row.review,
                "hours": row.hour_rows or [],
                "car": row.car,
            },
        )
    )
    row.decision += 1
    row.review = {**comparison(review), "categories": body.categories, "edition": row.decision}
    row.hour_rows = indices
    row.invoice_ref = review.invoice.ref.casefold()
    if "car" in body.model_fields_set:
        row.car = body.car.model_dump() if body.car else None
    try:
        await db.flush()
    except IntegrityError as exc:
        raise HTTPException(
            409, "Invoice number already paired. Check the original document."
        ) from exc
    return {"id": key, "variance": row.review["variance"], "version": row.decision}


class Lookup(Record):
    query: str = Field(default="", max_length=1400)


class DraftLookup(Lookup):
    scope: str = Field(default="", max_length=1200)
    car: Entered = None


def tokens(text: str) -> set[str]:
    return {
        word
        for word in re.findall(r"[a-z0-9]+", text.casefold())
        if len(word) >= 3
        and word not in {"and", "the", "for", "with", "from", "this", "that", "fit", "add"}
    }


def description_key(text: str) -> str:
    """Preserve dimensions, fractions, signs and thread pitches when comparing lines."""
    # Normalize only the kit label. A compact minus can indicate a negative offset.
    return re.sub(r"(?<!\S)kit-(?=[0-9])", "kit ", " ".join(text.lower().split()))


def title(line: dict[str, Any]) -> str:
    """Readable wording. Item names in words carry meaning that a part number does not."""
    item, description = str(line.get("item", "")).strip(), str(line["description"])
    if not item or part_number(line) or item.casefold() == description.casefold():
        return description
    return f"{item}: {description}"


def wording(line: dict[str, Any]) -> str:
    """Everything printed on the row, for searching."""
    return f"{line.get('item', '')} {line['description']}".strip()


def billed_work(review: dict[str, Any]) -> list[dict[str, Any]]:
    """Invoice rows that can prompt new work. A fee on another job is never evidence of scope."""
    lines: list[dict[str, Any]] = review["invoice"]["lines"]
    # Reviews saved before classifications existed have no categories.
    kinds = review.get("categories") or ["unknown"] * len(lines)
    return [line for line, kind in zip(lines, kinds, strict=True) if kind != "fee"]


def counterpart(row: dict[str, Any], quoted: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The quoted line for the same thing: by part number if both have one, else by wording."""
    code, key = part_number(row), description_key(title(row))
    if code:
        for line in quoted:
            if part_number(line) == code:
                return line
    alike = [line for line in quoted if description_key(title(line)) == key]
    unnumbered = [line for line in alike if not part_number(line)]
    # Different part numbers are different parts, whatever the wording.
    return next(iter(unnumbered if code else unnumbered + alike), None)


def unmatched(review: dict[str, Any]) -> list[str]:
    """A wording difference is a review prompt, never proof of extra scope."""
    quoted = review["estimate"]["lines"]
    wordings = {description_key(title(row)) for row in quoted}
    seen = set()
    output = []
    for row in billed_work(review):
        if counterpart(row, quoted):
            continue
        label = title(row)
        if description_key(label) in wordings:
            label += f" ({row['item'].strip()})"  # same wording, different part
        key = description_key(label)
        if key and key not in seen:
            seen.add(key)
            output.append(label)
    return output


def increases(review: dict[str, Any]) -> list[dict[str, str]]:
    """Group repeated lines, retaining punctuation that can affect part dimensions."""
    lines = review["estimate"]["lines"]

    def key(line: dict[str, Any]) -> str:
        return part_number(line) or description_key(title(line))

    def add(totals: dict[str, Decimal], line: dict[str, Any], quantity: str) -> None:
        totals[key(line)] = totals.get(key(line), Decimal(0)) + Decimal(quantity)

    names = {key(line): " ".join(title(line).casefold().split()) for line in reversed(lines)}
    quoted: dict[str, Decimal] = {}
    billed: dict[str, Decimal] = {}
    for line in lines:
        add(quoted, line, line["quantity"])
    for row in billed_work(review):
        if line := counterpart(row, lines):
            add(billed, line, row["quantity"])
    return [
        {"description": names[name], "quoted": str(quoted[name]), "billed": str(quantity)}
        for name, quantity in billed.items()
        if quantity > quoted[name]
    ]


def work_terms(text: str) -> set[str]:
    """Require work overlap for suggestions. These are search hints, never part identifiers."""
    common = {
        "install",
        "replace",
        "new",
        "work",
        "job",
        "customer",
        "supplied",
        "service",
        "check",
        "repair",
        "need",
        "needs",
        "please",
        "remove",
        "replacement",
        "all",
        "existing",
        "system",
        "upgrade",
        "fix",
    }
    words = tokens(vocabulary(text)) - common
    return {
        word[:-1]
        if len(word) > 4 and word.isalpha() and word.endswith("s") and not word.endswith("ss")
        else word
        for word in words
    }


type JobRow = tuple[int, int | None, int | None, dict[str, Any]]
SAMPLE = 50


async def records(
    db: AsyncSession, limit: int | None = None, *, exclude_chain: str | None = None
) -> list[JobRow]:
    stmt = (
        select(
            Reconciliation.id,
            Reconciliation.estimate_id,
            Reconciliation.revision,
            Reconciliation.review,
        )
        .where(Reconciliation.approved_chain.is_not(None))
        .order_by(Reconciliation.id.desc())
    )
    if exclude_chain:
        stmt = stmt.where(Reconciliation.approved_chain != exclude_chain)
    if limit is not None:
        stmt = stmt.limit(limit)
    return [
        (key, estimate, revision, review)
        for key, estimate, revision, review in await db.execute(stmt)
    ]


async def vehicles(db: AsyncSession) -> dict[int, Car]:
    """The vehicle of each approved job that has one."""
    stmt = select(Reconciliation.id, Reconciliation.car).where(
        Reconciliation.approved_chain.is_not(None), Reconciliation.car.is_not(None)
    )
    return {key: saved(Car, car) for key, car in await db.execute(stmt)}


async def past_jobs(
    db: AsyncSession, cars: Iterable[Car], texts: Iterable[str], *, exclude_chain: str | None = None
) -> PastJobs:
    """The jobs that can lend hours and prices to a quote, the newest first.

    They are the approved pairs, and the invoices from a QuickBooks file as far as they matter for
    these vehicles and texts (ADR-0045). A pair has the day of the same invoice in the file, or
    else of our own PDF. Without either it comes last.
    """
    review = Reconciliation.review
    stmt = (
        select(
            Reconciliation.invoice_ref,
            review["invoice"]["total"].astext,
            review["label"].astext,
            Reconciliation.car,
            review["invoice"]["lines"],
            review["categories"],
            Reconciliation.hour_rows,
            Export.created,
        )
        .outerjoin(
            Export,
            (Export.estimate_id == Reconciliation.estimate_id)
            & (Export.revision == Reconciliation.revision),
        )
        .where(Reconciliation.approved_chain.is_not(None))
        .order_by(Reconciliation.id.desc())
    )
    if exclude_chain:
        stmt = stmt.where(Reconciliation.approved_chain != exclude_chain)
    pairs = (await db.execute(stmt)).all()
    days = await past_invoices.days(db, [(ref, Decimal(total)) for ref, total, *_ in pairs])
    found = [
        (
            day or (created.astimezone(UTC).date() if created else date.min),
            PastJob(
                label, saved(Car, car or {}), lines, kinds or by_hand(lines, marked), not kinds
            ),
        )
        for (_, _, label, car, lines, kinds, marked, created), day in zip(pairs, days, strict=True)
    ]
    cars = [*cars]
    # A name may find a row of a pair, and the number on it a newer price in the file.
    codes = {
        code
        for _, pair in found
        if any(compare(car, pair.car) != "other" for car in cars)
        for line in pair.lines
        if (code := part_number(line))
    }
    found += await past_invoices.jobs(db, cars, [*texts], codes)
    return PastJobs(job for _, job in sorted(found, key=lambda dated: dated[0], reverse=True))


async def same_vehicle(db: AsyncSession, rows: list[JobRow], car: Car) -> list[JobRow]:
    """Filter before ranking so another vehicle cannot use up the few examples shown."""
    entered = await vehicles(db)
    return [row for row in rows if compare(car, entered.get(row[0], Car())) == "same"]


async def matches(
    db: AsyncSession,
    query: str,
    *,
    for_draft: bool = False,
    scope: str = "",
    car: Car | None = None,
    exclude_chain: str | None = None,
) -> list[dict[str, Any]]:
    rows = await records(db, exclude_chain=exclude_chain)
    if car:
        rows = await same_vehicle(db, rows, car)
    return rank(rows, query, for_draft=for_draft, scope=scope)


def rank(rows: list[JobRow], query: str, *, for_draft: bool, scope: str) -> list[dict[str, Any]]:
    limit = 50
    terms = tokens(vocabulary(query)) | tokens(query)
    work = work_terms(scope) if for_draft else set()
    if work and query.endswith(" " + scope):
        # The UI combines the vehicle and the brief. Repeating a vehicle in the
        # brief must not count as evidence of similar work.
        work -= work_terms(query.removesuffix(scope))
    if for_draft and (not terms or (scope.strip() and not work)):
        return []
    candidates = []
    for key, estimate_id, revision, review in rows:
        descriptions = [
            wording(line) for kind in ("estimate", "invoice") for line in review[kind]["lines"]
        ]
        label = tokens(vocabulary(review["label"])) | tokens(review["label"])
        description = " ".join([*descriptions, *(vocabulary(item) for item in descriptions)])
        # An unquoted invoice addition cannot establish that the original job was similar.
        overlap: set[str] = set()
        if work:
            overlap = work & work_terms(review["label"])
            for row in review["estimate"]["lines"]:
                overlap.update(work & work_terms(wording(row)))
        if work and not overlap:
            continue
        score = 2 * len(terms & label) + len(terms & tokens(description)) + 3 * len(overlap)
        if query.strip() and not score:
            continue
        candidates.append(
            (
                score,
                {
                    "id": key,
                    "edition": review.get("edition", 0),
                    "label": review["label"],
                    "estimate_id": estimate_id,
                    "revision": revision,
                    "estimate": review["estimate"]["total"],
                    "invoice": review["invoice"]["total"],
                    "variance": review["variance"],
                    "matched_terms": sorted(overlap & PHRASES.keys()),
                    "unmatched": unmatched(review) if for_draft else [],
                    "increases": increases(review) if for_draft else [],
                },
            )
        )
    ranked = [r for _, r in sorted(candidates, key=lambda item: item[0], reverse=True)]
    if for_draft:
        return draft_examples(ranked)
    return ranked[:limit]


def draft_examples(ranked: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep one source from crowding out the other among matching jobs."""
    examples = ranked[:3]
    if len({r["estimate_id"] is None for r in examples}) == 1:
        first_original = examples[0]["estimate_id"] is None
        for row in ranked[3:]:
            if (row["estimate_id"] is None) != first_original:
                examples[-1] = row
                break
    return examples


async def detail(db: AsyncSession, key: int) -> dict[str, Any]:
    review = await db.scalar(
        select(Reconciliation.review).where(
            Reconciliation.id == key, Reconciliation.approved_chain.is_not(None)
        )
    )
    if review is None:
        raise HTTPException(404, "Pair not found.")
    return dict(review)


def measure(rows: list[JobRow]) -> dict[str, int]:
    """Use only quoted text as a query. Separate revisions cannot predict each other."""
    tested = covered = hits = added = suggested = 0
    for key, estimate_id, _, review in rows:
        original = review["estimate"]
        others = [
            row
            for row in rows
            if row[0] != key
            and (
                (row[1] != estimate_id)
                if estimate_id is not None
                else (
                    row[1] is not None
                    or row[3]["estimate"]["ref"].casefold() != original["ref"].casefold()
                )
            )
        ]
        if not others:
            continue
        tested += 1
        scope = " ".join(wording(line) for line in original["lines"])
        examples = rank(others, scope, for_draft=True, scope=scope)
        covered += int(bool(examples))
        quoted = {description_key(title(line)) for line in original["lines"]}
        prompts: dict[str, None] = {}
        for example in examples:
            for description in example["unmatched"]:
                term = description_key(description)
                if term not in quoted:
                    prompts[term] = None
        # Match the draft UI's twenty-prompt limit before looking at the held-out result.
        predicted = set(list(prompts)[:20])
        actual = {description_key(item) for item in unmatched(review)}
        hits += len(predicted & actual)
        added += len(actual)
        suggested += len(predicted)
    return {
        "sample": len(rows),
        "tested": tested,
        "covered": covered,
        "matched": hits,
        "added": added,
        "suggested": suggested,
    }
