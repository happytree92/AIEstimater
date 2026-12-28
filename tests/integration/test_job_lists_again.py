"""A list that was used, corrected and saved again (ADR-0048). Invented data only."""

import pytest

from tests.integration import test_job_lists as lists
from tests.integration import test_look_up as research
from tests.integration import test_quote_chat as chat
from tests.integration.test_job_lists import (
    CAM,
    CAMARO,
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
from tests.integration.test_look_up import GASKET, Web, look
from tests.integration.test_quote_chat import Shop, add, new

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
