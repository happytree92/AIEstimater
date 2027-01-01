"""The shop's own job lists (roadmap 3.0b, ADR-0048). Written before the code. Invented data only.

The owner corrects the parts of a big job once and says "save this as my cam list". The next quote
for the same work and vehicle starts from it, without a stored price or hours.

The seam, and nothing else of the code is assumed:

- Three chat tools: `save_job_list`, `use_job_list` and `forget_job_list`. Each takes one text,
  `owner_words`: exact words from the owner's latest message. Code reads that whole message too,
  so the AI can't cut off a "don't" or a question mark.
- `set_job` puts a fitting list on a new quote by itself.
- The table `job_lists` (migration 0014), which is only added to: `id`, `name` ("cam list", without
  the "my"), `work`, `car` (year, make, model, engine), `lines`, `set_aside` and `created`. The
  newest row of a name and vehicle counts. Setting a list aside adds a row. A line has `kind`,
  `description`, `code`, `unit` and `quantity` (text, or null if blank), and no other field.
- What code says about lists stands in the reply outside the drawn quote, and has no amounts,
  because the AI reads it in the next message. A refused line is called "line 2", as in the quote.
  A possible double is said with the word "twice".

A scripted model plays the AI, as in `test_quote_chat.py`.
"""

import json
import re
import time
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import create_engine, text

from estimator.db import migrate
from estimator.orchestrator.llm import LlmEvent, LlmRequest
from estimator.tools.items import word_set
from estimator.tools.quote import SCHEMAS
from estimator.tools.render import END, START
from tests.conftest import auth_headers
from tests.integration import test_quote_chat as chat
from tests.integration.test_newer_drafts import newer
from tests.integration.test_past_invoices import records, rows, schema
from tests.integration.test_quote_chat import Call, Script, Shop, add, new
from tests.integration.test_workspace import API
from tests.unit.test_quickbooks import PHONE, VIN

shop = chat.shop

CAMARO = {"year": "2010", "make": "Chevrolet", "model": "Camaro", "engine": "6.2L"}
MUSTANG = {"year": "2015", "make": "Ford", "model": "Mustang", "engine": "5.0L"}
MADE_FOR = "this list was made for a 2010 chevrolet camaro 6.2l, check what fits"
AI = "All right."
SAVE = "Save this as my cam list"
USE = "Use my cam list"
FORGET = "Forget my cam list"

# The cam number is in the name as well. The seal is in the parts list for $31.00.
CAM, SPRINGS, LIFTERS = "Camshaft XCM-228", "Valve spring kit", "Lifters"
SEAL, WORK = "Rear main seal", "Install camshaft"
NAMES = [CAM, SPRINGS, LIFTERS, SEAL, WORK]
LINES = [
    new("part", CAM),
    new("part", SPRINGS),
    new("part", LIFTERS, "16"),
    new("part", SEAL, "2", part_id="7003"),
    new("labour", WORK, ""),
]
FIELDS = {"kind", "description", "code", "unit", "quantity"}


# --- Helpers ---------------------------------------------------------------------------


def save(words: str = SAVE) -> Call:
    return "save_job_list", {"owner_words": words}


def use(words: str = USE) -> Call:
    return "use_job_list", {"owner_words": words}


def forget(words: str = FORGET) -> Call:
    return "forget_job_list", {"owner_words": words}


def job(car: dict[str, str] = CAMARO, work: str = "Cam swap", customer: str = "") -> Call:
    return "set_job", car | {"work": work, "customer": customer, "new_quote": False}


def say(shop: Shop, message: str, *calls: Call, name: str = "chat-1") -> str:
    """The owner's message, which the AI answers with these calls."""
    return shop.say(message, *([list(calls)] if calls else []), AI, chat=name)


def open_chat(shop: Shop, name: str, *calls: Call, message: str = "New job") -> str:
    shop.history.clear()
    return say(shop, message, *calls, name=name)


def notes(reply: str) -> str:
    """What code says beside the drawn quote and the AI's own words."""
    drawn = re.escape(START) + r".*?" + re.escape(END)
    return " ".join(re.sub(drawn, " ", reply, flags=re.S).replace(AI, " ").casefold().split())


def table(shop: Shop) -> list[dict[str, Any]]:
    return rows(shop.database, "SELECT * FROM job_lists ORDER BY id")


def content(shop: Shop) -> str:
    """Everything in the table but the ID and the time, whose digits mean nothing."""
    query = "SELECT (to_jsonb(j) - 'id' - 'created')::text AS body FROM job_lists j ORDER BY id"
    return "\n".join(row["body"] for row in rows(shop.database, query))


def document(shop: Shop) -> dict[str, Any]:
    """The newest quote as the database holds it."""
    (row,) = rows(shop.database, "SELECT document FROM estimates ORDER BY id DESC LIMIT 1")
    return dict(row["document"])


def lines(shop: Shop) -> dict[str, dict[str, Any]]:
    """Its lines by name. None may be there twice."""
    found = document(shop)["lines"]
    named = {line["description"]: line for line in found}
    assert len(named) == len(found), "a part is on the quote twice"
    return named


def line_id(shop: Shop, name: str) -> str:
    return str(lines(shop)[name]["line_id"])


def suggested(line: dict[str, Any], key: str = "quantity") -> Any:
    return (line.get("suggested") or {}).get(key)


def sell(shop: Shop, name: str, words: str) -> Call:
    values = {"line": line_id(shop, name), "words": words, "meaning": "selling_price"}
    return "set_price", values


def remove(shop: Shop, name: str) -> Call:
    return "change_line", {"line": line_id(shop, name), "action": "remove", "quantity": ""}


def accept(words: str = "Looks good") -> Call:
    return "accept", {"lines": [], "words": words}


def in_workspace(shop: Shop, *changes: dict[str, Any], **values: Any) -> None:
    """Change the lines of the newest quote on the page, one change for each line in order."""
    (row,) = rows(shop.database, "SELECT id FROM estimates ORDER BY id DESC LIMIT 1")
    path = f"{API}/estimates/{row['id']}"
    opened = shop.client.get(path).json()
    for line, change in zip(opened["document"]["lines"], changes, strict=False):
        line.update(change)
    opened["document"].update(values)
    body = {key: opened[key] for key in ("generation", "document")}
    shop.client.put(path, json=body).raise_for_status()


def cam_quote(shop: Shop, name: str = "chat-1", car: dict[str, str] = CAMARO) -> None:
    """A corrected cam quote. The owner wrote every quantity above one."""
    ask = "Cam swap on a 2010 Camaro 6.2L, 16 lifters and 2 seals"
    open_chat(shop, name, job(car), add(*LINES), message=ask)
    in_workspace(shop, {"code": "XCM-228"})


def cam_list(shop: Shop, name: str = "chat-1", car: dict[str, str] = CAMARO) -> str:
    """The same, saved as "cam list"."""
    before = len(table(shop))
    cam_quote(shop, name, car)
    reply = say(shop, SAVE, save(), name=name)
    assert len(table(shop)) == before + 1, reply
    return reply


# --- Saving ----------------------------------------------------------------------------


def test_the_next_quote_for_the_same_work_starts_with_the_list(shop: Shop) -> None:
    """The row for 3.0b in docs/project/acceptance.md."""
    cam_quote(shop)
    prices = "Sell the camshaft for 431.17"
    say(shop, prices, sell(shop, CAM, prices))
    time_words = "18.25 hours for the camshaft"
    hours = {"line": line_id(shop, WORK), "words": time_words}
    say(shop, time_words, ("set_hours", hours))
    assert lines(shop)[CAM]["unit_price"] == "431.17"
    assert lines(shop)[WORK]["quantity"] == "18.25"
    say(shop, SAVE, save())

    sent = len(shop.script.requests)
    # The year may differ.
    reply = open_chat(shop, "chat-2", job(CAMARO | {"year": "2012"}), message="Cam, 2012 Camaro")
    found = lines(shop)
    assert list(found) == NAMES
    assert [line["kind"] for line in found.values()] == ["part"] * 4 + ["labour"]
    assert (found[CAM]["code"], found[SEAL]["code"]) == ("XCM-228", "GKT-7781")
    assert [suggested(found[name]) for name in NAMES] == ["1", "1", "16", "2", None]
    assert {line["quantity"] for line in found.values()} == {None}, "nobody accepted one yet"
    assert found[SEAL]["unit_price"] == "31.00", "from the parts list"
    for name in (CAM, SPRINGS, LIFTERS):
        assert found[name]["unit_price"] is found[name]["unit_cost"] is None
        assert suggested(found[name], "unit_price") is None
    assert reply.count("**needs your price**") == 3
    assert "**needs the hours**" in reply
    assert "cam list" in notes(reply), "it always says that a list was used"
    for gone in ("431.17", "18.25"):
        assert gone not in reply
    seen = json.dumps([request.messages for request in shop.script.requests[sent:]])
    for secret in ("431.17", "18.25", "31.00", "$"):
        assert secret not in seen, secret


def test_a_line_if_needed_stays_outside_the_total(shop: Shop) -> None:
    cam_quote(shop)
    words = "the seal only if needed"
    only = {"line": line_id(shop, SEAL), "action": "if_needed", "quantity": ""}
    say(shop, words, ("change_line", only))
    assert "Only if needed, outside the total: " in say(shop, SAVE, save())
    open_chat(shop, "chat-2", job(CAMARO), message="Cam, 2010 Camaro")
    found = lines(shop)
    assert [name for name, line in found.items() if line.get("if_needed")] == [SEAL]


def test_the_reply_shows_what_it_saved(shop: Shop) -> None:
    said = notes(cam_list(shop))
    for shown in ("cam list", "2010 chevrolet camaro 6.2l", *map(str.casefold, NAMES)):
        assert shown in said, shown
    assert "$" not in said, "the AI reads this in the next message"


def test_nothing_private_is_stored(shop: Shop) -> None:
    """Every invented value of the quote is searched for in the whole row."""
    ask = "Cam swap for Quillax, 16 lifters and 2 seals"
    work = job(customer="Quillax", work="Cam swap for Quillax")
    fee = new("fee", "Disposal charge")
    open_chat(shop, "chat-1", work, add(*LINES, fee), message=ask)
    price = "Sell the camshaft for 431.17"
    say(shop, price, sell(shop, CAM, price))
    cost = "The valve spring kit costs me 287.39"
    values = {"line": line_id(shop, SPRINGS), "words": cost, "meaning": "supplier_cost"}
    say(shop, cost, ("set_price", values))
    time_words = "18.25 hours for the camshaft"
    say(shop, time_words, ("set_hours", {"line": line_id(shop, WORK), "words": time_words}))
    say(shop, "They pay by card", ("set_card_payment", {"by_card": True}))
    in_workspace(shop, address="1 Example Street", notes="Leaves town on Zebraday")
    found = lines(shop)
    assert found[SPRINGS]["unit_cost"] == "287.39"
    assert found[SPRINGS]["markup_percent"] == "25"
    say(shop, f"Splendid, that is the lot. {SAVE}", save())

    (row,) = table(shop)
    assert set(row) == {"id", "name", "work", "car", "lines", "set_aside", "created"}
    assert row["name"].casefold() == "cam list"
    assert row["set_aside"] is False
    assert [line["description"] for line in row["lines"]] == NAMES, "and no fee"
    assert {key for line in row["lines"] for key in line} <= FIELDS
    assert {str(value) for value in row["car"].values()} == set(CAMARO.values())
    body = content(shop).casefold()
    amounts = ("431.17", "287.39", "359.24", "18.25", "31.00", "18.00", "$")
    words = ("quillax", "zebraday", "example street", "splendid", "the lot", "you wrote", "sell")
    sources = ("parts list", "markup", "price", "cost", "hours_confirmed", "disposal", "percent")
    for secret in (*amounts, *words, *sources):
        assert secret not in body, secret


def test_a_quantity_that_is_only_suggested_is_saved_blank(shop: Shop) -> None:
    plugs = add(new("part", "Spark plug", "8", part_id="7008"), new("part", SEAL, part_id="7003"))
    open_chat(shop, "chat-1", job(), plugs, message="Cam swap on a 2010 Camaro 6.2L")
    assert suggested(lines(shop)["Spark plug"]) == "8"
    said = notes(say(shop, SAVE, save()))
    (row,) = table(shop)
    assert [line["quantity"] for line in row["lines"]] == [None, "1"]
    assert "spark plug" in said
    assert "quantity" in said

    reply = open_chat(shop, "chat-2", job())
    plug = lines(shop)["Spark plug"]
    assert plug["quantity"] is suggested(plug) is None
    assert "**needs a quantity**" in reply


def test_a_quantity_that_the_owner_accepted_is_kept(shop: Shop) -> None:
    plugs = add(new("part", "Spark plug", "8", part_id="7008"))
    open_chat(shop, "chat-1", job(), plugs, message="Plugs for a 2010 Camaro 6.2L, parts only")
    say(shop, "Looks good", accept())
    assert lines(shop)["Spark plug"]["quantity"] == "8"
    say(shop, SAVE, save())
    (row,) = table(shop)
    assert [line["quantity"] for line in row["lines"]] == ["8"]


@pytest.mark.parametrize("unit", ["hr", "hrs", "Hours", "hour"])
def test_a_line_counted_in_hours_has_no_quantity_whatever_its_kind(shop: Shop, unit: str) -> None:
    cam_quote(shop)
    in_workspace(shop, {}, {"kind": "service", "unit": unit, "quantity": "18.25"})
    say(shop, SAVE, save())
    (row,) = table(shop)
    assert row["lines"][1]["description"] == SPRINGS
    assert row["lines"][1]["quantity"] is None
    assert "18.25" not in content(shop)


def test_a_part_that_this_customer_supplied_is_an_ordinary_part_again(shop: Shop) -> None:
    cam_quote(shop)
    supplied = {"line": line_id(shop, SEAL), "action": "customer_supplies", "quantity": ""}
    say(shop, "They bring the seals", ("change_line", supplied))
    assert lines(shop)[SEAL]["kind"] == "customer_supplied"
    said = notes(say(shop, SAVE, save()))
    assert table(shop)[0]["lines"][3]["kind"] == "part"
    assert "customer_supplied" not in content(shop)
    assert re.search(r"suppl", said), "the reply says so"
    open_chat(shop, "chat-2", job())
    seal = lines(shop)[SEAL]
    assert (seal["kind"], seal["unit_price"]) == ("part", "31.00")


@pytest.mark.parametrize(
    "name",
    [
        "Valve springs $450",
        "Valve springs 450 dollars",
        "Valve springs, four hundred dollars",
        "Fit springs, eighteen hours",
        "Fit springs 18 hrs",
        f"Springs for {VIN}",
        "Springs, ask quillax@example.com",
        f"Springs, call {PHONE}",
        "Springs for Quillax Example",
        "quillax example's springs",
        "Springs for Quillax",  # the first name alone is still this customer
    ],
)
def test_a_name_with_something_private_is_refused_and_the_line_named(shop: Shop, name: str) -> None:
    cam_quote(shop)
    in_workspace(shop, {}, {"description": name}, customer="Quillax Example")
    said = notes(say(shop, SAVE, save()))
    assert table(shop) == [], "nothing of the list is saved"
    assert "line 2" in said
    in_workspace(shop, {}, {"description": SPRINGS})
    say(shop, SAVE, save())
    assert len(table(shop)) == 1, "it works once the name is right"


def test_an_address_in_a_part_number_is_refused_too(shop: Shop) -> None:
    cam_quote(shop)
    in_workspace(shop, {}, {"code": "quillax@example.com"})
    assert "line 2" in notes(say(shop, SAVE, save()))
    assert table(shop) == []


def test_part_numbers_and_sizes_that_only_look_private_are_fine(shop: Shop) -> None:
    number = "555" * 2 + "0142"  # ten digits, as a phone number has
    cam_quote(shop)
    in_workspace(shop, {}, {"code": number}, {"description": "Total seal ring set 4.030"})
    say(shop, SAVE, save())
    (row,) = table(shop)
    assert row["lines"][1]["code"] == number
    assert row["lines"][2]["description"] == "Total seal ring set 4.030"


@pytest.mark.parametrize(
    "message",
    [
        "Save this as my $4,215 cam list",
        "Save this as my eighteen hours cam list",
        "Save this as Quillax's cam list",
        f"Save this as my {PHONE} cam list",
    ],
)
def test_the_name_of_the_list_holds_nothing_private_either(shop: Shop, message: str) -> None:
    cam_quote(shop)
    in_workspace(shop, customer="Quillax Example")
    say(shop, message, save(message))
    body = content(shop).casefold()
    for secret in ("4,215", "4215", "eighteen", "quillax", PHONE):
        assert secret not in body
    say(shop, SAVE, save())
    assert "cam list" in {row["name"].casefold() for row in table(shop)}


@pytest.mark.parametrize(
    "message",
    [
        "Don't save this as my cam list",
        "Don\u2019t save this as my cam list",
        "Do not save this as my cam list",
        "Should I save this as my cam list?",
        "should I save this as my cam list",
        "Save this as my cam list?",
        "Looks good",
    ],
)
@pytest.mark.parametrize("whole", [True, False], ids=["all words", "without the no"])
def test_a_no_or_a_question_saves_nothing(shop: Shop, message: str, whole: bool) -> None:
    """Also if the AI leaves out the part that says no, or makes the words up."""
    cam_quote(shop)
    say(shop, message, save(message if whole else "save this as my cam list"))
    assert table(shop) == []
    say(shop, f"Ok, {SAVE.casefold()} please", save(SAVE.casefold()))
    assert len(table(shop)) == 1


def test_words_from_an_earlier_message_save_nothing_again(shop: Shop) -> None:
    cam_list(shop)
    say(shop, "No lifters after all", remove(shop, LIFTERS), save())
    assert len(table(shop)) == 1


def test_there_is_nothing_to_save_without_a_quote(shop: Shop) -> None:
    open_chat(shop, "chat-1", save(), message=SAVE)
    assert table(shop) == []


def test_saving_changes_nothing_on_the_quote(shop: Shop) -> None:
    cam_quote(shop)
    before = document(shop)
    say(shop, SAVE, save())
    assert len(table(shop)) == 1
    assert document(shop) == before


# --- Correcting and ending a list ------------------------------------------------------


def test_the_newest_list_counts_and_the_older_row_stays(shop: Shop) -> None:
    cam_list(shop)
    (first,) = table(shop)
    say(shop, "No lifters, and add a gasket", remove(shop, LIFTERS), add(new("part", "Gasket")))
    say(shop, SAVE, save())
    assert len(table(shop)) == 2
    assert table(shop)[0] == first
    open_chat(shop, "chat-2", job())
    assert list(lines(shop)) == [CAM, SPRINGS, SEAL, WORK, "Gasket"]


def test_saving_the_same_list_again_adds_nothing(shop: Shop) -> None:
    cam_list(shop)
    before = table(shop)
    say(shop, "Save this as my Cam List", save("Save this as my Cam List"))
    assert table(shop) == before
    # A price is not a part of the list, so the list is still the same.
    price = "Sell the camshaft for 431.17"
    say(shop, price, sell(shop, CAM, price))
    say(shop, SAVE, save())
    assert table(shop) == before


def test_two_chats_that_save_at_once_add_one_row(
    shop: Shop, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("chat-1", "chat-2"):
        cam_quote(shop, name)

    async def answer(request: LlmRequest) -> AsyncIterator[LlmEvent]:
        first = isinstance(request.messages[-1]["content"], str)
        async for event in Script([[save()] if first else AI]).stream(request):
            yield event

    monkeypatch.setattr(shop.script, "stream", answer)

    def send(name: str) -> int:
        body = {"model": "estimator", "messages": [{"role": "user", "content": SAVE}]}
        headers = auth_headers() | {"X-OpenWebUI-Chat-Id": name}
        return shop.client.post("/v1/chat/completions", json=body, headers=headers).status_code

    waiting = text(
        "SELECT count(*) FROM pg_locks JOIN pg_database d ON d.oid = database"
        " WHERE d.datname = current_database() AND NOT granted"
    )
    engine = create_engine(shop.database)
    try:
        with ThreadPoolExecutor(2) as pool, engine.connect() as db:
            # Reading goes on, so without a lock both find nothing and both add a row.
            db.execute(text("LOCK TABLE job_lists IN SHARE MODE"))
            both = [pool.submit(send, name) for name in ("chat-1", "chat-2")]
            until = time.monotonic() + 15
            while time.monotonic() < until and (db.scalar(waiting) or 0) < 2:
                time.sleep(0.05)
            db.rollback()
            assert [one.result(timeout=60) for one in both] == [200, 200]
    finally:
        engine.dispose()
    assert len(table(shop)) == 1


def test_forgetting_sets_the_list_aside_and_deletes_nothing(shop: Shop) -> None:
    cam_list(shop)
    before = table(shop)
    say(shop, FORGET, forget())
    after = table(shop)
    assert after[: len(before)] == before, "the table is only added to"
    assert after[-1]["set_aside"] is True

    reply = open_chat(shop, "chat-2", job())
    assert lines(shop) == {}
    assert "use my cam list" not in notes(reply)
    say(shop, USE, use(), name="chat-2")
    assert lines(shop) == {}

    # Saved again it is back, although its lines are those of the first row.
    cam_list(shop, "chat-3")
    open_chat(shop, "chat-4", job())
    assert list(lines(shop)) == NAMES


@pytest.mark.parametrize(
    "message",
    ["Don't forget my cam list", "Should I forget my cam list?", "Never forget my cam list"],
)
def test_a_no_or_a_question_forgets_nothing(shop: Shop, message: str) -> None:
    cam_list(shop)
    before = table(shop)
    say(shop, message, forget(message))
    say(shop, message, forget("forget my cam list"))
    assert table(shop) == before


def test_forgetting_asks_which_if_two_lists_fit(shop: Shop) -> None:
    cam_list(shop)
    cam_list(shop, "chat-2", MUSTANG)
    before = table(shop)
    said = notes(open_chat(shop, "chat-3", forget(), message=FORGET))
    assert table(shop) == before
    assert "camaro" in said
    assert "mustang" in said


# --- Using a list ----------------------------------------------------------------------


def test_the_pdf_waits_until_the_owner_accepts_the_quantities(shop: Shop) -> None:
    """2 x 31.00 + 680.00 = 742.00. Sales tax at 10 % is 74.20."""
    listed = add(new("part", SEAL, "2", part_id="7003"), new("part", "Clutch kit", part_id="7001"))
    open_chat(shop, "chat-1", job(), listed, message="Cam swap, 2010 Camaro 6.2L, 2 seals")
    say(shop, SAVE, save())
    reply = open_chat(shop, "chat-2", job(customer="Demo Customer"))
    assert "**Total $816.20**" in reply
    assert reply.casefold().count("quantity suggested") == 2, "also the 1"
    (row,) = rows(shop.database, "SELECT id FROM estimates ORDER BY id DESC LIMIT 1")
    path = f"{API}/estimates/{row['id']}"

    def export() -> int:
        body = {"generation": shop.client.get(path).json()["generation"]}
        return shop.client.post(path + "/export", json=body).status_code

    assert export() == 409
    say(shop, "Parts only, looks good", accept("Parts only, looks good"), name="chat-2")
    assert sorted(line["quantity"] for line in lines(shop).values()) == ["1", "2"]
    assert export() == 200


def test_the_same_name_for_two_vehicles_is_two_lists(shop: Shop) -> None:
    cam_list(shop)
    seal = add(new("part", SEAL, part_id="7003"))
    open_chat(shop, "chat-2", job(MUSTANG), seal, message="Cam swap on a 2015 Mustang 5.0L")
    say(shop, SAVE, save(), name="chat-2")
    assert len(table(shop)) == 2
    open_chat(shop, "chat-3", job())
    assert list(lines(shop)) == NAMES
    open_chat(shop, "chat-4", job(MUSTANG))
    assert list(lines(shop)) == [SEAL]


OTHERS = {
    "another engine": CAMARO | {"engine": "3.6L"},
    "another model": CAMARO | {"model": "Corvette"},
    "engine not known": CAMARO | {"engine": ""},
}


@pytest.mark.parametrize("car", OTHERS.values(), ids=OTHERS)
def test_another_vehicle_gets_the_names_without_part_numbers(
    shop: Shop, car: dict[str, str]
) -> None:
    cam_list(shop)
    reply = open_chat(shop, "chat-2", job(car))
    assert lines(shop) == {}, "it doesn't come by itself"
    said = notes(reply)
    assert "cam list" in said
    assert "2010 chevrolet camaro 6.2l" in said
    assert "use my cam list" in said
    assert "?" not in reply, "a yes could be taken for accepting the quote"

    reply = say(shop, USE, use(), name="chat-2")
    found = lines(shop)
    assert list(found) == ["Camshaft", *NAMES[1:]]
    assert {line["code"] for line in found.values()} == {""}
    assert "XCM-228" not in json.dumps(document(shop))
    assert {line["unit_price"] for line in found.values()} == {None}, "that was for the number"
    assert MADE_FOR in notes(reply)


def test_a_list_without_a_known_engine_never_comes_by_itself(shop: Shop) -> None:
    unknown = CAMARO | {"engine": ""}
    cam_list(shop, car=unknown)
    open_chat(shop, "chat-2", job(unknown))
    assert lines(shop) == {}
    say(shop, USE, use(), name="chat-2")
    assert {line["code"] for line in lines(shop).values()} == {""}


def test_a_vehicle_corrected_later_loses_the_part_numbers_of_the_list(shop: Shop) -> None:
    cam_list(shop)
    open_chat(shop, "chat-2", job())
    say(shop, "Add the clutch kit", add(new("part", "Clutch kit", part_id="7001")), name="chat-2")
    say(shop, "It is a 2011", job(CAMARO | {"year": "2011"}), name="chat-2")
    assert lines(shop)[CAM]["code"] == "XCM-228", "the year alone changes nothing"

    reply = say(shop, "It has the 3.6L", job(CAMARO | {"engine": "3.6L"}), name="chat-2")
    found = lines(shop)
    kit = found.pop("Clutch kit with release bearing")
    assert list(found) == ["Camshaft", *NAMES[1:]]
    assert {line["code"] for line in found.values()} == {""}
    assert found[SEAL]["unit_price"] is None, "the price was for the part number"
    assert (kit["code"], kit["unit_price"]) == ("QVX-30110", "680.00"), "not from the list"
    assert MADE_FOR in notes(reply)


def test_words_that_fit_two_lists_get_a_question(shop: Shop) -> None:
    cam_list(shop)
    cam_list(shop, "chat-2", MUSTANG)
    corvette = CAMARO | {"model": "Corvette"}
    open_chat(shop, "chat-3", job(corvette))
    said = notes(say(shop, USE, use(), name="chat-3"))
    assert lines(shop) == {}
    assert "camaro" in said
    assert "mustang" in said
    words = "Use my cam list for the Camaro"
    reply = say(shop, words, use(words), name="chat-3")
    assert len(lines(shop)) == len(NAMES)
    assert MADE_FOR in notes(reply)


def test_two_lists_for_the_same_job_are_both_named_and_none_is_picked(shop: Shop) -> None:
    cam_list(shop)
    words = "Save this as my budget cam list"
    say(shop, "No lifters", remove(shop, LIFTERS))
    say(shop, words, save(words))
    reply = open_chat(shop, "chat-2", job())
    assert lines(shop) == {}
    assert "budget cam list" in notes(reply)
    assert notes(reply).count("cam list") > 1
    say(shop, "Use my budget cam list", use("Use my budget cam list"), name="chat-2")
    assert list(lines(shop)) == [CAM, SPRINGS, SEAL, WORK]


def test_other_words_for_the_work_get_the_names_of_the_lists(shop: Shop) -> None:
    cam_list(shop)
    reply = open_chat(shop, "chat-2", job(work="Cam and lifters"))
    assert lines(shop) == {}
    assert "use my cam list" in notes(reply)
    assert "?" not in reply
    say(shop, USE, use(), name="chat-2")
    assert lines(shop)[CAM]["code"] == "XCM-228", "it is the same vehicle"


NO_LIST = re.compile(r"\bno\b[^.]*\blist\b")


def test_it_says_once_that_there_is_no_list_for_this_work(shop: Shop) -> None:
    cam_list(shop)
    reply = open_chat(shop, "chat-2", job(work="Front brakes"))
    assert NO_LIST.search(notes(reply))
    assert lines(shop) == {}
    reply = say(shop, "Add pads", add(new("part", "Front brake pads")), name="chat-2")
    assert not NO_LIST.search(notes(reply))


def test_a_shop_without_lists_hears_nothing_of_them(shop: Shop) -> None:
    assert table(shop) == []
    assert "list" not in notes(open_chat(shop, "chat-1", job()))


@pytest.mark.parametrize(
    "message", ["Don't use my cam list", "Should I use my cam list?", "Looks good"]
)
def test_a_no_or_a_question_uses_nothing(shop: Shop, message: str) -> None:
    cam_list(shop)
    open_chat(shop, "chat-2", job(CAMARO | {"engine": ""}))
    for words in (message, "use my cam list"):
        say(shop, message, use(words), name="chat-2")
    assert lines(shop) == {}
    say(shop, USE, use(), name="chat-2")
    assert len(lines(shop)) == len(NAMES)


def test_lines_already_there_are_skipped_and_named(shop: Shop) -> None:
    cam_list(shop)
    mine = add(
        new("part", "Main seal, rear"),  # the same part number as the seal
        new("part", "valve  spring kit"),  # the same name
        new("part", "Hydraulic lifters"),  # the same under another name, and still open
    )
    open_chat(shop, "chat-2", job(CAMARO | {"year": "2012"}, work="Cam and lifters"), mine)
    in_workspace(shop, {"code": "gkt-7781", "unit_price": "44.00"})
    said = notes(say(shop, USE, use(), name="chat-2"))
    found = lines(shop)
    # Its own two first, in their order.
    assert list(found)[2:] == [CAM, LIFTERS, WORK]
    assert found["Main seal, rear"]["unit_price"] == "44.00"
    assert found["Main seal, rear"]["quantity"] == "1"
    assert "seal" in said
    assert "valve spring kit" in said
    assert "took the place of these open lines: hydraulic lifters" in said
    assert "twice" not in said


def test_parts_that_the_ai_adds_beside_the_list_are_not_charged_twice_unseen(shop: Shop) -> None:
    """The AI often starts a quote and adds its own parts in one go."""
    cam_list(shop)
    reply = open_chat(shop, "chat-2", job(), add(new("part", SEAL, part_id="7003")))
    found = [line for line in document(shop)["lines"] if line["description"] == SEAL]
    assert found
    assert len(document(shop)["lines"]) >= len(NAMES), "the list is there"
    assert len(found) == 1 or "twice" in notes(reply)


def test_a_part_that_the_owner_took_off_does_not_come_back(shop: Shop) -> None:
    cam_list(shop)
    open_chat(shop, "chat-2", job())
    say(shop, "No lifters on this one", remove(shop, LIFTERS), name="chat-2")
    assert LIFTERS not in lines(shop)
    say(shop, "It is for Quillax", job(customer="Quillax"), name="chat-2")
    say(shop, "It is a 2011", job(CAMARO | {"year": "2011"}), name="chat-2")
    say(shop, "Thanks", use("use my cam list"), name="chat-2")
    assert LIFTERS not in lines(shop)
    say(shop, USE, use(), name="chat-2")
    assert sorted(lines(shop)) == sorted(NAMES), "unless they ask for the list again"


def test_a_price_that_waits_for_the_owner_still_waits(shop: Shop) -> None:
    """The parts list has a price for the seal, but the owner began to give another."""
    cam_list(shop)
    open_chat(shop, "chat-2", job())
    assert lines(shop)[SEAL]["unit_price"] == "31.00"
    unclear = "The rear main seal is 44 to 46"
    say(shop, unclear, sell(shop, SEAL, "44 to 46"), name="chat-2")
    assert lines(shop)[SEAL].get("held")
    say(shop, "Take the seal off", remove(shop, SEAL), name="chat-2")
    say(shop, USE, use(), name="chat-2")
    seal = lines(shop)[SEAL]
    assert seal["unit_price"] is None
    assert seal["held"]


@pytest.mark.parametrize(("there", "fits"), [(195, True), (196, False)])
def test_a_quote_never_gets_more_than_200_lines(shop: Shop, there: int, fits: bool) -> None:
    cam_list(shop)
    open_chat(shop, "chat-2", job(CAMARO | {"engine": ""}))
    clip = {"kind": "part", "description": "Clip", "quantity": "1", "taxable": True}
    clips = [clip | {"line_id": f"L{n}", "unit_price": "1.00"} for n in range(1, there + 1)]
    in_workspace(shop, lines=clips)
    reply = say(shop, USE, use(), name="chat-2")
    assert len(document(shop)["lines"]) == (200 if fits else there), "all of the list or nothing"
    assert fits or "200" in notes(reply)


# --- Going back a version, and the table -----------------------------------------------

# Every field that 0.13.0 knows. It drops all others, so these can never grow.
OLD_DOCUMENT = word_set(
    "brief customer address vehicle car notes tax_percent hourly_rate card_fee lines taken_off "
    "needs_acceptance"
)
OLD_ENTRY = word_set(
    "line_id kind description code unit quantity unit_price unit_cost markup_percent taxable "
    "hours_confirmed catalogue_id reference expected_code concern source said cost_said held "
    "decision suggested one_set"
)
OLD_SUGGESTED = {"quantity", "unit_price", "source", "jobs", "differs", "cars"}


def as_0_13(values: dict[str, Any]) -> dict[str, Any]:
    """The quote after 0.13.0 has opened and saved it."""
    kept = {key: value for key, value in values.items() if key in OLD_DOCUMENT}
    kept["lines"] = [{k: v for k, v in ln.items() if k in OLD_ENTRY} for ln in kept["lines"]]
    for line in kept["lines"]:
        if likely := line.get("suggested"):
            line["suggested"] = {k: v for k, v in likely.items() if k in OLD_SUGGESTED}
    return kept


def test_a_quote_from_a_list_still_opens_without_the_new_fields(shop: Shop) -> None:
    cam_quote(shop)
    assert as_0_13(document(shop)) == document(shop), "a quote without a list has none of them"
    say(shop, SAVE, save())
    open_chat(shop, "chat-2", job())
    before = lines(shop)
    assert list(before) == NAMES
    old = as_0_13(document(shop))
    (row,) = rows(
        shop.database,
        "UPDATE estimates SET document = CAST(:old AS jsonb)"
        " WHERE id = (SELECT max(id) FROM estimates) RETURNING id",
        old=json.dumps(old),
    )
    opened = shop.client.get(f"{API}/estimates/{row['id']}")
    opened.raise_for_status()
    assert [line["description"] for line in opened.json()["document"]["lines"]] == NAMES
    reply = say(shop, "Show it", ("show_quote", {}), name="chat-2")
    assert reply.count("**needs your price**") == 3
    after = lines(shop)
    assert [suggested(after[name]) for name in NAMES] == ["1", "1", "16", "2", None]
    assert document(shop)["needs_acceptance"] is True


def test_a_list_with_fields_of_a_newer_version_still_works(shop: Shop) -> None:
    cam_list(shop)
    (row,) = table(shop)
    rows(
        shop.database,
        "UPDATE job_lists SET lines = CAST(:lines AS jsonb), car = CAST(:car AS jsonb)",
        lines=json.dumps(newer(row["lines"])),
        car=json.dumps(newer(row["car"])),
    )
    open_chat(shop, "chat-2", job())
    assert list(lines(shop)) == NAMES


def test_the_migration_adds_one_table_and_changes_no_other(fresh_db: str) -> None:
    """So 0.13.0, which doesn't know the table, runs as it did."""
    migrate.downgrade(fresh_db, "0013")
    before = schema(fresh_db)
    migrate.upgrade(fresh_db, "0014")
    after = schema(fresh_db)
    assert before <= after
    assert {name for name, _ in after - before} == {"job_lists"}
    added = [what for _, what in after - before]
    assert not [what for what in added if "FOREIGN KEY" in what]
    # Two lists may have the same name, and the newest counts.
    unique = [what for what in added if "UNIQUE" in what]
    assert len(unique) == 1, "only the one of the primary key"
    migrate.downgrade(fresh_db, "0013")
    assert schema(fresh_db) == before
    migrate.upgrade(fresh_db, "0014")
    assert schema(fresh_db) == after


def test_going_back_deletes_the_lists_and_nothing_else(shop: Shop) -> None:
    cam_list(shop)
    before = records(shop.database)
    assert before["estimates"]
    migrate.downgrade(shop.database, "0013")
    assert records(shop.database) == before
    migrate.upgrade(shop.database)
    assert records(shop.database) == before
    assert table(shop) == []


def test_the_tools_take_only_the_owners_words() -> None:
    for name in ("save_job_list", "use_job_list", "forget_job_list"):
        body = SCHEMAS[name]["input_schema"]
        assert list(body["properties"]) == ["owner_words"], "no name, vehicle or line of the AI's"
        assert body["properties"]["owner_words"]["type"] == "string"
