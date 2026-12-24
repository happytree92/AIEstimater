"""The chat can ask three things at once, and one yes never answers another (change 2.7, part c).

"Does it fit?" is about a part on the quote. "Is it that part?" is about an open line, for which the
AI picked a part that says something else. "Looks good" is about the whole quote. The shop is that
of `test_similar_jobs.py`, where the pilot bearing PB-77 was on a 2015 Mustang. Invented data only.
"""

import pytest

from estimator.tools.agreed import without_nos
from tests.integration import test_similar_jobs as similar
from tests.integration.test_fit import OLDER, YES, answer, doubts, waits_for_the_fit
from tests.integration.test_long_numbers_and_labor_tax import LONG
from tests.integration.test_quote_chat import add, new
from tests.integration.test_similar_jobs import Garage, job, list_parts, newest, start, tell
from tests.integration.test_suggested_quotes import accept, refused, row

shop = similar.shop

ASKS = "**needs your price**"
GASKET = "Gasket for water pump WP-21"
REMOVE = ("change_line", {"line": "L1", "action": "remove", "quantity": ""})


def both_questions(shop: Garage) -> str:
    """Line 1 is open: the AI picked the gasket for the pump. Line 2 is from another year."""
    list_parts(shop, ("TEST-1", "WG-5", GASKET, "19.00"))
    lines = add(new("part", "Water pump WP-21", part_id="TEST-1"), new("part", "Pilot bearing"))
    reply = start(shop, "Pump and bearing", [job(OLDER, "Repair", customer="Demo Shop"), lines])
    assert ASKS in row(reply, 1)
    assert GASKET in shop.script.last()["ask"][0]
    assert "Pilot bearing" in doubts(reply)
    return reply


@pytest.mark.parametrize("words", ["Yes", "yes, please", "Yes, that part", "Yes, it is WG-5"])
def test_a_yes_to_the_part_says_nothing_about_a_fit(shop: Garage, words: str) -> None:
    """Whatever the AI takes it for."""
    both_questions(shop)
    for call in (accept(words, "L2"), accept(words, "L1", "L2"), accept(words, "L1"), YES):
        found, reply = answer(shop, words, call)
        assert "error" in found
        assert ASKS in row(reply, 1)
        assert "Pilot bearing" in doubts(reply)


def test_a_yes_to_the_part_only_changes_that_line(shop: Garage) -> None:
    """The AI does what it was told, and takes the yes for one to the quote as well."""
    both_questions(shop)
    swap = add(new("part", GASKET, part_id="TEST-1"))
    found, reply = answer(shop, "Yes", REMOVE, swap, accept("Yes"))
    assert "has not seen the quote" in found["error"]
    assert "| $19.00 | $19.00 | Parts list |" in row(reply, 2)
    assert "Pilot bearing" in doubts(reply)
    assert GASKET not in doubts(reply), "that one is from the parts list"
    waits_for_the_fit(newest(shop))


@pytest.mark.parametrize("words", ["Yes, it fits", "the pilot bearing is fine"])
def test_a_yes_to_the_fit_is_none_to_the_part_or_the_quote(shop: Garage, words: str) -> None:
    both_questions(shop)
    for call in (accept(words), accept(words, "L1")):
        found, reply = answer(shop, words, call)
        assert "error" in found
        assert "Pilot bearing" in doubts(reply)
    found, reply = answer(shop, words, accept(words, "L2"))
    assert "error" not in found
    assert doubts(reply) == ""
    assert ASKS in row(reply, 1)
    assert newest(shop).saved()["document"]["needs_acceptance"] is True


def test_a_yes_to_the_fit_leaves_the_quote_open(shop: Garage) -> None:
    lines = add(new("part", "Pilot bearing"))
    start(shop, "A pilot bearing", [job(OLDER, "Bearing", customer="Demo Shop"), lines])
    found, _ = answer(shop, "Yes, it fits", accept("Yes, it fits"))
    assert "error" in found
    waits_for_the_fit(newest(shop))
    tell(shop, "Yes, it fits", [accept("Yes, it fits", "L1")])
    assert "accept" in refused(newest(shop)).casefold()


# --- A pick from the parts list that is in doubt ------------------------------------------


def test_a_doubtful_pick_is_no_pick(shop: Garage) -> None:
    """PB-77 was only on the 2015. The AI gives it, with the part_id of a part that isn't PB-77."""
    list_parts(shop, ("TEST-1", "PB-90", "Pilot bearing, replaces PB-77", "31.00"))
    lines = add(new("part", "Pilot bearing PB-77", part_id="TEST-1"))
    reply = start(shop, "A pilot bearing", [job(OLDER, "Bearing"), lines])
    assert ASKS in row(reply, 1)
    assert shop.script.last()["ask"]
    assert "2015" in doubts(reply)
    words = "sell the bearing at $30"
    price = {"line": "L1", "words": words, "meaning": "selling_price"}
    assert "2015" in doubts(tell(shop, words, [("set_price", price)]))
    waits_for_the_fit(newest(shop))


def test_a_clear_pick_asks_nothing(shop: Garage) -> None:
    list_parts(shop, ("TEST-1", "PB-77", "Pilot bearing", "31.00"))
    lines = add(new("part", "Pilot bearing PB-77", part_id="TEST-1"))
    assert doubts(start(shop, "A pilot bearing", [job(OLDER, "Bearing"), lines])) == ""


# --- The owner's own number ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "asks"),
    [
        ("Pilot bearing for a 2014 GT, use PB-77", False),
        ("Not the cheap one, use PB-77", False),
        ("Pilot bearing for a 2014 GT, not PB-77", True),
        ("Pilot bearing for a 2014 GT. I don't want PB-77", True),
        ("PB-77 didn\u2019t fit last time", True),
    ],
)
def test_a_number_that_the_owner_turned_down_is_not_theirs(
    shop: Garage, said: str, asks: bool
) -> None:
    lines = add(new("part", "Pilot bearing PB-77"))
    reply = start(shop, said, [job(OLDER, "Bearing"), lines])
    assert ("Pilot bearing" in doubts(reply)) is asks


def test_only_the_clause_with_the_no_is_left_out() -> None:
    assert without_nos("Use PB-90, not PB-77") == "use pb-90"
    assert without_nos("No rush. Use PB-90") == " use pb-90"


def test_the_question_names_a_long_part_number(shop: Garage) -> None:
    """The list has only a ten-digit number for it, which could be a phone number elsewhere."""
    list_parts(shop, ("TEST-1", LONG, "", "31.00"))
    lines = add(new("part", f"Clips, fits {LONG}", part_id="TEST-1"))
    start(shop, "Clips", [job(OLDER, "Bearing"), lines])
    (ask,) = shop.script.last()["ask"]
    assert f"add it again as “{LONG}”" in ask
