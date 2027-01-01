"""The list of saved past invoices on the page where the owner loads them (docs/ROADMAP.md, import).

`test_past_invoices.py` tests how they are saved. All names and numbers are invented. For the
builder: `GET /workspace/api/past-invoices`, administrator only, with `page` (from 1) and `show`:
`all`, `off`, `flagged` or `duplicates`. Without them it is the first page of `all`. The answer:

- `count`: how many invoices the filter finds, on all pages.
- `invoices`: at most 25, newest day first, then by number. A page behind the last one is empty.

Each invoice has these fields and no others:

- `ref`, `day` (YYYY-MM-DD), `total` (text with two decimals), `off`.
- `rows`: how many rows with amounts it has. Notes don't count.
- `items`: up to three different texts, from the rows with the highest amounts: the item, or the
  first 160 characters of the description if there is no item.
- `flags`: those of the invoice, and "amount" and "removed" of its rows, each once. "negative" and
  "zero" stay out: a discount or a free part is nothing to look at.
- `duplicates`: the other numbers that may be the same invoice, by the rules of the check, so also
  a pair of PDFs. An invoice that is left out is no duplicate and has none: the owner has decided.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine

from tests.integration import test_past_invoices as loading
from tests.integration import test_quote_chat as chat
from tests.integration.test_past_invoices import PATH, Imports, pair
from tests.integration.test_workspace import API, login
from tests.unit.test_quickbooks import LINES, PHONE, Line, invoice, secrets_in, write

imports = loading.imports
shop = chat.shop

FILTERS = ("all", "off", "flagged", "duplicates")


def listed(imports: Imports, **asked: Any) -> dict[str, Any]:
    response = imports.client.get(PATH, params=asked)
    assert response.status_code == 200, f"{response.status_code} {response.text}"
    answer: dict[str, Any] = response.json()
    assert answer.keys() == {"count", "invoices"}
    return answer


def refs(imports: Imports, **asked: Any) -> list[str]:
    return [found["ref"] for found in listed(imports, **asked)["invoices"]]


def by_ref(imports: Imports, **asked: Any) -> dict[str, dict[str, Any]]:
    return {found["ref"]: found for found in listed(imports, **asked)["invoices"]}


def one_a_day(count: int) -> str:
    start = date(2024, 1, 1)
    days = [(start + timedelta(days=n)).isoformat() for n in range(count)]
    return write(*(invoice(f"T-{n}", LINES[:1], invoice_date=day) for n, day in enumerate(days)))


# 1. Order and pages


def test_nothing_saved_is_an_empty_list(imports: Imports) -> None:
    for show in FILTERS:
        assert listed(imports, show=show) == {"count": 0, "invoices": []}


def test_the_newest_day_comes_first_then_the_number(imports: Imports) -> None:
    days = {
        "1043": "2026-03-04",
        "1040": "2026-11-30",
        "1041": "2026-03-04",
        "1050": "2025-12-31",
        "1042": "2026-03-04",
    }
    imports.load(write(*(invoice(ref, LINES[:1], invoice_date=day) for ref, day in days.items())))
    assert refs(imports) == ["1040", "1041", "1042", "1043", "1050"]


def test_25_at_a_time_and_every_invoice_once(imports: Imports) -> None:
    imports.load(one_a_day(60))
    newest = [f"T-{n}" for n in reversed(range(60))]
    assert listed(imports) == listed(imports, page=1) == listed(imports, page=1, show="all")
    assert refs(imports) == newest[:25]
    assert refs(imports, page=2) == newest[25:50]
    assert refs(imports, page=3) == newest[50:]
    assert [listed(imports, page=page)["count"] for page in (1, 2, 3)] == [60] * 3
    assert listed(imports, page=4) == {"count": 60, "invoices": []}


def test_invoices_of_one_day_are_neither_lost_nor_shown_twice(imports: Imports) -> None:
    """Without a full order the database may answer each page in another one."""
    numbers = [str(1000 + n * 7 % 60) for n in range(60)]
    imports.load(write(*(invoice(ref, LINES[:1]) for ref in numbers)))
    imports.leave_out("1003")  # a changed row moves to another place in the table
    found = [ref for page in (1, 2, 3) for ref in refs(imports, page=page)]
    assert found == sorted(numbers)


# 2. One row


def test_a_row_says_only_what_the_owner_needs_to_recognize_it(imports: Imports) -> None:
    lines: list[Line] = [
        ("Belt", "Drive belt with tensioner", "1", "90.00", "90.00"),
        ("Shop labor", "Fit clutch and road test", "10", "120.00", "1200.00"),
        ("QVX-30110", "Clutch kit", "1", "680.00", "680.00"),
        ("Card fee", "", "1", "44.10", "44.10"),
    ]
    vehicle = {"vehicle_make": "Orion", "vehicle_text": "Orion wagon"}
    written = invoice("INV 1001", lines, invoice_tax="9.00", estimate_number="E-7700", **vehicle)
    note = written[0] | {"description": "Waits in the lobby", "line_number": "9"}
    note |= dict.fromkeys(("product_service", "quantity", "rate", "amount"), "")
    imports.load(write([*written, note]))
    response = imports.client.get(PATH)
    shown = response.json()
    (one,) = shown["invoices"]
    assert one.pop("vehicle") == "Orion"
    assert one.pop("car")["make"] == "Orion"
    assert [line["text"] for line in one.pop("lines")] == [
        "Belt · Drive belt with tensioner",
        "Shop labor · Fit clutch and road test",
        "QVX-30110 · Clutch kit",
        "Card fee",
    ]
    assert shown == {
        "count": 1,
        "invoices": [
            {
                "ref": "INV 1001",
                "day": "2026-03-04",
                "total": "2023.10",
                "rows": 4,
                "items": ["Shop labor", "QVX-30110", "Belt"],
                "off": False,
                "flags": [],
                "duplicates": [],
            }
        ],
    }
    assert secrets_in(response.text) == []


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(LINES[:1], ["QVX-30110"], id="one row"),
        pytest.param(
            [("Parts", "", "1", "5.00", "5.00"), ("Belt", "", "1", "5.00", "5.00")],
            ["Parts", "Belt"],
            id="the same amount, by line",
        ),
        pytest.param(
            [
                ("Shop labor", "Front", "1", "900.00", "900.00"),
                ("Shop labor", "Rear", "1", "800.00", "800.00"),
                ("Belt", "", "1", "70.00", "70.00"),
                ("Hose", "", "1", "60.00", "60.00"),
            ],
            ["Shop labor", "Belt", "Hose"],
            id="each text once",
        ),
        pytest.param(
            [
                ("Belt", "", "1", "70.00", "70.00"),
                ("", "Drive hose " + "x" * 400, "1", "60.00", "60.00"),
                ("", "", "1", "50.00", "50.00"),
                ("Plug", "", "1", "40.00", "40.00"),
            ],
            ["Belt", ("Drive hose " + "x" * 400)[:160], "Plug"],
            id="no item",
        ),
        pytest.param(
            [("Discount", "", "1", "-50.00", "-50.00"), ("Belt", "", "1", "70.00", "70.00")],
            ["Belt", "Discount"],
            id="a discount is the lowest",
        ),
    ],
)
def test_the_items_are_those_with_the_highest_amounts(
    imports: Imports, lines: list[Line], expected: list[str]
) -> None:
    imports.load(write(invoice("T-1", lines)))
    (found,) = listed(imports)["invoices"]
    assert found["items"] == expected
    assert found["rows"] == len(lines)


# 3. The filters


def test_an_invoice_that_is_left_out_can_be_found_and_taken_back(imports: Imports) -> None:
    free: list[Line] = [LINES[0], ("Discount", "", "-1", "680.00", "-680.00")]
    imports.load(write(invoice("T-1"), invoice("T-2", LINES[:1]), invoice("T-3", free)))
    assert refs(imports, show="off") == ["T-3"], "nothing was paid"
    imports.leave_out("T-1")
    assert refs(imports, show="off") == ["T-1", "T-3"]
    assert listed(imports, show="off")["count"] == 2
    everything = {ref: row["off"] for ref, row in by_ref(imports).items()}
    assert everything == {"T-1": True, "T-2": False, "T-3": True}, "all means all"
    imports.leave_out("T-1", off=False)
    assert refs(imports, show="off") == ["T-3"]
    assert by_ref(imports)["T-1"]["off"] is False


def test_what_needs_a_look_is_flagged_and_what_is_ordinary_is_not(imports: Imports) -> None:
    ordinary: list[Line] = [
        LINES[0],
        ("Discount", "", "-1", "50.00", "-50.00"),
        ("Bolts", "", "4", "0.00", "0.00"),
    ]
    wrong: list[Line] = [
        ("Belt", f"Ask {PHONE}", "2", "70.00", "150.00"),
        ("Hose", f"Ask {PHONE}", "2", "60.00", "130.00"),
    ]
    content = write(
        invoice("T-1", ordinary),
        invoice("T-2", wrong),
        invoice("T-3", LINES[:1], vehicle_year="Quillax", vehicle_text=f"Ask {PHONE}"),
        invoice("T-4", LINES[:2], estimate_number="E-7"),
        invoice("T-5", LINES[1:], estimate_number="E-7"),
    )
    assert imports.load(content)["new"] == 5
    flags = {ref: sorted(row["flags"]) for ref, row in by_ref(imports).items()}
    assert flags == {
        "T-1": [],
        "T-2": ["amount", "removed"],
        "T-3": ["removed", "vehicle"],
        "T-4": ["estimate"],
        "T-5": ["estimate"],
    }
    assert refs(imports, show="flagged") == ["T-2", "T-3", "T-4", "T-5"]
    assert listed(imports, show="flagged")["count"] == 4


def test_what_is_left_out_needs_no_look_and_keeps_its_flags(imports: Imports) -> None:
    wrong: list[Line] = [("Belt", "", "2", "70.00", "150.00")]
    imports.load(write(invoice("T-1", wrong), invoice("T-2", LINES[:1], vehicle_year="Quillax")))
    assert refs(imports, show="flagged") == ["T-1", "T-2"]
    imports.leave_out("T-1")
    imports.leave_out("T-2")
    assert listed(imports, show="flagged") == {"count": 0, "invoices": []}
    for show in ("all", "off"):
        flags = {ref: row["flags"] for ref, row in by_ref(imports, show=show).items()}
        assert flags == {"T-1": ["amount"], "T-2": ["vehicle"]}, show
    imports.leave_out("T-1", off=False)
    assert refs(imports, show="flagged") == ["T-1"]


def test_possible_duplicates_name_each_other_until_one_is_left_out(imports: Imports) -> None:
    imports.load(write(invoice("T-1"), invoice("T-2", LINES[:1]), invoice("T-3")))
    content = write(
        invoice("T-4"),
        invoice("T-5", invoice_date="2026-03-05"),
        invoice("T-6", invoice_tax="1.00"),
        # The same day and total, and other rows.
        invoice("T-7", [("Belt", "", "1", "680.00", "680.00")]),
    )
    imports.load(content)
    assert refs(imports, show="duplicates") == ["T-1", "T-3", "T-4"]

    def said() -> dict[str, list[str]]:
        rows = by_ref(imports)
        same = {ref: row["duplicates"] for ref, row in rows.items() if row["duplicates"]}
        assert by_ref(imports, show="duplicates") == {ref: rows[ref] for ref in same}
        assert listed(imports, show="duplicates")["count"] == len(same)
        return {ref: sorted(others) for ref, others in same.items()}

    everyone = {"T-1": ["T-3", "T-4"], "T-3": ["T-1", "T-4"], "T-4": ["T-1", "T-3"]}
    assert said() == everyone
    imports.leave_out("T-1")
    assert said() == {"T-3": ["T-4"], "T-4": ["T-3"]}
    imports.leave_out("T-4")
    assert said() == {}, "the owner has decided"
    imports.leave_out("T-1", off=False)
    imports.leave_out("T-4", off=False)
    assert said() == everyone


def test_a_pair_of_pdfs_that_may_be_the_same_invoice_is_named(shop: chat.Shop) -> None:
    """As in the check. The very same number is no doubt: there the pair counts."""
    imports = Imports(shop.client, shop.database)
    same_total: list[Line] = [("Clutch kit", "", "1", "35.00", "35.00")]
    imports.load(
        write(
            invoice("I-8100", same_total),
            invoice("INV 8100", same_total, invoice_date="2026-03-05"),
            invoice("A-8100", LINES[:1]),
        )
    )
    assert refs(imports, show="duplicates") == []
    pair(shop, "8100")  # its invoice is I-8100, stored as i-8100, and its total is 35.00
    same = {ref: row["duplicates"] for ref, row in by_ref(imports, show="duplicates").items()}
    assert same == {"INV 8100": ["i-8100"]}


def test_a_filter_has_pages_and_a_count_of_its_own(imports: Imports) -> None:
    content = one_a_day(60)
    imports.load(content)
    loading.rows(imports.database, "UPDATE past_invoices SET off = id % 2 = 0")
    left_out = [ref for ref, row in reversed(imports.saved().items()) if row["off"]]
    assert len(left_out) == 30
    assert refs(imports, show="off") == left_out[:25]
    assert refs(imports, show="off", page=2) == left_out[25:]
    assert listed(imports, show="off", page=2)["count"] == 30


# 4. Who may, and what isn't understood


def test_only_an_administrator_sees_the_list(imports: Imports) -> None:
    imports.load(write(invoice("T-1")))
    assert refs(imports) == ["T-1"]
    login(imports.client)
    assert imports.client.get(PATH).status_code == 403
    imports.client.post(API + "/logout")
    refused = imports.client.get(PATH)
    assert refused.status_code == 401
    assert "T-1" not in refused.text


@pytest.mark.parametrize(
    "asked",
    [
        {"page": "0"},
        {"page": "-1"},
        {"page": "Quillax"},
        {"page": "1.5"},
        {"page": ""},
        {"show": "Quillax"},
        {"show": "ALL"},
        {"show": ""},
    ],
    ids=str,
)
def test_what_is_not_understood_is_refused_and_not_repeated(
    imports: Imports, asked: dict[str, str]
) -> None:
    refused = imports.client.get(PATH, params=asked)
    assert refused.status_code == 422
    assert refused.json() == {"detail": f"Check {next(iter(asked))}."}


@pytest.mark.parametrize("page", [10**9, 2**63, 10**30])
def test_a_page_far_behind_the_last_one_is_no_crash(imports: Imports, page: int) -> None:
    imports.load(write(invoice("T-1")))
    response = imports.client.get(PATH, params={"page": page})
    assert response.status_code in (200, 422)
    if response.status_code == 200:
        assert response.json() == {"count": 1, "invoices": []}


# 5. Speed


@contextmanager
def statements() -> Iterator[list[str]]:
    """What the app sends to the database meanwhile."""
    sent: list[str] = []

    def note(_connection: Any, _cursor: Any, statement: str, *_more: Any) -> None:
        sent.append(statement)

    event.listen(Engine, "before_cursor_execute", note)
    try:
        yield sent
    finally:
        event.remove(Engine, "before_cursor_execute", note)


def test_a_full_page_asks_the_database_no_more_often_than_a_short_one(imports: Imports) -> None:
    lines = LINES[:1]
    twins = [
        invoice(f"T-{n}{twin}", lines, invoice_date=f"2026-01-{n + 1:02}", vehicle_year="Quillax")
        for n in range(14)
        for twin in "ab"
    ]
    imports.load(write(*twins))
    for show in ("all", "flagged", "duplicates"):
        sent = []
        for page, expected in ((1, 25), (2, 3)):
            with statements() as found:
                assert len(refs(imports, show=show, page=page)) == expected
            sent.append(len(found))
        assert sent[0] == sent[1] > 0, show


def test_2000_saved_invoices_are_listed_well_under_a_second(imports: Imports) -> None:
    start = date(2020, 1, 1)

    def numbered(ref: str, n: int) -> list[dict[str, str]]:
        price = f"{600 + n}.00"
        lines: list[Line] = [*LINES * 6, LINES[0], (f"QVX-{n}", "Clutch kit", "1", price, price)]
        return invoice(ref, lines, invoice_date=(start + timedelta(days=n // 2)).isoformat())

    many = [numbered(f"T-{n}", n) for n in range(1980)]
    twins = [numbered(f"D-{n}", n * 90) for n in range(20)]
    assert imports.load(write(*many, *twins))["new"] == 2000
    imports.leave_out("T-7")
    counts = {}
    for show in FILTERS:
        took = []
        for page in (1, 2, 80):
            started = time.perf_counter()
            counts[show] = listed(imports, show=show, page=page)["count"]
            took.append(time.perf_counter() - started)
        # The middle one, because another program may hold up a single request.
        assert sorted(took)[1] < 0.6, show
    assert counts == {"all": 2000, "off": 1, "flagged": 0, "duplicates": 40}
