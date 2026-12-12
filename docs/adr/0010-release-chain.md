# ADR-0010: Release chain — Conventional Commits, release-please, SemVer, signed images

- Status: Accepted
- Date: 2026-12-11 (planning session; time of day not recorded)
- Decided by: Owner
- PR: #1

## Context

The Owner wants a secure, boring release chain: PR, review, release, signed image, GitOps deploy and one-commit rollback (DEVELOPER_PLAN §1.1). Agents write most commits, so versioning and changelogs should follow from commit messages without manual steps. Each deploy should be an immutable, verifiable artifact.

## Options considered

1. Conventional Commits + release-please + SemVer, with images built on tags, pushed to GHCR, signed with cosign (keyless) and carrying build-provenance attestations — automatic changelog and versions; verifiable artifacts. Cons: commit message discipline is mandatory.
2. Manual tags and hand-written changelog — simple tooling. Cons: easy to forget or get wrong; changelog drifts.
3. Deploy from branch heads (no versioned releases) — fastest path. Cons: no immutable artifact; rollback is unclear.

_Options reconstructed from DEVELOPER_PLAN §4 during M0; the planning session's full deliberation was not recorded._

## Decision

- Every commit follows Conventional Commits (DEVELOPER_PLAN §2.1).
- release-please maintains a release PR. Merging it creates tag `vX.Y.Z` and a GitHub release. `CHANGELOG.md` is generated and never edited by hand.
- `publish.yml` runs on `v*` tags only. It builds the image, tags it `X.Y.Z`, `X.Y` and `sha-<short>`, pushes to GHCR, adds an SBOM and provenance attestation, and signs it with cosign (keyless). Only this workflow has `packages: write` and `id-token: write`.
- SemVer as in DEVELOPER_PLAN §9.2. Stay on `0.x` until the v1 milestones are done. MAJOR for an irreversible migration or a breaking env/config or API contract change; MINOR for features and backward-compatible schema expansion; PATCH for fixes.

## Consequences

- Easier: versions and changelogs are automatic. The deploy repo pins images by version and digest (ADR-0011).
- Harder: a wrong commit type produces a wrong version. The automated reviewer and the Owner must check commit messages.
- Follow-up: M2 adds `release-please.yml`, `publish.yml` and the release-please config. The M2 Definition of Done is a merged `feat:` producing a release PR that tags `v0.1.0` and publishes a signed image with provenance. Verifying signatures at deploy time is a v1.x stretch goal (DEVELOPER_PLAN §8.4).
- How we would know this was wrong: releases need manual fixing after release-please runs, or published images cannot be traced to a commit.

## Evidence

DEVELOPER_PLAN §1.1, §2.1, §3.4, §8.4, §9.1, §9.2.
