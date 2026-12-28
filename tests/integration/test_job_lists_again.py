"""A list that was used, corrected and saved again (ADR-0048). Invented data only."""

import pytest

from tests.integration import test_job_lists as lists
from tests.integration import test_quote_chat as chat
from tests.integration.test_job_lists import CAM, LIFTERS, SAVE, SEAL, SPRINGS, WORK, cam_list, say
from tests.integration.test_quote_chat import Shop

shop = chat.shop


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
