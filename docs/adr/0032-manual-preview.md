# ADR-0032 — Price a manual draft before automating research

- Status: Proposed
- Date: 2026-12-14
- Decided by: Owner (workflow), agent-proposed (API and rounding)
- PR: pending

## Context

The owner wants to reduce time spent researching and entering automotive
line items. The first usable estimate needs to survive missing prices and
unconfirmed hours. Existing chat remains available during this work.

## Options considered

1. Finish historical ingestion first. This delays testing the arithmetic
   and the manual interaction needed even when retrieval succeeds.
2. Build a pure preview first. It can be tested without a provider, real
   documents, a browser or new database tables.

## Decision

Start with option 2 under ADR-0005. Use an internal endpoint, never a
model tool. Return line-level decisions and withhold totals until all
inputs are resolved. Document rounding and provenance in data-model.md.
Use synthetic examples. Never put real settings or records in either repo.

Add Hypothesis 6.173.2 (MPL-2.0, PyPI, development only) as planned in
ADR-0017. Its generators and shrinking cover combinations of cent values
and line orders beyond fixed examples. The lock pins its dependencies.

## Consequences

Preview results depend only on the explicit inputs and engine version.
The caller must retain those inputs for later revisions. Check rounding
against privately held historical examples before live quoting. This
decision introduces no new public route, customer store or deployment.
