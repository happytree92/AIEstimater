# Handoff: start here

## Current build: the chat window quote. Only this.

The Owner approved this on 2026-12-22 (D-085): "yes, build the chat window
quote, and only that". Read this section first and stay inside it.

**Goal.** In the Open WebUI chat, someone types "Replace the clutch on a 2015
Mustang GT" and gets an itemized quote priced from the shop's own records.
They say "the customer is supplying the clutch" and the quote updates.

| Step | State |
|---|---|
| 1. Tools: find parts and past jobs, build and change a quote | Done (`src/estimator/tools/`) |
| 2. The quote shown in the chat, with sources, and "needs your price" where unknown | Done |
| 3. The conversation above, checked in the real Open WebUI on invented data | Done, with a scripted stand-in for the model |
| 4. The same with a live model, then about ten real jobs by the Owner | **Next, on 0.10.0.** Invented data first. The Owner runs it on their own machine (D-086). Agents never use a live key or ask for one |

**Where to look:** the tools and their rules in `src/estimator/tools/quote.py`, the
loop in `src/estimator/api/quote_chat.py`, the instructions in
`prompts/estimator.v2.md`, the whole conversation as a test in
`tests/integration/test_quote_chat.py`, the design in ADR-0039.

**Review status:** four rounds on 2026-12-22 found wording that put a wrong price
or hours on a quote. Two full release reviews of #40 (D-069) followed. The second
found nothing blocking. All findings are fixed with tests. When adding wording to `stated.py`, add it to the accept lists and to
`tests/unit/test_stated.py`. Never add a new form without a test.

**Known limits:** the model's judgement is untested. A user must state numbers
plainly. Two-word makes can miss past jobs. The deploy repository's own profile
must list the tools before production has them.

**0.9.0 is released** (#40, #41). The [upgrade notes](upgrade-0.9.0.md) hold the
changes and tests for the Owner's deployment. An outside audit then found that a
number could land on the wrong line and that the model could still state amounts.
**0.9.1 fixes those** (D-087). Do not use 0.9.0 for real quotes. #39 edits the same
files as #40 and predates it.

**0.10.0 adds the chat on OpenAI** (ADR-0040, D-088). The Owner has only an OpenAI key
and deploys with Portainer, so test any stack change with that key alone.

**Known gaps in reading one amount for two items** (last 0.9.1 check, none blocking).
Start the next work on `meant.py` here, and run `STRANGERS` through
`test_any_phrase_with_two_items_goes_nowhere` first:

- An item that is not on the quote can be missed when it comes first: "my cost on the
  slave cylinder and clutch kit is $900" and "need a slave cylinder and clutch kit, $900".
- "The price I have for the clutch kit and flywheel is $900" goes on the flywheel.
- Needless questions: "need the clutch replaced, 10 hours" and, for the front pads,
  "need front and rear brake pads, $80 each".

**Audit items still open, in its order:** chat evaluation cases that the Owner runs
with a capped key, a rehearsed restore and rollback with basic alerts, then the
fitment check on chat parts, customer names sent to the provider, login limits and
a threat model before real customer data. Owner only: private vulnerability
reporting, secret scanning and push protection in the repository settings.

**In scope:** what those four steps need. **On hold until step 4 is done:** any
new workspace screen or feature, service research (`feat/technical-estimates`),
more providers, price lists, browser enrollment, accounting links, refactoring.
If something else looks worth doing, write it under "Later" and carry on.

**Rules that shape it.** The model never supplies a price, and labour hours count
only when the user said them (plan §7.4, ADR-0039). The model sees part and job
names, never the shop's prices. Real records stay out of this repository and out
of coding sessions.

**Later:** a price list for fixed-price work, invoices without a matching
estimate, invoice dates, the hour-row gap listed below.

## 0.8.2 fixes (released as part of 0.9.0)

Based on published 0.8.1. See D-079. History checks ignore invoice rows
classified as fees and stay with the draft's vehicle. The first-start stack
follows the release version. CI runs the offline estimate replay. These
fixes add no migration and no dependency. Roll back to 0.8.1 if needed.

Next: the Owner merges the fixes, then the release PR. Check that the release
PR changes both image lines in `compose.first-start.yaml` and the clone
command in `docs/pilot.md`. Until it is released, a clone of v0.8.1 needs the
generated Compose file. The settings commit is a `feat:`, so release-please
will propose 0.9.0 if everything on this branch merges together. #39 edits the same first-start text in `README.md` and
`docs/pilot.md` and rewrites this file, so whichever merges second needs those
lines reconciled. Its warning that the stack pins 0.7.0 is then out of date.

The same branch also starts 0.9.0's groundwork, tests and tooling only:

- `tests/integration/test_retrieval_boundary.py` follows one pair through
  pending, rejection, approval, withdrawal, correction and reapproval in
  every place that reuses history. This covers step 1 of the plan in #39.
- `evals/run.py` can run OpenAI with component review and write a JSON report
  (D-080). No live run has been made. Next, the Owner sets a capped
  `OPENAI_API_KEY_EVALS`, picks an exact dated model and runs it, then the
  result goes in an ADR (ADR-0014).

Open for the Owner:

- Changing hour rows on an approved pair without classifications does not
  change its edition, so a proposal opened earlier can still be saved with
  the old hours. Recommended: advance the edition, which makes open proposals
  refresh and keeps the approval. The alternative is to require approval
  again. Default until answered: unchanged. Only an admin can do this, and
  the owner still confirms hours.
- **Check history** and `/suggest` list any unquoted line from a matching job,
  such as wiper blades on a clutch job. The assistant filters by scope and can
  hide plausible work, such as a pilot bearing for "Replace clutch".
  Recommended: keep both until real use shows which error costs more.

## 0.8.1 invoice review

Based on published 0.8.0. See ADR-0037 and D-078. Reopen an unapproved
pair from the review queue. Reprocessing reuses the stored PDFs. Check
the previous review, classification reset, stale tabs and explicit approval
with synthetic fixtures. No migration. Keep older writers offline because
they ignore editions and can change hour rows independently.

Verify the release tag, signed image index and both architectures after
publication. Prepare 0.9.0 from plan §10 and chat-plan next. The technical
estimates branch remains separate and needs review and live validation.
No deployment. Reserve ADR-0036 and D-077 for that branch.

## 0.8.0

Base 0.7.1. The owner approved autonomous public research and restricted
OpenAI access to relevant inventory and approved invoice descriptions.
See ADR-0035 and D-076. The workspace prepares a grouped proposal with
source labels, keeps local operation available and checks history again
before applying selections. No migration. Roll back to 0.7.1 if needed.

Run the synthetic conversation and budget checks with PostgreSQL. Verify
the signed image index and provenance after publication. Live provider
quality and private quoting time remain unmeasured.  No server deployment.

## Earlier milestones

For Codex sessions, follow [the Main, Ideas and Reviewer workflow](../AGENTS.md). The existing GitHub review action remains separate.

You are picking up this project with no chat history. This file tells you where things stand and what to do next. It is rewritten at the end of every session (ADR-0018). For what happened and why, read [`audit-log.md`](audit-log.md) (append-only history) and [`decision-guide.md`](decision-guide.md) (how to decide, plus small decisions). The rules are in [`../CLAUDE.md`](../CLAUDE.md), and the source of truth is [`DEVELOPER_PLAN.md`](DEVELOPER_PLAN.md).
- **0.7.0** — Migration 0008 adds branch ancestry. See [revision chat](workspace.md#follow-a-revision) and [first startup](pilot.md). See [research diagnostics](pilot.md#research-diagnostics) and the [release plan](chat-plan.md).
- **Approval groundwork** — Migration 0007 starts every existing pair pending. See [workspace](workspace.md) for approval, withdrawal and revision chat history. Keep older app versions away from migrated data because they ignore decisions. Live model and gateway validation remain open.
- **Workspace entry** — Both `/` and `/workspace/` load the login page in workspace mode. See [pilot setup](pilot.md). Next implement the [chat and setup plan](chat-plan.md). The published v0.6.1 image predates approval controls.

- **Conversational revisions** — See [revision workflow](workspace.md#revise-a-draft). Migration 0006 adds local build decisions, invoice hour annotations and separate customer and vehicle identities per draft. Existing jobs acquire identities on save. No name-based merging or accounting sync. Measure accuracy and sourcing time privately after the chat rework.
- **Estimating assistant** — Migration 0005 adds private turns, instruction history and call reservations. See [assistant workflow](workspace.md#estimating-assistant) and [provider setup](pilot.md#5-optional-external-research). Next validate live response quality and time savings privately. Accounting integration and customer links remain deferred.
- **Quote assembly** — See [repeat jobs](workspace.md#assemble-a-repeat-job), inventory selection, partial subtotals and the historical import queue. No database migration. Follow the version review policy in AGENTS.md.
- **Docker pilot** — Follow the [first deployment guide](pilot.md). Single-host workspace with local-only defaults, optional research override and distinct database roles. Run a synthetic job and verify recovery before private imports. Live provider and target-host verification remain open.
- **Estimate evaluation branch** — See [offline checks](../evals/README.md) and the [local admin check](workspace.md#testing-history-suggestions). Synthetic browser and replay checks passed. Live quality, real-world quoting time and private sample results remain unmeasured.
- **2026-12-14 development branch** — [Workspace](workspace.md) includes manual pricing, admin preferences, inventory, assisted draft proposals, editable drafts and frozen PDF revisions. Local database and browser tests used synthetic data and simulated research. Live provider evaluation and production validation remain open.
- **Automotive terminology branch** — Local job history supports selected aliases (D-066). Keep the vocabulary separate from catalogue SKU matching and customer exports. Validate additional terms against independent examples before widening the list.
- **2026-12-14 history relevance branch** — Job-specific local checks and synthetic recovery rehearsal complete. See the audit log for measured limits. Live model and private pilot validation remain open.
- **2026-12-14 technical references branch** — Local technical PDFs and page citations are available (migration 0004). See [workspace instructions](workspace.md).
- **2026-12-14 checks branch** — Confirmed jobs now flag increased quantities. Manual part references and ambiguous catalogue matches can stop export pending a decision.
- **2026-12-14 history branch** — Admin import of text PDF pairs, revision-linked invoices, checks against subtotals, private local comparison and missing-work prompts are implemented (ADR-0034). Keep the pilot synthetic until access and recovery checks pass.
- **Previous handoff:** 2026-12-13, session 1 part 31 (agent): **M3's code is merged and `v0.2.0` is released.** The coder merged every open PR at the Owner's words (D-055): app #12 to #16 and the release PR #17, deploy #1 to #5. `v0.2.0` (index `sha256:0974c337…`) holds `linux/amd64` and `linux/arm64` images and the runtime-role grants; the deploy repository pins it, and its Portainer stacks are regenerated. The local Portainer stack was run end to end on `0.2.0` with stand-in values (amd64). The Owner has a first-use guide for the agent on the ARM64 test machine (kept outside the repositories; it inlines the deploy repository's `portainer/stack.local.yml`). M3's Definition of Done (a deploy by merging a bump, rehearsed rollback and restore, the Open WebUI checklist) is still to do.
- **Current milestone:** M3, production pipeline ([issue #4](https://github.com/happytree92/AIEstimater/issues/4)). First target: a local ARM64 test machine behind the Owner's reverse proxy; then a VPS with Newt and Pangolin (D-050).
- **Previous milestone:** M2, CI and release chain ([issue #3](https://github.com/happytree92/AIEstimater/issues/3)): done with `v0.1.0` (the release came from a `Release-As` footer instead of a `feat:` commit, D-047), pending the Owner's verification of its signature and attestation (§3); issue #3 stays open until then. M1's live chat with a real key is still to do (§3).
- **Next milestone:** Historical estimate and invoice reconciliation (D-059).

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

- **Independent review (D-058):** follow AGENTS.md and docs/review-loop.md.
  No scheduled check-ins. Batch changes and check exact review inputs first.
- What runs: `docker compose up --build`, then Open WebUI at `localhost:3000` → "Estimator" → streamed reply → a row in `llm_calls`. Verified with a stand-in for the Anthropic API. See `docs/architecture.md`.
- **Numbers guard (D-037, D-040; Owner: "currency amounts"):** until M5, every number in a block (paragraph, list or table) that mentions money is replaced with `[number removed]`, and so is every number in the next block if the money block ends with a colon, and in a money heading's section (sub-headings included); other numbers are kept. "CAD" and "RUB" count only in upper case next to a number. Accepted gaps are listed in ADR-0022.
- **Crash logs** carry the route, status, duration, exception type, profile and a traceback with no locals and **no exception messages** (D-036). A handler's `log_context` can't replace the report's own fields.
- Tests: 295 pass, at 100 % coverage with PostgreSQL, on this repository's first commit (run before pushing). That covers unit tests (including the workflow guards in `tests/unit/test_workflows.py`), integration tests on PostgreSQL, and contract tests replaying recorded Open WebUI requests.
- **No attribution in commits or PR descriptions** (D-035, `CLAUDE.md`): no `Co-Authored-By` with a non-noreply email, no `Claude-Session:` trailer, no session links. Two `commit-msg` hooks enforce part of it. **A clone set up before D-035 must run `bash scripts/install-hooks.sh` again** to get them (`security.md` §2).
- The cloud session uses the personal environment `AIEstimater` (Default plus `pkg-containers.githubusercontent.com` for GHCR images, D-028).

## 2. Next action

- D-060 introduces revision 0002 (additive). Use disposable local databases for development. Never downgrade populated production storage.

- **M3 merged (D-055):** app #12 `bfb8c8a`, #13 `afcb85e`, #16 `6b57318`, #14 `f1cf556`, #15 `acecbd8`, release #17 `e813fe5` (`v0.2.0`); deploy #1 `b21189f`, #2 `fc6727d`, #3 `8dfc088`, #4 `f2595d9`, #5 `831e867` (pin `0.2.0`). The reviewer checked every merge afterwards (audit log part 31). **D-056 limits D-055 to exactly those PRs: #18 and every later PR fall under `CLAUDE.md` rule 5, so the Owner merges.**
0. **Next: the Owner's first test on the ARM64 machine** (the deploy repository's `portainer/README.md`, and the first-use guide the Owner holds). Act on what it reports: fixes go to the deploy repository's template and are regenerated, never into a pasted stack. Then M3's Definition of Done: deploy with doco-cd by merging a bump, rehearse a rollback and a restore (`docs/runbooks/`), check the Open WebUI hardening list.
   - **Watch on the doco-cd targets:** a target whose database was initialised before `estimator_app` existed fails the grant step in `migrate` (fresh volume, or create the role as in the init script). The VPS target's `offsite` profile needs `secrets/offsite.enc.env`.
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
   8. **The first release (D-047, D-053): done.** #10 was squash-merged with a `Release-As: 0.1.0` footer, release-please opened the release PR #11, and the coder merged it at the Owner's words (D-053); that tagged `v0.1.0` and published the image (audit log part 27).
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
> **Gate status (audit log part 27):** the coder's reminder listed the deploy repository, the pre-migration backup, §13 Q4, Q5, Q7 and Q10, the `llm_calls` retention period and the image's visibility. The Owner created the repository, answered the backup question, Q4 (with the image's visibility), Q5, Q7 and Q10 (D-048 to D-051), and said to go on with M3. The items still open below were not answered; the Owner went ahead with them open.
>
> 1. Done: the `main` ruleset is active and enforced, with the required checks. Still open: CODEOWNERS review needs a second account (`docs/review-loop.md` §4).
> 2. Done: the pre-migration backup is a separate `backup` service (D-048).
> 3. **The first release:** release PR, tag and image checked (audit log part 27). **Still open: verify the signature and the attestation** (row below).
> 4. Optional: `ANTHROPIC_API_KEY_REVIEW` for the CI review (ADR-0027).
> 5. Done: the image is public, for `linux/amd64` and `linux/arm64` (D-050).
> 6. §13 Q4, Q5, Q7 and Q10: answered (D-049 to D-051). **Still open:** confirm ADR-0016; the retention period for `llm_calls`; the Open WebUI "Tether" risk; the optional Unicode-numeric stripping.

| Item | Needed before | Default if unanswered |
|---|---|---|
| **Add the required check "Image build (linux/arm64)" to the `main` ruleset** (ADR-0029; Settings → Rules → Rulesets → main → Require status checks, or re-import `.github/rulesets/main.json`). The arm64 image itself is published with `v0.2.0`. | Now | amd64 only |
| **Turn on secret scanning, push protection and private vulnerability reporting** (Settings → Advanced Security; `security.md` §1.4). Free on a public repository; `SECURITY.md` points reporters to private vulnerability reporting. | Now | Off; gitleaks in pre-commit and CI is the only secret control |
| **Keys for CI (ADR-0027):** create Anthropic keys for CI review and CI evals, each with a spend cap, and add them as repository secrets `ANTHROPIC_API_KEY_REVIEW` and `ANTHROPIC_API_KEY_EVALS`. Optionally set the repository variable `REVIEW_MODEL` (default `claude-sonnet-5-5`). Allow `anthropics/claude-code-action` (`security.md` §1.5, §1.6). | Using `review.yml` | The CI review is skipped with a notice; the review loop goes on as now |
| **Verify the `v0.2.0` signature and attestation** (the agent's network cannot reach Sigstore). On any machine with `cosign` and `gh`: `cosign verify ghcr.io/happytree92/estimator@sha256:0974c337ca91f7196e07449b9424a73c01823b78ff9aad2c78c79ccb8653e7fd --certificate-oidc-issuer https://token.actions.githubusercontent.com --certificate-identity https://github.com/happytree92/AIEstimater/.github/workflows/publish.yml@refs/heads/main`, then `gh attestation verify oci://ghcr.io/happytree92/estimator@sha256:0974c337ca91f7196e07449b9424a73c01823b78ff9aad2c78c79ccb8653e7fd --repo happytree92/AIEstimater --signer-workflow happytree92/AIEstimater/.github/workflows/publish.yml`. Both must succeed. This is the image the deploy repository pins. | M3: before the first deploy | Unverified |
| **Verify the `v0.1.0` signature and attestation** (the agent's network cannot reach Sigstore). On any machine with `cosign` and `gh`: `cosign verify ghcr.io/happytree92/estimator@sha256:916c3574c93b5e578879a3cd22710cb4b65423c3c25a44753accbf0e29c6784d --certificate-oidc-issuer https://token.actions.githubusercontent.com --certificate-identity https://github.com/happytree92/AIEstimater/.github/workflows/publish.yml@refs/heads/main` (the release ran `publish.yml` from `release-please.yml` on `main`, so that is the signing identity), then `gh attestation verify oci://ghcr.io/happytree92/estimator@sha256:916c3574c93b5e578879a3cd22710cb4b65423c3c25a44753accbf0e29c6784d --repo happytree92/AIEstimater --signer-workflow happytree92/AIEstimater/.github/workflows/publish.yml`. Both must succeed. | M2 sign-off; before the first deploy | Unverified: issue #3 stays open |
| **When you squash-merge a PR,** keep GitHub's default commit message (the PR title and its commits' messages), or write your own. Never paste the PR description: the tooling adds a "Generated by Claude Code" footer to every description it edits (D-038), and D-035 keeps that out of `main`. | Every merge | — |
| **Backups (ADR-0031, deploy PR #3): approve, or say what to change.** (a) The new image `ghcr.io/restic/restic` for the off-site copy. (b) Deleting local dumps after 14 days. (c) Files users attach in Open WebUI chats (the `openwebui-data` volume) are not backed up; chats themselves are, in its database. Say yes, or what you want instead; your answer goes in the decision register. Deploy PR #3 is merged with these defaults (D-055). | The first real deploy | (a) restic, (b) 14 days, (c) attachments not backed up |
| **Squash merges stamp your account's timezone** in author dates (a non-UTC offset), not UTC as `CLAUDE.md` asks; the archive's history showed it, and this repository's first commit does not. The merge API takes no date. Check whether setting your GitHub profile's time zone to UTC helps (unverified); otherwise each merge shows the offset. | Next merge | Accepted |
| Optional: also strip every character with a Unicode numeric value in money context (catches "Ⅻ", "①", "½"; also removes the "²" in "m²")? | M3 deploy | Not stripped (ADR-0022 gap) |
| Protect the reviewer's rules on `main` (CODEOWNERS, branch protection): `docs/review-loop.md` §4 | Trusting the loop | The coder could still change the rules in a later commit |
| **One live chat with a real Anthropic dev key** (`docker compose up --build`, then chat in Open WebUI). It is the only part of M1's Definition of Done not run with a real provider. | M1 sign-off | Not done |
| Approvals setting vs. self-authored PRs (`security.md` §1.2) | Branch protection | Not applied |
| §13 Q9: models per profile and spend cap (asked again; no answer yet) | M2 | Plan §6 examples are in use (D-015) |
| Confirm ADR-0016 (agents have no production access). §13 Q4, Q5, Q7 and Q10 are answered (D-049 to D-051). | M3 | Proposed |
| **§13 Q1: taxonomy** | M4 | See D-059 and the preview API. Confirm further categories before extending it. |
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
bash scripts/install-hooks.sh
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
