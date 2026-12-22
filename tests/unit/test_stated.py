"""Numbers are read from the user's own words, or refused (ADR-0039)."""

from collections.abc import Callable, Sequence
from contextlib import suppress
from decimal import Decimal
from typing import Any

import pytest

from estimator.tools.render import END, SHOWN, START, hide_quotes, no_imitations
from estimator.tools.stated import stated_hours, stated_price

type Reader = Callable[[str, Sequence[str]], tuple[Any, ...]]


def readings(read: Reader, said: str, *earlier: str) -> set[Decimal]:
    """Every value the app would accept, whichever of the user's words the model quotes."""
    words, found = said.split(), set()
    for first in range(len(words)):
        for last in range(first, len(words)):
            for quote in {" ".join(words[first : last + 1]), words[first].strip("$.,")}:
                with suppress(ValueError):
                    found.add(read(quote, [*earlier, said])[0])
    return found


@pytest.mark.parametrize(
    ("said", "value"),
    [
        ("Use 10 hours please", "10"),
        ("about 1.5 hrs", "1.5"),
        ("8hrs", "8"),
        ("1.5h on this one", "1.5"),
        ("8 and a half hours", "8.5"),
        ("two and a half hours", "2.5"),
        ("Two hours", "2"),
        ("The bearing costs me $40 and use 10 hours", "10"),
        ("$40 and 10 hours", "10"),
        ("12", "12"),
        ("12 should do it", "12"),
        ("Let's say 12.", "12"),
        # Refused, whatever the model quotes.
        ("forty five hours", None),
        ("8 to ten hours", None),
        ("8-10 hours", None),
        ("8 hours to 10 hours", None),
        ("between 8 and 10 hours", None),
        ("8 or 9 hours", None),
        ("8 1/2 hours", None),
        ("8\u00bd hours", None),
        ("8 and a quarter hours", None),
        ("30 minutes", None),
        ("2 days", None),
        ("10 hours 30 minutes", None),
        ("1 hour and 30 minutes", None),
        ("1 hour, 30 minutes", None),
        ("a dozen hours", None),
        ("not 10 hours", None),
        ("under 10 hours", None),
        ("10 hours less", None),
        ("$40", None),
        ("the bearing is $40, two people", None),
        ("How many hours for a 2015 Mustang", None),
        ("Add 4 spark plugs", None),
        ("QVX-30110", None),
        ("9999 hours", None),
        ("No, 10 hours", "10"),
        ("10 hours total", "10"),
        ("labour is 10 hours.", "10"),
        ("10 hours to fit it", "10"),
        ("no 10 hours", None),
        ("add 2 hours for the rusted bolts", None),
        ("2 more hours", None),
        ("1.5 hours per side", None),
        ("2 hours each side", None),
        ("2 hours a side", None),
        ("it shouldn't take 10 hours", None),
        ("don't charge the full 10 hours", None),
        ("please do not under any circumstances use 10 hours", None),
        ("10 hours is too much", None),
        ("last time it took 10 hours", None),
        ("10 hours. Plus 2 hours for the exhaust", None),
        ("10 hours if the bolts are rusted", None),
        ("10 hours - no wait, 9 hours", None),
        ("is it 10 hours?", None),
        ("half an hour", None),
        ("2 hours for each head", None),
        ("1 hour for each wheel", None),
        ("Remove 2 hours from the labour", None),
        ("Bump the labour 2 hours", None),
        ("10 hours of labour", "10"),
    ],
)
def test_hours(said: str, value: str | None) -> None:
    expected = set() if value is None else {Decimal(value)}
    assert readings(stated_hours, said, "Clutch on a 2015 Mustang, 3 of them") == expected


@pytest.mark.parametrize(
    ("said", "value"),
    [
        ("The bearing costs me $40 and use 10 hours", "40"),
        ("$1,250.50 for the kit", "1250.50"),
        ("It is 450 dollars.", "450"),
        ("The kit was 450", "450"),
        ("The kit was $2015", "2015"),
        ("$40 each", "40"),
        ("$40 plus tax", "40"),
        ("twenty dollars", "20"),
        # Refused, whatever the model quotes.
        ("The clips are 45 cents each", None),
        ("$40-$60", None),
        ("$40-60", None),
        ("$40 to $60", None),
        ("between $40 and $60", None),
        ("one hundred dollars", None),
        ("five hundred dollars", None),
        ("$2 hundred", None),
        ("$1.5k", None),
        ("40% off", None),
        ("$40 off", None),
        ("not $40", None),
        ("was $40 now $45", None),
        ("$80 for 2", None),
        ("$80 for both", None),
        ("$80 for the pair", None),
        ("$120 per hour", None),
        ("$120/hr", None),
        ("Replace the clutch on a 2015 Mustang GT", None),
        ("10 hours", None),
        ("I have 3 of them and 2 more", None),
        ("Add 4 spark plugs", None),
        ("part QVX-30110", None),
        ("$ later", None),
        ("40$", "40"),
        ("No, $45", "45"),
        ("The bearing is $40 from the dealer", "40"),
        ("I got 4 plugs for $48", None),
        ("rotors, 2 for $80", None),
        ("$48 for the 8 plugs", None),
        ("$48 for the plugs", None),
        ("lower the price by $20", None),
        ("$450 minus 10%", None),
        ("take 10% off the $450", None),
        ("$20 more", None),
        ("The total is $450", None),
        ("My budget is $450", None),
        ("The deposit was $100", None),
        ("Our rate is $120", None),
        ("$40 a pair", None),
        ("$450 plus shipping", None),
        ("is $40 ok?", None),
        ("kit costs $450. Actually make that $425", None),
        ("the old price was $450, it is $475", None),
        ("the old price was $450", None),
        ("$900 for the clutch kit and flywheel", None),
        ("The clutch kit and flywheel are $900", None),
        ("Bump the price $20", None),
        ("$450 or best offer", None),
        ("if it's $450 skip it", None),
        ("The customer wants to pay $450", None),
        ("$450 is what we charged last year", None),
        ("They're $12 ea", "12"),
        ("cost me 450 bucks", "450"),
    ],
)
def test_prices(said: str, value: str | None) -> None:
    expected = set() if value is None else {Decimal(value)}
    assert readings(stated_price, said, "Clutch on a 2016 Mustang, 3 of them") == expected


def test_two_clear_prices_need_the_words_beside_each() -> None:
    said = ["The bearing costs $40, the seal is $25"]
    assert stated_price("bearing costs $40", said)[0] == 40
    assert stated_price("$40", ["They are $40 each"])[2] is True
    assert stated_price("$40", ["It is $40"])[2] is False
    assert stated_price("seal is $25", said)[0] == 25
    with pytest.raises(ValueError, match="exactly one number"):
        stated_price(said[0], said)


def test_the_name_of_the_line_may_come_right_before_its_price() -> None:
    said = ["bearing $40, seal $25"]
    assert stated_price("$40", said, "Throwout bearing")[0] == 40
    assert stated_price("seal $25", said, "Rear main seal")[0] == 25
    for words, line in (("$25", "Throwout bearing"), ("$40", "Rear main seal"), ("$40", "")):
        with pytest.raises(ValueError, match="not one clear price"):
            stated_price(words, said, line)


def test_the_quote_shows_the_users_words_not_the_models_choice() -> None:
    said = "I think the throwout bearing costs me $40 from the dealer in town"
    assert stated_price("$40", [said])[1] == "throwout bearing costs me $40 from the dealer"


def test_words_must_be_the_users_and_a_bare_number_must_be_fresh() -> None:
    for words, said in (("12 hours", "Use 10 hours"), ("10 hours", "Use 100 hours"), (" .", "10")):
        with pytest.raises(ValueError, match=r".+"):
            stated_hours(words, [said])
    with pytest.raises(ValueError, match="not one clear price"):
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
