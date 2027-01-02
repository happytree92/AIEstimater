"""Check three synthetic jobs with the chat's own line schema and the pricing engine.

No AI answers here. Scripted `add_lines` calls stand in for it, so nothing is sent or paid for.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from pydantic import ValidationError

from estimator.engine.preview import ENGINE_VERSION, Draft, Kind, Line, preview
from estimator.tools.schemas import AddLines, NewLine
from estimator.workspace.terms import vocabulary


@dataclass(frozen=True)
class Expected:
    kind: Kind
    keywords: str
    quantity: str
    price: str | None = None


@dataclass(frozen=True)
class Job:
    name: str
    expected: tuple[Expected, ...]
    total: str
    # Kind, description and quantity of each line in the call.
    replay: tuple[tuple[str, str, str], ...]


# Synthetic selling prices and totals stay here. All labour is confirmed at 80/hr.
JOBS = (
    Job(
        "intake",
        (
            Expected("customer_supplied", "cold air intake", "1"),
            Expected("part", "clamp", "2", "5.00"),
            Expected("labour", "install", "1.5"),
        ),
        "137.80",
        (
            ("customer_supplied", "CAI", "1"),
            ("part", "Hose clamp", "2"),
            ("labour", "Install intake", ""),
        ),
    ),
    Job(
        "gearbox",
        (
            Expected("part", "filter", "1", "25.00"),
            Expected("part", "gasket", "1", "15.00"),
            Expected("labour", "removal", "2"),
        ),
        "212.00",
        (
            ("part", "Gearbox filter", "1"),
            ("part", "Pan gasket", "1"),
            ("labour", "Pan removal", ""),
        ),
    ),
    Job(
        "boost",
        (
            Expected("part", "bov", "1", "100.00"),
            Expected("part", "hose", "2.5", "4.00"),
            Expected("labour", "fitment", "1"),
        ),
        "201.40",
        (
            ("part", "Blow-off valve", "1"),
            ("part", "Vacuum hose", "2.5"),
            ("labour", "Valve fitment", ""),
        ),
    ),
)


@dataclass(frozen=True)
class Score:
    hits: int
    proposed: int
    expected: int
    total_error: Decimal | None

    @property
    def passed(self) -> bool:
        return self.hits == self.proposed == self.expected and self.total_error == 0


def terms(text: str) -> set[str]:
    words = set(re.findall(r"[a-z0-9]+", vocabulary(text)))
    aliases = {
        "installation": "install",
        "fitment": "install",
        "fit": "install",
        "remove": "removal",
        "fitting": "install",
    }
    return {aliases.get(word, word.removesuffix("s")) for word in words}


def called(job: Job) -> AddLines:
    """The job's call, checked as the chat checks one. The AI never sends an hour or a price."""
    lines = [
        {"kind": kind, "description": text, "quantity": quantity, "part_id": "", "hours_words": ""}
        for kind, text, quantity in job.replay
    ]
    return AddLines.model_validate({"lines": lines})


def score(job: Job, call: AddLines) -> Score:
    """Match each required item once. Never give a price to an unknown line."""
    remaining = list(job.expected)
    lines: list[Line] = []
    required: list[NewLine] = [item for item in call.lines if not item.if_needed]
    for index, item in enumerate(required):
        words = terms(item.description)
        candidates = [e for e in remaining if e.kind == item.kind and terms(e.keywords) <= words]
        if len(candidates) != 1:
            continue
        expected = candidates[0]
        remaining.remove(expected)
        labour = item.kind == "labour"
        lines.append(
            Line(
                line_id=str(index),
                kind=item.kind,
                description=item.description,
                quantity=Decimal(expected.quantity if labour else item.quantity),
                taxable=True,
                hours_confirmed=labour,
                unit_price=Decimal(expected.price) if expected.price else None,
            )
        )
    error = None
    if lines and len(lines) == len(required):
        totals = preview(
            Draft(lines=tuple(lines), hourly_rate=Decimal("80"), tax_percent=Decimal("6"))
        ).totals
        if totals:
            expected_total = Decimal(job.total)
            error = abs(totals.total - expected_total) * 100 / expected_total
    return Score(len(lines), len(required), len(job.expected), error)


def main(jobs: Sequence[Job] = JOBS) -> int:
    print(f"Synthetic jobs | offline replay | engine {ENGINE_VERSION}")
    passed = 0
    for job in jobs:
        try:
            result = score(job, called(job))
        except ValidationError:
            print(job.name, "refused by the chat's schema")
            continue
        passed += result.passed
        error = "unpriced" if result.total_error is None else f"{result.total_error:.2f}%"
        print(
            job.name,
            f"matched {result.hits}/{result.expected}",
            f"proposed {result.proposed}",
            f"total error {error}",
        )
    print(f"Passed {passed}/{len(jobs)} jobs")
    return int(passed != len(jobs))


if __name__ == "__main__":
    raise SystemExit(main())
