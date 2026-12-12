# ADR-0003: Single VPS running Docker Compose

- Status: Accepted
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Owner
- PR: #1

## Context

One instance serves one organization (ADR-0015). The workload is a small number of chat users plus background invoice extraction. The limits that matter are model rate limits and cost, not CPU (DEVELOPER_PLAN §4). The Owner operates production alone (ADR-0016), so operations must stay simple.

## Options considered

1. One VPS with Docker Compose — few moving parts; easy to back up and reason about. Cons: no redundancy; a host failure means downtime until restore.
2. Kubernetes (managed or self-run) — scaling and self-healing. Cons: far more complexity than the workload needs.
3. Managed platform services (hosted containers plus a managed database) — less server upkeep. Cons: more providers, more cost and more places for data to live.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

Run the whole system on a single VPS with Docker Compose, for the life of the project. Services are those in DEVELOPER_PLAN §3.1: `newt`, `open-webui`, `estimator-api`, `estimator-worker`, `migrate`, `postgres` and `doco-cd`. No horizontal scaling, Kubernetes or multi-server setup (DEVELOPER_PLAN §1.2).

## Consequences

- Easier: one Compose file describes production. Local development uses the same shape (`compose.yaml` in the app repo). Backups cover two databases and one volume.
- Harder: there is no failover. Recovery depends on tested backups and a rehearsed restore (DEVELOPER_PLAN §8.1). Concurrency must be checked by hand: M7 includes a load sanity check with a handful of concurrent chats.
- Follow-up: M1 ships the dev `compose.yaml`. M3 ships the production Compose in the deploy repo and the backup job. The Owner answers §13 Q4 (CPU architecture and size) before M3.
- How we would know this was wrong: the M7 load check or real use shows the VPS, not the model provider, is the bottleneck; or downtime from a single host becomes unacceptable to the Owner.

## Evidence

DEVELOPER_PLAN §1.2, §3.1, §4, §8.1, §10 (M7), §13 Q4.
