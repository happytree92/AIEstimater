# ADR-0028: A public repository with a fresh history, under PolyForm Strict 1.0.0

- Status: Accepted
- Date: 2026-12-12T16:38Z
- Decided by: Owner (answers given in the coder session); the agent proposed the options
- PR: none. This ADR is part of the new repository's first commit.
- Supersedes: none. It answers DEVELOPER_PLAN §13 Q3 and closes the "going public" rows of the handoff.

## Context

The plan always meant the app repository to become public (ADR-0002: real configuration lives in the private deploy repository, so the app repository can be published). Three things made the Owner decide to publish now:

- **Branch protection.** A ruleset on `main` was created, but GitHub does not enforce rulesets on a private repository on the free plan. GitHub's API answered: "Upgrade to GitHub Pro or make this repository public to enable this feature." Rulesets are enforced on public repositories for free.
- **Deployment.** The Owner wants to deploy to a public VPS, and wants the code public for that.
- **The Owner's words:** first "stay private", then, after the options were explained, "I want to make the code public at some point so i can push it to a public VPS. Lets make it public, clean up the stuff, and do it right."

An anonymity check of the first repository (every commit on every ref, every version of every file, every issue and PR description, the repository settings, and gitleaks over the history) found no names, company names, email addresses other than the GitHub noreply address and synthetic examples, secrets, personal paths or images. It found three things that a public repository must not show:

1. **31 commits carry tool attribution** (a `Co-Authored-By` line and a `Claude-Session:` link): the root commit on `main`, and 30 commits that exist only on pull-request branches. They were written before the Owner's D-035.
2. **Old file versions on pull-request branches hold cloud-session and scheduled-task IDs** that were redacted before merging (D-042).
3. **All 15 squash merges on `main` show the account's non-UTC timezone offset** in their author dates.

Deleting the merged branches did not remove items 1 and 2. GitHub keeps every pull request's commits under read-only `refs/pull/<n>/head` references that neither the Owner nor the agents can delete; only GitHub Support can remove them. Pull-request descriptions also keep their edit history, which may still show session links that were removed in an earlier session (audit log part 6).

## Options considered

**Repository**

1. **New repository with the same name; the old one renamed and kept private as an archive.** The old repository is renamed to `AIEstimater-archive` and stays private, so nothing is deleted. A new private `AIEstimater` gets a clean history and is checked before the Owner makes it public. Pros: nothing from the old history can be reached; nothing depends on GitHub Support; fully reversible until the visibility switch. Cons: old pull requests and issues stay in the archive, so the records' PR numbers point there; settings, secrets and the release App's installation must be set up again.
2. **Clean the current repository.** Rewrite `main` and force-push, then ask GitHub Support to remove the pull-request references and edit histories. Pros: pull requests and issues stay in place. Cons: depends on GitHub Support and on a force-push by the Owner; slower; harder to verify.

**History of the new repository**

1. **One fresh commit** holding the reviewed `main` tree, dated in UTC, with no trailers. Pros: nothing from the old history can leak. Cons: the step-by-step history of M0 to M2 is only in the records and the archive.
2. **Replay the 15 commits of `main`** with UTC dates and no trailers. Pros: keeps the milestones visible in `git log`. Cons: their `(#N)` pull-request numbers would point at unrelated pull requests in the new repository.

**Licence** (the Owner: "I don't want people copying the code")

1. **All rights reserved** (no licence grant): the strongest legal position.
2. **PolyForm Strict 1.0.0:** noncommercial use allowed; no changes, no derivative works, no redistribution.
3. **PolyForm Noncommercial 1.0.0:** noncommercial use, changes and sharing allowed.

Open-source licences (MIT, Apache-2.0, GPL and the like) were not offered: they all allow copying. No licence can stop people reading or copying public code; a licence only decides what they are legally allowed to do.

## Decision

- **Repository:** option 1. The old repository is renamed to `AIEstimater-archive` and kept private. The new `AIEstimater` is created private, checked, then made public by the Owner.
- **History:** option 1, one fresh commit. It holds `main` at the archive's `3f18581` (tree `3ba3779`, reviewed and merged as PR #22 there), plus the changes listed under Consequences.
- **Licence:** **PolyForm Strict 1.0.0**, unchanged, in `LICENSE.md`, with the copyright line "Copyright 2026 happytree92". The package metadata says `License-Expression: LicenseRef-PolyForm-Strict-1.0.0` (PolyForm Strict is not on the SPDX list). The licence text ships inside the wheel and the image.

## Consequences

- **Records refer to the archive.** Pull-request numbers #1 and #9 to #22, and commit SHAs, in records written before this ADR refer to the private archive. The new repository's issues #1 to #8 are recreated so that the milestone links (#2 to #8 for M1 to M7) still work; #1 records M0. New pull requests start at #9, so from now on records say "archive PR #N" for the old ones.
- **Changes in the first commit, on top of the archive's `main`:**
  - `LICENSE.md`; the licence in `pyproject.toml`, `README.md`, the `Dockerfile` and `.dockerignore`.
  - `SECURITY.md`: how to report a vulnerability privately.
  - This ADR; DEVELOPER_PLAN §13 Q3 answered; `docs/security.md` updated for a public repository.
  - Redactions: the account's timezone offset is no longer quoted in the records.
  - The handoff rewritten; audit log part 24; decision D-046.
- **The Owner must set up again,** on the new repository: the rulesets (now enforced), Actions settings, the release App's installation, the repository variable and secrets, and the security features that are free on public repositories (`docs/security.md` §1; HANDOFF §3).
- **Image signing starts.** ADR-0026's default turns on the GitHub attestation and keyless cosign signing as soon as the repository is public. The repository's name goes into Sigstore's public logs, which is fine once it is public.
- **Fork pull requests become possible.** `review.yml` and `evals.yml` already skip forks, no workflow uses `pull_request_target`, and pull requests from forks get no secrets. The Owner also sets "Require approval for all external contributors" for workflow runs (`docs/security.md` §1.5).
- **Squash merges may still stamp the account's timezone** in author dates. The Owner checks whether setting the profile's time zone to UTC helps (unverified); otherwise future merges show it (HANDOFF §3).
- **psycopg is LGPL-3.0** (ADR-0021). Using it unmodified, as an imported library, does not conflict with PolyForm Strict, and its licence file ships in the image with the package.
- **This was wrong if** a fork or copy of the code appears that the licence does not allow (then the Owner enforces the licence), or if the archive turns out to be needed for day-to-day work (then link to it from the records).

## Evidence

- PolyForm Strict 1.0.0 text: the PolyForm Project's licence repository on GitHub (`polyformproject/polyform-licenses`, file `PolyForm-Strict-1.0.0.md` at commit `a2316cf`), accessed 2026-12-12. Copied without changes.
- GitHub's answer to reading the rulesets of the private repository: "Upgrade to GitHub Pro or make this repository public to enable this feature." (HTTP 403), 2026-12-12.
- The anonymity check: audit log part 24.
