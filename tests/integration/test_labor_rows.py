"""Labor rows are known when an invoice is imported (docs/ROADMAP.md, change 2.4).

Every row is sorted before a job is approved, so its hours can be used on the next quote.
Invented data only.
"""

import base64
import re
from typing import Any

import pytest
from sqlalchemy import create_engine, select, update

from estimator.db.models import Reconciliation
from tests.integration import test_quote_chat as chat
from tests.integration.test_quote_chat import CAR, FIELDS, Shop, noting
from tests.integration.test_retrieval_boundary import JOB, KIT
from tests.integration.test_workspace import API
from tests.unit.test_shop_documents import Page, X, document

shop = chat.shop

# The invoice of job T1: clutch kit, fluid, flywheel resurface, 11 hours of labor, card fee.
KINDS = ["part", "material", "service", "hours", "fee"]
MIXED = ["part", "unknown", "service", "unknown", "fee"]


def send(shop: Shop, method: str, path: str, body: Any = None, status: int = 200) -> Any:
    response = shop.client.request(method, API + path, json=body)
    assert response.status_code == status, f"{method} {path}: {response.text[:300]}"
    return response.json()


def pdf(page: Page) -> str:
    page.pdf.save()
    return base64.b64encode(page.buffer.getvalue()).decode()


def files() -> dict[str, Any]:
    return {"original": pdf(document("T1", "quote")), "invoice": pdf(document("T1", "invoice"))}


def confirmed(shown: dict[str, Any], note: str = "") -> dict[str, Any]:
    """What the page sends back after the owner has checked the preview."""
    documents = {kind: shown[kind] for kind in ("estimate", "invoice")}
    return documents | {"label": f"{CAR} clutch", "verified": True, "note": note}


def imported(shop: Shop, categories: list[str] | None) -> int:
    """A saved pair that waits for approval. An older page sends no categories."""
    pair = files()
    body = pair | {"confirmation": confirmed(send(shop, "POST", "/pairs", pair))}
    if categories is not None:
        body["categories"] = categories
    return int(send(shop, "POST", "/pairs", body)["id"])


def decide(shop: Shop, key: int, action: str, status: int = 200) -> Any:
    version = send(shop, "GET", f"/approvals/{key}")["pair"]["version"]
    return send(shop, "PUT", f"/approvals/{key}", {"version": version, "action": action}, status)


def sort_rows(shop: Shop, key: int) -> None:
    """The owner corrects the rows of a saved pair."""
    pair = send(shop, "GET", f"/approvals/{key}")
    review = confirmed(pair["review"], "Sorted the rows")
    body = {"version": pair["pair"]["version"], "confirmation": review, "categories": KINDS}
    send(shop, "PUT", f"/pairs/{key}", body)


def approved_before(shop: Shop, categories: list[str] | None) -> int:
    """A pair as an earlier version left it: approved, whatever its rows say."""
    key = imported(shop, categories)
    engine = create_engine(shop.database)
    try:
        with engine.begin() as db:
            review = db.scalars(select(Reconciliation.review)).one()
            if categories is None:  # the first versions had no item names either
                for line in review["estimate"]["lines"] + review["invoice"]["lines"]:
                    del line["item"]
            old = {"review": review, "approved_chain": "import:91", "decision": 1}
            db.execute(update(Reconciliation).values(**old))
    finally:
        engine.dispose()
    return key


def billed(shop: Shop, work: str = "Replace clutch") -> list[tuple[str, str]]:
    """The rows of the past job that the chat finds for the same work, with their kind."""
    seen: list[dict[str, Any]] = []
    look = ("find_past_jobs", {"work": work} | FIELDS)
    shop.say(f"{work} on a 2015 Mustang GT", [look], noting(seen, "I looked."))
    return [(row["kind"], row["quantity"]) for past in seen[0]["jobs"] for row in past["billed"]]


def test_a_labor_row_reaches_the_chat_as_hours(shop: Shop) -> None:
    """Import, change nothing, approve. That is all it takes to get the hours next time."""
    pair = files()
    shown = send(shop, "POST", "/pairs", pair)
    assert shown.get("categories") == KINDS
    body = pair | {"confirmation": confirmed(shown), "categories": shown["categories"]}
    key = send(shop, "POST", "/pairs", body)["id"]
    again = send(shop, "GET", f"/pairs/{key}/extract?version=0")
    assert again == shown, "reading the stored files again gives the same guesses"
    assert billed(shop) == [], "nothing is used before the approval"
    assert decide(shop, key, "approve_pair")["unclassified"] == 0
    assert ("hours", "11") in billed(shop)
    assert send(shop, "GET", f"/comparisons/{key}/hours") == {"rows": [3]}


@pytest.mark.parametrize(
    ("categories", "rows"), [(MIXED, ["2", "4"]), (None, ["1", "2", "3", "4", "5"])]
)
def test_a_job_with_an_unknown_row_is_not_approved(
    shop: Shop, categories: list[str] | None, rows: list[str]
) -> None:
    key = imported(shop, categories)
    before = send(shop, "GET", f"/approvals/{key}")
    refusal = decide(shop, key, "approve_pair", 409)["detail"]
    assert re.findall(r"\d+", refusal) == rows, "it names the rows, counted from 1, and no others"
    assert send(shop, "GET", f"/approvals/{key}") == before
    assert before["pair"]["unclassified"] == len(rows)
    assert billed(shop) == []
    sort_rows(shop, key)
    after = decide(shop, key, "approve_pair")
    assert (after["status"], after["unclassified"]) == ("approved", 0)
    assert ("hours", "11") in billed(shop)


def test_a_job_with_an_unknown_row_can_be_rejected(shop: Shop) -> None:
    assert decide(shop, imported(shop, MIXED), "reject")["status"] == "rejected"


@pytest.mark.parametrize("categories", [MIXED, None], ids=["unknown rows", "no categories"])
def test_a_job_approved_earlier_works_as_before(shop: Shop, categories: list[str] | None) -> None:
    key = approved_before(shop, categories)
    kinds = zip(categories or ["unknown"] * 5, ["1", "1", "1", "11", "1"], strict=True)
    assert billed(shop) == [row for row in kinds if row[0] != "fee"]
    if categories is None:  # the only way to give such a job its hours without a new approval
        hours = f"/comparisons/{key}/hours"
        send(shop, "PUT", hours, {"rows": [5]}, 400)  # there is no such row
        assert send(shop, "PUT", hours, {"rows": [3]}) == {"rows": [3]}
    assert decide(shop, key, "reject")["status"] == "rejected"
    assert billed(shop) == []


@pytest.mark.parametrize(("categories", "count"), [(MIXED, 2), (None, 5)])
def test_a_job_approved_earlier_is_listed_for_a_check(
    shop: Shop, categories: list[str] | None, count: int
) -> None:
    key = approved_before(shop, categories)
    (listed,) = send(shop, "GET", "/approvals")
    assert (listed["status"], listed.get("unclassified")) == ("approved", count)
    assert send(shop, "GET", f"/approvals/{key}")["pair"]["unclassified"] == count
    # Once it is withdrawn, the same rule holds as for any other job.
    decide(shop, key, "reject")
    decide(shop, key, "approve_pair", 409)
    sort_rows(shop, key)
    assert decide(shop, key, "approve_pair")["unclassified"] == 0


def test_hours_marked_by_hand_are_not_listed_again(shop: Shop) -> None:
    """The row that the owner marked as hours on an older job is sorted. The rest is not."""
    key = approved_before(shop, None)
    send(shop, "PUT", f"/comparisons/{key}/hours", {"rows": [3]})
    assert send(shop, "GET", "/approvals")[0]["unclassified"] == 4
    decide(shop, key, "reject")
    refusal = decide(shop, key, "approve_pair", 409)["detail"]
    assert re.findall(r"\d+", refusal) == ["1", "2", "3", "5"]


@pytest.mark.parametrize(
    "wrong",
    [
        {"categories": KINDS[:4]},
        {"categories": [*KINDS[:4], "labor"]},
        {"guesses": KINDS},
    ],
    ids=["too few", "not a kind", "unknown field"],
)
def test_wrong_categories_are_refused(shop: Shop, wrong: dict[str, Any]) -> None:
    pair = files()
    review = confirmed(send(shop, "POST", "/pairs", pair))
    body = pair | {"confirmation": review, "categories": KINDS}
    send(shop, "POST", "/pairs", body | wrong, 422)
    # The kinds belong to the pair. Among the documents they would be lost without a word.
    send(shop, "POST", "/pairs", body | {"confirmation": review | {"categories": KINDS}}, 422)
    assert send(shop, "GET", "/approvals") == []


# An invented invoice in this style (change 2.4b): item, description, quantity, rate, amount
# and the kind the owner would choose. Labor is "Mechanic rate", often with no description.
HEADER_JOB = [
    ("QVX-71120", "Long tube header set", "1", "$910.00", "$910.00", "part"),
    ("BPD-2231", "Header gasket pair", "2", "$18.00", "$36.00", "part"),
    ("Mechanic rate", "", "14", "$130.00", "$1,820.00", "hours"),
    ("Mechanic rate", "Install headers and gaskets", "2.5", "$130.00", "$325.00", "hours"),
    ("Powder coat", "", "1", "$240.00", "$240.00", "service"),
    ("Job supplies", "", "1", "$35.00", "$35.00", "material"),
    ("Dex-Cool", "", "2", "$22.00", "$44.00", "material"),
    ("3% charge", "", "1", "$102.30", "$102.30", "fee"),
]


def shop_page(number: str) -> str:
    page = Page()
    page.put((X["#"], number))
    page.heading()
    for line, row in enumerate(HEADER_JOB, 1):
        page.row([f"{line}.", *row[:5]])
    for label in ("Subtotal", "Total"):
        page.put((X["qty"], label), (X["amount"], "$3,512.30"))
    return pdf(page)


def test_an_invoice_in_the_shops_words_is_approved_without_a_correction(shop: Shop) -> None:
    pair = {
        "original": shop_page("Estimate no.: 81"),
        "invoice": shop_page("Invoice no.: 81"),
    }
    shown = send(shop, "POST", "/pairs", pair)
    assert shown["categories"] == [row[5] for row in HEADER_JOB]
    review = confirmed(shown) | {"label": f"{CAR} headers"}
    body = pair | {"confirmation": review, "categories": shown["categories"]}
    key = send(shop, "POST", "/pairs", body)["id"]
    assert decide(shop, key, "approve_pair")["unclassified"] == 0
    assert send(shop, "GET", f"/comparisons/{key}/hours") == {"rows": [2, 3]}
    rows = billed(shop, "Install headers")
    assert [quantity for kind, quantity in rows if kind == "hours"] == ["14", "2.5"]


def test_a_line_from_our_own_quote_needs_no_guess(shop: Shop) -> None:
    """The quote knows that fitting was labor and that the last line was one fixed price."""
    flat = KIT | {"line_id": "three", "kind": "service", "description": "Clutch labor"}
    quote = JOB | {"lines": [*JOB["lines"], flat]}
    number = send(shop, "POST", "/estimates", quote)["id"]
    export = f"{API}/estimates/{number}/export"
    shop.client.post(export, json={"generation": 1}).raise_for_status()
    page = Page()
    page.put((X["#"], "Invoice no.: 77"))
    page.heading()
    page.row(["1.", "Clutch kit", "", "2", "$50.00", "$100.00"])
    page.row(["2.", "Fit clutch", "", "6", "$80.00", "$480.00"])
    page.row(["3.", "Clutch labor", "", "2", "$50.00", "$100.00"])
    for label in ("Subtotal", "Total"):
        page.put((X["qty"], label), (X["amount"], "$680.00"))
    pair = {"estimate_id": number, "revision": 1, "invoice": pdf(page)}
    shown = send(shop, "POST", "/pairs", pair)
    assert shown.get("categories") == ["part", "hours", "service"]
    body = pair | {"confirmation": confirmed(shown), "categories": shown["categories"]}
    key = send(shop, "POST", "/pairs", body)["id"]
    assert send(shop, "GET", f"/pairs/{key}/extract?version=0") == shown
    decide(shop, key, "approve_pair")
    assert send(shop, "GET", f"/comparisons/{key}/hours") == {"rows": [1]}


def test_labor_from_our_quote_that_was_billed_at_a_flat_price_is_not_one_hour(shop: Shop) -> None:
    """Quoted 6 hours at $80. The invoice has the same words, once, for $480."""
    number = send(shop, "POST", "/estimates", JOB)["id"]
    export = f"{API}/estimates/{number}/export"
    shop.client.post(export, json={"generation": 1}).raise_for_status()
    page = Page()
    page.put((X["#"], "Invoice no.: 79"))
    page.heading()
    page.row(["1.", "Fit clutch", "", "1", "$480.00", "$480.00"])
    page.row(["2.", "Fit clutch", "", "5", "$80.00", "$400.00"])
    page.row(["3.", "Labor", "Fit clutch", "1", "$480.00", "$480.00"])
    page.row(["4.", "Labor", "Road test", "2", "$80.00", "$160.00"])
    for label in ("Subtotal", "Total"):
        page.put((X["qty"], label), (X["amount"], "$1,520.00"))
    pair = {"estimate_id": number, "revision": 1, "invoice": pdf(page)}
    shown = send(shop, "POST", "/pairs", pair)
    assert shown["categories"] == ["unknown", "hours", "unknown", "hours"]


def test_a_part_and_its_labor_under_one_name_are_not_mixed_up(shop: Shop) -> None:
    """Our quote has two lines called "Clutch". The invoice row could be either one."""
    fit = JOB["lines"][1] | {"description": "Clutch"}
    lines = [KIT | {"description": "Clutch"}, fit, KIT | {"line_id": "three"}]
    number = send(shop, "POST", "/estimates", JOB | {"lines": lines})["id"]
    export = f"{API}/estimates/{number}/export"
    shop.client.post(export, json={"generation": 1}).raise_for_status()
    page = Page()
    page.put((X["#"], "Invoice no.: 78"))
    page.heading()
    page.row(["1.", "Clutch", "", "1", "$400.00", "$400.00"])
    page.row(["2.", "Clutch kit", "", "2", "$50.00", "$100.00"])
    for label in ("Subtotal", "Total"):
        page.put((X["qty"], label), (X["amount"], "$500.00"))
    shown = send(
        shop, "POST", "/pairs", {"estimate_id": number, "revision": 1, "invoice": pdf(page)}
    )
    assert shown["categories"] == ["unknown", "part"]
