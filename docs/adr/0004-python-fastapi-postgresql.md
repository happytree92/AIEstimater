# ADR-0004: Python, FastAPI and PostgreSQL (with pgvector available)

- Status: Accepted
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Owner
- PR: #1

## Context

The system has three code paths: an HTTP API with streaming chat, a background worker for invoice extraction, and a pure pricing engine (DEVELOPER_PLAN §3). It handles documents and structured financial data. The chosen front end, Open WebUI, is a Python application that can use PostgreSQL (ADR-0007).

## Options considered

1. Python + FastAPI + PostgreSQL — one language for API, worker and engine; strong document and data tooling; async with SSE streaming; same language as Open WebUI; one database for both apps. Cons: a slower runtime than compiled options (not a constraint here, see ADR-0003).
2. TypeScript/Node + PostgreSQL — good streaming support. Cons: weaker tooling for documents and numeric data; a second language beside Open WebUI.
3. Python + another framework or database (for example, a synchronous framework or a document store) — familiar. Cons: streaming and typed request models need more work; a document store suits structured line items and money poorly.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

Use Python, FastAPI with Uvicorn, and PostgreSQL from the `pgvector/pgvector` image. The data stack is SQLAlchemy 2.x (async) with psycopg 3 and Alembic migrations. Settings come from `pydantic-settings` (env vars only). The full stack is in DEVELOPER_PLAN §6.

The exact Python version and the dev toolchain are recorded in ADR-0017.

## Consequences

- Easier: one image runs the API, the worker and migrations (`MODE=api|worker|migrate`, DEVELOPER_PLAN §5.1). Postgres also hosts the job queue (ADR-0013) and text search (ADR-0006), so no extra services are needed.
- Harder: type safety depends on discipline. `ruff` and `mypy` must pass, with `mypy --strict` on `estimator.engine` and `estimator.tools` (DEVELOPER_PLAN §2.3).
- Follow-up: M0 pins Python and the dev tools (ADR-0017). M1 adds FastAPI, settings and logging. M4 adds the schema and Alembic migrations (expand/contract).
- How we would know this was wrong: the language or framework blocks a requirement in DEVELOPER_PLAN §7 (for example, reliable SSE streaming to Open WebUI), or Postgres cannot serve search and queue needs without another service.

## Evidence

DEVELOPER_PLAN §2.3, §3, §4, §5.1, §6.
