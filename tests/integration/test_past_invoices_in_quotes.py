"""Imported invoices lend prices and hours to quotes (docs/ROADMAP.md, the import, part 3).

`test_past_invoices.py` tests how a file is loaded, `test_similar_jobs.py` how a past job from two
PDFs is picked. Here the invoices of a file are past jobs too. A scripted model plays the chat, as
in `test_quote_chat.py`, and names no past job. All data is invented. For the builder:

- `history.past_jobs` gives the jobs of both sources. Nothing else learns from the file yet.
- The name of such a job is "Invoice 1042 (QuickBooks)", with the number as the file writes it. The
  name says nothing about the work, the side or the end of the car, whatever the number looks like.
- Order: by day, the newest first. A pair made from a PDF of ours has the day of that PDF. A pair
  of two uploaded PDFs has none, and comes last.
- A number in both sources is one job. An approved or waiting pair wins, a rejected one doesn't.
  The same goes for a possible duplicate of a pair: the same digits and total.
- Of saved invoices with the same day, rows and total only the first counts, unless the owner left
  it out.
- Kinds are guessed again from the item and the description. The stored ones aren't used.
- A row with the flag "amount", "negative" or "zero" lends nothing. It still counts as a labor row,
  because work that was free or typed wrong may be missing in the hours of the other one.
- An invoice with the flag "estimate" lends prices and no hours.
- A part without a description is called by its item, unless that is a part number. Then the line
  keeps the name that it has in the chat.

Tests that hold today already, and must go on doing so, say "Guard" in their first line.
"""

import json
import statistics
import time
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, event

from tests.integration import test_quote_chat as chat
from tests.integration.test_newer_drafts import Quote
from tests.integration.test_past_invoices import Imports, rows
from tests.integration.test_quote_chat import CAR, FIELDS, Call, Shop, add, new, past_clutch_job
from tests.integration.test_retrieval_boundary import JOB, decide
from tests.integration.test_suggested_quotes import accept, export, row, try_export
from tests.integration.test_workspace import API, sample_pdf
from tests.unit.test_quickbooks import PHONE, Cells, Line, invoice, secrets_in, write

shop = chat.shop  # labor is 100.00 an hour, sales tax 10 %

MUSTANG = {"vehicle_year": "2015", "vehicle_make": "Ford", "vehicle_model": "Mustang GT"}
F150 = {"year": "2016", "make": "Ford", "model": "F-150", "engine": ""}
PAIR = f"{CAR} clutch"  # the job of `past_clutch_job`: 11 hours, and a bearing for 10.00
NO_PRICE = "**needs your price**"
NO_HOURS = "**needs the hours**"

KIT = new("part", "Clutch kit", part_id="7001")  # 680.00 in the parts list
BEARING = new("part", "Pilot bearing PB-77")  # by its number, which is not in the parts list
CLUTCH = new("labour", "Replace clutch", "")


def bearing(price: str) -> Line:
    return "PB-77", "Pilot bearing", "1", price, price


def labor(hours: str, text: str = "Replace clutch") -> Line:
    """This many hours at the rate of the shop."""
    return "Mechanic rate", text, hours, "100.00", str(Decimal(hours) * 100)


def billed(ref: str, *lines: Line, day: str = "2026-03-04", **cells: str) -> list[Cells]:
    return invoice(ref, list(lines), invoice_date=day, **cells)


def load(shop: Shop, *invoices: list[Cells]) -> Imports:
    """One file, checked and confirmed."""
    imports = Imports(shop.client, shop.database)
    imports.load(write(*invoices))
    return imports


def job(car: dict[str, str], work: str, *, again: bool = False) -> Call:
    given = {"customer": "Demo Customer", "new_quote": not again, "work": work}
    return "set_job", given | car


def ask(
    shop: Shop, *lines: dict[str, str], car: dict[str, str] = FIELDS, work: str = "Clutch"
) -> str:
    """The first reply about a new quote."""
    shop.history.clear()
    return tell(shop, "A quote, please", job(car, work), add(*lines))


def tell(shop: Shop, words: str, *calls: Call) -> str:
    return shop.say(words, list(calls), "All right.")


def source(reply: str, position: int) -> str:
    """The last cell of a line: where its price or hours come from."""
    return row(reply, position).split(" | ")[-1].removesuffix(" |")


def named(ref: str) -> str:
    return f"Suggested from Invoice {ref} (QuickBooks)"


def newest(shop: Shop) -> Quote:
    return Quote(shop, number=shop.client.get(API + "/estimates").json()[0]["id"])


# 1. A part that was billed before


@pytest.mark.parametrize("cells", [{}, MUSTANG], ids=["no vehicle", "vehicle"])
@pytest.mark.parametrize("name", ["Pilot bearing PB-77", "pb-77"])
def test_a_part_with_a_number_gets_the_price_of_an_imported_invoice(
    shop: Shop, cells: dict[str, str], name: str
) -> None:
    """On another vehicle, because the number is the same part anywhere. So no vehicle shows."""
    load(shop, billed("1042", bearing("23.00"), labor("11"), **cells))
    reply = ask(shop, new("part", name), car=F150)
    assert row(reply, 1) == (
        f"| 1 | Pilot bearing (PB-77) | 1 | $23.00 | $23.00 | {named('1042')} |"
    )
    assert "suggested values" in reply
    assert "different vehicle" not in reply
    (line,) = newest(shop).saved()["document"]["lines"]
    assert line["unit_price"] is None
    likely = line["suggested"]
    assert (likely["unit_price"], likely["jobs"], likely["differs"]) == ("23.00", 1, "")
    assert likely["source"] == "Invoice 1042 (QuickBooks)"


def test_the_parts_list_still_goes_first(shop: Shop) -> None:
    """Guard. The kit was billed at 640.00 and is listed at 680.00 today."""
    load(shop, billed("1042", ("QVX-30110", "Clutch kit", "1", "640.00", "640.00")))
    reply = ask(shop, KIT, new("part", "Clutch kit QVX-30110"))
    for position in (1, 2):
        assert "| $680.00 | $680.00 | Parts list |" in row(reply, position)


def test_a_part_that_is_listed_without_a_price_gets_the_last_charge(shop: Shop) -> None:
    listed = "QuickBooks Item ID,Item Name,Description,Sales Price,Taxable\n"
    listed += "9001,PB-77,Pilot bearing,0.00,Yes\n"
    body = {"content": listed, "confirm": True}
    shop.client.post(API + "/inventory", json=body).raise_for_status()
    load(shop, billed("1042", bearing("23.00")))
    reply = ask(shop, new("part", "Pilot bearing", part_id="9001"), BEARING)
    for position in (1, 2):
        assert "| $23.00 | $23.00 |" in row(reply, position)
        assert source(reply, position) == named("1042")


def test_a_part_without_a_description_keeps_its_name_in_the_chat(shop: Shop) -> None:
    load(shop, billed("1042", ("PB-77", "", "2", "23.00", "46.00")))
    reply = ask(shop, new("part", "PB-77"), BEARING)
    assert "| 1 | PB-77 (PB-77) | 1 | $23.00 | $23.00 |" in row(reply, 1)
    assert "| 2 | Pilot bearing PB-77 | 1 |  | **needs your price** |" in row(reply, 2)


def test_a_long_description_does_not_stop_the_line(shop: Shop) -> None:
    """A file may have 4,000 characters there, and a quote 500."""
    text = "Pilot bearing, " + "sealed " * 500
    load(shop, billed("1042", ("PB-77", text.strip(), "1", "23.00", "23.00")))
    reply = ask(shop, BEARING)
    assert "| 1 | Pilot bearing, sealed" in row(reply, 1)
    assert "| $23.00 | $23.00 |" in row(reply, 1)


# 2. The newest day


@pytest.mark.parametrize("last", ["the older", "the newer"])
def test_the_newest_day_counts_whatever_was_loaded_last(shop: Shop, last: str) -> None:
    files = [
        billed("T-9", bearing("19.00"), day="2026-01-31"),
        billed("T-1", bearing("23.00"), day="2026-02-01"),
    ]
    for found in files if last == "the newer" else reversed(files):
        load(shop, found)
    reply = ask(shop, BEARING)
    assert "| $23.00 | $23.00 |" in row(reply, 1)
    assert source(reply, 1) == named("T-1")


@pytest.mark.parametrize("last", ["the pair", "the file"])
def test_a_pair_without_a_day_comes_after_every_invoice_with_one(shop: Shop, last: str) -> None:
    old = billed("T-1", bearing("23.00"), day="2001-02-03")
    if last == "the pair":
        load(shop, old)
    past_clutch_job(shop)
    if last == "the file":
        load(shop, old)
    assert source(ask(shop, BEARING), 1) == named("T-1")


def bill_our_quote(shop: Shop, ref: str, price: str) -> Quote:
    """A quote of ours that was accepted, exported, billed with a bearing and approved."""
    ask(shop, KIT)
    tell(shop, "parts only, looks good", accept("parts only, looks good"))
    quote = newest(shop)
    quote.send("POST", quote.path + "/export", {"generation": quote.saved()["generation"]})
    paper: dict[str, Any] = {"estimate_id": quote.number, "revision": 1}
    paper["invoice"] = sample_pdf("Invoice", ref, "45.00")
    estimate = quote.send("POST", "/pairs", paper)["estimate"]
    line = {"item": "PB-77", "description": "Pilot bearing", "quantity": "1", "amount": price}
    billed = {"ref": ref, "lines": [line], "subtotal": price, "total": price}
    review = {"verified": True, "label": "Our own quote", "note": "Invented"}
    review |= {"estimate": estimate, "invoice": billed}
    saved = quote.send("POST", "/pairs", paper | {"confirmation": review, "categories": ["part"]})
    decide(shop.client, saved["id"], "approve_pair")
    return quote


@pytest.mark.parametrize(
    ("day", "said"),
    [("2026-03-09", "Suggested from Our own quote"), ("2026-03-11", named("T-1"))],
)
def test_a_pair_from_our_own_pdf_has_the_day_of_that_pdf(shop: Shop, day: str, said: str) -> None:
    """The older day is a guard."""
    bill_our_quote(shop, "I-5", "31.00")
    rows(shop.database, "UPDATE estimate_exports SET created = '2026-03-10 12:00+00'")
    load(shop, billed("T-1", bearing("23.00"), day=day))
    assert source(ask(shop, BEARING), 1) == said


def test_the_day_of_the_invoice_goes_before_the_day_of_our_pdf(shop: Shop) -> None:
    """The quote is from January, and its job was billed in March."""
    ours = billed("I-5", bearing("31.00"), day="2026-03-04")
    load(shop, ours, billed("T-1", bearing("19.00"), day="2026-02-01"))
    bill_our_quote(shop, "I-5", "31.00")
    rows(shop.database, "UPDATE estimate_exports SET created = '2026-01-10 12:00+00'")
    assert source(ask(shop, BEARING), 1) == "Suggested from Our own quote"


@pytest.mark.parametrize(
    ("ref", "off"),
    [("i-7", False), ("i-7", True), ("INV 7", False)],
    ids=["the number", "left out", "a possible duplicate"],
)
def test_a_pair_without_a_day_has_the_day_of_the_same_invoice(
    shop: Shop, ref: str, off: bool
) -> None:
    """The pair holds the price then. As a job without a day it came after the older one."""
    paper: Line = ("Other", "Everything else", "1", "25.00", "25.00")  # 56.00, as in the pair
    imports = load(
        shop,
        billed("T-1", bearing("19.00"), day="2025-03-04"),
        billed(ref, bearing("31.00"), paper, day="2026-03-04"),
    )
    if off:
        imports.leave_out(ref)
    past_clutch_job(shop, "7", bearing="31.00")
    reply = ask(shop, BEARING)
    assert "| $31.00 | $31.00 |" in row(reply, 1)
    assert source(reply, 1) == f"Suggested from {PAIR}"
    load(shop, billed("T-2", bearing("37.00"), day="2026-03-05"))
    assert source(ask(shop, BEARING), 1) == named("T-2"), "a newer one still goes first"


# 3. One job counts once

# What the database holds for a pair that waits for the owner: a new one, and one that was
# rejected and then corrected.
WAITING = "UPDATE reconciliations SET approved_chain = NULL, decision = 0"
CORRECTED = """UPDATE reconciliations SET approved_chain = NULL, decision = 3,
  review = review || '{"edition": 3}'"""


def pair_is(shop: Shop, key: int, status: str) -> None:
    if status == "rejected":
        decide(shop.client, key, "reject")
    elif status != "approved":
        rows(shop.database, WAITING if status == "pending" else CORRECTED)
    (pair,) = shop.client.get(API + "/approvals").json()
    assert pair["status"] == ("pending" if status == "corrected" else status)


@pytest.mark.parametrize(
    ("status", "said"),
    [
        ("approved", f"| $10.00 | $10.00 | Suggested from {PAIR} |"),
        ("pending", NO_PRICE),
        ("corrected", NO_PRICE),
        ("rejected", f"| $23.00 | $23.00 | {named('i-7')} |"),
    ],
)
def test_a_number_in_both_sources_is_one_job(shop: Shop, status: str, said: str) -> None:
    """The owner said something about the pair, or is about to. A rejected one says nothing."""
    load(
        shop,
        billed("i-7", bearing("23.00")),
        billed("T-1", ("QVX-9", "Clutch fork", "1", "5", "5")),
    )
    pair_is(shop, past_clutch_job(shop, "7"), status)
    reply = ask(shop, BEARING, new("part", "Clutch fork QVX-9"))
    assert said in row(reply, 1)
    assert source(reply, 2) == named("T-1"), "another number is another job"


@pytest.mark.parametrize(
    ("ref", "price", "status", "said"),
    [
        ("INV 8100", "35.00", "approved", f"| $10.00 | $10.00 | Suggested from {PAIR} |"),
        ("INV 8100", "35.00", "pending", NO_PRICE),
        ("INV 8100", "35.00", "rejected", f"| $35.00 | $35.00 | {named('INV 8100')} |"),
        ("INV 8100", "36.00", "approved", f"| $36.00 | $36.00 | {named('INV 8100')} |"),
        ("INV 8101", "35.00", "approved", f"| $35.00 | $35.00 | {named('INV 8101')} |"),
    ],
)
def test_a_possible_duplicate_of_a_pair_is_one_job(
    shop: Shop, ref: str, price: str, status: str, said: str
) -> None:
    """The check lists it: the same digits and the same total, which is 35.00."""
    key = past_clutch_job(shop, "8100")
    rows(shop.database, "UPDATE reconciliations SET invoice_ref = '8100'")
    pair_is(shop, key, status)
    load(shop, billed(ref, bearing(price)), billed("T-1", ("QVX-9", "Clutch fork", "1", "5", "5")))
    reply = ask(shop, BEARING, new("part", "Clutch fork QVX-9"))
    assert said in row(reply, 1)
    assert source(reply, 2) == named("T-1")


def clutch(ref: str, day: str = "2026-03-04") -> list[Cells]:
    """Took 11 hours, as the pair did."""
    return billed(ref, labor("11"), day=day, **MUSTANG)


def agreed(shop: Shop) -> tuple[str, int]:
    """The job that the hours of a clutch come from, and how many jobs took as long."""
    reply = ask(shop, CLUTCH)
    assert "| 11 hr | $100.00/hr | $1,100.00 |" in row(reply, 1)
    (line,) = newest(shop).saved()["document"]["lines"]
    count = line["suggested"]["jobs"]
    assert ("jobs agree" in reply) is (count > 1)
    return line["suggested"]["source"], count


def test_only_different_jobs_agree(shop: Shop) -> None:
    first = clutch("T-1")
    for _ in range(2):
        load(shop, first)
        assert agreed(shop) == ("Invoice T-1 (QuickBooks)", 1), "also after the same file again"
    imports = load(shop, clutch("T-2"))
    assert agreed(shop) == ("Invoice T-1 (QuickBooks)", 1), "the same day, rows and total"
    imports.leave_out("T-1")
    assert agreed(shop) == ("Invoice T-2 (QuickBooks)", 1), "the owner said which one is real"
    imports.leave_out("T-1", off=False)
    load(shop, clutch("T-3", day="2026-03-05"))
    assert agreed(shop) == ("Invoice T-3 (QuickBooks)", 2)


def test_a_pair_and_an_invoice_agree_only_if_they_are_two_jobs(shop: Shop) -> None:
    load(shop, clutch("I-7"))
    past_clutch_job(shop, "7")
    assert agreed(shop) == (PAIR, 1)
    load(shop, clutch("T-2"))
    assert agreed(shop) == (PAIR, 1), "it may be the invoice of the pair under another number"
    load(shop, clutch("T-3", day="2026-03-05"))
    assert agreed(shop) == ("Invoice T-3 (QuickBooks)", 2)


def test_a_quote_never_learns_from_its_own_invoice(shop: Shop) -> None:
    """Guard. The file has it too, and the pair says whose invoice it is."""
    load(shop, billed("i-5", bearing("23.00")))
    bill_our_quote(shop, "I-5", "31.00")
    assert NO_PRICE in row(tell(shop, "And a bearing", add(BEARING)), 2)
    assert source(ask(shop, BEARING), 1) == "Suggested from Our own quote"


# 4. What lends nothing

EARLIER = billed("T-1", bearing("19.00"), day="2026-01-02")
OTHER: Line = ("Belt", "", "1", "100.00", "100.00")


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(("PB-77", "Pilot bearing", "-1", "23.00", "-23.00"), id="negative"),
        pytest.param(("PB-77", "Pilot bearing", "-1", "-23.00", "23.00"), id="negative twice"),
        pytest.param(("PB-77", "Pilot bearing", "1", "0", "0"), id="zero"),
        pytest.param(
            ("PB-77", "Pilot bearing, customer supplied", "1", "23.00", "23.00"), id="own"
        ),
        pytest.param(("PB-77", "Pilot bearing deposit", "1", "23.00", "23.00"), id="unknown"),
        pytest.param(("PB-77", "Pilot bearing freight", "1", "23.00", "23.00"), id="fee"),
    ],
)
def test_a_row_that_says_nothing_leaves_the_price_before(shop: Shop, line: Line) -> None:
    load(shop, EARLIER, billed("T-2", line, OTHER))
    reply = ask(shop, BEARING)
    assert "| $19.00 | $19.00 |" in row(reply, 1)
    assert source(reply, 1) == named("T-1")


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param([bearing("23.00"), bearing("29.00")], id="two prices"),
        pytest.param([("PB-77", "Pilot bearing", "3", "23.3333", "70.00")], id="no whole cents"),
        pytest.param([("PB-77", "Pilot bearing", "1", "32.00", "23.00")], id="amount"),
    ],
)
def test_without_one_clear_price_the_owner_is_asked(shop: Shop, lines: list[Line]) -> None:
    """The records know the part, and an older price would look right and be out of date."""
    load(shop, EARLIER, billed("T-2", *lines))
    assert f"| 1 | Pilot bearing (PB-77) | 1 |  | {NO_PRICE} |" in row(ask(shop, BEARING), 1)


def test_the_price_of_a_set_is_not_the_price_of_each(shop: Shop) -> None:
    load(shop, billed("T-1", ("SPX-9", "Spark plugs", "1", "48.00", "48.00")))
    one, eight = (new("part", "Spark plugs SPX-9", count) for count in ("1", "8"))
    reply = ask(shop, one, eight)
    assert "| 1 | $48.00 | $48.00 |" in row(reply, 1)
    assert "| 2 | Spark plugs (SPX-9) | 8 |" in row(reply, 2)
    assert NO_PRICE in row(reply, 2)


def test_leaving_an_invoice_out_counts_from_the_next_message(shop: Shop) -> None:
    """The second one has nothing to pay, so it starts out left out."""
    back: Line = ("Discount", "", "1", "-29.00", "-29.00")
    imports = load(
        shop,
        billed("T-1", bearing("23.00")),
        billed("T-2", bearing("29.00"), back, day="2026-03-05"),
    )
    assert "| $23.00 | $23.00 |" in row(ask(shop, BEARING), 1)
    imports.leave_out("T-1")
    assert NO_PRICE in row(tell(shop, "Another one", add(BEARING)), 2)
    imports.leave_out("T-2", off=False)
    assert "| $29.00 | $29.00 |" in row(tell(shop, "Another one", add(BEARING)), 3)
    imports.leave_out("T-2")
    imports.leave_out("T-1", off=False)
    assert "| $23.00 | $23.00 |" in row(tell(shop, "Another one", add(BEARING)), 4)


# 5. Kinds

KINDS = """UPDATE past_invoices SET lines = (SELECT jsonb_agg(line || jsonb_build_object(
  'kind', CAST(:kind AS text)) ORDER BY place)
  FROM jsonb_array_elements(lines) WITH ORDINALITY AS every(line, place))"""


@pytest.mark.parametrize("kind", ["unknown", "part"])
def test_the_kinds_are_guessed_now_and_not_read_from_the_table(shop: Shop, kind: str) -> None:
    """An older version may have known less, or guessed wrong."""
    deposit = billed(
        "T-2", ("PB-77", "Pilot bearing deposit", "1", "40.00", "40.00"), day="2026-03-05"
    )
    load(shop, billed("T-1", bearing("23.00"), labor("11"), **MUSTANG), deposit)
    rows(shop.database, KINDS, kind=kind)
    reply = ask(shop, BEARING, CLUTCH)
    assert "| $23.00 | $23.00 |" in row(reply, 1)
    assert "| 11 hr |" in row(reply, 2)


# 6. The vehicle and the work

PIN = new("part", "Pilot bearing")  # by its name


@pytest.mark.parametrize(
    "cells",
    [
        {},
        {"vehicle_text": "Ford Mustang GT 2011-2017"},
        MUSTANG | {"vehicle_model": ""},
        MUSTANG | {"vehicle_make": ""},
        MUSTANG | {"vehicle_model": "F-150"},
    ],
    ids=["none", "years in a text", "no model", "no make", "another model"],
)
def test_without_the_same_model_only_a_part_number_counts(
    shop: Shop, cells: dict[str, str]
) -> None:
    load(shop, billed("T-1", bearing("23.00"), labor("11"), **cells))
    reply = ask(shop, BEARING, PIN, CLUTCH)
    assert "| $23.00 | $23.00 |" in row(reply, 1)
    assert NO_PRICE in row(reply, 2)
    assert NO_HOURS in row(reply, 3)


def test_a_text_that_names_one_vehicle_counts_as_the_vehicle(shop: Shop) -> None:
    load(shop, billed("T-1", bearing("23.00"), labor("11"), vehicle_text=CAR))
    reply = ask(shop, PIN, CLUTCH)
    assert "| $23.00 | $23.00 | Suggested from " in row(reply, 1)
    assert "| 11 hr |" in row(reply, 2)


def test_a_job_on_the_same_model_lends_its_hours_and_names(shop: Shop) -> None:
    """2 x 23.00 + 1100.00 = 1146.00. Sales tax is 114.60."""
    load(shop, billed("1042", bearing("23.00"), labor("11"), **MUSTANG | {"vehicle_year": "2014"}))
    reply = ask(shop, BEARING, PIN, CLUTCH)
    older = f"{named('1042')} (2014 Ford Mustang GT) |"
    assert source(reply, 1) == named("1042")
    assert f"| 2 | Pilot bearing (PB-77) | 1 | $23.00 | $23.00 | {older}" in row(reply, 2)
    assert f"| 3 | Replace clutch | 11 hr | $100.00/hr | $1,100.00 | {older}" in row(reply, 3)
    # For the parts, the doubt about the fit names that vehicle.
    assert "**Check the fit** of Pilot bearing (line 1), Pilot bearing (line 2). It comes" in reply
    assert "job on another vehicle: 2014 Ford Mustang GT." in reply
    assert "**Line 3 is suggested from a different vehicle:** 2014, not 2015." in reply
    assert "**Total $1,260.60**" in reply


@pytest.mark.parametrize("ref", ["1042", "INV 1042", "LF-1042", "RR 7", "Clutch-7", "2-FRONT"])
def test_an_invoice_number_says_nothing_about_the_work(shop: Shop, ref: str) -> None:
    """A title such as "Invoice LF-7" would name the left front."""
    wheel = "Replace wheel bearing"
    hub: Line = ("HUB-205", "Wheel bearing", "1", "189.00", "189.00")
    load(shop, billed(ref, hub, labor("2", wheel), **MUSTANG))
    lines = (new("part", "Wheel bearing"), new("labour", wheel, ""), CLUTCH)
    reply = ask(shop, *lines, work="Wheel bearing")
    assert "| $189.00 | $189.00 |" in row(reply, 1)
    assert "| 2 hr |" in row(reply, 2)
    assert source(reply, 2) == f"{named(ref)} ({CAR})"
    assert NO_HOURS in row(reply, 3)


FREE: Line = ("Mechanic rate", "Fit flywheel", "2", "0", "0")
MISTYPED: Line = ("Mechanic rate", "Fit flywheel", "2", "100.00", "20.00")


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param([labor("11", "")], id="no text"),
        pytest.param([labor("7"), labor("4")], id="two rows"),
        pytest.param([labor("11"), labor("2", "")], id="a second row without a text"),
        pytest.param([labor("11"), FREE], id="a second row for free"),
        pytest.param([labor("11"), MISTYPED], id="a second row with another amount"),
        pytest.param([("Mechanic rate", "Replace clutch", "11", "100", "110")], id="amount"),
        pytest.param([labor("5"), ("R&R transmission", "", "6", "100", "600")], id="maybe labor"),
        pytest.param(
            [labor("5"), ("TR-600", "R&R transmission", "6", "100", "600")], id="maybe, with a code"
        ),
    ],
)
def test_unclear_labor_lends_no_hours(shop: Shop, lines: list[Line]) -> None:
    load(shop, billed("T-1", bearing("23.00"), *lines, **MUSTANG))
    reply = ask(shop, BEARING, CLUTCH, new("labour", "Labor", ""))
    assert "| $23.00 | $23.00 |" in row(reply, 1)
    for position in (2, 3):
        assert NO_HOURS in row(reply, position)


def test_invoices_that_share_an_estimate_lend_prices_and_no_hours(shop: Shop) -> None:
    """Each may hold only some of the hours. The first came before the second was known."""
    first = billed("T-1", bearing("23.00"), labor("11"), estimate_number="E-7", **MUSTANG)
    load(shop, first)
    assert "| 11 hr |" in row(ask(shop, BEARING, CLUTCH), 2)
    load(shop, billed("T-2", OTHER, estimate_number="E-7"))
    reply = ask(shop, PIN, CLUTCH)
    assert "| $23.00 | $23.00 |" in row(reply, 1)
    assert NO_HOURS in row(reply, 2)


def test_the_name_finds_the_number_and_the_number_the_newest_price(shop: Shop) -> None:
    """The newer invoice names no vehicle, and writes the number in small letters."""
    newer: Line = ("pb-77", "Bearing", "1", "31.00", "31.00")
    load(
        shop,
        billed("T-1", bearing("23.00"), **MUSTANG),
        billed("T-2", newer, day="2026-03-05"),
    )
    reply = ask(shop, PIN)
    assert "| 1 | Pilot bearing (PB-77) | 1 | $31.00 | $31.00 |" in row(reply, 1)
    assert source(reply, 1).startswith(named("T-2"))


def test_the_name_finds_the_number_on_a_pair_and_a_newer_price_in_the_file(shop: Shop) -> None:
    """The pair of PDFs is for this Mustang and has the bearing for 10.00. The file names no car."""
    past_clutch_job(shop)
    load(shop, billed("T-1", bearing("31.00")))
    assert "| $31.00 | $31.00 |" in row(ask(shop, new("part", "Pilot bearing")), 1)


def test_the_name_of_a_part_may_be_in_the_item(shop: Shop) -> None:
    """As in a pair of PDFs, where the item stands for a missing description."""
    load(shop, billed("T-1", ("Pilot bearing", "", "1", "23.00", "23.00"), **MUSTANG))
    assert "| 1 | Pilot bearing | 1 | $23.00 | $23.00 |" in row(ask(shop, PIN), 1)


def test_another_vehicle_takes_away_what_only_the_name_gave(shop: Shop) -> None:
    fork: Line = ("QVX-9", "Clutch fork", "1", "57.00", "57.00")
    load(shop, billed("T-1", bearing("23.00"), labor("11"), **MUSTANG), billed("T-2", fork))
    ask(shop, new("part", "Clutch fork QVX-9"), PIN, CLUTCH)
    for car, same in ((F150, False), (FIELDS, True)):
        reply = tell(shop, "I had the wrong car", job(car, "Clutch", again=True))
        assert "| $57.00 | $57.00 |" in row(reply, 1)
        assert ("| $23.00 | $23.00 |" in row(reply, 2)) is same
        assert ("| 11 hr |" in row(reply, 3)) is same


# 7. What must not show, and what stays as it is


def test_nothing_about_the_customer_reaches_the_ai_or_the_quote(shop: Shop) -> None:
    """The file has the customer in its columns, a note and the text about the vehicle."""
    noted = f"Pilot bearing, call {PHONE}"
    cells = MUSTANG | {"vehicle_text": "Zephyrine's red one"}
    found = billed("T-1", ("PB-77", noted, "1", "23.00", "23.00"), **cells)
    empty = dict.fromkeys(("product_service", "quantity", "rate", "amount"), "")
    note = found[0] | empty | {"description": "Zephyrine waits", "line_number": "9"}
    hours = billed("T-2", labor("11"), **cells)  # with such a note there are none
    load(shop, [*found, note], hours)
    look: Call = ("find_past_jobs", FIELDS | {"work": "Replace clutch"})
    reply = ask(shop, BEARING, CLUTCH)
    assert r"| 1 | Pilot bearing, call \[removed\] (PB-77) | 1 | $23.00 |" in row(reply, 1)
    assert "| 11 hr |" in row(reply, 2)
    reply += tell(shop, "Anything like it before?", look, ("show_quote", {}))
    quote = newest(shop)
    sent = json.dumps([request.messages for request in shop.script.requests])
    assert "call [removed]" in sent
    assert "23.00" not in sent, "and it sees no price"
    everything = [reply, sent, json.dumps(quote.saved()), json.dumps(quote.send("GET", quote.path))]
    for text in everything:
        assert secrets_in(text) == []
        assert PHONE not in text
        assert "zephyrine" not in text.casefold()


def test_nothing_else_learns_from_the_file_yet(shop: Shop) -> None:
    """Guard. The search, Job history, templates and the check of the history know only pairs."""
    past_clutch_job(shop)
    draft = shop.client.post(API + "/estimates", json=JOB).json()["id"]
    look: Call = ("find_past_jobs", FIELDS | {"work": "Replace clutch"})

    def known() -> list[Any]:
        shop.script.steps = ['{"answer":"Check the clutch.","items":[]}'] * 2
        query = {"query": "Replace clutch"}
        cars = query | {"scope": "Replace clutch", "car": FIELDS}
        asked = [
            ("/comparisons", query),
            ("/checks", cars),
            ("/suggest", {"vehicle": CAR, "brief": "Replace clutch", "car": FIELDS}),
            ("/history-check", {}),
            ("/templates", {}),
        ]
        answers = [shop.client.post(API + path, json=body) for path, body in asked]
        message = {"generation": 1, "message": "Replace clutch"}
        said = shop.client.post(f"{API}/estimates/{draft}/conversation", json=message)
        listed = shop.client.get(API + "/approvals")
        assert [answer.text for answer in (*answers, said, listed) if answer.is_error] == []
        shop.history.clear()
        shop.say("Any jobs like it?", [look], "One.")
        found = [answer.json() for answer in (*answers, listed)]
        return [*found, said.json()["comparisons"], said.json()["labour"], shop.script.last()]

    before = known()
    assert before[-1]["jobs"]
    load(shop, billed("T-1", bearing("23.00"), labor("9"), **MUSTANG))
    assert known() == before


def test_invoices_saved_by_a_newer_version_still_count(shop: Shop) -> None:
    load(shop, billed("T-1", bearing("23.00"), labor("11"), **MUSTANG))
    ask(shop, KIT)
    newest(shop).use_a_newer_version()
    reply = ask(shop, BEARING, PIN, CLUTCH)
    assert "| $23.00 | $23.00 |" in row(reply, 1)
    assert "| $23.00 | $23.00 |" in row(reply, 2)
    assert "| 11 hr |" in row(reply, 3)


# 8. Accepted like any other suggestion


def test_a_price_and_hours_from_the_file_need_a_yes_before_the_pdf(shop: Shop) -> None:
    """23.00 + 1100.00 = 1123.00. Sales tax is 112.30."""
    load(shop, billed("1042", bearing("23.00"), labor("11"), **MUSTANG))
    assert "**Total $1,235.30**" in ask(shop, BEARING, CLUTCH)
    quote = newest(shop)
    refused = try_export(quote)
    assert refused.status_code == 409
    assert "accept" in refused.json()["detail"].casefold()
    reply = tell(shop, "looks good", accept("looks good"))
    assert "**Total $1,235.30**" in reply
    assert "uggest" not in reply
    part, hours = quote.saved()["document"]["lines"]
    assert (part["unit_price"], hours["quantity"]) == ("23.00", "11")
    for line in (part, hours):
        assert "suggested" not in line
        assert "Invoice 1042 (QuickBooks)" in line["source"], "the shop can still see it"
    pdf = export(quote)
    assert "$1,235.30" in pdf
    for private in ("QuickBooks", "1042", "uggest"):
        assert private not in pdf


# 9. Speed


@pytest.mark.parametrize("near", [50, 2000], ids=["many models", "one model"])
def test_a_message_does_not_read_every_invoice_again(shop: Shop, near: int) -> None:
    """2,000 invoices with 40,000 rows, and a quote with 15 lines.

    An answer may read the small columns of all of them, or their lines once. Reading 40,000 lines
    for each message takes longer than the owner should wait. If they are all for the model of the
    quote, there is no way around it, and it still has to be fast.
    """
    asked = [f"ASK-{n}" for n in range(14)]
    start = date(2020, 1, 1)
    invoices = []
    for n in range(2000):
        filler = [(f"QVX-{n}-{k}", "Clutch kit", "1", "680.00", "680.00") for k in range(18)]
        # Each part is on five invoices.
        part = (
            asked[n // 5] if n < 70 else f"QVX-{n}",
            "Gasket",
            "1",
            f"{n + 1}.00",
            f"{n + 1}.00",
        )
        car = MUSTANG if n % (2000 // near) == 0 else {}
        day = (start + timedelta(days=n)).isoformat()
        invoices.append(billed(f"T-{n}", *filler, part, labor("11"), day=day, **car))
    load(shop, *invoices)
    del invoices  # so that the garbage collector has only the memory of the app to go through
    lines = [*(new("part", f"Gasket {number}") for number in asked), CLUTCH]

    read: list[int] = []

    def count(_db: Any, cursor: Any, statement: str, *_: Any) -> None:
        if "past_invoices" in statement and "lines" in statement:
            read.append(max(cursor.rowcount, 0))

    took = []
    event.listen(Engine, "after_cursor_execute", count)
    try:
        for message in range(4):
            read.clear()
            started = time.perf_counter()
            reply = ask(shop, *lines)
            took.append(time.perf_counter() - started)
            for position in range(1, 15):
                assert f"| ${5 * position}.00 | ${5 * position}.00 |" in row(reply, position)
            assert "| 11 hr |" in row(reply, 15)
            assert f"{near} jobs agree" in row(reply, 15)
            assert message == 0 or near == 2000 or sum(read) < 500, "a quarter of the invoices"
    finally:
        event.remove(Engine, "after_cursor_execute", count)
    first, *others = took
    assert first < 2
    assert statistics.median(others) < 1
