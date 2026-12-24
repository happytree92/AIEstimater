"""Only a part's own number finds its price. When the records are unclear, the app asks.

The shop, its records and the scripted model are those of `test_similar_jobs.py`. It charged 23.00
for the pilot bearing PB-77 on the clutch job, its oldest record.
"""

import pytest

from tests.integration import test_similar_jobs as similar
from tests.integration.test_quote_chat import add, new
from tests.integration.test_similar_jobs import (
    ASK,
    CAMRY,
    F150,
    MUSTANG,
    Garage,
    bill,
    job,
    list_parts,
    start,
    tell,
)
from tests.integration.test_suggested_quotes import row

shop = similar.shop

NAME = "Pilot bearing, replaces PB-76"
ASKS = "**needs your price**"


def sell(shop: Garage, ref: str, item: str, name: str, amount: str) -> None:
    """A newer past job with this one part, on no vehicle that the shop entered."""
    bill(shop, ref, f"Job {ref}", None, [[item, name, "1", amount, "part"]])


def quoted(shop: Garage, name: str, quantity: str = "1", **values: str) -> str:
    lines = add(new("part", name, quantity, **values))
    return row(start(shop, ASK, [job(F150, "Clutch"), lines]), 1)


def test_a_part_never_gets_the_past_price_of_the_one_it_replaces(shop: Garage) -> None:
    sell(shop, "A", "PB-78", NAME, "31.00")
    sell(shop, "B", "PB-76", "Pilot bearing", "19.00")
    for name in ("Pilot bearing PB-78", "PB-78", "Pilot bearing PB-78, replaces PB-76"):
        assert "(PB-78) | 1 | $31.00 | $31.00 | Suggested from Job A |" in quoted(shop, name), name


def test_a_part_never_gets_the_listed_price_of_the_one_it_replaces(shop: Garage) -> None:
    list_parts(shop, ("TEST-076", "PB-76", "Pilot bearing", "19.00"))
    sell(shop, "A", "PB-78", NAME, "31.00")
    assert "(PB-78) | 1 | $31.00 | $31.00 | Suggested from Job A |" in quoted(shop, "PB-78")
    # The line has the name from the invoice now. A corrected vehicle looks its price up again.
    reply = tell(shop, "It is a 2012 Camry", [job(CAMRY, "Clutch")])
    assert "(PB-78) | 1 | $31.00 | $31.00 | Suggested from Job A |" in row(reply, 1)


def test_a_part_listed_without_a_price_finds_only_its_own_number(shop: Garage) -> None:
    list_parts(shop, ("TEST-078", "PB-78", "Pilot bearing, see PB-76", "0.00"))
    sell(shop, "A", "PB-78", "Pilot bearing", "31.00")
    sell(shop, "B", "PB-76", "Pilot bearing", "19.00")
    for given in ({}, {"part_id": "TEST-078"}):
        assert "| 1 | $31.00 | $31.00 |" in quoted(shop, "Pilot bearing PB-78", **given), given


def test_a_row_with_only_a_part_number_may_be_a_set(shop: Garage) -> None:
    """A PDF without a description repeats the item there. One plug, or eight?"""
    sell(shop, "A", "SPX-9", "SPX-9", "48.00")
    assert "| 1 | $48.00 | $48.00 |" in quoted(shop, "SPX-9")
    assert ASKS in quoted(shop, "SPX-9", "8")


@pytest.mark.parametrize("name", ["Pilot bearing PB-77", "Pilot bearing"])
def test_another_name_for_the_same_number_is_asked_about(shop: Garage, name: str) -> None:
    """It may be another part or a new name. The older 23.00 would look right either way."""
    lines = add(new("part", name))
    ours = [job(MUSTANG, "Clutch"), lines]
    assert "| $23.00 | $23.00 |" in row(start(shop, ASK, ours), 1)
    sell(shop, "A", "PB-77", "Input shaft brg", "31.00")
    assert ASKS in row(start(shop, ASK, ours), 1)
    assert "| $31.00 | $31.00 |" in quoted(shop, "PB-77"), "without a name there is no doubt"
    sell(shop, "B", "PB-77", "Bearing, pilot", "27.00")
    assert "| $27.00 | $27.00 |" in row(start(shop, ASK, ours), 1), "the newest is clear again"


def test_a_free_part_with_another_name_is_asked_about_too(shop: Garage) -> None:
    sell(shop, "A", "PB-77", "Input shaft brg", "0.00")
    for name in ("Pilot bearing PB-77", "Pilot bearing"):
        reply = start(shop, ASK, [job(MUSTANG, "Clutch"), add(new("part", name))])
        assert ASKS in row(reply, 1), name
