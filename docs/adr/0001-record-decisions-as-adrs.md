# ADR-0001: Record decisions as ADRs; keep the work log private

- Status: Accepted
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Owner
- PR: #1

## Context

The Owner wants a full history of how and why the project was built (DEVELOPER_PLAN §1.1). Coding agents do much of the work, so decisions must be written down where both agents and humans will find them. The Owner also wants a record of time spent (DEVELOPER_PLAN §12.3). That record is personal and must not appear in a repository that may become public (DEVELOPER_PLAN §2.2).

## Options considered

1. ADRs as Markdown files in the app repo, work log in the private deploy repo — decisions travel with the code and are reviewed in PRs; the time log stays private. Cons: two places to look.
2. Everything in the private deploy repo — one place. Cons: the public app repo would ship without its design rationale.
3. GitHub issues or a wiki for decisions — easy to write. Cons: not versioned with the code, not reviewed in PRs, harder to keep immutable.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

Architecture decisions are recorded as ADRs in `docs/adr/` in the app repo, using the template in `docs/adr/0000-template.md`. They are public. The work and time log lives in `worklog/` in the private deploy repo (ADR-0002) and is never committed to the app repo.

ADR rules (DEVELOPER_PLAN §12.2):

- Write an ADR for a new dependency, service or provider; a schema or data-model decision; a security posture change; any deviation from the plan; a choice between real alternatives; or a production change to profiles or models (with eval results).
- Accepted ADRs are immutable. A change is a new ADR marked "Supersedes ADR-NNNN"; the old one becomes "Superseded by ADR-MMMM".
- Timestamps are ISO 8601 in UTC. Each ADR records who decided and links its PR.

## Consequences

- Easier: a new agent session can read `docs/adr/` and understand why things are the way they are. Reviewers can check a PR against the decisions it cites.
- Harder: every qualifying PR carries extra writing. Reviewers must check that an ADR exists where §12.2 requires one (DEVELOPER_PLAN §14.4 item 8).
- Follow-up: M0 writes ADRs 0001–0016 from DEVELOPER_PLAN §4. The worklog hook (`scripts/worklog-hook.sh`) writes rows only when `ESTIMATOR_WORKLOG_FILE` is set, so no personal path enters the app repo. Until the agent can write to the deploy repo, session summaries go in the PR description under a **Worklog** heading.
- How we would know this was wrong: decisions keep surfacing in PR threads or chat without an ADR, or ADRs are edited in place instead of superseded.

## Evidence

DEVELOPER_PLAN §1.1, §2.2, §4, §12.2, §12.3.
