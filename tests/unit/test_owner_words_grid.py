"""Every combination of items and phrasings, instead of examples (ADR-0042, D-087).

The sentences are built from their meaning, so the right answer is known. A number that the
owner gave for one line of the quote goes on that line, and on no other, whichever line the AI
picks. A total for two lines goes on neither. Phrases that the lists before 2.6 refused are here
too, so that being careful never means asking again.
"""

from collections.abc import Iterator
from itertools import permutations, product
from typing import Literal

import pytest

from estimator.engine.preview import Kind
from estimator.tools.owner_words import clash, read
from estimator.workspace.documents import Entry

type What = Literal["hours", "supplier_cost", "selling_price"]

# What the owner calls it, and the line it means.
PARTS = {
    "clutch kit": "Clutch kit",
    "flywheel": "Flywheel",
    "front brake pads": "Front brake pads",
    "rear main seal": "Rear main seal",
}
JOBS = {"clutch": "clutch", "front brake": "front brake", "exhaust": "exhaust"}
JOB_NAMES = ("Replace {}", "{} replacement", "{} job", "Remove and replace {}")

ONE_COST = (
    "The {} costs me $40",
    "{}: $40, my cost",
    "The {} is $40, my cost",
    "I pay $40 for the {}",
    "Need a clutch job on a 2015 Mustang GT and the {} costs me $40",
    "My cost on the {} is $40",
    "{} runs me 40",
    "i can get the {} for 40",
    "they charge me 40 for the {}",
)
ONE_PRICE = (
    "$40 for the {}",
    "{} $40",
    "{}, $40",
    "charge them 40 for the {}",
    "sell the {} for 40",
    "lets go 40 on the {}",
    "I want 40 for the {}",
    "{} is 40 to the customer",
    "Need the {}. $40 for that",
)
TWO_FOR_ONE = (
    "The {} and {} are $40",
    "The {} and the {} are $40",
    "$40 for the {} and {}",
    "$40 for the {} and the {}",
    "{} & {}: $40",
    "{} and {}, $40",
    "{}, {}: $40",
    "{} + {} $40",
    "{} with the {}, 40",
    "Go 40 on the {} and the {}",
)
EACH = (
    "The {} and {} are $40 each",
    "The {} and the {} are 40 apiece",
    "40 each for the {} and the {}",
)
TWO_PRICES = (
    "The {} is $40 and the {} is $50",
    "{} $40, {} $50",
    "{} 40 {} 50",
    "{}: $40\n{}: $50",
    "- {}: $40\n- {}: $50",
    "$40 for the {} and $50 for the {}",
    "go 40 on the {} but 50 on the {}",
    "{} is 40, {} is 50, that's it",
)
ONE_TIME = (
    "10 hours for the {}",
    "{}: 10 hours",
    "{} 10",
    "10 hours to replace the {}",
    "10 hours for the {} job",
    "{} job, 10 hours",
    "Use 10 hours on the {}",
    "figure 10 on the {}",
    "the {} is a 10 hour job",
)
SHARED_TIME = (
    "10 hours for the {} and {}",
    "10 hours for the {} and the {} job",
    "{} and {}, 10 hours",
    "10 hours for the {}, {}",
    "{} and {} on the 2015 Mustang, 10 hours",
)
TWO_TIMES = (
    "10 hours for the {} and 2 hours for the {}",
    "{} 10 hours, {} 2 hours",
    "{} 10 and {} 2",
    "10 hours for the {}\n2 hours for the {}",
)
ENDINGS = ("", " please", ", thanks", ". The customer pays by card", " and call me", "!")


def line(name: str, kind: Kind) -> Entry:
    one = None if kind == "labour" else 1
    values = {"line_id": name, "kind": kind, "description": name, "taxable": True}
    return Entry.model_validate(values | {"quantity": None if one is None else str(one)})


def quotes() -> Iterator[list[Entry]]:
    """The same parts, with labor lines named in every mix of the usual ways."""
    for wordings in product(JOB_NAMES, repeat=len(JOBS)):
        named = [w.format(job).capitalize() for w, job in zip(wordings, JOBS.values(), strict=True)]
        parts = [line(name, "part") for name in PARTS.values()]
        yield parts + [line(name, "labour") for name in named]


def goes_on(said: str, words: str, kind: What, lines: list[Entry]) -> set[str]:
    """The lines that would take the number, if the AI picked them."""
    try:
        number = read(words, [said])
    except ValueError:
        return set()
    return {
        target.description
        for target in lines
        if (target.kind == "labour") == (kind == "hours")
        and clash(number, kind, target, [other for other in lines if other is not target]) is None
    }


def words_for(said: str, number: str) -> str:
    """The number as the owner wrote it, such as "$40" or "10"."""
    return next(word.strip(".,:") for word in said.split() if word.strip("$.,:!") == number)


def job_line(job: str, lines: list[Entry]) -> str:
    (found,) = [
        each.description
        for each in lines
        if each.kind == "labour" and JOBS[job] in each.description.lower()
    ]
    return found


@pytest.mark.parametrize("ending", ENDINGS)
@pytest.mark.parametrize("phrase", [*ONE_COST, *ONE_PRICE])
def test_one_price(phrase: str, ending: str) -> None:
    kind: What = "supplier_cost" if phrase in ONE_COST else "selling_price"
    lines = next(quotes())
    for item, target in PARTS.items():
        said = phrase.format(item) + ending
        assert goes_on(said, words_for(said, "40"), kind, lines) == {target}, said


@pytest.mark.parametrize("phrase", TWO_FOR_ONE)
def test_one_price_for_two_items_goes_nowhere(phrase: str) -> None:
    lines = next(quotes())
    for pair, ending in product(permutations(PARTS, 2), ENDINGS):
        said = phrase.format(*pair) + ending
        for kind in ("supplier_cost", "selling_price"):
            assert goes_on(said, words_for(said, "40"), kind, lines) == set(), said


@pytest.mark.parametrize("phrase", EACH)
def test_a_price_each_fits_both(phrase: str) -> None:
    lines = next(quotes())
    for pair in permutations(PARTS, 2):
        said, expected = phrase.format(*pair), {PARTS[item] for item in pair}
        assert goes_on(said, words_for(said, "40"), "selling_price", lines) == expected, said


@pytest.mark.parametrize("phrase", TWO_PRICES)
def test_two_prices_stay_apart(phrase: str) -> None:
    lines = next(quotes())
    for (first, second), ending in product(permutations(PARTS, 2), ENDINGS):
        said = phrase.format(first, second) + ending
        assert goes_on(said, words_for(said, "40"), "selling_price", lines) == {PARTS[first]}, said
        assert goes_on(said, words_for(said, "50"), "selling_price", lines) == {PARTS[second]}, said


@pytest.mark.parametrize("phrase", ONE_TIME)
def test_one_time(phrase: str) -> None:
    for lines in quotes():
        for job in JOBS:
            said, right = phrase.format(job), {job_line(job, lines)}
            assert goes_on(said, words_for(said, "10"), "hours", lines) == right, said


@pytest.mark.parametrize("phrase", SHARED_TIME)
def test_one_time_for_two_jobs_goes_nowhere(phrase: str) -> None:
    for lines in quotes():
        for pair in permutations(JOBS, 2):
            said = phrase.format(*pair)
            assert goes_on(said, words_for(said, "10"), "hours", lines) == set(), said


@pytest.mark.parametrize("phrase", TWO_TIMES)
def test_two_times_stay_apart(phrase: str) -> None:
    for lines in quotes():
        for first, second in permutations(JOBS, 2):
            said = phrase.format(first, second)
            assert goes_on(said, words_for(said, "10"), "hours", lines) == {job_line(first, lines)}
            assert goes_on(said, words_for(said, "2"), "hours", lines) == {job_line(second, lines)}


@pytest.mark.parametrize(
    "phrase",
    [
        "$40 for the {} replacement",
        "$40 for the {} installed",
        "The {} job is $40",
        "The {} and labor is $40",
        "{} and labour, $40",
        "$40 for the {} and labor",
        "Labor on the {} is $40",
    ],
)
def test_a_part_never_takes_the_price_of_the_work(phrase: str) -> None:
    lines = next(quotes())
    for item in PARTS:
        said = phrase.format(item)
        assert goes_on(said, "$40", "selling_price", lines) == set(), said
