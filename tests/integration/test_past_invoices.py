"""Keep past invoices from a QuickBooks file, and load the file again (docs/ROADMAP.md, the import).

`tests/unit/test_quickbooks.py` tests what is read from a file. This is about what happens then:
the table, the check, the confirmation and the next file. All names and numbers are invented. For
the builder:

`POST /workspace/api/past-invoices`, administrator only, takes `content` (the text of the file) and
`checked`. Without `checked` nothing is saved, and the answer says what would happen. Its `checked`
stands for exactly this file. Sent back with the same `content`, it saves. The answers of both:

- `checked`
- `new`, `unchanged`: how many. The new ones are those that this confirmation saved.
- `changed`: the numbers of invoices that say something else now. The saved ones stay as they are.
- `paired`: the numbers of invoices that a pair of PDFs already holds. They are skipped.
- `refused`: `ref` and `reason`, from the reader, or because the date is in the future.
- `duplicates`: groups of numbers with the same day, rows and total, at least one of them in the
  file, the others in the file or the table. They are saved like all others. So is an invoice whose
  number has the same digits as that of a pair of PDFs with the same total: INV 8100 may be 8100.

400 is a file that can't be used, with the reader's sentence. 409 is another file than the checked
one. `PUT /workspace/api/past-invoices` with `ref` and `off` leaves one invoice out, or takes it
back, and answers with both.

The table `past_invoices` (migration 0013) has `ref` as the file writes it, `day` (a date),
`subtotal`, `tax`, `total` (numeric), `lines`, `notes`, `estimates`, `flags`, `car` (JSON),
`vehicle_text`, `digest`, `reader_version` and `off`. A line is an `InvoiceRow`, with its numbers
as text. `off` starts as the reader's, and is the owner's from then on.
"""

import asyncio
import json
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import create_engine, make_url, text

from estimator.api.app import create_app
from estimator.db import migrate
from estimator.workspace import past_invoices, quickbooks
from estimator.workspace.quickbooks import READER_VERSION
from tests.conftest import make_settings
from tests.integration import test_newer_drafts as drafts
from tests.integration import test_quote_chat as chat
from tests.integration import test_runtime_role as roles
from tests.integration.test_workspace import ADMIN, API, OWNER, login
from tests.unit.test_quickbooks import LINES, PHONE, Line, invoice, secrets_in, write

shop = chat.shop
quote = drafts.quote
runtime_role = roles.runtime_role

PATH = API + "/past-invoices"
NOTHING: dict[str, Any] = {
    "new": 0,
    "unchanged": 0,
    "changed": [],
    "paired": [],
    "refused": [],
    "duplicates": [],
}


def rows(database: str, statement: str, **values: Any) -> list[dict[str, Any]]:
    """Run SQL behind the app's back."""
    engine = create_engine(database)
    try:
        with engine.begin() as db:
            found = db.execute(text(statement), values)
            return [dict(row) for row in found.mappings()] if found.returns_rows else []
    finally:
        engine.dispose()


@dataclass
class Imports:
    client: TestClient
    database: str

    def post(self, content: str, **more: Any) -> Response:
        return self.client.post(PATH, json={"content": content} | more)

    def check(self, content: str) -> dict[str, Any]:
        return told(self.post(content))

    def mark(self, content: str) -> str:
        """Check the file, for what a confirmation needs."""
        response = self.post(content)
        told(response)
        return str(response.json()["checked"])

    def load(self, content: str) -> dict[str, Any]:
        """Check the file, then confirm it. Both have to say the same."""
        answer = self.check(content)
        assert told(self.post(content, checked=self.mark(content))) == answer
        return answer

    def leave_out(self, ref: str, off: bool = True) -> Response:
        return self.client.put(PATH, json={"ref": ref, "off": off})

    def saved(self) -> dict[str, dict[str, Any]]:
        """The table, by the number of the invoice."""
        found = rows(self.database, "SELECT * FROM past_invoices ORDER BY id")
        assert len({row["ref"] for row in found}) == len(found)
        return {row["ref"]: row for row in found}


def told(response: Response) -> dict[str, Any]:
    """What a check or a confirmation says, without the mark of the file."""
    assert response.status_code == 200, f"{response.status_code} {response.text}"
    answer: dict[str, Any] = response.json()
    assert answer.pop("checked")
    # In no order that matters, but no number twice.
    assert all(len(set(group)) == len(group) for group in answer["duplicates"])
    return answer | {"duplicates": sorted(sorted(group) for group in answer["duplicates"])}


@pytest.fixture
def imports(fresh_db: str) -> Iterator[Imports]:
    with running(fresh_db) as client:
        login(client, ADMIN)
        yield Imports(client, fresh_db)


def running(database: str) -> TestClient:
    settings = make_settings(database_url=database, workspace_password=OWNER, admin_password=ADMIN)
    return TestClient(create_app(settings))


def pair(shop: chat.Shop, ref: str) -> None:
    """A pair of PDFs whose invoice is called I- and this."""
    chat.past_clutch_job(shop, ref)


# 1. The table


def schema(database: str) -> set[tuple[str, ...]]:
    """Every column, index, constraint and trigger, each behind the name of its table."""
    found = rows(
        database,
        """
        SELECT table_name AS "table", concat_ws(' ', column_name, data_type, is_nullable,
          column_default, is_identity) AS "is"
          FROM information_schema.columns WHERE table_schema = 'public'
        UNION ALL SELECT tablename, indexdef FROM pg_indexes WHERE schemaname = 'public'
        UNION ALL SELECT conrelid::regclass::text, pg_get_constraintdef(oid) FROM pg_constraint
          WHERE connamespace = 'public'::regnamespace
        UNION ALL SELECT tgrelid::regclass::text, pg_get_triggerdef(oid) FROM pg_trigger
          WHERE NOT tgisinternal
        """,
    )
    return {(row["table"], row["is"]) for row in found}


def records(database: str) -> dict[str, list[str]]:
    """All rows of all tables but those that going back takes away."""
    names = rows(database, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    others = {row["tablename"] for row in names} - {"past_invoices", "job_lists", "alembic_version"}
    return {
        name: [row["row"] for row in rows(database, f'SELECT t::text AS row FROM "{name}" t')]  # noqa: S608 - names of our own tables
        for name in sorted(others)
    }


def test_the_migration_adds_one_table_and_changes_no_other(fresh_db: str) -> None:
    """So the version before, which doesn't know the table, runs as it did."""
    migrate.downgrade(fresh_db, "0012")
    before = schema(fresh_db)
    migrate.upgrade(fresh_db, "0013")
    after = schema(fresh_db)
    assert before <= after
    added = after - before
    assert {table for table, _ in added} == {"past_invoices"}
    # One to another table could stop the version before from deleting something there.
    assert not [what for _, what in added if "FOREIGN KEY" in what]
    migrate.downgrade(fresh_db, "0012")
    assert schema(fresh_db) == before
    migrate.upgrade(fresh_db, "0013")
    assert schema(fresh_db) == after


def test_going_back_deletes_the_imported_jobs_and_nothing_else(quote: drafts.Quote) -> None:
    imports = Imports(quote.shop.client, quote.shop.database)
    content = write(invoice("T-1"), invoice("T-2", LINES[:1]))
    imports.load(content)
    before = records(imports.database)
    filled = {"estimates", "estimate_exports", "reconciliations", "shop_settings", "catalogue"}
    assert filled <= {name for name, found in before.items() if found}
    migrate.downgrade(imports.database, "0012")
    assert records(imports.database) == before
    migrate.upgrade(imports.database)
    assert records(imports.database) == before
    assert imports.saved() == {}
    assert imports.load(content) == NOTHING | {"new": 2}, "the file brings them back"


def test_the_app_can_load_with_the_rights_it_has_on_a_server(
    fresh_db: str, runtime_role: str
) -> None:
    migrate.grant_runtime_privileges(fresh_db, runtime_role)
    limited = make_url(fresh_db).update_query_dict({"options": f"-c role={runtime_role}"})
    with running(limited.render_as_string(hide_password=False)) as client:
        login(client, ADMIN)
        imports = Imports(client, fresh_db)
        assert imports.load(write(invoice("T-1"))) == NOTHING | {"new": 1}
        assert imports.leave_out("T-1").status_code == 200


# 2. A check, then a confirmation


def test_a_check_says_what_would_happen_and_saves_nothing(shop: chat.Shop) -> None:
    pair(shop, "7")
    imports = Imports(shop.client, shop.database)
    imports.load(write(invoice("T-1"), invoice("T-2", LINES[:2])))
    before = imports.saved()
    content = write(
        invoice("T-1"),
        invoice("T-2", LINES[1:]),
        invoice("T-3", LINES[:1]),
        invoice("T-4", invoice_total="1.00"),
        invoice("T-5"),
        invoice("I-7", LINES[2:]),
    )
    says = {
        "new": 2,
        "unchanged": 1,
        "changed": ["T-2"],
        "paired": ["I-7"],
        "refused": [
            {
                "ref": "T-4",
                "reason": "The invoice_subtotal and invoice_tax don't add up to invoice_total.",
            }
        ],
        "duplicates": [["T-1", "T-5"]],
    }
    assert imports.check(content) == says
    assert imports.check(content) == says
    assert imports.saved() == before
    assert imports.load(content) == says
    assert imports.saved().keys() == {"T-1", "T-2", "T-3", "T-5"}


def test_what_is_saved_equals_the_file(imports: Imports) -> None:
    lines: list[Line] = [
        ("QVX-30110", "Clutch kit", "1.2500", "123456.7890123456", "154320.99"),
        ("Shop labor", f"Fit clutch, call {PHONE}", "6.5", "120.00", "780.00"),
        ("Discount", "", "-1", "50.00", "-50.00"),
    ]
    vehicle = {"vehicle_year": "2015", "vehicle_make": "Orion", "vehicle_text": "Orion wagon"}
    written = invoice("INV 1001", lines, invoice_tax="9.03", estimate_number="E-7", **vehicle)
    note = written[0] | {"description": "Customer waits", "line_number": "9"}
    note |= dict.fromkeys(("product_service", "quantity", "rate", "amount"), "")
    plain = invoice("T-2", LINES[:1])
    huge = invoice("T-3", [("Engine", "", "1", "9999999999.99", "9999999999.99")])
    assert imports.load(write([*written, note], plain, huge)) == NOTHING | {"new": 3}
    saved = imports.saved()
    found = saved["INV 1001"]
    assert found["day"] == date(2026, 3, 4)
    money = [found[name] for name in ("subtotal", "tax", "total")]
    assert money == [Decimal("155050.99"), Decimal("9.03"), Decimal("155060.02")]
    assert all(isinstance(value, Decimal) for value in money)
    numbers = ("quantity", "rate", "amount")
    assert all(isinstance(line[name], str) for line in found["lines"] for name in numbers)
    assert [[Decimal(line[name]) for name in numbers] for line in found["lines"]] == [
        [Decimal(value) for value in line[2:]] for line in lines
    ]
    words = [(line["line"], line["item"], line["description"]) for line in found["lines"]]
    assert words == [
        (1, "QVX-30110", "Clutch kit"),
        (2, "Shop labor", "Fit clutch, call [removed]"),
        (3, "Discount", ""),
    ]
    assert [line["kind"] for line in found["lines"]][1] == "hours"
    assert [line["flags"] for line in found["lines"]] == [[], ["removed"], ["negative"]]
    assert found["notes"] == ["Customer waits"]
    assert found["estimates"] == ["E-7"]
    assert found["car"] == {"year": 2015, "make": "Orion", "model": "", "engine": ""}
    assert found["vehicle_text"] == "Orion wagon"
    assert (found["off"], found["flags"], found["reader_version"]) == (False, [], READER_VERSION)
    assert saved["T-3"]["total"] == Decimal("9999999999.99")
    without = rows(imports.database, "SELECT ref FROM past_invoices WHERE car IS NULL ORDER BY ref")
    assert [row["ref"] for row in without] == ["T-2", "T-3"], "none, and not a JSON null"


def test_only_the_file_that_was_checked_can_be_confirmed(imports: Imports) -> None:
    checked = imports.mark(write(invoice("T-1")))
    other = write(invoice("T-1", LINES[:1]))
    for mark in (checked, "yes", "\u00e9", imports.mark(write(invoice("T-2")))):
        refused = imports.post(other, checked=mark)
        assert refused.status_code == 409
        assert "check" in refused.json()["detail"].lower()
    assert imports.saved() == {}


# 3. The same file again


def test_loading_the_same_file_again_changes_nothing(imports: Imports) -> None:
    content = write(
        invoice("T-1", estimate_number="E-7"),
        invoice("T-2", LINES[:1], vehicle_make="Orion"),
        invoice("T-3", LINES[:2], estimate_number="E-7"),
    )
    assert imports.load(content) == NOTHING | {"new": 3}
    before = imports.saved()
    for _ in range(2):
        assert imports.load(content) == NOTHING | {"unchanged": 3}
        assert imports.saved() == before


def test_an_invoice_that_changed_is_listed_and_not_overwritten(imports: Imports) -> None:
    imports.load(write(invoice("T-1"), invoice("T-2", LINES[:1])))
    before = imports.saved()
    corrected = invoice("T-1")
    corrected[1]["description"] = "Fit clutch and flywheel"
    content = write(corrected, invoice("T-2", LINES[:1]), invoice("T-3", LINES[1:]))
    expected = NOTHING | {"new": 1, "unchanged": 1, "changed": ["T-1"]}
    assert imports.load(content) == expected
    after = imports.saved()
    assert after.pop("T-3")
    assert after == before
    # It is still said next time.
    assert imports.load(content) == expected | {"new": 0, "unchanged": 2}


def test_a_new_reader_does_not_make_every_invoice_look_changed(imports: Imports) -> None:
    """Digests of two versions can't be compared. What was paid, and when, still can."""
    content = write(invoice("T-1"), invoice("T-2", LINES[:1]), invoice("T-3", LINES[1:]))
    imports.load(content)
    older = "UPDATE past_invoices SET digest = 'older', reader_version = :version"
    rows(imports.database, older, version=READER_VERSION - 1)
    before = imports.saved()
    assert imports.load(content) == NOTHING | {"unchanged": 3}
    kept = {"digest", "reader_version"}  # these two may be brought up to date
    for ref, row in imports.saved().items():
        assert {**row, **{name: before[ref][name] for name in kept}} == before[ref]
    rows(imports.database, older, version=READER_VERSION - 1)
    other_total = write(invoice("T-1", invoice_tax="5.00"), invoice("T-2", LINES[:1]))
    assert imports.load(other_total) == NOTHING | {"unchanged": 1, "changed": ["T-1"]}
    assert imports.saved()["T-1"]["total"] == before["T-1"]["total"]


# 4. One invoice, one number


def test_a_number_in_capitals_or_not_is_the_same_invoice(imports: Imports) -> None:
    imports.load(write(invoice("T-1a")))
    before = imports.saved()
    assert imports.load(write(invoice("t-1A"))) == NOTHING | {"unchanged": 1}
    assert imports.load(write(invoice("t-1A", LINES[:1]))) == NOTHING | {"changed": ["t-1A"]}
    assert imports.saved() == before


def test_an_invoice_that_a_pair_of_pdfs_holds_is_skipped(shop: chat.Shop) -> None:
    pair(shop, "Seven7")
    imports = Imports(shop.client, shop.database)
    before = records(shop.database)
    content = write(invoice("i-SEVEN7"), invoice("T-2", LINES[:1]))
    assert imports.load(content) == NOTHING | {"new": 1, "paired": ["i-SEVEN7"]}
    assert imports.saved().keys() == {"T-2"}
    assert records(shop.database) == before, "the pair stays as it is"


def test_a_pair_of_pdfs_can_follow_an_imported_invoice(shop: chat.Shop) -> None:
    """Which of the two counts is decided when they are read. Neither is lost here."""
    imports = Imports(shop.client, shop.database)
    content = write(invoice("I-7"))
    imports.load(content)
    before = imports.saved()
    pair(shop, "7")
    assert imports.load(content) == NOTHING | {"paired": ["I-7"]}
    assert imports.saved() == before


@pytest.mark.parametrize("ref", ["INV 8100", "#8100", "INV-8100"])
def test_an_invoice_that_may_be_a_pair_of_pdfs_is_listed_and_saved(
    shop: chat.Shop, ref: str
) -> None:
    pair(shop, "8100")  # its total is 35.00
    rows(shop.database, "UPDATE reconciliations SET invoice_ref = '8100'")
    imports = Imports(shop.client, shop.database)
    same_total: list[Line] = [("Clutch kit", "", "1", "35.00", "35.00")]
    content = write(
        invoice(ref, same_total),
        invoice("INV 81000", same_total, invoice_date="2026-03-05"),
        invoice("A-8100", LINES[:1]),
    )
    says = NOTHING | {"new": 3, "duplicates": [sorted([ref, "8100"])]}
    assert imports.load(content) == says
    assert imports.saved().keys() == {ref, "INV 81000", "A-8100"}
    assert imports.load(content) == says | {"new": 0, "unchanged": 3}


# 5. Invoices that belong together


def test_a_possible_duplicate_is_found_in_the_table_too(imports: Imports) -> None:
    imports.load(write(invoice("T-1"), invoice("T-2", LINES[:1])))
    same: list[Line] = [
        ("QVX-30110", "Clutch kit with release bearing", "1.0", "680", "680.0"),
        *LINES[1:],
    ]
    content = write(
        invoice("T-3", same),
        invoice("T-4", LINES[:1], invoice_date="2026-03-05"),
        invoice("T-5", LINES[:1], invoice_tax="1.00"),
        invoice("t-2", LINES[:1]),  # not a duplicate of itself
    )
    says = NOTHING | {"new": 3, "unchanged": 1, "duplicates": [["T-1", "T-3"]]}
    assert imports.load(content) == says
    assert imports.saved().keys() == {"T-1", "T-2", "T-3", "T-4", "T-5"}, "all are kept"


@pytest.mark.parametrize("again", [False, True], ids=["another file", "the longer file"])
def test_invoices_with_the_same_estimate_are_flagged_across_files(
    imports: Imports, again: bool
) -> None:
    """Each may hold only some of the hours, and the first came before the second was known."""
    first = invoice("T-1", estimate_number="E-7")
    others = [invoice("T-2", LINES[:1], estimate_number="E-8"), invoice("T-3", LINES[1:])]
    imports.load(write(first, *others))
    before = imports.saved()
    assert [row["flags"] for row in before.values()] == [[], [], []]
    second = invoice("T-4", LINES[:2], estimate_number="e-7")
    content = write(first, second) if again else write(second)
    imports.check(content)
    assert imports.saved() == before, "a check saves nothing"
    assert imports.load(content) == NOTHING | {"new": 1, "unchanged": int(again)}
    after = imports.saved()
    flags = {ref: row["flags"] for ref, row in after.items()}
    assert flags == {"T-1": ["estimate"], "T-2": [], "T-3": [], "T-4": ["estimate"]}
    imports.load(write(first))
    assert imports.saved() == after, "the first file alone doesn't take the flag away"


# 6. Dates and nothing to pay


def test_a_date_in_the_future_is_refused(imports: Imports) -> None:
    today = datetime.now(UTC).date()
    # In two days, because midnight may pass during the test.
    later = (today + timedelta(days=2)).isoformat()
    content = write(
        invoice("T-1", invoice_date=today.isoformat()),
        invoice("T-2", invoice_date=later),
        invoice("T-3", invoice_date=later),
    )
    answer = imports.load(content)
    refused = answer.pop("refused")
    assert answer | {"refused": []} == NOTHING | {"new": 1}, "and no duplicates of each other"
    assert [found["ref"] for found in refused] == ["T-2", "T-3"]
    for found in refused:
        assert "future" in found["reason"]
        assert later not in found["reason"]
    assert imports.saved().keys() == {"T-1"}


# 7. At the same time


def both_ways(count: int) -> tuple[str, str]:
    invoices = [invoice(f"T-{n}", invoice_date=f"2026-01-{n % 28 + 1:02}") for n in range(count)]
    return write(*invoices), write(*reversed(invoices))


@pytest.mark.parametrize("order", ["the same file", "the other way around"])
def test_two_confirmations_at_the_same_time_save_each_invoice_once(
    imports: Imports, order: str
) -> None:
    count = 400
    content, other = both_ways(count)
    files = [content, content if order == "the same file" else other]
    marks = [imports.mark(file) for file in files]
    engine = create_engine(imports.database)
    waiting = text(
        "SELECT count(*) FROM pg_locks JOIN pg_database d ON d.oid = database"
        " WHERE d.datname = current_database() AND NOT granted"
    )
    try:
        with ThreadPoolExecutor(2) as pool, engine.connect() as db:
            # Until both want to write. Reading goes on, so both have found nothing in the table.
            db.execute(text("LOCK TABLE past_invoices IN SHARE MODE"))
            both = [
                pool.submit(imports.post, file, checked=mark)
                for file, mark in zip(files, marks, strict=True)
            ]
            until = time.monotonic() + 15
            while time.monotonic() < until and (db.scalar(waiting) or 0) < 2:
                time.sleep(0.05)
            db.rollback()
            answers = [told(future.result(timeout=60)) for future in both]
    finally:
        engine.dispose()
    assert len(imports.saved()) == count
    assert sum(answer["new"] for answer in answers) == count, "each says what it saved itself"
    for answer in answers:
        assert answer["new"] + answer["unchanged"] == count
        assert answer["changed"] == answer["refused"] == []


# 8. Who may, and what never shows


def test_only_an_administrator_can_load_or_leave_out(imports: Imports) -> None:
    content = write(invoice("T-1"))
    checked = imports.mark(content)
    imports.load(write(invoice("T-2", LINES[:1])))
    before = imports.saved()

    def refused() -> list[int]:
        tried = (imports.post(content), imports.post(content, checked=checked))
        return [response.status_code for response in (*tried, imports.leave_out("T-2"))]

    login(imports.client)
    assert refused() == [403] * 3
    imports.client.post(API + "/logout")
    assert refused() == [401] * 3
    assert imports.saved() == before


CELLS = ("QVX-30110", "Clutch kit", "road test", "Orion", "E-7700", "1504.10")


def shown(said: str) -> list[str]:
    return secrets_in(said) + [cell for cell in CELLS if cell.casefold() in said.casefold()]


FULL = invoice("T-1", estimate_number="E-7700", vehicle_make="Orion")


@pytest.mark.parametrize(
    ("content", "status"),
    [
        pytest.param(write(FULL), 200, id="a good file"),
        pytest.param(write(invoice("T-1", vehicle_year="Quillax")), 200, id="a customer as a year"),
        pytest.param(write(FULL, invoice("Quillax", invoice_date="Quillax")), 200, id="shifted"),
        pytest.param(
            write(FULL).replace("Quillax Example", '"Quillax "Ace" Example"'), 400, id="quotes"
        ),
        pytest.param(write(FULL).split("\r\n", 1)[1], 400, id="no headings"),
        pytest.param(write(FULL).replace("Quillax", "Quill\x00ax"), 400, id="null character"),
        pytest.param(write(FULL).replace("Quillax", "Quillax\ud800"), 422, id="half a character"),
    ],
)
def test_nothing_from_the_file_shows_but_invoice_numbers(
    fresh_db: str, capfd: pytest.CaptureFixture[str], content: str, status: int
) -> None:
    with running(fresh_db) as client:  # here, so that its log goes to capfd
        login(client, ADMIN)
        # The standard library writes half a character as a browser would.
        first = client.post(
            PATH,
            content=json.dumps({"content": content}),
            headers={"Content-Type": "application/json"},
        )
        assert first.status_code == status
        said = first.text
        if status == 200:
            confirmed = client.post(
                PATH, json={"content": content} | {"checked": first.json()["checked"]}
            )
            assert confirmed.status_code == 200
            said += confirmed.text
    log = "".join(capfd.readouterr())
    assert PATH in log
    assert shown(said + log) == []


def test_a_crash_while_saving_shows_nothing_and_saves_nothing(
    fresh_db: str, capfd: pytest.CaptureFixture[str]
) -> None:
    """The database repeats the whole row in its error."""
    with running(fresh_db) as client:
        login(client, ADMIN)
        imports = Imports(client, fresh_db)
        content = write(FULL, invoice("T-2", LINES[:1]))
        checked = imports.mark(content)
        only_one = "ALTER TABLE past_invoices ADD CHECK (upper(ref) <> 'T-2')"
        rows(fresh_db, only_one)
        crashed = imports.post(content, checked=checked)
        assert crashed.status_code == 500
        assert imports.saved() == {}
    log = "".join(capfd.readouterr())
    assert "unhandled_error" in log
    assert shown(crashed.text + log) == []


def test_nothing_about_the_customer_is_saved(imports: Imports) -> None:
    imports.load(write(FULL, invoice("T-2", LINES[:1])))
    columns = rows(
        imports.database,
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'past_invoices'",
    )
    assert not [row for row in columns if "customer" in row["column_name"]]
    everything = repr((imports.saved(), records(imports.database)))
    assert "Clutch kit" in everything
    assert "customer_" not in everything.replace("customer_id", "")  # estimates have one
    assert secrets_in(everything) == []


# 9. Large files


def test_2000_invoices_with_40000_rows_load_while_a_browser_waits(imports: Imports) -> None:
    lines: list[Line] = LINES * 6 + LINES[:2]
    start = date(2020, 1, 1)
    content = write(
        *(
            invoice(
                f"T-{n}",
                [*lines[:-1], (f"QVX-{n}", "Clutch kit", "1", "680.00", "680.00")],
                invoice_date=(start + timedelta(days=n)).isoformat(),
                estimate_number=f"E-{n}",
            )
            for n in range(2000)
        )
    )
    checked = ""
    for step, expected in (
        ("check", {"new": 2000}),
        ("save", {"new": 2000}),
        ("check again", {"unchanged": 2000}),
        ("save again", {"unchanged": 2000}),
    ):
        started = time.perf_counter()
        response = imports.post(content, checked=checked)
        took = time.perf_counter() - started
        assert told(response) == NOTHING | expected, step
        assert took < 30, step
        checked = response.json()["checked"]
    (saved,) = rows(
        imports.database,
        "SELECT count(*) AS jobs, sum(jsonb_array_length(lines)) AS rows FROM past_invoices",
    )
    assert saved == {"jobs": 2000, "rows": 40_000}


def test_other_requests_go_on_while_invoices_are_compared(
    imports: Imports, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The comparison of a large file takes a second, so it must not run where requests wait."""
    imports.load(write(invoice("T-1")))
    blocking = []
    compare = quickbooks.content

    def watched(*values: Any) -> Any:
        with suppress(RuntimeError):  # there is no event loop in a thread of its own
            asyncio.get_running_loop()
            blocking.append(values)
        return compare(*values)

    monkeypatch.setattr(past_invoices, "content", watched)
    assert imports.check(write(invoice("T-2")))["duplicates"] == [["T-1", "T-2"]]
    assert blocking == []


def test_20000_saved_invoices_that_all_look_alike_do_not_hang(imports: Imports) -> None:
    line = write(invoice("T-0", LINES[:1], estimate_number="E-7")).split("\r\n")
    content = "\r\n".join([line[0], *(line[1].replace("T-0", f"T-{n}") for n in range(20_000))])
    assert imports.post(content, checked=imports.mark(content)).json()["new"] == 20_000
    started = time.perf_counter()
    answer = imports.check(content)
    assert time.perf_counter() - started < 8
    assert (answer["unchanged"], len(answer["duplicates"][0])) == (20_000, 20_000)


@pytest.mark.parametrize(
    ("content", "says"),
    [
        ("x" * 20_000_001, "This file is larger than 20 MB. Split it into smaller ones."),
        ("", "There are no invoices in this file."),
        (write(invoice("T-1"), headings=["memo"]), "Row 1 must hold the headings."),
    ],
    ids=["too large", "empty", "other headings"],
)
def test_a_file_that_can_not_be_used_gets_a_plain_sentence(
    imports: Imports, content: str, says: str
) -> None:
    refused = imports.post(content)
    assert refused.status_code == 400
    assert refused.json()["detail"].startswith(says)


# 10. Leave one out


def test_an_invoice_that_is_left_out_stays_out_until_it_is_taken_back(imports: Imports) -> None:
    content = write(invoice("INV a/1"), invoice("T-2", LINES[:1]))
    imports.load(content)
    before = imports.saved()
    left_out = {ref: row | {"off": ref == "INV a/1"} for ref, row in before.items()}
    answer = imports.leave_out("inv A/1")
    assert answer.status_code == 200
    assert answer.json() == {"ref": "INV a/1", "off": True}
    assert imports.saved() == left_out
    assert imports.load(content) == NOTHING | {"unchanged": 2}
    corrected = write(invoice("INV a/1", LINES[1:]))
    assert imports.load(corrected) == NOTHING | {"changed": ["INV a/1"]}
    assert imports.saved() == left_out
    answer = imports.leave_out("INV a/1", off=False)
    assert answer.json() == {"ref": "INV a/1", "off": False}
    assert imports.saved() == before


def test_what_is_left_out_is_no_possible_duplicate_in_the_next_file(imports: Imports) -> None:
    twins = [invoice("T-1"), invoice("T-2")]
    assert imports.load(write(*twins))["duplicates"] == [["T-1", "T-2"]]
    imports.leave_out("T-1")
    assert imports.load(write(*twins)) == NOTHING | {"unchanged": 2}, "the owner has decided"
    assert imports.check(write(twins[1]))["duplicates"] == []
    # One that isn't saved yet is a new question, but not about the one that is left out.
    answer = imports.check(write(*twins, invoice("T-3")))
    assert answer == NOTHING | {"new": 1, "unchanged": 2, "duplicates": [["T-2", "T-3"]]}
    imports.leave_out("T-1", off=False)
    assert imports.check(write(*twins))["duplicates"] == [["T-1", "T-2"]]


def test_new_invoices_with_nothing_to_pay_are_no_possible_duplicates(imports: Imports) -> None:
    """They are saved as left out, so there is nothing to decide."""
    free: list[Line] = [LINES[0], ("Discount", "", "1", "-680.00", "-680.00")]
    content = write(invoice("T-1", free), invoice("T-2", free))
    assert imports.load(content) == NOTHING | {"new": 2}
    # If one of them counts after all, so does a doubt about it. The other one stays out.
    imports.leave_out("T-1", off=False)
    assert imports.check(content)["duplicates"] == []
    imports.leave_out("T-2", off=False)
    assert imports.check(content)["duplicates"] == [["T-1", "T-2"]]


def test_an_invoice_with_nothing_to_pay_starts_out_left_out(imports: Imports) -> None:
    free: list[Line] = [LINES[0], ("Discount", "", "1", "-680.00", "-680.00")]
    content = write(invoice("T-1", free), invoice("T-2", LINES[:1]))
    assert imports.load(content) == NOTHING | {"new": 2}
    assert {ref: row["off"] for ref, row in imports.saved().items()} == {"T-1": True, "T-2": False}
    # The owner has the last word, also when the file comes again.
    assert imports.leave_out("T-1", off=False).status_code == 200
    imports.load(content)
    assert imports.saved()["T-1"]["off"] is False


@pytest.mark.parametrize("ref", ["T-9", "T-1\x00", "\x00", "T-1\ud800"], ids=ascii)
def test_only_a_saved_invoice_can_be_left_out(imports: Imports, ref: str) -> None:
    imports.load(write(invoice("T-1")))
    before = imports.saved()
    # The standard library writes half a character as a browser would.
    unknown = imports.client.put(
        PATH,
        content=json.dumps({"ref": ref, "off": True}),
        headers={"Content-Type": "application/json"},
    )
    assert unknown.status_code == 404
    assert "invoice" in unknown.json()["detail"].lower(), "and not that the address is unknown"
    assert imports.saved() == before


# --- Corrections, the vehicle and the search ---------------------------------------------


def find(imports: Imports, query: str) -> list[dict[str, Any]]:
    response = imports.client.get(PATH, params={"query": query})
    found: list[dict[str, Any]] = response.json()["invoices"]
    return found


def test_a_changed_invoice_is_replaced_when_the_owner_says_so(imports: Imports) -> None:
    imports.load(write(invoice("T-1")))
    imports.leave_out("T-1")
    car = {"year": 2015, "make": "Ford", "model": "Mustang", "engine": ""}
    imports.client.put(PATH + "/vehicle", json={"ref": "t-1", "car": car}).raise_for_status()
    other = write(invoice("T-1", lines=LINES[:1]))
    assert imports.load(other)["changed"] == ["T-1"]
    answer = told(imports.post(other, checked=imports.mark(other), replace=True))
    assert (answer["replaced"], answer["changed"]) == (1, [])
    row = imports.saved()["T-1"]
    assert len(row["lines"]) == 1
    assert row["off"] is True, "the owner's choice stays"
    assert row["car"]["model"] == "Mustang", "and the owner's vehicle"
    assert imports.load(other)["unchanged"] == 1


def test_the_owner_finds_an_invoice_and_sees_its_rows(imports: Imports) -> None:
    imports.load(write(invoice("T-1"), invoice("T-2", lines=LINES[1:2])))
    (found,) = find(imports, "clutch KIT qvx")
    assert found["ref"] == "T-1"
    assert found["lines"][0]["quantity"] == "1"
    assert found["lines"][0]["text"] == "QVX-30110 · Clutch kit with release bearing"
    assert find(imports, "100%") == []
    car = {"year": 2015, "make": "Ford", "model": "Mustang", "engine": "GT 5.0L"}
    imports.client.put(PATH + "/vehicle", json={"ref": "T-2", "car": car}).raise_for_status()
    (found,) = find(imports, "2015 mustang gt")
    assert (found["ref"], found["vehicle"]) == ("T-2", "2015 Ford Mustang GT 5.0L")
