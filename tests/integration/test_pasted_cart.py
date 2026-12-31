"""Whole chats with a pasted cart: nothing private leaves the app (ADR-0049). Invented data only.

The supplier's page is a function here. Nothing is opened. Every request to the AI, every table of
the database and every log line at DEBUG is searched for what the cart holds.
"""

import json
import logging
import re
from collections.abc import Iterator
from dataclasses import replace
from io import StringIO

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from estimator.api.app import create_app
from estimator.api.services import build_services
from estimator.ingest.cart import DOES_NOT_ADD_UP, CartError
from estimator.ingest.cart_page import DID_NOT_OPEN
from estimator.orchestrator import pasted
from estimator.orchestrator.cart_marks import LINK_NOTE
from estimator.orchestrator.llm import ProviderError, ProviderErrorKind
from tests.cart_pages import LINK, Item, Page, cart, copied, html
from tests.conftest import REPO_ROOT, MemoryRecorder, auth_headers, make_settings
from tests.integration.test_quote_chat import Script, Shop, add, job, new, noting
from tests.integration.test_workspace import ADMIN, API, OWNER, login

ID = "0123456789abcdef" * 2
SITE = f"https://www.rockauto.com/en/cart/?cartid={ID}"
CART = replace(cart(6, cores=True), vehicles=("2015 FORD MUSTANG GT 5.0L V8",))
CAR = "2015 Mustang GT"
OWN = "Jane Demo, 1 Sample Street, jane at demo"
PAGE = html(CART).replace("Copyright", OWN)
TABLE = copied(CART, table=True) + f"\n\n{OWN}"
PLAIN = copied(CART, table=False) + f"\n{OWN}"
WRONG = PLAIN.replace(CART.sum(), "1.23")
FILE = '### Task:\n<context>\n<source id="1" name="cart.txt">' + PLAIN + "</source>\n</context>\n"


def private() -> set[str]:
    """Everything in the cart that must stay in the app, with and without the commas."""
    amounts = {CART.sum()}
    for item in CART.items:
        amounts |= {item.price, item.core, CART.total_of(item)}
    amounts -= {"0.00"}
    assert len(amounts) > 12
    plain = {amount.replace(",", "") for amount in amounts}
    others = {ID, ID.upper(), ID[:20], ID[20:], "cartid", LINK, "Jane", "Sample Street", "at demo"}
    return amounts | plain | others


def found_in(where: str) -> list[str]:
    """What of the cart stands in a text. A longer number that only holds an amount isn't one."""
    return [
        secret
        for secret in sorted(private())
        if re.search(rf"(?<![\d.,]){re.escape(secret)}(?!\d)", where)
    ]


class Site:
    """Stands in for the supplier's site and keeps what was asked for."""

    def __init__(self) -> None:
        self.opened: list[str] = []
        self.answer: str | Exception = PAGE

    async def __call__(self, cart_id: str) -> str:
        self.opened.append(cart_id)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class Watched(Shop):
    """The chat with everything that leaves it."""

    site: Site
    log: StringIO
    quote: str

    def database_text(self, *, quotes: bool) -> str:
        """Every row of the table of quotes, or of every other table."""
        engine = create_engine(self.database)
        rows: list[str] = []
        with engine.connect() as connection:
            for table in inspect(engine).get_table_names():
                if (table == "estimates") is not quotes:
                    continue
                query = f'SELECT row_to_json(t)::text FROM "{table}" t'  # noqa: S608  # our tables
                rows += [str(row[0]) for row in connection.execute(text(query))]
        engine.dispose()
        return "\n".join(rows)

    def nothing_left(self) -> None:
        logged = self.log.getvalue()
        requests = "\n".join(
            json.dumps([request.system, request.messages, request.provider_params()], default=str)
            for request in self.script.requests
        )
        rows, quotes = self.database_text(quotes=False), self.database_text(quotes=True)
        assert "chat_quote" in logged
        assert "Pads" in requests, "the search looks at the real requests"
        assert "Pads" in quotes
        for name, where in (("requests", requests), ("database", rows), ("log", logged)):
            assert found_in(where) == [], name
        # A quote holds what its parts cost, and nothing else of the cart.
        kept = [one for one in found_in(quotes) if not re.fullmatch(r"[\d.,]+", one)]
        assert kept == []

    def paste(self, message: str, *, stream: bool = False, chat: str | None = "chat-1") -> str:
        """A message that the app answers itself, without an AI call. Gives its own words."""
        before = len(self.script.requests)
        reply = self.say(message, stream=stream, chat=chat)
        assert len(self.script.requests) == before
        words, _, quote = reply.partition("\n\n### Quote")
        assert found_in(words) == []
        assert "$" not in words
        assert bool(quote) == words.startswith(pasted.READ)
        self.quote = quote
        return words

    def pdf_status(self) -> int:
        generation = self.client.get(API + "/estimates/1").json()["generation"]
        made = self.client.post(API + "/estimates/1/export", json={"generation": generation})
        return made.status_code

    def background(self) -> None:
        """The title, tags and suggested replies that Open WebUI asks for after each reply."""
        said = "\n".join(f"{turn['role'].upper()}: {turn['content']}" for turn in self.history)
        for task in ("title", "tags", "follow-ups"):
            path = REPO_ROOT / "tests" / "contract" / "fixtures" / f"task-{task}.json"
            recorded = json.loads(path.read_text())
            request = recorded["body"]["messages"][-1]["content"]
            begin, end = request.index("<chat_history>"), request.index("</chat_history>")
            request = f"{request[:begin]}<chat_history>\n{said}\n{request[end:]}"
            body = recorded["body"] | {"messages": [{"role": "user", "content": request}]}
            self.script.steps = ["{}"]
            response = self.client.post(recorded["path"], json=body, headers=auth_headers())
            assert response.status_code == 200, response.text
            assert not self.script.steps


def _chat(url: str, *, links: bool) -> Iterator[Watched]:
    settings = make_settings(
        database_url=url,
        workspace_password=OWNER,
        admin_password=ADMIN,
        log_level="DEBUG",
        open_cart_links=links,
    )
    services = build_services(settings)
    script, site = Script(), Site()
    services.llm = script
    assert (services.open_cart is not None) is links
    if links:
        services.open_cart = site
    app, log = create_app(settings, services), StringIO()
    (handler,) = [one for one in logging.getLogger().handlers if type(one) is logging.StreamHandler]
    handler.setStream(log)
    with TestClient(app, raise_server_exceptions=False) as client:
        login(client, ADMIN)
        rates = {"hourly_rate": "100", "tax_percent": "10", "markup_percent": "25"}
        client.put(API + "/settings", json=rates).raise_for_status()
        shop = Watched(client, script, MemoryRecorder())
        shop.database, shop.site, shop.log = url, site, log
        shop.say(
            "Pads on a 2015 Mustang GT, they cost me $40",
            [job(work="Pads"), add(new("part", "Pads"))],
            [("set_price", {"line": "L1", "words": "$40", "meaning": "supplier_cost"})],
            "Added.",
        )
        yield shop


@pytest.fixture
def chat(fresh_db: str) -> Iterator[Watched]:
    yield from _chat(fresh_db, links=True)


@pytest.fixture
def without_links(fresh_db: str) -> Iterator[Watched]:
    yield from _chat(fresh_db, links=False)


PASTES = {
    "link": (f"The cart: {SITE}", None),
    "table": (TABLE, None),
    "plain": (PLAIN, None),
    "page": (PAGE, None),
    "wrong": (WRONG, DOES_NOT_ADD_UP),
    "file": (FILE, pasted.ATTACHED),
    "two links": (f"{SITE} {SITE[:-4]}ffff", pasted.WHICH),
    "another host": (SITE.replace("www.rockauto.com", "carts.example"), pasted.NO_CART_LINK),
}


@pytest.mark.parametrize("name", list(PASTES))
def test_nothing_of_a_cart_leaves_the_app(chat: Watched, name: str) -> None:
    message, error = PASTES[name]
    reply = chat.paste(message)
    assert reply.startswith(pasted.reply(error, first=True, links=True))
    assert ("came from the cart" in reply) is (error is None)
    assert chat.site.opened == ([ID] if name == "link" else [])
    chat.background()
    chat.nothing_left()

    # Later turns carry the whole chat again.
    chat.say("Add 2 hours", [add(new("labour", "Fit pads", "", hours_words="2 hours"))], "Added.")
    chat.background()
    down = ProviderError(ProviderErrorKind.UNAVAILABLE, "down")
    chat.say("What is open?", [("show_quote", {})], down, stream=True)
    assert chat.errors
    assert chat.paste(PLAIN, stream=True).startswith(pasted.reply(None, first=False, links=True))
    chat.say("Show it", [("show_quote", {})], "Here it is.")
    chat.background()
    chat.nothing_left()
    said = json.dumps(chat.script.requests[-4].messages)
    note = LINK_NOTE if "carti" in message else pasted.CART_NOTE
    assert note in said
    # Each message kept its place: the first one still gives the price of the pads.
    assert "they cost me $40" in said


def test_a_price_in_a_cart_never_counts_as_the_owners_words(chat: Watched) -> None:
    chat.paste(PLAIN)
    for meaning in ("selling_price", "supplier_cost"):
        seen: list[dict[str, object]] = []
        call = {"line": "L1", "words": f"${CART.items[0].price}", "meaning": meaning}
        chat.say("Now set the price", [("set_price", call)], noting(seen, "I can't."))
        assert "error" in seen[0]


def test_a_cart_in_two_messages(chat: Watched) -> None:
    for whole in (TABLE, PLAIN):
        lines = whole.splitlines()
        for at in (7, len(lines) // 2, len(lines) - 6):
            for piece in ("\n".join(lines[:at]), "\n".join(lines[at:])):
                if "$" in piece:
                    assert "Nothing was added." in chat.paste(piece)
    chat.say("Add pads", "Which ones?")
    chat.background()
    chat.nothing_left()


def test_an_attached_file_comes_again_with_each_message(chat: Watched) -> None:
    for words in ("use this", "add 2 hours"):
        reply = chat.paste(FILE + words)
        assert reply.startswith(pasted.ATTACHED)
        # Afterwards the chat window keeps only the owner's own words.
        chat.history[-2]["content"] = words
    chat.say("Add pads", "Which ones?")
    chat.nothing_left()


@pytest.mark.parametrize(
    "answer",
    [CartError(DID_NOT_OPEN), PAGE[: len(PAGE) // 2], "<html>Are you a robot?</html>"],
    ids=["did not open", "cut short", "another page"],
)
def test_a_link_that_gives_no_cart(chat: Watched, answer: str | Exception) -> None:
    chat.site.answer = answer
    reply = chat.paste(SITE)
    assert "Nothing was added." in reply
    assert pasted.NOT_READ in reply
    assert chat.site.opened == [ID]
    chat.background()
    assert chat.site.opened == [ID], "background requests open nothing"
    chat.nothing_left()


def test_a_crash_while_a_cart_is_read(chat: Watched) -> None:
    chat.site.answer = RuntimeError(f"{SITE} {PAGE}")
    body = {"model": "estimator", "messages": [*chat.history, {"role": "user", "content": SITE}]}
    for stream in (False, True):
        response = chat.client.post(
            "/v1/chat/completions", json=body | {"stream": stream}, headers=auth_headers()
        )
        assert response.status_code == 500
        assert found_in(response.text) == []
    chat.nothing_left()
    assert "RuntimeError" in chat.log.getvalue()


def test_a_request_that_is_not_valid(chat: Watched) -> None:
    message = {"role": 7, "content": {"text": PLAIN + SITE}}
    body = {"model": "estimator", "messages": [message]}
    response = chat.client.post("/v1/chat/completions", json=body, headers=auth_headers())
    assert response.status_code == 400
    assert found_in(response.text) == []
    chat.nothing_left()


def test_links_are_never_opened_when_they_are_off(without_links: Watched) -> None:
    chat = without_links
    assert chat.paste(SITE) == pasted.reply(pasted.LINKS_OFF, first=True, links=False)
    assert chat.site.opened == []
    assert chat.paste(PLAIN).startswith(pasted.reply(None, first=False, links=False))
    chat.nothing_left()


def test_only_a_link_that_the_owner_pasted_now_is_opened(chat: Watched) -> None:
    """Not one that the AI wrote, that a record holds, or that stands in an older message."""
    chat.paste(SITE)
    chat.site.opened.clear()
    chat.say("Add a rotor", [add(new("part", f"Rotor {SITE}"))], f"I found a cart: {SITE}")
    chat.say("What now?", "Nothing.")
    chat.history.append({"role": "assistant", "content": SITE})
    chat.say("Go on", "Fine.")
    assert chat.site.opened == []


def test_a_yes_after_a_cart_still_accepts_the_quote(chat: Watched) -> None:
    chat.paste(PLAIN)
    lines = chat.client.get(API + "/estimates/1").json()["document"]["lines"]
    shipping = next(one["line_id"] for one in lines if one["description"] == "Shipping")
    change = {"line": shipping, "action": "remove", "quantity": ""}
    chat.say("No shipping", [("change_line", change)], "Taken off.")
    seen: list[dict[str, object]] = []
    chat.say(
        "Looks good", [("accept", {"lines": [], "words": "Looks good"})], noting(seen, "Done.")
    )
    assert "error" not in seen[0]


def test_the_search_finds_a_leak(chat: Watched) -> None:
    """The helper itself: it must see an amount in a request, a row and a log line."""
    price = CART.items[0].price
    logging.getLogger("leak").warning("a price of %s", price)
    with pytest.raises(AssertionError, match="log"):
        chat.nothing_left()
    chat.log.truncate(0)
    chat.say(f"The pads cost ${price}", "OK.")
    with pytest.raises(AssertionError, match="requests"):
        chat.nothing_left()
    chat.script.requests = chat.script.requests[:1]
    with pytest.raises(AssertionError, match="database"):
        chat.nothing_left()


# --- What the cart does to the quote -----------------------------------------------------

SMALL = Page(
    (
        Item("Brake & Wheel Hub : Brake Pad", "DEMO", "BP100", "Ceramic", "50.00", "1"),
        Item("Cooling System : Water Pump", "DEMO", "WP200", "", "80.00", "2", "10.00"),
    ),
    ("2015 FORD MUSTANG GT 5.0L V8",),
)


def test_a_cart_fills_the_quote_and_waits_for_a_yes(chat: Watched) -> None:
    """Pads $50 and two pumps at $80, each plus 25 %: $62.50 + $200. Cores $20, shipping $15."""
    said = chat.paste(html(SMALL))
    assert "Lines 2 and 3 came from the cart. Line 1 now has the cart's cost" in said
    assert "What does shipping cost?" in said
    chat.say("For Demo Customer", [job(work="Pads", customer="Demo Customer")], "OK.")
    price = {"line": "L4", "words": "$15", "meaning": "supplier_cost"}
    reply = chat.say("Shipping is $15", [("set_price", price)], "Added.")
    assert "$327.25" in reply  # 297.50 and 10 % tax
    assert "$15.00" in reply
    seen: list[dict[str, object]] = []
    assert chat.pdf_status() == 409
    chat.say(
        "Looks good", [("accept", {"lines": [], "words": "Looks good"})], noting(seen, "Done.")
    )
    assert "error" not in seen[0]
    assert chat.pdf_status() == 200
    assert "already on the quote" in chat.paste(html(SMALL))


def test_a_cart_for_another_vehicle_adds_nothing(chat: Watched) -> None:
    other = replace(SMALL, vehicles=("2012 HONDA CIVIC 1.8L L4",))
    said = chat.paste(html(other))
    assert "2012 Honda Civic" in said
    assert "Nothing was added." in said
    assert chat.quote == ""


def test_a_cart_can_start_a_quote(chat: Watched) -> None:
    chat.history.clear()
    said = chat.paste(html(SMALL), chat="chat-2")
    assert "What work is it for?" in said
    assert "2015 Ford Mustang GT 5.0L V8" in chat.quote
    assert "$" in chat.quote
    # The work comes next, and the cart's prices stay.
    work = job(
        work="Pads and water pump",
        year="2015",
        make="Ford",
        model="Mustang GT",
        engine="5.0L V8",
    )
    reply = chat.say("Pads and water pump", [work], "Labor?", chat="chat-2")
    assert "$62.50" in reply
    chat.nothing_left()


def test_a_cart_without_a_chat_or_a_database_says_so(chat: Watched) -> None:
    body = {"model": "estimator", "messages": [{"role": "user", "content": html(SMALL)}]}
    response = chat.client.post("/v1/chat/completions", json=body, headers=auth_headers())
    assert response.status_code == 200
    assert "Nothing was added." in response.text


def test_a_core_charge_follows_its_part(chat: Watched) -> None:
    chat.paste(html(SMALL))

    def fees() -> list[tuple[str, str]]:
        lines = chat.client.get(API + "/estimates/1").json()["document"]["lines"]
        return [(one["description"][:11], one["quantity"]) for one in lines if one["kind"] == "fee"]

    more = {"line": "L2", "action": "set_quantity", "quantity": "3"}
    chat.say("Make it 3 pumps", [("change_line", more)], "Done.")
    assert fees() == [("Core charge", "3"), ("Shipping", "1")]
    lines = chat.client.get(API + "/estimates/1").json()["document"]["lines"]
    core = next(one["line_id"] for one in lines if one["description"].startswith("Core"))
    price = {"line": core, "words": "The cores cost me $18 each", "meaning": "supplier_cost"}
    reply = chat.say("The cores cost me $18 each", [("set_price", price)], "Done.")
    assert "$54.00" in reply, "no markup"
    ship = {"line": lines[-1]["line_id"], "words": "$15", "meaning": "supplier_cost"}
    reply = chat.say("Shipping cost me $15", [("set_price", ship)], "Done.")
    assert "$15.00" in reply
    off = {"line": "L2", "action": "remove", "quantity": ""}
    chat.say("Take the pump off", [("change_line", off)], "Done.")
    assert fees() == [("Shipping", "1")]
