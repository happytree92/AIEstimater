"""Sentences that once got a price past the filter, and honest ones it hid. Invented data only.

`test_shown_numbers.py` says what the rules are. This file holds the cases that broke them.
"""

import json

import pytest

from tests.integration.test_quote_chat import Shop, add, job, new, shop
from tests.integration.test_shown_numbers import (
    CLUTCH_JOB,
    MARK,
    NO_PRICE,
    SEE_QUOTE,
    background,
    chat,
    digits,
    marked,
    quoted,
    report,
    shown,
)

__all__ = ["chat", "shop"]  # the fixtures

# Every number in these goes.
AMOUNTS = [
    # The next line says nothing about the number above it.
    "- Filter: 12\n\nTwo questions:",
    "- Flywheel 350\n- Bolt kit 25",
    "The kit is 12\nSpark plugs are on the quote.",
    # An amount that looks like a year.
    "All in 2000.",
    "Parts alone come in 1950.",
    "Your 1950 estimate is ready.",
    "The 2000 budget is fine.",
    "I'd stay with the 1900 quote.",
    "That's a 2000 job.",
    "It goes from 1900 to 2000.",
    # What stands behind the number is not what it counts.
    "Does the 35 include gaskets?",
    "Does the 35 cover both items?",
    # A quote has no line 45, and an engine no cylinder 1200.
    "Clutch line 45, bearing 40",
    "That is 680+40+1200+115.",
    "10-$15 plugs.",
    "Figure 90 door to door.",
    "The 680 bolt-on kit.",
    # Characters that hold more than one digit.
    "The filter is \u246b.",
    "The filter is \u32bf.",
]
IN_WORDS = {
    "Add a buck.": "buck",
    "It's a buck a quart.": "buck",
    "They are about a buck each.": "buck",
    "Fluid is a dollar a quart.": "dollar",
    "Three bills should do it.": "bills",
    "The clip is a buck fifty.": "fifty",
    "The seal is eight before tax.": "eight",
}


@pytest.mark.parametrize("instead", [SEE_QUOTE, NO_PRICE], ids=["quote", "no-quote"])
def test_no_amount_gets_past_the_filter(chat: Shop, instead: str) -> None:
    said, number = "Ok", "chat-1"
    if instead == SEE_QUOTE:
        quoted(chat)
    else:
        said, number = CLUTCH_JOB, "new"
    seen = [(text, shown(chat, text, said=said, number=number)) for text in (*AMOUNTS, *IN_WORDS)]
    report(
        (text, reply)
        for text, reply in seen
        if digits(reply) or IN_WORDS.get(text, "no such word") in reply or instead not in reply
    )


def test_an_amount_the_owner_typed_is_not_a_year(chat: Shop) -> None:
    said = "Clutch in a 2015 Mustang. Stay under 2000, the kit costs me 1950"
    seen = [
        (text, shown(chat, text, said=said, number="new"))
        for text in ("The 1950 kit is in.", "It's a 2000 job.", "I kept it at 2000.")
    ]
    report(pair for pair in seen if digits(pair[1]))
    right = "The 2015 Mustang takes that kit."
    assert shown(chat, right, said=said, number="new") == right


def test_a_name_that_the_ai_wrote_is_not_a_record(chat: Shop) -> None:
    lines = add(new("material", "Motor oil 8.5 qt"), new("part", "Pilot bearing ZRB-90417"))
    chat.say("Clutch in a 2015 Mustang GT", [job(), lines], "Here is a start.")
    seen = [
        (text, shown(chat, text)) for text in ("It holds 8.5 quarts.", "The ZRB-90417 fits it.")
    ]
    report(pair for pair in seen if pair[1] not in marked(pair[0]))


# --- Honest numbers that were hidden -----------------------------------------------------

OWNERS_NUMBERS = {
    "Build me a 408 stroker for a 2004 GTO": ("408 Stroker Build", "The 408 needs new pistons."),
    "Rebuild the Chevy 350": ("Chevy 350 Rebuild", "The Chevy 350 is an easy one."),
    "Water pump on a BMW 328i": ("BMW 328i Water Pump", "The 328i has an electric pump."),
    "Clutch on a 2012 Porsche 911": ("2012 Porsche 911 Clutch", "The 911 clutch is on order."),
    "Brakes on a Mazda 3": ("Mazda 3 Brakes", "Your Mazda 3 needs front pads."),
    "Exhaust on a Charger 392": ("Charger 392 Exhaust", "The 392 has a loud one already."),
}


def test_the_owners_own_numbers_show(chat: Shop) -> None:
    seen = []
    for said, (title, reply) in OWNERS_NUMBERS.items():
        seen.append((reply, shown(chat, reply, said=said, number="new")))
        written = json.dumps({"title": title})
        seen.append((written, background(chat, "title", written, talk=f"USER: {said}")))
    tags = json.dumps({"tags": ["5.3", "2014 Silverado", "2500HD"]})
    talk = "USER: 2014 Silverado 5.3, and a lift for a 2500HD"
    seen.append((tags, background(chat, "tags", tags, talk=talk)))
    report(pair for pair in seen if pair[0] != pair[1])


ON_RECORD = [
    "The hours would be 10, like you said.",
    "- Vehicle: 2015 Mustang GT\n- Hours: 10",
    "The grand total is on the quote.",
]
FROM_MEMORY = ["Wait 30 minutes before you fill it.", "Let it cool for 2 hours."]


def test_ordinary_numbers_show(chat: Shop) -> None:
    quoted(chat)
    seen = [(text, shown(chat, text)) for text in ON_RECORD]
    report(pair for pair in seen if pair[0] != pair[1])
    seen = [(text, shown(chat, text)) for text in FROM_MEMORY]
    report(pair for pair in seen if pair[1] not in marked(pair[0]))


def test_a_suggested_reply_that_held_an_amount_is_left_out(chat: Shop) -> None:
    quoted(chat)
    offers = ["Show me the quote for $588", "Show me the quote", "Send it.", "Add the card fee"]
    seen = background(chat, "follow-ups", json.dumps({"follow_ups": offers}))
    assert json.loads(seen) == {"follow_ups": [offers[1], offers[3]]}
    assert MARK not in seen
