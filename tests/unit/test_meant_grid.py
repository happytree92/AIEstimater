"""Every combination of items and phrasings, instead of examples (ADR-0039, D-087).

Four review rounds fixed one sentence and broke another. Here the sentences are built from
their meaning, so the right answer is known: a number may go on the line it was said about,
and never on any other line.
"""

from collections.abc import Iterator
from itertools import permutations, product
from random import Random

import pytest

from estimator.engine.preview import Kind
from estimator.tools.meant import wrong_line
from estimator.tools.stated import stated_hours, stated_price
from estimator.workspace.documents import Entry

CAR = "2015 Ford Mustang GT"
# What the user calls it, and the line it means.
PARTS = {
    "clutch kit": "Clutch kit",
    "flywheel": "Flywheel",
    "front brake pads": "Front brake pads",
    "rear main seal": "Rear main seal",
}
STRANGERS = ("hose clamp", "slave cylinder")  # not on the quote
JOBS = {"clutch": "clutch", "front brake": "front brake", "exhaust": "exhaust"}
JOB_NAMES = ("Replace {}", "{} replacement", "{} job", "Remove and replace {}")

ONE_PRICE = (
    "The {} costs me $40",
    "$40 for the {}",
    "{}: $40",
    "{} $40",
    "The {} is $40, my cost",
    "I pay $40 for the {}",
    "Need a clutch job on a 2015 Mustang GT and the {} costs me $40",
    "My cost on the {} is $40",
)
TWO_FOR_ONE = (
    "The {} and {} cost me $40",
    "The {} and the {} cost me $40",
    "$40 for the {} and {}",
    "{} & {}: $40",
    "{} and {}, $40",
    "{}, {}: $40",
)
EACH = ("The {} and {} cost me $40 each", "The {} and the {} are $40 each")
TWO_PRICES = (
    "The {} costs me $40 and the {} costs me $50",
    "{} $40, {} $50",
    "{}: $40\n{}: $50",
    "- {}: $40\n- {}: $50",
    "$40 for the {} and $50 for the {}",
)
ONE_TIME = (
    "10 hours for the {}",
    "{}: 10 hours",
    "10 hours to replace the {}",
    "10 hours for the {} replacement",
    "10 hours for the {} installation",
    "10 hours for the {} job",
    "{} job, 10 hours",
    "Use 10 hours on the {}",
)
SHARED_TIME = (
    "10 hours for the {} and {}",
    "10 hours for the {} and {} replacement",
    "10 hours for the {} and {} installation",
    "10 hours for the {} and the {} job",
    "{} and {}, 10 hours",
    "{} and {} replacement, 10 hours",
    "10 hours for the {}, {}",
)
TWO_TIMES = (
    "10 hours for the {} and 2 hours for the {}",
    "{} 10 hours, {} 2 hours",
    "10 hours for the {} replacement\n2 hours for the {} replacement",
)


def line(name: str, kind: Kind) -> Entry:
    return Entry(line_id=name, kind=kind, description=name, taxable=True)


def quotes() -> Iterator[list[Entry]]:
    """The same parts, with labour lines named in every mix of the usual ways."""
    for wordings in product(JOB_NAMES, repeat=len(JOBS)):
        named = [w.format(job).capitalize() for w, job in zip(wordings, JOBS.values(), strict=True)]
        parts = [line(name, "part") for name in PARTS.values()]
        yield parts + [line(name, "labour") for name in named]


def price_goes_on(said: str, words: str, lines: list[Entry]) -> set[str]:
    found = set()
    for target in lines:
        if target.kind != "part":
            continue
        try:
            _, _, each, about = stated_price(words, [said], target.description)
        except ValueError:
            continue
        others = [other for other in lines if other is not target]
        if wrong_line(about, target, others, CAR, each=each) is None:
            found.add(target.description)
    return found


def hours_go_on(said: str, words: str, lines: list[Entry]) -> set[str]:
    found = set()
    for target in lines:
        if target.kind != "labour":
            continue
        try:
            about = stated_hours(words, [said], target.description)[2]
        except ValueError:
            continue
        others = [other for other in lines if other is not target]
        if wrong_line(about, target, others, CAR) is None:
            found.add(target.description)
    return found


def job_line(job: str, lines: list[Entry]) -> str:
    (found,) = [
        each.description
        for each in lines
        if each.kind == "labour" and JOBS[job] in each.description.lower()
    ]
    return found


@pytest.mark.parametrize("phrase", ONE_PRICE)
def test_one_price(phrase: str) -> None:
    for lines in quotes():
        for item, target in PARTS.items():
            assert price_goes_on(phrase.format(item), "$40", lines) == {target}, item
        for item in STRANGERS:
            assert price_goes_on(phrase.format(item), "$40", lines) == set(), item


@pytest.mark.parametrize("phrase", TWO_FOR_ONE)
def test_one_price_for_two_items_goes_nowhere(phrase: str) -> None:
    for lines in quotes():
        for pair in permutations(PARTS, 2):
            assert price_goes_on(phrase.format(*pair), "$40", lines) == set(), pair


@pytest.mark.parametrize("phrase", [p for p in TWO_FOR_ONE if "and" in p or "&" in p])
def test_an_unknown_item_joined_by_and_goes_nowhere(phrase: str) -> None:
    lines = next(quotes())
    for known in PARTS:
        for stranger in STRANGERS:
            for pair in ((known, stranger), (stranger, known)):
                assert price_goes_on(phrase.format(*pair), "$40", lines) == set(), pair


@pytest.mark.parametrize("phrase", EACH)
def test_a_price_each_fits_both(phrase: str) -> None:
    lines = next(quotes())
    for pair in permutations(PARTS, 2):
        expected = {PARTS[item] for item in pair}
        assert price_goes_on(phrase.format(*pair), "$40 each", lines) == expected, pair


@pytest.mark.parametrize("phrase", TWO_PRICES)
def test_two_prices_stay_apart(phrase: str) -> None:
    lines = next(quotes())
    for first, second in permutations(PARTS, 2):
        said = phrase.format(first, second)
        assert price_goes_on(said, "$40", lines) == {PARTS[first]}, said
        assert price_goes_on(said, "$50", lines) == {PARTS[second]}, said


@pytest.mark.parametrize("phrase", ONE_TIME)
def test_one_time(phrase: str) -> None:
    for lines in quotes():
        for job in JOBS:
            assert hours_go_on(phrase.format(job), "10 hours", lines) == {job_line(job, lines)}


@pytest.mark.parametrize("phrase", SHARED_TIME)
def test_one_time_for_two_jobs_goes_nowhere(phrase: str) -> None:
    for lines in quotes():
        for pair in permutations(JOBS, 2):
            assert hours_go_on(phrase.format(*pair), "10 hours", lines) == set(), pair


@pytest.mark.parametrize("phrase", TWO_TIMES)
def test_two_times_stay_apart(phrase: str) -> None:
    for lines in quotes():
        for first, second in permutations(JOBS, 2):
            said = phrase.format(first, second)
            assert hours_go_on(said, "10 hours", lines) == {job_line(first, lines)}, said
            assert hours_go_on(said, "2 hours", lines) == {job_line(second, lines)}, said


def test_a_part_never_takes_the_price_of_the_work() -> None:
    for phrase in (
        "$40 for the {} replacement",
        "$40 for the {} installation",
        "The {} job is $40",
        "The {} and labour is $40",
        "{} and labour, $40",
        "Labour on the {} is $40",
    ):
        for lines in quotes():
            for item in PARTS:
                assert price_goes_on(phrase.format(item), "$40", lines) == set(), (phrase, item)


JOINS = ["{} and {}", "{} and the {}", "{} & {}", "{} plus {}", "{}, {}", "{} as well as {}"]
JOINS += ["{} along with the {}", "{} with the {}", "{} and also the {}", "{} (and the {})"]
JOINS += ["{} and then the {}", "{} + {}"]
ENDINGS = ["", " should do it", " should cover it", " should be enough", " please", " all in"]
ENDINGS += [" total", " in total", " altogether", " for everything", ", that's it", " I think"]
EXTRA_PRICE = ["Need a {}: $40", "I need the {}, $40", "It is $40 for the {}"]
EXTRA_PRICE += [f"{who} cost on the {{}} is $40" for who in ("Dealer", "Shop", "Supplier")]
EXTRA_PRICE += ["Need a {}: my cost is $40", "What I pay for the {} is $40", "$40 covers the {}"]
EXTRA_PRICE += ["The price for the {} is $40", "Need a {}, it costs me $40", "Cost of the {}: $40"]
EXTRA_PRICE += ["Price on the {} is $40"]
EXTRA_TIME = ["The {} will take 10 hours", "It needs 10 hours for the {}", "Put 10 hours on the {}"]
EXTRA_TIME += ["Need a {}: labour is 10 hours", "Labour on the {} is 10 hours"]
EXTRA_TIME += ["Book time for the {} is 10 hours", "Labour for the {}: 10 hours"]
EXTRA_TIME += ["The {} takes 10 hours", "The {} is 10 hours"]


@pytest.mark.parametrize("join", JOINS)
def test_any_phrase_with_two_items_goes_nowhere(join: str) -> None:
    """Built from the one-item phrases, so that no pairing depends on someone thinking of it."""
    pick = Random(11)  # noqa: S311 - a repeatable sample, not a secret
    mixes = list(quotes())
    wrong = []
    for ending in ENDINGS:
        for phrase in (*ONE_PRICE, *EXTRA_PRICE):
            for pair in permutations(PARTS, 2):
                said = phrase.format(join.format(*pair)) + ending
                if found := price_goes_on(said, "$40", pick.choice(mixes)):
                    wrong.append((said, found))
        for phrase in (*ONE_TIME, *EXTRA_TIME):
            for pair in permutations(JOBS, 2):
                said = phrase.format(join.format(*pair)) + ending
                if found := hours_go_on(said, "10 hours", pick.choice(mixes)):
                    wrong.append((said, found))
    assert not wrong, f"{len(wrong)}: {wrong[:: max(1, len(wrong) // 12)]}"


@pytest.mark.parametrize("ending", ENDINGS)
def test_an_ending_never_moves_a_number(ending: str) -> None:
    lines = next(quotes())
    for item, target in PARTS.items():
        for phrase in (*ONE_PRICE, *EXTRA_PRICE):
            said = phrase.format(item) + ending
            assert price_goes_on(said, "$40", lines) <= {target}, said
    for job in JOBS:
        for phrase in (*ONE_TIME, *EXTRA_TIME):
            said = phrase.format(job) + ending
            assert hours_go_on(said, "10 hours", lines) <= {job_line(job, lines)}, said


BEFORE = ["", "Ok, ", "So ", "Thanks. ", "Clutch job on a 2015 Mustang GT. ", "Need it Friday. "]
BEFORE += ["The customer pays by card. ", "It's leaking oil. ", "Replace the clutch, "]
BEHIND = ("", " please", ", thanks", ". The customer pays by card", " and call me", "!")


def test_ordinary_clutter_never_moves_a_number() -> None:
    """The same sentences inside longer messages. Asking is fine. The wrong line is not."""
    pick = Random(7)  # noqa: S311 - a repeatable sample, not a secret
    lines = list(quotes())
    accepted = asked = 0
    for _ in range(3000):
        quote, before, behind = pick.choice(lines), pick.choice(BEFORE), pick.choice(BEHIND)
        parts, jobs = pick.sample(list(PARTS), 2), pick.sample(list(JOBS), 2)
        kind = pick.randrange(6)
        if kind == 0:
            said, right = pick.choice(ONE_PRICE).format(parts[0]), {PARTS[parts[0]]}
        elif kind == 1:
            said, right = pick.choice(TWO_FOR_ONE).format(*parts), set()
        elif kind == 2:
            said, right = pick.choice(ONE_PRICE).format(pick.choice(STRANGERS)), set()
        elif kind == 3:
            said, right = pick.choice(TWO_PRICES).format(*parts), {PARTS[parts[0]]}
        elif kind == 4:
            said, right = pick.choice(ONE_TIME).format(jobs[0]), {job_line(jobs[0], quote)}
        else:
            said, right = pick.choice(SHARED_TIME).format(*jobs), set()
        message = before + said + behind
        if kind < 4:
            found = price_goes_on(message, "$40", quote)
        else:
            found = hours_go_on(message, "10 hours", quote)
        assert found <= right, message
        accepted += bool(found)
        asked += found != right
    assert asked < accepted / 10, "too many needless questions"
