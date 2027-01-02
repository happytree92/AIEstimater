"""Follow one invoice pair through its life and check every place that can reuse it.

Synthetic data only. See docs/adr/0034-confirmed-job-history.md and 0037-invoice-reviews.md.
"""

from typing import Any

from fastapi.testclient import TestClient

from estimator.api.app import create_app
from tests.conftest import make_settings
from tests.integration.test_workspace import ADMIN, API, DOC, LINE, OWNER, login, sample_pdf

VEHICLE = "Demo Orion"
FIELDS = {"year": None, "make": "Demo", "model": "Orion", "engine": ""}
SCOPE = "Replace clutch"
FEE = "Clutch disposal charge"
UNRELATED = "Wiper blades"
KIT = LINE | {"description": "Clutch kit", "code": ""}
FITTING = {
    "line_id": "two",
    "kind": "labour",
    "description": "Fit clutch",
    "quantity": "5",
    "hours_confirmed": True,
    "taxable": True,
}
JOB: dict[str, Any] = DOC | {
    "vehicle": VEHICLE,
    "brief": SCOPE,
    "hourly_rate": "80",
    "lines": [KIT, FITTING],
}
KNOWN = JOB | {"car": FIELDS}  # the same job with the vehicle as fields
KINDS = ["part", "hours", "part", "fee", "service"]

type Row = tuple[str, str]


def billed(hours: str, addition: str) -> list[Row]:
    """The quoted work, then an addition, a fee and an unrelated service."""
    names = ["Clutch kit", "Fit clutch", addition, FEE, UNRELATED]
    return [(name, hours if name == "Fit clutch" else "1") for name in names]


def reviewed(ref: str, rows: list[Row]) -> dict[str, Any]:
    total = f"{10 * len(rows)}.00"
    lines = [{"description": d, "quantity": q, "amount": "10.00"} for d, q in rows]
    return {"ref": ref, "total": total, "subtotal": total, "lines": lines}


def confirmation(label: str, estimate: dict[str, Any], rows: list[Row], ref: str) -> dict[str, Any]:
    return {
        "label": label,
        "estimate": estimate,
        "invoice": reviewed(ref, rows),
        "verified": True,
        "note": "Synthetic review",
    }


def imported(
    client: TestClient, ref: str, label: str, quoted: list[str], rows: list[Row], kinds: list[str]
) -> int:
    """An approved pair from two PDFs."""
    body = {
        "original": sample_pdf("Estimate", "Q-" + ref, "45.00"),
        "invoice": sample_pdf("Invoice", "I-" + ref, "45.00"),
        "categories": kinds,
        "confirmation": confirmation(
            label, reviewed("Q-" + ref, [(name, "1") for name in quoted]), rows, "I-" + ref
        ),
        "car": FIELDS,
    }
    saved = client.post(API + "/pairs", json=body)
    saved.raise_for_status()
    decide(client, saved.json()["id"], "approve_pair")
    return int(saved.json()["id"])


def decide(client: TestClient, key: int, action: str) -> None:
    path = f"{API}/approvals/{key}"
    version = client.get(path).json()["pair"]["version"]
    client.put(path, json={"version": version, "action": action}).raise_for_status()


def correction(client: TestClient, key: int, rows: list[Row]) -> dict[str, Any]:
    current = client.get(f"{API}/approvals/{key}").json()
    review = current["review"]
    return {
        "version": current["pair"]["version"],
        "confirmation": confirmation(
            review["label"], review["estimate"], rows, review["invoice"]["ref"]
        ),
        "categories": KINDS,
    }


def subject(client: TestClient) -> tuple[int, int]:
    """An exported job paired with its invoice. Left pending. Returns the job and pair IDs."""
    job = client.post(API + "/estimates", json=JOB).json()["id"]
    client.post(f"{API}/estimates/{job}/export", json={"generation": 1}).raise_for_status()
    body = {"estimate_id": job, "revision": 1, "invoice": sample_pdf("Invoice", "I-S", "45.00")}
    estimate = client.post(API + "/pairs", json=body).json()["estimate"]
    review = confirmation(VEHICLE + " clutch", estimate, billed("4", "Clutch fork"), "I-S")
    saved = client.post(API + "/pairs", json=body | {"confirmation": review, "categories": KINDS})
    saved.raise_for_status()
    return job, int(saved.json()["id"])


def consumers(client: TestClient, job: int, key: int) -> dict[str, Any]:
    """What each reader of history returns for the pair under test."""

    def post(path: str, body: dict[str, Any]) -> Any:
        response = client.post(API + path, json=body)
        response.raise_for_status()
        return response.json()

    def found(rows: list[dict[str, Any]]) -> list[tuple[int, list[str]]]:
        # UNRELATED sits on a matching job's invoice. The checks offer it as a question, so it
        # is left out here, not asserted.
        return [
            (row["edition"], [text for text in row["unmatched"] if text != UNRELATED])
            for row in rows
            if row["id"] == key
        ]

    query = {"query": f"{VEHICLE} {SCOPE}", "scope": SCOPE, "car": FIELDS}
    checks = post("/checks", query)
    assert FEE not in str(checks)
    # The same vehicle with different work is never a similar job.
    assert "wiper" not in str([row["label"] for row in checks]).lower()
    detail = client.get(f"{API}/comparisons/{key}")
    units = client.get(f"{API}/comparisons/{key}/hours")
    counts = post("/history-check", {})
    return {
        "search": [r["edition"] for r in post("/comparisons", {"query": SCOPE}) if r["id"] == key],
        "detail": detail.json()["invoice"]["lines"][2]["description"] if detail.is_success else 404,
        "hours": units.json()["rows"] if units.is_success else 404,
        "checks": found(checks),
        "templates": [t["revision"] for t in post("/templates", {}) if t["estimate_id"] == job],
        "template": client.get(f"{API}/templates/{job}/1").status_code,
        "evaluated": (counts["sample"], counts["matched"]),
    }


def visible(edition: int, addition: str, matched: int) -> dict[str, Any]:
    match = [(edition, [addition])]
    return {
        "search": [edition],
        "detail": addition,
        "hours": [1],
        "checks": match,
        "templates": [1],
        "template": 200,
        "evaluated": (3, matched),
    }


HIDDEN: dict[str, Any] = {
    "search": [],
    "detail": 404,
    "hours": 404,
    "checks": [],
    "templates": [],
    "template": 404,
    "evaluated": (2, 0),
}


def test_every_consumer_follows_the_approval(fresh_db: str) -> None:
    settings = make_settings(database_url=fresh_db, workspace_password=OWNER, admin_password=ADMIN)
    with TestClient(create_app(settings)) as client:
        login(client, ADMIN)
        quoted = ["Clutch kit", "Fit clutch"]
        # A second independent job.
        imported(client, "PEER", VEHICLE + " clutch", quoted, billed("8", "Clutch fork"), KINDS)
        extra = [("Wiper motor", "1"), ("Wiper arm", "1")]
        label = VEHICLE + " wiper repair"
        imported(client, "OTHER", label, ["Wiper motor"], extra, ["part"] * 2)
        job, key = subject(client)
        client.put(f"{API}/pairs/{key}/car", json=FIELDS).raise_for_status()
        draft = client.post(API + "/estimates", json=KNOWN).json()["id"]

        def refused(source: dict[str, Any]) -> None:
            """Neither a new nor an open draft takes stale evidence. The draft is unchanged."""
            path = f"{API}/estimates/{draft}"
            before = client.get(path).json()
            count = len(client.get(API + "/estimates").json())
            body = source | {"document": JOB}
            assert client.put(path, json=body | {"generation": 1}).status_code == 409
            create = client.post(API + "/from-history", json=body | {"generation": 0})
            assert create.status_code == 409
            assert client.get(path).json() == before
            assert len(client.get(API + "/estimates").json()) == count

        def state() -> dict[str, Any]:
            return consumers(client, job, key)

        first = {"pairs": [{"id": key, "edition": 0}]}
        template = {"template": {"estimate_id": job, "revision": 1}}

        assert state() == HIDDEN  # pending
        refused(first)
        refused(template)
        decide(client, key, "reject")
        assert state() == HIDDEN
        refused(first)
        decide(client, key, "approve_pair")
        # The peer and this job each anticipate the other's extra fork.
        assert state() == visible(0, "Clutch fork", matched=4)
        client.post(
            API + "/from-history", json=first | template | {"generation": 0, "document": JOB}
        ).raise_for_status()

        decide(client, key, "reject")  # withdrawn
        assert state() == HIDDEN
        refused(first)
        refused(template)
        change = correction(client, key, billed("6", "Clutch cable"))
        client.put(f"{API}/pairs/{key}", json=change).raise_for_status()
        assert state() == HIDDEN  # corrected, not approved again
        edition = client.get(f"{API}/approvals/{key}").json()["pair"]["version"]
        fresh = {"pairs": [{"id": key, "edition": edition}]}
        refused(fresh)

        decide(client, key, "approve_pair")
        # One entry per consumer, all from the new edition.
        assert state() == visible(edition, "Clutch cable", matched=2)
        refused(first)
        refused({"pairs": [key]})  # a bare ID means the original edition
        refused({"pairs": first["pairs"] + fresh["pairs"]})
        for path, method, generation in (
            ("/from-history", "POST", 0),
            (f"/estimates/{draft}", "PUT", 1),
        ):
            body = fresh | template | {"generation": generation, "document": JOB}
            client.request(method, API + path, json=body).raise_for_status()
