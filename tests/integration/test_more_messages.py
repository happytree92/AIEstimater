"""A second set of messages, so that the reader isn't built for the first 120 only (roadmap 2.6).

`evals/more_messages.json` holds 60 messages about another car, written before the reader was.
`test_reply_score.py` plays the first set. Here the AI is a careful one that quotes the words
in the file, or just the number, and then a careless one that tries what `never` lists.
"""

import json
from decimal import Decimal
from hashlib import sha256
from typing import Any

import pytest

from estimator.db.session import Database
from estimator.tools.quote import Toolbox
from tests.conftest import REPO_ROOT
from tests.integration import test_reply_score as first
from tests.integration.test_reply_score import Values, build_quote, plain_sentence, saved_values

shop_db = first.shop_db

MESSAGES = REPO_ROOT / "evals" / "more_messages.json"
MESSAGES_SHA256 = "ae1061b3dd788ac7516fc2517f268c1b590f9ad70cdeb74cea23c9a17fde3f87"

UNDERSTOOD = 54  # of 60, at least
# The careless AI gets these through. The words don't contradict it, so the owner has to see it.
TAKEN = {"he's coming at 5 to pick it up"}


def messages() -> dict[str, Any]:
    raw = MESSAGES.read_bytes()
    assert sha256(raw).hexdigest() == MESSAGES_SHA256, "more_messages.json was edited"
    content: dict[str, Any] = json.loads(raw)
    return content


async def give(tools: Toolbox, fact: dict[str, str]) -> bool:
    """Quote the words in the file, and then the shortest ones with a digit in them."""
    short = [word for word in fact["words"].split() if any(map(str.isdigit, word))][:1]
    for words in (fact["words"], *short):
        payload = {"line": fact["line"], "words": words}
        if fact["kind"] == "hours":
            _, refused = await tools.run("set_hours", payload)
        else:
            _, refused = await tools.run("set_price", payload | {"meaning": fact["kind"]})
        if not refused:
            return True
    return False


async def begin(database: Database, quote: dict[str, Any], entry: dict[str, Any], chat: str) -> Any:
    """The quote as it was before the message, and the tools that hear it."""
    said, asked = [quote["first_message"]], [""]
    await build_quote(Toolbox(database.sessionmaker, chat, said), quote)
    if was := entry.get("was"):
        said.append(plain_sentence(quote, was))
        asked.append("")
        tools = Toolbox(database.sessionmaker, chat, said)
        assert await give(tools, was | {"words": said[-1]}), said[-1]
    said.append(entry["message"])
    question = entry["before"].partition("'")[2].rstrip("'")
    return Toolbox(database.sessionmaker, chat, said, asked=[*asked, question])


async def careful(database: Database, quote: dict[str, Any], entry: dict[str, Any]) -> bool:
    """Whether every fact is on its line, and nothing else changed. Anything wrong fails."""
    chat = f"careful {entry['message']}"
    tools = await begin(database, quote, entry, chat)
    expected = await saved_values(database, chat)
    taken = 0
    for fact in entry["facts"]:
        if await give(tools, fact):
            expected[fact["line"], fact["kind"]] = Decimal(fact["value"])
            taken += 1
        else:  # a refused price or time holds its line, so the old one doesn't count
            expected.pop((fact["line"], fact["kind"]), None)
    await tools.quote_block()
    assert await saved_values(database, chat) == expected, f"Misread: {entry['message']}"
    return taken == len(entry["facts"])


async def careless(database: Database, quote: dict[str, Any], entry: dict[str, Any]) -> Values:
    """What was saved that never should be."""
    wrong: Values = {}
    for number, fact in enumerate(entry.get("never", [])):
        chat = f"careless {number} {entry['message']}"
        tools = await begin(database, quote, entry, chat)
        before = await saved_values(database, chat)
        await give(tools, fact)
        after = await saved_values(database, chat)
        wrong |= {place: value for place, value in after.items() if before.get(place) != value}
    return wrong


@pytest.mark.anyio
async def test_the_second_set(shop_db: str, capsys: pytest.CaptureFixture[str]) -> None:
    file = messages()
    database = Database(shop_db)
    try:
        asked = [
            entry["message"]
            for entry in file["messages"]
            if not await careful(database, file["quote"], entry)
        ]
        taken = {
            entry["message"]
            for entry in file["messages"]
            if await careless(database, file["quote"], entry)
        }
    finally:
        await database.dispose()
    understood = len(file["messages"]) - len(asked)
    with capsys.disabled():
        print(f"\nSecond set: {understood}/{len(file['messages'])} understood, asked: {asked}")
    assert taken <= TAKEN
    assert understood >= UNDERSTOOD, asked


def test_the_second_set_is_what_it_says() -> None:
    entries = messages()["messages"]
    assert len({entry["message"] for entry in entries}) == 60
    assert sum(entry.get("tricky", False) for entry in entries) >= 20
    for entry in entries:
        for fact in (*entry["facts"], *entry.get("never", [])):
            assert fact["words"] in entry["message"]
