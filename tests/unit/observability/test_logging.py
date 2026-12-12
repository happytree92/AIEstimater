"""Crash reports never carry exception messages or frame locals (CLAUDE.md logging rule)."""

import json

import pytest

from estimator.observability.logging import configure_logging, get_logger


def test_exception_groups_and_causes_are_logged_without_messages(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging("INFO")
    log = get_logger("test")
    capsys.readouterr()
    try:
        try:
            raise KeyError("cause-message")
        except KeyError as cause:
            group = ExceptionGroup("group-message", [ValueError("member-message")])
            raise group from cause
    except ExceptionGroup:
        log.exception("crash")

    out = capsys.readouterr().out
    (record,) = [json.loads(line) for line in out.splitlines()]
    for text in ("cause-message", "group-message", "member-message"):
        assert text not in out
    types = [stack["exc_type"] for stack in record["exception"]]
    assert types == ["ExceptionGroup", "KeyError"]  # outermost first, then the cause
    member = record["exception"][0]["exceptions"][0][0]
    assert member["exc_type"] == "ValueError"
    assert "exc_value" not in member
