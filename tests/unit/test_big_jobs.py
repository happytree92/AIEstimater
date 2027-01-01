"""The owner's words for work "if needed", a markup for one line, and a budget. Invented data."""

from decimal import Decimal

import pytest

from estimator.tools.big_jobs import budget, budget_places, condition, own_markup, without
from estimator.tools.owner_words import RefusedError
from estimator.workspace.documents import Entry

SHOP = Entry(line_id="L1", kind="service", description="Machine shop", taxable=True)
GASKET = Entry(line_id="L2", kind="part", description="Head gasket set", taxable=True)


@pytest.mark.parametrize(
    "said",
    [
        "resurface the flywheel if it's worn",
        "If needed, do the flywheel",
        "the flywheel is optional",
        "might need a flywheel",
        "pads, and maybe rotors",
    ],
)
def test_words_that_make_work_depend_on_something(said: str) -> None:
    assert condition(said)


@pytest.mark.parametrize("said", ["add the flywheel", "look it up if you can", "", "gift card"])
def test_words_that_do_not(said: str) -> None:
    assert condition(said) == ""


def test_a_condition_on_another_line_is_not_for_this_one() -> None:
    said = "Machine shop 1400. Head gasket set only if needed"
    assert condition(said, GASKET, [SHOP]) == "head gasket set only if needed"
    assert condition(said, SHOP, [GASKET]) == ""


@pytest.mark.parametrize(
    ("words", "size"),
    [
        ("mark it up 10%", "10"),
        ("10% markup on the machine shop", "10"),
        ("markup 12.5 percent", "12.5"),
        ("15 markup", "15"),
        ("no markup on that", "0"),
        ("usual markup on the machine shop", None),
    ],
)
def test_a_markup_for_one_line(words: str, size: str | None) -> None:
    found = own_markup(words, f"Machine shop 1400, {words}", SHOP, [GASKET])
    assert found.value == (None if size is None else Decimal(size))


@pytest.mark.parametrize(
    "words",
    [
        "machine shop 1400",
        "10% off the machine shop",
        "10% more markup",
        "10% markup on the head gasket set",
        "10% markup on everything",
        "10% markup if he pays cash",
        "10 or 15% markup, 20% markup",
        "markup 1.4",
    ],
)
def test_no_clear_markup_for_the_line(words: str) -> None:
    with pytest.raises(RefusedError):
        own_markup(words, words, SHOP, [GASKET])


@pytest.mark.parametrize(
    ("said", "amount"),
    [
        ("Budget 15 grand", "15000"),
        ("his budget is $12,500", "12500"),
        ("15k budget", "15000"),
        ("he wants to spend 8000", "8000"),
        ("keep it under 9 grand", "9000"),
        ("no more than 9000 total", "9000"),
        ("drop the budget", None),
    ],
)
def test_a_budget(said: str, amount: str | None) -> None:
    assert budget(said, said).value == (None if amount is None else Decimal(amount))


@pytest.mark.parametrize(
    "said",
    ["budget is 15 to 20 grand", "raise the budget by 2000", "the clutch kit is 450", "budget 15"],
)
def test_no_clear_budget(said: str) -> None:
    with pytest.raises(RefusedError):
        budget(said, said)


def test_words_that_the_owner_did_not_write() -> None:
    with pytest.raises(RefusedError, match="did not write"):
        budget("budget 15 grand", "what is his budget?")


def test_a_budget_is_no_price_and_a_budget_part_is_no_budget() -> None:
    assert budget_places("Cam swap, budget is about 15 grand, kit 450") == {0}
    assert budget_places("20,000 budget for the whole job") == {0}
    assert budget_places("budget pads are 45, or 30 budget pads") == set()


def test_a_message_without_the_markup_of_one_line() -> None:
    said = "10% markup on the machine shop, 30% markup on all parts"
    assert without(said, [0]) == ("30% markup on all parts", [1])
    assert without("tax is 8%, machine shop marked up 10%", [1]) == ("tax is 8%", [0])


@pytest.mark.parametrize(
    ("said", "quoted"),
    [
        ("10% off the machine shop", "10%"),
        ("10% markup on the machine shop, 20% on the head gasket set", "20%"),
        ("10% markup on the machine shop and 20% on the head gasket set", "20%"),
        ("30% markup on all parts", "30%"),
    ],
)
def test_the_ai_cannot_quote_around_what_stands_beside_a_markup(said: str, quoted: str) -> None:
    with pytest.raises(RefusedError):
        own_markup(quoted, said, SHOP, [GASKET])


def test_a_markup_beside_another_one_is_still_read() -> None:
    said = "10% markup on the machine shop and 20% on the head gasket set"
    assert own_markup("10% markup on the machine shop", said, SHOP, [GASKET]).value == 10
