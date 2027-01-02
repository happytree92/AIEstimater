"""A page of repair information on a quote (ADR-0053). Invented pages."""

import json
from base64 import b64encode
from typing import Any

from sqlalchemy import create_engine, inspect, text

from tests.integration import test_quote_chat as chat
from tests.integration.test_quote_chat import Shop, add, job, new
from tests.integration.test_workspace import ADMIN, API, login
from tests.unit.repair_pages import CLUTCH, PAGES, as_pdf

shop = chat.shop
WORK = "Replace the clutch on a 2015 Ford Mustang GT 5.0L"


def start(shop: Shop) -> dict[str, Any]:
    """A quote from the chat, as the workspace opens it."""
    rows = add(new("part", "Clutch disc"), new("labour", "Replace clutch", quantity=""))
    shop.say(WORK, [job(engine="5.0L"), rows], "How many hours?")
    return quote(shop)


def quote(shop: Shop) -> dict[str, Any]:
    return dict(shop.client.get(API + "/estimates/1").json())


def ask(
    shop: Shop, saved: dict[str, Any], *chosen: int, page: str = CLUTCH.text, status: int = 200
) -> Any:
    keys = ("line_id", "kind", "description", "code")
    lines = [
        {key: line[key] for key in keys if key in line}
        | {"counted": line.get("quantity") is not None}
        for line in saved["document"]["lines"]
    ]
    pdf = b64encode(as_pdf(page)).decode()
    body = {"pdf": pdf, "car": saved["document"]["car"], "lines": lines}
    response = shop.client.post(API + "/repair-page", json=body | {"chosen": chosen})
    assert response.status_code == status, response.text
    return response.json()


def put(shop: Shop, saved: dict[str, Any], changes: list[dict[str, Any]]) -> None:
    """What the browser does with the answer."""
    lines = saved["document"]["lines"]
    for change in changes:
        line = next((one for one in lines if one["line_id"] == change["line_id"]), None)
        if line is None:
            line = {"line_id": f"new-{len(lines)}", "kind": change["kind"], "taxable": True}
            lines.append(line)
        line |= change["values"]
    body = {"document": saved["document"], "generation": saved["generation"], "decisions": {}}
    shop.client.put(API + "/estimates/1", json=body).raise_for_status()


def everything(database: str) -> str:
    engine = create_engine(database)
    with engine.connect() as db:
        tables = inspect(db).get_table_names()
        rows = [db.execute(text(f'SELECT * FROM "{name}"')).all() for name in tables]  # noqa: S608  # names from the database itself
    engine.dispose()
    return str(rows)


def test_hours_and_parts_go_on_the_quote_and_the_page_is_not_kept(shop: Shop) -> None:
    saved = start(shop)
    shown = ask(shop, saved)
    assert shown["vehicle"] == "2015 Ford Mustang GT V8-5.0L"
    assert shown["changes"] == []
    names = [row["name"] for row in shown["rows"]]
    wanted = ["Clutch assembly, replace", "Clutch disc", "Pressure plate bolts"]
    picked = [names.index(name) for name in wanted]
    assert shown["rows"][0]["line"] == 2  # the labor line that the chat left open
    put(shop, saved, ask(shop, saved, *picked)["changes"])

    disc, labor, bolts = quote(shop)["document"]["lines"]
    assert (labor["quantity"], labor["hours_confirmed"]) == ("4.6", True)
    assert (disc["description"], disc["code"]) == ("Clutch disc", "QVX-7550-A")
    assert (bolts["description"], bolts["quantity"]) == ("Pressure plate bolts", "6")
    assert all(line.get("unit_price") is None for line in (disc, bolts))
    reply = shop.say("show the quote", [("show_quote", {})], "Here.")
    assert "4.6 hr" in reply
    assert "$460.00" in reply

    # Neither the page nor a row that the owner left alone is anywhere, and no AI got the page.
    kept = everything(shop.database)
    sent = json.dumps([request.provider_params() for request in shop.script.requests])
    for private in ("QVX-7563-B", "Flywheel, replace", "Service and Repair", "212.40", "%PDF"):
        assert private not in kept
        assert private not in sent
    assert "4.6        3.4" not in kept


def test_included_hours_are_not_added_twice(shop: Shop) -> None:
    saved = start(shop)
    own = {
        "line_id": "mine",
        "kind": "labour",
        "description": "R&I transmission",
        "quantity": "3.8",
    }
    saved["document"]["lines"].append(own | {"taxable": False, "hours_confirmed": True})
    rows = ask(shop, saved)["rows"]
    assert "Includes “R&I transmission”" in rows[0]["blocked"]
    assert "Remove that first" in ask(shop, saved, 0, status=400)["detail"]
    del saved["document"]["lines"][2]
    assert ask(shop, saved)["rows"][2]["included_in"] == [0]
    bare = saved | {"document": saved["document"] | {"lines": []}}
    assert "already includes" in ask(shop, bare, 0, 2, status=400)["detail"]
    put(shop, saved, ask(shop, saved, 0)["changes"])
    saved = quote(shop)
    assert "Already included in “Replace clutch”" in ask(shop, saved)["rows"][2]["blocked"]


def test_a_page_for_another_engine_adds_nothing(shop: Shop) -> None:
    saved = start(shop)
    page = CLUTCH.text.replace("V8-5.0L", "2.3L")
    assert "not for 2015" in ask(shop, saved, 0, page=page, status=400)["detail"]
    other = PAGES["only fluids"].text
    assert "is for 2012 Chevrolet" in ask(shop, saved, page=other, status=400)["detail"]
    assert quote(shop) == saved


def test_only_after_signing_in(shop: Shop) -> None:
    saved = start(shop)
    shop.client.cookies.clear()
    ask(shop, saved, status=401)
    login(shop.client, ADMIN)
    assert ask(shop, saved)["rows"]
    assert "Choose it again" in ask(shop, saved, 99, status=400)["detail"]
