"""Keep private matching separate from opt-in public technical research."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, Request
from pydantic import Field
from sqlalchemy import case, func, literal, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from estimator.api.services import Services
from estimator.db.models import AssistantEvent as Event
from estimator.db.models import Part, Shop
from estimator.engine.preview import Record
from estimator.orchestrator.cart_marks import is_pasted
from estimator.settings import Settings
from estimator.tools.private import Private
from estimator.workspace import evidence, history, references
from estimator.workspace.catalogue import normalize
from estimator.workspace.documents import Document, Notes, Preferences, saved
from estimator.workspace.suggest import IDENTIFIER, Brief, Suggestions, research

PASTED = (
    "This looks like a pasted parts cart. Take it out here. Only the chat window can read a cart."
)


class Public(Brief):
    provider: str = Field(max_length=20)
    component_review: bool = False
    guidance: Notes
    context: str = Field(default="", max_length=3000)


class Turn(Record):
    generation: int
    message: str = Field(min_length=1, max_length=1200)
    public: Public | None = None


async def preferences(db: AsyncSession) -> Preferences:
    row = await db.get(Shop, 1)
    return (
        saved(Preferences, row.preferences | (row.assistant or {}) | (row.pricing or {}))
        if row
        else Preferences()
    )


def available(settings: Settings, prefs: Preferences) -> str:
    if settings.local_only:
        return "local"
    if prefs.provider == "auto":
        return "anthropic" if settings.anthropic_api_key else "openai"
    return prefs.provider


def may_look_up(prefs: Preferences) -> bool:
    """Whether the chat may search the web, if there is an OpenAI key. It searches there only."""
    return prefs.provider in ("auto", "openai")


def month() -> datetime:
    return datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def used(db: AsyncSession) -> int:
    return (
        await db.scalar(
            select(func.count(Event.id)).where(Event.kind == "attempt", Event.created >= month())
        )
        or 0
    )


def refuse_cart(*texts: str) -> None:
    """A supplier's cart or its link goes to no provider and isn't stored (ADR-0049)."""
    if any(map(is_pasted, texts)):
        raise HTTPException(400, PASTED)


async def investigate(
    request: Request,
    brief: Brief,
    approved: Public | None = None,
    *,
    test: bool = False,
    tools: bool = False,
    synthesis: str = "",
) -> tuple[Suggestions, tuple[str, ...], str, dict[str, str | None]]:
    typed = (brief.vehicle, brief.brief, approved.context if approved else "")
    private = Private(typed)
    if any(private.clean(each) != each for each in typed):
        raise HTTPException(400, "Remove customer information before research.")
    services: Services = request.app.state.services
    settings: Settings = request.app.state.settings
    profile = request.app.state.profiles.profiles.get("estimator")
    if services.sessions is None or not profile or not profile.spec.enabled:
        raise HTTPException(503, "Research is unavailable.")
    async with services.sessions.begin() as db:
        await db.execute(text("SELECT pg_advisory_xact_lock(8040501)"))
        prefs = await preferences(db)
        provider = available(settings, prefs)
        if (
            provider == "local"
            or (provider == "openai" and not services.openai)
            or (provider == "anthropic" and not settings.anthropic_api_key)
        ):
            raise HTTPException(
                503, "Research is unavailable. Check provider configuration or use local lookup."
            )
        guidance = "" if test else prefs.guidance
        if (tools or synthesis) and provider != "openai":
            raise HTTPException(409, "OpenAI settings changed.")
        if approved and (provider != approved.provider or guidance != approved.guidance):
            raise HTTPException(409, "Settings changed. Reopen the assistant and review again.")
        context = approved.context if approved else ""
        refuse_cart(brief.vehicle, brief.brief, context, guidance)
        if any(
            IDENTIFIER.search(value) for value in (brief.vehicle, brief.brief, context, guidance)
        ):
            raise HTTPException(
                400, "Remove contact details and vehicle identifiers before research."
            )
        if await used(db) >= prefs.monthly_calls:
            raise HTTPException(429, "Monthly research limit reached. Local lookup is available.")
        db.add(Event(kind="attempt", data={"provider": provider}))
    model = None
    if provider == "openai" and services.openai:
        services = replace(services, llm=services.openai)
        model = settings.openai_model
    suggestions, sources, stamp = await research(
        services,
        profile,
        brief,
        guidance,
        context=context,
        model=model,
        tools=tools,
        synthesis=synthesis,
        request_id=getattr(request.state, "request_id", None),
    )
    return suggestions, sources, provider, stamp


async def local(
    db: AsyncSession,
    doc: Document,
    message: str,
    proposals: Suggestions | None = None,
    include: str = "",
    exclude_chain: str | None = None,
) -> dict[str, Any]:
    scope = doc.brief + " " + include + " " + message
    # Use suggestions as extra search hints only, never as evidence of completed work.
    hints = " ".join(p.description for p in proposals.items[:12]) if proposals else ""
    if "oil change" in evidence.components(scope):
        hints += " engine oil filter drain washer plug"
    words = history.work_terms(scope + " " + hints) - {
        "what",
        "should",
        "include",
        "about",
        "could",
        "suggest",
        "missing",
        "review",
        "this",
        "with",
        "from",
        "have",
        "that",
        "more",
        "here",
        "which",
        "would",
        "estimate",
        "planned",
        "item",
        "please",
        "gaps",
        "fitment",
    }
    terms = sorted(
        filter(None, {normalize(word) for word in words if len(word) >= 4 or word == "oil"}),
        key=lambda word: (
            word != "oil",
            word not in message.lower(),
            word not in doc.brief.lower(),
            -len(word),
            word,
        ),
    )[:8]
    items = []
    pages: list[dict[str, Any]] = []
    if terms:
        score = sum(
            (
                case(
                    (
                        Part.lookup.regexp_match(r"(^|[^a-z])oil(s)?([^a-z]|$)")
                        | Part.details["description"].as_string().regexp_match(r"(?i)\moil(s)?\M")
                        | Part.details["name"].as_string().regexp_match(r"(?i)\moil(s)?\M")
                        if word == "oil"
                        else Part.lookup.contains(word),
                        1,
                    ),
                    else_=0,
                )
                for word in terms
            ),
            start=literal(0),
        )
        for p in await db.scalars(
            select(Part.details)
            .where(score > 0)
            .order_by(score.desc(), Part.external_id)
            .limit(100)
        ):
            if not evidence.relevant(scope, p["description"] or p["name"]):
                continue
            items.append(
                {
                    "kind": "part",
                    "description": p["description"] or p["name"],
                    "code": p["sku"] or p["name"],
                    "unit": p["unit"],
                    "unit_price": p["price"],
                    "unit_cost": p["cost"],
                    "taxable": p["taxable"],
                    "catalogue_id": p["external_id"],
                }
            )
            if len(items) == 8:
                break
        for term in terms[:3]:
            hits = await references.lookup(db, references.Query(query=term[:160]))
            for hit in hits[:2]:
                if not any(
                    (page["id"], page["page"]) == (hit["id"], hit["page"]) for page in pages
                ):
                    pages.append(hit)
    checks = []
    seen = set()
    for i, entry in enumerate(doc.lines, 1):
        line = entry.accept()  # a suggested value is there to check, not missing
        key = (line.code or line.description).casefold()
        flags = ["check the suggested value"] if entry.suggested else []
        if key and key in seen:
            flags.append("possible duplicate")
        seen.add(key)
        if line.needs_review(doc.vehicle):
            flags.append("resolve fitment")
        if not line.description:
            flags.append("enter description")
        if line.kind == "labour":
            if not line.hours_confirmed or not line.quantity:
                flags.append("confirm hours")
            if doc.hourly_rate is None:
                flags.append("set hourly rate")
        elif line.kind != "customer_supplied" and (
            line.unit_price is None and (line.unit_cost is None or line.markup_percent is None)
        ):
            flags.append("enter cost and markup or price")
        if not line.quantity and line.kind != "labour":
            flags.append("enter quantity")
        if flags and not line.counts:
            flags.append("if needed, not in the total")
        if flags:
            checks.append(f"Line {i} · {line.description[:60]} — " + ", ".join(flags))
    rows = await history.records(db, exclude_chain=exclude_chain)
    matches = history.rank(
        await history.same_vehicle(db, rows, doc.car) if doc.car else [],
        doc.vehicle + " " + scope,
        for_draft=True,
        scope=scope,
    )
    if items:
        checks.append("Inventory candidates are wording matches. Confirm fitment before export.")
    invoices = {key: history.billed_work(review) for key, _, _, review in rows}
    for row in matches:
        row["components"] = sorted(
            {
                name
                for line in invoices[row["id"]]
                if evidence.relevant(scope, history.wording(line))
                for name in evidence.components(history.wording(line))
            }
        )
        row["unmatched"] = [line for line in row["unmatched"] if evidence.relevant(scope, line)]
        row["increases"] = [
            line for line in row["increases"] if evidence.relevant(scope, line["description"])
        ]
    return {"catalogue": items, "pages": pages, "checks": checks, "comparisons": matches}
