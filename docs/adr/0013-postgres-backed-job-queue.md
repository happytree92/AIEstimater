# ADR-0013: Background jobs in worker mode with a Postgres-backed queue

- Status: Accepted (queue library: Proposed)
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Owner (approach); queue library agent-proposed, Owner confirmation pending (needed before M4)
- PR: #1

## Context

Invoice extraction and validation run in the background (DEVELOPER_PLAN §3.3, §7.7). They call the model and can be slow, so they must not run inside chat requests. The stack already has PostgreSQL (ADR-0004) and aims to add no services ahead of need (DEVELOPER_PLAN §2.3).

## Options considered

1. Same image in worker mode, queue stored in Postgres via Procrastinate (MIT-licensed, Postgres-only), behind a small `estimator.jobs` interface — no extra service; jobs share the database's backups. Cons: the planning session noted Procrastinate is looking for maintainers.
2. Same image in worker mode with a hand-rolled queue using `SELECT … FOR UPDATE SKIP LOCKED` — no dependency. Cons: we own retries, scheduling and edge cases.
3. A Redis-based queue — mature tooling. Cons: another container to run, patch and back up.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

Accepted: background jobs run from the same image with `MODE=worker` as the `estimator-worker` service, and the queue lives in Postgres. No Redis.

Proposed: use Procrastinate as the queue library. All code reaches it only through a small `estimator.jobs` interface. If Procrastinate's maintenance status becomes a problem, the interface lets us swap to a hand-rolled `SKIP LOCKED` queue without touching task code.

## Consequences

- Easier: one image, one database, one backup. Job state is visible with SQL.
- Harder: the `jobs` interface must stay small and not leak library types. The worker needs DML-only database access like the API (DEVELOPER_PLAN §8.1).
- Follow-up: the Owner confirms the library before M4. M4 adds the interface, the extraction and validation tasks, and the worker service. The library's version and maintenance status are recorded in the M4 PR (new dependency justification, DEVELOPER_PLAN §2.3).
- How we would know this was wrong: Procrastinate stops receiving releases or security fixes, or it does not support the pinned Python version (ADR-0017). Either is the trigger to swap to the hand-rolled queue behind the same interface, with a new ADR.

## Evidence

DEVELOPER_PLAN §2.3, §3.1, §3.3, §4, §5.1, §6, §7.7, §8.1.
