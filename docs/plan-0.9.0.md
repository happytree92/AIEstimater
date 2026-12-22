# 0.9.0 preparation

## Release objective

Take one synthetic automotive job from conversation to an approved,
reproducible estimate. The owner should be able to see where each line
came from, correct the scope once and approve a group of changes. The
pricing engine must reproduce the exported total from recorded inputs.

Start from [0.8.1](https://github.com/happytree92/AIEstimater/releases/tag/v0.8.1).
Follow [the founding plan](DEVELOPER_PLAN.md#10-milestones), the
[chat plan](chat-plan.md) and D-059, D-066, D-072, D-076, D-077 and D-078.
This is proposed implementation order. It does not change accepted ADRs.

## Baseline at 12fe649

On the release tag, 498 Python tests and four JavaScript tests passed.
Coverage was 95.34% overall and 100% for the engine. The offline runner
matched nine required lines across three jobs. Each total had zero error.
The fixtures supply the replies, quantities and rates. Those scores say
nothing about live research quality or time saved.

| Synthetic replay | Required lines | Expected total |
| --- | ---: | ---: |
| Intake | 3 | 137.80 |
| Gearbox | 3 | 212.00 |
| Boost | 3 | 201.40 |

Reproduce in a source checkout with an isolated synthetic test database
configured for the full Python suite.

```sh
uv run --locked python -m evals.run
node --test tests/unit/history.test.mjs
uv run --locked pytest
uv run --locked coverage report --include='src/estimator/engine/*' --fail-under=95
```

## Implementation order

1. **Prove the retrieval boundary first (M4).** Build a synthetic estimate
   and invoice pair with a corrected line and an unrelated service. Reuse
   the 0.8.1 approval and edition checks across search, templates, missing
   work, hours and evaluation. Keep the private admin import path and local
   PDF extraction. Link surviving suggestions to the source edition and
   line. Check classification, unit, vehicle and scope independently.
2. **Complete a single estimating conversation (M5).** Exercise the tool
   contracts in §7.4 through the existing workspace and chat paths. Separate
   public technical questions from private retrieval. Preserve the owner's
   latest corrections. Compare exact catalogue identifiers and rate units.
   Present one proposal with evidence and unresolved fields. Never take a
   price from model prose. Compute totals in the engine and keep draft
   changes behind preview and confirmation.
3. **Validate technical proposals (M5).** Reconcile the separate service
   research candidate with 0.8.1 in a fresh branch. Follow the [transfer notes](HANDOFF.md#unpublished-service-research). Retain the invoice
   edition checks when combining the routes and browser changes. Keep both
   sets of integration tests. Review the pending fixes for combined labour
   wording and confirmation reset. Test real provider behaviour with public
   specifications and synthetic jobs under a dedicated capped credential.
   Check source content and applicability independently. A returned URL
   alone cannot validate a measurement. Keep missing values unresolved.
4. **Make the comparison repeatable (M6).** Run the existing cases plus
   the matrix below in CI. Record attempted, scored and failed requests,
   required-line precision and recall, total error, guard interventions,
   sources, latency, tokens and cost when available. Record a versioned
   baseline and rollback target before changing a model, prompt or profile
   under ADR-0014. Include failed attempts in the report.

## Acceptance matrix

| Scenario | Observable pass condition |
| --- | --- |
| Pending, rejected or withdrawn invoice | No recommendation, template, hour sample or evaluation evidence comes from it. |
| Approval changes while a proposal is open | Applying stale evidence fails even after a corrected edition receives approval. Refresh uses the new edition once. |
| Unrelated work and invoice fees | Matching a vehicle or a shared word cannot add the extra work or a fee. |
| Engine omitted, owner mentions supplied oil | Ask for the engine once before paid research. A fluid volume cannot answer the question. |
| Known engine and service | Show a cited service refill with filter, grade, applicable filter code and supported labour or explicit gaps. No competing filters or duplicate labour. |
| Price per package, quantity by volume | Leave the rate unresolved. The owner can verify units before pricing. |
| Correction, cancellation or repeat submission | Respect the latest scope, reset confirmation on selection changes and never apply a change twice. |
| Provider unavailable or budget exhausted | Identify the failure, preserve the draft and keep private local checks usable. |
| Provider invents a price or changes rounding | Reject unsupported amounts. Recalculate the displayed estimate from engine inputs and reproduce it on export. |

Require exact existing replay totals, no unsupported required additions,
no private data sent to public tools and no unapproved writes. Report live
and scripted results separately. Run privacy checks, tests and image
scans before two full independent release reviews with fixes between them.

## Work still required before 1.0

- **M1–M3.** Verify the live chat and gateway path, access controls and
  Open WebUI hardening. Rehearse rollback and recovery in an authorized
  environment. A local smoke test cannot establish production recovery.
- **M4–M5.** Reconcile the remaining ingestion, validator, CLI and tool
  contracts against the approved workspace decisions. Document any
  deviations. Until the owner defines statistical windows, minimum samples
  and outlier handling, keep historical prices advisory and require manual
  pricing where evidence is insufficient.
- **M6.** Complete the evaluation and statistics commands, establish the
  private held-out baseline and compare owner corrections and time to
  export with the manual process. Keep private measurements outside Git.
- **M7.** Review threats, dependencies, operator documentation and concurrent
  use. Require a successful restore rehearsal within 30 days of 1.0 and
  owner sign-off. No server deployment is part of this plan.

Browser enrollment remains deferred. Keep QuickBooks as the accounting
authority. Customer links, signatures and new integrations stay out of scope.
