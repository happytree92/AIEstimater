# ADR-0024: The CI workflow: what it runs, and how it scans

- Status: Accepted
- Date: 2026-12-12T11:40Z
- Decided by: Agent-proposed; accepted when PR #15 was merged (`51fe099`, 2026-12-12, by the reviewer session with the Owner's go-ahead: "merge 14 through 20 once they're clear")
- PR: #15 (squash commit `51fe099`)

## Context
DEVELOPER_PLAN §9.1 asks for `ci.yml` on pull requests and pushes to `main`: ruff, mypy, pytest with a PostgreSQL service, an Alembic round trip, gitleaks, a Docker build without push, and an image vulnerability scan, with `contents: read` only. §8.4 adds that actions are pinned by SHA, jobs that run third-party code get no secrets, and Trivy, if used, is pinned by SHA (a poisoned Trivy action was the entry point of a 2026 supply-chain compromise); Grype is acceptable. §9.1 also sets a 95 % coverage gate on `estimator.engine`.

Two facts shaped the details:
- The gitleaks pre-commit hook runs `gitleaks git --pre-commit --staged`. In CI nothing is staged, so running pre-commit there would scan nothing.
- uv 0.13.14 offers CPython up to 3.15.2; the image uses `python:3.15.3-slim`.

## Options considered
1. **Image scanner:** Trivy via its action (pinned by SHA) — common, but the plan names its action as a past compromise vector; Grype via `anchore/scan-action` (pinned by SHA, Grype version pinned) — allowed by the plan, one action, no extra secrets.
2. **Secret scan:** the `gitleaks/gitleaks-action` — needs a licence key for organisation accounts and is one more third-party action; the gitleaks release binary, downloaded and checked against a pinned SHA-256 — no action, same version as the pre-commit hook; `go install` — builds from source, slower.
3. **Failure threshold for the image scan:** fail on any medium or worse (the action's default) — the Debian base image usually carries unfixed findings, so CI would stay red with nothing to do; fail on high or critical **that have a fix** — every failure is actionable (bump the base image digest or a dependency).

## Decision
- One workflow, `.github/workflows/ci.yml`, with three jobs that run in parallel:
  - **checks:** `uv sync --locked`; ruff check and format; mypy (strict); the other pre-commit hooks (end-of-file, YAML/TOML/JSON, private keys, email addresses); pytest with a `pgvector/pgvector` service container (the same digest as `compose.yaml`), `CI=true` so integration tests can't skip, and the 80 % overall coverage floor; the 95 % gate on `estimator.engine`; an Alembic round trip through the real CLI (`python -m estimator.db.migrate upgrade head`, `downgrade base`, `upgrade head`) on a second, empty database.
  - **secrets:** gitleaks 8.30.1 from its release, verified by SHA-256, scanning **every commit** (`gitleaks git`), with redaction.
  - **image:** `docker build` (no push), then Grype v0.122.1 through `anchore/scan-action`, failing on high or critical vulnerabilities that have a fix.
- Workflow permissions are `contents: read`; no job uses a secret; `actions/checkout` runs with `persist-credentials: false`.
- Actions are pinned by full commit SHA with the version in a comment: `actions/checkout` v7.0.1, `astral-sh/setup-uv` v10.4.2, `anchore/scan-action` v7.4.3 (an annotated tag: the pin is the commit it points to, not the tag object).
- CI uses uv's newest CPython 3.15 (3.15.2 today); the image runs 3.15.3. A patch-level difference is accepted; the lockfile is the same.

## Consequences
- Easier: every PR gets the same checks the agent runs locally, plus a full-history secret scan and an image scan. The engine gate is in place before M5 adds the engine (with no code yet, it reports 100 %).
- Harder: a new fixable high or critical CVE in the base image or a dependency turns CI red until the digest or the lockfile is bumped. Medium findings, and findings without a fix, are visible in the table output but don't fail the build.
- Follow-up: the Owner adds the three job names as required status checks (`docs/security.md` §1.2) and allows the three non-GitHub actions (§1.5). Renovate (deploy-repo milestone) should bump the pinned SHAs, the gitleaks checksum and the Grype version.
- How we would know this was wrong: CI is red most of the time for findings no one can fix (lower the bar, or add a reviewed ignore list), or a secret reaches `main` despite the scan.

## Evidence
- Action tags and SHAs read with `git ls-remote` on 2026-12-12; each action's `action.yml` read at the pinned commit.
- gitleaks: `gitleaks_8.30.1_linux_x64.tar.gz` checked against the release's checksums file; scanning this repository's 57 commits found no leaks. `.pre-commit-hooks.yaml` at the pinned hook SHA confirms the hook scans staged changes only.
- Every step of the **checks** job was run locally against PostgreSQL with `CI=true`: 252 tests at 100 % coverage, the engine gate, and the round trip ending at revision `0001 (head)`. `actionlint` 1.7.12 with shellcheck reports no problems.
- The image scan could not be previewed: this sandbox can't reach Grype's database host. The first CI run is its test.
