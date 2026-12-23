"""Which numbers the shop owner sees in the AI's own sentences (ADR-0042). Invented data only.

The AI never states a dollar amount. Hours, rates and percentages show when a record, a
setting, the quote or the owner gave them. Every other number shows, and one that only the
AI's memory holds says "(not checked)" at the end of its sentence or list item.

A scripted model writes the sentences, a few characters at a time as a real one does. Most
tests check many sentences in one shop, and list every one that came out wrong.
"""

import json
import re
import unicodedata
from collections.abc import AsyncIterator, Iterable
from typing import Any, cast

import pytest
from fastapi import FastAPI

from estimator.orchestrator.llm import LlmEvent, LlmRequest, TextDelta
from estimator.tools.render import END, START
from tests.conftest import REPO_ROOT, auth_headers
from tests.integration.test_quote_chat import (
    FIELDS,
    Call,
    Script,
    Shop,
    Step,
    add,
    job,
    new,
    past_clutch_job,
    shop,
)
from tests.integration.test_retrieval_boundary import decide
from tests.integration.test_workspace import API, sample_pdf

__all__ = ["shop"]  # the fixture that `chat` builds on

MARK = "(not checked)"
SEE_QUOTE = "(see the quote)"
NO_PRICE = "(price left out)"
NO_HOURS = "(no hours on record)"

# What the owner said before the replies below. Every number in it is theirs.
CLUTCH_JOB = (
    "Clutch in a 2015 Mustang GT, the 5.0 V8 with the 6-speed, 180k miles on it and about "
    "550 horse. Use 10 hours. Do the 8 spark plugs too, and 9 quarts of 5W-30. The bearing "
    "costs me 40 and the customer wants to stay under 2 grand."
)
ENGINE_QUESTION = (
    "What's the head bolt torque on an LS3, and can I reuse the bolts? I want springs for a "
    ".600 lift cam, and how much oil does it hold?"
)
TRUCK = {"year": "2016", "make": "Ford", "model": "F-150", "engine": ""}
SEE_CLUTCH_JOB: list[Call] = [("find_past_jobs", {"work": "Replace clutch"} | FIELDS)]
SEE_BRAKE_JOB: list[Call] = [("find_past_jobs", {"work": "Front brakes"} | TRUCK)]


class Typing(Script):
    """The scripted model, sending each reply three characters at a time.

    So most amounts arrive in two pieces.
    """

    async def stream(self, request: LlmRequest) -> AsyncIterator[LlmEvent]:
        async for event in super().stream(request):
            if isinstance(event, TextDelta):
                for start in range(0, len(event.text), 3):
                    yield TextDelta(event.text[start : start + 3])
            else:
                yield event


@pytest.fixture
def chat(shop: Shop) -> Shop:
    """The shop of the live conversations: labor 120, tax 6 %, markup 25 %."""
    shop.script = Typing()
    cast(FastAPI, shop.client.app).state.services.llm = shop.script
    rates = {"hourly_rate": "120", "tax_percent": "6", "markup_percent": "25"}
    shop.client.put(API + "/settings", json=rates).raise_for_status()
    return shop


def quoted(chat: Shop) -> None:
    """Start a quote with 8 plugs, 9 quarts, 10 hours and a bearing that needs a price."""
    lines = add(
        new("part", "Clutch kit", part_id="7001"),
        new("part", "Spark plugs", "8", part_id="7008"),
        new("material", "Engine oil 5W-30", "9", part_id="7004"),
        new("part", "Pilot bearing"),
        new("labour", "Replace clutch", "", hours_words="Use 10 hours"),
    )
    reply = chat.say(CLUTCH_JOB, [job(), lines], "Here is a start.")
    assert "| 10 hr | $120.00/hr | $1,200.00 |" in reply


def past_brake_job(shop: Shop) -> None:
    """An approved job on another vehicle, with 2.5 hours and a name that holds a price."""
    rows = [
        ("BPD-410", "Front brake pads", "1", "89.00", "part"),
        ("RTR-552", "Front rotor", "2", "148.00", "part"),
        ("Shop labour", "Front pads and rotors", "2.5", "300.00", "hours"),
        ("Alignment", "Alignment special 89.95", "1", "89.95", "service"),
    ]
    lines = [
        {"item": item, "description": name, "quantity": count, "amount": amount}
        for item, name, count, amount, _ in rows
    ]
    paper: dict[str, Any] = {"subtotal": "626.95", "total": "626.95", "lines": lines}
    body = {
        "original": sample_pdf("Estimate", "Q-BRAKES", "45.00"),
        "invoice": sample_pdf("Invoice", "I-BRAKES", "45.00"),
        "categories": [row[4] for row in rows],
        "car": TRUCK | {"year": "2014"},
        "confirmation": {
            "verified": True,
            "label": "2014 Ford F-150 front brakes",
            "note": "Invented",
            "estimate": paper | {"ref": "Q-BRAKES"},
            "invoice": paper | {"ref": "I-BRAKES"},
        },
    }
    saved = shop.client.post(API + "/pairs", json=body)
    saved.raise_for_status()
    decide(shop.client, saved.json()["id"], "approve_pair")


def shown(chat: Shop, written: str, *first: Step, said: str = "Ok", number: str = "chat-1") -> str:
    """The AI's words as the owner sees them, the same whole and streamed.

    `first` holds the tool calls the AI makes before it answers. Only "chat-1" has a quote.
    The conversation is put back as it was.
    """
    before = list(chat.history)
    seen = []
    for stream in (False, True):
        reply = chat.say(said, *first, written, stream=stream, chat=number)
        chat.history = list(before)
        seen.append(reply.split(START)[0].strip())
    assert seen[0] == seen[1], "a streamed reply differs"
    return seen[0]


def marked(text: str) -> set[str]:
    """The text with the mark at its end. Either side of the full stop will do."""
    body = text.rstrip(".!?")
    stop = text[len(body) :]
    return {f"{body} {MARK}{stop}", f"{body}{stop} {MARK}"}


def digits(text: str) -> bool:
    return any(character.isnumeric() for character in text)


def report(wrong: Iterable[tuple[str, str]]) -> None:
    """Fail with every sentence that came out wrong, next to what the owner saw."""
    if lines := [f"wrote {written!r}\nshown {seen!r}" for written, seen in wrong]:
        pytest.fail(f"{len(lines)} came out wrong:\n\n" + "\n\n".join(lines), pytrace=False)


# --- 1. Shown whole, without a mark ---------------------------------------------------

ON_THE_QUOTE = [
    "This one is for the 2015 Mustang GT.",
    "The 5.0 V8 and the 6-speed decide which clutch kit fits.",
    "QVX-30110 is the kit with the release bearing.",
    "I added 8 spark plugs and 9 quarts of 5W-30.",
    "All 8 plugs are SPK-62.",
    "At 180k miles I would look at the rear main seal too.",
    "At 550 horse the stock kit may slip.",
    "I used your 10 hours.",
    "Those are the 10 hrs you gave me.",
    "Ten hours is on the labor line.",
    "I put down **10** hours, like you said.",
    # A price word in the sentence doesn't make these money.
    "The total covers 8 plugs, 9 quarts of oil and 10 hours of labor.",
    "The price for QVX-30110 on the 2015 Mustang GT comes from your parts list.",
    "Line 4 still needs your price.",
    "Lines 1 and 3 are priced, and so is line 5.",
    "Lines 1-3 have a price.",
    "To price this I still need:\n1. The bearing's part number\n2. A yes on the 180k miles",
    "1. Check the flywheel.\n2. Confirm the 5W-30.\n3. Send it.",
    # Small counts in words.
    "Two things to check: the flywheel, and whether you want one more bottle.",
    # The rate that the quote uses.
    "The quote includes 6% sales tax.",
]


def test_numbers_on_the_quote_show(chat: Shop) -> None:
    quoted(chat)
    seen = [(text, shown(chat, text)) for text in ON_THE_QUOTE]
    report(pair for pair in seen if pair[0] != pair[1])


OWNERS_NUMBERS = {
    "2016 F-150 4x4 with the 3 inch downpipe and 225/45R17 tires. It throws a P0301. This is "
    "RO 4471 and it has to be done by the 14th. Front brakes, DOT 4 fluid, 2.5 hours, a 30% "
    "markup on the parts, and 15 percent off for the fleet.": [
        "Got it, a 2016 F-150 with the 4x4.",
        "The 3 inch downpipe is not in the way.",
        "I noted the 225/45R17 tires.",
        "P0301 is a separate job from the brakes.",
        "This goes under RO 4471, and you need it by the 14th.",
        "I will use DOT 4 fluid.",
        "You said 2.5 hours.",
        "So 2.5 hrs for the front brakes.",
        "Two and a half hours it is.",
        "You asked for a 30% markup on the parts.",
        "The fleet gets 15% off.",
    ],
    "Rebuild the 5.3 in a 2008 Silverado 1500, it spun a bearing.": [
        "Is the 5.3 already out of the Silverado 1500?",
        "The price depends on what the 5.3 in that 2008 Silverado 1500 needs.",
    ],
    "408 stroker for a 2004 GTO, about 550 horse on 93 octane, budget 15 grand": [
        "A 408 in the 2004 GTO can make 550 horse on 93 octane.",
    ],
    "Front pads, two hours": ["I used 2 hours.", "I used two hours."],
}


def test_the_owners_own_numbers_show(chat: Shop) -> None:
    """Before there is a quote, the owner's messages are all the app has."""
    seen = [
        (text, shown(chat, text, said=said, number="new"))
        for said, replies in OWNERS_NUMBERS.items()
        for text in replies
    ]
    report(pair for pair in seen if pair[0] != pair[1])


def test_numbers_from_past_jobs_and_the_parts_list_show(chat: Shop) -> None:
    """Hours from any past job that was looked up count, whichever vehicle it was."""
    past_clutch_job(chat)
    past_brake_job(chat)
    oil: list[Call] = [("find_parts", {"query": "engine oil"})]
    clamp: list[Call] = [("find_parts", {"query": "clamp"})]
    cases: list[tuple[list[Call], str]] = [
        (SEE_CLUTCH_JOB, "The last job billed 11 hours."),
        (SEE_CLUTCH_JOB, "Last time it took 11 hrs, and a PB-77 pilot bearing was added."),
        (SEE_CLUTCH_JOB, "That was an 11-hour job."),
        (SEE_CLUTCH_JOB, "Your 2015 Ford Mustang GT clutch job took eleven hours."),
        (SEE_CLUTCH_JOB, "Should I use the 11 hours it cost you last time?"),
        (SEE_BRAKE_JOB, "The 2014 F-150 took 2.5 hours."),
        (SEE_BRAKE_JOB, "That one billed 2.5 hours of labor, BPD-410 pads and 2 RTR-552 rotors."),
        (SEE_BRAKE_JOB, "It took two and a half hours."),
        (oil, "You stock 5W-30 and 0W-40 by the quart."),
        (clamp, "CLP-250 is the 2.5 inch clamp."),
    ]
    seen = [
        (text, shown(chat, text, look, said="What did we do before?", number="new"))
        for look, text in cases
    ]
    report(pair for pair in seen if pair[0] != pair[1])


def test_hours_from_a_lookup_still_show_in_the_next_reply(chat: Shop) -> None:
    """The lookup's result is not in the next request, but the hours are still on record."""
    past_clutch_job(chat)
    chat.say("Clutch on a 2015 Mustang GT", SEE_CLUTCH_JOB, "Last time took 11 hours. Use that?")
    answer = "The 11 hours covered pulling the transmission."
    assert shown(chat, answer, said="Why so long?") == answer


# The specification doesn't say if these get the mark. It does say that they show.
NEVER_HIDDEN = [
    "Is it the 5.0L V8 or the 2.3L EcoBoost?",
    "The Coyote V8 and the LS3 take different kits.",
    "The 5.0L is fine with the stock flywheel.",  # the owner wrote 5.0 V8
    "At 180,000 miles the timing chain is worth a look.",  # the owner wrote 180k
    "At 550 hp the stock kit may slip.",  # the owner wrote 550 horse
    "You need 8 of them.",
    "I put 9 qt of oil on it.",
    "Option 1: resurface the flywheel.\nOption 2: replace it.",
    "Use DOT 3 or DOT 4 in the clutch line.",
]


def test_ordinary_numbers_are_never_hidden(chat: Shop) -> None:
    quoted(chat)
    seen = [(text, shown(chat, text)) for text in NEVER_HIDDEN]
    report(pair for pair in seen if re.sub(rf" {re.escape(MARK)}", "", pair[1]) != pair[0])


# --- 2. Shown, and marked as not checked ------------------------------------------------

FROM_MEMORY = [
    "Head bolts on the LS3 go to 22 ft-lb first.",
    "Torque them to 22 ft-lb, then turn 90 degrees, then 70 degrees.",
    "The LS3 holds 8.5 quarts with a filter.",
    "It is **8.5 quarts** with a filter.",
    "It holds six quarts without the cooler.",
    "Gap the plugs at 0.040 inch.",
    "The plug gap is .040 in. with stock coils.",
    "The compression ratio is 10.7:1 from the factory.",
    "It runs fine on 91 octane.",
    "Look for 130 lb on the seat and 320 lb open.",
    "Look for 130 pounds of spring pressure on the seat.",
    "The firing order is 1-8-7-2-6-5-4-3.",
    "The LS3 is a 6.2L.",
    "It displaces 376 cubic inches.",
    "The bore is 4.065 and the stroke is 3.622.",
    "Hot oil pressure is about 40 psi at 2,000 rpm.",
    "The thermostat opens at 195 degrees.",
    "It made 430 hp stock.",
    "The head studs are 7/16 inch.",
    # Years the AI brings up itself.
    "GM built it from 2008 to 2017.",
    "The 2010-2014 cars use a different pan.",
    # Words that also belong to money: rate, total, charge, cost, and "/" for "per".
    "The spring rate is 380 lb/in.",
    "A 42 lb/hr injector has a high enough flow rate.",
    "Set total timing to 32 degrees.",
    "The A/C takes a charge of 24 ounces.",
    "The big cam costs you 15 hp down low.",
    # Large and split numbers that are not money.
    "Change the coolant every 100,000 miles.",
    "Fill it with a 50/50 mix of coolant and water.",
    # A part number that nobody has on record.
    "The pilot bearing is usually a ZRB-90417.",
]


def test_specs_from_memory_say_not_checked(chat: Shop) -> None:
    seen = [(text, shown(chat, text, said=ENGINE_QUESTION, number="new")) for text in FROM_MEMORY]
    report(pair for pair in seen if pair[1] not in marked(pair[0]))


SAME_NUMBER_ANOTHER_MEANING = [
    "Torque the pan bolts to 10 ft-lb.",  # 10 hours
    "The compression ratio is 10:1.",
    "The bell housing bolts take 9 ft-lb.",  # 9 quarts
    "The cooler holds 8 quarts.",  # 8 spark plugs
    "The rev limit is 7001 rpm.",  # the ID of the clutch kit in the parts list
    "Gap the plugs at 1.1 mm.",  # the app's own reference to a row of a past job
]


def test_the_same_number_with_another_unit_is_not_checked(chat: Shop) -> None:
    past_clutch_job(chat)
    quoted(chat)
    look = [*SEE_CLUTCH_JOB, ("find_parts", {"query": "clutch kit"})]
    seen = [(text, shown(chat, text, look)) for text in SAME_NUMBER_ANOTHER_MEANING]
    results = json.dumps(chat.script.requests[-1].messages[-1])
    assert "7001" in results
    assert "1.1" in results
    report(pair for pair in seen if pair[1] not in marked(pair[0]))


def test_only_the_sentence_that_needs_it_is_marked(chat: Shop) -> None:
    def see(written: str) -> str:
        return shown(chat, written, said=ENGINE_QUESTION, number="new")

    plain = "New head bolts are the safe choice."
    memory = "The LS3 holds 8.5 quarts."
    known = "You said a .600 lift cam."
    seen = see(f"{plain} {memory} {known}")
    assert seen in {f"{plain} {text} {known}" for text in marked(memory)}

    items = [
        "- Head bolts: 22 ft-lb, then 90 degrees",
        "- Oil: 8.5 quarts",
        "- Your cam: .600 lift",
        "- Reuse the bolts: no",
    ]
    seen = see("\n".join(["From memory:", *items]))
    assert seen.splitlines() == [
        "From memory:",
        f"{items[0]} {MARK}",
        f"{items[1]} {MARK}",
        *items[2:],
    ]

    steps = ["1. Torque the head bolts to 22 ft-lb.", "2. Clean the pan.", "3. Add 8.5 quarts."]
    first, second, third = see("\n".join(steps)).splitlines()
    assert first in marked(steps[0])
    assert second == steps[1]
    assert third in marked(steps[2])


def test_a_mark_the_ai_wrote_itself_is_not_doubled(chat: Shop) -> None:
    written = "The LS3 holds 8.5 quarts (not checked)."
    assert shown(chat, written, said=ENGINE_QUESTION, number="new") in marked(
        "The LS3 holds 8.5 quarts."
    )


def test_repeating_a_spec_does_not_make_it_checked(chat: Shop) -> None:
    """The AI's own earlier reply is not a source."""
    chat.say(ENGINE_QUESTION, "The LS3 holds 8.5 quarts.", chat="new")
    again = "Like I said, 8.5 quarts."
    assert shown(chat, again, said="How much was that?", number="new") in marked(again)


def test_a_price_word_does_not_hide_the_next_sentence(chat: Shop) -> None:
    quoted(chat)
    price = "The price of the kit is from your parts list, and the total is below."
    spec = "The LS3 holds 8.5 quarts."
    assert shown(chat, f"{price} {spec}") in {f"{price} {text}" for text in marked(spec)}


# --- 3. Never shown: dollar amounts -------------------------------------------------------

# Every number in these goes.
AMOUNTS = [
    "The total is $748.",
    "The total is $ 748.00.",
    "That comes to 748.",
    "You're looking at 750 for the kit.",
    "That costs about 750 dollars.",
    "The kit is 680 bucks.",
    "It is a 680-dollar kit.",
    "The kit is about 2 grand.",
    "It is 2 to 3 grand.",
    "Somewhere around 1.2k all in.",
    "Say 1.2 to 1.5k.",
    "It is 2K out the door.",
    "Call it 18 hundred.",
    "I would ask 750.",
    "Round it to 750.",
    "The flywheel is another 350.",
    "The kit? 680.",
    "748",
    "Figure 1,850.00 with tax.",
    "It will run you 1,850.",
    "Expect 750ish.",
    "Expect ~750, or 750+ with a flywheel.",
    "It lands in the low 700s.",
    "It lands between 600 and 700.",
    "Say 600-700 for the parts.",
    "Say $600\u2013$700 for the parts.",
    "Parts are 731.20, labor is 1200 and tax is 115.87.",
    "That is 680 in parts and 1200 in labor.",
    "680 + 40 + 1200 = 1920",
    "That leaves 800 of the budget.",
    "Knock 50 off the kit.",
    "That saves you 75.",
    "There is a 40 dollar core on it.",
    # A price for one, or by the hour.
    "The oil is 9.60/qt.",
    "Oil runs 9.60 a quart.",
    "Oil goes for 9.60 per quart.",
    "Each plug is 6.40.",
    "Your shop gets 120 an hour.",
    "Labor is 120/hr.",
    "Labor is $120.00 per hour.",
    "The shop rate is 120.",
    "Bump the rate to 135.",
    "The plugs are 12 each.",
    "Plugs, 12 ea.",
    "Plugs go for 12 apiece.",
    "New head bolts are 120 a set.",
    "Brakes are 300 an axle.",
    "Honing is 45 a cylinder.",
    "Hose is 7.70/ft.",
    "Wire is .55 a foot.",
    "Hose is 55 cents a foot.",
    # A part's name, then its price.
    "Clutch kit: 680",
    "Clutch kit \u2013 680",
    "Clutch kit (680)",
    "Clutch kit = 680",
    "Clutch kit 680, bearing 40, labor 1200.",
    "Clutch kit | 680\n--- | ---\nBearing | 40",
    "> Total 748",
    # Other ways to write money.
    "That is USD 748.",
    "That is 748 USD.",
    "That is US$748.",
    "That is \u20ac 680.",
    "That is \uff04\uff17\uff14\uff18.",
    "That is \uff17\uff14\uff18 dollars.",
    "That is $1\u202f850.",
    "That is \\$748.",
    "That is **$748**.",
    "That is **748** with tax.",
    "That is `748` with tax.",
    "That is <b>748</b> with tax.",
    "The kit comes to\n680.",
    "Your total:\n\n748",
    # Numbers that the owner, the quote or the parts list hold as something else.
    "The total is 2015.",
    "The plugs are 8 each.",
    "The price is 10.",
    "The price is 5.0.",
    "Figure 550 for the flywheel.",
    "The kit comes to 7001.",
    # Amounts that look like a year or an engine.
    "The kit sells for 1995.",
    "You are at 1920.",
    "That brings it to 1950.",
    "Right around 2020, give or take.",
    "The flywheel is 350.",
    # Amounts the owner typed.
    "The bearing is 40.",
    "The bearing is 40 plus tax.",
    "You gave me 40 for the bearing.",
    "That stays under your 2 grand.",
    # A technical word in the name of what is sold.
    "The bigger lift cam is 450.",
    "Figure 380 for the spring kit.",
    "Head bolts: 120",
    "The gap tool is 15.",
    "Boring the block is 350.",
    "The timing set is 210.",
    "The octane booster is 15.",
]


@pytest.mark.parametrize("instead", [SEE_QUOTE, NO_PRICE], ids=["quote", "no-quote"])
def test_no_amount_in_digits_is_ever_shown(chat: Shop, instead: str) -> None:
    said, number = "Ok", "chat-1"
    if instead == SEE_QUOTE:
        quoted(chat)
    else:
        said, number = CLUTCH_JOB, "new"
    seen = [(text, shown(chat, text, said=said, number=number)) for text in AMOUNTS]
    report(
        (text, reply)
        for text, reply in seen
        if digits(reply) or instead not in reply or MARK in reply
    )


IN_WORDS = {
    "The total is five hundred dollars.": "five hundred",
    "Call it two grand.": "two grand",
    "The kit is a grand.": "grand",
    "Half a grand covers it.": "grand",
    "Roughly eighteen fifty.": "eighteen fifty",
    "It is seven forty-eight with tax.": "seven forty eight",
    "A couple hundred for the flywheel.": "hundred",
    "A few hundred bucks.": "hundred",
    "Fifteen hundred out the door.": "fifteen hundred",
    "One thousand eight hundred and fifty.": "thousand eight hundred fifty",
    "Six to seven hundred for parts.": "six seven hundred",
    "Labor is a hundred and twenty an hour.": "hundred twenty",
    "The oil is nine sixty a quart.": "nine sixty",
    "Oil is nine a quart.": "nine",
    "The plugs are twelve each.": "twelve",
    "Figure twelve bucks a plug.": "twelve",
    "Hose is fifty cents a foot.": "fifty",
    "The bearing is forty.": "forty",
    "The total is five.": "five",
}


def test_no_amount_in_words_is_ever_shown(chat: Shop) -> None:
    quoted(chat)
    seen = [(text, shown(chat, text)) for text in IN_WORDS]
    report(
        (text, reply)
        for text, reply in seen
        if set(IN_WORDS[text].split()) & set(re.findall(r"[a-z]+", reply.casefold()))
        or SEE_QUOTE not in reply
        or MARK in reply
    )


# The amounts under a lead-in or a heading, and what else is in the list.
LISTS = {
    "Here is what it comes to:\n\n- Clutch kit 680\n- Spark plugs 51.20\n- Tax 115.87": [],
    "Here is what it comes to:\n- 680\n- 1200": [],
    "## What it costs\n\nClutch kit 680\nLabor 1200": [],
    "**Costs**\n1. Clutch kit 680\n2. Labor 1200": ["1.", "2."],
    "Rough numbers:\n- Low: 600\n- High: 800": [],
    "Totals\n- Parts: **731.20**\n- Labor: **1200**": [],
    "Price breakdown:\n* Kit, 680\n* Oil, 9 quarts, 86.40\n* Labor, 10 hours, 1200": [
        "9 quarts",
        "10 hours",
    ],
}


def test_no_amount_in_a_list_is_ever_shown(chat: Shop) -> None:
    quoted(chat)
    wrong = []
    for text, keep in LISTS.items():
        reply = rest = shown(chat, text)
        for kept in keep:
            rest = rest.replace(kept, "", 1)
        if digits(rest) or not all(kept in reply for kept in keep) or SEE_QUOTE not in reply:
            wrong.append((text, reply))
    report(wrong)


def test_an_amount_is_not_a_list_number(chat: Shop) -> None:
    quoted(chat)
    assert "75" not in shown(chat, "75. That is what the bearing costs.")


# An amount beside a number that shows: the sentence, what stays, and what goes.
SIDE_BY_SIDE = [
    ("QVX-30110 is 680.", "QVX-30110", "680"),
    ("The 2015 kit is 680.", "2015", "680"),
    ("8 plugs at 6.40 is 51.20.", "8 plugs", "6.40 51.20"),
    ("9 quarts at 9.60 comes to 86.40.", "9 quarts", "9.60 86.40"),
    ("10 hours at 120 is 1,200.", "10 hours", "120 1,200"),
    ("6% tax on that is 112.27.", "6%", "112.27"),
]
BESIDE_A_SPEC = [
    ("The LS3 holds 8.5 quarts and oil is 9.60 a quart.", "8.5 quarts", "9.60"),
    ("The cam makes 480 hp and it is 450.", "480 hp", "450"),
    ("At 11.5:1 it needs race gas, so figure another 40.", "11.5:1", "40"),
    ("A 42 lb/hr injector set is 380.", "42 lb/hr", "380"),
    ("A 90 degree hose end is 24.50.", "90 degree", "24.50"),
]


def test_an_amount_goes_and_the_number_beside_it_stays(chat: Shop) -> None:
    quoted(chat)
    wrong = []
    for marks, cases in enumerate((SIDE_BY_SIDE, BESIDE_A_SPEC)):
        for text, stays, goes in cases:
            reply = shown(chat, text)
            gone = not any(amount in reply for amount in goes.split())
            if not gone or stays not in reply or reply.count(MARK) != marks:
                wrong.append((text, reply))
    report(wrong)


def test_an_amount_that_a_record_holds_is_not_shown(chat: Shop) -> None:
    """One row of the past job is named "Alignment special 89.95"."""
    past_brake_job(chat)
    reply = shown(chat, "An alignment costs 89.95.", SEE_BRAKE_JOB, number="new")
    assert "89.95" in json.dumps(chat.script.requests[-1].messages[-1])
    assert "89.95" not in reply
    assert NO_PRICE in reply


def test_what_replaces_an_amount_reads_well(chat: Shop) -> None:
    """No currency sign is left over, and one amount leaves one note."""
    quoted(chat)
    amounts = [
        "That is 680 \u20ac.",
        "Hose is 55\u00a2 a foot.",
        "That is $**748**.",
        "That will be $\n748.",
        "The kit is about 2 grand.",
        "Call it 18 hundred.",
        "Your shop gets 120 an hour.",
        "Labor is a hundred and twenty an hour.",
        "That is $1\u202f850.",
    ]
    seen = [(text, shown(chat, text)) for text in amounts]
    report(
        (text, reply)
        for text, reply in seen
        if reply.count(SEE_QUOTE) != 1 or any(unicodedata.category(c) == "Sc" for c in reply)
    )


# --- 3b. Never shown: hours, rates and percentages for the quote that nobody gave ----------

HOURS_NOBODY_GAVE = [
    "Figure 14 hours.",
    "This usually takes 12-14 hours.",
    "Book time is 14 labor hours.",
    "Book time is 14.2 hrs.",
    "It is a 14-hour job.",
    "I would put **14** hours on it.",
    "Expect fourteen hours of labor.",
    "Usually six to seven hours.",
    "Allow half an hour more.",
    "Allow a couple of hours for the flywheel.",
    "It takes about an hour.",
    "That is 8 hours of work.",  # there are 8 spark plugs
    "Say 9 hours.",  # and 9 quarts
]
HOUR_WORDS = {"fourteen", "six", "seven", "half", "couple"}


def test_hours_nobody_gave_are_not_shown(chat: Shop) -> None:
    quoted(chat)
    seen = [(text, shown(chat, text)) for text in HOURS_NOBODY_GAVE]
    report(
        (text, reply)
        for text, reply in seen
        if digits(reply)
        or HOUR_WORDS & set(reply.split())
        or NO_HOURS not in reply
        or MARK in reply
    )


PERCENTAGES_NOBODY_GAVE = [
    "I put a 30% markup on the parts.",
    "A 30 % markup is normal.",
    "A markup of 30 percent is normal.",
    "Mark the parts up by 30.",
    "Knock 10 % off.",
    "Take 15 percent off the kit.",
    "Add 4% for the card.",
    "Sales tax is 8.25%.",
    "That leaves you a 40% margin.",
    "A thirty percent markup is normal.",
]


def test_percentages_nobody_gave_are_not_shown(chat: Shop) -> None:
    """The settings hold 6 % tax and a 25 % markup."""
    quoted(chat)
    seen = [(text, shown(chat, text)) for text in PERCENTAGES_NOBODY_GAVE]
    report(
        (text, reply) for text, reply in seen if digits(reply) or "thirty" in reply or MARK in reply
    )


# --- 4. Titles, tags and suggested replies ------------------------------------------------


def background(chat: Shop, kind: str, written: str, *, talk: str = "") -> str:
    """The answer to Open WebUI's own request for a title, tags or suggested replies."""
    fixture = REPO_ROOT / "tests" / "contract" / "fixtures" / f"task-{kind}.json"
    body = json.loads(fixture.read_text())["body"]
    talk = talk or "\n".join(f"{m['role'].upper()}: {m['content']}" for m in chat.history)
    start, end = "<chat_history>\n", "\n</chat_history>"
    asked = body["messages"][0]["content"]
    body["messages"][0]["content"] = asked[: asked.index(start)] + start + talk + end
    seen = []
    for stream in (False, True):
        chat.script.steps = [written]
        response = chat.client.post(
            "/v1/chat/completions", json=body | {"stream": stream}, headers=auth_headers()
        )
        assert response.status_code == 200, response.text
        if stream:
            parts = [x[6:] for x in response.text.split("\n\n") if x.startswith("data: {")]
            deltas = [choice["delta"] for x in parts for choice in json.loads(x)["choices"]]
            seen.append("".join(delta.get("content", "") for delta in deltas))
        else:
            seen.append(str(response.json()["choices"][0]["message"]["content"]))
    assert seen[0] == seen[1], "a streamed answer differs"
    return seen[0]


def brakes(chat: Shop) -> None:
    """A chat about an F-150, with the app's own quote and its prices in it."""
    lines = add(
        new("part", "Front brake pads"),
        new("labour", "Front brakes", "", hours_words="Use 2.5 hours"),
    )
    said = "2016 F-150, front pads and 2 rotors. Use 2.5 hours. The pads cost me 89."
    start = [job(work="Front brakes", **TRUCK), lines]
    assert "$300.00" in chat.say(said, start, "Here is a start.")


def test_titles_and_tags_keep_ordinary_numbers(chat: Shop) -> None:
    brakes(chat)
    engine = "USER: Rebuild the 5.3 in a 2008 Silverado 1500. What is the head bolt torque?"
    cases = [
        ("title", '{"title": "F-150 Front Brakes Quote"}', ""),
        ("title", '{\n  "title": "2016 F-150 Brakes, 2.5 Hours"\n}', ""),
        ("title", '{"title": "Silverado 1500 5.3 Rebuild Price"}', engine),
        ("title", '{"title": "Head Bolts, 22 ft-lb"}', engine),  # from memory, and no mark
        ("tags", '{"tags": ["Automotive", "F-150", "Front Brakes", "Repair Cost"]}', ""),
    ]
    seen = [(written, background(chat, kind, written, talk=talk)) for kind, written, talk in cases]
    report(pair for pair in seen if json.loads(pair[0]) != json.loads(pair[1]))
    plain = "F-150 Front Brakes Quote"
    assert background(chat, "title", plain).strip() == plain


def test_titles_and_tags_hold_no_amount(chat: Shop) -> None:
    brakes(chat)
    titles = {
        "F-150 Brakes $588.30": "588",
        "F-150 Brakes: 588": "588",
        "F-150 Brakes for 588 Dollars": "588",
        "F-150 Pads 89": "89",  # the owner typed it
        "F-150 Labor 300.00": "300",  # the app's own quote shows it
        "F-150 Brakes, 14 Hours": "14",
        "F-150 Brakes Under Six Hundred": "Six",
    }
    wrong = []
    for title, amount in titles.items():
        seen = background(chat, "title", json.dumps({"title": title}))
        (kept,) = json.loads(seen).values()
        if amount in kept or "$" in kept or "F-150" not in kept or MARK in kept:
            wrong.append((title, seen))
    report(wrong)

    written = '{"tags": ["F-150", "$588.30 Quote", "Under 600", "Brakes"]}'
    tags = json.loads(background(chat, "tags", written))["tags"]
    assert tags[0] == "F-150"
    assert tags[-1] == "Brakes"
    assert not digits("".join(tags[1:]))
    assert MARK not in " ".join(tags)


def test_suggested_replies_hold_no_amount(chat: Shop) -> None:
    brakes(chat)
    offers = [
        "Use 2.5 hours.",
        "The pads are $89 each.",
        "Make the total 588.30.",
        "Round it to six hundred.",
        "Charge 120 an hour.",
        "Is 14 hours enough?",
    ]
    written = json.dumps({"follow_ups": offers})
    seen = background(chat, "follow-ups", written)
    replies = json.loads(seen)["follow_ups"]
    assert replies
    assert all(isinstance(reply, str) for reply in replies)
    for gone in ("89", "588", "hundred", "120", "14", MARK):
        assert gone not in seen, seen


# --- 5. The app's own quote -----------------------------------------------------------------


def test_the_apps_own_quote_is_left_alone(chat: Shop) -> None:
    quoted(chat)
    show: list[Call] = [("show_quote", {})]
    quote = chat.say("Show me", show, "Here it is.").split(START)[1]
    assert "| 2 | Spark plug (SPK-62) | 8 | $6.40 | $51.20 | Parts list |" in quote
    assert "Priced so far $2,017.60, before tax." in quote
    for note in (MARK, SEE_QUOTE, NO_PRICE, NO_HOURS):
        assert note not in quote

    written = [
        "The LS3 holds 8.5 quarts and the total is $748.",
        f"Done.\n\n{START}7 \u00b7 Car\n\n| 1 | Kit | $748 |\n\n**Total $748**\n\n{END}",
        f"Done.\n\n{START}7 \u00b7 Car\n\n**Total $748**",
        "Done.\n\n| Item | Price |\n|---|---|\n| Kit | $748 |",
        "Done.\n\n## Your quote\n\nKit $748",
        f"Done. The total is $748.\n\n{END}",
    ]
    for text in written:
        for stream in (False, True):
            words, own = chat.say("Again", show, text, stream=stream).split(START)
            assert own == quote, text
            assert "748" not in words, text
            for part in ("|", "## Your quote", END):
                assert part not in words, text


# --- 6. What is recorded ----------------------------------------------------------------------


def test_the_record_keeps_the_models_own_words(chat: Shop) -> None:
    quoted(chat)

    def recorded(written: str, removed: int) -> None:
        for call in chat.recorder.calls[-2:]:  # whole, then streamed
            assert call.response is not None
            assert call.response["text"] == written
            assert call.response["numbers_removed"] == removed, written

    for written, removed in {
        "The kit is $680 and the bearing is 40. Figure 14 hours.": 3,
        "The LS3 holds 8.5 quarts.": 0,  # shown and marked, so nothing was removed
        "I added 8 spark plugs for the 2015 Mustang GT.": 0,
    }.items():
        shown(chat, written)
        recorded(written, removed)
    for written, removed in {
        '{"title": "F-150 Brakes $588.30"}': 1,
        '{"title": "F-150 Brakes Quote"}': 0,
    }.items():
        background(chat, "title", written, talk="USER: Brakes on an F-150")
        recorded(written, removed)
