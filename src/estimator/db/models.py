"""SQLAlchemy models. Every schema change ships as an Alembic migration (expand/contract).

See docs/data-model.md and ADR-0021.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Deterministic constraint and index names, so migrations can refer to them.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class LlmCall(Base):
    """One call to the model provider: the source of truth for cost and debugging.

    `request` and `response` hold the full bodies sent to and received from the
    provider. They contain user prompts, so they never go to logs (plan §2.3, §7.8).
    """

    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    purpose: Mapped[str] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(Text)
    profile_id: Mapped[str] = mapped_column(Text)
    profile_version: Mapped[int] = mapped_column(Integer)
    profile_hash: Mapped[str] = mapped_column(Text)
    model_id: Mapped[str] = mapped_column(Text)
    served_model: Mapped[str | None] = mapped_column(Text)
    provider_request_id: Mapped[str | None] = mapped_column(Text)
    user_ref: Mapped[str | None] = mapped_column(Text)
    conversation_ref: Mapped[str | None] = mapped_column(Text)
    stream: Mapped[bool]
    status: Mapped[str] = mapped_column(Text)
    stop_reason: Mapped[str | None] = mapped_column(Text)
    error_type: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cache_read_input_tokens: Mapped[int | None] = mapped_column(Integer)
    cache_creation_input_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer)
    ttft_ms: Mapped[int | None] = mapped_column(Integer)
    # Estimated cost in USD. Filled from M6; NUMERIC, never float.
    est_cost: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    request: Mapped[dict[str, Any]] = mapped_column(JSONB)
    response: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Foreign key to `estimates` is added by an expand migration when that table exists.
    estimate_id: Mapped[int | None] = mapped_column(BigInteger)


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    label: Mapped[str] = mapped_column(Text)


class Vehicle(Base):
    __tablename__ = "vehicles"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    label: Mapped[str] = mapped_column(Text)


class Estimate(Base):
    """One editable draft. Generation changes on every write, including export."""

    __tablename__ = "estimates"
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    vehicle_id: Mapped[int | None] = mapped_column(ForeignKey("vehicles.id"))
    ancestors: Mapped[list[dict[str, int]] | None] = mapped_column(JSONB)
    # The Open WebUI chat that started this quote.
    chat_ref: Mapped[str | None] = mapped_column(Text, index=True)
    build: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    generation: Mapped[int]
    # The generation that the chat drew last. A yes in the chat is about that one.
    shown_generation: Mapped[int | None] = mapped_column(Integer)
    revision: Mapped[int]
    document: Mapped[dict[str, Any]] = mapped_column(JSONB)
    modified: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Export(Base):
    """Append-only through the workspace. Old documents never require re-rendering."""

    __tablename__ = "estimate_exports"
    estimate_id: Mapped[int] = mapped_column(ForeignKey("estimates.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    pdf: Mapped[bytes]
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Shop(Base):
    __tablename__ = "shop_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB)
    assistant: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Markup and card fee. Earlier versions reject unknown keys in the columns above.
    pricing: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class Part(Base):
    __tablename__ = "catalogue"
    external_id: Mapped[str] = mapped_column(Text, primary_key=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
    lookup: Mapped[str] = mapped_column(Text)


class Reconciliation(Base):
    """A confirmed invoice paired with either an original PDF or a specific export."""

    __tablename__ = "reconciliations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["estimate_id", "revision"],
            ["estimate_exports.estimate_id", "estimate_exports.revision"],
        ),
        UniqueConstraint("estimate_id", "revision"),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    estimate_id: Mapped[int | None] = mapped_column(BigInteger)
    revision: Mapped[int | None] = mapped_column(Integer)
    original: Mapped[bytes | None]
    estimate_hash: Mapped[str] = mapped_column(Text, unique=True)
    invoice: Mapped[bytes]
    invoice_hash: Mapped[str] = mapped_column(Text, unique=True)
    invoice_ref: Mapped[str] = mapped_column(Text, unique=True)
    approved_chain: Mapped[str | None] = mapped_column(Text, unique=True)
    decision: Mapped[int] = mapped_column(Integer, server_default="0")
    hour_rows: Mapped[list[int] | None] = mapped_column(JSONB)
    review: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Year, make, model and engine, entered by the owner. Never read from the label.
    car: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ImportedInvoice(Base):
    """A past invoice from a QuickBooks file. Customer columns are never read."""

    __tablename__ = "past_invoices"
    # T-1 and t-1 are the same invoice.
    __table_args__ = (Index("uq_past_invoices_ref", text("lower(ref)"), unique=True),)
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    ref: Mapped[str] = mapped_column(Text)  # as the file writes it
    day: Mapped[date]
    lines: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    notes: Mapped[list[str]] = mapped_column(JSONB)
    car: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    vehicle_text: Mapped[str] = mapped_column(Text)
    estimates: Mapped[list[str]] = mapped_column(JSONB)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    tax: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    flags: Mapped[list[str]] = mapped_column(JSONB)
    off: Mapped[bool]  # first from the file, then the owner's
    digest: Mapped[str] = mapped_column(Text)
    # Digests of two versions can't be compared.
    reader_version: Mapped[int] = mapped_column(Integer)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class JobList(Base):
    """A list of parts and work that the owner saved from a quote. Rows are only added.

    The newest row of a name and vehicle counts, also if it only says that the list is set aside.
    """

    __tablename__ = "job_lists"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text)  # "cam list", without the "my"
    work: Mapped[str] = mapped_column(Text)
    car: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Never a price, hours or a customer. See `estimator.tools.job_lists`.
    lines: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    set_aside: Mapped[bool]
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TechnicalReference(Base):
    """Shop-provided technical literature, separate from job history."""

    __tablename__ = "technical_references"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    label: Mapped[str] = mapped_column(Text)
    digest: Mapped[str] = mapped_column(Text, unique=True)
    pages: Mapped[list[str]] = mapped_column(JSONB)
    pdf: Mapped[bytes]


class AssistantEvent(Base):
    __tablename__ = "assistant_events"
    __table_args__ = (Index("ix_assistant_job", "estimate_id", "kind", "id"),)
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    estimate_id: Mapped[int | None] = mapped_column(ForeignKey("estimates.id"))
    kind: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
