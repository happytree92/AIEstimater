"""Year, make, model and engine are fields on quotes and past jobs (docs/ROADMAP.md, change 2.3).

A label on an invoice is never read as a vehicle. Invented data only.
"""

import json
from typing import Any

import pytest
from sqlalchemy import create_engine, inspect, text

from estimator.db import migrate
from estimator.tools.quote import SCHEMAS
from estimator.tools.render import START
from tests.integration import test_quote_chat as chat
from tests.integration.test_newer_drafts import Quote
from tests.integration.test_quote_chat import Call, Shop, noting
from tests.integration.test_retrieval_boundary import JOB, confirmation, decide, reviewed, subject
from tests.integration.test_workspace import API, OWNER, login, sample_pdf

shop = chat.shop

type Car = dict[str, Any]

WORK = "Front brakes"
TRUCK: Car = {"year": 2016, "make": "Ford", "model": "F-150", "engine": "5.0L"}
OLDER = TRUCK | {"year": 2014}
MUSTANG: Car = {"year": 2015, "make": "Ford", "model": "Mustang GT", "engine": "5.0L"}
BLANK: Car = {"year": None, "make": "", "model": "", "engine": ""}
NOT_ENTERED = (False, "vehicle not entered")
ROWS = [("Front brake pads", "1"), ("Replace front brakes", "2.5")]
KINDS = ["part", "hours"]


def send(shop: Shop, method: str, path: str, body: Any = None, status: int = 200) -> Any:
    response = shop.client.request(method, API + path, json=body)
    assert response.status_code == status, f"{method} {path}: {response.text[:300]}"
    pdf = response.headers["content-type"] == "application/pdf"
    return response.content if pdf else response.json()


def past(
    shop: Shop,
    ref: str,
    label: str,
    car: Car | None = None,
    *,
    approve: bool = True,
    hours: str = "2.5",
) -> int:
    """A front brake job from two PDFs, with the vehicle the owner typed in beside them."""
    rows = [ROWS[0], (ROWS[1][0], hours)]
    body = {
        "original": sample_pdf("Estimate", "Q-" + ref, "45.00"),
        "invoice": sample_pdf("Invoice", "I-" + ref, "45.00"),
        "categories": KINDS,
        "confirmation": confirmation(label, reviewed("Q-" + ref, rows), rows, "I-" + ref),
    }
    key = int(send(shop, "POST", "/pairs", body | ({"car": car} if car else {}))["id"])
    if approve:
        decide(shop.client, key, "approve_pair")
    return key


def pair(shop: Shop, key: int) -> dict[str, Any]:
    """The pair in the list, which must agree with the pair on its own page."""
    (listed,) = [row for row in send(shop, "GET", "/approvals") if row["id"] == key]
    assert send(shop, "GET", f"/approvals/{key}")["pair"] == listed
    return dict(listed)


def typed(car: Car) -> dict[str, str]:
    """The fields as the AI sends them: always strings, empty if unknown."""
    return {key: "" if value is None else str(value) for key, value in car.items()}


def job(car: Car, **values: str | bool) -> Call:
    return "set_job", {"work": WORK, "customer": "", "new_quote": False} | typed(car) | values


def find(shop: Shop, car: Car) -> dict[str, tuple[bool, str]]:
    """What the AI is told about each past job, in the order it gets them."""
    seen: list[dict[str, Any]] = []
    look: Call = ("find_past_jobs", {"work": WORK} | typed(car))
    shop.say(WORK, [look], noting(seen, "Which truck is it?"))
    assert "jobs" in seen[0], seen[0]
    return {row["job"]: (row["same_vehicle"], row["differs"]) for row in seen[0]["jobs"]}


def shown(reply: str) -> str:
    """The vehicle at the top of the quote in the chat."""
    assert START in reply, reply
    return reply.split(START)[1].splitlines()[0].split(" · ")[1]


def newest(shop: Shop) -> dict[str, Any]:
    """The latest quote, as the workspace opens it."""
    listed = send(shop, "GET", "/estimates")[0]
    opened = send(shop, "GET", f"/estimates/{listed['id']}")
    assert listed["vehicle"] == opened["document"]["vehicle"]
    return dict(opened)


# --- The chat ----------------------------------------------------------------------------


def test_a_2014_is_not_a_2016_and_a_plain_label_is_found(shop: Shop) -> None:
    """L4. A hyphen hid the year in one label, and the other names no vehicle at all."""
    past(shop, "A", "Invoice_1042", TRUCK)
    past(shop, "B", "2-front-brakes-2014-f150-invoice", OLDER)
    found = find(shop, TRUCK)
    assert found == {
        "Invoice_1042": (True, ""),
        "2-front-brakes-2014-f150-invoice": (False, "2014, not 2016"),
    }
    assert next(iter(found)) == "Invoice_1042", "the same vehicle comes first"


def test_the_year_of_a_past_job_is_no_guess(shop: Shop) -> None:
    """The label has no year, so only the four fields can vouch for it."""
    past(shop, "A", "Invoice_1042", OLDER)
    look: Call = ("find_past_jobs", {**typed(TRUCK), "work": "Front brakes"})
    reply = shop.say("Front brakes, 2016 F-150", [look], "The job on record was a 2014 F-150.")
    assert "The job on record was a 2014 F-150." in reply, "no mark, and nothing left out"


def test_an_engine_word_in_the_work_still_finds_the_job(shop: Shop) -> None:
    """ "Replace the turbo" on a car whose engine box says "2.0 turbo"."""
    car = {"year": 2015, "make": "Ford", "model": "Focus", "engine": "2.0 turbo"}
    past(shop, "A", "Turbo replacement", car)
    seen: list[dict[str, Any]] = []
    look: Call = ("find_past_jobs", {"work": "Replace the turbo"} | typed(car))
    shop.say("Replace the turbo", [look], noting(seen, "One moment."))
    assert [row["job"] for row in seen[0]["jobs"]] == ["Turbo replacement"]


def test_hours_name_the_vehicle_of_the_past_job(shop: Shop) -> None:
    """Its own vehicle beside them, and below the quote what differs from the quote's now."""
    vin = OLDER | {"engine": "5.0L " + "1" * 17}
    for name, car, vehicle in (
        ("Job A", TRUCK, "2016 Ford F-150 5.0L"),
        ("Job B", OLDER, "2014 Ford F-150 5.0L"),
        ("Job C", vin, r"2014 Ford F-150 5.0L \[removed\]"),
        ("Job D", None, None),  # a job without a vehicle lends no hours
    ):
        key = past(shop, name[-1], name, car)
        line = chat.new("labour", "Replace front brakes", "")
        started = [job(TRUCK, new_quote=True), chat.add(line)]
        reply = shop.say("Brakes, 2016 F-150 5.0L", started, "Ok.")
        assert (f"| Suggested from {name} ({vehicle}) |" in reply) is (vehicle is not None)
        assert ("**needs the hours**" in reply) is (vehicle is None)
        assert ("2014, not 2016" in reply) is (car not in (TRUCK, None))
        assert "1" * 17 not in reply
        decide(shop.client, key, "reject")


def test_only_hours_that_the_ai_was_shown_are_on_record(shop: Shop) -> None:
    for ref in "ABC":
        past(shop, ref, f"Job {ref}", TRUCK)
    past(shop, "D", "Job D", OLDER, hours="7")
    look: Call = ("find_past_jobs", {"work": WORK} | typed(TRUCK))
    reply = shop.say(WORK, [look], "One job took 2.5 hours and one 7 hours.")
    assert "2.5 hours" in reply
    assert "7 hours" not in reply, "it only saw the three closest jobs"


def test_a_label_is_never_read_as_a_vehicle(shop: Shop) -> None:
    past(shop, "A", "2016 Ford F-150 5.0L front brakes")
    past(shop, "B", "2016 Ford F-150 5.0L brakes", OLDER)
    past(shop, "C", "Four empty boxes", BLANK)
    assert find(shop, TRUCK) == {
        "2016 Ford F-150 5.0L front brakes": NOT_ENTERED,
        "2016 Ford F-150 5.0L brakes": (False, "2014, not 2016"),
        "Four empty boxes": NOT_ENTERED,
    }
    # The work still finds them when the vehicle in the chat is unknown.
    assert [same for same, _ in find(shop, BLANK).values()] == [False] * 3


def test_the_tools_ask_for_the_fields() -> None:
    for name in ("set_job", "find_past_jobs"):
        fields = SCHEMAS[name]["input_schema"]["properties"]
        assert "vehicle" not in fields
        assert {fields[key]["type"] for key in TRUCK} == {"string"}


def test_the_quote_shows_the_vehicle_and_a_corrected_year(shop: Shop) -> None:
    for car, vehicle in (
        (MUSTANG, "2015 Ford Mustang GT 5.0L"),
        (MUSTANG | {"year": 2014}, "2014 Ford Mustang GT 5.0L"),
    ):
        assert shown(shop.say(f"It is a {car['year']}", [job(car)], "Done.")) == vehicle
        document = newest(shop)["document"]
        assert (document["vehicle"], document["car"]) == (vehicle, car)
    assert len(send(shop, "GET", "/estimates")) == 1


def test_a_year_or_engine_that_the_owner_never_gave_is_pointed_out(shop: Shop) -> None:
    said = "Front brakes on an F-150"
    quote = shop.say(said, [job(TRUCK)], "Started.")
    assert "**Check the year (2016) and the engine (5.0).** You did not give them." in quote
    quote = shop.say("It's a 2016", [("show_quote", {})], "Here.")
    assert "**Check the engine (5.0).** You did not give it." in quote
    quote = shop.say("yes, the 5.0", [("show_quote", {})], "Here.")
    assert "You did not give" not in quote


@pytest.mark.parametrize(
    ("said", "year", "asked"),
    [
        ("Brakes on a 16 F-150", 2016, False),
        ("Brakes on an 08 F-150", 2008, False),
        ("Brakes on a '10 F-150", 2010, False),
        ("2 rotors on an F-150", 2002, True),
        ("10 hours on an F-150", 2010, True),
    ],
)
def test_a_short_year_counts_as_given(shop: Shop, said: str, year: int, asked: bool) -> None:
    quote = shop.say(said, [job(TRUCK | {"year": year})], "Started.")
    assert ("the year" in quote) == asked


def test_a_size_in_whole_liters_is_pointed_out_too(shop: Shop) -> None:
    quote = shop.say("Brakes on a 2016 F-150", [job(TRUCK | {"engine": "5L"})], "Started.")
    assert "**Check the engine (5.0).**" in quote


@pytest.mark.parametrize(
    "extra", [{"model": "F-150 " + "1" * 17}, {"engine": "-".join(["555", "010", "4477"])}]
)
def test_a_vin_or_a_phone_number_is_no_vehicle(shop: Shop, extra: Car) -> None:
    seen: list[dict[str, Any]] = []
    shop.say("Brakes on a 2016 F-150", [job(TRUCK | extra)], noting(seen, "Which truck?"))
    assert "year, make, model" in seen[0]["error"]
    assert send(shop, "GET", "/estimates") == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"year": "15"}, "year"),
        ({"year": "about 2015"}, "year"),
        ({"vehicle": "2015 Ford Mustang GT"}, "vehicle"),
        ({"engine": "5.0L, $900"}, "out of names"),
        (typed(BLANK), ""),
    ],
)
def test_the_ai_is_told_what_is_wrong_with_a_vehicle(
    shop: Shop, change: dict[str, str], problem: str
) -> None:
    before = shown(shop.say(WORK, [job(MUSTANG)], "Started."))
    seen: list[dict[str, Any]] = []
    assert START not in shop.say("Hm", [job(MUSTANG, **change)], noting(seen, "Which one?"))
    assert problem in seen[0]["error"]
    assert shown(shop.say("Show it", [("show_quote", {})], "Here.")) == before


# --- The workspace -----------------------------------------------------------------------


def test_a_vehicle_typed_over_never_leaves_the_old_fields(shop: Shop) -> None:
    assert shown(shop.say(WORK, [job(OLDER)], "Started."))
    opened = newest(shop)
    path, document = f"/estimates/{opened['id']}", opened["document"] | {"notes": "Call first"}
    opened = send(shop, "PUT", path, {"generation": opened["generation"], "document": document})
    assert opened["document"]["car"] == OLDER, "another change leaves the vehicle alone"

    changed = document | {"vehicle": "2016 Ford F-150 5.0L"}
    draft = {"generation": opened["generation"], "document": changed}
    copy = send(shop, "POST", "/estimates", changed)
    for saved in (send(shop, "PUT", path, draft), send(shop, "GET", path), copy):
        assert saved["document"]["vehicle"] == "2016 Ford F-150 5.0L"
        assert "car" not in saved["document"]
    send(shop, "POST", "/estimates", document | {"car": OLDER | {"vin": "x"}}, status=422)


def test_the_workspace_compares_the_fields_and_not_the_labels(shop: Shop) -> None:
    same = past(shop, "A", "Invoice_1042", TRUCK)
    past(shop, "B", "2016 Ford F-150 5.0L front brakes", OLDER)
    past(shop, "C", "2016 Ford F-150 5.0L brakes")
    query = {"query": f"2016 Ford F-150 5.0L {WORK}", "scope": WORK, "car": TRUCK}
    assert [row["id"] for row in send(shop, "POST", "/checks", query)] == [same]
    assert shown(shop.say(WORK, [job(TRUCK)], "Started."))
    opened = newest(shop)
    question = {"generation": opened["generation"], "message": WORK}
    answer = send(shop, "POST", f"/estimates/{opened['id']}/conversation", question)
    assert [row["id"] for row in answer["comparisons"]] == [same]


def test_the_vehicle_of_an_approved_job_can_be_entered_and_corrected(shop: Shop) -> None:
    key = past(shop, "A", "Invoice_1042")
    before = pair(shop, key)
    assert (before["status"], before["car"]) == ("approved", None)
    for car, told in ((TRUCK, (True, "")), (OLDER, (False, "2014, not 2016"))):
        send(shop, "PUT", f"/pairs/{key}/car", car)
        # A later version may save more fields. The browser gets back only what it can send.
        with Quote(shop).database() as db:
            db.execute(text("""UPDATE reconciliations SET car = car || '{"later": 1}'"""))
        assert pair(shop, key) == before | {"car": car}, "still approved, same version"
        assert find(shop, TRUCK) == {"Invoice_1042": told}


def test_a_changed_vehicle_leaves_a_trace(shop: Shop) -> None:
    key = past(shop, "A", "Invoice_1042", OLDER)
    for _ in range(2):  # the second time nothing changes
        send(shop, "PUT", f"/pairs/{key}/car", TRUCK)
    engine = create_engine(shop.database)
    with engine.connect() as db:
        kept = db.execute(text("SELECT data FROM assistant_events WHERE kind = 'pair_vehicle'"))
        (data,) = kept.scalars()
    engine.dispose()
    assert (data["pair"], data["before"], data["after"]) == (key, OLDER, TRUCK)


def test_correcting_the_rows_keeps_the_vehicle(shop: Shop) -> None:
    key = past(shop, "A", "Invoice_1042", TRUCK, approve=False)
    review = confirmation("Invoice_1042", reviewed("Q-A", ROWS), ROWS, "I-A")
    body = {"confirmation": review, "categories": KINDS}
    send(shop, "PUT", f"/pairs/{key}", body | {"version": 0})
    assert pair(shop, key)["car"] == TRUCK
    send(shop, "PUT", f"/pairs/{key}", body | {"version": 1, "car": OLDER})
    assert pair(shop, key)["car"] == OLDER


def test_only_an_administrator_enters_the_vehicle(shop: Shop) -> None:
    key = past(shop, "A", "Invoice_1042")
    send(shop, "PUT", "/pairs/999/car", TRUCK, status=404)
    login(shop.client, OWNER)
    send(shop, "PUT", f"/pairs/{key}/car", TRUCK, status=403)
    assert pair(shop, key)["car"] is None
    shop.client.cookies.clear()
    send(shop, "PUT", f"/pairs/{key}/car", TRUCK, status=401)


@pytest.mark.parametrize(
    "nonsense",
    [
        {"year": 15},
        {"year": 2099},
        {"model": "x" * 200},
        # Each may fit alone, but together they are longer than the vehicle on a quote.
        {"make": "x" * 60, "model": "x" * 60, "engine": "x" * 60},
        {"vin": "x"},
    ],
)
def test_nonsense_is_refused(shop: Shop, nonsense: Car) -> None:
    key = past(shop, "A", "Invoice_1042", TRUCK)
    send(shop, "PUT", f"/pairs/{key}/car", TRUCK | nonsense, status=422)
    assert pair(shop, key)["car"] == TRUCK


def test_a_job_from_our_own_quote_takes_its_vehicle(shop: Shop) -> None:
    """Unless the owner types another one beside the invoice."""
    for number, (entered, kept) in enumerate(((BLANK, TRUCK), (OLDER, OLDER)), 1):
        quote = JOB | {"vehicle": "2016 Ford F-150 5.0L", "car": TRUCK}
        key = send(shop, "POST", "/estimates", quote)["id"]
        send(shop, "POST", f"/estimates/{key}/export", {"generation": 1})
        bill = {"estimate_id": key, "revision": 1}
        bill["invoice"] = sample_pdf("Invoice", f"I-{number}", "45.00")
        estimate = send(shop, "POST", "/pairs", bill)["estimate"]
        review = confirmation("Clutch", estimate, ROWS, f"I-{number}")
        saved = send(shop, "POST", "/pairs", bill | {"confirmation": review, "car": entered})
        assert pair(shop, saved["id"])["car"] == kept


def test_four_empty_boxes_take_the_vehicle_away(shop: Shop) -> None:
    key = past(shop, "A", "Invoice_1042", TRUCK)
    send(shop, "PUT", f"/pairs/{key}/car", typed(BLANK))
    assert pair(shop, key)["car"] is None
    assert find(shop, TRUCK) == {"Invoice_1042": NOT_ENTERED}


def test_the_closest_vehicle_comes_first(shop: Shop) -> None:
    """The AI gets three jobs at most. Newer ones on other vehicles don't push out a 2014."""
    past(shop, "A", "Invoice_1", OLDER)
    for number in "234":
        past(shop, number, f"Invoice_{number}", MUSTANG)
    assert next(iter(find(shop, TRUCK))) == "Invoice_1"


def test_research_compares_the_fields_and_never_sends_them(shop: Shop) -> None:
    same = past(shop, "A", "Invoice_1042", TRUCK)
    past(shop, "B", "Invoice_1043", OLDER)
    question = {"vehicle": "Ford truck", "brief": WORK, "car": TRUCK}
    shop.script.steps = ['{"items": [], "answer": "Check the pads."}']
    answer = send(shop, "POST", "/suggest", question)
    assert [row["id"] for row in answer["comparisons"]] == [same]
    (sent,) = shop.script.requests[-1].messages
    assert json.loads(sent["content"]) == {"vehicle": "Ford truck", "brief": WORK}


# --- A past job without a vehicle --------------------------------------------------------
# Three jobs were saved with empty boxes without a word, and nothing could be taken from them.


def without_vehicle(shop: Shop) -> list[int]:
    """The approved jobs that the review list and Job history point out."""
    return list(send(shop, "GET", "/without-vehicle"))


def test_approved_jobs_without_make_and_model_are_listed(shop: Shop) -> None:
    assert without_vehicle(shop) == []
    cars = [
        None,
        BLANK | {"make": "Ford"},
        BLANK | {"model": "F-150"},
        BLANK | {"year": 2016, "engine": "5.0L"},
        BLANK | {"make": "Ford", "model": "F-150"},  # year and engine may be left out
        TRUCK,
    ]
    keys = [past(shop, ref, f"Job {ref}", car) for ref, car in zip("ABCDEF", cars, strict=True)]
    past(shop, "G", "Not approved yet", approve=False)
    decide(shop.client, past(shop, "H", "Withdrawn"), "reject")
    assert without_vehicle(shop) == keys[:4][::-1], "approved ones only, newest first"


def test_adding_the_vehicle_takes_a_job_off_the_list_and_keeps_the_approval(shop: Shop) -> None:
    key = past(shop, "A", "Invoice_1042")
    before = pair(shop, key)
    assert without_vehicle(shop) == [key]
    send(shop, "PUT", f"/pairs/{key}/car", TRUCK)
    assert without_vehicle(shop) == []
    assert pair(shop, key) == before | {"car": TRUCK}


def test_jobs_older_than_the_first_page_are_listed_too(shop: Shop) -> None:
    """The review list shows 25 at a time and Job history 50. The count is of all of them."""
    first = past(shop, "A", "Invoice_1042")
    copies = text(
        "INSERT INTO reconciliations SELECT (jsonb_populate_record(r, jsonb_build_object("
        "'id', r.id + n, 'invoice_hash', 'i' || n, 'estimate_hash', 'e' || n, "
        "'invoice_ref', 'ref' || n, 'approved_chain', 'import:' || n))).* "
        "FROM reconciliations r, generate_series(1, 60) n"
    )
    engine = create_engine(shop.database)
    with engine.begin() as db:
        db.execute(copies)
    engine.dispose()
    assert without_vehicle(shop) == list(range(first + 60, first - 1, -1))


def test_the_owner_sees_which_jobs_miss_a_vehicle_and_no_one_else(shop: Shop) -> None:
    key = past(shop, "A", "Invoice_1042")
    login(shop.client, OWNER)
    assert without_vehicle(shop) == [key]
    shop.client.cookies.clear()
    send(shop, "GET", "/without-vehicle", status=401)


def test_the_preview_of_our_own_quote_brings_its_vehicle(shop: Shop) -> None:
    """The page asks about an empty vehicle, so it must know what the quote will fill in."""
    cars = (TRUCK, None)
    for number, car in enumerate(cars, 1):
        quote = JOB | ({"vehicle": "2016 Ford F-150 5.0L", "car": car} if car else {})
        key = send(shop, "POST", "/estimates", quote)["id"]
        send(shop, "POST", f"/estimates/{key}/export", {"generation": 1})
        bill = {"estimate_id": key, "revision": 1}
        bill["invoice"] = sample_pdf("Invoice", f"I-{number}", "45.00")
        assert send(shop, "POST", "/pairs", bill)["car"] == car
    two_files = {
        "original": sample_pdf("Estimate", "Q-9", "45.00"),
        "invoice": sample_pdf("Invoice", "I-9", "45.00"),
    }
    assert send(shop, "POST", "/pairs", two_files).get("car") is None


# --- The migration -----------------------------------------------------------------------


def contents(shop: Shop) -> tuple[dict[tuple[str, str], bool], dict[str, list[Any]]]:
    """Every column, with whether it may be empty, and every row without its vehicle fields."""
    with Quote(shop).database() as db:
        look = inspect(db)
        tables = sorted(set(look.get_table_names()) - {"alembic_version"})
        columns = {(t, c["name"]): c["nullable"] for t in tables for c in look.get_columns(t)}
        row = "to_jsonb(t) - 'car' #- '{document,car}' #- '{snapshot,document,car}'"
        # The table names come from the schema.
        return columns, {
            t: list(db.scalars(text(f"SELECT {row} FROM {t} t ORDER BY 1")))  # noqa: S608
            for t in tables
        }


def test_the_migration_only_adds_and_works_both_ways(shop: Shop) -> None:
    past(shop, "A", "Invoice_1042", TRUCK)
    assert shown(shop.say(WORK, [job(TRUCK)], "Started."))
    old, waiting = subject(shop.client)  # without the fields: exported, billed, not approved
    migrate.downgrade(shop.database, "0011")
    columns, rows = contents(shop)
    migrate.downgrade(shop.database, "0010")
    before, kept = contents(shop)
    # The new column may be empty, so the version before this one can still save its rows.
    assert before.items() <= columns.items()
    assert dict(columns.items() - before.items()) == {("reconciliations", "car"): True}
    assert kept == rows
    migrate.upgrade(shop.database, "0011")
    assert contents(shop) == (columns, rows)
    migrate.upgrade(shop.database)

    # Everything from before still opens, is listed and found, and can be approved and exported.
    assert [row["car"] for row in send(shop, "GET", "/approvals")] == [None, None]
    decide(shop.client, waiting, "approve_pair")
    (found,) = send(shop, "POST", "/comparisons", {"query": "clutch"})
    assert send(shop, "GET", f"/comparisons/{waiting}")["label"] == found["label"]
    assert send(shop, "GET", f"/templates/{old}/1")
    assert len(send(shop, "GET", "/estimates")) == 2
    opened = send(shop, "GET", f"/estimates/{old}")
    assert opened["document"]["vehicle"] == JOB["vehicle"]
    assert "car" not in opened["document"]
    export = send(shop, "POST", f"/estimates/{old}/export", {"generation": opened["generation"]})
    assert export.startswith(b"%PDF")
