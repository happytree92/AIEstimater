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

from decimal import Decimal
from typing import Any

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_newer_drafts import Quote
from tests.integration.test_past_invoices import Imports, rows
from tests.integration.test_quote_chat import CAR, FIELDS, Call, Shop, add, new, past_clutch_job
from tests.integration.test_retrieval_boundary import decide
from tests.integration.test_suggested_quotes import accept, row
from tests.integration.test_workspace import API, sample_pdf
from tests.unit.test_quickbooks import Cells, Line, invoice, write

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
    """500.00 for this many hours."""
    rate = (500 / Decimal(hours)).quantize(Decimal("1e-10"))
    return "Mechanic rate", text, hours, str(rate), "500.00"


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
    reply = ask(shop, BEARING)
    assert "| 1 | Pilot bearing PB-77 (PB-77) | 1 | $23.00 | $23.00 |" in row(reply, 1)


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
    tell(shop, "looks good", accept("looks good"))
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
        pytest.param(("PB-77", "Pilot bearing", "1", "32.00", "23.00"), id="amount"),
        pytest.param(("PB-77", "Pilot bearing", "-1", "23.00", "-23.00"), id="negative"),
        pytest.param(("PB-77", "Pilot bearing", "-1", "-23.00", "23.00"), id="negative twice"),
        pytest.param(("PB-77", "Pilot bearing", "1", "0", "0"), id="zero"),
        pytest.param(
            ("PB-77", "Pilot bearing, customer supplied", "1", "23.00", "23.00"), id="own"
        ),
        pytest.param(("PB-77", "Core deposit", "1", "23.00", "23.00"), id="unknown"),
        pytest.param(("PB-77", "Freight", "1", "23.00", "23.00"), id="fee"),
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
    deposit = billed("T-2", ("PB-77", "Core deposit", "1", "40.00", "40.00"), day="2026-03-05")
    load(shop, billed("T-1", bearing("23.00"), labor("11"), **MUSTANG), deposit)
    rows(shop.database, KINDS, kind=kind)
    reply = ask(shop, BEARING, CLUTCH)
    assert "| $23.00 | $23.00 |" in row(reply, 1)
    assert "| 11 hr |" in row(reply, 2)
