"""The customer's PDF: write a new one, and a private link to one for the chat (ADR-0052).

A link names one PDF and ends after a day. It is signed, so nobody can make one or change it, and
nothing about it is stored. Whoever has it can open that PDF, and nothing else.
"""

import base64
import hashlib
import hmac
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from estimator.db.models import AssistantEvent, Estimate, Export
from estimator.engine.preview import Preview
from estimator.workspace.documents import Document, Preferences
from estimator.workspace.pdf import render, valid_until

LINK_SECONDS = 24 * 3600
PDF_PATH = "/workspace/pdf/"
_TOKEN = re.compile(r"(\d{1,10})-(\d{1,10})-(\d{1,12})-([A-Za-z0-9_-]{43})")


@dataclass(frozen=True)
class Links:
    """Makes and reads the links. `base` is where the owner's browser finds the workspace."""

    secret: SecretStr
    base: str

    def _sign(self, number: int, revision: int, ends: int) -> str:
        # A key of its own, so that a link says nothing about the service key.
        key = hmac.digest(self.secret.get_secret_value().encode(), b"quote-pdf-link-1", "sha256")
        signed = hmac.digest(key, f"{number}-{revision}-{ends}".encode(), hashlib.sha256)
        return base64.urlsafe_b64encode(signed).decode().rstrip("=")

    def to(self, number: int, revision: int, now: float) -> str:
        ends = int(now) + LINK_SECONDS
        token = f"{number}-{revision}-{ends}-{self._sign(number, revision, ends)}"
        return f"{self.base}{PDF_PATH}{token}"

    def read(self, token: str, now: float) -> tuple[int, int] | None:
        """The quote and the revision, or None for a link that is wrong or has ended."""
        found = _TOKEN.fullmatch(token)
        if found is None:
            return None
        number, revision, ends = map(int, found.groups()[:3])
        if not hmac.compare_digest(self._sign(number, revision, ends), found[4]) or ends <= now:
            return None
        return number, revision


def _about(shop: Preferences, day: date) -> dict[str, Any]:
    """What the PDF takes from the settings and the day."""
    until = valid_until(day, shop)
    return {
        "business": shop.business,
        "contact": shop.contact,
        "date": day.isoformat(),
        "valid_until": until.isoformat() if until else None,
        "terms": shop.terms,
        "show_codes": shop.show_codes,
        # Not the picture itself, which would be saved with each PDF.
        "logo": hashlib.sha256(shop.logo.encode()).hexdigest() if shop.logo else None,
    }


async def write_pdf(
    db: AsyncSession, record: Estimate, doc: Document, result: Preview, shop: Preferences
) -> tuple[int, bytes]:
    """Save the next revision. The caller holds the row of the quote."""
    revision = record.revision + 1
    # Export and chat completion serialize on the draft row.
    event = AssistantEvent
    last_turn = await db.scalar(
        select(func.max(event.id)).where(event.estimate_id == record.id, event.kind == "turn")
    )
    day = datetime.now(UTC).date()
    pdf = await run_in_threadpool(render, record.id, revision, day, doc, result, shop)
    snapshot = {
        "last_turn": last_turn or 0,
        "document": record.document,
        "decisions": record.build or {},
        "pricing": result.model_dump(mode="json"),
    }
    db.add(
        Export(
            estimate_id=record.id, revision=revision, pdf=pdf, snapshot=snapshot | _about(shop, day)
        )
    )
    record.revision = revision
    return revision, pdf


async def current_pdf(db: AsyncSession, record: Estimate, doc: Document, shop: Preferences) -> int:
    """The revision that shows the quote as it is now. A new one only if something changed.

    Raises ValueError, in words for the owner, if the quote can't go to a customer yet.
    """
    result = doc.for_customer()
    newest = await db.scalar(
        select(Export.snapshot).where(
            Export.estimate_id == record.id, Export.revision == record.revision
        )
    )
    about = _about(shop, datetime.now(UTC).date()) | {"document": record.document}
    if newest is not None and {key: newest.get(key) for key in about} == about:
        return record.revision
    return (await write_pdf(db, record, doc, result, shop))[0]
