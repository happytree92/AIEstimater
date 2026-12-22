"""Exercise the actual suggestion validator and pricing engine with synthetic jobs only."""

import argparse
import asyncio
import json
import os
import re
from collections import Counter
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from estimator.api.services import Services
from estimator.engine.preview import ENGINE_VERSION, Draft, Kind, Line, preview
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
from estimator.orchestrator.profiles import Profile, ProfileRegistry
from estimator.workspace.openai_client import OpenAIClient
from estimator.workspace.suggest import Brief, Suggestions, research, review_payload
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
    # Stands in for the local lookup. Names come from the closed vocabulary in evidence.py.
    components: dict[str, list[str]]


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
        {"inventory": ["intake"], "history": ["intake"]},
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
        {"inventory": ["gearbox"], "history": ["gearbox"]},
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
        {"inventory": ["turbo"], "history": ["turbo", "intake"]},
    ),
)


@dataclass
class Recorder:
    calls: list[LlmCallRecord] = field(default_factory=list)

    async def record(self, call: LlmCallRecord) -> None:
        self.calls.append(call)


class Replay:
    def __init__(self, job: Job, *, review: bool) -> None:
        self.job = job
        self.review = review

    async def stream(self, request: LlmRequest) -> AsyncIterator[LlmEvent]:
        items = [
            {"kind": kind, "description": description} for kind, description in self.job.replay
        ]
        # Only the first request may ask for lookups. The review runs without web access.
        lookups = ["inventory", "history"] if self.review and request.research else []
        yield TextDelta(json.dumps({"items": items, "lookups": lookups}))
        yield Final(LlmResult("end_turn", None, None))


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


@dataclass
class Outcome:
    """What happened to one job. Never holds provider text."""

    job: str
    score: Score | None = None
    # A validation reason such as unsafe_text, or a provider reason such as provider_auth.
    failure: str | None = None
    # none, reviewed, or failed. A failed second request leaves the first reply in place.
    review: str = "none"
    sources: int = 0
    calls: list[LlmCallRecord] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.score is not None and self.score.passed and self.failure is None


def stops_batch(reason: str | None) -> bool:
    """The provider is unusable, so later jobs would only repeat the failure."""
    return reason == "timeout" or (reason or "").startswith("provider_")


async def run_job(
    job: Job, client: LlmClient, profile: Profile, provider: str, model: str | None
) -> Outcome:
    """Follow the workspace path. OpenAI may ask for one component review, Anthropic never."""
    recorder = Recorder()
    outcome = Outcome(job.name, calls=recorder.calls)
    services = Services(recorder=recorder, llm=client)
    brief = Brief(vehicle="Example performance coupe", brief=job.brief)
    try:
        suggestions, sources, _ = await research(
            services, profile, brief, "", model=model, tools=provider == "openai"
        )
        outcome.sources = len(sources)
        components: dict[str, list[str]] = {
            tool: names for tool, names in job.components.items() if tool in suggestions.lookups
        }
        if components:
            outcome.review = "failed"
            outcome.score = score(job, suggestions)
            suggestions, _, _ = await research(
                services,
                profile,
                brief,
                "",
                model=model,
                synthesis=review_payload(suggestions, components),
            )
            outcome.review = "reviewed"
        outcome.score = score(job, suggestions)
    except HTTPException:
        # Report the recorded reason only, never the response text or credentials.
        outcome.failure = recorder.calls[-1].error_type if recorder.calls else "not_sent"
    return outcome


def ratio(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def summarize(outcomes: Sequence[Outcome], profile: Profile, mode: str) -> dict[str, Any]:
    """Counts and identifiers only, so a report can be shared or committed."""
    calls = [call for outcome in outcomes for call in outcome.calls]
    scores = [outcome.score for outcome in outcomes if outcome.score]
    return {
        "mode": mode,
        "models": sorted({call.model_id for call in calls}),
        "served_models": sorted({call.served_model for call in calls if call.served_model}),
        "profile_version": profile.spec.version,
        "prompt_hashes": sorted({call.profile_hash for call in calls}),
        "engine_version": ENGINE_VERSION,
        "jobs": len(JOBS),
        "attempted": len(outcomes),
        "scored": len(scores),
        "passed": sum(outcome.passed for outcome in outcomes),
        "precision": ratio(sum(s.hits for s in scores), sum(s.proposed for s in scores)),
        "recall": ratio(sum(s.hits for s in scores), sum(s.expected for s in scores)),
        "rejections": dict(Counter(call.error_type for call in calls if call.error_type)),
        "calls": len(calls),
        "input_tokens": sum(call.input_tokens or 0 for call in calls),
        "output_tokens": sum(call.output_tokens or 0 for call in calls),
        "results": [
            {
                "job": outcome.job,
                "passed": outcome.passed,
                "failure": outcome.failure,
                "component_review": outcome.review,
                "matched": outcome.score.hits if outcome.score else None,
                "proposed": outcome.score.proposed if outcome.score else None,
                "expected": outcome.score.expected if outcome.score else None,
                "total_error_percent": f"{outcome.score.total_error:.2f}"
                if outcome.score and outcome.score.total_error is not None
                else None,
                "sources": outcome.sources,
                "latency_ms": sum(call.latency_ms for call in outcome.calls),
            }
            for outcome in outcomes
        ],
    }


async def evaluate(
    client: LlmClient | None = None,
    *,
    provider: str = "anthropic",
    model: str | None = None,
    report: Path | None = None,
) -> int:
    profile = ProfileRegistry.load(Path(__file__).resolve().parents[1]).profiles["estimator"]
    if not profile.spec.enabled:
        print("Estimator profile is disabled.")
        return 2
    mode = f"live {provider}" if client else "offline replay"
    print("Synthetic jobs | " + mode)
    outcomes: list[Outcome] = []
    for job in JOBS:
        outcome = await run_job(
            job, client or Replay(job, review=provider == "openai"), profile, provider, model
        )
        outcomes.append(outcome)
        if outcome.score is None:
            print(job.name, "no usable reply", outcome.failure)
        else:
            result = outcome.score
            error = "unpriced" if result.total_error is None else f"{result.total_error:.2f}%"
            print(
                job.name,
                f"matched {result.hits}/{result.expected}",
                f"proposed {result.proposed}",
                f"total error {error}",
                f"component review {outcome.review}",
                f"sources {outcome.sources}",
                f"{sum(call.latency_ms for call in outcome.calls)} ms",
            )
        if stops_batch(outcome.failure):
            break
    summary = summarize(outcomes, profile, mode)

    def percent(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.1%}"

    print(f"Scored {summary['scored']}/{len(JOBS)} jobs | Attempted {summary['attempted']}")
    print(
        f"Scored jobs only | Precision {percent(summary['precision'])}"
        f" | Recall {percent(summary['recall'])}"
        f" | Failed {summary['attempted'] - summary['passed']}"
    )
    if client:
        print(
            f"Calls {summary['calls']} | Input tokens {summary['input_tokens']}"
            f" | Output tokens {summary['output_tokens']}"
            f" | Served by {', '.join(summary['served_models']) or 'unknown'}"
        )
    if report:
        report.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return int(summary["passed"] != len(JOBS))


KEYS = {"anthropic": "ANTHROPIC_API_KEY_EVALS", "openai": "OPENAI_API_KEY_EVALS"}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use the dedicated paid evaluation key")
    parser.add_argument("--provider", choices=sorted(KEYS), default="anthropic")
    parser.add_argument("--model", help="Exact model ID. Required for a live OpenAI run")
    parser.add_argument("--report", type=Path, help="Write counts and versions to this JSON file")
    options = parser.parse_args(argv)
    client: LlmClient | None = None
    if options.live:
        name = KEYS[options.provider]
        key = os.getenv(name)
        if not key:
            print(f"Live evaluation requires {name}.")
            return 2
        if options.provider == "openai":
            if not options.model:
                print("Choose the exact OpenAI model to evaluate with --model.")
                return 2
            client = OpenAIClient(key)
        else:
            client = AnthropicLlmClient(key, max_retries=0)
    return asyncio.run(
        evaluate(client, provider=options.provider, model=options.model, report=options.report)
    )


if __name__ == "__main__":
    raise SystemExit(main())
