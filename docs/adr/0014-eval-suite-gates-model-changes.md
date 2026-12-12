# ADR-0014: An eval suite gates every change to prompts, profiles, models and the orchestrator

- Status: Accepted
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Owner
- PR: #1

## Context

Model IDs are pinned exactly (ADR-0009), but pinned models still get retired by the provider. Prompt and profile changes can quietly change behaviour. Unit tests mock model calls (DEVELOPER_PLAN §2.3), so they cannot show whether a new prompt or model gives better or worse estimates.

## Options considered

1. An eval suite with a golden set, metrics and thresholds, required for every change to prompts, profiles, model IDs or the orchestrator — upgrades happen on our schedule with evidence. Cons: costs model spend and setup time.
2. Manual spot checks in the UI before changes — cheap. Cons: not repeatable; regressions slip through.
3. No gating; react to user complaints — no cost up front. Cons: users find regressions first; forced model retirements become emergencies.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

Every change to prompts, profiles, model IDs or the orchestrator is gated by evals (DEVELOPER_PLAN §7.9).

- Golden set: request plus expected outcome (expected line items, acceptable total range). The app repo ships a synthetic set; the Owner keeps a private set built from real approved jobs, outside the app repo.
- Metrics: line-item recall and precision, absolute percentage error on the total, numbers-guard firing rate (target 0, ADR-0005), latency and cost.
- `estimator eval --profile <file> [--golden <path>]` prints a summary and exits non-zero below thresholds.
- `evals.yml` runs on demand or with the `run-evals` label, using a CI key with a spend cap.
- Profile, prompt or model changes in the deploy repo include the eval summary in the PR description. A production profile or model change also gets an ADR with eval results (DEVELOPER_PLAN §12.2).

## Consequences

- Easier: model upgrades and prompt edits become evidence-based reviews.
- Harder: the golden set needs upkeep. Each run spends API budget, so the CI eval key has a spend limit set by the Owner.
- Follow-up: M6 builds the harness, synthetic golden set, thresholds and `evals.yml`, and records baseline results in an ADR. The suite does not exist before M6, so profile and prompt changes made in M1–M5 cannot be gated yet.
- How we would know this was wrong: eval results do not predict what users see, or the suite is skipped because it is too slow or costly to run.

## Evidence

DEVELOPER_PLAN §2.3, §7.9, §8.3, §9.1, §10 (M6), §12.2.
