"""A second version of a quote, and a budget (change 3.5, ADR-0050).

The shop of `test_similar_jobs.py`, and a scripted model. Invented data only.
"""

from tests.integration import test_similar_jobs as similar
from tests.integration.test_newer_drafts import Quote
from tests.integration.test_outside_work import ASK, TOTAL, ask, begin, sell, stored
from tests.integration.test_quote_chat import Call
from tests.integration.test_similar_jobs import Garage, newest, tell
from tests.integration.test_suggested_quotes import accept, export, row, try_export

shop = similar.shop


def copy(name: str) -> Call:
    return "copy_quote", {"version": name}


def budget(words: str) -> Call:
    return "set_budget", {"words": words}


def test_a_second_version_leaves_the_first_one_alone(shop: Garage) -> None:
    begin(shop)
    tell(shop, "looks good", [accept("looks good")])
    first = newest(shop)
    before = first.saved()
    reply = tell(shop, "make a second version, cheaper gaskets", [copy("Cheaper gaskets")])
    assert "“Cheaper gaskets”, copied from quote 1" in reply
    assert "**Version:** Cheaper gaskets" in reply
    assert "**Not accepted yet.**" in reply
    assert TOTAL in reply

    said = "the head gasket set is 90"
    reply = tell(shop, said, [sell("L1", said)])
    assert "$90.00" in row(reply, 1)
    second = newest(shop)
    assert second.number != first.number
    assert first.saved() == before
    assert "$1,764.90" in export(first)

    assert try_export(second).status_code == 409
    tell(shop, "looks good", [accept("looks good")])
    pdf = export(second)
    assert "Cheaper gaskets" not in pdf, "the shop's own name for it"
    assert first.saved()["document"] == before["document"]


def test_a_yes_in_the_same_breath_is_not_for_the_copy(shop: Garage) -> None:
    begin(shop)
    said = "looks good, and make a second version"
    ask(shop, said, copy("Second"), accept("looks good"))
    assert stored(shop)["needs_acceptance"] is True


def test_the_ai_puts_no_amount_in_the_name_of_a_version(shop: Garage) -> None:
    begin(shop)
    told, _ = ask(shop, "make a cheaper version", copy("The $900 one"))
    assert "error" in told
    assert newest(shop).number == 1


def test_a_budget_shows_what_is_left_and_keeps_the_yes(shop: Garage) -> None:
    begin(shop)
    tell(shop, "looks good", [accept("looks good")])
    reply = tell(shop, "his budget is 2 grand", [budget("his budget is 2 grand")])
    assert "**Budget $2,000.00.** $235.10 left. This is not on the PDF." in reply
    assert "Not accepted yet" not in reply
    assert TOTAL in reply
    assert "udget" not in export(newest(shop))
    reply = tell(shop, "budget is 1500 now", [budget("budget is 1500")])
    assert "**Budget $1,500.00.** $264.90 over it." in reply
    assert "Budget" not in tell(shop, "forget the budget", [budget("forget the budget")])
    assert "budget" not in stored(shop)


def test_a_budget_is_never_the_price_of_a_line(shop: Garage) -> None:
    said = ASK + ". Budget 15 grand"
    begin(shop, said, sell("L2", "Budget 15 grand"), budget("Budget 15 grand"))
    assert stored(shop)["budget"] == "15000"
    assert "15000" not in str(stored(shop)["lines"])
    assert "Not used from your message:** budget" not in tell(shop, "show", [("show_quote", {})])


def test_the_workspace_keeps_both_fields(shop: Garage) -> None:
    begin(shop)
    tell(shop, "budget 2000, second version", [budget("budget 2000"), copy("Second")])
    quote: Quote = newest(shop)
    opened = quote.send("GET", quote.path)
    body = {"generation": opened["generation"], "document": opened["document"]}
    after = quote.send("PUT", quote.path, body)["document"]
    assert (after["budget"], after["version"]) == ("2000", "Second")
