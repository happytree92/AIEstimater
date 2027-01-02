"""A VIN, the shop's manuals and trusted sites in the chat (ADR-0054). Invented data."""

import json
from base64 import b64encode

import pytest

from estimator.workspace.vehicle import Car
from tests.integration import test_quote_chat as chat
from tests.integration.test_past_invoices import rows
from tests.integration.test_quote_chat import Shop, add, job, new
from tests.integration.test_workspace import API
from tests.unit.repair_pages import as_pdf
from tests.unit.test_vin import with_check_digit

shop = chat.shop
MUSTANG = Car(year=2015, make="Ford", model="Mustang GT", engine="5.0L V8")
GOOD = with_check_digit(1234)
WRONG = GOOD[:-1] + ("5" if GOOD[-1] != "5" else "6")
BOOK = """Clutch service
Pressure plate bolts 46 ft-lb
Flywheel bolts: tighten to 18 ft-lb, then 90 degrees
"""


@pytest.fixture
def asked(shop: Shop) -> list[str]:
    """The VINs that went to the service, which answers as it should."""
    seen: list[str] = []

    async def service(vin: str) -> Car | None:
        seen.append(vin)
        return MUSTANG

    shop.client.app.state.services.vin = service  # type: ignore[attr-defined]  # a Starlette app
    return seen


def quote(shop: Shop) -> dict[str, object]:
    return dict(shop.client.get(API + "/estimates/1").json()["document"])


def sent(shop: Shop) -> str:
    return json.dumps([request.provider_params() for request in shop.script.requests])


def test_a_vin_gives_the_year_and_the_engine(shop: Shop, asked: list[str]) -> None:
    steps = [job(year="2014", model="Mustang", engine=""), add(new("part", "Clutch kit"))]
    reply = shop.say(f"Clutch on VIN {GOOD}, the kit is 680", steps, "Started.")
    assert asked == [GOOD]
    assert "**The VIN is a 2015 Ford Mustang GT 5.0L V8** ([NHTSA](" in reply
    assert "You did not give" not in reply
    car = quote(shop)["car"]
    assert car == {"year": 2015, "make": "Ford", "model": "Mustang", "engine": "5.0L V8"}
    # The AI hears the vehicle and never the VIN, which isn't saved either.
    assert "[VIN] in this chat is a 2015 Ford Mustang GT 5.0L V8" in sent(shop)
    assert GOOD not in sent(shop)
    assert GOOD not in str(rows(shop.database, "SELECT document::text FROM estimates"))

    reply = shop.say("show it", [("show_quote", {})], "Here.")
    assert "The VIN is" not in reply


def test_another_model_in_the_same_chat_keeps_its_own(shop: Shop, asked: list[str]) -> None:
    shop.say(f"Clutch on VIN {GOOD}", [job(engine="")], "Started.")
    truck = job(year="2012", make="Ford", model="F-150", engine="", new_quote=True)
    shop.say("Now a clutch on a 2012 F-150", [truck], "Started.")
    assert shop.client.get(API + "/estimates/2").json()["document"]["vehicle"] == "2012 Ford F-150"
    assert set(asked) == {GOOD}


def test_a_vin_with_a_mistake_goes_nowhere(shop: Shop, asked: list[str]) -> None:
    reply = shop.say(f"Clutch on VIN {WRONG}", "Which vehicle is it?")
    assert "This VIN has a mistake in it" in reply
    assert asked == []


def test_without_an_answer_it_asks(shop: Shop) -> None:
    async def silent(_: str) -> Car | None:
        return None

    shop.client.app.state.services.vin = silent  # type: ignore[attr-defined]  # a Starlette app
    assert "I couldn't look up this VIN" in shop.say(f"Clutch on VIN {GOOD}", "Which vehicle?")
    shop.client.app.state.services.vin = None  # type: ignore[attr-defined]  # turned off
    assert "VIN" not in shop.say(f"It is {GOOD}", "Which vehicle?")


def add_manual(shop: Shop, label: str = "2015-2017 Mustang manual") -> None:
    body = {"label": label, "pdf": b64encode(as_pdf(BOOK)).decode(), "confirm": True}
    shop.client.post(API + "/references", json=body).raise_for_status()


def test_a_torque_gets_its_page_or_stays_not_checked(shop: Shop) -> None:
    said = "Pressure plate bolts take 46 ft-lb. Head bolts take 30 ft-lb."
    reply = shop.say("Clutch on a 2015 Mustang GT 5.0", [job(engine="5.0L")], said)
    assert "Pressure plate bolts take 46 ft-lb (not checked)." in reply
    add_manual(shop)
    reply = shop.say("and the torque?", said)
    assert (
        "Pressure plate bolts take 46 ft-lb ([2015-2017 Mustang manual, page 1]("
        "http://localhost:8010/workspace/api/references/1#page=1))." in reply
    )
    assert "Head bolts take 30 ft-lb (not checked)." in reply


def test_the_owner_sees_the_page_and_the_ai_does_not(shop: Shop) -> None:
    def offered() -> bool:
        return any(tool["name"] == "look_in_manuals" for tool in shop.script.requests[-1].tools)

    shop.say("Clutch on a 2015 Mustang GT 5.0", [job(engine="5.0L")], "Started.")
    assert not offered()
    add_manual(shop)
    look = [("look_in_manuals", {"words": "flywheel bolts torque"})]
    reply = shop.say("What's the torque for the flywheel bolts?", look, "See the page below.")
    assert offered()
    assert "**From your own manuals**" in reply
    assert "tighten to 18 ft-lb, then 90 degrees" in reply
    shop.say("thanks", "Sure.")
    assert "then 90 degrees" not in sent(shop)
    assert "shop's own manuals were shown here" in sent(shop)

    none = [("look_in_manuals", {"words": "timing chain tensioner"})]
    assert "From your own manuals" not in shop.say("and the timing chain?", none, "None found.")


def test_trusted_sites_are_kept_as_plain_names(shop: Shop) -> None:
    settings = shop.client.get(API + "/start").json()["settings"]
    assert "trusted_sites" not in settings
    sites = {"trusted_sites": ["https://www.Parts.example/page?a=1", "maker.example"]}
    saved = shop.client.put(API + "/settings", json=settings | sites)
    assert saved.json()["trusted_sites"] == ["parts.example", "maker.example"]
    # An older page doesn't send them, and they stay.
    assert shop.client.put(API + "/settings", json=settings).json() == saved.json()
    bad = shop.client.put(API + "/settings", json=settings | {"trusted_sites": ["no site"]})
    assert bad.status_code == 422


def test_an_old_vin_leaves_another_engine_alone(shop: Shop, asked: list[str]) -> None:
    def car(number: int) -> dict[str, object]:
        document = shop.client.get(f"{API}/estimates/{number}").json()["document"]
        return dict(document["car"])

    shop.say(f"Clutch on VIN {GOOD}", [job(model="Mustang", engine="")], "Started.")
    assert car(1)["engine"] == "5.0L V8"
    # The AI drops it later in the same quote.
    shop.say("brakes too", [job(model="Mustang", engine="", work="Clutch and brakes")], "Done.")
    assert car(1)["engine"] == "5.0L V8"
    # A correction counts, and so does another car of the same model.
    shop.say("no, it has the 2.3", [job(model="Mustang", engine="2.3L")], "Changed.")
    assert car(1)["engine"] == "2.3L"
    other = job(model="Mustang", engine="3.7L", work="Water pump", new_quote=True)
    shop.say("New quote, water pump on a 2015 Mustang 3.7", [other], "Started.")
    assert car(2)["engine"] == "3.7L"
    again = job(model="Mustang", engine="", year="", work="Brakes", new_quote=True)
    shop.say("Now brakes on another Mustang", [again], "Started.")
    assert car(3) == {"year": None, "make": "Ford", "model": "Mustang", "engine": ""}
    assert set(asked) == {GOOD}


def test_the_vin_beats_an_engine_that_only_the_ai_says(shop: Shop, asked: list[str]) -> None:
    shop.say(f"Clutch on VIN {GOOD}", [job(model="Mustang", engine="4.6L")], "Started.")
    car = quote(shop)["car"]
    assert isinstance(car, dict)
    assert car["engine"] == "5.0L V8"
    assert asked == [GOOD]
