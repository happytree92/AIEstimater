"""Quotes in the chat history, and text of the model's that looks like one (`tools/render.py`)."""

from estimator.tools.render import END, SHOWN, START, hide_quotes, no_imitations, number_shown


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


def test_the_quote_that_a_reply_showed() -> None:
    assert number_shown(f"Added.\n\n{START}12 \u00b7 Car\n{END}") == 12
    assert number_shown("Your quote #12 is below.") is None
