"""What the live test of 0.15.0 found, replayed with a scripted AI. Invented data only."""

from typing import Any

import pytest

from tests.integration import test_job_lists as lists
from tests.integration import test_look_up as look_up
from tests.integration import test_quote_chat as chat
from tests.integration.test_look_up import AI_SAYS, GASKET, Web, look
from tests.integration.test_quote_chat import Call, Shop, add, job, new, noting

shop = chat.shop
web = look_up.web

SILVERADO = {"year": "2008", "make": "Chevrolet", "model": "Silverado", "engine": "5.3"}
CRV = {"year": "2017", "make": "Honda", "model": "CR-V"}


def cost(line: str, words: str) -> Call:
    return "set_price", {"line": line, "words": words, "meaning": "supplier_cost"}


def two_doubts(shop: Shop) -> None:
    shop.say(
        "Gasket set and 8 pistons for a 2008 Silverado 5.3, 210 and 45 each, 14 hours",
        [
            job(**SILVERADO, work="Rebuild the 5.3"),
            add(
                new("part", "Engine gasket set", concern="Confirm the engine code"),
                new("part", "Pistons", "8", concern="Confirm the bore size"),
                new("labour", "Assemble engine", hours_words="14 hours"),
            ),
        ],
        "Does the gasket set fit the engine code, and do the pistons match the bore size?",
    )


@pytest.mark.parametrize("said", ["they all fit", "all parts fit", "everything fits", "both fit"])
def test_one_answer_settles_every_part_that_was_shown(shop: Shop, said: str) -> None:
    two_doubts(shop)
    seen: list[dict[str, Any]] = []
    yes: Call = ("accept", {"lines": ["L1", "L2"], "words": said})
    reply = shop.say(said, [yes], noting(seen, "Noted."))
    assert "error" not in seen[0]
    assert "Check the fit" not in reply


def test_it_says_how_to_settle_all_of_them(shop: Shop) -> None:
    two_doubts(shop)
    assert "say “they all fit”" in shop.say("show me", [("show_quote", {})], "Here it is.")


@pytest.mark.parametrize("said", ["they all fit except the pistons", "do they all fit?"])
def test_a_doubt_settles_nothing(shop: Shop, said: str) -> None:
    two_doubts(shop)
    yes: Call = ("accept", {"lines": ["L1", "L2"], "words": said})
    reply = shop.say(said, [yes], "Which one?")
    assert reply.count("**Check the fit**") == 2


def test_they_all_fit_after_a_question_about_other_parts(shop: Shop) -> None:
    two_doubts(shop)
    shop.say("show me", [("show_quote", {})], "I also found a belt and a hose. Do they fit?")
    yes: Call = ("accept", {"lines": ["L1", "L2"], "words": "they all fit"})
    reply = shop.say("they all fit", [yes], "Which ones?")
    assert reply.count("**Check the fit**") == 2


def test_an_accepted_quote_does_not_call_itself_a_draft(shop: Shop) -> None:
    shop.say(
        "Cabin air filter on a 2017 Honda CR-V, sell it for 40, half an hour",
        [
            job(**CRV, work="Replace cabin air filter"),
            add(
                new("part", "Cabin air filter"),
                new("labour", "Replace cabin air filter", hours_words="half an hour"),
            ),
        ],
        [
            (
                "set_price",
                {"line": "L1", "words": "sell it for 40", "meaning": "selling_price"},
            )
        ],
        "Do you accept it?",
    )
    yes: Call = ("accept", {"lines": [], "words": "looks good"})
    reply = shop.say("looks good", [yes], "Done.")
    assert "Saved as a draft" not in reply
    assert "Check that each part fits" not in reply
    assert "_Accepted and saved. The app worked out every amount._" in reply
    shop.say("thanks", "You're welcome.")
    sent = str(shop.script.requests[-1].messages)
    assert "Accepted and saved" not in sent, "the AI must not see the amounts above it"
    assert "$40.00" not in sent


def test_the_words_beside_a_number_are_about_that_number(shop: Shop) -> None:
    said = (
        "Cabin air filter on a 2017 Honda CR-V, the filter runs me about 18 bucks from the parts "
        "store and honestly it's maybe half an hour of labor with the glovebox and all"
    )
    labor = new("labour", "Replace cabin air filter", hours_words="half an hour of labor")
    reply = shop.say(
        said,
        [job(**CRV, work="Replace cabin air filter"), add(new("part", "Cabin air filter"), labor)],
        [cost("L1", "the filter runs me about 18 bucks")],
        "Does it fit?",
    )
    assert "You wrote “the filter runs me about 18 bucks from the parts store”" in reply
    assert "You wrote “honestly it's maybe half an hour of labor with the glovebox" in reply


def test_a_common_job_is_not_looked_up_until_the_owner_asks(web: Web) -> None:
    web.start(new("part", "Water pump"), work="Replace water pump")
    reply = web.ask("What now?")
    assert web.search.requests == []
    assert "looked up" not in reply.replace(AI_SAYS, "")
    assert GASKET in web.ask("look it up")


@pytest.mark.parametrize("work", ["Stage 2 cam swap", "Replace timing chain", "Engine rebuild"])
def test_bigger_work_still_is(web: Web, work: str) -> None:
    web.shop.say(work, [job(work=work)], AI_SAYS)
    assert GASKET in web.ask()


def test_a_saved_list_for_such_work_comes_before_a_search(web: Web) -> None:
    lists.cam_list(web.shop)
    other = lists.CAMARO | {"engine": ""}
    reply = lists.open_chat(web.shop, "chat-2", lists.job(other), look(), message="Cam swap")
    assert "use my cam list" in reply.casefold()
    assert web.search.requests == []


def test_a_list_takes_the_place_of_the_open_lines_for_the_same_work(shop: Shop) -> None:
    saved = [new("part", "Stage 2 camshaft"), new("labour", "Install Stage 2 camshaft", "")]
    lists.open_chat(shop, "chat-1", lists.job(), add(*saved), message="Cam swap")
    lists.say(shop, lists.SAVE, lists.save())
    mine = [new("part", "Camshaft"), new("labour", "Replace camshaft", ""), new("part", "Coolant")]
    other = lists.job(lists.CAMARO | {"engine": ""})
    lists.open_chat(shop, "chat-2", other, add(*mine), message="Cam swap")
    reply = lists.say(shop, lists.USE, lists.use(), name="chat-2")
    assert "took the place of these open lines: Camshaft, Replace camshaft." in reply
    assert "may be on the quote twice" not in reply
    assert {*lists.lines(shop)} == {"Coolant", "Stage 2 camshaft", "Install Stage 2 camshaft"}


def test_a_line_with_the_owners_price_stays_beside_the_list(shop: Shop) -> None:
    lists.open_chat(
        shop, "chat-1", lists.job(), add(new("part", "Stage 2 camshaft")), message="Cam swap"
    )
    lists.say(shop, lists.SAVE, lists.save())
    other = lists.job(lists.CAMARO | {"engine": ""})
    lists.open_chat(shop, "chat-2", other, add(new("part", "Camshaft")), message="Cam swap")
    lists.say(shop, "the cam costs me 400", cost("L1", "the cam costs me 400"), name="chat-2")
    reply = lists.say(shop, lists.USE, lists.use(), name="chat-2")
    assert "may be on the quote twice" in reply
    assert "Camshaft" in lists.lines(shop)
