"""Numbers are read from the user's own words, or refused (ADR-0039)."""

from decimal import Decimal

import pytest

from estimator.tools.render import END, SHOWN, START, hide_quotes, no_imitations
from estimator.tools.stated import stated_hours, stated_price


@pytest.mark.parametrize(
    ("said", "words", "value"),
    [
        ("Use 10 hours please", "10 hours", "10"),
        ("Use 10 hours please", "Use 10 hours", "10"),
        ("about 1.5 hrs", "1.5 hrs", "1.5"),
        ("8 and a half hours", "8 and a half hours", "8.5"),
        ("two and a half hours", "two and a half hours", "2.5"),
        ("Two hours", "two hours", "2"),
        ("The bearing costs me $40 and use 10 hours", "10 hours", "10"),
        ("12", "12", "12"),
        ("12 should do it", "12", "12"),
    ],
)
def test_hours(said: str, words: str, value: str) -> None:
    assert stated_hours(words, ["Clutch on a 2015 Mustang", said])[0] == Decimal(value)


@pytest.mark.parametrize(
    ("said", "words"),
    [
        ("forty five hours", "forty five hours"),
        ("forty five hours", "five hours"),
        ("8 to ten hours", "8 to ten hours"),
        ("8 to ten hours", "ten hours"),
        ("8-10 hours", "10 hours"),
        ("8 1/2 hours", "8 1/2 hours"),
        ("8 1/2 hours", "8"),
        ("8\u00bd hours", "8\u00bd hours"),
        ("8 and a half hours", "8"),
        ("8 and a quarter hours", "8 and a quarter hours"),
        ("30 minutes", "30 minutes"),
        ("30 minutes", "30"),
        ("2 days", "2 days"),
        ("10 hours 30 minutes", "10 hours"),
        ("a dozen hours", "a dozen hours"),
        ("$40", "$40"),
        ("the bearing is $40, two people", "40"),
        ("2015 Mustang", "2015"),
        ("Use 10 hours", "12 hours"),
        ("Use 100 hours", "10 hours"),
        ("Use hours", "hours"),
        ("Use 10 hours", " ."),
    ],
)
def test_unclear_hours_are_refused(said: str, words: str) -> None:
    with pytest.raises(ValueError, match=r".+"):
        stated_hours(words, [said])


@pytest.mark.parametrize(
    ("said", "words", "value"),
    [
        ("The bearing costs me $40 and use 10 hours", "bearing costs me $40", "40"),
        ("$1,250.50 for the kit", "$1,250.50", "1250.50"),
        ("It is 450 dollars.", "450 dollars", "450"),
        ("The kit was 450", "450", "450"),
        ("The kit was $2015", "$2015", "2015"),
    ],
)
def test_prices(said: str, words: str, value: str) -> None:
    amount, quoted = stated_price(words, ["Clutch on a 2016 Mustang", said])
    assert amount == Decimal(value)
    assert quoted == words.casefold()


@pytest.mark.parametrize(
    ("said", "words"),
    [
        ("one hundred dollars", "one hundred dollars"),
        ("one hundred dollars", "one"),
        ("five hundred dollars", "five hundred dollars"),
        ("$2 hundred", "$2 hundred"),
        ("$2 hundred", "$2"),
        ("$1.5k", "$1.5"),
        ("$450", "$45"),
        ("$4.50", "$4"),
        ("40% off", "40"),
        ("cost $40, sell $60", "cost $40, sell $60"),
        ("$40-60", "$40"),
        ("Replace the clutch on a 2015 Mustang GT", "2015"),
        ("10 hours", "10 hours"),
        ("I have 3 of them and 2 more", "3"),
    ],
)
def test_unclear_prices_are_refused(said: str, words: str) -> None:
    with pytest.raises(ValueError, match=r".+"):
        stated_price(words, [said])


def test_an_old_bare_number_is_not_a_price() -> None:
    with pytest.raises(ValueError, match="not clear"):
        stated_price("450", ["The kit was 450", "What about the seal?"])


def test_quotes_leave_the_history_but_the_users_words_stay() -> None:
    whole = f"{START}4 \u00b7 Car\n| 1 | Kit | $5.00 |\n**Total $5.00**\n{END}"
    assert hide_quotes("Before\n" + whole + "\nAfter", by_user=False) == f"Before\n{SHOWN}\nAfter"
    cut = f"{START}4 \u00b7 Car\n\n| 1 | Kit | $5.00 |\n\nPlease lower the labour"
    assert "$5.00" not in hide_quotes(cut, by_user=True)
    assert "Please lower the labour" in hide_quotes(cut, by_user=True)
    assert hide_quotes(cut, by_user=False) == SHOWN


def test_the_model_cannot_imitate_the_quote() -> None:
    fake = (
        f"Done.\n\n{START}9 \u00b7 Car\n| 1 | Kit | $450 |\n**Total $450**\n{END}\nAnything else?"
    )
    assert no_imitations(fake) == "Done.\n\n\nAnything else?"
    assert no_imitations("Hi\n## Your quote\n | a | b |\n" + END) == "Hi"
