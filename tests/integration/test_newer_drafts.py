"""Go back a version and every quote still opens (docs/ROADMAP.md, change 1.2).

A newer version saves fields that this one doesn't know. What comes out of the database
ignores them. What the browser or the AI sends stays strict. Invented data only.
"""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
from io import BytesIO
from typing import Any

import pytest
from fastapi import FastAPI
from pypdf import PdfReader
from sqlalchemy import Connection, create_engine, select, update

from estimator.db.models import Base, Estimate
from estimator.tools.quote import SCHEMAS
from estimator.tools.render import START
from tests.integration import test_quote_chat as chat
from tests.integration.test_quote_chat import CAR, FIELDS, Call, Shop, add, job, new, noting
from tests.integration.test_retrieval_boundary import decide
from tests.integration.test_workspace import API, checked, sample_pdf, without_kinds
from tests.unit.test_quickbooks import invoice as past_invoice
from tests.unit.test_quickbooks import write
from tests.unit.test_shop_documents import parts_csv

shop = chat.shop

UNKNOWN = "unknownfield"
KIT = {
    "line_id": "L1",
    "kind": "part",
    "description": "Clutch kit",
    "code": "QVX-30110",
    "expected_code": "QVX-30111",
    "reference": "Parts guide",
    "quantity": "1",
    "unit_price": "680.00",
    "taxable": True,
    "decision": {
        "vehicle": CAR,
        "kind": "part",
        "code": "QVX-30110",
        "description": "Clutch kit",
        "reference": "Parts guide",
        "expected_code": "QVX-30111",
        "concern": "",
        "reason": "Compared on the bench",
    },
}
BEARING = {
    "line_id": "L2",
    "kind": "part",
    "description": "Pilot bearing",
    "quantity": "2",
    "unit_cost": "40.00",
    "markup_percent": "25",
    "taxable": True,
}
LABOR = {
    "line_id": "L3",
    "kind": "labour",
    "description": "Replace clutch",
    "quantity": "10",
    "unit": "hr",
    "hours_confirmed": True,
    "taxable": True,
}
WORK: dict[str, Any] = {
    "brief": "Replace clutch",
    "customer": "Demo Customer",
    "address": "Example",
    "vehicle": CAR,
    "notes": "Customer waits",
    "tax_percent": "10",
    "hourly_rate": "100",
    "card_fee": {"percent": "3", "base": "total", "taxable": True},
    "lines": [KIT, BEARING, LABOR],
}
DECISIONS = {
    "purpose": "Street car",
    "installed": "Short shifter",
    "supplied": "Shift knob",
    "include": "Clutch",
    "exclude": "Pilot bearing",
    "pending": "Flywheel surface",
}
# 680 + 2 x 40 x 1.25 + 10 x 100 = 1780. Tax makes 1958.00, so 3 % is 58.74, and tax on
# 1838.74 is 183.87.
SUBTOTAL, TOTAL = "1780.00", "2022.61"


def newer(value: Any) -> Any:
    """The same record with one more field in every object."""
    if isinstance(value, dict):
        kept = {key: newer(item) for key, item in value.items() if key != UNKNOWN}
        return kept | {UNKNOWN: {"note": "from a newer version", "values": [1, "2.50"]}}
    return [newer(item) for item in value] if isinstance(value, list) else value


@dataclass
class Quote:
    """A finished quote from the chat: in the workspace, exported, billed and approved."""

    shop: Shop
    number: int = 1
    pair: int = 0

    @property
    def path(self) -> str:
        return f"/estimates/{self.number}"

    def send(self, method: str, path: str, body: Any = None) -> Any:
        response = self.shop.client.request(method, API + path, json=body)
        assert response.is_success, f"{method} {path}: {response.status_code} {response.text}"
        pdf = response.headers["content-type"] == "application/pdf"
        return response.content if pdf else response.json()

    @contextmanager
    def database(self) -> Iterator[Connection]:
        engine = create_engine(self.shop.database)
        try:
            with engine.begin() as db:
                yield db
        finally:
            engine.dispose()

    def saved(self) -> dict[str, Any]:
        """The draft exactly as the database holds it."""
        columns = (Estimate.generation, Estimate.document, Estimate.build)
        with self.database() as db:
            found = db.execute(select(*columns).where(Estimate.id == self.number))
            return dict(found.mappings().one())

    def replace_document(self, document: dict[str, Any]) -> dict[str, Any]:
        """Write to the draft behind the app's back, and return what is saved now."""
        with self.database() as db:
            db.execute(update(Estimate).where(Estimate.id == self.number).values(document=document))
        return self.saved()

    def use_a_newer_version(self) -> dict[str, Any]:
        """Add an unknown field to every object in every saved record, and return the draft."""
        with self.database() as db:
            for table in Base.metadata.sorted_tables:
                for row in db.execute(select(table)).mappings().all():
                    same = [key == row[key.name] for key in table.primary_key]
                    # None stays out: in a JSON column it would become a JSON null.
                    values = {name: newer(v) for name, v in row.items() if v is not None}
                    db.execute(update(table).where(*same).values(values))
        return self.saved()

    def correction(self, version: int) -> dict[str, Any]:
        """What the browser sends to correct the pair, with nothing changed yet."""
        review = self.send("GET", f"/approvals/{self.pair}")["review"]
        kept = {key: review[key] for key in ("label", "estimate", "invoice")}
        confirmation = kept | {"verified": True, "note": "Checked again"}
        return {"version": version, "confirmation": confirmation, "categories": ["part", "part"]}

    def show(self) -> str:
        """Ask the chat for the quote. The tool must not report a problem."""
        seen: list[dict[str, Any]] = []
        reply = self.shop.say("Show the quote", [("show_quote", {})], noting(seen, "Here it is."))
        assert "error" not in seen[0], seen[0]
        return reply


def editable(opened: dict[str, Any]) -> dict[str, Any]:
    """The part of an opened draft that the browser sends back."""
    return {key: opened[key] for key in ("generation", "document", "decisions")}


@pytest.fixture
def quote(shop: Shop) -> Quote:
    chat.past_clutch_job(shop)
    quote = Quote(shop)
    rules = {"scope": "rule", "note": "Check the flywheel"}
    quote.send("POST", "/remember", rules)
    shop.say("Clutch on a 2015 Mustang GT", [job()], "Started.")
    (listed,) = quote.send("GET", "/estimates")
    quote.number = listed["id"]
    draft = {"generation": 1, "document": WORK, "decisions": DECISIONS}
    quote.send("PUT", quote.path, draft)
    quote.send("POST", quote.path + "/accept", {"generation": 2})
    quote.send("POST", quote.path + "/export", {"generation": 3})
    bill: dict[str, Any] = {"estimate_id": quote.number, "revision": 1}
    bill["invoice"] = sample_pdf("Invoice", "I-NOW", "45.00")
    parsed = quote.send("POST", "/pairs", bill)
    quote.pair = quote.send("POST", "/pairs", bill | checked(parsed, f"{CAR} clutch"))["id"]
    decide(shop.client, quote.pair, "approve_pair")
    with quote.database() as db:
        without_kinds(db, quote.pair)
    return quote


# --- The workspace ---------------------------------------------------------------------


def test_every_page_reads_the_same_with_newer_fields(quote: Quote) -> None:
    pages = (quote.path, quote.path + "/scope", f"/templates/{quote.number}/1", "/start")
    before = {page: quote.send("GET", page) for page in pages}
    saved = quote.use_a_newer_version()
    fields = [json.dumps(saved[key]).count(UNKNOWN) for key in ("document", "build")]
    assert fields == [6, 1], "the quote, its card fee, three lines, a decision, and the build"
    assert {page: quote.send("GET", page) for page in pages} == before
    assert quote.saved() == saved, "opening changes nothing"


def test_the_browser_can_save_what_it_opened(quote: Quote) -> None:
    before = quote.send("GET", quote.path)
    quote.use_a_newer_version()
    opened = quote.send("GET", quote.path)
    saved = quote.send("PUT", quote.path, editable(opened))
    assert editable(saved) == editable(before) | {"generation": before["generation"] + 1}


def test_an_opened_quote_has_the_same_total(quote: Quote) -> None:
    quote.use_a_newer_version()
    opened = quote.send("GET", quote.path)["document"]
    for path in ("/calculate", "/progress"):
        assert quote.send("POST", path, opened)["totals"]["total"] == TOTAL


def test_a_newer_quote_can_be_exported(quote: Quote) -> None:
    """The approved fitment on line 1 still counts, or the export would stop there."""
    saved = quote.use_a_newer_version()
    pdf = quote.send("POST", quote.path + "/export", {"generation": saved["generation"]})
    text = PdfReader(BytesIO(pdf)).pages[0].extract_text()
    assert "$2,022.61" in text
    assert "Card fee (3%)" in text
    revisions = quote.send("GET", quote.path + "/revisions")
    assert [(row["revision"], row["total"]) for row in revisions] == [(2, TOTAL), (1, TOTAL)]
    assert quote.saved()["document"] == saved["document"], "exporting doesn't edit the draft"


def test_an_old_revision_can_start_a_new_quote(quote: Quote) -> None:
    before = quote.send("GET", quote.path)
    saved = quote.use_a_newer_version()
    branch = quote.path + "/revisions/1/branch"
    copy = quote.send("POST", branch, {"generation": saved["generation"]})
    assert editable(copy) == editable(before) | {"generation": 1}
    quote.send("PUT", f"/estimates/{copy['id']}", editable(copy))


def test_the_local_assistant_answers_the_same(quote: Quote) -> None:
    question = {"generation": quote.saved()["generation"], "message": "Replace clutch"}
    before = quote.send("POST", quote.path + "/conversation", question)
    assert before["turn"]["after_revision"] == 1
    assert before["turn"]["change_count"] == 0, "nothing changed since the export"
    saved = quote.use_a_newer_version()
    assert quote.send("POST", quote.path + "/conversation", question) == before
    assert quote.saved() == saved


@pytest.mark.parametrize("source", ["typed", "/approvals/{0}", "/pairs/{0}/extract?version=2"])
def test_a_newer_review_can_be_corrected(quote: Quote, source: str) -> None:
    """The browser sends a frozen estimate back exactly as it received it."""
    body = quote.correction(version=2)
    decide(quote.shop.client, quote.pair, "reject")
    quote.use_a_newer_version()
    changed = deepcopy(body)
    changed["confirmation"]["estimate"]["total"] = "1.00"
    if source != "typed":
        opened = quote.send("GET", source.format(quote.pair))
        body["confirmation"]["estimate"] = opened.get("review", opened)["estimate"]
    path = f"/pairs/{quote.pair}"
    assert quote.send("PUT", path, body)["version"] == 3
    # A frozen export still can't be changed.
    quote.use_a_newer_version()
    refused = quote.shop.client.put(API + path, json=changed | {"version": 3})
    assert refused.status_code == 409
    assert refused.json()["detail"] == "A frozen export cannot be changed."


def test_settings_from_a_newer_version_can_be_saved(quote: Quote) -> None:
    before = quote.send("GET", "/start")["settings"]
    assert before["card_fee"]["percent"] == "3"
    quote.use_a_newer_version()
    opened = quote.send("GET", "/start")["settings"]
    assert quote.send("PUT", "/settings", opened) == before
    assert quote.send("GET", "/start")["settings"] == before


def load_invoices(quote: Quote, content: str) -> dict[str, Any]:
    """Check a file with past invoices, then confirm it."""
    checked = quote.send("POST", "/past-invoices", {"content": content})["checked"]
    confirmation = {"content": content, "checked": checked}
    return dict(quote.send("POST", "/past-invoices", confirmation))


def test_past_invoices_from_a_newer_version_are_still_compared(quote: Quote) -> None:
    first = past_invoice("T-1", vehicle_make="Orion", estimate_number="E-7")
    load_invoices(quote, write(first))
    quote.use_a_newer_version()
    answer = load_invoices(quote, write(first, past_invoice("T-2", estimate_number="E-7")))
    assert (answer["new"], answer["unchanged"], answer["changed"]) == (1, 1, [])
    assert [sorted(group) for group in answer["duplicates"]] == [["T-1", "T-2"]]


# --- The chat --------------------------------------------------------------------------


def test_showing_a_newer_quote_changes_nothing(quote: Quote) -> None:
    before = quote.show()
    assert "**Total $2,022.61**" in before
    saved = quote.use_a_newer_version()
    assert quote.show() == before
    assert quote.saved() == saved


def test_a_reply_starts_from_a_newer_quote(quote: Quote) -> None:
    def note() -> str:
        quote.shop.say("Thanks", "You are welcome.")
        return str(quote.shop.script.requests[-1].messages[-1]["content"])

    before = note()
    assert '"line": "L3"' in before
    saved = quote.use_a_newer_version()
    assert note() == before
    assert quote.saved() == saved


def test_the_chat_can_change_a_newer_quote(quote: Quote) -> None:
    saved = quote.use_a_newer_version()
    four = {"line": "L2", "action": "set_quantity", "quantity": "4"}
    reply = quote.shop.say("Make it 4 bearings", [("change_line", four)], "Done.")
    # 680 + 200 + 1000 = 1880. 3 % of 2068.00 is 62.04, and tax on 1942.04 is 194.20.
    assert "**Total $2,136.24**" in reply
    assert quote.saved()["generation"] == saved["generation"] + 1


def test_the_chat_can_correct_the_job_of_a_newer_quote(quote: Quote) -> None:
    quote.use_a_newer_version()
    car = "2016 Ford Mustang GT"
    reply = quote.shop.say("It is a 2016", [job(year="2016")], "Changed.")
    assert f"{START}{quote.number} · {car}" in reply
    assert "**Total $2,022.61**" in reply
    assert quote.saved()["document"]["customer"] == WORK["customer"]


@pytest.mark.parametrize("version", ["this version", "a newer version"])
def test_showing_a_quote_saves_a_setting_it_was_waiting_for(quote: Quote, version: str) -> None:
    saved = quote.replace_document(quote.saved()["document"] | {"hourly_rate": None})
    if version == "a newer version":
        saved = quote.use_a_newer_version()
    assert "**Total $2,022.61**" in quote.show()
    after = quote.saved()
    assert after["document"]["hourly_rate"] == "100"
    assert after["generation"] == saved["generation"] + 1


# --- A draft without a tax rate --------------------------------------------------------


@pytest.fixture(params=["null", "absent"])
def untaxed(quote: Quote, request: pytest.FixtureRequest) -> Quote:
    """A newer version saved this draft while the shop had no tax rate."""
    settings = quote.send("GET", "/start")["settings"]
    del settings["tax_percent"]
    quote.send("PUT", "/settings", settings)
    document = quote.saved()["document"]
    del document["tax_percent"]
    quote.replace_document(document | ({"tax_percent": None} if request.param == "null" else {}))
    return quote


def test_a_waiting_quote_takes_the_tax_rate_once_it_is_set(untaxed: Quote) -> None:
    """Like the hourly rate. Later changes to the setting never alter the quote."""
    saved = untaxed.saved()
    settings = untaxed.send("GET", "/start")["settings"]
    untaxed.send("PUT", "/settings", settings | {"tax_percent": "10"})
    assert "**Total $2,022.61**" in untaxed.show()
    after = untaxed.saved()
    assert after["document"]["tax_percent"] == "10"
    assert after["generation"] == saved["generation"] + 1
    untaxed.send("PUT", "/settings", settings | {"tax_percent": "20"})
    assert "**Total $2,022.61**" in untaxed.show()


def test_a_draft_without_a_tax_rate_opens(untaxed: Quote) -> None:
    saved = untaxed.saved()
    opened = untaxed.send("GET", untaxed.path)["document"]
    assert opened.pop("tax_percent", None) is None
    assert opened == {key: saved["document"][key] for key in opened}
    assert [line["line_id"] for line in opened["lines"]] == ["L1", "L2", "L3"]
    assert "Line 2 · check against excluded scope" in untaxed.send("GET", untaxed.path + "/scope")
    question = {"generation": saved["generation"], "message": "Replace clutch"}
    untaxed.send("POST", untaxed.path + "/conversation", question)
    assert untaxed.saved() == saved


def test_a_draft_without_a_tax_rate_has_a_subtotal_and_no_total(untaxed: Quote) -> None:
    opened = untaxed.send("GET", untaxed.path)["document"]
    priced = untaxed.send("POST", "/progress", opened)
    assert [line["amount"] for line in priced["lines"]] == ["680.00", "100.00", "1000.00"]
    assert priced["totals"] is None
    assert priced["partial"] == SUBTOTAL
    calculated = untaxed.send("POST", "/calculate", opened)
    assert calculated is None or calculated["totals"] is None


def test_the_browser_can_save_a_draft_without_a_tax_rate(untaxed: Quote) -> None:
    opened = untaxed.send("GET", untaxed.path)
    saved = untaxed.send("PUT", untaxed.path, editable(opened))
    assert saved["document"] == opened["document"]
    assert untaxed.saved()["document"].get("tax_percent") is None
    copy = untaxed.send("POST", "/estimates", opened["document"])
    assert copy["document"] == opened["document"]


def test_a_quote_without_a_tax_rate_is_not_exported(untaxed: Quote) -> None:
    saved = untaxed.saved()
    export = f"{API}{untaxed.path}/export"
    response = untaxed.shop.client.post(export, json={"generation": saved["generation"]})
    assert response.status_code == 409
    assert "tax rate" in response.json()["detail"].lower()
    assert len(untaxed.send("GET", untaxed.path + "/revisions")) == 1, "only the earlier one"
    assert untaxed.saved() == saved


def test_the_chat_asks_for_a_missing_tax_rate(untaxed: Quote) -> None:
    saved = untaxed.saved()
    shown = untaxed.show().partition(START)[2]
    assert all(name in shown for name in ("Clutch kit", "Pilot bearing", "Replace clutch"))
    assert "$1,780.00" in shown
    assert "tax rate" in shown.lower()
    # At 0 % tax the card fee would be 53.40 and the total 1833.40.
    for wrong in ("Total $", "$0", "None", "$53.40", "1,833.40"):
        assert wrong not in shown, wrong
    before, after = untaxed.shop.script.requests[-2:]
    assert '"finished": false' in before.messages[-1]["content"], "the note before the reply"
    assert '"finished": false' in after.messages[-1]["content"][0]["content"]
    assert untaxed.saved() == saved


def test_the_chat_can_change_a_draft_without_a_tax_rate(untaxed: Quote) -> None:
    saved = untaxed.saved()
    four = {"line": "L2", "action": "set_quantity", "quantity": "4"}
    reply = untaxed.shop.say("Make it 4 bearings", [("change_line", four)], "Done.")
    assert "$1,880.00" in reply
    assert "tax rate" in reply.lower()
    assert "Total $" not in reply
    after = untaxed.saved()
    assert after["generation"] == saved["generation"] + 1
    assert after["document"].get("tax_percent") is None


# --- What comes in stays strict --------------------------------------------------------

# One ordinary use of each tool, with the user's words.
CALLS: dict[str, tuple[str, dict[str, Any]]] = {
    "find_parts": ("Which kit is it?", {"query": "clutch kit"}),
    "find_past_jobs": ("And last time?", {"work": "Replace clutch"} | FIELDS),
    "set_job": ("Clutch and seal", job(work="Replace clutch and seal")[1]),
    "add_lines": ("Add a seal", add(new("part", "Seal"))[1]),
    "change_line": (
        "Make it 4 bearings",
        {"line": "L2", "action": "set_quantity", "quantity": "4"},
    ),
    "set_price": (
        "The pilot bearing costs me $45 each",
        {"line": "L2", "words": "costs me $45 each", "meaning": "supplier_cost"},
    ),
    "set_hours": ("12 hours for the clutch", {"line": "L3", "words": "12 hours"}),
    "set_rate": ("Use 7 percent tax", {"which": "tax", "words": "Use 7 percent tax"}),
    "set_card_payment": ("They pay by card", {"by_card": True}),
    "set_section": ("Put the clutch under Drivetrain", {"lines": ["L3"], "section": "Drivetrain"}),
    "set_budget": ("His budget is 5 grand", {"words": "His budget is 5 grand"}),
    "copy_quote": ("Make a cheaper version", {"version": "Cheaper"}),
    "leave_out": ("No bearing", {"items": ["Pilot bearing"], "words": "No bearing"}),
    "look_up": ("Look it up", {"topic": "parts"}),
    "show_quote": ("Show the quote", {}),
    "accept": ("The hours are fine", {"lines": ["L3"], "words": "The hours are fine"}),
    "save_job_list": (
        "Save this as my clutch list",
        {"owner_words": "Save this as my clutch list"},
    ),
    "use_job_list": ("Use my clutch list", {"owner_words": "Use my clutch list"}),
    "forget_job_list": ("Forget my clutch list", {"owner_words": "Forget my clutch list"}),
}


def places(value: Any, *path: str | int) -> Iterator[tuple[str | int, ...]]:
    """Where an unknown field could go: the body itself and every object inside it."""
    if isinstance(value, dict):
        yield path
    if isinstance(value, dict | list):
        for key, item in value.items() if isinstance(value, dict) else enumerate(value):
            yield from places(item, *path, key)


def spoiled(body: dict[str, Any], place: tuple[str | int, ...]) -> dict[str, Any]:
    """A copy of the body with an unknown field in one place."""
    copy: Any = deepcopy(body)
    target = copy
    for key in place:
        target = target[key]
    target[UNKNOWN] = "x"
    return dict(copy)


def test_the_browser_still_cannot_send_unknown_fields(quote: Quote) -> None:
    draft = {"generation": 3, "document": WORK, "decisions": DECISIONS}
    correction = quote.correction(version=2)
    bill = {"estimate_id": quote.number, "revision": 1, "invoice": "x"}
    bodies: list[tuple[str, str, dict[str, Any]]] = [
        ("POST", "/estimates", WORK),
        ("POST", "/calculate", WORK),
        ("POST", "/progress", WORK),
        ("PUT", quote.path, draft),
        ("POST", "/from-history", draft),
        ("PUT", "/settings", quote.send("GET", "/start")["settings"]),
        ("POST", "/pairs", bill | {"confirmation": correction["confirmation"]}),
        ("PUT", f"/pairs/{quote.pair}", correction),
        ("POST", quote.path + "/accept", {"generation": 3}),
        ("POST", quote.path + "/export", {"generation": 3}),
        ("POST", quote.path + "/conversation", {"generation": 3, "message": "Clutch"}),
    ]
    saved = quote.saved()
    for method, path, body in bodies:
        for place in places(body):
            sent = spoiled(body, place)
            response = quote.shop.client.request(method, API + path, json=sent)
            assert response.status_code == 422, (method, path, place)
            field = ".".join(map(str, (*place, UNKNOWN))).replace("_", " ")
            assert response.json()["detail"] == f"Check {field}."
    assert quote.saved() == saved


def test_the_ai_still_cannot_send_unknown_fields(quote: Quote) -> None:
    calls: list[Call] = [
        (name, spoiled(values, place))
        for name, (_, values) in CALLS.items()
        for place in places(values)
    ]
    saved = quote.saved()
    reply = quote.shop.say("Go on", calls, "Sorry.")
    answers = quote.shop.script.requests[-1].messages[-1]["content"]
    assert len(answers) == len(calls) == len(CALLS) + 1, "every tool, and a line in add_lines"
    for answer in answers:
        assert answer["is_error"] is True
        assert answer["content"].startswith("Check these fields: ")
        assert answer["content"].endswith(UNKNOWN)
    assert START not in reply
    assert quote.saved() == saved


# --- Nothing left out ------------------------------------------------------------------


def test_every_tool_works_on_a_newer_quote(quote: Quote) -> None:
    """A new tool must be added to CALLS, so none can read saved records strictly unnoticed."""
    assert SCHEMAS.keys() == CALLS.keys()
    refused = {}
    for name, (said, values) in CALLS.items():
        quote.use_a_newer_version()
        seen: list[dict[str, Any]] = []
        quote.shop.say(said, [(name, values)], noting(seen, "Done."))
        if "error" in seen[0]:
            refused[name] = seen[0]["error"]
        elif "The current quote: " not in str(quote.shop.script.requests[-2].messages[-1]):
            refused[name] = "the reply did not start from the current quote"
    assert refused == {}


def test_every_workspace_route_accepts_newer_records(quote: Quote) -> None:
    """A new route must be added here, so none can read saved records strictly unnoticed."""
    no_records = {"POST /login", "POST /logout", "POST /offers"}
    no_records |= {"POST /references", "GET /references/{key}"}
    now = quote.saved()["generation"]
    scope = {"query": f"{CAR} clutch", "scope": "clutch", "car": FIELDS}
    template = {"estimate_id": quote.number, "revision": 1}
    correction = quote.correction(version=2)
    settings = quote.send("GET", "/start")["settings"]
    invoice = sample_pdf("Invoice", "I-NEXT", "45.00")
    past = write(past_invoice("T-1"))
    load_invoices(quote, write(past_invoice("T-1"), past_invoice("T-2")))  # two that look alike
    nobody = {"name": "Nobody Example"}
    nothing_saved = quote.send("POST", "/customers/saved", nobody)["check"]
    # In the order they are called. The later ones change the quote or the pair.
    routes: dict[str, Any] = {
        "GET /start": None,
        "GET /assistant": None,
        "GET /estimates": None,
        "GET /estimates/{number}": None,
        "GET /estimates/{number}/scope": None,
        "GET /estimates/{number}/conversation": None,
        "GET /estimates/{number}/revisions": None,
        "GET /estimates/{number}/revisions/{revision}": None,
        "GET /templates/{number}/{revision}": None,
        "GET /approvals": None,
        "GET /without-vehicle": None,
        "GET /approvals/{key}": None,
        "GET /comparisons/{key}": None,
        "GET /comparisons/{key}/hours": None,
        "POST /templates": {},
        "POST /parts": {"query": "clutch"},
        "POST /comparisons": {"query": "clutch"},
        "POST /checks": scope,
        "POST /history-check": {},
        "POST /references/search": {"query": "clutch"},
        "POST /calculate": WORK,
        "POST /progress": WORK,
        "POST /estimates": WORK,
        "POST /from-history": {"generation": 0, "document": WORK, "template": template},
        "POST /suggest": {"vehicle": CAR, "brief": "Replace clutch"},
        "POST /assistant/test": {},
        "POST /remember": {"scope": "preference", "note": "Ask about the flywheel"},
        "PUT /settings": settings,
        "GET /settings/sample": None,
        "POST /inventory": {"content": parts_csv(), "confirm": True},
        "GET /past-invoices": {"show": "duplicates"},
        "POST /past-invoices": {"content": past},
        "PUT /past-invoices/vehicle": {"ref": "T-1", "car": FIELDS},
        "PUT /past-invoices": {"ref": "T-1", "off": True},
        "POST /estimates/{number}/conversation": {"generation": now, "message": "Clutch"},
        "POST /estimates/{number}/revisions/{revision}/branch": {"generation": now},
        "PUT /estimates/{number}": {"generation": now, "document": WORK, "decisions": DECISIONS},
        "POST /estimates/{number}/accept": {"generation": now + 1},
        "POST /estimates/{number}/export": {"generation": now + 2},
        "POST /pairs": {"estimate_id": quote.number, "revision": 2, "invoice": invoice},
        "PUT /comparisons/{key}/hours": {"rows": [0]},
        "PUT /approvals/{key}": {"version": 1, "action": "reject"},
        "GET /pairs/{key}/extract": {"version": 2},
        "PUT /pairs/{key}": correction,
        "GET /pairs/{key}/previous": None,
        "PUT /pairs/{key}/car": FIELDS,
        "POST /customers": {"query": "Demo"},
        "POST /customers/saved": nobody,
        "POST /customers/delete": nobody | {"check": nothing_saved},
        "POST /past-invoices/delete": {"ref": "T-2"},
        "POST /pairs/{key}/delete": {"version": 3},
    }
    app = quote.shop.client.app
    assert isinstance(app, FastAPI)
    served = {
        f"{method.upper()} {path.removeprefix(API)}"
        for path, methods in app.openapi()["paths"].items()
        if path.startswith(API)
        for method in methods
    }
    assert served == routes.keys() | no_records
    refused = {}
    for route, body in routes.items():
        method, path = route.split(" ")
        url = API + path.format(number=quote.number, revision=1, key=quote.pair)
        quote.use_a_newer_version()
        quote.shop.script.steps = ['{"items": [], "answer": "Check the clutch."}']
        response = quote.shop.client.request(
            method, url, **{"params" if method == "GET" else "json": body}
        )
        if not response.is_success:
            refused[route] = f"{response.status_code} {response.text}"
    assert refused == {}
