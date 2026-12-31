"""A line from a job list is taxed and checked like any other line (changes 2.7 and 3.0b).

The shop, its records and the scripted model are those of `test_similar_jobs.py`. Invented data.
"""

from tests.integration import test_similar_jobs as similar
from tests.integration.test_fit import OLDER, doubts, waits_for_the_fit
from tests.integration.test_missing_rates import set_shop
from tests.integration.test_quote_chat import add, new
from tests.integration.test_similar_jobs import MUSTANG, Garage, job, labor, newest, start, tell

shop = similar.shop
SAVE = "Save this as my clutch list"
USE = "Use my clutch list"


def with_a_list(shop: Garage, car: dict[str, str]) -> str:
    """A second quote for the same work and vehicle, filled from the list."""
    known = job(car, "Clutch")
    said = f"Clutch on a {car['year']} Mustang GT"
    start(shop, said, [known, add(new("part", "Pilot bearing"), labor("Replace clutch"))])
    tell(shop, SAVE, [("save_job_list", {"owner_words": SAVE})])
    assert "use my clutch list" in start(shop, said, [known]), "no engine, so it only offers it"
    reply = tell(shop, USE, [("use_job_list", {"owner_words": USE})])
    assert [line["kind"] for line in newest(shop).saved()["document"]["lines"]] == [
        "part",
        "labour",
    ]
    return reply


def test_labor_from_a_list_follows_the_tax_setting(shop: Garage) -> None:
    set_shop(shop, tax_labor=False)
    with_a_list(shop, MUSTANG)
    saved = newest(shop).saved()["document"]["lines"]
    assert [line["taxable"] for line in saved] == [True, False]


def test_a_part_from_a_list_that_came_from_another_year_asks_about_the_fit(shop: Garage) -> None:
    assert doubts(with_a_list(shop, MUSTANG)) == ""
    assert "ilot bearing" in doubts(with_a_list(shop, OLDER))
    waits_for_the_fit(newest(shop))
