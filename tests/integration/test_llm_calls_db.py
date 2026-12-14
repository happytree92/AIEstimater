"""The SQL recorder, the database readiness checks and /readyz against PostgreSQL."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from estimator.api.app import create_app
from estimator.db import migrate
from estimator.db.models import LlmCall
from estimator.db.session import Database
from estimator.observability.llm_calls import (
    CallPurpose,
    CallStatus,
    LlmCallRecord,
    SqlLlmCallRecorder,
)
from tests.conftest import make_settings


def synthetic_call(started: datetime) -> LlmCallRecord:
    return LlmCallRecord(
        started_at=started,
        purpose=CallPurpose.CHAT,
        request_id="req-123",
        profile_id="estimator",
        profile_version=3,
        profile_hash="a" * 64,
        model_id="claude-sonnet-5-5",
        served_model="claude-sonnet-5-5",
        stream=True,
        status=CallStatus.OK,
        stop_reason="end_turn",
        latency_ms=850,
        ttft_ms=120,
        input_tokens=10,
        output_tokens=20,
        user_ref="user-1",
        conversation_ref="chat-1",
        request={"messages": [{"role": "user", "content": "synthetic"}]},
        response={"text": "synthetic answer"},
    )


@pytest.mark.anyio
async def test_recorder_writes_a_row(fresh_db: str) -> None:
    database = Database(fresh_db)
    started = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    call = synthetic_call(started)
    await SqlLlmCallRecorder(database.sessionmaker).record(call)

    async with database.sessionmaker() as session:
        row = (await session.execute(select(LlmCall))).scalar_one()
    await database.dispose()

    assert row.ts == started
    assert (row.profile_id, row.profile_version, row.profile_hash) == ("estimator", 3, "a" * 64)
    assert (row.status, row.stop_reason, row.stream) == ("ok", "end_turn", True)
    assert (row.input_tokens, row.output_tokens, row.ttft_ms) == (10, 20, 120)
    assert row.request["messages"][0]["content"] == "synthetic"
    assert row.response == {"text": "synthetic answer"}
    assert row.est_cost is None


@pytest.mark.anyio
async def test_est_cost_keeps_decimal_precision(fresh_db: str) -> None:
    database = Database(fresh_db)
    await SqlLlmCallRecorder(database.sessionmaker).record(
        synthetic_call(datetime(2026, 12, 11, 12, 0, tzinfo=UTC))
    )
    async with database.sessionmaker() as session:
        row = (await session.execute(select(LlmCall))).scalar_one()
        row.est_cost = Decimal("0.000123")
        await session.commit()
    async with database.sessionmaker() as session:
        stored = (await session.execute(select(LlmCall.est_cost))).scalar_one()
    await database.dispose()

    assert isinstance(stored, Decimal)
    assert stored == Decimal("0.000123")


@pytest.mark.anyio
async def test_readiness_checks(fresh_db: str) -> None:
    database = Database(fresh_db)
    assert await database.check_reachable() is None
    assert await database.check_migrations() is None

    async with database.engine.begin() as connection:
        await connection.execute(text("UPDATE alembic_version SET version_num = 'ffff9999'"))
    assert await database.check_migrations() is None, "a newer schema (rollback) is ready"

    async with database.engine.begin() as connection:  # back to a real revision
        await connection.execute(text("UPDATE alembic_version SET version_num = '0002'"))
    migrate.downgrade(fresh_db, "base")
    assert await database.check_migrations() == "not migrated (expected 0002)"
    await database.dispose()

    unreachable = Database("postgresql+psycopg://test@127.0.0.1:1/none")
    assert await unreachable.check_reachable() == "unreachable"
    assert (await unreachable.check_migrations() or "").startswith("unknown")
    await unreachable.dispose()


def test_readyz_with_real_database(fresh_db: str) -> None:
    with TestClient(create_app(make_settings(database_url=fresh_db))) as client:
        response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json()["checks"] == {"profiles": "ok", "database": "ok", "migrations": "ok"}
