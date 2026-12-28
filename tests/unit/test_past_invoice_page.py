"""What the page for past invoices says, and its empty example file. See quickbooks.test.mjs."""

import re

import pytest

from estimator.workspace.quickbooks import READ, read_invoices
from tests.conftest import REPO_ROOT
from tests.unit.test_shop_owner_voice import PAGES


def pages() -> str:
    return "\n".join(path.read_text() for path in PAGES)


def test_the_page_says_what_is_read_before_a_file_is_chosen() -> None:
    page = " ".join(pages().split())
    assert (
        "Customer columns are not read. The items, descriptions and the vehicle are kept, so check"
        " them for names."
    ) in page
    assert "<b>Use invented invoices only for now.</b>" in page
    assert "A saved invoice can be left out, but it can't be deleted or replaced." in page


@pytest.mark.parametrize(
    "sentence",
    [
        "The file needs the layout of the example file, with dates like 2026-03-31.",
        "An ordinary QuickBooks export has another layout, so it has to be changed first.",
        "Before you give an export to anyone for that, delete the customer columns, and take names,"
        " addresses, phone numbers, e-mail addresses, VINs and license plates out of the"
        " descriptions.",
        "Don't open the finished file in Excel and save it, because that changes the dates.",
        "Quotes suggest prices and hours from the saved invoices that you haven't left out.",
    ],
)
def test_the_page_says_what_the_file_needs(sentence: str) -> None:
    assert sentence in " ".join(pages().split())


def test_no_sentence_about_a_file_leads_to_excel() -> None:
    """ "CSV UTF-8" is a name in the menu of Excel, which changes the dates."""
    with pytest.raises(ValueError, match="without Excel"):
        read_invoices("invoice_number\ufffd\r\n")


def test_the_example_on_the_page_is_the_documented_one_and_can_be_read() -> None:
    """It is text in the page, because the repository refuses every CSV file."""
    layout = (REPO_ROOT / "docs" / "workspace.md").read_text()
    (headings,) = re.findall("^invoice_number,.*$", layout, flags=re.M)
    assert set(headings.split(",")) == set(READ), "every column that is read, and no other"
    with pytest.raises(ValueError, match="There are no invoices in this file"):
        read_invoices(headings + "\r\n")
    assert headings in pages()


def test_the_page_uses_the_steps_that_are_tested() -> None:
    using = [
        path.name for path in PAGES if re.search(r'from "\./quickbooks\.js"', path.read_text())
    ]
    assert using
