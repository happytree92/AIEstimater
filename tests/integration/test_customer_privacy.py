"""Customer privacy: names, 90 days, deleting, and the sign-in lock (ADR-0051). Invented data."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from estimator.observability.retention import delete_old_messages
from tests.integration import test_quote_chat as chat
from tests.integration import test_workspace as workspace
from tests.integration.test_past_invoices import PATH, rows
from tests.integration.test_quote_chat import Shop, add, job, new
from tests.integration.test_suggested_quotes import accept
from tests.integration.test_workspace import ADMIN, API, DOC, OWNER, checked, login, sample_pdf
from tests.unit.test_quickbooks import invoice as past_invoice
from tests.unit.test_quickbooks import write

shop = chat.shop
app = workspace.app

NAME = "Zeb Quillfeather"
CLUTCH = f"Replace the clutch for {NAME}, 2015 Mustang GT, 10 hours, sell the kit at 680"


def start(shop: Shop, said: str = CLUTCH) -> str:
    lines = add(new("part", "Clutch kit"), new("labour", "Replace clutch", hours_words="10 hours"))
    price = {"line": "L1", "words": "sell the kit at 680", "meaning": "selling_price"}
    return shop.say(said, [job(), lines], [("set_price", price)], "For [name]. Is it right?")


def customer(shop: Shop) -> list[str]:
    found = rows(shop.database, "SELECT document->>'customer' AS name FROM estimates ORDER BY id")
    return [row["name"] for row in found]


def test_the_ai_never_gets_the_name_and_the_quote_has_it(shop: Shop) -> None:
    reply = start(shop)
    assert f"For {NAME}." in reply
    assert customer(shop) == [NAME]
    phone = "-".join(["555", "234", "9876"])
    shop.say(f"quillfeather's number is {phone}. What's missing?", "Nothing.")
    shop.say("show it", [("show_quote", {})], "Here.")
    everything = json.dumps([request.provider_params() for request in shop.script.requests])
    kept = json.dumps([call.request for call in shop.recorder.calls])
    for private in ("Zeb", "uillfeather", "555-234"):
        assert private not in everything
        assert private not in kept
    assert "[name]" in everything


def test_a_name_that_comes_later_goes_on_the_quote_and_a_yes_stays(shop: Shop) -> None:
    start(shop, CLUTCH.replace(f" for {NAME}", ""))
    assert customer(shop) == [""]
    reply = shop.say("looks good", [accept("looks good")], "Done.")
    assert "Write “customer:” and the name." in reply
    reply = shop.say("customer: Pat Example", "Noted.")
    assert customer(shop) == ["Pat Example"]
    assert "Accepted and saved" in reply
    # Only a sure one replaces it.
    shop.say("same as for Mike", "Ok.")
    assert customer(shop) == ["Pat Example"]
    shop.say("Customer is Lee Example", "Ok.")
    assert customer(shop) == ["Lee Example"]


def test_looks_good_for_the_customer_is_a_yes_and_for_another_it_is_not(shop: Shop) -> None:
    start(shop)
    reply = shop.say("looks good for Mike", [accept("looks good for [name]")], "Which one?")
    assert "Not accepted yet" in reply
    said = f"looks good for {NAME}"
    assert "Accepted and saved" in shop.say(said, [accept("looks good for [name]")], "Done.")


def test_a_second_quote_does_not_take_the_first_customer(shop: Shop) -> None:
    start(shop)
    truck = job(year="2012", make="Ford", model="F-150", work="Front brakes", new_quote=True)
    shop.say("now front brakes on a 2012 F-150", [truck], "Started.")
    assert customer(shop) == [NAME, ""]


# --- 90 days ----------------------------------------------------------------------------------


async def deleted(database: str) -> int:
    engine = create_async_engine(database)
    try:
        return await delete_old_messages(async_sessionmaker(engine), 90)
    finally:
        await engine.dispose()


def test_messages_go_after_their_days_and_counts_stay(shop: Shop) -> None:
    start(shop)
    sql = (
        "INSERT INTO llm_calls (ts, purpose, profile_id, profile_version, profile_hash, model_id,"
        " stream, status, latency_ms, request) VALUES (:ts, 'chat', 'x', 1, 'x', 'x', false, 'ok',"
        " 1, '{}')"
    )
    now = datetime.now(UTC)
    for days in (89, 91, 400):
        rows(shop.database, sql, ts=now - timedelta(days=days))
    event = "INSERT INTO assistant_events (kind, data, created) VALUES (:kind, '{}', :at)"
    for kind in ("turn", "attempt"):
        rows(shop.database, event, kind=kind, at=now - timedelta(days=91))
    assert asyncio.run(deleted(shop.database)) == 3
    assert len(rows(shop.database, "SELECT 1 FROM llm_calls")) == 1
    kinds = rows(
        shop.database, "SELECT kind FROM assistant_events WHERE kind IN ('turn','attempt')"
    )
    assert [row["kind"] for row in kinds] == ["attempt"]


# --- Deleting ---------------------------------------------------------------------------------


def post(client: TestClient, path: str, body: dict[str, Any], status: int = 200) -> Any:
    response = client.post(API + path, json=body)
    assert response.status_code == status, response.text
    return response.json()


def test_a_customer_goes_with_everything_about_them(app: TestClient, fresh_db: str) -> None:
    with app as client:
        login(client, ADMIN)
        mine = DOC | {"customer": NAME, "address": "12 Example Street", "notes": "Gate code"}
        quote = post(client, "/estimates", mine)["id"]
        other = post(client, "/estimates", DOC)["id"]
        for number in (quote, other):
            made = client.post(f"{API}/estimates/{number}/export", json={"generation": 1})
            assert made.status_code == 200
        pair = {"estimate_id": quote, "revision": 1, "invoice": sample_pdf("Invoice", "A", "45.00")}
        pair |= checked(post(client, "/pairs", pair), "Clutch job")
        key = post(client, "/pairs", pair)["id"]
        # Only the PDF of this one names the customer.
        named = {
            "original": sample_pdf("Estimate", "Q-9", "45.00"),
            "invoice": sample_pdf(f"{NAME} Invoice", "B", "45.00"),
        }
        sql = (
            "INSERT INTO reconciliations (original, estimate_hash, invoice, invoice_hash,"
            " invoice_ref, review) SELECT decode(:original, 'base64'), 'e', decode(:invoice,"
            " 'base64'), 'i', 'b', review FROM reconciliations RETURNING id"
        )
        (second,) = rows(fresh_db, sql, **named)
        lines = write(past_invoice("T-1"), past_invoice("T-2"))
        client.post(PATH, json={"content": lines}).raise_for_status()
        answer = client.post(PATH, json={"content": lines}).json()
        client.post(PATH, json={"content": lines, "checked": answer["checked"]}).raise_for_status()
        rows(fresh_db, "UPDATE past_invoices SET notes = :n WHERE ref = 'T-1'", n=f'["for {NAME}"]')

        assert post(client, "/customers", {"query": "quill"}) == [{"name": NAME, "quotes": 1}]
        found = post(client, "/customers/saved", {"name": NAME.upper()})
        assert found["quotes"] == [quote]
        assert found["pdfs"] == 1
        assert found["pairs"] == [key, second["id"]]
        assert found["invoices"] == ["T-1"]

        body = {"name": NAME, "check": found["check"]}
        login(client)
        post(client, "/customers/delete", body, 403)
        login(client, ADMIN)
        post(client, "/customers/delete", body | {"check": "0" * 64}, 409)
        assert client.get(f"{API}/estimates/{quote}").json()["document"]["customer"] == NAME
        post(client, "/customers/delete", body)

        left = client.get(f"{API}/estimates/{quote}").json()["document"]
        assert (left["customer"], left["address"], left["notes"]) == ("", "", "")
        assert left["lines"][0]["unit_price"] == "50"
        assert client.get(f"{API}/estimates/{other}/revisions/1").status_code == 200
        assert client.get(f"{API}/estimates/{quote}/revisions/1").status_code == 404
        assert post(client, "/customers/saved", {"name": NAME})["quotes"] == []
    tables = rows(fresh_db, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    for table in (row["tablename"] for row in tables):
        sql = f'SELECT 1 FROM "{table}" t WHERE t::text ILIKE :name'  # noqa: S608 - our own tables
        assert rows(fresh_db, sql, name="%quillfeather%") == [], table
    assert [row["ref"] for row in rows(fresh_db, "SELECT ref FROM past_invoices")] == ["T-2"]
    assert rows(fresh_db, "SELECT 1 FROM reconciliations") == []


def test_a_customer_with_a_longer_name_keeps_everything(app: TestClient, fresh_db: str) -> None:
    longer = NAME + " Towing"
    with app as client:
        login(client, ADMIN)
        for name, notes in ((NAME, ""), (longer, ""), ("Pat Example", f"Like {NAME}")):
            number = post(client, "/estimates", DOC | {"customer": name, "notes": notes})["id"]
            made = client.post(f"{API}/estimates/{number}/export", json={"generation": 1})
            assert made.status_code == 200
        pair = {"estimate_id": 2, "revision": 1, "invoice": sample_pdf("Invoice", "B", "45.00")}
        pair |= checked(post(client, "/pairs", pair), "Clutch job")
        post(client, "/pairs", pair)
        sql = "UPDATE reconciliations SET invoice = decode(:pdf, 'base64')"
        rows(fresh_db, sql, pdf=sample_pdf(f"{longer} Invoice", "B", "45.00"))
        found = post(client, "/customers/saved", {"name": NAME})
        assert (found["quotes"], found["mentions"], found["others"]) == ([1], [3], [longer])
        assert (found["pdfs"], found["pairs"]) == (1, [])
        post(client, "/customers/delete", {"name": NAME, "check": found["check"]})
        left = [client.get(f"{API}/estimates/{n}").json()["document"] for n in (1, 2, 3)]
    assert [one["customer"] for one in left] == ["", longer, "Pat Example"]
    assert left[2]["notes"] == "Like [name]"
    assert len(rows(fresh_db, "SELECT 1 FROM estimate_exports")) == 2
    assert len(rows(fresh_db, "SELECT 1 FROM reconciliations")) == 1


def test_a_name_with_a_digit_is_found_in_an_invoice(app: TestClient, fresh_db: str) -> None:
    with app as client:
        login(client, ADMIN)
        lines = write(past_invoice("T-1"))
        answer = client.post(PATH, json={"content": lines}).json()
        client.post(PATH, json={"content": lines, "checked": answer["checked"]}).raise_for_status()
        rows(fresh_db, "UPDATE past_invoices SET notes = :n", n='["for A1 Towing"]')
        assert post(client, "/customers/saved", {"name": "A1 Towing"})["invoices"] == ["T-1"]


def test_the_chats_of_a_deleted_customer_go_too(shop: Shop) -> None:
    start(shop)
    sql = (
        "INSERT INTO llm_calls (purpose, profile_id, profile_version, profile_hash, model_id,"
        " stream, status, latency_ms, request, conversation_ref)"
        " VALUES ('chat', 'x', 1, 'x', 'x', false, 'ok', 1, '{}', :chat)"
    )
    for name in ("chat-1", "chat-2"):
        rows(shop.database, sql, chat=name)
    login(shop.client, ADMIN)
    found = post(shop.client, "/customers/saved", {"name": NAME})
    post(shop.client, "/customers/delete", {"name": NAME, "check": found["check"]})
    left = rows(shop.database, "SELECT conversation_ref AS chat FROM llm_calls")
    assert [row["chat"] for row in left if row["chat"]] == ["chat-2"]
    assert "**Total" in shop.say("show it", [("show_quote", {})], "Here.")


def test_one_saved_invoice_or_pair_can_be_deleted(app: TestClient, fresh_db: str) -> None:
    with app as client:
        login(client, ADMIN)
        pair = {"original": sample_pdf("Estimate", "Q", "45.00")}
        pair |= {"invoice": sample_pdf("Invoice", "I", "45.00")}
        key = post(client, "/pairs", pair | checked(post(client, "/pairs", pair), "Hose"))["id"]
        workspace.approve(client, key)
        post(client, f"/pairs/{key}/delete", {"version": 0}, 409)
        post(client, f"/pairs/{key}/delete", {"version": 1})
        post(client, f"/pairs/{key}/delete", {"version": 1}, 404)
        assert rows(fresh_db, "SELECT 1 FROM reconciliations") == []
        assert rows(fresh_db, "SELECT 1 FROM assistant_events") == []
        post(client, "/past-invoices/delete", {"ref": "T-9"}, 404)


# --- Sign-in ----------------------------------------------------------------------------------


def test_five_wrong_passwords_lock_the_sign_in(
    app: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [1000.0]
    time = SimpleNamespace(monotonic=lambda: clock[0])
    monkeypatch.setattr("estimator.workspace.routes.time", time)

    def sign_in(password: str) -> int:
        return app.post(API + "/login", json={"password": password}).status_code

    assert [sign_in("wrong") for _ in range(4)] == [401] * 4
    assert sign_in(ADMIN) == 200, "and it starts again from none"
    assert [sign_in("wrong") for _ in range(4)] == [401] * 4
    assert sign_in(OWNER) == 200, "who can't try the other password for ever with this one"
    assert [sign_in("wrong") for _ in range(2)] == [401, 429]
    assert sign_in(OWNER) == 429
    with app as client:  # who is signed in stays signed in
        assert client.get(API + "/start").status_code == 200
    clock[0] += 15 * 60 - 1
    assert sign_in(OWNER) == 429
    clock[0] += 2
    assert sign_in(OWNER) == 200
