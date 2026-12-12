"""The interim numbers guard: currency amounts only (DEVELOPER_PLAN §7.4; D-037)."""

import itertools
import math
import random
import time

import pytest

from estimator.orchestrator import numbers_guard
from estimator.orchestrator.numbers_guard import PLACEHOLDER, NumbersGuard, scrub


def digits(text: str) -> bool:
    return any(char.isdecimal() for char in text)


# Review round 2 (#12 F1) and the Owner's decision (D-037): these must stay closed.
CURRENCY = [
    "1,200 US dollars",
    "500 Canadian dollars",
    "500\u20ac",
    "1.200 \u20ac",
    "300 \u00a3",
    "1,200 (USD)",
    "$1,000 or 2,000",
    "between $1,000 and 2,000",
    "$1 200",
    "$.99",
    "500 yen",
    "Rs. 500",
    "\u20b9500",
    "\uff04\uff11\uff12\uff10\uff10",  # fullwidth dollar sign and digits
    "\uff11\uff12\uff10\uff10 \uff35\uff33\uff24",  # fullwidth "USD"
    "| Item | Cost ($) |\n|---|---|\n| Paint | 300 |",
    "Labour: 40 hours at $85/hour.",
    "The labour rate is 85 per hour.",
    "Total: 4,800",
    "**Cost breakdown**\n- Paint: 300\n- Labour: 4,500",
    "Paint: 300\nLabour: 4,500 USD",
    # Review round 4 (#12 F1, F2 and the reviewer's suggestions).
    "## Cost estimate\n\n### Materials\n\n- Paint: 300\n- Primer: 150\n\n### Labour\n\n"
    "- Painter: 2 days at 400",
    "CAD 1,200",
    "1,200 CAD",
    "RUB 500",
    "**Costs:**\n\n- Paint 300\n- Labour 400",
    "Costs:\n\n\n1. Paint 300",
    "| Item | Amount |\n|---|---|\n| Paint | 300 |",
]


@pytest.mark.parametrize("text", CURRENCY)
def test_currency_amounts_are_removed(text: str) -> None:
    clean, removed = scrub(text)
    assert removed >= 1
    assert PLACEHOLDER in clean
    assert not digits(clean.replace("1. ", "")), clean


KEPT = [
    "Two coats over 5,000 sq ft, step 3 of 4.",
    "1. Measure the room.\n2. Choose a finish.",
    "Use 2x4 studs at 16 inch centres.",
    "The costume has 3 sizes; Mrs Smith wants 2.",  # money words only as whole words
    "Dollars and cents, but no figures.",
    "The CAD drawing shows a 12 m wall and 3 windows.",  # computer-aided design
    "Rub 2 coats of wax in, then rub 3 more; cad 4 and RUBs 5 are not codes.",
    "Steps:\n\n1. Sand.\n2. Apply 2 coats.",  # a colon outside money
]


@pytest.mark.parametrize("text", KEPT)
def test_other_numbers_are_kept(text: str) -> None:
    assert scrub(text) == (text, 0)


def test_money_covers_its_whole_block_but_not_the_next() -> None:
    text = "Paint: 300\nLabour: 4,500 dollars\n\nThen 2 coats."
    assert scrub(text) == (
        f"Paint: {PLACEHOLDER}\nLabour: {PLACEHOLDER} dollars\n\nThen 2 coats.",
        2,
    )


def test_money_in_a_later_block_does_not_reach_back() -> None:
    text = "Paint: 300\n\nAll prices in USD."
    assert scrub(text) == (text, 0)


def test_a_money_heading_covers_its_section() -> None:
    text = "## Costs\n\n1. Paint 300\n2. Labour 4,500\n\n## Schedule\n\nDay 2, step 3."
    assert scrub(text) == (
        f"## Costs\n\n1. Paint {PLACEHOLDER}\n1. Labour {PLACEHOLDER}\n\n"
        "## Schedule\n\nDay 2, step 3.",
        2,
    )


def test_a_money_section_ends_only_at_a_heading_of_its_level_or_higher() -> None:
    text = (
        "## Costs\n\n### Step 2\n\n1 x 300\n\n## Plan\n\n### Day 3\n\n"
        "# Costs\n\n## Day 4\n\n# End 5"
    )
    assert scrub(text) == (
        f"## Costs\n\n### Step {PLACEHOLDER}\n\n{PLACEHOLDER} x {PLACEHOLDER}\n\n"
        f"## Plan\n\n### Day 3\n\n# Costs\n\n## Day {PLACEHOLDER}\n\n# End 5",
        4,
    )


def test_a_money_block_ending_with_a_colon_covers_the_next_block_only() -> None:
    text = "Here are the costs:\n\n- Paint 300\n\n- Sand 2 times"
    assert scrub(text) == (f"Here are the costs:\n\n- Paint {PLACEHOLDER}\n\n- Sand 2 times", 1)
    text = "**Total**:\n\n300 for 2 rooms:\n\n4 coats\n\n## Notes 5\n\n6"
    assert scrub(text) == (
        f"**Total**:\n\n{PLACEHOLDER} for {PLACEHOLDER} rooms:\n\n{PLACEHOLDER} coats"
        "\n\n## Notes 5\n\n6",
        3,
    )


def test_a_heading_number_before_money_is_kept() -> None:
    assert scrub("## Option 2\n\nCost: $300") == (f"## Option 2\n\nCost: ${PLACEHOLDER}", 1)


def test_list_numbering_is_renumbered_only_in_money_context() -> None:
    assert scrub("Costs:\n  2) Paint 300\n10. Labour 400") == (
        f"Costs:\n  1) Paint {PLACEHOLDER}\n1. Labour {PLACEHOLDER}",
        2,
    )
    assert scrub("Steps:\n  2) Paint\n10. Sand") == ("Steps:\n  2) Paint\n10. Sand", 0)


def test_a_too_long_block_is_treated_as_money() -> None:
    held = "x" * numbers_guard._MAX_BLOCK_HOLD
    assert scrub(f"5 {held}") == (f"{PLACEHOLDER} {held}", 1)
    short = "x" * (numbers_guard._MAX_BLOCK_HOLD - 10)
    assert scrub(f"5 {short}\n\n6") == (f"5 {short}\n\n6", 0)


def test_a_too_long_heading_block_still_covers_its_section_if_it_mentions_money(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(numbers_guard, "_MAX_BLOCK_HOLD", 4)
    text = "## 12 and more, at cost\n\nThen 3."
    expected = (f"## {PLACEHOLDER} and more, at cost\n\nThen {PLACEHOLDER}.", 2)
    assert scrub(text) == expected
    assert stream(list(text)) == expected


def test_text_already_examined_is_not_examined_again_after_the_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Round 4: re-reading "CAD\t" from the tail, then "1 x" again, made a false "CAD\t1".
    monkeypatch.setattr(numbers_guard, "_MAX_BLOCK_HOLD", 8)
    text = "### 1 x CAD\tmore\n\n3"
    expected = (f"### {PLACEHOLDER} x CAD\tmore\n\n3", 1)
    assert scrub(text) == expected
    assert stream(list(text)) == expected


def stream(chunks: list[str]) -> tuple[str, int]:
    guard = NumbersGuard()
    out = "".join(guard.feed(chunk) for chunk in chunks) + guard.flush()
    return out, guard.removed


STREAM_TEXTS = [
    "The total is $12,345.67, all in.\n\nUse 2 coats.",
    "Roughly 1 200 USD, \uff11\uff12 or 1\u00a0200.",
    "Steps:\n1. Measure 2 rooms.\n  2) Paint\n3.5 litres",
    "## Costs\n\n1. Paint 300\n2. Labour 4,500\n\n## Day 2\n",
    "| Item | Cost ($) |\n|---|---|\n| Paint | 300 |\n\nRoom 4.",
    "Option 2 costs\n  3. more\n# 5 rates\nnone 7\n\nstill 8",
    "a costume 9 \n   \n  4. x 1,200 dollars",
    "## Cost\n\n### Step 2\n\n- 300\n\n## Plan 3\n\n# Total\n\n## 4",
    "**Costs:**\n\n  \n- 300\n\n5 CAD 6 and a CAD plan 7, RUB\u00a08",
]


@pytest.mark.parametrize("text", STREAM_TEXTS)
def test_every_split_into_two_or_three_chunks_matches_scrub(text: str) -> None:
    expected = scrub(text)
    for i, j in itertools.combinations_with_replacement(range(len(text) + 1), 2):
        assert stream([text[:i], text[i:j], text[j:]]) == expected, (i, j)


@pytest.mark.parametrize("text", STREAM_TEXTS)
def test_character_by_character_matches_scrub(text: str) -> None:
    assert stream(list(text)) == scrub(text)


PIECES = [
    *("1", "23", "4,5", "6.7", "\u00a0", "\uff11", " ", "\t", "\n", "\n\n", "   \n"),
    *("#", "## ", "$", "\u20ac", "cost", "costume", "USD", "\uff35\uff33\uff24", "dol"),
    *("lars", "rate", "s", "x", ". ", ") ", "| ", "1. ", "  2) ", "\u0301"),
    *("### ", "# ", ":", "**", "CAD", " CAD", "RUB", "amount"),
]


@pytest.mark.parametrize("bound", [5, 2000])
def test_random_texts_and_chunkings_match_scrub(
    bound: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(numbers_guard, "_MAX_BLOCK_HOLD", bound)
    rng = random.Random(bound)  # noqa: S311 - reproducible test data, not security
    for _ in range(2000):
        text = "".join(rng.choice(PIECES) for _ in range(rng.randint(1, 30)))
        cuts = sorted(rng.sample(range(len(text) + 1), rng.randint(0, min(8, len(text)))))
        chunks = [text[a:b] for a, b in zip([0, *cuts], [*cuts, len(text)], strict=True)]
        expected = scrub(text)
        assert stream(chunks) == expected, (text, chunks)
        assert stream(list(text)) == expected, text


def test_text_is_released_until_a_number_could_be_an_amount() -> None:
    guard = NumbersGuard()
    assert guard.feed("We need ") == "We need "
    assert guard.feed("2 coats") == ""  # held: the block may still mention money
    assert guard.feed(".\n") == ""
    assert guard.feed("\nNext") == "2 coats.\n\nNext"  # the block ended without money
    assert guard.flush() == ""
    assert guard.removed == 0


def test_in_money_context_only_a_trailing_number_is_held() -> None:
    guard = NumbersGuard()
    assert guard.feed("It costs $1,") == "It costs $"
    assert guard.feed("234 for ") == f"{PLACEHOLDER} for "
    assert guard.feed("the frame.") == "the frame."
    assert guard.flush() == ""
    assert guard.removed == 1


def test_a_money_word_split_across_chunks_is_found() -> None:
    assert stream(["About 300 dol", "lars"]) == (f"About {PLACEHOLDER} dollars", 1)
    assert stream(["About 300 co", "stume"]) == ("About 300 costume", 0)


# Review round 2 (#12 F2): the work stays linear, whatever the input.
LONG = {
    "digits": "7" * 50_000,
    "money digits": "$" + "7" * 50_000,
    "digit groups": "1," * 25_000,
    "lines": "$1\n" * 16_000,
    "paragraphs": "2 coats\n\n" * 5_000,
    "long words": ("x" * 1_990 + " 5 ") * 25,
    "indentation": " " * 50_000 + "1. x",
}


@pytest.mark.parametrize("text", LONG.values(), ids=LONG.keys())
def test_long_input_is_handled_in_linear_time(text: str) -> None:
    started = time.perf_counter()
    whole = scrub(text)
    chunked = stream([text[i : i + 7] for i in range(0, len(text), 7)])
    by_char = stream(list(text))
    # Linear work takes well under a second here; quadratic work takes minutes.
    assert time.perf_counter() - started < 10
    if "$" in text:
        for out, _ in (whole, chunked, by_char):
            assert not digits(out)


def test_a_number_longer_than_the_hold_is_replaced_in_parts() -> None:
    out, removed = stream(list("$" + "9" * 1_000))
    assert out == "$" + PLACEHOLDER * removed
    assert 1 < removed <= math.ceil(1_000 / 64)
