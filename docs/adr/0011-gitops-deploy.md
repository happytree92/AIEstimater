# ADR-0011: GitOps deploy — deploy repo, doco-cd, SOPS/age, Renovate

- Status: Accepted
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Owner
- PR: #1

## Context

Production is one VPS running Docker Compose (ADR-0003). Nothing on the VPS should accept inbound connections (ADR-0012). Releases are signed images on GHCR (ADR-0010). The Owner wants deploys and rollbacks to be reviewable git commits, and secrets kept in git only in encrypted form.

## Options considered

1. Deploy repo polled by doco-cd on the VPS, secrets encrypted with SOPS + age, Renovate opening version-bump PRs — no inbound access; every change is a reviewed commit; rollback is a revert. Cons: polling adds a small delay; several tools to learn.
2. CI pushes deploys to the VPS over SSH — immediate. Cons: CI needs a credential for production and the VPS must accept inbound SSH from CI.
3. Manual `docker compose pull && up` by the Owner — simple. Cons: not reviewable, easy to drift, no record of what is running.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

- The private deploy repo (ADR-0002) holds the production `compose.yaml` with every image pinned by version and digest, `.doco-cd.yml`, `.sops.yaml` and SOPS-encrypted env files.
- doco-cd runs on the VPS, polls the deploy repo, decrypts secrets with the age key and applies Compose. The `migrate` service runs first and must complete before other services start (DEVELOPER_PLAN §9.3).
- The age private key exists only on the VPS, plus an offline backup kept by the Owner (DEVELOPER_PLAN §8.3).
- Renovate opens PRs for the estimator image, Open WebUI, Postgres, Newt and doco-cd. Majors and Open WebUI are never auto-merged. Whether estimator patch releases may auto-merge is open (DEVELOPER_PLAN §13 Q10); the default is no.
- Rollback: revert the version-bump commit; doco-cd applies the previous version on its next poll (DEVELOPER_PLAN §9.4).

## Consequences

- Easier: the deploy history is the git log. Rollback is one commit, made safe by expand/contract migrations (version N−1 runs on schema N).
- Harder: the VPS needs a read-only token for the deploy repo and a package-read-only token for GHCR (DEVELOPER_PLAN §8.3). The doco-cd config schema must be verified for the pinned version.
- Follow-up: M3 scaffolds the deploy repo and writes the deploy, rollback and rotate-secrets runbooks. The M3 Definition of Done includes a rehearsed rollback. The Owner answers Q10 before M3.
- How we would know this was wrong: deploys stall or drift from the repo, or a rollback needs more than a revert.

## Evidence

DEVELOPER_PLAN §3.4, §5.2, §8.3, §9.3, §9.4, §10 (M3), §13 Q10.
