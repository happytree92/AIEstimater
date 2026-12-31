"""A yes to the usual question for the go-ahead, however the AI words it (review of change 2.7)."""

import pytest

from estimator.tools.agreed import doubt, is_for_something_else

NAMES = {"clutch", "kit", "hours", "2015", "ford", "mustang", "gt", "demo", "customer"}

GO_AHEAD = [
    "Does this look good to you?",
    "Do you want to accept this quote?",
    "Shall I make the PDF?",
    "Ready to send?",
    "All good?",
    "Want me to finalize it?",
    "Is everything correct?",
    "OK to go?",
    "Would you like me to create the PDF?",
    "Would you like to accept it?",
    "Should I go ahead and generate the PDF?",
    "Are you ready to accept this estimate?",
    "Can I finalize the quote?",
    "May I send this to the customer?",
    "Do you approve?",
    "Shall we go with this?",
    "Good to go?",
    "Does the total look right?",
    "How does that look?",
    "How does this sound?",
    "Is this okay with you?",
    "Does that work for you?",
    "Are you happy with this quote?",
    "Is it ready to go out?",
    "Does everything look right to you now?",
    "Do you want me to proceed?",
    "Shall I proceed with this quote?",
    "Can you confirm the quote?",
    "Would you please confirm that everything is correct?",
    "Do these numbers look right to you?",
    "Are we all set?",
    "Ready for the PDF?",
    "Do you want the PDF now?",
    "Should I prepare the PDF for you?",
    "Could you check that the hours and prices are right?",
    "Is the quote for the 2015 Ford Mustang GT ready to send?",
    "Is this good for Demo Customer?",
    "Is the total of (see the quote) correct?",
    "Does it all look good, and shall I make the PDF?",
    "Want to accept it as it is?",
    "Is that what you want?",
    "Does the quote look good so far?",
    "Would you like to go ahead with it?",
    "Do I have your OK?",
    "**Look good?**",
    "Is that alright?",
    "Shall I finish it up?",
    "Can we call it done?",
    "Do you accept the suggested hours and the total?",
    "Can I mark it as accepted?",
    "Should I lock it in?",
    "Shall I wrap it up?",
    "I can't find a past price for the belt. Does this look good to you?",
    "I couldn't find the belt, so it may take a call. Does the quote look right?",
]


@pytest.mark.parametrize("asked", GO_AHEAD)
@pytest.mark.parametrize("said", ["yes", "Yes please", "ok", "sure"])
def test_a_yes_to_the_go_ahead_is_a_yes_to_the_quote(asked: str, said: str) -> None:
    assert doubt(said, said) is None, "as in 0.13.0"
    assert not is_for_something_else(said, f"I set the hours. {asked}", names=NAMES)


@pytest.mark.parametrize(
    "asked",
    [
        "Do you want me to add the drive belt?",
        "Do you want a drive belt with it?",
        "Ready to add the drive belt?",
        "Would you like to change the hours?",
        "Would you like to change anything?",
        "Do you want to make any changes?",
        "Should I make it 12 hours?",
        "Is there anything else you want on it?",
        "Should I look for a cheaper kit?",
        "Do you want new prices?",
        "Does it need a belt, or is this good to go?",
        "Does this look good, or do you want something else?",
        "Does this look good? Should I add the belt?",
        "Do you want labor on it?",
        "Do you want the hours lower?",
        "Is it the 5.0L?",
        "Should I use the usual markup?",
        "Do you want me to take the kit off?",
        "Would you like the kit without hours?",
        "Is the customer Demo Shop?",
    ],
)
def test_a_yes_to_a_question_about_a_change_accepts_nothing(asked: str) -> None:
    assert is_for_something_else("yes", asked, names=NAMES)


@pytest.mark.parametrize(
    "asked",
    [
        "Should I look up the price?",
        "Should I go over the hours?",
        "Can I look at the price?",
        "Do you want me to look for the total?",
        "Should I go into the hours?",
        "Should I set the price?",
        "I can add the belt. Does this look good?",
        "Let me know if you want the belt. Does this look good?",
    ],
)
def test_looking_something_up_is_no_go_ahead(asked: str) -> None:
    assert is_for_something_else("yes", asked, names=NAMES)


def test_an_offer_to_say_yes_to_a_change_counts() -> None:
    asked = "Say yes to add the belt. Does this look good?"
    assert is_for_something_else("yes", asked, names=NAMES)


@pytest.mark.parametrize("asked", ["Should I work out the hours?", "Can I work up the hours?"])
def test_working_something_out_is_no_go_ahead(asked: str) -> None:
    assert is_for_something_else("yes", asked, names=NAMES)


@pytest.mark.parametrize("may", ["may", "might"])
def test_advice_before_the_question_is_no_offer(may: str) -> None:
    asked = f"You {may} want to check the fit. Does this look good?"
    assert not is_for_something_else("yes", asked, names=NAMES)
