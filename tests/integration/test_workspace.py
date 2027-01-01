"""Exercise the complete private draft/export contract with a temporary PostgreSQL database."""

from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import Connection, create_engine, select, update
from sqlalchemy.orm import Session

from estimator.api.app import create_app
from estimator.db import migrate
from estimator.db.models import Export, Reconciliation, Shop
from estimator.workspace.assistant import PASTED
from estimator.workspace.history import exported
from tests.conftest import make_app, make_settings

ADMIN = "test-admin-" + "z" * 20
OWNER = "test-owner-" + "y" * 20
API = "/workspace/api"
LINE: dict[str, Any] = {
    "line_id": "one",
    "kind": "part",
    "description": "Test kit",
    "code": "DEMO-1",
    "quantity": "2",
    "unit_cost": "23.22",
    "unit_price": "50",
    "taxable": True,
}
DOC: dict[str, Any] = {
    "customer": "Demo & Son",
    "address": "Example",
    "tax_percent": "5",
    "vehicle": "Demo coupe",
    "lines": [LINE],
}


@pytest.fixture
def app(fresh_db: str) -> TestClient:
    return TestClient(
        create_app(
            make_settings(database_url=fresh_db, workspace_password=OWNER, admin_password=ADMIN)
        )
    )


def login(client: TestClient, password: str = OWNER) -> None:
    assert client.post(API + "/login", json={"password": password}).status_code == 200


def test_workspace_opt_in_and_admin(app: TestClient) -> None:
    disabled = TestClient(make_app())
    assert disabled.get("/workspace/").status_code == 404
    assert disabled.get("/").status_code == 404
    with app as client:
        assert client.get(API + "/start").status_code == 401
        assert client.post(API + "/login", json={"password": "unknown"}).status_code == 401
        login(client)
        assert client.get(API + "/start").json()["admin"] is False
        assert client.put(API + "/settings", json={}).status_code == 403
        login(client, ADMIN)
        assert (
            client.put(
                API + "/settings", json={"business": "Demo", "guidance": "Internal only"}
            ).status_code
            == 200
        )
        assert client.get(API + "/start").json()["settings"]["guidance"] == "Internal only"
        login(client)
        assert "guidance" not in client.get(API + "/start").json()["settings"]
        client.post(API + "/logout")
        assert client.get(API + "/estimates").status_code == 401


def test_saved_draft_revisions(app: TestClient, fresh_db: str) -> None:
    with app as client:
        login(client)
        assert client.get(API + "/estimates").json() == []
        pending = DOC | {"lines": [LINE | {"quantity": None}]}
        assert client.post(API + "/calculate", json=pending).json() is None
        result = client.post(API + "/estimates", json=pending).json()
        path = f"{API}/estimates/{result['id']}"
        assert client.get(path).json()["document"]["lines"][0]["quantity"] is None
        assert client.post(path + "/export", json={"generation": 1}).status_code == 409
        assert client.put(path, json={"generation": 1, "document": DOC}).json()["generation"] == 2
        assert client.put(path, json={"generation": 1, "document": pending}).status_code == 409
        first = client.post(path + "/export", json={"generation": 2})
        assert first.status_code == 200
        assert client.post(path + "/export", json={"generation": 2}).status_code == 409
        visible = PdfReader(BytesIO(first.content)).pages[0].extract_text()
        for label in ["$105.00", "Demo & Son", "DEMO-1", "$5.00", "Test kit"]:
            assert label in visible
        assert "23.22" not in visible
        assert "unit_cost" not in visible
        assert client.get(API + "/estimates").json()[0]["revision"] == 1
        assert (
            client.put(
                path, json={"generation": 3, "document": DOC | {"tax_percent": "8"}}
            ).status_code
            == 200
        )
        second = client.post(path + "/export", json={"generation": 4})
        assert second.content != first.content
        assert client.get(path + "/revisions/1").content == first.content
        assert client.get(path + "/revisions/2").content == second.content
        history = client.get(path + "/revisions").json()
        assert [record["total"] for record in history] == ["108.00", "105.00"]
        assert client.get(path + "/revisions/3").status_code == 404
        assert client.get(API + "/estimates/99999").status_code == 404
        engine = create_engine(fresh_db)
        with engine.connect() as conn:
            saved = conn.scalar(select(Export.snapshot).where(Export.revision == 1))
            assert saved
            assert saved["document"]["tax_percent"] == "5"
            assert saved["pricing"]["engine_version"] == "manual-4"
        engine.dispose()


def test_an_export_from_an_earlier_engine_keeps_its_version(app: TestClient, fresh_db: str) -> None:
    """It opens, and nothing prices it again: the stored version and amounts stay."""
    engine = create_engine(fresh_db)
    with app as client:
        login(client)
        number = client.post(API + "/estimates", json=DOC).json()["id"]
        path = f"{API}/estimates/{number}"
        original = client.post(path + "/export", json={"generation": 1}).content
        with engine.begin() as conn:
            stored = conn.scalar(select(Export.snapshot))
            assert stored
            # Another total than today's engine would give, to see where it is read from.
            totals = stored["pricing"]["totals"] | {"total": "104.99"}
            pricing = stored["pricing"] | {"engine_version": "manual-3", "totals": totals}
            old = stored | {"pricing": pricing}
            conn.execute(update(Export).values(snapshot=old))

        assert client.get(path).json()["document"]["lines"][0]["unit_price"] == "50"
        assert client.get(path + "/revisions/1").content == original
        assert [row["total"] for row in client.get(path + "/revisions").json()] == ["104.99"]
        copy = client.post(path + "/revisions/1/branch", json={"generation": 2})
        assert copy.status_code == 200
        assert client.post(path + "/export", json={"generation": 2}).status_code == 200

        with Session(engine) as db:
            first, second = db.scalars(select(Export).order_by(Export.revision))
            assert first.snapshot == old
            assert exported(first)["total"] == "104.99"
            assert second.snapshot["pricing"]["engine_version"] == "manual-4"
            assert second.snapshot["pricing"]["totals"]["total"] == "105.00"
    engine.dispose()


def test_incomplete_and_conflicting_inputs(app: TestClient) -> None:
    with app as client:
        login(client)
        for extra in (
            {"description": ""},
            {"unit_price": None},
            {"kind": "labour", "unit_price": None, "unit_cost": None},
        ):
            msg = DOC | {"lines": [LINE | extra]}
            response = client.post(API + "/estimates", json=msg)
            assert response.status_code == 200
            path = f"{API}/estimates/{response.json()['id']}/export"
            assert client.post(path, json={"generation": 1}).status_code == 409
        assert (
            client.post(API + "/estimates", json=DOC | {"lines": [LINE, LINE]}).status_code == 400
        )
        assert client.post(API + "/estimates", json=DOC | {"lines": []}).status_code == 200


CSV = (
    "\ufeffQuickBooks Item ID,Item Name,Sales Price,"
    "Purchase Cost,Taxable,SKU,Description,Category\r\n"
)
ROW = '001,SIM-103,3.50,2.50,Yes,,"Hose, by the foot",Testing\r\n'


def test_import_is_idempotent_and_private(app: TestClient) -> None:
    with app as client:
        login(client)
        body: dict[str, Any] = {"content": CSV + ROW + ",,,,,,,TOTAL (1 item)\r\n"}
        assert client.post(API + "/inventory", json=body).status_code == 403
        login(client, ADMIN)
        assert client.post(API + "/inventory", json=body).json()["new"] == 1
        assert client.get(API + "/start").json()["parts"] == 0
        body["confirm"] = True
        assert client.post(API + "/inventory", json=body).json()["new"] == 1
        assert client.post(API + "/inventory", json=body).json()["unchanged"] == 1
        body["content"] = CSV + ROW.replace("3.50", "4.50")
        assert client.post(API + "/inventory", json=body).json()["updated"] == 1
        login(client)
        for query in ("sim103", "SIM-103", "hose", "103 foot"):
            item = client.post(API + "/parts", json={"query": query}).json()[0]
            assert (item["external_id"], item["unit"], item["price"]) == ("001", "ft", "4.50")
        login(client, ADMIN)
        for content in (
            "invalid",
            CSV,
            CSV + ROW + ROW,
            CSV + ROW.replace("Yes", "maybe"),
            CSV + ROW.replace("3.50", "x"),
        ):
            assert (
                client.post(
                    API + "/inventory", json={"content": content, "confirm": True}
                ).status_code
                == 400
            )
        assert client.get(API + "/start").json()["parts"] == 1


def test_draft_suggestions_are_private_and_unpriced_by_model(fresh_db: str) -> None:
    from estimator.api.services import build_services
    from tests.conftest import FakeLlm, MemoryRecorder, final

    settings = make_settings(database_url=fresh_db, workspace_password=OWNER, admin_password=ADMIN)
    services = build_services(settings)
    llm = FakeLlm(
        [
            '{"items":[{"kind":"part","description":"Hose","code":"SIM-103"},'
            '{"kind":"labour","description":"Fit hose"}]}',
            final(),
        ]
    )
    services.llm = llm
    recorder = MemoryRecorder()
    services.recorder = recorder
    request = {"vehicle": "Example coupe", "brief": "Fit new hose"}
    with TestClient(create_app(settings, services)) as client:
        login(client, ADMIN)
        client.post(API + "/inventory", json={"content": CSV + ROW, "confirm": True})
        client.post(API + "/estimates", json=DOC)
        login(client)
        response = client.post(API + "/suggest", json=request)
        assert response.status_code == 200
        first, second = response.json()["items"]
        assert first["unit_price"] == "3.50"
        assert first["catalogue_id"] == "001"
        assert "unit_price" not in second
        assert len(client.get(API + "/estimates").json()) == 1
        assert recorder.calls[0].input_tokens == 11
        assert "brief" not in recorder.calls[0].request
        assert recorder.calls[0].request_id == response.headers["x-request-id"]
        assert recorder.calls[0].stop_reason == "end_turn"
        params = llm.requests[0].provider_params()
        assert params["tools"][0]["max_uses"] == 3
        assert params["output_config"] == {"effort": "medium"}
        assert DOC["customer"] not in str(params)
        assert LINE["unit_cost"] not in str(params)
        private = request | {"brief": "test@example.com"}
        assert client.post(API + "/suggest", json=private).status_code == 400
        named = request | {"brief": "Fit new hose for Mike Jones"}
        assert client.post(API + "/suggest", json=named).status_code == 400
        for pasted in PASTED_CARTS:
            for part in ("brief", "vehicle"):
                if len(pasted) < 100 or part == "brief":
                    said = client.post(API + "/suggest", json=request | {part: pasted})
                    assert (said.status_code, said.json()["detail"]) == (400, PASTED)
        assert len(llm.requests) == 1
        login(client, ADMIN)
        duplicate = ROW.replace("001,", "002,")
        client.post(API + "/inventory", json={"content": CSV + duplicate, "confirm": True})
        login(client)
        candidate = client.post(API + "/suggest", json=request).json()["items"][0]
        assert "Multiple inventory records" in candidate["concern"]
        assert "unit_price" not in candidate
        for output in (
            '{"items":[{"kind":"part","description":"test","unit_price":"500"}]}',
            '{"items":[{"kind":"part","description":"test $125"}]}',
            '{"items":[{"kind":"part","description":"Install 4 clamps"}]}',
            '{"items":[{"kind":"labour","description":"Allow two hours"}]}',
            '{"items":[{"kind":"part","description":"Hose","code":"4"}]}',
            '{"items":[{"kind":"part","description":"Hose"}],"questions":["Allow ½ hour?"]}',
            '{"items":[{"kind":"part","description":"Test","code":"4hrs"}]}',
            '{"items":[],"answer":"Allow 5 L of oil"}',
            '{"items":[],"answer":"Price USD 2024 model"}',
            '{"items":[],"answer":"Allow 3.5L"}',
            '{"items":[],"answer":"Use 5.0L engine oil"}',
            '{"items":[],"answer":"Add 5.0L engine coolant"}',
            '{"items":[],"questions":["Use 5.0L engine coolant?"]}',
            '{"items":[{"kind":"material","description":"Add 5.0L engine coolant"}]}',
            "not JSON",
        ):
            llm.script = [output, final()]
            assert client.post(API + "/suggest", json=request).status_code == 502
            assert recorder.calls[-1].error_type
        assert recorder.calls[-1].error_type == "invalid_json"
        assert recorder.calls[-1].output_tokens == 7


def test_root_serves_login_without_redirect(app: TestClient) -> None:
    with app as client:
        root = client.get("/", follow_redirects=False)
        assert root.status_code == 200
        assert root.headers["cache-control"] == "no-store"
        assert root.content == client.get("/workspace/").content
        assert '<base href="/workspace/"' in root.text
        assert 'id="login"' in root.text
        probe = client.head("/", follow_redirects=False)
        assert probe.status_code == 200
        assert not probe.content
        assert client.get(API + "/start").status_code == 401
        assert client.get("/readyz").status_code == 200


def test_workspace_pages_and_multipage_export(app: TestClient) -> None:
    with app as client:
        assert client.get("/workspace/").status_code == 200
        assert client.get("/workspace/static/app.js").status_code == 200
        login(client)
        response = client.post(API + "/calculate", json=DOC | {"tax_percent": "never-echo"})
        assert response.status_code == 422
        assert "never-echo" not in response.text
        lines = [LINE | {"line_id": str(i), "description": f"Synthetic row {i}"} for i in range(75)]
        result = client.post(
            API + "/estimates", json=DOC | {"lines": lines, "brief": "Internal only"}
        ).json()
        pdf = client.post(f"{API}/estimates/{result['id']}/export", json={"generation": 1})
        pages = PdfReader(BytesIO(pdf.content)).pages
        assert len(pages) > 1
        text = " ".join(page.extract_text() for page in pages)
        assert "Internal only" not in text
        assert "Synthetic row 74" in text
        assert "$7,875.00" in text


def sample_pdf(kind: str, ref: str, total: str) -> str:
    import base64

    from reportlab.pdfgen.canvas import Canvas

    buffer = BytesIO()
    pdf = Canvas(buffer)
    for n, line in enumerate(
        [
            f"{kind} no.: {ref}",
            "1. Synthetic hose 2 $20.00 $40.00",
            "2. Test fitting 1 $5.00 $5.00",
            "Subtotal $45.00",
            f"Total ${total}",
            "Balance due $0.00",
        ]
    ):
        pdf.drawString(55, 760 - n * 25, line)
    pdf.save()
    return base64.b64encode(buffer.getvalue()).decode()


def checked(preview: dict[str, Any], label: str, note: str = "") -> dict[str, Any]:
    """What the page sends after a preview: the documents, and the kinds of the rows beside them."""
    documents = {kind: preview[kind] for kind in ("estimate", "invoice")}
    review = documents | {"label": label, "verified": True, "note": note}
    return {"confirmation": review, "categories": preview["categories"]}


def without_kinds(db: Connection, key: int) -> None:
    """The first versions approved pairs with no kinds. Their hours are marked by hand."""
    plain = Reconciliation.review.op("-")("categories")
    db.execute(update(Reconciliation).where(Reconciliation.id == key).values(review=plain))


def approve(client: TestClient, key: int) -> None:
    client.put(
        f"{API}/approvals/{key}", json={"version": 0, "action": "approve_pair"}
    ).raise_for_status()


def test_pair_local_review_and_duplicate_handling(app: TestClient) -> None:
    pair = {
        "original": sample_pdf("Estimate", "Q-TEST", "47.25"),
        "invoice": sample_pdf("Invoice", "I-TEST", "48.10"),
    }
    path = API + "/pairs"
    with app as client:
        login(client)
        assert client.post(path, json=pair).status_code == 403
        login(client, ADMIN)
        assert client.post(path, json=pair | {"invoice": "broken"}).status_code == 400
        assert client.post(path, json=pair | {"invoice": pair["original"]}).status_code == 400
        assert client.post(path, json=pair | {"revision": 1}).status_code == 422
        preview = client.post(path, json=pair).json()
        assert preview["invoice"]["total"] == "48.10"
        assert len(preview["estimate"]["lines"]) == 2
        assert client.post(API + "/comparisons", json={}).json() == []
        body = pair | checked(preview, "Demo coupe transmission")
        review = body["confirmation"]
        invalid = review | {"invoice": review["invoice"] | {"subtotal": "10.00"}}
        assert client.post(path, json=body | {"confirmation": invalid}).status_code == 422
        review["estimate"]["lines"][0]["description"] = "Synthetic hose assembly"
        assert client.post(path, json=body).status_code == 409
        review["note"] = "Restored wrapped description"
        saved = client.post(path, json=body).json()
        key = saved["id"]
        decision = f"{API}/approvals/{key}"
        detail = f"{API}/comparisons/{key}"
        assert TestClient(client.app).get(decision).status_code == 401
        assert client.get(API + "/approvals").json()[0]["status"] == "pending"
        assert client.get(decision).json()["review"]["label"] == review["label"]
        assert client.post(API + "/comparisons", json={}).json() == []
        assert client.get(detail).status_code == 404
        assert client.get(detail + "/hours").status_code == 404
        assert client.put(detail + "/hours", json={"rows": []}).status_code == 404
        login(client)
        approve(client, key)
        assert client.put(decision, json={"action": "reject", "version": 0}).status_code == 409
        login(client, ADMIN)
        assert saved["variance"] == "0.85"
        assert client.post(path, json=body).status_code == 409
        assert client.post(path, json=pair).status_code == 409
        login(client)
        assert client.post(API + "/comparisons", json={"query": "unrelated"}).json() == []
        results = client.post(API + "/comparisons", json={"query": "Hose"}).json()
        assert len(results) == 1
        assert results[0]["estimate_id"] is None
        checks = client.post(API + "/checks", json={"query": "Demo coupe"}).json()
        assert checks[0]["unmatched"] == ["Synthetic hose"]
        scope = {"query": "Demo coupe gearbox service", "scope": "gearbox service"}
        related = client.post(API + "/checks", json=scope).json()
        assert related[0]["matched_terms"] == ["gearbox"]
        assert related[0]["label"] == "Demo coupe transmission"
        assert client.post(API + "/checks", json={}).json() == []
        assert "note" not in results[0]
        assert client.get(API + "/comparisons/9999").status_code == 404
        record = client.get(API + f"/comparisons/{saved['id']}").json()
        assert record["note"] == review["note"]
        assert preview["invoice"]["check"]  # this layout has no column headings
        assert "check" not in record["invoice"]
        assert "original" not in record
        assert (
            client.put(decision, json={"version": 1, "action": "reject"}).json()["status"]
            == "rejected"
        )
        assert client.get(detail).status_code == 404
        assert client.post(API + "/checks", json=scope).json() == []
        assert client.post(API + "/comparisons", json={}).json() == []
        assert client.get(decision).json()["review"]["note"] == review["note"]


def test_pair_against_frozen_revision(app: TestClient) -> None:
    with app as client:
        login(client, ADMIN)
        doc = client.post(API + "/estimates", json=DOC).json()
        path = API + f"/estimates/{doc['id']}"
        pair = {
            "estimate_id": doc["id"],
            "revision": 1,
            "invoice": sample_pdf("Invoice", "ABC", "45.00"),
        }
        assert client.post(API + "/pairs", json=pair).status_code == 404
        original = client.post(path + "/export", json={"generation": 1}).content
        changed = DOC | {"tax_percent": "10"}
        client.put(path, json={"generation": 2, "document": changed})
        preview = client.post(API + "/pairs", json=pair).json()
        assert preview["estimate"]["total"] == "105.00"
        body = pair | checked(preview, "Test job")
        review = body["confirmation"]
        fake = review | {"estimate": review["estimate"] | {"total": "90.00"}, "note": "Override"}
        assert client.post(API + "/pairs", json=body | {"confirmation": fake}).status_code == 409
        saved = client.post(API + "/pairs", json=body).json()
        approve(client, saved["id"])
        assert saved["variance"] == "-60.00"
        assert client.get(path + "/revisions/1").content == original
        assert client.get(path).json()["document"]["tax_percent"] == "10"
        assert client.post(API + "/comparisons", json={}).json()[0]["revision"] == 1
        client.post(path + "/export", json={"generation": 3}).raise_for_status()
        pair.update(revision=2, invoice=sample_pdf("Invoice", "ABC2", "47.00"))
        preview = client.post(API + "/pairs", json=pair).json()
        second = client.post(API + "/pairs", json=pair | checked(preview, "Revised")).json()

        def decide(key: int, version: int, action: str) -> int:
            return client.put(
                f"{API}/approvals/{key}", json={"version": version, "action": action}
            ).status_code

        assert decide(second["id"], 0, "approve_pair") == 409
        sources = {"pairs": [saved["id"]]}
        assert client.get(f"{API}/templates/{doc['id']}/1").status_code == 200
        selection = {
            "template": {"estimate_id": doc["id"], "revision": 1},
            "pairs": [],
            "document": DOC,
            "generation": 0,
        }
        copy = client.post(API + "/from-history", json=selection).json()
        target = API + f"/estimates/{copy['id']}"
        assert decide(saved["id"], 1, "reject") == 200
        assert client.post(API + "/from-history", json=selection).status_code == 409
        assert client.put(target, json=selection | {"generation": 1}).status_code == 409
        assert client.get(target).json()["generation"] == 1
        assert (
            client.put(path, json=sources | {"generation": 4, "document": DOC}).status_code == 409
        )
        assert client.get(path).json()["generation"] == 4
        assert decide(second["id"], 0, "approve_pair") == 200
        assert client.get(f"{API}/templates/{doc['id']}/1").status_code == 404
        assert client.get(f"{API}/templates/{doc['id']}/2").status_code == 200
        assert [row["revision"] for row in client.post(API + "/templates", json={}).json()] == [2]


def test_fitment_override_private_scoped_and_required_for_conflict(app: TestClient) -> None:
    line = LINE | {"expected_code": "OTHER-CODE", "reference": "Test diagram"}
    decision = {k: line[k] for k in ("code", "description", "reference", "kind", "expected_code")}
    decision.update(vehicle=DOC["vehicle"], concern="", reason="Verified revised component")
    with app as client:
        login(client)
        data = client.post(API + "/estimates", json=DOC | {"lines": [line]}).json()
        path = API + f"/estimates/{data['id']}"
        assert client.post(path + "/export", json={"generation": 1}).status_code == 409
        assert client.get(path + "/revisions").json() == []
        approved = line | {"decision": decision}
        payload = DOC | {"lines": [approved]}
        client.put(path, json={"generation": 1, "document": payload})
        pdf = client.post(path + "/export", json={"generation": 2})
        assert pdf.status_code == 200
        text = PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
        assert "DEMO-1" in text
        for key in ("reason", "expected_code", "reference"):
            assert decision[key] not in text
        changed = payload | {"vehicle": "Other car"}
        client.put(path, json={"generation": 3, "document": changed})
        assert client.post(path + "/export", json={"generation": 4}).status_code == 409
        corrected = DOC | {"lines": [line | {"code": "other-code"}]}
        client.put(path, json={"generation": 4, "document": corrected})
        assert client.post(path + "/export", json={"generation": 5}).status_code == 200


def test_fitment_decision_bound_to_relevant_fields() -> None:
    from estimator.workspace.documents import Entry

    line = LINE | {"concern": "Check mounting", "reference": "Guide"}
    fields = {key: line[key] for key in ("code", "description", "kind", "concern", "reference")}
    decision = fields | {
        "vehicle": "Test vehicle",
        "reason": "Checked on lift",
        "expected_code": "",
    }
    record = Entry.model_validate(line | {"decision": decision})
    assert not record.needs_review("Test vehicle")
    assert not record.model_copy(update={"taxable": False}).needs_review("Test vehicle")
    for key in ("reference", "code", "description", "concern", "expected_code"):
        assert record.model_copy(update={key: "changed"}).needs_review("Test vehicle")
    assert Entry.model_validate(line).needs_review("Test vehicle")


def test_private_technical_pages(app: TestClient) -> None:
    import base64

    from reportlab.pdfgen.canvas import Canvas

    out = BytesIO()
    pdf = Canvas(out)
    pdf.drawString(50, 700, "Example instructions")
    pdf.showPage()
    pdf.drawString(50, 750, "Kit REF-100   includes gasket <demo>")
    pdf.save()
    path = API + "/references"
    payload = {"label": "Parts guide", "pdf": base64.b64encode(out.getvalue()).decode()}
    query = {"query": "ref-100"}
    with app as client:
        assert client.post(path + "/search", json=query).status_code == 401
        login(client)
        assert client.post(path, json=payload).status_code == 403
        login(client, ADMIN)
        assert client.post(path, json=payload | {"pdf": "wrong"}).status_code == 400
        assert client.post(path, json=payload).json() == {"searchable": 2, "count": 2}
        assert client.post(path + "/search", json=query).json() == []
        confirmed = payload | {"confirm": True}
        key = client.post(path, json=confirmed).json()["id"]
        assert client.post(path, json=confirmed).status_code == 409
        login(client)
        assert client.post(path + "/search", json=query).json() == [
            {
                "id": key,
                "label": "Parts guide",
                "page": 2,
                "excerpt": "Kit REF-100 includes gasket <demo>",
            }
        ]
        assert len(client.post(path + "/search", json={"query": "guide"}).json()) == 2
        assert client.get(path + "/99999").status_code == 404
        result = client.get(path + f"/{key}")
        assert result.content == out.getvalue()
        assert "no-store" in result.headers["cache-control"]
        client.post(API + "/logout")
        assert client.get(path + f"/{key}").status_code == 401


def test_decimal_dimensions_never_alias_catalogue_prices(fresh_db: str) -> None:
    from estimator.api.services import build_services
    from tests.conftest import FakeLlm, final

    settings = make_settings(database_url=fresh_db, workspace_password=OWNER, admin_password=ADMIN)
    services = build_services(settings)
    services.llm = FakeLlm(
        [
            '{"items":[{"kind":"part","description":"Bolt","code":"M15"},'
            '{"kind":"part","description":"Bolt","code":"m1.5"}]}',
            final(),
        ]
    )
    with TestClient(create_app(settings, services)) as client:
        login(client, ADMIN)
        csv = CSV + ROW.replace("SIM-103", "M1.5")
        client.post(API + "/inventory", json={"content": csv, "confirm": True})
        response = client.post(API + "/suggest", json={"vehicle": "Synthetic", "brief": "Bolt"})
        wrong, exact = response.json()["items"]
        assert "unit_price" not in wrong
        assert exact["unit_price"] == "3.50"


def test_admin_history_score_is_aggregate_only(app: TestClient) -> None:
    with app as client:
        path = API + "/history-check"
        assert client.post(path).status_code == 401
        login(client)
        assert client.post(path).status_code == 403
        login(client, ADMIN)
        assert client.post(path).json()["sample"] == 0
        for index in (1, 2):
            pair = {
                "original": sample_pdf("Estimate", f"TEST-Q-{index}", "45.00"),
                "invoice": sample_pdf("Invoice", f"TEST-I-{index}", "46.00"),
            }
            preview = client.post(API + "/pairs", json=pair).json()
            preview["invoice"]["lines"][1]["description"] = "New synthetic item"
            body = pair | checked(preview, "Training job", "Corrected text")
            saved = client.post(API + "/pairs", json=body).json()
            approve(client, saved["id"])
        response = client.post(path)
        assert response.json() == {
            "sample": 2,
            "tested": 2,
            "covered": 2,
            "matched": 2,
            "added": 2,
            "suggested": 2,
        }
        assert response.headers["cache-control"] == "no-store"
        assert client.post(path).json() == response.json()


def test_local_pilot_without_provider(fresh_db: str) -> None:
    settings = make_settings(
        database_url=fresh_db, workspace_password=OWNER, ANTHROPIC_API_KEY=None, local_only=True
    )
    with TestClient(create_app(settings)) as client:
        login(client)
        assert client.get(API + "/start").json()["local_only"] is True
        body = {"vehicle": "Example coupe", "brief": "Replace intake"}
        assert client.post(API + "/suggest", json=body).status_code == 503
        assert client.post("/v1/chat/completions", json={}).status_code == 404
        assert client.get("/readyz").status_code == 200


def test_progress_keeps_priced_lines_separate(app: TestClient) -> None:
    with app as client:
        login(client)
        missing = LINE | {"line_id": "two", "quantity": None}
        unpriced = LINE | {"line_id": "three", "unit_price": None}
        job = DOC | {"lines": [missing, LINE, unpriced]}
        result = client.post(API + "/progress", json=job).json()
        assert result["totals"] is None
        assert result["partial"] == "100.00"
        assert result["count"] == 1
        assert result["lines"][0] is None
        assert result["lines"][1]["amount"] == "100.00"
        assert result["lines"][2]["issues"] == ["enter_markup"]
        assert (
            client.post(API + "/progress", json=DOC).json()
            == client.post(API + "/calculate", json=DOC).json()
        )
        assert client.post(API + "/calculate", json=job).json() is None


def test_parts_rank_and_page_without_changing_skus(app: TestClient) -> None:
    with app as client:
        login(client, ADMIN)
        extra = "".join(f"{n},Other,5,2,Yes,AB-{n},AB10,Testing\n" for n in range(100, 145))
        target = "999,Widget,5,2,Yes,AB-10,Test,Testing\n"
        client.post(API + "/inventory", json={"content": CSV + extra + target, "confirm": True})
        first = client.post(API + "/parts", json={"query": "ab10"}).json()
        second = client.post(API + "/parts", json={"query": "ab10", "offset": 40}).json()
        assert first[0]["sku"] == "AB-10"
        assert len(first) == 40
        assert len({p["external_id"] for p in first + second}) == 46
        assert (
            client.post(API + "/inventory", json={"content": CSV + target}).json()["omitted"] == 45
        )


def test_templates_reuse_work_without_customer_or_stale_prices(app: TestClient) -> None:
    path = API + "/templates"
    with app as client:
        assert client.post(path, json={}).status_code == 401
        login(client, ADMIN)
        catalogue = {"content": CSV + ROW, "confirm": True}
        client.post(API + "/inventory", json=catalogue)
        part = LINE | {"catalogue_id": "001", "code": "SIM-103", "unit": "ft"}
        doc = DOC | {"brief": "Fit intake", "lines": [part]}
        number = client.post(API + "/estimates", json=doc).json()["id"]
        assert client.post(path, json={}).json() == []
        export = f"{API}/estimates/{number}/export"
        assert client.post(export, json={"generation": 1}).status_code == 200
        assert client.post(path, json={}).json() == []
        assert client.get(f"{path}/{number}/1").status_code == 404
        pair = {
            "estimate_id": number,
            "revision": 1,
            "invoice": sample_pdf("Invoice", "ABC", "45.00"),
        }
        preview = client.post(API + "/pairs", json=pair).json()
        saved = client.post(API + "/pairs", json=pair | checked(preview, "Test job")).json()
        assert client.post(path, json={}).json() == []
        approve(client, saved["id"])
        catalogue["content"] = CSV + ROW.replace("3.50", "5.00")
        client.post(API + "/inventory", json=catalogue)
        result = client.post(path, json={"query": "coupe intake"})
        assert result.json()[0]["estimate_id"] == number
        assert DOC["customer"] not in result.text
        template = f"{path}/{number}/1"
        line = client.get(template).json()[0]
        assert line["product"]["price"] == "5.00"
        assert "unit_price" not in line
        assert "decision" not in line
        assert line["review"]
        catalogue["content"] = CSV + ROW.replace("SIM-103", "OTHER")
        client.post(API + "/inventory", json=catalogue)
        changed = client.get(template).json()[0]
        assert changed["product"] is None
        assert changed["unresolved"]
        assert client.get(f"{path}/{number}/2").status_code == 404


PASTED_CARTS = (
    "https://www.rockauto.com/en/cart/?cartid=" + "0123456789abcdef" * 2,
    "please check\nBZORBLAX X1234 Coated Info\nFront\n$42.50\n2\n$85.00 RemoveRemove",
)


def test_private_assistant_history_and_budget(fresh_db: str) -> None:
    from estimator.api.services import build_services
    from tests.conftest import FakeLlm, final

    settings = make_settings(database_url=fresh_db, workspace_password=OWNER, admin_password=ADMIN)
    services = build_services(settings)
    llm = FakeLlm(['{"answer":"Check clearance","items":[],"questions":["Which kit?"]}', final()])
    services.llm = llm
    with TestClient(create_app(settings, services)) as client:
        login(client, ADMIN)
        prefs: dict[str, Any] = {
            "guidance": "Prefer manufacturer catalogues",
            "knowledge": "Private checklist",
            "monthly_calls": 1,
        }
        client.put(API + "/settings", json={"guidance": "Old rule"}).raise_for_status()
        client.put(API + "/settings", json=prefs).raise_for_status()
        assert client.get(API + "/assistant").json()["history"][0]["guidance"] == "Old rule"
        client.post(
            API + "/inventory", json={"content": CSV + ROW, "confirm": True}
        ).raise_for_status()
        login(client)
        assert "history" not in client.get(API + "/assistant").json()
        assert client.post(API + "/assistant/test").status_code == 403
        doc = client.post(API + "/estimates", json=DOC).json()
        path = API + f"/estimates/{doc['id']}/conversation"
        question = {"message": "Check private hose", "generation": doc["generation"]}
        local = client.post(path, json=question)
        local.raise_for_status()
        assert local.json()["catalogue"][0]["unit_price"] == "3.50"
        assert local.json()["checks"]
        public = {
            "provider": "anthropic",
            "brief": "Review cooling",
            "vehicle": "Sample coupe",
            "guidance": prefs["guidance"],
            "context": "Prior query",
        }
        for override, status in [
            ({"provider": "openai"}, 409),
            ({"brief": DOC["customer"]}, 400),
            ({"context": "test@example.com"}, 400),
        ]:
            assert (
                client.post(path, json=question | {"public": public | override}).status_code
                == status
            )
        before = client.get(path).json()
        for pasted in PASTED_CARTS:
            asked = [question | {"message": pasted}]
            asked += [
                question | {"public": public | {part: pasted}}
                for part in ("brief", "context", "guidance", "vehicle")
                if len(pasted) < 100 or part != "vehicle"
            ]
            for body in asked:
                said = client.post(path, json=body)
                assert (said.status_code, said.json()["detail"]) == (400, PASTED)
        assert client.get(path).json() == before
        assert not llm.requests
        post = question | {"public": public}
        assert client.post(path, json=post | {"generation": 99}).status_code == 409
        reply = client.post(path, json=post)
        reply.raise_for_status()
        assert reply.json()["turn"]["questions"] == ["Which kit?"]
        provenance = reply.json()["turn"]["provenance"]
        assert provenance["model"] == llm.requests[0].model
        assert len(provenance["prompt_hash"]) == 64
        assert provenance["adapter"] == "anthropic-1"
        params = str(llm.requests[0].provider_params())
        assert "Prior query" in params
        assert prefs["guidance"] in params
        for private in [
            DOC["customer"],
            prefs["knowledge"],
            "SIM-103",
            question["message"],
            "Test kit",
        ]:
            assert private not in params
        reopened = client.get(path).json()
        assert len(reopened) == 2
        assert reopened[-1]["message"] == question["message"]
        assert reopened[-1]["shared"] == public["brief"]
        assert client.get(path.removesuffix("/conversation")).json() == doc
        assert client.post(path, json=post).status_code == 429
        assert (
            client.post(API + "/suggest", json={"vehicle": "Car", "brief": "check"}).status_code
            == 429
        )
        assert client.post(path, json=question).status_code == 200
        login(client, ADMIN)
        assert client.get(API + "/assistant").json()["used"] == 1


def test_openai_workspace_and_failed_attempt(
    fresh_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import httpx2

    settings = make_settings(
        database_url=fresh_db,
        workspace_password=OWNER,
        admin_password=ADMIN,
        ANTHROPIC_API_KEY=None,
        openai_key="synthetic",
    )
    calls = []

    async def post(
        self: Any, url: str, *, headers: dict[str, str], json: dict[str, Any]
    ) -> httpx2.Response:
        assert url == "https://api.openai.com/v1/responses"
        assert json["store"] is False
        assert json["max_tool_calls"] == 3
        calls.append(json)
        block = {
            "type": "output_text",
            "text": '{"answer":"Check 5W-30 for the 2.0L I4 engine","items":[]}',
            "annotations": [{"type": "url_citation", "url": "https://example.org/test"}],
        }
        return httpx2.Response(
            200 if len(calls) < 3 else 503,
            request=httpx2.Request("POST", url),
            json={
                "status": "completed",
                "model": "synthetic-served",
                "output": [{"type": "web_search_call"}, {"type": "message", "content": [block]}],
                "usage": {"input_tokens": 10, "output_tokens": 8},
            },
        )

    monkeypatch.setattr(httpx2.AsyncClient, "post", post)
    with TestClient(create_app(settings)) as client:
        login(client, ADMIN)
        assert client.get(API + "/assistant").json()["provider"] == "openai"
        assert client.post(API + "/assistant/test").json() == {"provider": "openai"}
        payload = {"vehicle": "Synthetic", "brief": "Check"}
        assert client.post(API + "/suggest", json=payload).json()["sources"] == [
            "https://example.org/test"
        ]
        assert client.post(API + "/suggest", json=payload).status_code == 502
        info = client.get(API + "/assistant").json()
        assert info["used"] == 3
        assert info["tokens"] == 36

    from sqlalchemy import create_engine, select

    from estimator.db.models import LlmCall

    engine = create_engine(fresh_db)
    try:
        with engine.connect() as db:
            rows = db.execute(select(LlmCall).order_by(LlmCall.ts)).mappings().all()
            assert rows[1]["served_model"] == "synthetic-served"
            assert rows[1]["response"] == {"search_calls": 1}
            assert rows[2]["error_type"] == "provider_unavailable"
    finally:
        engine.dispose()


@pytest.mark.parametrize("timeout", [False, True])
def test_failed_research_keeps_local_matches(fresh_db: str, timeout: bool) -> None:
    from estimator.api.services import build_services
    from tests.conftest import FakeLlm, final

    settings = make_settings(database_url=fresh_db, workspace_password=OWNER, admin_password=ADMIN)
    services = build_services(settings)
    llm = FakeLlm([TimeoutError()] if timeout else ["malformed", final()])
    services.llm = llm
    with TestClient(create_app(settings, services)) as client:
        login(client, ADMIN)
        rows = ROW.replace("Hose, by the foot", "Ignition coil") + ROW.replace(
            "001,", "002,"
        ).replace("Hose, by the foot", "Engine oil")
        client.post(
            API + "/inventory", json={"content": CSV + rows, "confirm": True}
        ).raise_for_status()
        doc = client.post(API + "/estimates", json=DOC).json()
        path = API + f"/estimates/{doc['id']}/conversation"
        public = {
            "provider": "anthropic",
            "vehicle": "Demo coupe",
            "brief": "Check oil",
            "guidance": "",
        }
        body = {"generation": doc["generation"], "message": "oil", "public": public}
        response = client.post(path, json=body)
        response.raise_for_status()
        data = response.json()
        assert data["turn"]["provider"] == "local"
        assert "research failed" in data["turn"]["answer"]
        assert not data["turn"]["shared"]
        assert [item["description"] for item in data["catalogue"]] == ["Engine oil"]
        assert len(llm.requests) == 1


def test_previous_settings_contract_after_save(app: TestClient, fresh_db: str) -> None:
    with app as client:
        login(client, ADMIN)
        client.put(
            API + "/settings",
            json={"provider": "local", "monthly_calls": 0, "knowledge": "Reminder"},
        ).raise_for_status()
        # An older client may only know the original settings form.
        saved = client.put(API + "/settings", json={"business": "Demo"}).json()
        assert saved["provider"] == "local"
        assert saved["monthly_calls"] == 0
    engine = create_engine(fresh_db)
    try:
        with engine.connect() as db:
            old = db.scalar(select(Shop.preferences))
            assert old is not None
            # An unset tax rate is left out, because earlier versions cannot read a null one.
            assert set(old) == {"business", "contact", "hourly_rate", "guidance"}
            assert old["business"] == "Demo"
            # Earlier versions reject unknown keys, so pricing settings live apart.
            assert set(db.scalar(select(Shop.assistant)) or ()) == {
                "knowledge",
                "provider",
                "monthly_calls",
            }
    finally:
        engine.dispose()


def test_private_build_revision_and_units(app: TestClient, fresh_db: str) -> None:
    from estimator.db.models import Estimate

    engine = create_engine(fresh_db)
    with app as client:
        login(client, ADMIN)
        client.put(API + "/settings", json={}).raise_for_status()
        car = {"make": "Demo", "model": "coupe"}
        for i, qty in enumerate(["8", "10", "12"]):
            pair = {
                "original": sample_pdf("Estimate", f"Q-{i}", "45.00"),
                "invoice": sample_pdf("Invoice", f"I-{i}", "45.00"),
            }
            preview = client.post(API + "/pairs", json=pair).json()
            preview["invoice"]["lines"][0].update(description="Fit  hose kit-123", quantity=qty)
            body = pair | checked(preview, f"Demo coupe hose installation {i}", "Checked")
            body["car"] = car
            job = client.post(API + "/pairs", json=body).json()
            approve(client, job["id"])
            with engine.begin() as db:
                without_kinds(db, job["id"])
            units = API + f"/comparisons/{job['id']}/hours"
            assert client.put(units, json={"rows": [8]}).status_code == 400
            client.put(units, json={"rows": [0, 0]}).raise_for_status()
            assert client.get(units).json() == {"rows": [0]}
        login(client)
        assert client.put(units, json={"rows": []}).status_code == 403
        rule = {"note": "Review scope", "scope": "rule"}
        for _ in range(2):
            assert (
                client.post(API + "/remember", json=rule).json()["knowledge"]
                == "[rule] Review scope"
            )
        assert client.post(API + "/remember", json=rule | {"note": "bad\nrule"}).status_code == 422
        path = API + "/estimates"
        saved = client.post(path, json=DOC).json()
        client.post(path, json=DOC).raise_for_status()
        path += f"/{saved['id']}"
        decisions = {"include": "Hose", "exclude": "Test kit", "pending": "Private confirmation"}
        task = {
            "line_id": "lab",
            "description": "Fit hose KIT 123",
            "kind": "labour",
            "quantity": "4",
            "hours_confirmed": True,
            "taxable": True,
        }
        document = DOC | {"car": car, "lines": [LINE, task], "hourly_rate": "10"}
        change = {"generation": 1, "document": document, "decisions": decisions}
        client.put(path, json=change).raise_for_status()
        assert client.put(path, json=change).status_code == 409
        assert client.get(path).json()["decisions"]["include"] == "Hose"
        checks = client.get(path + "/scope").json()
        assert "[rule] Review scope" in checks
        assert "Line 1 · check against excluded scope" in checks
        turn = {"generation": 2, "message": "Replace test kit with cooling kit; remove line 1"}
        result = client.post(path + "/conversation", json=turn).json()
        assert [c["choices"] for c in result["changes"]] == [[0], [0]]
        assert result["changes"][0]["replacement"] == "cooling kit"
        assert len(result["labour"]) == 1
        hours = result["labour"][0]
        assert hours["indices"] == [1]
        assert (hours["low"], hours["hours"], hours["high"]) == ("8", "10", "12")
        assert len(hours["sources"]) == 3
        assert client.get(path).json()["document"]["lines"][0]["description"] == "Test kit"
        pdf = client.post(path + "/export", json={"generation": 2})
        text = PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
        assert "Private confirmation" not in text
        assert "Review scope" not in text
        assert client.post(path + "/conversation", json=turn).status_code == 409
    try:
        with engine.connect() as db:
            for column in (Estimate.customer_id, Estimate.vehicle_id):
                ids = set(db.scalars(select(column)))
                assert len(ids) == 2
                assert None not in ids
    finally:
        engine.dispose()


def test_supplier_costs_require_shipping(app: TestClient) -> None:
    with app as client:
        login(client)
        base = {"supplier": "Synthetic", "price": "10.20"}
        result = client.post(API + "/offers", json={"offers": [base, base | {"shipping": "0.10"}]})
        assert [r["delivered"] for r in result.json()] == [None, "10.30"]
        assert (
            client.post(API + "/offers", json={"offers": [base | {"shipping": "-1"}]}).status_code
            == 422
        )


def test_technical_edits_need_owner_action(fresh_db: str) -> None:
    from estimator.api.services import build_services
    from tests.conftest import FakeLlm, final

    settings = make_settings(database_url=fresh_db, workspace_password=OWNER)
    services = build_services(settings)
    llm = FakeLlm(['{"items":[],"edits":[{"action":"supply","target":"Test kit"}]}', final()])
    services.llm = llm
    with TestClient(create_app(settings, services)) as client:
        login(client)
        doc = client.post(API + "/estimates", json=DOC).json()
        path = API + f"/estimates/{doc['id']}"
        public = {
            "vehicle": "Coupe",
            "brief": "Owner brings test kit",
            "provider": "anthropic",
            "guidance": "",
        }
        result = client.post(
            path + "/conversation",
            json={"message": "Revise this", "generation": 1, "public": public},
        )
        assert result.json()["changes"][0]["choices"] == [0]
        assert client.get(path).json() == doc
        assert DOC["customer"] not in str(llm.requests[0].provider_params())


def test_conversation_across_exports_and_copy(app: TestClient) -> None:
    with app as client:
        login(client)

        def create_job() -> str:
            return API + "/estimates/" + str(client.post(API + "/estimates", json=DOC).json()["id"])

        job = create_job()
        path = job + "/conversation"
        client.post(path, json={"message": "Check fitment", "generation": 1}).raise_for_status()
        client.post(job + "/export", json={"generation": 1}).raise_for_status()
        client.put(
            job,
            json={
                "generation": 2,
                "document": DOC | {"lines": []},
                "decisions": {"exclude": "Test kit"},
            },
        ).raise_for_status()
        for i in range(20):
            client.post(
                path, json={"message": f"Review option {i}", "generation": 3}
            ).raise_for_status()
        turns = client.get(path).json()
        assert len(turns) == 20
        assert turns[0]["after_revision"] == 1
        assert turns[0]["revision_changes"] == ["Exclusions updated", "Removed · Test kit"]
        earlier = client.get(path, params={"before": turns[0]["cursor"]}).json()
        assert len(earlier) == 1
        assert earlier[0]["after_revision"] == 0
        assert earlier[0]["message"] == "Check fitment"
        assert client.get(create_job() + "/conversation").json() == []


def test_nested_revision_branches_keep_only_ancestor_context(
    app: TestClient, fresh_db: str
) -> None:
    with app as client:
        login(client, ADMIN)
        root = API + "/estimates/"
        source = client.post(root, json=DOC).json()["id"]
        job = root + str(source)

        def talk(path: str, generation: int, message: str) -> None:
            client.post(
                path + "/conversation", json={"message": message, "generation": generation}
            ).raise_for_status()

        def fork(path: str, generation: int) -> dict[str, Any]:
            response = client.post(path + "/revisions/1/branch", json={"generation": generation})
            response.raise_for_status()
            return dict(response.json())

        def messages(path: str) -> list[str]:
            return [r["message"] for r in client.get(path + "/conversation").json()]

        def bill(number: int, ref: str) -> int:
            pair = {
                "estimate_id": number,
                "revision": 1,
                "invoice": sample_pdf("Invoice", ref, "45.00"),
            }
            preview = client.post(API + "/pairs", json=pair).json()
            saved = client.post(API + "/pairs", json=pair | checked(preview, "Test kit install"))
            return int(saved.json()["id"])

        talk(job, 1, "Original scope")
        client.put(
            job, json={"generation": 1, "document": DOC, "decisions": {"include": "Hose"}}
        ).raise_for_status()
        original = client.post(job + "/export", json={"generation": 2}).content
        talk(job, 3, "Superseded proposal")
        client.put(
            job,
            json={
                "generation": 3,
                "document": DOC | {"brief": "Later change"},
                "decisions": {"include": "Wheel"},
            },
        ).raise_for_status()
        assert client.post(job + "/revisions/1/branch", json={"generation": 3}).status_code == 409
        assert client.post(job + "/revisions/2/branch", json={"generation": 4}).status_code == 404
        branch = fork(job, 4)
        assert branch["parent"]["id"] == source
        assert branch["decisions"]["include"] == "Hose"
        assert not branch["document"]["brief"]
        path = root + str(branch["id"])
        assert messages(path) == ["Original scope"]
        talk(path, 1, "Alternate kit")
        client.post(path + "/export", json={"generation": 1}).raise_for_status()
        talk(path, 2, "Later branch edit")
        child = fork(path, 2)
        assert messages(root + str(child["id"])) == ["Original scope", "Alternate kit"]
        assert messages(job) == ["Original scope", "Superseded proposal"]
        assert client.get(job + "/revisions/1").content == original
        assert client.get(job).json()["decisions"]["include"] == "Wheel"
        first = bill(source, "BRANCH-A")
        second = bill(branch["id"], "BRANCH-B")
        approve(client, first)
        assert (
            client.put(
                f"{API}/approvals/{second}", json={"version": 0, "action": "approve_pair"}
            ).status_code
            == 409
        )
        assert (
            client.post(
                path + "/conversation", json={"generation": 2, "message": "Test kit install"}
            ).json()["comparisons"]
            == []
        )
        with pytest.raises(RuntimeError, match="Branch history exists"):
            migrate.downgrade(fresh_db, "0007")
        assert messages(root + str(child["id"])) == ["Original scope", "Alternate kit"]


@pytest.mark.parametrize(
    ("budget", "vehicle", "swap"),
    [(1, "2022 Demo Orion", False), (2, "Demo Orion", False), (2, "2022 Demo Orion", True)],
)
def test_component_review(
    fresh_db: str, monkeypatch: pytest.MonkeyPatch, budget: int, vehicle: str, swap: bool
) -> None:
    import json as codec

    import httpx2

    settings = make_settings(
        database_url=fresh_db,
        workspace_password=OWNER,
        admin_password=ADMIN,
        ANTHROPIC_API_KEY=None,
        openai_key="synthetic",
    )
    calls = []
    pair_items = [
        {"kind": "part", "description": "Oil filter", "code": "TEST-A1"},
        {"kind": "part", "description": "Drain plug", "code": "TEST-B2"},
    ]

    async def post(
        self: Any, url: str, *, headers: dict[str, str], json: dict[str, Any]
    ) -> httpx2.Response:
        calls.append(json)
        content = codec.loads(json["input"][0]["content"])
        for secret in ("SIM-103", "3.50", "SyntheticPrivate", "Q-LOCAL", DOC["customer"]):
            assert secret not in str(json)
        if len(calls) == 1:
            assert "tools" in json
            assert "local_review" not in content
            reply = codec.dumps(
                {
                    "answer": "Check engine application",
                    "items": pair_items if swap else [],
                    "lookups": ["inventory", "history"],
                }
            )
        else:
            assert "tools" not in json
            assert "max_tool_calls" not in json
            assert content["local_review"]["components"] == {
                "inventory": ["oil filter"],
                "history": ["engine oil"],
            }
            reply = (
                '{"answer":"Confirm engine variant",'
                '"items":[{"description":"Oil filter","kind":"part"}]}'
            )
            if swap:
                reply = codec.dumps(
                    {
                        "items": [
                            item | {"code": other["code"]}
                            for item, other in zip(pair_items, reversed(pair_items), strict=True)
                        ]
                    }
                )
        return httpx2.Response(
            200,
            request=httpx2.Request("POST", url),
            json={
                "status": "completed",
                "usage": {"input_tokens": 10, "output_tokens": 8},
                "output": [
                    {"type": "message", "content": [{"type": "output_text", "text": reply}]}
                ],
            },
        )

    monkeypatch.setattr(httpx2.AsyncClient, "post", post)
    with TestClient(create_app(settings)) as client:
        login(client, ADMIN)
        client.put(API + "/settings", json={"monthly_calls": budget}).raise_for_status()
        rows = ROW.replace("Hose, by the foot", "SyntheticPrivate oil filter") + ROW.replace(
            "001,", "002,"
        ).replace("Hose, by the foot", "Filter clamp")
        client.post(
            API + "/inventory", json={"content": CSV + rows, "confirm": True}
        ).raise_for_status()
        for i, name in enumerate(("Orion", "Lunar")):
            pair = {
                "original": sample_pdf("Estimate", f"Q-LOCAL{i}", "45.00"),
                "invoice": sample_pdf("Invoice", f"I-LOCAL{i}", "45.00"),
            }
            preview = client.post(API + "/pairs", json=pair).json()
            preview["invoice"]["lines"][0]["description"] = "SyntheticPrivate engine oil"
            preview["invoice"]["lines"][1]["description"] = "Brake hose"
            body = pair | checked(preview, name + " oil change", "Synthetic correction")
            body["car"] = {"make": "Demo", "model": name}
            job = client.post(API + "/pairs", json=body).json()
            approve(client, job["id"])
        year = vehicle.removesuffix("Demo Orion").strip()
        car = {"year": year, "make": "Demo", "model": "Orion"}
        doc = client.post(
            API + "/estimates", json=DOC | {"vehicle": vehicle, "car": car, "brief": "Oil change"}
        ).json()
        path = API + f"/estimates/{doc['id']}/conversation"
        body = {
            "generation": 1,
            "message": "Oil change",
            "public": {
                "provider": "openai",
                "vehicle": vehicle,
                "brief": "Oil change",
                "guidance": "",
                "component_review": True,
            },
        }
        response = client.post(path, json=body)
        response.raise_for_status()
        data = response.json()
        assert len(calls) == budget
        assert len(data["comparisons"]) == 1
        assert data["comparisons"][0]["unmatched"] == ["SyntheticPrivate engine oil"]
        assert len(data["catalogue"]) == 1
        assert data["turn"]["provider"] == "openai"
        if swap:
            assert "unavailable" in data["turn"]["activity"]
            assert [line["code"] for line in data["items"]] == ["TEST-A1", "TEST-B2"]
        elif budget == 2:
            assert data["turn"]["reviewed"] == ["inventory", "history"]
            assert "category overlap" in data["reasons"][0]
            assert data["items"][0]["concern"]
        else:
            assert "unavailable" in data["turn"]["activity"]
        assert client.get(path.removesuffix("/conversation")).json() == doc


def test_reprocess_and_reclassify(app: TestClient) -> None:
    with app as client:
        login(client, ADMIN)
        path = API + "/pairs"
        pair = {
            "original": sample_pdf("Estimate", "TEST-Q", "45.00"),
            "invoice": sample_pdf("Invoice", "TEST-I", "47.00"),
        }
        parsed = client.post(path, json=pair).json()
        payload = pair | checked(parsed, "Demo service") | {"categories": ["part", "fee"]}
        review = payload["confirmation"]
        assert client.post(path, json=payload | {"categories": ["part"]}).status_code == 422
        saved = client.post(path, json=payload).json()
        key = saved["id"]
        edit = f"{path}/{key}"
        decision = f"{API}/approvals/{key}"
        assert client.post(path, json=pair).status_code == 409
        assert client.get(edit + "/extract?version=0").json() == parsed
        assert client.get(edit + "/previous").json() == []
        change = {"version": 0, "confirmation": review, "categories": ["hours", "service"]}
        assert client.put(edit, json=change).status_code == 422
        review.update(note="Checked units", label="Demo repair")
        login(client)
        assert client.get(edit + "/extract?version=0").status_code == 403
        assert client.get(edit + "/previous").status_code == 403
        assert client.put(edit, json=change).status_code == 403
        approve(client, key)
        login(client, ADMIN)
        change["version"] = 1
        assert client.put(edit, json=change).status_code == 409
        assert client.get(edit + "/extract?version=1").status_code == 409
        client.put(decision, json={"version": 1, "action": "reject"}).raise_for_status()
        assert client.put(edit, json=change).status_code == 409
        change["version"] = 2
        assert client.put(edit, json=change | {"categories": ["hours"]}).status_code == 422
        assert client.put(edit, json=change).json()["variance"] == "2.00"
        assert client.put(edit, json=change).status_code == 409
        old = client.get(edit + "/previous").json()
        assert len(old) == 1
        assert old[0]["review"]["categories"] == ["part", "fee"]
        assert old[0]["review"]["label"] == "Demo service"
        assert client.get(edit + "/previous?before=" + str(old[0]["cursor"])).json() == []
        assert client.get(edit + "/extract?version=3").json() == parsed
        assert client.get(decision).json()["pair"]["status"] == "pending"
        assert client.post(API + "/comparisons", json={}).json() == []
        assert (
            client.put(decision, json={"version": 2, "action": "approve_pair"}).status_code == 409
        )
        client.put(decision, json={"version": 3, "action": "approve_pair"}).raise_for_status()
        units = f"{API}/comparisons/{key}/hours"
        assert client.get(units).json() == {"rows": [0]}
        assert client.put(units, json={"rows": []}).status_code == 409
        result = client.post(API + "/comparisons", json={}).json()[0]
        assert result["edition"] == 3
        draft = {"generation": 0, "pairs": [key], "document": DOC}
        assert client.post(API + "/from-history", json=draft).status_code == 409
        draft["pairs"] = [{"id": key, "edition": 3}]
        client.post(API + "/from-history", json=draft).raise_for_status()


def test_reprocess_export_rejects_conflicts(app: TestClient) -> None:
    with app as client:
        login(client, ADMIN)
        job = client.post(API + "/estimates", json=DOC).json()
        path = API + "/pairs"
        for revision in (1, 2):
            client.post(
                f"{API}/estimates/{job['id']}/export", json={"generation": revision}
            ).raise_for_status()
            pair = {
                "estimate_id": job["id"],
                "revision": revision,
                "invoice": sample_pdf("Invoice", f"T-{revision}", "45.00"),
            }
            preview = client.post(path, json=pair).json()
            review = checked(preview, "Test export")["confirmation"]
            saved = client.post(path, json=pair | {"confirmation": review}).json()
        edit = f"{path}/{saved['id']}"
        assert client.get(edit + "/extract?version=0").json() == preview
        body = {"version": 0, "categories": ["part", "part"], "confirmation": review}
        review["note"] = "Test conflict"
        review["invoice"]["ref"] = "T-1"
        assert client.put(edit, json=body).status_code == 409
        assert client.get(edit + "/previous").json() == []
        review["invoice"]["ref"] = "T-2"
        review["estimate"]["total"] = "1.00"
        assert client.put(edit, json=body).status_code == 409
        assert client.get(edit + "/extract?version=0").json()["estimate"]["total"] == "105.00"


def test_draft_checks_respect_fees_and_vehicle(fresh_db: str) -> None:
    from estimator.api.services import build_services
    from tests.conftest import FakeLlm, MemoryRecorder, final

    settings = make_settings(database_url=fresh_db, workspace_password=OWNER, admin_password=ADMIN)
    services = build_services(settings)
    services.llm = FakeLlm(['{"items":[],"answer":"Check the hose."}', final()])
    services.recorder = MemoryRecorder()
    with TestClient(create_app(settings, services)) as client:
        login(client, ADMIN)
        path = API + "/pairs"
        pair = {
            "original": sample_pdf("Estimate", "FEE-Q", "45.00"),
            "invoice": sample_pdf("Invoice", "FEE-I", "47.00"),
        }
        preview = client.post(path, json=pair).json()
        review = checked(preview, "Demo coupe hose", "Synthetic wording")["confirmation"]
        # Neither description is on the invoice, so both invoice rows look like added work.
        review["estimate"]["lines"][0]["description"] = "Hose assembly"
        review["estimate"]["lines"][1]["description"] = "Adapter"
        body = pair | {"confirmation": review, "categories": ["part", "fee"]}
        body |= {"car": {"make": "Demo", "model": "Coupe"}}
        approve(client, client.post(path, json=body).json()["id"])
        login(client)

        def prompts(route: str, make: str, model: str) -> list[list[str]]:
            shared: dict[str, Any] = {"car": {"make": make, "model": model}}
            if route == "/checks":
                shared |= {"query": f"{make} {model} fit hose", "scope": "fit hose"}
            else:
                shared |= {"vehicle": f"{make} {model}", "brief": "fit hose"}
            response = client.post(API + route, json=shared)
            response.raise_for_status()
            result = response.json()
            rows = result if route == "/checks" else result["comparisons"]
            return [row["unmatched"] for row in rows]

        for route in ("/checks", "/suggest"):
            assert prompts(route, "Demo", "Coupe") == [["Synthetic hose"]]
            assert prompts(route, "Sample", "Truck") == []


def test_markup_and_card_fee_settings(app: TestClient) -> None:
    fee = {"percent": "2", "base": "total", "taxable": True}
    with app as client:
        login(client)
        assert client.put(API + "/settings", json={"markup_percent": "20"}).status_code == 403
        login(client, ADMIN)
        assert client.get(API + "/start").json()["settings"]["card_fee"] is None
        pricing = {"markup_percent": "12.5", "card_fee": fee}
        client.put(API + "/settings", json=pricing).raise_for_status()
        # A form that does not know these settings leaves them alone.
        client.put(API + "/settings", json={"business": "Demo"}).raise_for_status()
        login(client)
        shown = client.get(API + "/start").json()["settings"]
        assert {key: shown[key] for key in pricing} == pricing
        for bad in ({"percent": "0"}, {"percent": "3%"}, {"percent": "2", "base": "other"}):
            body = DOC | {"card_fee": bad}
            assert client.post(API + "/estimates", json=body).status_code == 422

        plain = client.post(API + "/estimates", json=DOC).json()
        assert "card_fee" not in plain["document"]  # earlier versions can still open it
        cash = client.post(API + "/calculate", json=DOC).json()["totals"]
        saved = client.post(API + "/estimates", json=DOC | {"card_fee": fee}).json()
        card = client.post(API + "/calculate", json=saved["document"]).json()["totals"]
        assert card["subtotal"] == cash["subtotal"]
        assert Decimal(card["card_fee"]) == (Decimal(cash["total"]) * 2 / 100).quantize(
            Decimal("0.01"), ROUND_HALF_UP
        )
        # Changing the setting never alters an estimate that already has the fee.
        login(client, ADMIN)
        client.put(API + "/settings", json={"card_fee": None}).raise_for_status()
        path = f"{API}/estimates/{saved['id']}"
        assert client.get(path).json()["document"]["card_fee"] == fee
        pdf = client.post(path + "/export", json={"generation": 1})
        text = PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
        assert "Card fee (2%)" in text
        assert card["total"] in text.replace(",", "")
        assert "12.5" not in text
