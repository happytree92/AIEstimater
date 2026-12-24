"""What the page for past invoices says, and its empty example file. See quickbooks.test.mjs."""

import re

import pytest

from estimator.workspace.quickbooks import READ, read_invoices
from tests.conftest import REPO_ROOT
from tests.unit.test_shop_owner_voice import PAGES


def pages() -> str:
    return "\n".join(path.read_text() for path in PAGES)


def test_the_page_says_what_is_read_before_a_file_is_chosen() -> None:
    promise = "Customer columns are not read. Descriptions are kept, so check them for names."
    assert promise in pages()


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
