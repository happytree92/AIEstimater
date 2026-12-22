"""Synthetic text documents only. Never embed private PDF contents."""

from io import BytesIO
from typing import Any

import pytest
from reportlab.pdfgen.canvas import Canvas

from estimator.workspace.extract import extract, parse
from estimator.workspace.history import unmatched


def test_total_before_payment_and_page_break() -> None:
    output = BytesIO()
    pdf = Canvas(output)
    pdf.drawString(50, 750, "Invoice no.: TEST-ONLY")
    pdf.drawString(50, 700, "1. Mock pulley 2 $500.00 $1,000.00")
    pdf.showPage()
    pdf.drawString(50, 750, "2. Test sleeve 0.5 $5.00 $2.50")
    pdf.drawString(50, 700, "Subtotal $1,002.50")
    pdf.drawString(50, 650, "Total $1,010.00")
    pdf.drawString(50, 620, "Balance due $0.00")
    pdf.save()
    data = extract(output.getvalue())
    assert data["kind"] == "invoice"
    assert data["total"] == "1010.00"
    assert data["subtotal"] == "1002.50"
    assert data["lines"][1] == {
        "item": "",
        "description": "Test sleeve",
        "quantity": "0.5",
        "amount": "2.50",
    }


def test_ambiguity_needs_manual_review() -> None:
    assert parse("Estimate no. T\nTotal $1.00\nTotal $2.00")["total"] == ""
    with pytest.raises(ValueError, match="single document"):
        parse("Invoice # A\nEstimate # B")
    with pytest.raises(ValueError, match="single document"):
        parse("no readable reference")


def test_wording_check_normalizes_and_deduplicates() -> None:
    assert unmatched(
        {
            "estimate": {"lines": [{"description": "KIT-123"}]},
            "invoice": {
                "lines": [{"description": s} for s in ("kit 123", "Shop supplies", "SHOP SUPPLIES")]
            },
        }
    ) == ["Shop supplies"]


def test_historical_increases_use_exact_quantities_and_group_repeated_lines() -> None:
    from estimator.workspace.history import increases

    def rows(*items: tuple[str, str]) -> dict[str, list[dict[str, str]]]:
        return {"lines": [{"description": label, "quantity": qty} for label, qty in items]}

    review = {
        "estimate": rows(
            ("Shop work", "0.3"), ("Small kit", "1"), ("2.5 spacer", "1"), ("Stud", "4")
        ),
        "invoice": rows(
            ("shop work", "0.1"),
            ("Shop work", "0.2"),
            ("Small kit", "1"),
            ("SMALL   KIT", "0.25"),
            ("25 spacer", "2"),
            ("Stud", "2"),
            ("Seal", "3"),
        ),
    }
    assert increases(review) == [{"description": "small kit", "quoted": "1", "billed": "1.25"}]


def test_draft_examples_represent_both_matching_sources() -> None:
    from estimator.workspace.history import draft_examples

    assert draft_examples([]) == []
    original = {"estimate_id": None}
    revisions = [{"estimate_id": i} for i in range(1, 5)]
    assert draft_examples([*revisions, original]) == [*revisions[:2], original]
    assert draft_examples([original, *revisions]) == [original, *revisions[:2]]
    assert draft_examples([original] * 4) == [original] * 3


@pytest.mark.parametrize(
    ("vehicle", "work", "expected"),
    [
        ("Coupe", "install headers", ["Exhaust gasket"]),
        ("Coupe", "install coilovers", ["Alignment"]),
        ("Coupe", "replace radiator", ["Coolant"]),
        ("Hatchback", "replace flywheel", ["Pilot bearing"]),
        ("Hatchback", "replace rotors", ["Brake fluid"]),
        ("Roadster", "install supercharger", ["Drive belt"]),
        ("Coupe", "paint correction", []),
        ("Coupe", "fix coolant leak", []),
        ("Coupe", "electrical system upgrade", []),
        ("Coupe", "paint correction for coupe", []),
        ("Hatchback", "upholstery", []),
        ("Coupe", "new customer supplied", []),
        ("Coupe", "replace header", ["Exhaust gasket"]),
    ],
)
def test_synthetic_history_relevance(vehicle: str, work: str, expected: list[str]) -> None:
    """Only the historical jobs are searchable. Expected omissions stay outside the query."""
    import asyncio
    from unittest.mock import AsyncMock

    from estimator.workspace.history import matches

    jobs = [
        ("Coupe exhaust", "Headers", "Exhaust gasket"),
        ("Coupe suspension", "Coilovers", "Alignment"),
        ("Coupe cooling", "Radiator", "Coolant"),
        ("Hatchback clutch", "Flywheel", "Pilot bearing"),
        ("Hatchback brakes", "Rotors", "Brake fluid"),
        ("Roadster induction", "Supercharger", "Drive belt"),
    ]
    rows = []
    for i, (label, part, addition) in enumerate(jobs, 1):
        base = {"description": part, "quantity": "1"}
        extra = {"description": addition, "quantity": "1"}
        review = {
            "label": label,
            "estimate": {"total": "10", "lines": [base]},
            "invoice": {"total": "12", "lines": [base, extra]},
            "variance": "2",
        }
        rows.append((i, None, None, review))
    db = AsyncMock()
    db.execute.return_value = rows
    result = asyncio.run(matches(db, vehicle + " " + work, for_draft=True, scope=work))
    assert [s for row in result for s in row["unmatched"]] == expected


@pytest.mark.parametrize(
    ("quoted", "billed"),
    [
        ("Bolt M15", "Bolt M1.5"),
        ("Fitting 12", "Fitting 1/2"),
        ("Stud 10-32", "Stud 1032"),
        ("Wheel offset +35", "Wheel offset -35"),
        ("Wheel ET 35", "Wheel ET-35"),
        ("Camber 2", "Camber-2"),
        ("Spacer 1 25", "Spacer 125"),
    ],
)
def test_distinct_dimensions_remain_visible(quoted: str, billed: str) -> None:
    history = {
        "estimate": {"lines": [{"description": quoted}]},
        "invoice": {"lines": [{"description": billed}]},
    }
    assert unmatched(history) == [billed]


def test_local_history_score_hides_sibling_exports_and_current_invoice() -> None:
    from estimator.workspace.history import JobRow, measure

    def job(key: int, estimate: int | None, ref: str, quoted: str, extras: list[str]) -> JobRow:
        def line(value: str) -> dict[str, str]:
            return {"description": value, "quantity": "1"}

        return (
            key,
            estimate,
            key,
            {
                "label": "Independent test",
                "estimate": {"ref": ref, "lines": [line(quoted)], "total": "10"},
                "invoice": {"lines": [line(quoted), *map(line, extras)], "total": "15"},
                "variance": "5",
            },
        )

    a = job(1, 1, "A", "Gearbox", ["Pan seal"])
    b = job(2, None, "B", "Transmission", ["Pan seal", "Fluid"])
    c = job(3, None, "C", "Unrelated", ["Gearbox"])
    assert measure([a, b, c]) == {
        "sample": 3,
        "tested": 3,
        "covered": 2,
        "matched": 2,
        "added": 4,
        "suggested": 3,
    }
    assert measure([a, job(4, 1, "R2", "Gearbox", ["Pan seal"])])["tested"] == 0
    assert measure([b, job(5, None, "b", "Transmission", [])])["tested"] == 0
    assert measure([a])["matched"] == 0
    assert measure([])["tested"] == 0
    # A candidate target never supplies a missing item via the label or the result.
    assert measure([a, c])["suggested"] == 0
    repeated = job(6, None, "F", "Gearbox", ["Gearbox", "Gearbox"])
    assert measure([a, repeated])["added"] == 1


def test_quickbooks_header_and_subtotal_variants() -> None:
    parsed = parse("Invoice#DEMO\n1) Test bolt 2 $1.00 $2.00\nSub Total: $2.00\nTotal: $2.00")
    assert parsed["ref"] == "DEMO"
    assert parsed["total"] == parsed["subtotal"] == "2.00"
    assert parsed["lines"] == [
        {"item": "", "description": "Test bolt", "quantity": "2", "amount": "2.00"}
    ]


@pytest.mark.parametrize(
    ("header", "ref"),
    [
        ("Invoice No123", "123"),
        ("Estimate Number456", "456"),
        ("Invoice NoINV-123", "INV-123"),
        ("Estimate NumberQ456", "Q456"),
        ("Estimate NoDEMO", "DEMO"),
    ],
)
def test_reprocess_compact_document_numbers(header: str, ref: str) -> None:
    assert parse(header)["ref"] == ref
    with pytest.raises(ValueError, match="single document"):
        parse("Invoice notes")


def classified(label: str, categories: list[str] | None) -> dict[str, Any]:
    """One quoted item, then a fee and a part that only the invoice has."""

    def line(description: str, quantity: str = "1") -> dict[str, str]:
        return {"description": description, "quantity": quantity, "amount": "10.00"}

    review: dict[str, Any] = {
        "label": label,
        "estimate": {"ref": "Q", "total": "20", "lines": [line("Clutch kit"), line("Disposal")]},
        "invoice": {
            "ref": "I",
            "total": "50",
            "lines": [
                line("Clutch kit", "2"),
                line("Disposal", "3"),
                line("Clutch handling charge"),
                line("Pilot bearing"),
            ],
        },
        "variance": "30",
    }
    if categories is not None:
        review["categories"] = categories
    return review


def test_classified_fees_never_prompt_new_work() -> None:
    from estimator.workspace.history import increases

    review = classified("Coupe clutch", ["part", "fee", "fee", "part"])
    assert unmatched(review) == ["Pilot bearing"]
    assert [row["description"] for row in increases(review)] == ["clutch kit"]
    # A pair without classifications, or with undecided rows, keeps every prompt.
    for undecided in (None, ["unknown"] * 4):
        review = classified("Coupe clutch", undecided)
        assert unmatched(review) == ["Clutch handling charge", "Pilot bearing"]
        assert [row["description"] for row in increases(review)] == ["clutch kit", "disposal"]


def test_draft_history_stays_with_the_vehicle() -> None:
    import asyncio
    from unittest.mock import AsyncMock

    from estimator.workspace.history import matches

    db = AsyncMock()
    # Three better-ranked jobs on another vehicle must not crowd out the right one.
    db.execute.return_value = [
        *((i, None, None, classified("2019 Osprey truck clutch", None)) for i in range(2, 5)),
        (1, None, None, classified("2015 Falcon coupe clutch", None)),
    ]

    def found(vehicle: str) -> list[int]:
        query = "2015 Falcon coupe replace clutch"
        rows = matches(db, query, for_draft=True, scope="replace clutch", vehicle=vehicle)
        return [row["id"] for row in asyncio.run(rows)]

    assert found("2015 Falcon coupe") == [1]
    assert found("2019 Osprey truck") == [2, 3, 4]
    assert found("2019 Falcon coupe") == []
    # Without a vehicle there is nothing to compare, so the work alone decides.
    assert len(found("  ")) == 3


@pytest.mark.parametrize(
    ("vehicle", "label", "same"),
    [
        ("2015 Falcon coupe", "2015 Falcon coupe clutch", True),
        ("Falcon coupe", "2015 Falcon coupe clutch", True),
        ("2015 Falcon coupe", "2016 Falcon coupe clutch", False),
        ("Falcon coupe", "Osprey coupe clutch", False),
        ("Osprey F-150", "Osprey F150 brakes", True),
        ("2015", "2015 Falcon coupe clutch", False),
        ("Falcon coupe", "Clutch", False),
        # Known limit: the second word is read as the model, so spell two-word makes alike.
        ("Osprey-West C300", "Osprey C300 brakes", False),
        ("Osprey West C300", "Osprey West D400 brakes", True),
        # Known limit: the make counts only when the next word is a body style.
        ("Osprey 1500", "Falcon 1500 brakes", True),
    ],
)
def test_vehicle_rule_and_its_known_limits(vehicle: str, label: str, same: bool) -> None:
    from estimator.workspace.history import vehicle_overlap

    assert vehicle_overlap(vehicle, label) is same
