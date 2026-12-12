# ADR-0015: Single-tenant — one instance per organization

- Status: Proposed
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Agent-proposed; Owner confirmation pending (needed before M4)
- PR: #1

## Context

The app repo is meant to be shareable: anyone can clone it and run it with their own configuration (DEVELOPER_PLAN §1.1). Multi-tenant SaaS is a non-goal (DEVELOPER_PLAN §1.2). Whether one instance serves one organization or several shapes the schema built in M4: tenant keys on every table, row-level isolation and per-tenant configuration.

## Options considered

1. Single-tenant: one instance per organization; "sharing" means others run their own copy — no tenant isolation in schema or code; matches the single-VPS design (ADR-0003). Cons: each organization runs its own infrastructure.
2. Multi-tenant with a tenant key on every table and row-level security — one instance serves many. Cons: isolation complexity everywhere; more ways to leak data; contradicts the non-goals.
3. Single-tenant now, with tenant columns added "just in case" — keeps a door open. Cons: unused complexity, against "keep it boring" (DEVELOPER_PLAN §2.3).

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

Proposed: each instance serves exactly one organization. The schema has no tenant identifier. Other organizations that want the product run their own copy from the app repo with their own deploy repo and configuration.

This needs the Owner's confirmation before M4. It is DEVELOPER_PLAN §13 Q2; the default if unanswered is single-tenant.

## Consequences

- Easier: simpler schema, queries and tests. No cross-tenant data leak class.
- Harder: moving to multi-tenant later would mean a schema change across every table, a MAJOR version and a new ADR superseding this one.
- Follow-up: the Owner answers Q2 before M4. The M4 schema (DEVELOPER_PLAN §7.6) is designed on this basis.
- How we would know this was wrong: a real need appears to serve several organizations from one instance.

## Evidence

DEVELOPER_PLAN §1.1, §1.2, §2.3, §7.6, §10 (M4), §13 Q2.
