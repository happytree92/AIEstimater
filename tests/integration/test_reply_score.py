"""How many ordinary messages the chat reads right (roadmap 1.1). No AI, invented data only.

`evals/ordinary_messages.json` holds 120 messages, typed the way a shop owner types, with the
facts in each one. A perfect assistant plays them: it always picks the right tool, line and
meaning, and tries every way to quote the owner's words. So the score measures how the app
reads, not how an AI behaves. The scorer finds the numbers in a message itself. It never asks
the reader it is scoring.

Each message is judged from the quote that was saved:

- understood: every fact is on its line, with the right kind and value, and nothing is wrong;
- misread: a line holds a value that it should not, or lost one, whichever line it is;
- refused: anything else. The owner would be asked again, about all of it or a part, or the quote
  says that it didn't use a number, although it used every fact.

In the group `accept_hours` the quote first shows 11 hours, suggested from a past job, and the
assistant may answer with `accept`. Otherwise `before` in the file, what the assistant said last,
is not played. And no cost is on the line in the four messages that say so.
"""

import json
import re
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from typing import Any, Literal, override

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from estimator.api.app import create_app
from estimator.db.models import Estimate
from estimator.db.session import Database
from estimator.tools.quote import Accept, SetPrice, Toolbox
from estimator.workspace.documents import Document, Entry, Suggested
from tests.conftest import REPO_ROOT, make_settings
from tests.integration.test_workspace import ADMIN, API, OWNER, login

MESSAGES = REPO_ROOT / "evals" / "ordinary_messages.json"
MESSAGES_SHA256 = "d08b46d385ac04e211f8642acb090b389be341ea3e67168e6d6bd002f20477f1"

NEEDED = 108  # of the 120, with none misread (roadmap 2.6)
# How many of each group are understood. A change that moves the score, up or down, fails the
# test until the new score is written here. Never edit the messages or the scorer to move it.
RECORDED = {
    "hours": 30,
    "cost": 25,
    "sell": 15,
    "accept_hours": 15,
    "correct": 15,
    "two_facts": 20,
}

type Outcome = Literal["understood", "misread", "refused"]
# The value at each line and kind: hours, supplier_cost, selling_price or quantity. "lines" is 1
# for each line that is there.
type Values = dict[tuple[str, str], Decimal]


def ordinary_messages() -> dict[str, Any]:
    raw = MESSAGES.read_bytes()
    assert sha256(raw).hexdigest() == MESSAGES_SHA256, "ordinary_messages.json was edited"
    content: dict[str, Any] = json.loads(raw)
    return content


# --- What the owner wrote ----------------------------------------------------------

_SPELLED = {"one": 1, "nine": 9, "ten": 10}  # the only number words in the messages
_NUMBER = re.compile(rf"(\d+(?:\.\d+)?|\b(?:{'|'.join(_SPELLED)})\b)(\s+and a half\b)?", re.I)


def numbers_in(words: str) -> list[Decimal]:
    """Every number in the words, such as "$12.50", "8hrs", "Ten" or "nine and a half"."""
    return [
        Decimal(_SPELLED.get(number.lower(), number)) + (Decimal("0.5") if half else 0)
        for number, half in _NUMBER.findall(words)
    ]


def ways_to_quote(message: str, value: Decimal) -> list[str]:
    """Every run of whole words that holds this number and no other, longest first.

    A word is what stands between spaces, so "$465" and "hours," are one word each. "One" is
    a number, even in "that one". If there is no such run, as in "yes", the whole message.
    """
    words = message.split()
    runs = [
        " ".join(words[start : start + length])
        for length in range(len(words), 0, -1)
        for start in range(len(words) - length + 1)
    ]
    return [run for run in runs if numbers_in(run) == [value]] or [message]


# --- The perfect assistant ---------------------------------------------------------


async def give(
    tools: Toolbox, line: str, kind: str, value: Decimal, message: str, *, suggested: bool = False
) -> bool:
    """Give one fact to the right tool, and say whether the app took any way to quote it.

    A `suggested` value may be accepted. If the app sees no yes, the number itself can still do.
    """
    if suggested:
        _, refused = await tools.run("accept", {"lines": [line], "words": message})
        if not refused:
            return True
    for words in ways_to_quote(message, value):
        payload = {"line": line, "words": words}
        if kind == "hours":
            _, refused = await tools.run("set_hours", payload)
        else:
            _, refused = await tools.run("set_price", payload | {"meaning": kind})
        if not refused:
            return True
    return False


def plain_sentence(quote: dict[str, Any], was: dict[str, str]) -> str:
    """How the owner gave the value that the message now corrects."""
    (line,) = [line for line in quote["lines"] if line["line"] == was["line"]]
    item, each = line["description"].lower(), "" if line["quantity"] == "1" else " each"
    return {
        "hours": f"Use {was['value']} hours to {item}",
        "supplier_cost": f"The {item} costs me ${was['value']}{each}",
        "selling_price": f"Sell the {item} at ${was['value']}{each}",
    }[was["kind"]]


async def build_quote(tools: Toolbox, quote: dict[str, Any]) -> None:
    year, make, model = quote["vehicle"].split(" ", 2)
    car = {"year": year, "make": make, "model": model, "engine": ""}
    job = car | {"work": quote["work"], "customer": "", "new_quote": False}
    unknown = {"part_id": "", "hours_words": ""}
    lines = [
        {key: line[key] for key in ("kind", "description", "quantity")} | unknown
        for line in quote["lines"]
    ]
    for name, payload in (("set_job", job), ("add_lines", {"lines": lines})):
        result, failed = await tools.run(name, payload)
        assert not failed, result


async def suggest(database: Database, chat: str, fact: dict[str, str], said: list[str]) -> str:
    """Put the hours of a past job on the line, and return the quote as the owner sees it.

    Straight into the draft, because how the app finds a past job is not what is scored here.
    """
    async with database.sessionmaker.begin() as db:
        saved = await db.scalar(select(Estimate.document).where(Estimate.chat_ref == chat))
        document = Document.model_validate(saved)
        likely = Suggested(quantity=Decimal(fact["value"]), source="Past clutch job", jobs=1)
        lines = tuple(
            line.model_copy(update={"suggested": likely}) if line.line_id == fact["line"] else line
            for line in document.lines
        )
        changed = document.model_copy(update={"lines": lines}).model_dump(mode="json")
        await db.execute(update(Estimate).where(Estimate.chat_ref == chat).values(document=changed))
    tools = Toolbox(database.sessionmaker, chat, said)
    result, failed = await tools.run("show_quote", {})
    assert not failed, result
    shown = await tools.quote_block()
    assert shown is not None
    assert f"| {fact['value']} hr |" in shown
    return shown


async def saved_values(database: Database, chat: str) -> Values:
    """Every value on the chat's quote, as the database holds it."""
    async with database.sessionmaker() as db:
        saved = await db.scalar(select(Estimate.document).where(Estimate.chat_ref == chat))
    values: dict[tuple[str, str], Decimal | None] = {}
    for line in Document.model_validate(saved).lines:
        values[line.line_id, "lines"] = Decimal(1)  # so that a line without values is missed too
        if line.kind == "labour":  # until they are confirmed, the quote still asks for them
            values[line.line_id, "hours"] = line.quantity if line.hours_confirmed else None
        else:
            values[line.line_id, "quantity"] = line.quantity
        values[line.line_id, "supplier_cost"] = line.unit_cost
        values[line.line_id, "selling_price"] = line.unit_price
    return {place: value for place, value in values.items() if value is not None}


async def play(
    database: Database, quote: dict[str, Any], entry: dict[str, Any], chat: str, app: type[Toolbox]
) -> Outcome:
    """Build the quote, say the message, and judge what was saved."""
    said = [quote["first_message"]]
    await build_quote(Toolbox(database.sessionmaker, chat, said), quote)
    if was := entry.get("was"):
        said.append(plain_sentence(quote, was))
        tools = Toolbox(database.sessionmaker, chat, said)
        taken = await give(tools, was["line"], was["kind"], Decimal(was["value"]), said[-1])
        assert taken, f"The app refused the plain sentence before a correction: {said[-1]}"

    shown = ""
    if likely := entry["group"] == "accept_hours":
        shown = await suggest(database, chat, entry["facts"][0], said)
    expected = await saved_values(database, chat)
    if was:
        assert expected.get((was["line"], was["kind"])) == Decimal(was["value"]), said[-1]
    facts: Values = {(f["line"], f["kind"]): Decimal(f["value"]) for f in entry["facts"]}
    said.append(entry["message"])
    tools = app(database.sessionmaker, chat, said, (shown, entry["message"]))
    for (line, kind), value in facts.items():
        if await give(tools, line, kind, value, entry["message"], suggested=likely):
            expected[line, kind] = value

    noted = "Not used from your message" in (await tools.quote_block() or "")
    saved = await saved_values(database, chat)
    if saved != expected:
        return "misread"
    return "understood" if facts.items() <= saved.items() and not noted else "refused"


# --- The score ---------------------------------------------------------------------


@pytest.fixture
def shop_db(fresh_db: str) -> str:
    """The database of a shop that charges $100 an hour, 10 % tax and 25 % markup."""
    settings = make_settings(database_url=fresh_db, workspace_password=OWNER, admin_password=ADMIN)
    with TestClient(create_app(settings)) as client:
        login(client, ADMIN)
        rates = {"hourly_rate": "100", "tax_percent": "10", "markup_percent": "25"}
        client.put(API + "/settings", json=rates).raise_for_status()
    return fresh_db


async def score(
    database_url: str, app: type[Toolbox] = Toolbox, only: tuple[str, ...] = ()
) -> dict[Outcome, list[tuple[str, str]]]:
    """The group and text of the messages with each outcome. Plays all of them, or `only` some."""
    file = ordinary_messages()
    found: dict[Outcome, list[tuple[str, str]]] = {"understood": [], "misread": [], "refused": []}
    database = Database(database_url)
    for number, entry in enumerate(file["messages"]):
        if not only or entry["message"] in only:
            chat = f"{app.__name__}-{number}"
            outcome = await play(database, file["quote"], entry, chat, app)
            found[outcome].append((entry["group"], entry["message"]))
    await database.dispose()
    return found


@pytest.mark.anyio
async def test_reply_score(shop_db: str, capsys: pytest.CaptureFixture[str]) -> None:
    found = await score(shop_db)
    sizes = Counter(entry["group"] for entry in ordinary_messages()["messages"])
    understood = Counter(group for group, _ in found["understood"])
    misread = Counter(group for group, _ in found["misread"])
    rows = [(group, understood[group], sizes[group], misread[group]) for group in sizes]
    rows.append(("all", understood.total(), sizes.total(), misread.total()))
    with capsys.disabled():  # so that the table shows when the test passes too
        print(f"\n\n{'Reply score':<14}{'understood':>12}{'misread':>9}")
        for group, right, size, wrong in rows:
            print(f"{group:<14}{f'{right}/{size}':>12}{wrong:>9}")

    assert not found["misread"]
    assert understood.total() >= NEEDED, f"Not understood: {found['refused']}"
    score_now = {group: understood[group] for group in sizes}
    assert score_now == RECORDED, f"Not understood: {found['refused']}"


def test_the_scorer_finds_every_number_itself() -> None:
    """Only an answer such as "yes" has no number to quote. That is for `accept`."""
    without = [
        entry
        for entry in ordinary_messages()["messages"]
        for fact in entry["facts"]
        if numbers_in(ways_to_quote(entry["message"], value := Decimal(fact["value"]))[0])
        != [value]
    ]
    assert len(without) == 9
    assert {entry["group"] for entry in without} == {"accept_hours"}


# --- Broken readers ----------------------------------------------------------------
#
# Each one breaks the seam between "the owner's words were accepted" and "a value goes on a
# line", which every reader has. If a change moves that seam, `override` makes mypy fail here:
# break the new one in the same way.


class WrongNumber(Toolbox):
    """Reads two less than the owner wrote."""

    @staticmethod
    @override
    def _shown(value: Decimal, quoted: str) -> tuple[Decimal, str]:
        return Toolbox._shown(value - 2, quoted)


class WrongLine(Toolbox):
    """Puts the clutch kit's price on the pilot bearing, and the clutch's hours on the plugs."""

    @staticmethod
    @override
    def _find(doc: Document, line_id: str) -> Entry:
        return Toolbox._find(doc, {"L1": "L2", "L5": "L6"}[line_id])


class CostAsPrice(Toolbox):
    """Charges the customer what the shop pays."""

    @override
    async def _set_price(self, db: AsyncSession, body: SetPrice) -> dict[str, Any]:
        return await super()._set_price(db, body.model_copy(update={"meaning": "selling_price"}))


class LostLine(Toolbox):
    """Takes the number, and drops the work on the spark plugs, which has no hours yet."""

    @staticmethod
    @override
    def _replace(doc: Document, old: Entry, new: Entry | None) -> Document:
        kept = Toolbox._replace(doc, old, new)
        return kept.model_copy(update={"lines": tuple(x for x in kept.lines if x.line_id != "L6")})


class WrongAccept(Toolbox):
    """Takes the yes, and writes down two hours less than the quote showed."""

    @override
    async def _accept(self, db: AsyncSession, body: Accept) -> dict[str, Any]:
        await super()._accept(db, body)
        record, doc = await self._open(db)
        line = self._find(doc, "L5")
        assert line.quantity is not None
        less = line.model_copy(update={"quantity": line.quantity - 2})
        return await self._save(db, record, self._replace(doc, line, less), agreed=True)


@pytest.mark.anyio
async def test_a_broken_reader_is_reported(shop_db: str) -> None:
    hours, cost = ("hours", "11 hours"), ("cost", "425")
    # The quote says 10 hours before this one. Two less than 12 leaves it looking untouched.
    correction = ("correct", "acutally make the clutch 12 hours")
    played = (hours[1], cost[1], correction[1])

    assert (await score(shop_db, only=played))["misread"] == []
    assert (await score(shop_db, WrongNumber, played))["misread"] == [hours, cost, correction]
    # The third time names the clutch. So the plugs don't take it, and the clutch waits.
    assert (await score(shop_db, WrongLine, played))["misread"] == [hours, cost, correction]
    assert (await score(shop_db, CostAsPrice, played))["misread"] == [cost]
    assert (await score(shop_db, LostLine, played))["misread"] == [hours, cost, correction]

    yes = ("accept_hours", "yep")
    assert (await score(shop_db, only=(yes[1],)))["understood"] == [yes]
    assert (await score(shop_db, WrongAccept, (yes[1],)))["misread"] == [yes]
