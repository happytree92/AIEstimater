"""Suggested values on a quote, and what accepting them does (ADR-0042). Invented data only.

A suggestion has its own field, so the real one stays empty until the owner accepts. These are
the pure rules on `Document`, and how the chat draws them. The gate before the PDF is tested in
`tests/integration/test_suggested_quotes.py`.
"""

from decimal import Decimal
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from estimator.tools.render import START, block
from estimator.workspace.documents import Document, Entry, saved

JOB = "Orion coupe clutch, bay 2"  # the past job that the suggestions come from
PRICES = ("unit_price", "unit_cost", "markup_percent")

KIT: dict[str, Any] = {
    "line_id": "L1",
    "kind": "part",
    "description": "Clutch kit",
    "quantity": "1",
    "unit_price": "680.00",
    "source": "Parts list",
    "taxable": True,
}
BEARING: dict[str, Any] = {
    "line_id": "L2",
    "kind": "part",
    "description": "Pilot bearing",
    "quantity": "1",
    "taxable": True,
    "suggested": {"unit_price": "23.00", "source": JOB, "jobs": 1},
}
LABOR: dict[str, Any] = {
    "line_id": "L3",
    "kind": "labour",
    "description": "Replace clutch",
    "unit": "hr",
    "taxable": True,
    "suggested": {"quantity": "11", "source": JOB, "jobs": 3},
}
ROTORS: dict[str, Any] = {
    "line_id": "L4",
    "kind": "part",
    "description": "Front rotor",
    "unit_price": "74.00",
    "source": "Parts list",
    "taxable": True,
    "suggested": {"quantity": "2"},  # the AI's own pick, from no job
}
BLANK: dict[str, Any] = {
    "line_id": "L5",
    "kind": "part",
    "description": "Flywheel",
    "quantity": "1",
} | {"taxable": True}


def draft(*lines: dict[str, Any], **values: Any) -> Document:
    """An unaccepted chat quote, with everything it needs except what the lines leave open."""
    known: dict[str, Any] = {
        "customer": "Demo Customer",
        "vehicle": "Demo Orion",
        "tax_percent": "6",
    }
    known |= {"hourly_rate": "120", "needs_acceptance": True}
    return Document.model_validate(known | {"lines": lines} | values)


def total(doc: Document) -> str | None:
    result = doc.calculate()
    return str(result.totals.total) if result and result.totals else None


def stored(doc: Document) -> dict[str, Any]:
    return doc.model_dump(mode="json")


def line(doc: Document, line_id: str) -> Entry:
    return next(row for row in doc.lines if row.line_id == line_id)


# --- In the total ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        # 680.00 + 23.00 + 11 x 120.00 = 2023.00. 6 % is 121.38.
        ((KIT, BEARING, LABOR), "2144.38"),
        # 2 x 74.00 = 148.00. 6 % is 8.88.
        ((ROTORS,), "156.88"),
        # 2.5 x 120.00 = 300.00. 6 % is 18.00.
        ((LABOR | {"suggested": {"quantity": "2.5"}},), "318.00"),
        # 3 x 33.33 = 99.99. 6 % is 5.9994, so 6.00.
        (
            (BEARING | {"quantity": None, "suggested": {"quantity": "3", "unit_price": "33.33"}},),
            "105.99",
        ),
        ((KIT, BLANK), None),
    ],
)
def test_suggestions_count_and_the_total_says_so(
    rows: tuple[dict[str, Any], ...], expected: str | None
) -> None:
    doc = draft(*rows)
    assert total(doc) == expected
    result = doc.calculate()
    assert result is not None
    assert [row.suggested for row in result.lines] == ["suggested" in row for row in rows]
    if expected:
        assert result.totals is not None
        assert result.totals.suggested is True
        accepted = doc.accept().calculate()
        assert accepted is not None
        assert accepted.totals == result.totals.model_copy(update={"suggested": False})


def test_the_engine_never_hears_where_a_value_came_from() -> None:
    doc = draft(BEARING | {"suggested": BEARING["suggested"] | {"differs": "2014, not 2016"}})
    result = doc.calculate()
    assert result is not None
    text = result.model_dump_json()
    assert JOB not in text
    assert "2014" not in text


# --- In storage ------------------------------------------------------------------------


def test_the_real_fields_stay_empty_and_unused_fields_are_left_out() -> None:
    """So an earlier version finds nothing where a value is only suggested."""
    doc = stored(draft(BEARING, LABOR, needs_acceptance=False))
    assert "needs_acceptance" not in doc
    bearing, labor = doc["lines"]
    assert [bearing[key] for key in PRICES] == [None] * 3
    assert (labor["quantity"], labor["hours_confirmed"]) == (None, False)
    plain = stored(draft(KIT))
    assert plain["needs_acceptance"] is True
    assert "suggested" not in plain["lines"][0]


def test_a_draft_comes_back_from_storage_as_it_was() -> None:
    doc = draft(KIT, BEARING, LABOR, ROTORS)
    assert saved(Document, stored(doc)) == doc


def test_a_suggestion_from_a_newer_version_still_opens() -> None:
    newer = BEARING | {"suggested": BEARING["suggested"] | {"confidence": "high"}}
    assert saved(Document, {"lines": [newer]}) == saved(Document, {"lines": [BEARING]})
    with pytest.raises(ValidationError):
        Document.model_validate({"lines": [newer]})


@pytest.mark.parametrize(
    "wrong",
    [
        {"quantity": "0"},
        {"quantity": 2.5},
        {"unit_price": "-1"},
        {"unit_price": 23.0},
        {"unit_price": "1", "jobs": -1},
        {"unit_price": "1", "source": "x" * 161},
    ],
)
def test_a_suggested_value_is_checked_like_a_real_one(wrong: dict[str, Any]) -> None:
    draft(BEARING | {"suggested": {"unit_price": "1"}})  # a plain one is fine
    with pytest.raises(ValidationError):
        draft(BEARING | {"suggested": wrong})


# --- The clean-up on every save --------------------------------------------------------

BOTH = {"quantity": "2", "unit_price": "23.00", "source": JOB, "jobs": 1}


@pytest.mark.parametrize(
    ("typed", "left"),
    [
        ({"quantity": "4", "unit_price": "30"}, set()),
        ({"quantity": "4"}, {"unit_price"}),
        ({"quantity": None, "unit_price": "30"}, {"quantity"}),
        ({"quantity": None, "unit_price": "0"}, {"quantity"}),  # free is a price
        # The owner's cost decides the price, with or without a markup yet.
        ({"quantity": "4", "unit_cost": "18", "markup_percent": "25"}, set()),
        ({"quantity": "4", "unit_cost": "18"}, set()),
        # These kinds never have a price of their own.
        ({"quantity": None, "kind": "labour"}, {"quantity"}),
        ({"quantity": "4", "kind": "labour"}, set()),
        ({"quantity": None, "kind": "customer_supplied"}, {"quantity"}),
        ({"quantity": None}, {"quantity", "unit_price"}),
    ],
)
def test_the_clean_up_drops_what_can_no_longer_be_used(
    typed: dict[str, Any], left: set[str]
) -> None:
    before = draft(BEARING | {"suggested": BOTH} | typed)
    after = before.tidied()
    new = stored(after)["lines"][0].get("suggested")
    values = {key for key in ("quantity", "unit_price") if new and new[key] is not None}
    assert values == left
    if left:
        assert (new["source"], new["jobs"]) == (JOB, 1), "what is left keeps its source"
    else:
        assert new is None, "nothing is left to accept"
    assert total(after) == total(before), "it never counted, so nothing changes"
    assert after.tidied() == after
    # Only the suggestion changes.
    old = {k: v for k, v in stored(before)["lines"][0].items() if k != "suggested"}
    assert {k: v for k, v in stored(after)["lines"][0].items() if k != "suggested"} == old
    assert after.needs_acceptance is True


def test_an_empty_suggestion_is_no_suggestion() -> None:
    doc = draft(KIT | {"suggested": {"source": JOB, "jobs": 2}}).tidied()
    assert "suggested" not in stored(doc)["lines"][0]


def test_the_clean_up_leaves_everything_else_alone() -> None:
    doc = draft(KIT, BEARING, LABOR, ROTORS, BLANK, notes="Call first", brief="Clutch")
    assert doc.tidied() == doc


# --- What needs acceptance -------------------------------------------------------------


@pytest.mark.parametrize(
    ("rows", "flag", "accepted"),
    [
        ((KIT,), False, True),  # an old chat draft, or one made in the workspace
        ((KIT,), True, False),  # nothing is suggested, but nobody has said yes
        ((KIT, BEARING), False, False),  # a suggestion alone is enough
        ((ROTORS,), False, False),  # so is a quantity that only the AI picked
        ((KIT, BEARING), True, False),
        ((), False, True),
    ],
)
def test_when_a_quote_counts_as_accepted(
    rows: tuple[dict[str, Any], ...], flag: bool, accepted: bool
) -> None:
    assert draft(*rows, needs_acceptance=flag).accepted() is accepted


# --- Accepting -------------------------------------------------------------------------


def test_accepting_the_quote_makes_every_value_real() -> None:
    before = draft(KIT, BEARING, LABOR, ROTORS)
    after = before.accept()
    assert after.accepted()
    assert "suggested" not in str(stored(after))
    assert line(after, "L1") == line(before, "L1")
    bearing, labor, rotors = (line(after, key) for key in ("L2", "L3", "L4"))
    assert (bearing.quantity, bearing.unit_price) == (Decimal(1), Decimal(23))
    assert (labor.quantity, labor.hours_confirmed) == (Decimal(11), True)
    assert (rotors.quantity, rotors.unit_price) == (Decimal(2), Decimal(74))
    # 680.00 + 23.00 + 1320.00 + 148.00 = 2171.00. 6 % is 130.26.
    assert total(after) == total(before) == "2301.26"
    assert before == draft(KIT, BEARING, LABOR, ROTORS), "the quote it came from is unchanged"


def test_accepting_keeps_the_source() -> None:
    after = draft(BEARING, LABOR, ROTORS).accept()
    assert JOB in line(after, "L2").source
    assert JOB in line(after, "L3").source
    assert line(after, "L4").source == "Parts list", "the price still comes from the list"
    listed = ROTORS | {"suggested": {"quantity": "2", "source": JOB, "jobs": 1}}
    assert draft(listed).accept().lines[0].source == "Parts list"


def test_accepting_twice_is_fine() -> None:
    once = draft(KIT, BEARING, LABOR).accept()
    assert once.accept() == once
    assert once.accept(["L2"]) == once


def test_accepting_changes_nothing_but_the_values() -> None:
    before = draft(BEARING, notes="Call first", brief="Clutch", address="Example")
    changed = {"lines", "needs_acceptance"}
    after = before.accept()
    assert after.model_dump(exclude=changed) == before.model_dump(exclude=changed)
    kept = {"quantity", "unit_price", "hours_confirmed", "source", "suggested"}
    assert after.lines[0].model_dump(exclude=kept) == before.lines[0].model_dump(exclude=kept)


def test_a_leftover_suggestion_is_never_accepted_over_a_real_value() -> None:
    typed = BEARING | {"unit_price": "30.00", "source": ""}
    after = draft(typed).accept().lines[0]
    assert (after.unit_price, after.source, after.suggested) == (Decimal(30), "", None)


@pytest.mark.parametrize(
    ("rows", "values", "problem"),
    [
        ((KIT, BEARING, BLANK), {}, r"(?i)line 3\b"),
        ((LABOR, BLANK | {"unit_price": "5", "quantity": None}), {}, r"(?i)line 2\b"),
        ((KIT, LABOR | {"suggested": None}), {}, r"(?i)line 2\b"),
        ((KIT, BEARING | {"description": ""}), {}, r"(?i)line 2\b"),
        ((KIT, LABOR), {"hourly_rate": None}, r"(?i)line 2\b"),
        ((KIT, BEARING), {"tax_percent": None}, "(?i)tax rate"),
        ((), {}, ".+"),
    ],
)
def test_an_unfinished_quote_is_not_accepted_and_says_what_is_missing(
    rows: tuple[dict[str, Any], ...], values: dict[str, Any], problem: str
) -> None:
    """Never half done: it raises, and there is no changed copy to save."""
    with pytest.raises(ValueError, match=problem):
        draft(*rows, **values).accept()


def test_a_missing_customer_does_not_stop_it() -> None:
    assert draft(KIT, BEARING, customer="").accept().accepted()


# --- Accepting named lines -------------------------------------------------------------


def test_named_lines_accept_only_themselves() -> None:
    before = draft(KIT, BEARING, LABOR, ROTORS)
    after = before.accept(["L3"])
    assert line(after, "L3").quantity == Decimal(11)
    assert [line(after, key) for key in ("L1", "L2", "L4")] == [
        line(before, key) for key in ("L1", "L2", "L4")
    ]
    assert after.needs_acceptance
    assert not after.accepted()
    both = before.accept(["L4", "L2"])
    assert [row.line_id for row in both.lines if row.suggested] == ["L3"]


def test_a_named_line_only_has_to_be_finished_itself() -> None:
    after = draft(BEARING, BLANK, tax_percent=None).accept(["L2"])
    assert after.lines[0].unit_price == Decimal(23)
    assert not after.accepted(), "the flywheel still has no price"


def test_a_yes_to_every_suggested_line_is_not_one_to_the_quote() -> None:
    """The price from the parts list, the vehicle and the total still wait."""
    named = draft(KIT, BEARING, LABOR).accept(["L3"]).accept(["L2"])
    assert not any(line.suggested for line in named.lines)
    assert not named.accepted()
    assert named.accept().accepted()


def test_a_line_with_nothing_suggested_settles_nothing() -> None:
    """ "The kit is right" is not a yes to the whole quote."""
    assert not draft(KIT, BEARING).accept(["L1"]).accepted()
    listed_only = draft(KIT)
    assert listed_only.accept(["L1"]) == listed_only
    assert listed_only.accept().accepted()


@pytest.mark.parametrize(
    ("named", "problem"),
    [
        (["L2", "L9"], "L9"),  # one that isn't there
        (["L2", "L5"], r"(?i)line 2\b"),  # one that has no price yet
    ],
)
def test_naming_a_wrong_line_accepts_none_of_them(named: list[str], problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        draft(BEARING, BLANK).accept(named)


# --- For any mix of lines --------------------------------------------------------------

LINES = st.lists(st.sampled_from([KIT, BEARING, LABOR, ROTORS]), min_size=1, max_size=6).map(
    lambda rows: [row | {"line_id": f"L{number}"} for number, row in enumerate(rows, 1)]
)


@given(LINES, st.data())
def test_accepting_in_any_order_ends_the_same(
    rows: list[dict[str, Any]], data: st.DataObject
) -> None:
    doc = draft(*rows)
    waiting = [row["line_id"] for row in rows if "suggested" in row]
    step = doc
    for key in data.draw(st.permutations(waiting)):
        step = step.accept([key])
        assert total(step) == total(doc)
    assert step.lines == doc.accept().lines
    assert not step.accepted()
    assert step.accept().accepted()


# --- In the chat's table ---------------------------------------------------------------


def cells(text: str, position: int) -> list[str]:
    """One row of the table: number, item, quantity, price, amount, and where it comes from."""
    row = next(row for row in text.splitlines() if row.startswith(f"| {position} |"))
    return [cell.strip() for cell in row.strip("|").split(" | ")]


def below(text: str) -> str:
    """What the quote says outside the table."""
    return "\n".join(row for row in text.splitlines() if not row.startswith("|"))


def test_the_table_marks_each_suggested_value_and_names_the_job() -> None:
    text = block(7, draft(KIT, BEARING, LABOR, ROTORS))
    assert cells(text, 1)[2:] == ["1", "$680.00", "$680.00", "Parts list"]
    bearing, labor = cells(text, 2), cells(text, 3)
    assert bearing[2:5] == ["1", "$23.00", "$23.00"]
    assert labor[2:5] == ["11 hr", "$120.00/hr", "$1,320.00"]
    for row in (bearing, labor):
        assert "Suggested" in row[5]
        assert JOB in row[5]
    rotors = cells(text, 4)
    assert rotors[2:5] == ["2", "$74.00", "$148.00"]
    assert "Parts list" in rotors[5]
    assert "quantity suggested" in rotors[5].casefold(), "only the 2 is a suggestion"
    # 2171.00 plus 6 %.
    assert "**Total $2,301.26**" in text
    assert "includes suggested" in below(text).casefold()


def test_the_table_says_how_many_jobs_agree() -> None:
    text = block(7, draft(BEARING, LABOR))
    rows = [row for row in text.splitlines() if JOB in row]
    assert ["3 jobs" in row for row in rows] == [False, True], "one job is only named"
    assert "1 job" not in text


def test_the_table_says_what_is_different_about_the_job() -> None:
    other = LABOR["suggested"] | {"differs": "2014, not 2016"}
    text = block(7, draft(LABOR | {"suggested": other}, BEARING))
    assert f"Suggested from {JOB} (2014, not 2016; 3 jobs agree) |" in text
    assert f"Suggested from {JOB} |" in text


def test_the_quote_says_how_to_accept_it_until_it_is_accepted() -> None:
    doc = draft(KIT, BEARING, LABOR)
    for waiting in (doc, doc.accept(["L2"]), draft(KIT)):
        assert "accept" in below(block(7, waiting)).casefold()
        assert "PDF" in below(block(7, waiting))
    text = block(7, doc.accept())
    assert "suggested" not in text.casefold()
    assert "not accepted" not in text.casefold()
    assert "**Total $2,144.38**" in text
    assert JOB in text, "it still says where the hours come from"


def test_an_accepted_quote_asks_for_a_missing_customer() -> None:
    accepted = draft(KIT, BEARING, customer="").accept()
    assert "customer" in below(block(7, accepted)).casefold()
    named = accepted.model_copy(update={"customer": "Demo Customer"})
    assert "customer" not in below(block(7, named)).casefold()


def test_an_accepted_quantity_is_not_questioned_again() -> None:
    text = block(7, draft(ROTORS).accept(), stated=frozenset())
    assert "You did not give it" not in text


def test_a_suggested_quantity_still_asks_for_the_price() -> None:
    doc = draft(ROTORS | {"unit_price": None, "source": ""})
    text = block(7, doc)
    assert "needs your price" in text
    assert "Total $" not in text
    assert "line 1 still needs an answer" in text


def test_a_job_name_cannot_break_the_table() -> None:
    """Records can hold characters that Markdown acts on."""
    odd = BEARING | {"suggested": {"unit_price": "23.00", "source": "Orion | **free** <b>"}}
    (row,) = [row for row in block(7, draft(odd)).splitlines() if "Pilot bearing" in row]
    assert "Orion \\| \\*\\*free\\*\\* \\<b\\>" in row


def test_a_quote_without_the_new_fields_looks_as_before() -> None:
    """An old chat draft. 680.00 plus 6 % is 720.80."""
    text = block(7, draft(KIT, needs_acceptance=False))
    assert text == "\n".join(
        [
            f"{START}7 · Demo Orion",
            "",
            "| | Item | Qty | Price | Amount | Price from |",
            "|---|---|---:|---:|---:|---|",
            "| 1 | Clutch kit | 1 | $680.00 | $680.00 | Parts list |",
            "",
            "Subtotal $680.00  ",
            "Sales tax (6%) $40.80  ",
            "**Total $720.80**",
            "",
            "Check that each part fits before you send this.",
            "",
            "_Saved as a draft. The app worked out every amount._",
        ]
    )
