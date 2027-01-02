"""The shop's saved settings, and how much the chat looked up on the web this month."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from estimator.db.models import AssistantEvent as Event
from estimator.db.models import LlmCall, Shop
from estimator.workspace.documents import Preferences, saved


async def preferences(db: AsyncSession) -> Preferences:
    row = await db.get(Shop, 1)
    return (
        saved(Preferences, row.preferences | (row.assistant or {}) | (row.pricing or {}))
        if row
        else Preferences()
    )


def may_look_up(prefs: Preferences) -> bool:
    """Whether the chat may search the web, if there is an OpenAI key. It searches there only."""
    return prefs.provider in ("auto", "openai")


def _month() -> datetime:
    return datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def used(db: AsyncSession) -> int:
    """The web look-ups of this month, for the limit in Administration."""
    return (
        await db.scalar(
            select(func.count(Event.id)).where(Event.kind == "attempt", Event.created >= _month())
        )
        or 0
    )


async def usage(db: AsyncSession) -> dict[str, Any]:
    """What Administration shows beside the limit, and the last versions of the checklist."""
    tokens = func.coalesce(LlmCall.input_tokens, 0) + func.coalesce(LlmCall.output_tokens, 0)
    sent = select(func.sum(tokens)).where(LlmCall.ts >= _month(), LlmCall.purpose == "draft")
    before = select(Event).where(Event.kind == "instructions").order_by(Event.id.desc()).limit(10)
    return {
        "used": await used(db),
        "tokens": await db.scalar(sent) or 0,
        "history": [
            {"saved": row.created, "knowledge": row.data.get("knowledge", "")}
            for row in await db.scalars(before)
        ],
    }
