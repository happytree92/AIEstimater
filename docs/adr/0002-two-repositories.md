# ADR-0002: Two repositories — public-ready app repo, private deploy repo

- Status: Accepted
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Owner
- PR: #1

## Context

The project must produce a clean, anonymous repository that anyone can clone and run with their own configuration (DEVELOPER_PLAN §1.1). Production also needs real configuration: the production Compose file, encrypted secrets, the real prompts and profiles, and the private work log. These must never appear in the public code (DEVELOPER_PLAN §2.2). Deploys and rollbacks should be simple git operations (DEVELOPER_PLAN §3.4).

## Options considered

1. Two repositories: an app repo (code, generic examples) and a private deploy repo (real Compose, SOPS-encrypted secrets, real profiles and prompts, worklog) — clean separation; rollback is a one-line revert in the deploy repo. Cons: two repos to keep in step.
2. One private repository holding everything — simplest. Cons: can never be made public without a history rewrite; real config sits beside code.
3. One public repo with real config kept only on the server — no second repo. Cons: production config is not versioned or reviewable, and rollback is manual.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

Use two repositories:

- **App repo** (`estimator`, public-ready, layout in DEVELOPER_PLAN §5.1): code, docs, ADRs, runbooks, generic example profiles and prompts, synthetic test data.
- **Deploy repo** (`estimator-deploy`, private, layout in DEVELOPER_PLAN §5.2): production `compose.yaml` with every image pinned by version and digest, SOPS-encrypted secrets, the real profiles and prompts under `config/`, the Renovate config and the worklog.

The app repo never contains real configuration, real data or personal paths.

## Consequences

- Easier: the app repo can be made public once the Owner chooses a licence (DEVELOPER_PLAN §13 Q3). A deploy or rollback is a single commit in the deploy repo (ADR-0011).
- Harder: a change can span both repos (for example, a new env var needs `.env.example` in the app repo and the encrypted value in the deploy repo). Runbooks must say which repo each step happens in.
- Follow-up: the Owner creates both repos (DEVELOPER_PLAN §11.2). M3 scaffolds the deploy repo. The ADR log is public in the app repo; the time log is private in the deploy repo (ADR-0001).
- How we would know this was wrong: real values or identifying details keep leaking into the app repo, or deploy-repo changes routinely need matching app-repo changes in lockstep.

## Evidence

DEVELOPER_PLAN §1.1, §2.2, §3.4, §5.1, §5.2, §9.3, §9.4.
