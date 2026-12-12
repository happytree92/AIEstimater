# Handoff: start here

You are picking up this project with no chat history. This file tells you where things stand and what to do next. It is rewritten at the end of every session (ADR-0018). For what happened and why, read [`audit-log.md`](audit-log.md) (append-only history) and [`decision-guide.md`](decision-guide.md) (how to decide, plus small decisions). The rules are in [`../CLAUDE.md`](../CLAUDE.md), and the source of truth is [`DEVELOPER_PLAN.md`](DEVELOPER_PLAN.md).

- **Last updated:** 2026-12-12, session 1 part 26 (agent): **this repository is public** (ADR-0028, D-046), with both rulesets enforced and the release App working. The Owner chose to cut `v0.1.0` now (D-047): this PR is merged with a `Release-As: 0.1.0` footer, release-please then opens the release PR, and **the Owner merges that release PR**, which tags `v0.1.0` and publishes the first image. That completes M2's Definition of Done once checked. Still open for the Owner (§3): secret scanning, push protection and private vulnerability reporting are off; the account timezone in merge dates. **Before any deployment work (M3), stop and remind the Owner: see the gate at the top of §3 (D-045).**
- **Current milestone:** M2, CI and release chain ([issue #3](https://github.com/happytree92/AIEstimater/issues/3)): every workflow is merged and the release App works. Its Definition of Done asks for "a merged `feat:`" to give a release PR; this repository has only `chore:` commits, so the first release PR comes from the `Release-As: 0.1.0` footer on #10's squash commit instead (D-047). Merging the release PR tags `v0.1.0` and publishes the image.
- **Previous milestone:** M1, walking skeleton ([issue #2](https://github.com/happytree92/AIEstimater/issues/2)): merged. Its Definition of Done was met locally with a stand-in provider; one live chat with a real key is still to do (§3).
- **Next milestone:** M3, deployment. **Do not start it before the Owner has been reminded (§3 gate, D-045).**

## 1. Current state

- **This repository** starts with one fresh commit on `main` (ADR-0028): the archive's `main` at `3f18581` (tree `3ba3779`), plus the licence, `SECURITY.md`, ADR-0028, redactions and these records. Nothing from the archive's history is reachable here.
- **The archive** (`AIEstimater-archive`, private, never to be made public: its pull-request references hold commits with tool attribution) has the history: the empty root `4c37c3a`, then one squash commit per PR, M0 and M1 #1 `af60795`, #9 `5e62bcc`, #10 `7a14e78`, #11 `bf4f52f`, #12 `12ed1fd`, #13 `e678d82`; M2 #14 `a3caae9`, #15 `51fe099`, #16 `85dce30`, #17 `60ff2a1`, #18 `58c5bf6`, #19 `f31556f`, #20 `28463b3`, #21 `4755969`; records #22 `3f18581`. All were squash-merged by the reviewer session with the Owner's go-ahead. **PR numbers and SHAs in these records before part 24 refer to the archive.** Issues #1 to #8 were recreated here with the same numbers (#1 is M0, #2 to #8 are M1 to M7).
- In the archive, M1 was a **stack of five PRs**, and M2 a stack of eight (#14 to #21), each based on the one below it (D-016, D-017), merged bottom-up. The M1 stack (archive PR numbers):

| PR | Branch | Base | Content |
|---|---|---|---|
| #9 | `feat/app-settings-health` | merged `5e62bcc` | Settings, JSON logging, request IDs, `/healthz`, `/readyz` |
| #10 | `feat/profiles-and-models` | merged `7a14e78` | Profile loader, example profiles, bearer auth, `GET /v1/models` |
| #11 | `feat/llm-calls-recording` | merged `bf4f52f` | SQLAlchemy/Alembic, `llm_calls`, recorder, database readiness, `docs/open-webui.md` |
| #12 | `feat/chat-completions` | merged `12ed1fd` | Anthropic SDK, `POST /v1/chat/completions` (SSE and JSON), refusals, deadline, recording, interim numbers guard |
| #13 | `build/dev-compose` | merged `e678d82` | Dockerfile, `compose.yaml` with Open WebUI 0.14.0, contract fixtures and tests, `docs/architecture.md` |

- **Review loop (D-032, D-033):** the reviewer session reviews every open PR with the `pr-reviewer` subagent (the Owner's instruction set) and messages this coder session; the coder fixes and replies. See `docs/review-loop.md`. **Round 3 closed every PR**; its four optional LOW findings were fixed afterwards (audit log part 8). The reviewer's pre-merge pass (round 4) found #12 F1 and F2, fixed in `fecc7e0` and re-reviewed clean (audit log part 11). Those rounds ran in the archive (archive PR numbers). On this repository the loop restarted in part 26 and is reviewing #10.
  - Reviewer session: the cloud session titled "Estimater:REVIEWER", started on this repository at `87a2064` (part 26). The first reviewer session, on the archive, is retitled "Estimater:REVIEWER (retired: archive repo)" and its check-in task is disabled. Find sessions, and their IDs, with `list_sessions`. Session and scheduled-task IDs stay out of the repository (D-042).
  - Scheduled check-in: the reviewer's "Review loop: reviewer check-in" task, every 2 hours (`list_triggers`).
  - Coder session: the session that opened the open PRs; the reviewer has its ID.
  - The reviewer rules, the review loop and these records came in with PR #14 (`a3caae9`).
- What runs: `docker compose up --build`, then Open WebUI at `localhost:3000` → "Estimator" → streamed reply → a row in `llm_calls`. Verified with a stand-in for the Anthropic API. See `docs/architecture.md`.
- **Numbers guard (D-037, D-040; Owner: "currency amounts"):** until M5, every number in a block (paragraph, list or table) that mentions money is replaced with `[number removed]`, and so is every number in the next block if the money block ends with a colon, and in a money heading's section (sub-headings included); other numbers are kept. "CAD" and "RUB" count only in upper case next to a number. Accepted gaps are listed in ADR-0022.
- **Crash logs** carry the route, status, duration, exception type, profile and a traceback with no locals and **no exception messages** (D-036). A handler's `log_context` can't replace the report's own fields.
- Tests: 295 pass, at 100 % coverage with PostgreSQL, on this repository's first commit (run before pushing). That covers unit tests (including the workflow guards in `tests/unit/test_workflows.py`), integration tests on PostgreSQL, and contract tests replaying recorded Open WebUI requests.
- **No attribution in commits or PR descriptions** (D-035, `CLAUDE.md`): no `Co-Authored-By` with a non-noreply email, no `Claude-Session:` trailer, no session links. Two `commit-msg` hooks enforce part of it. **A clone set up before D-035 must run `uv run pre-commit install` again** to get them (`security.md` §2).
- The cloud session uses the personal environment `AIEstimater` (Default plus `pkg-containers.githubusercontent.com` for GHCR images, D-028).

## 2. Next action

- **M3 deploy work (part 30):** the deploy repository's PRs #1 to #3, ADR-0030 and ADR-0031, and the six runbooks in `docs/runbooks/` are waiting for review. Merge order: app #12, #13, #14, this PR, then deploy #1, #2, #3. The first deploy needs a release that contains #13 and #14 (`deploy.md` §1.1).
0. **Release `v0.1.0` (D-047):** after this PR is merged with the `Release-As: 0.1.0` footer, check that release-please opens the release PR; the Owner merges it; then check the tag, the GitHub release, the image on GHCR, its SBOM and provenance, the attestation and the cosign signature (`publish.yml`, ADR-0026), and record them. That is M2's Definition of Done; then close issue #3.
1. **The M1 stack is merged** (D-038, D-039). For a future stack whose bottom PR is squash-merged: check that `main`'s tree equals the merged PR's head (`git rev-parse origin/main^{tree} <head SHA>^{tree}`), then on the next branch run `git merge -s ours --no-edit origin/main`, push, and retarget its PR to `main`. A plain `git merge origin/main` gives add/add conflicts. Never rebase or force-push (D-016). Audit log parts 9 to 12 have the details.
2. **Reviewer messages** (for the next PRs): follow `docs/review-loop.md` §2. Check each finding; fix CRITICAL, HIGH and MEDIUM findings that hold up, on the lowest PR they apply to; merge upward; push; then reply to the reviewer session with fixed / declined / needs Owner per finding ID. **If this coder session is gone,** a new coder session must send the reviewer its own session ID with `send_message`, or restart the loop per §5.
3. Answer review comments on open PRs. In a stack, fix a comment on the lowest PR it applies to, then merge that branch upward.
4. **M2 (#3): all merged on 2026-12-12** — #14 `a3caae9`, #15 `51fe099`, #16 `85dce30`, #17 `60ff2a1`, #18 `58c5bf6`, #19 `f31556f`, #20 `28463b3`, #21 `4755969`. Each was updated onto `main` with an `-s ours` merge after the one below it landed, and `main`'s tree was checked against each reviewed head. What each PR did:
   1. **`ci.yml`: PR #15** (ADR-0024), stacked on #14. Three jobs: checks (ruff, mypy, other hooks, pytest with PostgreSQL and `CI=true`, the engine 95 % gate, the Alembic round trip through the CLI); gitleaks over every commit (release binary checked by SHA-256); `docker build` plus a Grype scan that fails on fixable high or critical findings. The image scan could not be previewed here (Grype's database host is blocked), so watch its first run.
   2. **The `MODE=api|worker|migrate` entrypoint: PR #16** (D-041), stacked on #15. Tested in a locally built image: `api` serves and turns healthy with uvicorn as PID 1, `migrate` applies migrations, `worker` and unknown modes exit 64. **The pre-deploy dump (plan §9.3) waits for the Owner** (§3).
   3. **`release-please.yml` and its config: PR #17** (ADR-0025), stacked on #16. The release PR also bumps `estimator` in `uv.lock` (tested with release-please's own updater). Its token comes from a GitHub App the Owner creates (review round 1, #17 F1); until the App is configured the job only posts a notice (no `GITHUB_TOKEN` fallback). Tags made with `GITHUB_TOKEN` would start no workflows anyway. So `publish.yml` will be called from the release workflow, not triggered by tags.
   4. **`publish.yml`: PR #18** (ADR-0026), stacked on #17. Called from `release-please.yml` when a release is created, or run by hand for an existing tag. Pushes to GHCR with BuildKit's SBOM and provenance. The GitHub attestation and the keyless cosign signature run only while the repository is public, because keyless signing writes the repository's name to public logs for good (ADR-0028: they start once this repository is public). It can't run here; watch the first release.
   5. **`review.yml` and `evals.yml`: PR #19** (ADR-0027), stacked on #18. The reviewer runs `claude-code-action` with `pr-reviewer.md` appended as its system prompt (from the base branch), a read-only token and only Read, Grep and Glob; a second job without a model posts its review as one comment, updated on each push. Without `ANTHROPIC_API_KEY_REVIEW` it skips with a notice. `evals.yml` only reserves the triggers until M6. `tests/unit/test_workflows.py` guards pinning and permissions in every workflow.
   6. **The reviewer's pre-merge follow-ups: PR #20**, stacked on #19. `log_context` can't use the logger's own parameter names (`self`, `method_name`, `stack_info`, ...); the D-035 `commit-msg` check also catches "Generated by Claude Code"; a contract test checks that guarded title, tag and follow-up replies still parse as the JSON Open WebUI expects; ADR-0022 lists code fences as a gap; `_into_money`'s docstring is corrected.
   7. **Review round 2 follow-ups: PR #21**, stacked on #20. The release job uses only the App token (no `GITHUB_TOKEN` fallback, D-043), and the hook-restore step in `review.yml` runs with `pipefail`.
   8. **Next: the first release (D-047).** #10 is squash-merged with a `Release-As: 0.1.0` footer, release-please opens the release PR, and the Owner merges it; that tags `v0.1.0` and publishes the image, signed and attested because the repository is public (ADR-0026, ADR-0028). Check each step and record it: that is M2's Definition of Done (with `Release-As` in place of a `feat:` commit).
5. Working notes for the cloud container:
   - **PostgreSQL for integration tests:** start one as the `postgres` user (it refuses root): `su postgres -s /bin/bash -c "/usr/lib/postgresql/16/bin/initdb -D /var/lib/postgresql/estimator-test/data -A trust -U postgres && /usr/lib/postgresql/16/bin/pg_ctl -D /var/lib/postgresql/estimator-test/data -o '-p 55432 -c listen_addresses=127.0.0.1 -k /var/lib/postgresql/estimator-test' -l /var/lib/postgresql/estimator-test/server.log -w start"`, then `createdb` `estimator_test` and set `ESTIMATOR_TEST_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:55432/estimator_test`.
   - **Docker:** start the daemon with `dockerd &`. Builds must go through the proxy and trust its CA. Use `--network host --build-arg HTTPS_PROXY=$HTTPS_PROXY`, plus a copy of the Dockerfile whose `uv sync` lines are prefixed with `--mount=type=secret,id=ca SSL_CERT_FILE=/run/secrets/ca`, and pass `--secret id=ca,src=<the proxy's CA bundle>` (its location is in the cloud container's proxy notes). Docker Hub can rate-limit anonymous pulls (429); retry later.
   - **No real key in the container:** to exercise the full path, point `ANTHROPIC_BASE_URL` at a small stub that answers `POST /v1/messages` with a Messages-API SSE stream (D-027). Bind it to `0.0.0.0` when it runs in a container. `tests/unit/orchestrator/test_llm.py` shows the stream format.
   - Open WebUI facts: `docs/open-webui.md`. Re-recording fixtures: `tests/contract/README.md`.
6. Pin every action by full SHA. Each runtime dependency needs a justification in its PR (plan §2.3). Check current versions on PyPI and confirm CPython 3.15 support (ADR-0017).

## 3. Waiting on the Owner

> [!IMPORTANT]
> **Going public (ADR-0028): done on 2026-12-12,** checked through the API (audit log part 26): public; both rulesets active with no bypass, matching `.github/rulesets/`; Actions allowlist and SHA pinning applied; release App, variable and secret working; Dependabot security updates on. **Still off: secret scanning, push protection and private vulnerability reporting** (Settings → Advanced Security). **Never make `AIEstimater-archive` public.**
>
> **Before deployment testing (M3): stop and remind the Owner.** The Owner asked (typed in the reviewer session, 2026-12-12): "remind me before we start testing deployment." Any session that starts M3 deployment work (deploy files, a VPS runbook, a first deploy or a deploy test) must first message the Owner with this list and wait for their go-ahead (D-045). The reviewer session checks for it on the first deployment PR.
>
> 1. Done: the `main` ruleset is active and enforced, with the required checks. CODEOWNERS review still needs a second account (`docs/review-loop.md` §4).
> 2. **The pre-migration backup of both databases** (D-041, plan §9.3): choose how `migrate` dumps them (row below).
> 3. **The first release is checked** (`v0.1.0`, D-047): release PR, tag, image, signature. The App itself works (part 26).
> 4. Optional: `ANTHROPIC_API_KEY_REVIEW` for the CI review (ADR-0027).
> 5. **Whether the GHCR image is public or private,** and so how the VPS pulls it (`security.md` §1.7).
> 6. **Every row below whose "Needed before" is M3, M3 deploy or M3 sign-off:** §13 Q4, Q5, Q7 and Q10 and ADR-0016; the retention period for `llm_calls`; the Open WebUI "Tether" risk; the optional Unicode-numeric stripping.

| Item | Needed before | Default if unanswered |
|---|---|---|
| **Turn on secret scanning, push protection and private vulnerability reporting** (Settings → Advanced Security; `security.md` §1.4). Free on a public repository; `SECURITY.md` points reporters to private vulnerability reporting. | Now | Off; gitleaks in pre-commit and CI is the only secret control |
| **Keys for CI (ADR-0027):** create Anthropic keys for CI review and CI evals, each with a spend cap, and add them as repository secrets `ANTHROPIC_API_KEY_REVIEW` and `ANTHROPIC_API_KEY_EVALS`. Optionally set the repository variable `REVIEW_MODEL` (default `claude-sonnet-5-5`). Allow `anthropics/claude-code-action` (`security.md` §1.5, §1.6). | Using `review.yml` | The CI review is skipped with a notice; the review loop goes on as now |
| **How should `migrate` dump both databases before migrating (plan §9.3)?** It touches backups, so it's your call. (A) Install `pg_dump` 18 in the app image (PostgreSQL's apt repository) and have `MODE=migrate` dump to a mounted volume, then migrate: what the plan says, but every mode's image gets the client tools and one more apt source. (B) **Recommended:** a separate one-shot `backup` service in the deploy repo's Compose, using the same PostgreSQL image as the server (so `pg_dump` always matches), with `migrate` depending on it: a small app image and an exact version match, but it differs from the plan's wording (an ADR). (C) Rely on the nightly backups (§13 Q7): no extra moving part, but no copy taken right before a migration. | M3 deploy | No pre-deploy dump until you decide; M3 sign-off waits for it |
| **Backups (ADR-0031, deploy PR #3): approve, or say what to change.** (a) The new image `ghcr.io/restic/restic` for the off-site copy. (b) Deleting local dumps after 14 days. (c) Files users attach in Open WebUI chats (the `openwebui-data` volume) are not backed up; chats themselves are, in its database. Say yes, or what you want instead; your answer goes in the decision register. | Merging deploy PR #3 | (a) restic, (b) 14 days, (c) attachments not backed up |
| **Squash merges stamp your account's timezone** in author dates (a non-UTC offset), not UTC as `CLAUDE.md` asks; the archive's history showed it, and this repository's first commit does not. The merge API takes no date. Check whether setting your GitHub profile's time zone to UTC helps (unverified); otherwise each merge shows the offset. | Next merge | Accepted |
| Optional: also strip every character with a Unicode numeric value in money context (catches "Ⅻ", "①", "½"; also removes the "²" in "m²")? | M3 deploy | Not stripped (ADR-0022 gap) |
| Protect the reviewer's rules on `main` (CODEOWNERS, branch protection): `docs/review-loop.md` §4 | Trusting the loop | The coder could still change the rules in a later commit |
| **One live chat with a real Anthropic dev key** (`docker compose up --build`, then chat in Open WebUI). It is the only part of M1's Definition of Done not run with a real provider. | M1 sign-off | Not done |
| Approvals setting vs. self-authored PRs (`security.md` §1.2) | Branch protection | Not applied |
| §13 Q9: models per profile and spend cap (asked again; no answer yet) | M2 | Plan §6 examples are in use (D-015) |
| §13 Q4, Q5, Q7, Q10; confirm ADR-0016 | M3 | See plan §13 (Q7 blocks M3 sign-off) |
| **§13 Q1: taxonomy** | M4 | **Blocks M4. Do not invent it.** |
| §13 Q2 (ADR-0015), Q6, Q8; confirm ADR-0006 and the ADR-0013 queue library | M4 | Single-tenant; CLI/admin API only; pseudonymize |
| Retention period for `llm_calls` (stores prompts and answers) | M3 | Kept indefinitely |
| Open WebUI "Tether" risk (`docs/open-webui.md`, `security.md` §3) | M3 sign-off | Open |
| ADR-0020 [DECIDE]: `refusal_fallback` default vs none on the chat profile | Any time | `default` |

## 4. Resume checklist (fresh clone or container)

Set the repo-local anonymous identity. Plan §2.2: if you can't, stop and ask.

```bash
git config --local user.name happytree92
```

```bash
git config --local user.email 167467677+happytree92@users.noreply.github.com
```

```bash
export TZ=UTC
```

Check that uv is version 0.13.14 or later. If it's older, upgrade it, for example with `pip install --user --upgrade uv==0.13.14`.

```bash
uv --version
```

```bash
uv sync --locked
```

```bash
uv run pre-commit install && uv run pre-commit install-hooks
```

```bash
uv run pytest && uv run pre-commit run --all-files
```

Then read, in order: this file, the last entry of `audit-log.md`, `CLAUDE.md`, the open issues for the current milestone, and the plan sections those issues cite.

## 5. Known gotchas

- **Cloud sessions:** the GitHub API may only allow repository-scoped endpoints, and `gh pr` / `gh issue` porcelain may be refused. Use `gh api repos/happytree92/AIEstimater/...`.
- **Cloud sessions may pre-assign a `claude/...` branch.** For M0 the Owner allowed `chore/bootstrap` instead. If the environment forces another branch name, ask the Owner.
- **Preinstalled uv may be too old** for this lockfile. If uv warns about `UV_NATIVE_TLS`, set `UV_SYSTEM_CERTS=1` instead.
- **The gitleaks pre-commit hook builds from source with Go.** If Go is missing, pre-commit tries to download it.
- **PRs opened by the agent show the Owner's handle as author,** so the Owner can't formally approve them. See `security.md` §1.2.
- **Creating a PR through the API appends a footer with this session's link** (`claude.ai/code/session_…`), which D-035 forbids. Edit the description right after creating it (`gh api -X PATCH .../pulls/N -F body=@file`): an edit leaves only the generic footer, which the Owner accepted (D-038).
- **The gitleaks `v8.30.1` tag was moved once** (ADR-0017). Always pin by SHA and check `git diff --stat` when a tag's SHA changes.

## 6. Where things are

| Need | Look in |
|---|---|
| Scope, rules, architecture | `docs/DEVELOPER_PLAN.md` |
| Condensed agent rules, commands, Definition of Done | `CLAUDE.md` |
| Big decisions | `docs/adr/` (index in `docs/adr/README.md`) |
| Small decisions and how to decide | `docs/decision-guide.md` |
| History of sessions and external actions | `docs/audit-log.md` |
| GitHub and security checklists | `docs/security.md` |
| Work items | GitHub milestones M0–M7, issues #2–#8 |
| PR reviewer agent and review loop | `.claude/agents/pr-reviewer.md`, `docs/review-loop.md` |
