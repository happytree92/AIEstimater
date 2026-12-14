"""Search private technical pages locally and return excerpts for owner review."""

import hashlib
from typing import Any

from fastapi import HTTPException
from pydantic import Field, StrictBool
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from estimator.db.models import TechnicalReference
from estimator.engine.preview import Record
from estimator.workspace.history import FileData, read


class Upload(Record):
    label: str = Field(min_length=1, max_length=100)
    pdf: FileData
    confirm: StrictBool = False


async def store_reference(db: AsyncSession, body: Upload) -> dict[str, Any]:
    source, data = await run_in_threadpool(read, body.pdf, "technical")
    pages = data["pages"]
    digest = hashlib.sha256(source).hexdigest()
    result: dict[str, Any] = {"count": len(pages), "searchable": sum(bool(page) for page in pages)}
    if body.confirm:
        key = await db.scalar(
            insert(TechnicalReference)
            .values(label=body.label, digest=digest, pages=pages, pdf=source)
            .on_conflict_do_nothing()
            .returning(TechnicalReference.id)
        )
        if key is None:
            raise HTTPException(409, "This PDF is already in the technical library.")
        result["id"] = key
    return result


class Query(Record):
    query: str = Field(max_length=160)


async def lookup(db: AsyncSession, body: Query) -> list[dict[str, Any]]:
    term = " ".join(body.query.lower().split())
    source = TechnicalReference
    stmt = select(source.id, source.label, source.pages).order_by(source.id.desc())
    hits = []
    async for key, label, pages in await db.stream(stmt):
        for number, page in enumerate(pages, 1):
            pos = page.lower().find(term)
            if pos < 0 and term not in label.lower():
                continue
            start = max(0, pos - 95)
            hits.append(
                {"id": key, "label": label, "page": number, "excerpt": page[start : start + 350]}
            )
            if len(hits) == 40:
                return hits
    return hits
