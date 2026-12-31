"""A list that was used, corrected and saved again (ADR-0048). Invented data only."""

import json
from typing import Any

import pytest
from sqlalchemy import create_engine, text

from tests.integration import test_job_lists as lists
from tests.integration import test_look_up as research
from tests.integration import test_quote_chat as chat
from tests.integration.test_job_lists import (
    CAM,
    CAMARO,
    FORGET,
    LIFTERS,
    MUSTANG,
    NAMES,
    SAVE,
    SEAL,
    SPRINGS,
    USE,
    WORK,
    cam_list,
    say,
)
from tests.integration.test_look_up import FROM_THE_WEB, GASKET, PAGE, Web, found, look
from tests.integration.test_past_invoices import rows
from tests.integration.test_quote_chat import Shop, add, new
from tests.integration.test_workspace import API

shop, web = chat.shop, research.web


@pytest.mark.parametrize("words", ["Make it 12 lifters", "12 lifters, not 16"])
def test_one_changed_part_keeps_the_other_quantities(shop: Shop, words: str) -> None:
    """Nobody accepted them on this quote, but the owner has saved them before."""
    cam_list(shop)
    lists.open_chat(shop, "chat-2", lists.job())
    change = {"line": lists.line_id(shop, LIFTERS), "action": "set_quantity", "quantity": "12"}
    say(shop, words, ("change_line", change), name="chat-2")
    found = lists.lines(shop)
    assert found[LIFTERS]["quantity"] == "12"
    assert lists.suggested(found[SEAL]) == "2", "still only suggested"
    said = lists.notes(say(shop, SAVE, lists.save(), name="chat-2"))
    assert "without a quantity" not in said
    saved = {line["description"]: line["quantity"] for line in lists.table(shop)[-1]["lines"]}
    assert len(lists.table(shop)) == 2
    assert saved == {CAM: "1", SPRINGS: "1", LIFTERS: "12", SEAL: "2", WORK: None}


def test_a_quantity_that_the_ai_changed_is_blank_again(shop: Shop) -> None:
    cam_list(shop)
    lists.open_chat(shop, "chat-2", lists.job())
    change = {"line": lists.line_id(shop, SEAL), "action": "set_quantity", "quantity": "4"}
    say(shop, "Check the seals", ("change_line", change), name="chat-2")
    say(shop, SAVE, lists.save(), name="chat-2")
    saved = {line["description"]: line["quantity"] for line in lists.table(shop)[-1]["lines"]}
    assert (saved[SEAL], saved[LIFTERS]) == (None, "16")


def test_the_list_for_this_vehicle_wins_over_another_with_the_same_name(shop: Shop) -> None:
    cam_list(shop)
    cam_list(shop, "chat-2", MUSTANG)
    lists.open_chat(shop, "chat-3", lists.job(work="Cam and lifters"))
    assert lists.lines(shop) == {}
    said = lists.notes(say(shop, USE, lists.use(), name="chat-3"))
    assert lists.lines(shop)[CAM]["code"] == "XCM-228"
    assert "made for" not in said


def test_asking_for_the_list_that_came_by_itself_says_it_once(shop: Shop) -> None:
    cam_list(shop)
    message = "Cam swap on a 2010 Camaro 6.2L. Use my cam list"
    said = lists.notes(lists.open_chat(shop, "chat-2", lists.job(), lists.use(), message=message))
    assert list(lists.lines(shop)) == NAMES
    assert said.count("cam list") == 1
    assert "already" not in said


def test_the_ai_is_told_what_the_owner_reads(shop: Shop) -> None:
    """It gets the lines at once, so that it doesn't add them again, and never a price."""
    cam_list(shop)
    lists.open_chat(shop, "chat-2", lists.job())
    answer = str(shop.script.requests[-1].messages[-1]["content"])
    assert all(name in answer for name in NAMES)
    assert "31.00" not in answer


def test_a_part_that_the_ai_added_may_be_there_twice(shop: Shop) -> None:
    cam_list(shop)
    extra = add(new("part", "Hydraulic lifters", "16"))
    said = lists.notes(lists.open_chat(shop, "chat-2", lists.job(), extra))
    assert "may be on the quote twice:** lifters" in said
    said = lists.notes(say(shop, "Add a gasket", add(new("part", "Gasket")), name="chat-2"))
    assert "twice" not in said, "once is enough"


def test_a_list_for_the_same_job_means_no_search(web: Web) -> None:
    """ADR-0047: the shop's own list comes first, unless the owner asks for a search."""
    shop = web.shop
    cam_list(shop)
    shop.history.clear()
    lists.open_chat(shop, "chat-2", lists.job())
    say(shop, "What else does it need?", look(), name="chat-2")
    assert web.search.requests == []
    assert GASKET in say(shop, "Look it up", look(), name="chat-2")
    assert len(web.search.requests) == 1


@pytest.mark.parametrize("car", [MUSTANG, CAMARO | {"engine": ""}])
def test_a_list_for_another_vehicle_doesnt_stop_the_search(web: Web, car: dict[str, str]) -> None:
    cam_list(web.shop)
    lists.open_chat(web.shop, "chat-2", lists.job(car))
    assert GASKET in say(web.shop, "What else does it need?", look(), name="chat-2")


# --- After the first review -------------------------------------------------------------


def test_a_part_number_from_the_web_keeps_its_mark_on_the_next_quote(web: Web) -> None:
    shop = web.shop
    web.search.answer = found(("Seal GKT-7781 fits this one", PAGE))
    lists.open_chat(shop, "chat-1", lists.job(), look())
    seal = new("part", "Seal GKT-7781")
    assert FROM_THE_WEB in say(shop, "Go on", add(seal, new("part", LIFTERS)))
    said = lists.notes(say(shop, SAVE, lists.save()))
    assert "from the web, check that it fits: rear main seal" in said or "fits: seal" in said
    reply = lists.open_chat(shop, "chat-2", lists.job())
    assert reply.count(FROM_THE_WEB) == 1
    say(shop, SAVE, lists.save(), name="chat-2")
    assert FROM_THE_WEB in lists.open_chat(shop, "chat-3", lists.job()), "and on the one after"


@pytest.mark.parametrize(
    "message",
    [
        "Delete the cam list parts",
        "Forget the cam list, I'll type the parts myself",
        "Forget the cam list. I'll type the parts myself",
        "Forget my cam list for the Tahoe",
    ],
)
def test_only_plain_words_set_a_list_aside(shop: Shop, message: str) -> None:
    cam_list(shop)
    before = lists.table(shop)
    said = lists.notes(say(shop, message, lists.forget(message)))
    assert lists.table(shop) == before
    assert "still saved" in said
    assert "?" not in said
    say(shop, FORGET, lists.forget())
    assert lists.table(shop)[-1]["set_aside"] is True


def test_a_list_for_a_vehicle_that_has_none_is_not_used(shop: Shop) -> None:
    cam_list(shop)
    lists.open_chat(shop, "chat-2", lists.job(MUSTANG))
    words = "Use my cam list for the Tahoe"
    said = lists.notes(say(shop, words, lists.use(words), name="chat-2"))
    assert lists.lines(shop) == {}
    assert "nothing was added" in said
    assert "camaro" in said


def test_parts_of_two_lists_may_be_there_twice(shop: Shop) -> None:
    cam_list(shop)
    lists.open_chat(shop, "chat-2", lists.job(work="Head gasket"))
    say(shop, "Lifters", add(new("part", "Hydraulic lifters", "16")), name="chat-2")
    words = "Save this as my top end list"
    say(shop, words, lists.save(words), name="chat-2")
    lists.open_chat(shop, "chat-3", lists.job())
    words = "Use my top end list"
    said = lists.notes(say(shop, words, lists.use(words), name="chat-3"))
    assert "may be on the quote twice:** hydraulic lifters" in said


def test_a_vehicle_corrected_on_the_page_loses_the_part_numbers_too(shop: Shop) -> None:
    cam_list(shop)
    lists.open_chat(shop, "chat-2", lists.job())
    mustang = {"car": MUSTANG, "vehicle": "2015 Ford Mustang 5.0L"}
    lists.in_workspace(shop, car=CAMARO | {"year": "2012"}, vehicle="2012 Chevrolet Camaro 6.2L")
    kept = lists.lines(shop)
    assert (kept[CAM]["code"], kept[SEAL]["unit_price"]) == ("XCM-228", "31.00")
    lists.in_workspace(shop, **mustang)
    after = lists.lines(shop)
    assert list(after) == ["Camshaft", *NAMES[1:]]
    assert {line["code"] for line in after.values()} == {""}
    assert after[SEAL]["unit_price"] is None
    # A number that they type now is theirs.
    lists.in_workspace(shop, {"description": "Camshaft XCM-777", "code": "XCM-777"})
    lists.in_workspace(shop, notes="Call first")
    assert lists.lines(shop)["Camshaft XCM-777"]["code"] == "XCM-777"


def test_a_copy_from_the_page_loses_them_too(shop: Shop) -> None:
    cam_list(shop)
    lists.open_chat(shop, "chat-2", lists.job())
    doc = lists.document(shop) | {"car": MUSTANG, "vehicle": "2015 Ford Mustang 5.0L"}
    made = shop.client.post(API + "/estimates", json=doc).raise_for_status().json()
    assert {line["code"] for line in made["document"]["lines"]} == {""}


def test_a_page_that_drops_the_new_field_breaks_nothing(shop: Shop) -> None:
    cam_list(shop)
    lists.open_chat(shop, "chat-2", lists.job())
    (row,) = rows(shop.database, "SELECT id FROM estimates ORDER BY id DESC LIMIT 1")
    path = f"{API}/estimates/{row['id']}"
    opened = shop.client.get(path).json()
    for line in opened["document"]["lines"]:
        assert line.pop("listed")
    opened["document"] |= {"car": MUSTANG, "vehicle": "2015 Ford Mustang 5.0L"}
    body = {key: opened[key] for key in ("generation", "document")}
    shop.client.put(path, json=body).raise_for_status()
    assert lists.lines(shop)[CAM]["code"] == "XCM-228", "it can't know where it came from"
    assert "**needs" in say(shop, "Show it", ("show_quote", {}), name="chat-2")


def test_the_reply_shows_the_work_that_it_saved(shop: Shop) -> None:
    """Without a customer on the quote nobody knows that this is a name, so they can see it."""
    ask = "Cam swap for Quillax"
    lists.open_chat(shop, "chat-1", lists.job(work=ask), add(new("part", SEAL)), message=ask)
    assert "cam swap for quillax" in lists.notes(say(shop, SAVE, lists.save()))


def stored(shop: Shop, **values: Any) -> None:
    """A row as nobody should have saved it."""
    line = {"kind": "part", "description": "Seal", "code": "", "unit": "", "quantity": "2"}
    row = {"name": "cam list", "work": "Cam swap", "car": CAMARO, "lines": [line]} | values
    row |= {key: json.dumps(row[key]) for key in ("car", "lines")}
    add_row = "INSERT INTO job_lists (name, work, car, lines, set_aside) VALUES "
    add_row += "(:name, :work, CAST(:car AS jsonb), CAST(:lines AS jsonb), false)"
    engine = create_engine(shop.database)
    with engine.begin() as connection:
        connection.execute(text(add_row), row)
    engine.dispose()


HUGE = {"kind": "part", "description": "Seal GKT-7781", "code": "GKT-7781", "unit": ""}


@pytest.mark.parametrize(
    "values",
    [
        {"name": "very " * 60 + "list"},
        {"name": ""},
        {"work": ""},
        {"car": None},
        {"car": []},
        {"car": {"year": "soon"}},
        {"lines": None},
        {"lines": 7},
        {"lines": {"a": 1}},
        {"lines": [None]},
        {"lines": []},
        {"lines": [HUGE | {"quantity": "99999999"}] * 9},
        {"lines": [HUGE | {"quantity": "1"}] * 201},
        {"lines": [HUGE | {"quantity": "NaN"}]},
    ],
)
def test_no_stored_list_stops_a_new_quote(shop: Shop, values: dict[str, Any]) -> None:
    stored(shop, **values)
    lists.open_chat(shop, "chat-1", lists.job())
    assert lists.document(shop)["brief"] == "Cam swap"
    say(shop, "Add bolts", add(new("part", "Cam bolts")))
    assert "Cam bolts" in [line["description"] for line in lists.document(shop)["lines"]]


def test_a_name_that_is_too_long_is_not_saved(shop: Shop) -> None:
    lists.cam_quote(shop)
    words = f"Save this as my {'-'.join(['very'] * 5)} {' '.join(['v' * 30] * 5)} list"
    assert "160" in lists.notes(say(shop, words, lists.save(words)))
    assert lists.table(shop) == []


@pytest.mark.parametrize(
    "message",
    ['Save this as "cam list"', "Can you save this as my cam list?", f"{SAVE}. No rush"],
)
def test_other_ways_to_say_save(shop: Shop, message: str) -> None:
    lists.cam_quote(shop)
    say(shop, message, lists.save(message))
    (row,) = lists.table(shop)
    assert row["name"] == "cam list"


def test_a_list_that_cant_be_added_is_named(shop: Shop) -> None:
    stored(shop, lines=[HUGE | {"quantity": "99999999"}] * 9)
    said = lists.notes(lists.open_chat(shop, "chat-1", lists.job()))
    assert "your “cam list” couldn't be added" in said
    assert lists.lines(shop) == {}


def test_a_number_typed_into_the_name_stays_when_the_vehicle_is_corrected(shop: Shop) -> None:
    cam_list(shop)
    lists.open_chat(shop, "chat-2", lists.job())
    mustang = {"car": MUSTANG, "vehicle": "2015 Ford Mustang 5.0L"}
    lists.in_workspace(shop, {"description": "Camshaft XCM-777"}, **mustang)
    found = lists.lines(shop)
    assert found["Camshaft XCM-777"]["code"] == ""
    assert "XCM-228" not in json.dumps(lists.document(shop)), "also not in what the line remembers"
