"""The link to the PDF in the chat (ADR-0052). Invented data."""

import json
import re
import time
from io import BytesIO

from pydantic import SecretStr
from pypdf import PdfReader
from structlog.testing import capture_logs

from estimator.workspace.exports import LINK_SECONDS, PDF_PATH, Links
from tests.integration import test_quote_chat as chat
from tests.integration.test_customer_privacy import CLUTCH, NAME, start
from tests.integration.test_past_invoices import rows
from tests.integration.test_pdf_look import png
from tests.integration.test_quote_chat import Shop
from tests.integration.test_suggested_quotes import accept
from tests.integration.test_workspace import ADMIN, API, login

shop = chat.shop
BASE = "http://localhost:8010"
LINK = re.compile(r"\[Open the PDF\]\(" + re.escape(BASE) + r"(/workspace/pdf/\S+)\)")


def link(reply: str) -> str:
    found = LINK.findall(reply)
    assert len(found) == 1, reply
    return str(found[0])


def text(shop: Shop, path: str) -> str:
    shop.client.cookies.clear()  # nobody is signed in
    response = shop.client.get(path)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("inline")
    assert response.headers["cache-control"] == "private, no-store"
    return "\n".join(page.extract_text() for page in PdfReader(BytesIO(response.content)).pages)


def exports(shop: Shop) -> int:
    return len(rows(shop.database, "SELECT 1 FROM estimate_exports"))


def test_a_yes_gives_the_pdf_without_signing_in(shop: Shop) -> None:
    assert not LINK.search(start(shop))
    assert exports(shop) == 0
    reply = shop.say("looks good", [accept("looks good")], "Done.")
    page = text(shop, link(reply))
    assert NAME in page
    assert "$1,848.00" in page  # 680 and 10 hours at 100, with 10 % tax
    assert "24 hours" in reply

    # Asking again gives a link to the same PDF. The AI never sees one.
    again = shop.say("send me the pdf", [("show_quote", {})], "Here it is.")
    assert text(shop, link(again)) == page
    assert exports(shop) == 1
    sent = json.dumps([request.provider_params() for request in shop.script.requests])
    assert PDF_PATH not in sent


def test_a_changed_quote_needs_a_new_yes_and_gets_a_new_pdf(shop: Shop) -> None:
    start(shop)
    old = link(shop.say("looks good", [accept("looks good")], "Done."))
    price = {"line": "L1", "words": "sell the kit at 700", "meaning": "selling_price"}
    reply = shop.say("sell the kit at 700", [("set_price", price)], "Changed.")
    assert not LINK.search(reply)
    new = link(shop.say("looks good", [accept("looks good")], "Done."))
    assert "$1,870.00" in text(shop, new)
    assert "$1,848.00" in text(shop, old)  # what a customer may already have


def test_without_a_name_the_link_waits_for_it(shop: Shop) -> None:
    start(shop, CLUTCH.replace(f" for {NAME}", ""))
    reply = shop.say("looks good", [accept("looks good")], "Done.")
    assert not LINK.search(reply)
    assert "Write “customer:” and the name." in reply
    assert "Pat Example" in text(shop, link(shop.say("customer: Pat Example", "Noted.")))


def test_a_wrong_or_old_link_opens_nothing(shop: Shop) -> None:
    start(shop)
    path = link(shop.say("looks good", [accept("looks good")], "Done."))
    token = path.removeprefix(PDF_PATH)
    number, revision, ends, sign = token.split("-", 3)
    old = Links(shop.client.app.state.settings.api_key, "").to(  # type: ignore[attr-defined]  # a Starlette app
        int(number), int(revision), time.time() - LINK_SECONDS - 1
    )
    for bad in (
        f"{int(number) + 1}-{revision}-{ends}-{sign}",
        f"{number}-{int(revision) + 1}-{ends}-{sign}",
        f"{number}-{revision}-{int(ends) + 9}-{sign}",
        token[:-1],
        "1",
        old.removeprefix(PDF_PATH),
    ):
        response = shop.client.get(PDF_PATH + bad)
        assert response.status_code == 404, bad
        assert "no longer works" in response.text
    with capture_logs() as log:
        assert shop.client.get(path).status_code == 200
        shop.client.head(path)  # as a mail scanner does
    assert str(log).count(PDF_PATH) == 2
    assert sign not in str(log)  # the log can't open it
    # A link opens nothing else.
    shop.client.cookies.clear()
    assert shop.client.get(f"{API}/estimates/{number}").status_code in (401, 403)

    # Once the quote is deleted, its link is dead.
    rows(shop.database, "DELETE FROM estimate_exports")
    assert shop.client.get(path).status_code == 404


def test_a_new_logo_gives_a_new_pdf(shop: Shop) -> None:
    start(shop)
    first = link(shop.say("looks good", [accept("looks good")], "Done."))
    login(shop.client, ADMIN)
    prefs = shop.client.get(API + "/start").json()["settings"]
    shop.client.put(API + "/settings", json=prefs | {"logo": png()}).raise_for_status()
    shop.client.cookies.clear()
    second = link(shop.say("show the quote", [("show_quote", {})], "Here."))
    assert exports(shop) == 2
    assert shop.client.get(first).content != shop.client.get(second).content
    shop.say("show the quote", [("show_quote", {})], "Here.")
    assert exports(shop) == 2


def test_the_workspace_still_makes_its_own_pdf(shop: Shop) -> None:
    start(shop)
    shop.say("looks good", [accept("looks good")], "Done.")
    login(shop.client, ADMIN)
    saved = shop.client.get(API + "/estimates/1").json()
    made = shop.client.post(API + "/estimates/1/export", json={"generation": saved["generation"]})
    assert made.status_code == 200, made.text
    assert "-r2.pdf" in made.headers["content-disposition"]


def test_another_key_signs_another_link() -> None:
    mine, other = (Links(SecretStr(key * 32), "https://shop.example") for key in "ab")
    made = mine.to(7, 2, 1000)
    assert made.startswith("https://shop.example/workspace/pdf/7-2-87400-")
    token = made.rsplit("/", 1)[1]
    assert mine.read(token, 1000) == (7, 2)
    assert mine.read(token, 1000 + LINK_SECONDS) is None
    assert other.read(token, 1000) is None
