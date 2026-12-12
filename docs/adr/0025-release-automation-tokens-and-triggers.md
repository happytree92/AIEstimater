# ADR-0025: Release automation: release-please's token, and what starts publishing

- Status: Accepted
- Date: 2026-12-12T11:50Z
- Decided by: Agent-proposed; accepted when PR #17 was merged (`60ff2a1`, 2026-12-12, by the reviewer session with the Owner's go-ahead: "merge 14 through 20 once they're clear"); revised by #21 (`4755969`, merged with the Owner's "good, merge and then remind me before we start testing deployment."): no `GITHUB_TOKEN` fallback, D-043
- PR: #17 (squash commit `60ff2a1`)

## Context
ADR-0010 chose release-please: on pushes to `main` it maintains a release PR, and merging that PR creates the tag `vX.Y.Z` and a GitHub release. DEVELOPER_PLAN §9.1 then has `publish.yml` run on `v*` tags, and §8.4 says only `publish.yml` gets `packages: write` and `id-token: write`.

GitHub doesn't start workflows from events caused by the default `GITHUB_TOKEN`, except `workflow_dispatch` and `repository_dispatch`. So with that token:
- the release PR gets no CI run, and required status checks never report;
- the tag release-please creates does not start a `push: tags` workflow, so `publish.yml` would never run.

The project version lives in two files: `pyproject.toml` and the project's own entry in `uv.lock`. Bumping only the first breaks `uv sync --locked`.

## Options considered
1. **Token:** `GITHUB_TOKEN` only — no secret, but no CI on release PRs, and it needs the repository setting "Allow GitHub Actions to create and approve pull requests", which is one switch: it also lets any workflow with `pull-requests: write` approve PRs, which could satisfy a required approval; a fine-grained personal token stored as a secret — CI runs, but a static, long-lived credential tied to a person; a GitHub App whose private key is a secret, with a short-lived installation token minted per run (`actions/create-github-app-token`) — CI runs, the token expires within an hour and is limited to this repository and three permissions, and the setting can stay off, but the Owner creates and installs the App. (An installation token can't be stored as a secret itself: it expires after an hour.)
2. **What starts `publish.yml`:** a `push: tags` trigger — what the plan says, but it never fires for tags made with `GITHUB_TOKEN`; calling `publish.yml` from the release workflow (`workflow_call`) when release-please reports a release — always fires, needs no extra secret, and still runs only right after a tag is created; both — a dedicated token would then publish twice.
3. **Keeping `uv.lock` in step:** a step that runs `uv lock` on the release branch — needs code to run with write access; release-please's own TOML updater on `uv.lock` (`extra-files`, a JSONPath to the `estimator` package) — no code runs.

## Decision
- `release-please.yml` runs `googleapis/release-please-action` v5.0.2 (pinned by SHA) on pushes to `main`, with a GitHub App token that has `contents: write`, `pull-requests: write` and `issues: write` (the release PR's labels; release-please's own documented set), and nothing else. It checks out and runs no repository code.
- **The token comes from the Owner's GitHub App** when the repository variable `RELEASE_APP_CLIENT_ID` is set: `actions/create-github-app-token` v3.4.0 (GitHub-owned, pinned by SHA) mints an installation token from the secret `RELEASE_APP_PRIVATE_KEY`, limited to this repository with contents, pull-request and issue write. Release PRs then get CI like any other PR and must pass the required checks: no bypass. The setting "Allow GitHub Actions to create and approve pull requests" stays **off**.
- **No fallback** (review round 2, after D-043): until the App is configured, the job posts a notice and makes no release PR. A `GITHUB_TOKEN` fallback would need the setting on, and with it off every push to `main` would fail, nudging someone to turn it on. The release job's own `GITHUB_TOKEN` gets no permissions.
- Config: release type `python`, tags `vX.Y.Z` without a component, `bump-minor-pre-major` (a breaking change on `0.x` bumps the minor version, ADR-0010 and plan §9.2), `CHANGELOG.md` generated. The manifest starts at `0.0.0`, so the first `feat:` gives `0.1.0`. `uv.lock`'s `estimator` version is updated through `extra-files`.
- **`publish.yml` (ADR-0026) is started by the release workflow** through `workflow_call`, only when release-please reports a created release, plus `workflow_dispatch` to republish an existing tag by hand. It has no `push: tags` trigger. This differs from the letter of plan §9.1 but keeps its intent: publishing happens only for a release tag, and only `publish.yml` holds the package, OIDC and attestation permissions.

## Consequences
- Easier: releases need no manual step and no extra credential. Version bumps can't break the lockfile.
- Harder: the Owner creates a GitHub App (contents, pull requests and issues: read and write; no webhook), installs it on this repository only, and stores its client ID and private key. Rotating the key is the Owner's job. Tags the App creates do start `push: tags` workflows; none exist, and publishing is started only by the release workflow, so nothing publishes twice.
- Owner actions (`docs/security.md` §1.5, §1.6): create and install the GitHub App, set `RELEASE_APP_CLIENT_ID` (variable) and `RELEASE_APP_PRIVATE_KEY` (secret), and keep "Allow GitHub Actions to create and approve pull requests" off; allow `googleapis/release-please-action`.
- How we would know this was wrong: a release PR that leaves `uv.lock` stale, a tag without a published image, or an image published twice for one tag.

## Evidence
- `release-please-action` v5.0.2's `action.yml`, `package-lock.json` (it bundles release-please 17.12.0) and `src/index.ts` (outputs `release_created` and `tag_name` for the root package), read at the pinned commit on 2026-12-12.
- release-please 17.12.0's TOML updater, run on this repository's files with the configured JSONPath, changed exactly one line in `uv.lock` (`estimator` 0.0.0 to 0.1.0), and its `pyproject.toml` updater changed only the `version` line, keeping its comment. `uv lock --check` accepted the result.
- `release-please-config.json` validates against release-please 17.12.0's `schemas/config.json`; `actionlint` 1.7.12 with shellcheck reports no problems.
- GitHub documentation on `GITHUB_TOKEN`: events it triggers don't start new workflow runs, except `workflow_dispatch` and `repository_dispatch` (behaviour known to the agent, not re-read today: **verify**).
