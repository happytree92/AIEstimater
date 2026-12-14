"""Synthetic estimator vocabulary checks, independent of provider access."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from estimator.workspace.history import matches, work_terms
from estimator.workspace.terms import vocabulary


@pytest.mark.parametrize(
    ("short", "long"),
    [
        ("gearboxes", "transmission"),
        ("turbo", "turbocharger"),
        ("coilovers", "coil-over"),
        ("driveshaft", "drive shaft"),
        ("wastegate", "waste gate"),
        ("BOV", "blow-off valve"),
        ("LSD", "limited-slip differential"),
        ("MAF", "mass airflow sensor"),
        ("FMIC", "front mounted intercooler"),
        ("TPS", "throttle position sensor"),
        ("CAI", "cold air intake"),
    ],
)
def test_whole_terms(short: str, long: str) -> None:
    assert work_terms(short) == work_terms(long)
    assert len(work_terms(short)) == 1


def test_keep_part_numbers_and_unrelated_work_distinct() -> None:
    assert vocabulary("KIT-TRANSMISSION-01") == "kit-transmission-01"
    assert vocabulary("turbocharger123") == "turbocharger123"
    assert not work_terms("blow-off valve") & work_terms("valve cover")
    assert not work_terms("mass air flow sensor") & work_terms("oil pressure sensor")
    assert not work_terms("cold-air intake") & work_terms("air conditioning")


def test_synonyms_only_retrieve_history() -> None:
    db = AsyncMock()
    line = {"description": "Transmission", "quantity": "1"}
    invoice_only = {"description": "Pan filter", "quantity": "1"}
    review = {
        "label": "Synthetic coupe",
        "estimate": {"lines": [line], "total": "10"},
        "invoice": {"lines": [line, invoice_only], "total": "12"},
        "variance": "2",
    }
    db.execute.return_value = [(1, None, None, review)]
    for draft in (True, False):
        hits = asyncio.run(
            matches(db, "gearbox", scope="gearbox" if draft else "", for_draft=draft)
        )
        assert len(hits) == 1
        assert hits[0]["unmatched"] == (["Pan filter"] if draft else [])
        assert hits[0]["matched_terms"] == (["gearbox"] if draft else [])
    assert line["description"] == "Transmission"
    assert asyncio.run(matches(db, "filter", scope="filter", for_draft=True)) == []
