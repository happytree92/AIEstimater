# ADR-0005: A deterministic pricing engine owns every number

- Status: Accepted
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Owner
- PR: #1

## Context

Users act on the prices, quantities and totals in an estimate. Language models can state plausible numbers that are wrong, rounded differently each time, or invented. Estimates must be grounded in the organization's historical invoices, reproducible and testable (DEVELOPER_PLAN §1). The planning session recorded this split (code computes, model explains) as the common industry pattern for AI pricing and quoting.

## Options considered

1. A deterministic engine computes every number; the model only interprets requests, calls tools and explains — numbers are reproducible, testable and traceable. Cons: more code; the model must be kept from restating numbers wrongly.
2. The model computes prices from retrieved invoices, with prompt instructions to be careful — less code. Cons: not reproducible; invented or mis-rounded numbers reach users.
3. The model computes, then code checks the result — catches some errors. Cons: still relies on the model for the source value; checks can only reject, not fix.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

The model never produces a number the user acts on. This is the core invariant of the product (DEVELOPER_PLAN §2.3).

- `estimator.engine` computes prices, quantities, rates, percentages, subtotals, tax and totals. It is pure: no I/O, network, database or clock access. It is versioned with `ENGINE_VERSION`. Money is `Decimal` (or integer cents), never `float`, with explicit rounding rules (DEVELOPER_PLAN §7.5).
- Every computed value carries provenance: source invoice line IDs, statistics window, sample size and outlier rule.
- Tool schemas never accept a price from the model. The response ends with an engine-rendered estimate block. A post-check strips any currency amount in the model's prose that does not exactly match an engine value for that request, and logs the event (DEVELOPER_PLAN §7.4).
- Below `MIN_SAMPLES`, the engine flags a line "needs manual price" instead of guessing.

## Consequences

- Easier: estimates are reproducible from inputs plus `ENGINE_VERSION`. Arithmetic is tested with Hypothesis properties (totals equal the sum of lines; add-then-remove is a no-op; order does not matter; rounding is idempotent).
- Harder: the engine and its tools must cover every number users need. The numbers guard must handle formatting variants without false negatives.
- Follow-up: M5 builds the engine, tools, estimate block renderer and numbers guard, with the three invariant tests in DEVELOPER_PLAN §7.4 (a model that states a total, rounds differently, or invents a line price). Coverage on `estimator.engine` is at least 95 % line and branch. M6 evals track the guard firing rate (target 0).
- How we would know this was wrong: evals or logs show the guard firing often, or users rely on numbers that did not come from the engine block.

## Evidence

DEVELOPER_PLAN §1, §2.3, §3.2, §7.4, §7.5, §7.9, §14.4 items 2–3.
