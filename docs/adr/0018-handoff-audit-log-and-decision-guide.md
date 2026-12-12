# ADR-0018: Handoff file, audit log and decision guide in the app repo

- Status: Accepted
- Date: 2026-12-11T21:20Z
- Decided by: Owner (requested the capability in session 1); file format agent-proposed, accepted when PR #1 was merged (`af60795`, 2026-12-12, by the reviewer session with the Owner's go-ahead, D-039)
- PR: #1 (squash commit `af60795`)

## Context

During session 1 the Owner asked for "a written audit log and decision guide so that if at any point this chat doesn't exist, another agent can pick right up to continue coding."

Agent sessions are ephemeral. Chat context is lost, and cloud containers are reclaimed. The plan already has ADRs for significant decisions (§12.2), a private worklog for time spent (ADR-0001, §12.3) and PR descriptions. But no single place says what state the project is in, what to do next, what the Owner still has to answer, or which smaller decisions were made and why.

## Options considered

1. **Rely on ADRs, PR descriptions and issues.** No new files. Cons: the information is scattered, nothing says "start here", and small decisions are lost in closed PRs.
2. **Use the private worklog in the deploy repo.** Already planned. Cons: the deploy repo doesn't exist until M3, agents may not have access, and ADR-0001 keeps that log for time tracking.
3. **Three files in the app repo:** `docs/HANDOFF.md` (current state, rewritten each session), `docs/audit-log.md` (append-only session history) and `docs/decision-guide.md` (how to decide, plus a register of small decisions). Pros: present in every clone and reviewed through PRs. Cons: they must be kept current, and they must stay public-ready.

## Decision

Option 3.

- **`docs/HANDOFF.md`** is the entry point for any new agent: current state, next action, what is waiting on the Owner, the resume checklist and known gotchas. Every session rewrites it and updates its "Last updated" line.
- **`docs/audit-log.md`** is append-only, with one entry per session: Owner decisions, external actions (pushes, PRs, issues, settings) with timestamps and SHAs or numbers, work done, verification, findings and deferrals. Corrections go in new entries.
- **`docs/decision-guide.md`** explains how to decide (already decided → stop and ask → ADR → register) and holds the register of decisions below the ADR threshold, with IDs `D-NNN`.
- Updating these files is part of the Definition of Done for every PR, alongside the existing worklog summary in the PR description. It is listed in `CLAUDE.md` and the PR template.
- All three files follow plan §2.2: no identifying information. They also contain **no time-spent figures**. ADR-0001 is unchanged: time tracking stays in the private worklog.

## Consequences

- Easier: a new agent can resume from a fresh clone by reading `HANDOFF.md`. The reasoning behind small choices survives once the chat is gone.
- Harder: every session has one more step. Parallel PRs can conflict on `HANDOFF.md`; resolve by keeping the newest state after rebasing. `audit-log.md` grows without limit, which is acceptable for a single-instance project. If it gets long, split it by year with a new ADR.
- This extends the Definition of Done in plan §2.5. The plan document itself is unchanged, so this ADR is the record of the change.
- How we would know this was wrong: `HANDOFF.md`'s "Last updated" falls behind the latest merged PR, or agents restart work that the audit log shows was already done.

## Evidence

The Owner's request in session 1 (quoted above). DEVELOPER_PLAN §2.5, §12.1–§12.3, ADR-0001.
