"""The SQL recorder must never raise into the request path."""

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from estimator.observability.llm_calls import (
    CallPurpose,
    CallStatus,
    LlmCallRecord,
    SqlLlmCallRecorder,
)
from estimator.observability.logging import configure_logging


def sample_record() -> LlmCallRecord:
    return LlmCallRecord(
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        purpose=CallPurpose.CHAT,
        request_id="req-1",
        profile_id="demo",
        profile_version=1,
        profile_hash="0" * 64,
        model_id="claude-haiku-5-5",
        stream=False,
        status=CallStatus.OK,
        latency_ms=12,
        request={"messages": [{"role": "user", "content": "synthetic prompt"}]},
    )


@pytest.mark.anyio
async def test_unreachable_database_is_logged_not_raised(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO")
    engine = create_async_engine(
        "postgresql+psycopg://test@127.0.0.1:1/none", connect_args={"connect_timeout": 1}
    )
    recorder = SqlLlmCallRecorder(async_sessionmaker(engine))

    await recorder.record(sample_record())
    await engine.dispose()

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    failures = [line for line in lines if line["event"] == "llm_call_record_failed"]
    assert len(failures) == 1
    assert failures[0]["request_id"] == "req-1"
    assert "synthetic prompt" not in json.dumps(lines), "bodies must never be logged"
