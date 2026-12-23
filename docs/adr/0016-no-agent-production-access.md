# ADR-0016: Agents have no production access; the Owner runs production from runbooks

- Status: Proposed
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Agent-proposed; Owner confirmation pending (needed before M3)
- PR: #1

## Context

Coding agents write most of the code, config and docs (DEVELOPER_PLAN §1, §2). Production holds real invoices, real credentials and the age key that decrypts the deploy repo's secrets (ADR-0011). The Owner holds all secrets and operates production.

## Options considered

1. Agents have no production access; the Owner runs every production step from written runbooks — least privilege; runbooks must be complete because they are actually used. Cons: the Owner's time is needed for every production step.
2. Agents get scoped production access (for example, read-only logs) — faster debugging. Cons: any credential an agent holds can leak; real data could enter agent context.
3. Agents operate production fully — fastest. Cons: unacceptable blast radius.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

Proposed: agents have no access to the VPS, production secrets, the age key or GitHub settings. They write code, config and runbooks. The Owner executes anything that touches the VPS, secrets or GitHub settings (DEVELOPER_PLAN §2.1 rule 8).

Agents also never merge (except a pull request the Owner names in writing, D-047, and, since 2026-12-23, in an unattended run that the Owner turns on, D-096), approve their own work or force-push, and never rewrite published history, delete tags or packages, or change repository visibility (DEVELOPER_PLAN §2.1 rules 5 and 7).

## Consequences

- Easier: a compromised or mistaken agent session cannot touch production. Real data stays out of agent context (DEVELOPER_PLAN §2.2).
- Harder: runbooks must be complete, copy-pasteable and rehearsed. Production debugging goes through the Owner.
- Follow-up: the Owner confirms before M3. M3 writes the runbooks in `docs/runbooks/` (deploy, rollback, restore-backup, rotate-secrets, upgrade-open-webui, user-access), each with a "Last rehearsed:" date. `incident-first-steps.md` is also in the runbook set (DEVELOPER_PLAN §5.1) but has no milestone yet. `docs/security.md` holds the Owner's GitHub settings checklist (DEVELOPER_PLAN §8.5).
- How we would know this was wrong: runbooks routinely fail when the Owner follows them, or production issues wait too long because only the Owner can investigate.

## Evidence

DEVELOPER_PLAN §2.1, §2.2, §5.1, §8.5, §10 (M3), §12.1.
