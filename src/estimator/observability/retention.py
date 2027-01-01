"""Delete the messages to the AI company once they are old enough (ADR-0051)."""

import asyncio
from contextlib import suppress
from datetime import timedelta

from sqlalchemy import delete, func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from estimator.db.models import AssistantEvent, LlmCall
from estimator.observability.logging import get_logger

log = get_logger(__name__)

_DAY = 24 * 3600


async def delete_old_messages(sessions: async_sessionmaker[AsyncSession], days: int) -> int:
    """What the chat sent, and the workspace's turns with the AI. How many rows went.

    The notes of each search stay: they hold no message, and count towards the monthly limit.
    """
    before = func.now() - timedelta(days=days)
    turns = AssistantEvent.kind == "turn", AssistantEvent.created < before
    async with sessions.begin() as db:
        calls = await db.scalars(delete(LlmCall).where(LlmCall.ts < before).returning(LlmCall.id))
        old = await db.scalars(delete(AssistantEvent).where(*turns).returning(AssistantEvent.id))
        return len(calls.all()) + len(old.all())


async def keep_deleting(
    sessions: async_sessionmaker[AsyncSession], days: int, stop: asyncio.Event
) -> None:
    """At the start, and then every day, until `stop`."""
    while not stop.is_set():
        try:
            log.info("old_ai_messages_deleted", rows=await delete_old_messages(sessions, days))
        except (SQLAlchemyError, OSError) as exc:
            log.error("old_ai_messages_not_deleted", error=type(exc).__name__)
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), _DAY)
