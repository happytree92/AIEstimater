"""Exercise the actual suggestion validator and pricing engine with synthetic jobs only."""

import argparse
import asyncio
import json
import os
import re
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException

from estimator.api.services import Services
from estimator.engine.preview import Draft, Kind, Line, preview
from estimator.observability.llm_calls import LlmCallRecord
from estimator.orchestrator.llm import (
    AnthropicLlmClient,
    Final,
    LlmClient,
    LlmEvent,
    LlmRequest,
    LlmResult,
    TextDelta,
)
from estimator.orchestrator.profiles import ProfileRegistry
from estimator.workspace.suggest import Brief, Suggestions, research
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
    brief: str
    expected: tuple[Expected, ...]
    total: str
    replay: tuple[tuple[Kind, str], ...]


# The brief is the only case input to the provider. Approved quantities, synthetic
# selling prices and expected totals stay here. All labour is confirmed at 80/hr.
JOBS = (
    Job(
        "intake",
        "Install a customer-supplied cold air intake and supply replacement clamps.",
        (
            Expected("customer_supplied", "cold air intake", "1"),
            Expected("part", "clamp", "2", "5.00"),
            Expected("labour", "install", "1.5"),
        ),
        "137.80",
        (("customer_supplied", "CAI"), ("part", "Hose clamp"), ("labour", "Install intake")),
    ),
    Job(
        "gearbox",
        "Replace the transmission filter and pan gasket. Include removal labour.",
        (
            Expected("part", "filter", "1", "25.00"),
            Expected("part", "gasket", "1", "15.00"),
            Expected("labour", "removal", "2"),
        ),
        "212.00",
        (("part", "Gearbox filter"), ("part", "Pan gasket"), ("labour", "Pan removal")),
    ),
    Job(
        "boost",
        "Fit a new blow-off valve and replace the vacuum hose. Include labour.",
        (
            Expected("part", "bov", "1", "100.00"),
            Expected("part", "hose", "2.5", "4.00"),
            Expected("labour", "fitment", "1"),
        ),
        "201.40",
        (("part", "Blow-off valve"), ("part", "Vacuum hose"), ("labour", "Valve fitment")),
    ),
)


@dataclass
class Recorder:
    calls: list[LlmCallRecord] = field(default_factory=list)

    async def record(self, call: LlmCallRecord) -> None:
        self.calls.append(call)


class Replay:
    def __init__(self, job: Job) -> None:
        self.job = job

    async def stream(self, request: LlmRequest) -> AsyncIterator[LlmEvent]:
        items = [
            {"kind": kind, "description": description} for kind, description in self.job.replay
        ]
        yield TextDelta(json.dumps({"items": items}))
        yield Final(LlmResult("end_turn", request.model, None))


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


def score(job: Job, suggestions: Suggestions) -> Score:
    """Match each required item once. Do not assign prices to unknown proposals."""
    remaining = list(job.expected)
    lines = []
    required = [p for p in suggestions.items if not p.optional]
    for index, item in enumerate(required):
        words = terms(item.description)
        candidates = [e for e in remaining if e.kind == item.kind and terms(e.keywords) <= words]
        if len(candidates) != 1:
            continue
        expected = candidates[0]
        remaining.remove(expected)
        lines.append(
            Line(
                line_id=str(index),
                kind=item.kind,
                description=item.description,
                quantity=Decimal(expected.quantity),
                taxable=True,
                hours_confirmed=item.kind == "labour",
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


async def evaluate(client: LlmClient | None = None) -> int:
    profile = ProfileRegistry.load(Path(__file__).resolve().parents[1]).profiles["estimator"]
    if not profile.spec.enabled:
        print("Estimator profile is disabled.")
        return 2
    recorder = Recorder()
    total_hits = total_expected = total_proposed = failures = scored = 0
    print("Synthetic jobs | " + ("live provider" if client else "offline replay"))
    for job in JOBS:
        services = Services(recorder=recorder, llm=client or Replay(job))
        brief = Brief(vehicle="Example performance coupe", brief=job.brief)
        try:
            suggestions, sources, _ = await research(services, profile, brief, "")
        except HTTPException as error:
            # Never include provider response text or credentials in output.
            print(job.name, "request rejected or unavailable", error.status_code)
            failures += 1
            if client:
                break
            continue
        result = score(job, suggestions)
        scored += 1
        total_expected += result.expected
        total_hits += result.hits
        total_proposed += result.proposed
        failures += int(not result.passed)
        error_text = "unpriced" if result.total_error is None else f"{result.total_error:.2f}%"
        print(
            job.name,
            f"matched {result.hits}/{result.expected}",
            f"proposed {result.proposed}",
            f"total error {error_text}",
            f"sources {len(sources)}",
            f"{recorder.calls[-1].latency_ms} ms",
        )
    print(f"Scored {scored}/{len(JOBS)} jobs | Attempted {len(recorder.calls)}")
    precision = f"{total_hits / total_proposed:.1%}" if total_proposed else "n/a"
    recall = f"{total_hits / total_expected:.1%}" if total_expected else "n/a"
    print(f"Scored jobs only | Precision {precision} | Recall {recall} | Failed {failures}")
    if client:
        print(
            f"Calls {len(recorder.calls)}"
            f" | Input tokens {sum(c.input_tokens or 0 for c in recorder.calls)}"
            f" | Output tokens {sum(c.output_tokens or 0 for c in recorder.calls)}"
        )
    return int(bool(failures))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use the dedicated paid evaluation key")
    options = parser.parse_args(argv)
    client = None
    if options.live:
        key = os.getenv("ANTHROPIC_API_KEY_EVALS")
        if not key:
            print("Live evaluation requires ANTHROPIC_API_KEY_EVALS.")
            return 2
        client = AnthropicLlmClient(key, max_retries=0)
    return asyncio.run(evaluate(client))


if __name__ == "__main__":
    raise SystemExit(main())
