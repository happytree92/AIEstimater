"""How a line that waits is free again (roadmap 2.6): by the owner's words, not by the AI's.

A scripted model plays the AI. Invented data only.
"""

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_held_lines import NEEDS_HOURS
from tests.integration.test_ordinary_answers import (
    CLUTCH,
    KIT,
    LISTED_KIT,
    PLUGS,
    REMOVE,
    WHEEL,
    cost,
    hours,
    markup,
    quantity,
    row,
    sell,
    start,
    told,
    waits,
)
from tests.integration.test_prices_left_out import SUPPLIED, note
from tests.integration.test_quote_chat import Call, Shop, add, new
from tests.integration.test_refusals_hold import SHOW
from tests.integration.test_workspace import API

shop = chat.shop


def discount(shop: Shop, *lines: dict[str, str]) -> None:
    """The kit is $450, and then the owner wants something else for it."""
    start(shop, KIT, *lines)
    told(shop, "go 450 on the kit", sell("go 450 on the kit"))
    told(shop, "knock $50 off the kit", sell("$50 off"))
    assert waits(shop)


# --- The old price stays --------------------------------------------------------------------------

STAYS = [
    *("never mind", "Nevermind, leave it", "leave it", "leave the kit as it was", "as it was"),
    *("keep the old price", "never mind keep the old price", "keep it", "same as before"),
    *("nah leave the kit alone", "never mind the $50 off, keep the old price", "yes, keep it"),
    "never mind the discount. he pays by card",
]


@pytest.mark.parametrize("message", STAYS)
def test_the_owner_takes_the_change_back(shop: Shop, message: str) -> None:
    discount(shop, WHEEL)
    refused, reply = told(shop, message, sell(message))
    assert refused == [False]
    assert "| 1 | $450.00 | $450.00 | You wrote “go 450 on the kit” |" in reply
    assert note(reply) == ""
    told(shop, "it runs me 285", cost("runs me 285"))
    assert "| $450.00 | $450.00 |" in row(shop), "it is the owner's price as before"


@pytest.mark.parametrize(
    "message",
    [
        *("don't keep the old price", "leave it, but take 20 off", "keep it under 400"),
        *("leave it open", "never mind the old price", "should we keep the old price?"),
        *("leave the flywheel as it was", "not the same as before", "keep it cheap"),
    ],
)
def test_other_words_dont_take_it_back(shop: Shop, message: str) -> None:
    discount(shop, WHEEL)
    refused, _ = told(shop, message, sell(message))
    assert refused == [True]
    assert waits(shop)


@pytest.mark.parametrize(
    ("question", "free"),
    [
        ("Should the old price stay?", True),
        ("Ok. Do you want to keep the kit as it was?", True),
        ("Keep the old price, or a new one?", False),
        ("Should I keep the discount?", False),
        ("Should the flywheel stay at the old price?", False),
        ("Anything else?", False),
    ],
)
def test_a_yes_counts_for_the_question_before_it(shop: Shop, question: str, free: bool) -> None:
    discount(shop, WHEEL)
    shop.say("hm", question)
    refused, _ = told(shop, "yep", sell("yep"))
    assert refused == [not free]
    assert waits(shop) is not free


def test_a_list_price_and_hours_come_back_too(shop: Shop) -> None:
    start(shop, LISTED_KIT, CLUTCH)
    told(shop, "figure 8 hours", hours("figure 8 hours", "L2"))
    calls = [sell("the kit is 600 to 650"), hours("9 or 10 hours", "L2")]
    told(shop, "the kit is 600 to 650, 9 or 10 hours", *calls)
    assert waits(shop)
    assert NEEDS_HOURS in row(shop, 2)
    calls = [sell("leave both as they were"), hours("leave both as they were", "L2")]
    refused, reply = told(shop, "leave both as they were", *calls)
    assert refused == [False, False]
    assert "| $680.00 | $680.00 | Parts list |" in reply
    assert "| 8 hr |" in reply


def test_words_that_change_nothing_hold_nothing(shop: Shop) -> None:
    start(shop, LISTED_KIT)
    told(shop, "leave it as it is", sell("leave it as it is"))
    assert "$680.00" in row(shop)


# --- "Keep it", with a new number in the same message, on a line that isn't held ----------------

KEEP = "leave the rest the same"
OTHER_CAR: Call = (
    "set_job",
    chat.job()[1] | {"year": 2012, "make": "Ram", "model": "1500", "engine": ""},
)


def priced(shop: Shop) -> None:
    """Kit $500 and flywheel $320 to the customer, clutch 6 hours, and 8 plugs without a price."""
    start(shop, KIT, WHEEL, CLUTCH, new("part", "Spark plugs", "8"))
    told(shop, "8 plugs", quantity("8", "L4"))
    calls = [sell("kit is 500"), sell("flywheel 320", "L2"), hours("6 hours", "L3")]
    assert told(shop, "kit is 500, flywheel 320, 6 hours", *calls)[0] == [False] * 3


@pytest.mark.parametrize(
    ("message", "call", "position", "charged"),
    [
        (f"8 hours, {KEEP}", hours("8 hours", "L3"), 3, "| 8 hr |"),
        ("same price, 9 hours", hours("9 hours", "L3"), 3, "| 9 hr |"),
        ("8 hours and never mind the belt", hours("8 hours", "L3"), 3, "| 8 hr |"),
        ("never mind, make it 450", sell("make it 450"), 1, "| $450.00 |"),
        ("go 8 on the kit, leave the flywheel as it is", sell("go 8"), 1, "| $8.00 |"),
    ],
)
def test_a_new_number_beside_keep_it_is_read(
    shop: Shop, message: str, call: Call, position: int, charged: str
) -> None:
    priced(shop)
    assert told(shop, message, call)[0] == [False]
    assert charged in row(shop, position)


@pytest.mark.parametrize("held", [False, True])
@pytest.mark.parametrize("message", ["leave it. call me at 5", "leave it, he paid 200 already"])
def test_a_number_quoted_with_keep_it_is_not_the_price(
    shop: Shop, message: str, held: bool
) -> None:
    """The AI quotes the whole message, so the number may be about anything."""
    priced(shop)
    if held:
        told(shop, "knock 40 off the kit", sell("40 off"))
    refused, reply = told(shop, message, sell(message))
    assert refused == [True]
    assert "**Total" not in reply
    assert waits(shop)


def test_a_new_cost_beside_keep_it_is_read(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, "kit runs me 285", cost("runs me 285"))
    refused, reply = told(shop, f"kit runs me 300 now, {KEEP}", cost("runs me 300 now"))
    assert refused == [False]
    assert "| $375.00 | $375.00 |" in reply


@pytest.mark.parametrize(
    ("message", "words", "again", "position", "charged"),
    [
        (f"8 hours, {KEEP}", KEEP, hours("8 hours", "L3"), 3, "| 8 hr |"),
        ("never mind, make it 450", "never mind", sell("450"), 1, "| $450.00 |"),
        ("never mind, make it 450", "never mind, make it 450", sell("450"), 1, "| $450.00 |"),
        (f"8 hours, {KEEP}", f"8 hours, {KEEP}", hours("8 hours", "L3"), 3, "| 8 hr |"),
        ("kit runs me 510 now, leave it", "leave it", cost("510"), 1, None),
        ("leave it, but take 20 off", "leave it", sell("take 20 off"), 1, None),
        ("leave it, but take 20 off", "take 20 off", sell("take 20 off"), 1, None),
        ("never mind, make it four fifty", "never mind", sell("four fifty"), 1, None),
        ("keep the old price, or 440 to 460", "keep the old price", sell("460"), 1, None),
    ],
)
@pytest.mark.parametrize("retry", [False, True])
def test_the_keep_half_alone_is_refused(
    shop: Shop,
    message: str,
    words: str,
    again: Call,
    position: int,
    charged: str | None,
    retry: bool,
) -> None:
    """The line waits. If the AI then passes the number, that one counts."""
    first = hours(words, "L3") if position == 3 else sell(words)
    priced(shop)
    refused, _ = told(shop, message, *([first, again] if retry else [first]))
    assert refused == ([True, charged is None] if retry else [True])
    assert (charged if retry and charged else "you wrote “") in row(shop, position)


@pytest.mark.parametrize("order", [1, -1], ids=["the number first", "keep first"])
@pytest.mark.parametrize(
    ("message", "calls", "rows"),
    [
        (
            f"go 450 on that, {KEEP}",
            [sell("450"), sell(KEEP, "L2"), hours(KEEP, "L3")],
            ["$450.00", "$320.00", "| 6 hr |"],
        ),
        (
            f"8 hours, {KEEP}",
            [hours("8 hours", "L3"), sell(KEEP), sell(KEEP, "L2")],
            ["$500.00", "$320.00", "| 8 hr |"],
        ),
        (
            "keep the kit the same, plugs are 12 each",
            [sell("12 each", "L4"), sell("keep the kit the same")],
            ["$500.00", "$320.00", "| 6 hr |", "$12.00"],
        ),
        (
            "keep the kit, plugs are 12 each",
            [sell("12 each", "L4")],
            ["$500.00", "$320.00", "| 6 hr |", "$12.00"],
        ),
    ],
)
def test_a_number_for_one_line_keeps_the_others(
    shop: Shop, message: str, calls: list[Call], rows: list[str], order: int
) -> None:
    priced(shop)
    told(shop, message, *calls[::order])
    for position, charged in enumerate(rows, 1):
        assert charged in row(shop, position)


@pytest.mark.parametrize("again", [False, True])
def test_keep_it_said_again_after_the_other_line_has_the_number(shop: Shop, again: bool) -> None:
    priced(shop)
    calls = [sell(KEEP, "L2"), sell("450"), *([sell(KEEP, "L2")] if again else [])]
    refused, _ = told(shop, f"go 450 on that, {KEEP}", *calls)
    assert refused == [True, False, False][: len(calls)]
    assert "$320.00" in row(shop, 2)


@pytest.mark.parametrize("message", ["leave it", "never mind", "keep the old price"])
def test_a_plain_keep_it_changes_nothing(shop: Shop, message: str) -> None:
    priced(shop)
    refused, reply = told(shop, message, sell(message), hours(message, "L3"))
    assert refused == [False, False]
    assert "you wrote “" not in reply
    assert "$500.00" in row(shop, 1)
    assert "| 6 hr |" in row(shop, 3)


@pytest.mark.parametrize(
    ("message", "words", "free"),
    [
        ("never mind, make it four sixty", "never mind", False),
        ("forget the four fifty, keep the old price", "keep the old price", True),
    ],
)
def test_another_unclear_price_doesnt_bring_the_old_one_back(
    shop: Shop, message: str, words: str, free: bool
) -> None:
    priced(shop)
    told(shop, "sell the kit for four fifty", sell("four fifty"))
    assert told(shop, message, sell(words))[0] == [not free]
    assert waits(shop) is not free


def test_the_price_for_another_quantity_doesnt_come_back(shop: Shop) -> None:
    discount(shop)
    told(shop, "make it 2", quantity("2"))
    refused, _ = told(shop, "keep the old price", sell("keep the old price"))
    assert refused == [True]
    assert waits(shop)


# --- The line changed in the workspace while it waited --------------------------------------------


def in_the_workspace(shop: Shop, line: dict[str, object], **document: object) -> None:
    """The page saves the whole quote, with these changes. Twice, as it never reads it again."""
    path = f"{API}/estimates/{shop.client.get(API + '/estimates').json()[0]['id']}"
    opened = shop.client.get(path).json()
    opened["document"]["lines"][0].update(line)
    opened["document"].update(document)
    for notes in ("", "call first"):
        opened["document"]["notes"] = notes
        body = {"generation": opened["generation"], "document": opened["document"]}
        saved = shop.client.put(path, json=body)
        saved.raise_for_status()
        opened["generation"] = saved.json()["generation"]


def one_set(shop: Shop) -> None:
    """The plugs are $96 for the set, until the owner wants something off."""
    start(shop, new("part", "Spark plugs"), CLUTCH)
    told(shop, "96 for the plugs, 6 hours", sell("96 for the plugs"), hours("6 hours", "L2"))
    told(shop, "knock 10 off the plugs", sell("knock 10 off"))
    assert waits(shop)


@pytest.mark.parametrize("message", ["never mind", "keep the old price", "never mind the 10"])
@pytest.mark.parametrize(
    "line",
    [
        {"quantity": "8"},
        {"description": "Ignition coils"},
        {"code": "QVX-1"},
        {"kind": "material"},
    ],
    ids=lambda line: next(iter(line)),
)
def test_a_line_that_changed_in_the_workspace_never_gets_its_old_price(
    shop: Shop, line: dict[str, object], message: str
) -> None:
    one_set(shop)
    in_the_workspace(shop, line)
    refused, reply = told(shop, message, sell(message), SHOW)
    assert refused[0]
    assert "**Total" not in reply
    assert "$96.00" not in row(shop)
    assert waits(shop)
    assert told(shop, "it runs me 5", cost("it runs me 5"))[0] == [True], "they had a price"
    assert told(shop, "12 each", sell("12 each"))[0] == [False]
    assert "$12.00" in row(shop)


@pytest.mark.parametrize(
    "change", [{"notes": "Call first"}, {"customer": "J. Example"}, {"vehicle": "2016 Mustang"}]
)
def test_the_old_price_comes_back_after_another_edit(shop: Shop, change: dict[str, str]) -> None:
    """The owner's own price doesn't depend on the vehicle."""
    one_set(shop)
    in_the_workspace(shop, {"taxable": True, "quantity": "1.00"}, **change)
    assert told(shop, "never mind", sell("never mind"))[0] == [False]
    assert "| $96.00 | $96.00 |" in row(shop)


def test_hours_dont_come_back_for_other_work(shop: Shop) -> None:
    start(shop, CLUTCH)
    told(shop, "6 hours", hours("6 hours", "L1"))
    told(shop, "make it 8 or 9 hours", hours("8 or 9 hours", "L1"))
    in_the_workspace(shop, {"description": "Replace flywheel"})
    assert told(shop, "keep the old hours", hours("keep the old hours", "L1"))[0] == [True]
    assert NEEDS_HOURS in row(shop)


def test_the_first_quantity_again_brings_nothing_back(shop: Shop) -> None:
    one_set(shop)
    in_the_workspace(shop, {"quantity": "8"})
    in_the_workspace(shop, {"quantity": "1"})
    assert told(shop, "never mind", sell("never mind"))[0] == [True]
    assert waits(shop)


def test_a_price_typed_and_cleared_again_brings_nothing_back(shop: Shop) -> None:
    """The page still has what the line said before it waited, but the saved quote doesn't."""
    one_set(shop)
    path = f"{API}/estimates/{shop.client.get(API + '/estimates').json()[0]['id']}"
    opened = shop.client.get(path).json()
    line = opened["document"]["lines"][0]
    for change in ({"unit_price": "5"}, {"quantity": "8"}, {"unit_price": None}):
        line.update(change)
        body = {"generation": opened["generation"], "document": opened["document"]}
        opened["generation"] = shop.client.put(path, json=body).json()["generation"]
    assert told(shop, "never mind", sell("never mind"))[0] == [True]
    assert waits(shop)


@pytest.mark.parametrize("where", ["page", "chat", "nowhere"])
def test_a_suggested_price_doesnt_come_back_for_another_vehicle(shop: Shop, where: str) -> None:
    chat.past_clutch_job(shop)
    start(shop, new("part", "Pilot bearing"))
    assert "Suggested from" in row(shop)
    told(shop, "knock 2 off the bearing", sell("knock 2 off"))
    assert waits(shop)
    if where == "page":
        in_the_workspace(shop, {}, vehicle="2012 Ram 1500", car=None)
    elif where == "chat":
        told(shop, "it's a 2012 Ram 1500", OTHER_CAR)
    refused, _ = told(shop, "keep the old price", sell("keep the old price"))
    assert refused == [where != "nowhere"]
    assert waits(shop) is (where != "nowhere")


@pytest.mark.parametrize(
    "steps",
    [
        [REMOVE, add(new("part", "Spark plugs", "8"))],
        [REMOVE, add(new("part", "Iridium spark plugs"))],
        [REMOVE, add(new("part", "Spark plugs"))],
        [SUPPLIED, REMOVE, add(new("part", "Spark plugs"))],
        [SUPPLIED, REMOVE, add(new("part", "Spark plugs", "8"))],
    ],
    ids=["another quantity", "another part", "the same", "supplied", "supplied, quantity"],
)
@pytest.mark.parametrize("message", ["never mind", "keep the old price"])
def test_a_line_that_was_taken_off_never_gets_its_old_price(
    shop: Shop, steps: list[Call], message: str
) -> None:
    start(shop, new("part", "Spark plugs"))
    told(shop, "96 for the plugs", sell("96 for the plugs"))
    told(shop, "knock 10 off the plugs", sell("knock 10 off"))
    told(shop, "8 of them, take it off and put it back", *steps)
    assert waits(shop)
    refused, reply = told(shop, message, sell(message), SHOW)
    assert refused[0]
    assert "**Total" not in reply
    assert waits(shop)
    assert told(shop, "it runs me 5", cost("it runs me 5"))[0] == [True], "they had a price"
    assert told(shop, "12 each", sell("12 each"))[0] == [False]
    assert "$12.00" in row(shop)


@pytest.mark.parametrize("work", ["Replace flywheel", "Replace clutch"])
def test_suggested_hours_dont_come_back_for_other_work(shop: Shop, work: str) -> None:
    chat.past_clutch_job(shop)
    start(shop, CLUTCH)
    assert "| 11 hr |" in row(shop)
    told(shop, "make it 10 to 12 hours", hours("10 to 12 hours", "L1"))
    told(shop, f"the work is: {work}", chat.job(work=work))
    refused, _ = told(shop, "keep the old hours", hours("keep the old hours", "L1"))
    assert refused == [work != "Replace clutch"]
    assert (NEEDS_HOURS in row(shop)) is refused[0]


# --- A line that waits since an earlier version, or since a message that is gone ------------------


def saved_by_0_11_0(shop: Shop) -> None:
    """That version kept only this mark on a line that waited for a selling price."""
    start(shop, LISTED_KIT, CLUTCH)
    told(shop, "6 hours", hours("6 hours", "L2"))
    blank = {"unit_price": None, "unit_cost": None, "markup_percent": None}
    in_the_workspace(shop, blank | {"source": "Waiting for a selling price"})
    assert waits(shop)


def test_a_cost_alone_doesnt_finish_a_line_of_0_11_0(shop: Shop) -> None:
    saved_by_0_11_0(shop)
    for message in ("my cost is 285", "it runs me 285"):
        refused, reply = told(shop, message, cost(message))
        assert refused == [True]
        assert "**Total" not in reply
        assert waits(shop)
    assert told(shop, "never mind", sell("never mind"))[0] == [True], "nobody knows the old price"


@pytest.mark.parametrize(
    ("message", "call", "charged"),
    [
        ("sell it for 450", sell("sell it for 450"), "$450.00"),
        ("it runs me 285, just do cost plus markup", markup("it runs me 285"), "$356.25"),
    ],
)
def test_the_owner_settles_a_line_of_0_11_0(
    shop: Shop, message: str, call: Call, charged: str
) -> None:
    saved_by_0_11_0(shop)
    assert told(shop, message, call)[0] == [False]
    assert f"| {charged} | {charged} |" in row(shop)


@pytest.mark.parametrize(
    ("message", "charged"), [("never mind", "$680.00"), ("keep the old price", "$680.00")]
)
def test_the_old_price_comes_back_in_a_chat_that_was_cut_short(
    shop: Shop, message: str, charged: str
) -> None:
    """The owner edited an earlier message, so the one that holds the line is gone."""
    start(shop, LISTED_KIT)
    for filler in ("he pays by card", "ok thanks"):
        shop.say(filler, "Noted.")
    told(shop, "knock 40 off the kit", sell("40 off"))
    del shop.history[2:]
    assert told(shop, message, sell(message))[0] == [False]
    assert f"| {charged} | {charged} |" in row(shop)


def test_a_price_counts_in_a_chat_that_was_cut_short(shop: Shop) -> None:
    start(shop, LISTED_KIT)
    for filler in ("he pays by card", "ok thanks"):
        shop.say(filler, "Noted.")
    told(shop, "knock 40 off the kit", sell("40 off"))
    del shop.history[2:]
    assert told(shop, "so 640", sell("so 640"))[0] == [False]
    assert "$640.00" in row(shop)


# --- An older number, in a later reply -----------------------------------------------------------

LOWER = "kit is 450 with a $50 discount"


@pytest.mark.parametrize("words", ["450", "kit is 450"])
@pytest.mark.parametrize(
    ("message", "before"),
    [
        (LOWER, [sell("450")]),
        (LOWER, [sell("450"), sell("$50 discount")]),
        (LOWER, [sell("$50 discount")]),
        ("kit is 450. 400 if he pays cash", [SHOW]),
        ("kit is 450. make it a C-note and change", [sell("a C-note and change")]),
    ],
)
def test_the_ai_cant_settle_it_with_a_number_from_the_same_message(
    shop: Shop, message: str, before: list[Call], words: str
) -> None:
    start(shop, KIT)
    told(shop, message, *before)
    assert waits(shop)
    refused, reply = told(shop, "he pays by card", sell(words))
    assert refused == [True]
    assert "**Total" not in reply
    assert waits(shop)


def test_the_other_number_cant_settle_it_either(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, "kit is 450. 400 if he pays cash", SHOW)
    for message in ("ok thanks", "never mind"):
        assert told(shop, message, sell("400"))[0] == [True]
        assert waits(shop)


def test_the_ai_cant_settle_the_hours_or_a_cost_that_way(shop: Shop) -> None:
    start(shop, KIT, CLUTCH)
    told(shop, "clutch 9 hours, knock 1 hour off for the lift", hours("9 hours", "L2"))
    assert told(shop, "he pays by card", hours("clutch 9 hours", "L2"))[0] == [True]
    assert NEEDS_HOURS in row(shop, 2)
    told(shop, "kit runs me 285 with a $20 discount", cost("runs me 285"))
    assert told(shop, "cost plus markup", markup("runs me 285"))[0] == [True]
    assert waits(shop)


@pytest.mark.parametrize(
    ("message", "words", "charged"),
    [
        ("yes, 450", "450", "$450.00"),
        ("so 400 then", "so 400 then", "$400.00"),
        ("never mind the discount", "never mind the discount", "$450.00"),
        ("never mind the discount", "kit is 450", "$450.00"),
        ("never mind the $50 discount", "kit is 450", "$450.00"),
    ],
)
@pytest.mark.parametrize("first", ["450", "$50 discount"])
def test_the_owner_says_which_number_counts(
    shop: Shop, first: str, message: str, words: str, charged: str
) -> None:
    start(shop, KIT)
    told(shop, LOWER, sell(first))
    calls = [sell(words)]
    if first != "450" and words.startswith("never mind"):
        calls.append(sell("kit is 450"))  # the line had no price before that message
    refused, reply = told(shop, message, *calls)
    assert not any(refused)
    assert f"| {charged} | {charged} |" in reply


def test_another_change_with_it_is_still_open(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, LOWER, sell("450"))
    for message in ("never mind the discount, make it 20 off", "never mind the $40 discount"):
        assert told(shop, message, sell("kit is 450"))[0] == [True]
        assert waits(shop)


def test_what_the_ai_left_out_can_still_follow_in_the_next_reply(shop: Shop) -> None:
    """What the message says about other lines, and one clear cost, leave the price as it is."""
    start(shop, KIT, WHEEL, CLUTCH)
    shop.say("kit costs me 285, sell it for 450, flywheel 320, clutch 9 hours", "Which car?")
    calls = [sell("sell it for 450"), cost("kit costs me 285")]
    calls += [sell("flywheel 320", "L2"), hours("9 hours", "L3")]
    refused, reply = told(shop, "2015 Mustang GT", *calls)
    assert refused == [False] * 4
    # 450 + 320 + 900, plus 10 % tax.
    assert "**Total $1,837.00**" in reply


def test_cost_plus_markup_settles_an_unclear_price_beside_the_cost(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, "kit costs me 285, sell it for four fifty", sell("four fifty"))
    refused, reply = told(shop, "just cost plus markup", markup("kit costs me 285"))
    assert refused == [False]
    assert "| $356.25 | $356.25 |" in reply


# --- The number that holds the line, said again beside "keep it" ----------------------------------


def waiting(shop: Shop) -> None:
    """The kit was $680 and the clutch 6 hours. Now both wait, for a price, a cost or hours."""
    start(shop, LISTED_KIT, CLUTCH)
    told(shop, "clutch 6 hours", hours("6 hours", "L2"))


LATER = "kit is 450. 400 if he pays cash"
LESS_TIME = "clutch 9 hours, knock 1 hour off for the lift"
NINE = hours("9 hours", "L2")
MY_COST = "kit runs me 450. it runs me 430 if I pay cash"

REPEATED = [
    (LATER, SHOW, f"450, {KEEP}", sell("450"), "$450.00"),
    (LATER, SHOW, f"{KEEP}, 450", sell("450"), "$450.00"),
    (LOWER, sell("450"), f"450, {KEEP}", sell("450"), "$450.00"),
    (LOWER, sell("$50 discount"), f"450 and {KEEP}", sell("450"), "$450.00"),
    (LOWER, sell("450"), "never mind, 450", sell("450"), "$450.00"),
    ("make the kit 450 or 460", sell("450 or 460"), f"450, {KEEP}", sell("450"), "$450.00"),
    ("sell the kit for four fifty", sell("four fifty"), f"four fifty, {KEEP}", None, ""),
    (LESS_TIME, NINE, f"9 hours, {KEEP}", NINE, "| 9 hr |"),
    (MY_COST, SHOW, f"450 is my cost, {KEEP}", cost("450 is my cost"), "$562.50"),
]


@pytest.mark.parametrize("tried", ["all of it", "only keep", "nothing", "keep, then the number"])
@pytest.mark.parametrize(("first", "hold", "message", "number", "charged"), REPEATED)
def test_a_number_said_again_beside_keep_it_is_not_taken_back(
    shop: Shop, first: str, hold: Call, message: str, number: Call | None, charged: str, tried: str
) -> None:
    """The old value never returns in silence. The number itself can still settle the line."""
    is_time = "hours" in first
    position, line, old = (2, "L2", "| 6 hr |") if is_time else (1, "L1", "$680.00")
    keep = "never mind" if "never mind" in message else KEEP

    def call(words: str) -> Call:
        return hours(words, line) if is_time else sell(words)

    waiting(shop)
    told(shop, first, hold)
    calls = {
        "all of it": [call(message)],
        "only keep": [call(keep)],
        "nothing": [SHOW],
        "keep, then the number": [call(keep), number or call(keep)],
    }[tried]
    refused, reply = told(shop, message, *calls)
    assert old not in row(shop, position)
    if tried == "keep, then the number" and number:
        assert refused == [True, False]
        assert charged in row(shop, position)
        return
    if tried != "nothing":
        assert all(refused)
    assert "**Total" not in reply
    assert "you wrote “" in row(shop, position)


@pytest.mark.parametrize(
    ("first", "hold", "message", "number", "charged"), [case for case in REPEATED if case[3]]
)
def test_that_number_alone_settles_the_line(
    shop: Shop, first: str, hold: Call, message: str, number: Call, charged: str
) -> None:
    waiting(shop)
    told(shop, first, hold)
    assert told(shop, message, number)[0] == [False]
    assert charged in row(shop, 2 if "hours" in first else 1)


@pytest.mark.parametrize(
    "message",
    [
        *("never mind the 450, keep the old price", "forget the $450, leave it as it was"),
        *("not 450, keep the old price", "keep the old price, forget the 450"),
        *("never mind", KEEP, "never mind the $50 off, keep the old price"),
        "never mind the 450 bucks, leave the kit alone",
    ],
)
def test_a_number_that_is_rejected_there_brings_the_old_price_back(
    shop: Shop, message: str
) -> None:
    waiting(shop)
    told(shop, LOWER, sell("$50 discount"))
    assert told(shop, message, sell(message))[0] == [False]
    assert "| $680.00 | $680.00 |" in row(shop)


@pytest.mark.parametrize(
    "message",
    [
        *("don't forget the 450, leave the rest the same", "why not 450? leave the rest the same"),
        *("never mind the 50, 450, leave the rest the same", "forget it, 450, keep the old hours"),
        *("never mind the 450 or so, 450 it is, keep the old hours",),
        "forget the 450 is for cash, leave the rest the same",
    ],
)
def test_words_that_only_look_like_a_rejection_are_asked_about(shop: Shop, message: str) -> None:
    waiting(shop)
    told(shop, LOWER, sell("$50 discount"))
    assert told(shop, message, sell(message))[0] == [True]
    assert waits(shop)


@pytest.mark.parametrize("words", ["all of it", "only keep", "keep twice", "only the number", ""])
@pytest.mark.parametrize("last", [f"450, {KEEP}", f"{KEEP}, 450", "450, no discount"])
@pytest.mark.parametrize(
    "first",
    [
        *("kit is 450 less 25 for the core", "450 minus 20 for cash", "450 less a few bucks"),
        *("450 minus 10%", "450 off the truck", "9 hours less 1 for the lift"),
    ],
)
def test_a_number_that_was_changed_before_is_not_taken_back(
    shop: Shop, first: str, last: str, words: str
) -> None:
    """In the first message it goes with a change. Now it stands alone, so it is no old one."""
    start(shop, KIT, CLUTCH)
    told(shop, "kit is 508, 6 hours", sell("kit is 508"), hours("6 hours", "L2"))
    position, number, old = (
        (2, "9 hours", "| 6 hr |") if "hours" in first else (1, "450", "| $508.00 |")
    )
    message = last.replace("450", number)

    def call(quote: str) -> Call:
        return hours(quote, "L2") if position == 2 else sell(quote)

    told(shop, first, call(first))
    assert "you wrote “" in row(shop, position)
    keep = "no discount" if "discount" in last else KEEP
    quotes = {"all of it": [message], "only keep": [keep], "keep twice": [keep, keep]}
    calls = [call(quote) for quote in quotes.get(words, [number] if words else [])]
    _, reply = told(shop, message, *(calls or [SHOW]))
    assert old not in row(shop, position)
    charged = "| 9 hr |" if position == 2 else "| $450.00 |"
    assert "**Total" not in reply or charged in row(shop, position)


@pytest.mark.parametrize("message", ["never mind the 40", "never mind the 40 off"])
def test_the_change_itself_can_still_be_taken_back(shop: Shop, message: str) -> None:
    changed(shop)
    assert told(shop, message, sell(message))[0] == [False]
    assert "| $508.00 |" in row(shop)


def test_a_number_for_another_line_is_not_lost_with_it(shop: Shop) -> None:
    """The kit gets its price back, and the reply still says that nothing took the 450."""
    start(shop, LISTED_KIT, WHEEL)
    told(shop, "flywheel 320", sell("flywheel 320", "L2"))
    told(shop, LOWER, sell("$50 discount"))
    told(shop, "keep the kit the same, flywheel is 450", sell("keep the kit the same"))
    assert "$680.00" in row(shop)
    assert "flywheel is 450" in row(shop, 2)
    assert waits(shop, 2)


# --- A number that the owner rejects is not the old price either ----------------------------------


@pytest.mark.parametrize("quoted", ["all of it", "only keep", "nothing"])
@pytest.mark.parametrize("reject", ["skip", "leave out", "without", "never mind", "forget", "not"])
@pytest.mark.parametrize(
    ("steps", "number"),
    [
        ([("kit is 508", sell("508")), (LOWER, sell("450"))], "450"),
        ([("it runs me 285", cost("285")), ("runs me 270 or 300", cost("270 or 300"))], "285"),
        ([("9 hours", NINE), ("10 to 12 hours", hours("10 to 12 hours", "L2"))], "9 hours"),
    ],
    ids=["price", "cost", "hours"],
)
def test_a_rejected_number_never_comes_back(
    shop: Shop, steps: list[tuple[str, Call]], number: str, reject: str, quoted: str
) -> None:
    start(shop, KIT, CLUTCH)
    told(shop, "6 hours", hours("6 hours", "L2"))
    position, line = (2, "L2") if "hours" in number else (1, "L1")

    def call(words: str) -> Call:
        return hours(words, line) if position == 2 else sell(words)

    for step in steps:
        told(shop, *step)
    assert "you wrote “" in row(shop, position)
    keep = "keep the old hours" if position == 2 else "keep the old price"
    message = f"{reject} {'' if reject == 'not' else 'the '}{number}, {keep}"
    words = {"all of it": message, "only keep": keep}.get(quoted)
    told(shop, message, call(words) if words else SHOW)
    for later in ("never mind", keep):
        assert "you wrote “" in row(shop, position)
        _, reply = told(shop, later, call(later), SHOW)
        assert "**Total" not in reply
    assert "you wrote “" in row(shop, position)
    new_one = "7 hours" if position == 2 else "425"
    assert told(shop, new_one, call(new_one))[0] == [False]
    assert ("| 7 hr |" if position == 2 else "| $425.00 |") in row(shop, position)


# --- The change itself is never the price --------------------------------------------------------


def changed(shop: Shop, message: str = "knock 40 off the kit", words: str = "40 off") -> None:
    start(shop, KIT, WHEEL, CLUTCH)
    calls = [sell("kit is 508"), hours("6 hours", "L3")]
    assert told(shop, "kit is 508, 6 hours", *calls)[0] == [False, False]
    told(shop, message, sell(words))
    assert waits(shop)


@pytest.mark.parametrize(
    "message",
    [
        *("never mind the 40", "forget the 40", "leave out the 40", "keep it without the 40"),
        *("never mind the 40 bucks", "forget the $40 discount", "Never mind the forty off."),
        *("no discount", "forget the discount", "leave it at the old price, without the 40"),
    ],
)
def test_the_old_price_comes_back_without_the_change(shop: Shop, message: str) -> None:
    changed(shop)
    refused, reply = told(shop, message, sell(message))
    assert refused == [False]
    assert "| 1 | $508.00 | $508.00 |" in reply
    assert note(reply) == ""
    for later in (message, "ok thanks"):
        told(shop, later, sell(message))
        assert "$508.00" in row(shop), "the number in it is no price in a later reply either"


def test_the_change_is_no_price_after_the_old_one_came_back(shop: Shop) -> None:
    changed(shop)
    told(shop, "never mind the 40", sell("never mind the 40"), sell("40"))
    assert "| $508.00 |" in row(shop)
    assert told(shop, "ok", sell("40"), cost("40"))[0] == [True, True]
    assert "$40.00" not in row(shop)


@pytest.mark.parametrize(
    "message", ["the 40 I said", "40", "so 40 then", "don't forget the 40", "why not the 40?"]
)
def test_other_words_with_the_change_are_asked_about(shop: Shop, message: str) -> None:
    changed(shop)
    for _ in range(2):
        assert told(shop, message, sell(message), sell("40"))[0] == [True, True]
        assert waits(shop)


@pytest.mark.parametrize(
    ("message", "charged"),
    [
        *(("so 460 then", "$460.00"), ("450", "$450.00"), ("450 no discount", "$450.00")),
        *(("450, no discount", "$450.00"), ("never mind the 40, make it 480", "$480.00")),
    ],
)
def test_a_real_price_after_the_change_counts(shop: Shop, message: str, charged: str) -> None:
    changed(shop)
    words = "make it 480" if "480" in message else message
    refused, reply = told(shop, message, sell(words))
    assert refused == [False]
    assert f"| {charged} | {charged} |" in reply


@pytest.mark.parametrize("message", ["never mind the 10%", "forget the 10", "the 10 I said"])
def test_a_percentage_is_no_price_either(shop: Shop, message: str) -> None:
    changed(shop, "give him 10% off the kit", "10% off")
    refused, _ = told(shop, message, sell(message))
    assert refused == ["said" in message]
    assert ("| $508.00 |" in row(shop)) is not refused[0]
    assert waits(shop) is refused[0]


def test_the_change_to_a_list_price_is_no_price(shop: Shop) -> None:
    start(shop, LISTED_KIT)
    told(shop, "knock 40 off the kit", sell("40 off"))
    assert told(shop, "the 40 I said", sell("the 40"))[0] == [True]
    assert told(shop, "never mind the 40", sell("never mind the 40"))[0] == [False]
    assert "| $680.00 |" in row(shop)


def test_a_first_price_that_sounds_like_a_change_can_be_said_again(shop: Shop) -> None:
    """There is no price that "add 450" could change."""
    start(shop, KIT)
    assert told(shop, "add 450 for the kit", sell("add 450"))[0] == [True]
    assert told(shop, "450", sell("450"))[0] == [False]
    assert "| $450.00 |" in row(shop)


@pytest.mark.parametrize("words", ["450", "450, no discount"])
@pytest.mark.parametrize("first", ["450", "$50 discount"])
def test_the_price_said_again_with_no_discount_counts(shop: Shop, first: str, words: str) -> None:
    start(shop, KIT)
    told(shop, "kit is 508", sell("kit is 508"))
    told(shop, LOWER, sell(first))
    assert told(shop, "450, no discount", sell(words))[0] == [False]
    assert "| $450.00 |" in row(shop)


@pytest.mark.parametrize("message", ["never mind the 50", "never mind the 50 bucks"])
@pytest.mark.parametrize("first", ["450", "$50 discount"])
@pytest.mark.parametrize("before", ["", "kit is 508"])
def test_the_price_beside_the_change_is_the_one_that_stays(
    shop: Shop, before: str, first: str, message: str
) -> None:
    start(shop, KIT)
    if before:
        told(shop, before, sell(before))
    told(shop, LOWER, sell(first))
    refused, _ = told(shop, message, sell(message))
    assert refused == [bool(before) and first != "450"], "508 is not what the 50 was taken off"
    assert "| $508.00 |" not in row(shop)
    assert "$50.00" not in row(shop)
    if first == "450":
        assert "$450.00" in row(shop)
    else:
        assert told(shop, message, sell("kit is 450"))[0] == [False]
        assert "$450.00" in row(shop)


def test_the_change_is_no_time_either(shop: Shop) -> None:
    changed(shop)
    told(shop, "knock 2 hours off the clutch", hours("2 hours off", "L3"))
    assert told(shop, "2 hours I said", hours("2 hours", "L3"))[0] == [True]
    assert NEEDS_HOURS in row(shop, 3)
    assert told(shop, "never mind the 2 hours", hours("never mind the 2 hours", "L3"))[0] == [False]
    assert "| 6 hr |" in row(shop, 3)


@pytest.mark.parametrize("message", ["no discount", "forget the discount"])
def test_no_discount_doesnt_settle_a_price_that_is_unclear(shop: Shop, message: str) -> None:
    changed(shop, "make the kit 440 to 460", "440 to 460")
    assert told(shop, message, sell(message))[0] == [True]
    assert waits(shop)


@pytest.mark.parametrize("message", ["9 hours, knock one off", "9 hours, less a half"])
def test_a_change_in_a_word_holds_the_hours(shop: Shop, message: str) -> None:
    start(shop, KIT, CLUTCH)
    told(shop, message, hours("9 hours", "L2"))
    assert NEEDS_HOURS in row(shop, 2)


# --- Cost plus markup -----------------------------------------------------------------------------


@pytest.mark.parametrize("words", ["cost plus markup", "runs me 285"])
def test_cost_plus_markup_uses_the_cost_from_before(shop: Shop, words: str) -> None:
    start(shop, KIT)
    told(shop, "kit runs me 285", cost("runs me 285"))
    told(shop, "sell it for four fifty", sell("four fifty"))
    refused, reply = told(shop, "just do my cost plus markup", markup(words))
    assert refused == [False]
    assert "| $356.25 | $356.25 |" in reply


def test_a_cost_that_changed_since_is_not_used(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, "kit runs me 285", cost("runs me 285"))
    told(shop, "my cost went up 20", cost("went up 20"))
    refused, _ = told(shop, "cost plus markup", markup("cost plus markup"))
    assert refused == [True]
    assert waits(shop)


FOUR_FIFTY = ("sell it for four fifty", sell("four fifty"))


def held_after_a_cost(shop: Shop, *lines: dict[str, str], hold: tuple[str, Call]) -> None:
    start(shop, KIT, *lines)
    told(shop, "kit runs me 285", cost("runs me 285"))
    assert told(shop, *hold)[0] == [True]


@pytest.mark.parametrize("words", ["cost plus markup", "runs me 285"])
@pytest.mark.parametrize(
    ("hold", "message", "call"),
    [
        (FOUR_FIFTY, "kit runs me 300 now", SHOW),
        (FOUR_FIFTY, "kit runs me 300 now", cost("runs me 300")),
        (FOUR_FIFTY, "300 now", SHOW),
        (FOUR_FIFTY, "actually its 300", cost("300")),
        (FOUR_FIFTY, "dealer wants three ten now", SHOW),
        (FOUR_FIFTY, "it went up 20", SHOW),
        (("sell it for four fifty, runs me 300 now", sell("four fifty")), "ok", SHOW),
        (("make it four fifty", cost("four fifty")), "ok", SHOW),
    ],
)
def test_a_newer_cost_takes_the_place_of_the_one_before(
    shop: Shop, hold: tuple[str, Call], message: str, call: Call, words: str
) -> None:
    held_after_a_cost(shop, hold=hold)
    told(shop, message, call)
    refused, reply = told(shop, "cost plus markup", markup(words))
    assert refused == [True]
    assert "**Total" not in reply
    assert waits(shop)
    refused, reply = told(shop, "300", markup("300"))
    assert refused == [False], "the owner has said already that they want the markup"
    assert "| $375.00 | $375.00 |" in reply


def test_the_ai_can_quote_the_newer_cost_itself(shop: Shop) -> None:
    held_after_a_cost(shop, hold=FOUR_FIFTY)
    told(shop, "kit runs me 300 now", SHOW)
    calls = [markup("cost plus markup"), markup("runs me 300")]
    refused, reply = told(shop, "cost plus markup", *calls)
    assert refused == [True, False]
    assert "| $375.00 | $375.00 |" in reply


def test_a_cost_after_the_hold_can_be_outdated_too(shop: Shop) -> None:
    held_after_a_cost(shop, hold=FOUR_FIFTY)
    told(shop, "kit runs me 300", SHOW)
    told(shop, "kit runs me 310", SHOW)
    assert told(shop, "cost plus markup", markup("runs me 300"))[0] == [True]
    assert "| $387.50 |" in told(shop, "yes", markup("runs me 310"))[1]


def test_a_newer_cost_also_counts_when_the_old_price_should_stay(shop: Shop) -> None:
    held_after_a_cost(shop, hold=FOUR_FIFTY)
    told(shop, "kit runs me 300 now", SHOW)
    assert told(shop, "never mind", sell("never mind"))[0] == [True]
    assert waits(shop)


@pytest.mark.parametrize(
    ("hold", "message", "calls"),
    [
        (("knock 50 off the kit", sell("50 off")), "ok", [SHOW]),
        (("give him 10% off", sell("10% off")), "ok", [SHOW]),
        (FOUR_FIFTY, "yeah kit runs me 285", [SHOW]),
        (FOUR_FIFTY, "sell it for four sixty", [sell("four sixty")]),
        (FOUR_FIFTY, "flywheel runs me 190", [cost("190", "L2")]),
        (FOUR_FIFTY, "flywheel runs me 190", [SHOW]),
        (FOUR_FIFTY, "clutch is 9 hours, it has 90k miles", [hours("9 hours", "L3")]),
        (FOUR_FIFTY, "9 hours", [SHOW]),
    ],
)
@pytest.mark.parametrize("last", ["just do my cost plus markup", "the usual 25% markup"])
def test_other_numbers_leave_the_cost_from_before(
    shop: Shop, hold: tuple[str, Call], message: str, calls: list[Call], last: str
) -> None:
    held_after_a_cost(shop, WHEEL, CLUTCH, hold=hold)
    told(shop, message, *calls)
    refused, reply = told(shop, last, markup(last))
    assert refused == [False]
    assert "| 1 | Clutch kit | 1 | $356.25 | $356.25 |" in reply


def test_a_number_for_another_line_only_has_to_find_it_first(shop: Shop) -> None:
    """ "Clutch" can be the kit too, so the 9 may be its cost until the labor has it."""
    held_after_a_cost(shop, WHEEL, CLUTCH, hold=FOUR_FIFTY)
    again = markup("cost plus markup")
    calls = [again, hours("figure 9", "L3"), again]
    refused, _ = told(shop, "cost plus markup, figure 9 on the clutch", *calls)
    assert refused == [True, False, False]
    assert "$356.25" in row(shop)


# --- The number finds another line ---------------------------------------------------------------


def test_the_line_that_was_tried_first_is_free_in_the_next_message(shop: Shop) -> None:
    start(shop, LISTED_KIT, WHEEL)
    refused, _ = told(shop, "we get 320 for that installed", sell("320"))
    assert refused == [True]
    assert waits(shop)
    refused, reply = told(shop, "the flywheel is 320", sell("flywheel is 320", "L2"))
    assert refused == [False]
    assert "$680.00" in row(shop, 1)
    assert "**Total $1,100.00**" in reply


@pytest.mark.parametrize("message", ["knock 50 off the kit", "sell the kit for 50 with labor"])
def test_the_same_number_on_another_line_frees_no_line_that_was_named(
    shop: Shop, message: str
) -> None:
    start(shop, LISTED_KIT, WHEEL)
    told(shop, message, sell("50"))
    told(shop, "the flywheel is 50", sell("flywheel is 50", "L2"))
    assert waits(shop)


# --- What the owner sees -------------------------------------------------------------------------


def test_the_quote_says_why_a_line_waits(shop: Shop) -> None:
    start(shop, LISTED_KIT, WHEEL)
    _, reply = told(shop, "give me 10% off the kit", sell("10% off the kit"))
    assert "| **needs your price** | Because you wrote “give me 10% off the kit” |" in reply
    assert "| 2 | Flywheel | 1 |  | **needs your price** |  |" in reply


def test_a_cost_is_easy_to_see(shop: Shop) -> None:
    start(shop, KIT)
    _, reply = told(shop, "kit runs me 285", cost("runs me 285"))
    assert "| You wrote “kit runs me 285”, your cost $285.00, plus 25 % markup |" in reply
    _, reply = told(shop, "sell it for 450", sell("sell it for 450"))
    assert "markup" not in reply


def test_a_price_for_something_else_is_only_said(shop: Shop) -> None:
    start(shop, KIT)
    message = "Kit 240, stat 22"
    refused, reply = told(shop, message, sell("Kit 240"))
    assert refused == [False]
    assert "| $240.00 | $240.00 |" in reply
    assert note(reply) == "stat 22."


@pytest.mark.parametrize("message", ["4 plugs at 48", "4 plugs at 48, that's for all 4"])
def test_a_price_for_several_is_asked_about(shop: Shop, message: str) -> None:
    calls: list[Call] = [sell("4 plugs at 48"), sell("48")]
    start(shop, PLUGS)
    assert told(shop, message, *calls)[0] == [True, True]
    assert waits(shop)
    refused, reply = told(shop, "12 each", sell("12 each"))
    assert refused == [False]
    assert "| 4 | $12.00 | $48.00 |" in reply
