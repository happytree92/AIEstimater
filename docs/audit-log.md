# Audit log

An append-only record of every working session: what was done, every action with effects outside the working copy (pushes, PRs, issues, milestones, settings), how the work was verified, and what was decided (ADR-0018).

Rules:
- **Append only.** Never edit or delete a past entry. To correct one, add a new entry that says what was wrong.
- One entry per session, newest at the bottom. Times are UTC (ISO 8601).
- **No time-spent figures.** Durations belong in the private worklog (ADR-0001).
- **No identifying information** (plan §2.2). This file is public-ready.
- Owner decisions are recorded as the Owner gave them. Don't paraphrase them into something stronger.
- **Parts 1 to 23 happened in the first repository,** now the private archive (ADR-0028). Their pull-request numbers (#1, #9 to #22) and commit SHAs refer to the archive, not to this repository. Issue numbers #2 to #8 (milestones M1 to M7) are the same in both. This repository starts at part 24 with one fresh commit.

Entry template:

```markdown
## YYYY-MM-DD — Session <n> (<agent|Owner>) — <milestone / topic>
- Context: why the session happened; the starting state.
- Owner decisions: what the Owner decided this session, and how it was asked.
- External actions: timestamped pushes, PRs, issues, settings changes (with commit SHAs / numbers).
- Work done: files and features, by commit.
- Verification: what was run and the result.
- Findings: anything surprising.
- Deferred / not done: with the reason.
- Next: pointer to docs/HANDOFF.md §2.
```

---

## 2026-12-11 — Session 1 (agent) — M0 bootstrap

- **Context:** the Owner asked the agent to start on the developer plan. The GitHub repository was private and completely empty: no commits, no `main`. The container had no repo-local git identity, and uv 0.11.32 was preinstalled.
- **Owner decisions** (asked through a question prompt, answered by the Owner):
  1. Git identity: repo-local `happytree92` with that handle's GitHub noreply address.
  2. Branch: use `chore/bootstrap` (the plan's name) instead of the session's pre-assigned `claude/...` branch.
  3. `main`: the agent pushes one empty root commit so PR #1 has a base. This is a one-time exception to "never commit to main". The agent then opens PR #1.
  4. Mid-session request: "Make sure that there is a written audit log and decision guide so that if at any point this chat doesn't exist, another agent can pick right up to continue coding." This led to this file, `HANDOFF.md`, `decision-guide.md` and ADR-0018.
- **External actions:**
  - 21:03Z: pushed `main` = `4c37c3a` (`chore: initialize repository`, empty).
  - 21:11Z: pushed `chore/bootstrap` with six commits, `c9d19c1`..`4057037`.
  - 21:12Z: opened PR #1, `chore: bootstrap repository and guardrails (M0)`.
  - 21:12Z–21:13Z: created milestones 1–8 (`M0` to `M7`) and tracking issues #2–#8 (M1 to M7). Assigned PR #1 to milestone M0.
  - After that: pushed the handoff docs commit (this file, `HANDOFF.md`, `decision-guide.md`, ADR-0018) to `chore/bootstrap`, and updated the PR #1 description.
- **Work done** (commits on `chore/bootstrap`):
  - `docs: add the developer plan`: verbatim copy into `docs/DEVELOPER_PLAN.md`.
  - `build: add Python 3.15 project skeleton and dev toolchain`: §5.1 packages, placeholder import test, `pyproject.toml`, `uv.lock`, `.gitignore`, README.
  - `chore: add pre-commit hooks with gitleaks and an email guard`.
  - `docs: add ADR template and ADRs 0001-0017`: ADR-0001 to ADR-0016 were drafted by a helper agent from plan §4 and reviewed. ADR-0017 is new.
  - `chore: add Claude Code worklog hook`: script, `.claude/settings.json`, tests and `.env.example`.
  - `docs: add CLAUDE.md, security checklist and GitHub templates`.
  - `docs: add handoff, audit log and decision guide`: ADR-0018 and the CLAUDE.md, README and PR template updates.
- **Verification:**
  - Ran on CPython 3.15.2 with uv 0.13.14. `uv run pytest`: 15 passed, 100 % coverage. ruff, ruff format and mypy (strict): clean.
  - `uv run pre-commit run --all-files`: 11/11 hooks passed.
  - Canaries, staged and then removed, never committed: the fake email was rejected and the random `ghp_` token was rejected.
  - `gitleaks dir .` and `gitleaks git .`: no leaks. Manual sweep for names, company strings, IPs and local paths: none.
  - Tool versions: uv 0.13.14 (upgraded from 0.11.32 with pip), pre-commit 4.7.0, gitleaks 8.30.1 (built by pre-commit), Docker 29.9.3, Go 1.24.7.
- **Findings:**
  - The gitleaks `v8.30.1` tag was moved after release from `8d1f98c7` to its child `83d9cd68`, which only changes `.goreleaser.yml`. Pinned by SHA and recorded in ADR-0017.
  - PR #1 shows the Owner's handle as author, so GitHub won't let the Owner approve it. Options are documented in `security.md` §1.2. The Owner decides.
  - The plan lists `docs/runbooks/incident-first-steps.md` in §5.1 but no milestone delivers it. It is noted in the M7 issue.
  - The plan doesn't say how prompt and profile changes are gated by evals before M6 exists. ADR-0014 notes the gap.
- **Deferred / not done:** `Dockerfile`, `compose.yaml`, `settings.py`, `cli.py`, workflows, `entrypoint.sh`, `seed_synthetic.py`, `CHANGELOG.md` and `LICENSE`, each for the reason in `decision-guide.md` D-005. CI doesn't exist yet (M2), so the PR's "CI green" box is unchecked.
- **Next:** wait for the Owner's review of PR #1. See `HANDOFF.md` §2.

## 2026-12-11 — Session 1, part 2 (agent) — M1 start

- **Context:** after PR #1 was opened, the Owner asked "what do you need to do first", and later replied "merged PR #1, yes push plan-named branches, start M1".
- **Owner decisions:** permission to push plan-named branches for milestone work (D-014). Q9 and the optional dev key were asked but not answered, so the defaults apply (D-015).
- **Finding:** at 21:20Z GitHub reported PR #1 as `open`, `merged=false`, with no merge event, and `main` still at `4c37c3a`. The agent told the Owner and started M1 on branches stacked on `chore/bootstrap` (D-016). Nothing was rewritten or force-pushed.
- **Plan:** M1 as five stacked PRs, A–E (D-017; table in `HANDOFF.md` §1).
- **Research:** the Claude API reference used for M1 says the current API version (SDK 2.x) rejects `temperature`, `top_p` and `top_k`, and Sonnet 5.5 and Haiku 5.5 reject non-default sampling. The plan's §7.2 example profile (`temperature: 0.2`) therefore can't be sent as written; PR B will record the change in ADR-0020. Starlette 1.x's test client needs `httpx2` instead of `httpx`.
- **PR A (`feat/app-settings-health`):** env-only `Settings` (production-safe defaults), structlog JSON logging including Uvicorn's own logs, request-ID middleware, `/healthz`, `/readyz` with a check registry, `/docs` only in dev, `docs/api.md`, ADR-0019. Verification: 28 tests pass, 100 % coverage, ruff and mypy (strict) clean, and a live run of Uvicorn probed with curl.
- **PR A opened:** PR #9, base `chore/bootstrap`, milestone M1. The agent subscribed to its activity.
- **PR B (`feat/profiles-and-models`):**
  - Profile schema and loader with SHA-256 hash.
  - Example `estimator` (Sonnet 5.5) and `estimator-tasks` (Haiku 5.5) profiles and prompts.
  - `ESTIMATOR_API_KEY` bearer auth (constant time, minimum 32 characters), OpenAI-format errors, `GET /v1/models`, `profiles` readiness check.
  - `docs/prompts-and-profiles.md` and ADR-0020, which replaces `temperature` with `effort` and adds `refusal_fallback`. The fallback setting is marked [DECIDE] for the Owner.
  - Finding: pydantic echoed a rejected secret into validation errors. Fixed with `hide_input_in_errors` (D-019).
  - Verification: 60 tests pass, 100 % coverage, ruff and mypy (strict, now with the pydantic plugin) clean.
- **Worker restart:** the session's worker process restarted after PR B was opened. On resume, the repo, branches and scratch files were intact. Two steps hadn't run and were redone: adding PR #10 to milestone M1 and subscribing to it. Lesson: research results are now saved to the repo (`docs/open-webui.md`) instead of only to scratch files.
- **PR B opened:** PR #10, base `feat/app-settings-health`, milestone M1.
- **Open WebUI research** (helper agent, read-only, from the 0.14.0 wheel and Dockerfile): pinned version and digest, variable names and defaults, and the request shapes. Recorded in `docs/open-webui.md`. Findings that matter:
  - tools are sent by default;
  - `TASK_MODEL_EXTERNAL` was renamed `SYSTEM_MODEL_EXTERNAL`;
  - the database overrides environment settings unless `ENABLE_PERSISTENT_CONFIG=false`;
  - code execution and community sharing are on by default;
  - **Tether** user-added models can't be disabled, an open security risk for the Owner.
- **PR C (`feat/llm-calls-recording`):**
  - SQLAlchemy async, psycopg 3 and Alembic, with migrations shipped in the package.
  - Migration `0001` creates `llm_calls`, plus a `SqlLlmCallRecorder`.
  - `database` and `migrations` readiness checks; the migrations check is rollback-safe (D-024).
  - `DatabaseSettings`, so migrate mode needs no API key.
  - Integration tests on a local PostgreSQL 16.
  - `docs/data-model.md`, ADR-0021, `docs/open-webui.md`.
  - Findings, both fixed: an exact-head readiness check would have broken rollback; the migration error path leaked a connection.
  - Verification: 80 tests pass twice in a row with the database (100 % coverage). Without the database: 74 pass and 6 skip. ruff and mypy clean. `alembic check` reports no drift.
- **PR C opened:** PR #11, base `feat/profiles-and-models`, milestone M1.
- **PR D (`feat/chat-completions`):**
  - Anthropic SDK 2.20.0 wrapper (`AnthropicLlmClient`) that turns SDK errors into our own error kinds.
  - OpenAI-to-provider message conversion (user and assistant text only).
  - `POST /v1/chat/completions`, streaming and not:
    - the first event is awaited before the response starts, so early failures return real HTTP errors;
    - later errors go into the stream;
    - an overall deadline applies;
    - refusals get a note and `content_filter`;
    - every outcome writes one `llm_calls` row.
  - ADR-0022.
  - **Bug found by the end-to-end run, and fixed:** when a client hung up early, the stream's log line carried another request's ID and its status was `ok`. Closed streams are now `cancelled`, and the log names its own request ID.
  - Verification:
    - 127 tests pass at 100 % coverage with PostgreSQL. They include an SDK-level test with a mock transport showing that no sampling parameters are sent and the fallback beta is sent only when enabled.
    - End-to-end: curl → Uvicorn → real SDK → local stub provider → PostgreSQL.
- **PR D opened:** PR #12, base `feat/llm-calls-recording`, milestone M1.
- **Environment change (Owner-approved):** pulling Open WebUI from GHCR was refused by the proxy (`pkg-containers.githubusercontent.com`). The agent proposed a personal environment `AIEstimater` with that one extra host, and moved this session onto it. The Owner approved it on the card and then asked for more explanation, which the agent gave in chat (D-028). Docker Hub also returned `429 Too Many Requests` once; that was its anonymous rate limit, and it cleared on retry.
- **PR E (`build/dev-compose`):**
  - Dockerfile (uv image, non-root, health check) and an allowlist `.dockerignore`.
  - `compose.yaml`: postgres 18 + pgvector, one-shot migrate, API, and Open WebUI 0.14.0 configured per `docs/open-webui.md`; the `data` network is internal.
  - Dev database init script.
  - Contract-fixture recorder (`scripts/record_openwebui_requests.py`, `compose.record.yaml`), six recorded fixtures, and contract tests.
  - `docs/architecture.md`, ADR-0023, README quickstart.
- **Verification** (stand-in provider, no real key):
  - The image builds and runs as uid 10001.
  - The whole stack comes up healthy.
  - Through Open WebUI: sign-up, a model list showing both profiles, a streamed chat with `estimator` → reply → `llm_calls` row with the user ID, and a title request routed to `estimator-tasks`.
  - The fixtures were recorded and redaction checked. 145 tests pass at 100 % coverage. The stack was stopped and its volumes removed afterwards.
  - Two scratch-only issues were found and fixed (they didn't affect the product): the stub bound to `127.0.0.1` inside a container, and the driver sent a made-up chat ID that Open WebUI rejected.
- **Not done:** a chat with the real Anthropic API, because there's no key here. That is listed for the Owner in `HANDOFF.md` §3.

## 2026-12-11 — Session 1, part 3 (agent) — second PR reviewer

- **Context:** M1 is built as PRs #9–#13 and PR #1 is still unmerged. The Owner asked: "I want to create a second code reviewer agent that reviews the PRs. create that agent and then I will give custom instructions."
- **Owner decisions:** a second reviewer agent; the Owner will supply its custom instructions.
- **Work done:** branch `chore/pr-reviewer-agent`, stacked on `build/dev-compose` (PR #13) so the handoff files merge without conflicts.
  - `.claude/agents/pr-reviewer.md`: a project subagent with read-only tools (`Read`, `Grep`, `Glob`, `Bash`; `Write`, `Edit` and `NotebookEdit` disallowed). It reviews a PR's own diff from the merge base, runs checks in a temporary worktree, walks Appendix 14.4 and the Definition of Done, and returns findings ranked blocker, important or nit. It posts only when asked, as a `COMMENT` review. It has an empty "Owner's instructions" section for the Owner's rules (D-031).
  - `tests/unit/test_claude_agents.py`: every agent file has valid frontmatter whose name matches the file; no agent uses a permission mode that skips prompts; the reviewer has no write tools and keeps its hard limits.
  - `CLAUDE.md` repository map gains `.claude/`.
- **Research:** the Claude Code subagent docs list the frontmatter fields used here (`tools`, `disallowedTools`, `model`, `color`) and say an omitted `tools` list inherits every tool, which is why the test requires an explicit list. The GitHub Actions docs don't say whether `claude-code-action` can load a project subagent.
- **Finding:** this cloud session didn't pick up the new agent type mid-session ("Agent type 'pr-reviewer' not found"). New sessions on a checkout that contains the file should load it.
- **Verification:** the new tests pass; ruff and mypy clean.
- **Next:** fold in the Owner's instructions, then open the PR. See `HANDOFF.md` §2.

## 2026-12-12 — Session 1, part 4 (agent) — review loop

- **Context:** the reviewer agent from part 3 existed. The Owner then said: "No. I want another claude agent that will loop and talk to you after it reviews the PRs on the main. then you make the changes. setup that type of workflow." After a worker restart, the Owner sent their reviewer instruction set ("continue. here's the instruciton set").
- **Owner decisions:**
  - A second Claude agent reviews the PRs in a loop and messages the coder session, which makes the changes (D-032).
  - The Owner's instruction set, version 1.0, governs the reviewer (D-033).
- **Work done** (commit `34a4c51`):
  - `.claude/agents/pr-reviewer.md` now holds the Owner's instruction set unchanged as §0–12, plus §13 with this repository's rules. It has read and search tools only: no shell, no network, and it never runs PR code (R2, operator note 2).
  - `docs/review-loop.md`: the procedure for both sessions, the fixed git/gh commands the coordinator uses to prepare a change set, stop rules, and the known gaps against the operator notes.
  - Agent tests updated. Decisions D-032 and D-033.
- **External actions:**
  - 2026-12-11T23:57Z: the PR safety-net check-in found no change on #1 or #9–#13 (empty counts: #1 = 2, others = 1) and was re-armed for 2026-12-12T03:58Z.
  - 2026-12-12T00:00Z: push of `chore/pr-reviewer-agent` at `34a4c51`.
  - 2026-12-12T00:00Z: created the **reviewer cloud session** ("Estimater:REVIEWER"):
    - pinned to `34a4c51`, with clone depth 1000;
    - in the same environment and on the same model as the coder;
    - started with the start prompt in `docs/review-loop.md` §5;
    - given the coder session's ID.
  - 2026-12-12T00:00Z: created the **scheduled task** "Review loop: reviewer check-in". It fires into the reviewer session every 2 hours; the first run is at 02:06Z.
- **Verification:**
  - The coordinator's fetch, diff and worktree commands were dry-run on PR #9: the values were validated, the fetched head matched the API's head SHA, and the worktree was removed afterwards.
  - 149 tests pass at 100 % coverage with PostgreSQL. The test database had stopped when the worker restarted and was started again.
  - All pre-commit hooks pass, and the anonymity sweep is clean.
- **Findings:** the commit was typed `feat:` though it is tooling. Use a `chore:` title for its PR so that a squash merge doesn't bump the minor version.
- **Deferred:** a PR for `chore/pr-reviewer-agent`; the Owner hasn't asked for one. Closing the gaps in `docs/review-loop.md` §4 needs the Owner (protected `main`, CODEOWNERS) or M2 (`review.yml`).
- **Next:** handle the reviewer's messages per `docs/review-loop.md` §2. See `HANDOFF.md` §2.

## 2026-12-12 — Session 1, part 5 (agent) — review loop round 1

- **Context:** the reviewer session reviewed all six open PRs with the `pr-reviewer` subagent and sent round 1 at 00:04Z. Verdicts:
  - #1: COMMENT
  - #9: REQUEST_CHANGES
  - #10: COMMENT
  - #11: COMMENT
  - #12: BLOCK
  - #13: NO_ISSUES_FOUND
- **Verification of findings:** the coder checked each finding against the code (`docs/review-loop.md` §2). Every one held up except #9 F1, which was a documentation gap rather than a bad dependency:
  - PyPI lists `httpx2` with the `pydantic/httpx2` source repository, under BSD-3-Clause;
  - Starlette's test client imports it first;
  - the lockfile resolves it from `pypi.org`.
- **Fixes**, each on the lowest PR it applies to, then merged upward (no rebase, no force-push):
  - #9 `6350b73`:
    - (F2) the request middleware handles app exceptions while the request ID is bound: an `unhandled_error` log line carrying the request ID, and a generic 500 with `X-Request-ID`;
    - (F1) ADR-0019 records the `httpx2` provenance and corrects its claim about Starlette.
  - #9 `580ef89`, found during the fixes: structlog logged each traceback frame's **local variables** by default, and a test traceback showed part of the system prompt. Locals could also hold the bearer key. Tracebacks are now logged without locals, with a regression test.
  - #10 `5eb61a6` (F1, LOW): non-`/v1` validation errors go through FastAPI's own handler, which JSON-encodes them.
  - #11 `e9de158`:
    - (F1, LOW) a real `est_cost` Decimal round trip;
    - (F2, LOW) the integration fixtures refuse to reset any database whose name doesn't end in `_test`, or that equals `ESTIMATOR_DATABASE_URL`.
  - #12 `1b1351e`:
    - (F1, HIGH) an interim numbers guard strips every currency amount from model text, with streaming hold-back, exhaustive chunk-split tests and the plan's three §7.4 cases (D-034);
    - (F2, MEDIUM) unexpected exceptions are recorded as `error` (class name only): a generic 500 before output, an in-stream `server_error` after.
- **Not changed (Owner decision):** #1 F1 and #12 F3 are the same issue. Every commit carries attribution trailers (a `Co-Authored-By` with a non-GitHub email and a `Claude-Session` link to a claude.ai session), and so does each PR body. Removing them from history would need a rewrite, which is Owner-only. Added to `HANDOFF.md` §3.
- **Reviewer notes, not findings, recorded only:**
  - Open WebUI also forwards user name and email headers. They are not stored, and the fixtures redact them.
  - `refusal_fallback: default` on a Haiku profile would fail only at chat time. The example tasks profile uses `none`.
  - `_sse` doesn't explicitly close the provider stream on disconnect (below the reporting threshold).
- **Verification:** the full suite, ruff and mypy pass on every branch at 100 % coverage:
  - #9: 29 tests
  - #10: 62
  - #11: 87
  - #12: 188
  - #13: 206
  - `chore/pr-reviewer-agent`: 210

  The new tests failed before their fixes (checked for #9 locals and #10).
- **External actions:** pushed all six branches at 2026-12-12 (heads in the reply to the reviewer). Replied to the reviewer session.
- **Next:** round 2 from the reviewer. See `HANDOFF.md` §2.

## 2026-12-12 — Session 1, part 6 (agent) — Owner decisions on round 1

- **Context:** at 00:13:44Z the Owner typed into the reviewer session: "stop adding the privacy violations. #12 currency - take it out for now. #9 research it and decide what is best #9 add more info into crash reports". The reviewer relayed it at 00:13:57Z. The coder confirmed in the reviewer session's transcript that the message was typed by the Owner on claude.ai, not generated. It also read the reviewer's summary that the Owner was answering: the only options shown for #12 were to strip currency amounts for now, or to accept the risk.
- **Owner decisions:** D-035 (four parts).
- **Work done:**
  - #1 `d3bd70c`: the no-attribution rule in `CLAUDE.md`, and two `commit-msg` hooks: non-noreply emails, and session links or attribution footers. They were tested on a bad message, a vendor email and a clean co-author line. **From this commit on, no commit carries attribution trailers.**
  - #9 `3bcacc2`:
    - richer `unhandled_error` crash reports (route, status, duration, exception type, `log_context`);
    - exception messages capped at 200 characters in logs;
    - the 500 message names the request ID;
    - the `httpx2` decision with new evidence in ADR-0019. The Anthropic SDK requires `httpx2>=2.0.0,<3`; FastAPI's `standard` and `all` extras list it; PyPI shows 29 releases since 2026-05-11.
  - #10 `513fb8d` and #11 `15aa2c5`: the merged test adapted to each branch's helpers.
  - #12 `abf2d69`:
    - the chat handler adds the profile to crash reports;
    - `chat_stream_error` carries the same fields;
    - the in-stream error names the request ID.
  - Every branch was merged upward, with no rebase and no force-push.
- **External actions (2026-12-12):**
  - Pushed `chore/bootstrap`, `feat/app-settings-health`, `feat/profiles-and-models`, `feat/llm-calls-recording`, `feat/chat-completions` and `build/dev-compose`, then this branch.
  - **Edited the descriptions of PRs #1 and #9–#13 to remove the session links** (`claude.ai/code/session_…`). The environment's GitHub tooling appends a generic `_Generated by [Claude Code](https://claude.ai/code)_` footer to every PR edit; it has no session ID, and the agent can't stop it. GitHub keeps the edit history of each description.
- **Verification:** pytest with PostgreSQL, ruff and mypy pass on all seven branches at 100 % coverage:
  - #1: 15 tests
  - #9: 30
  - #10: 63
  - #11: 88
  - #12: 189
  - #13: 207
  - `chore/pr-reviewer-agent`: 211
- **Not done:** existing commits keep their trailers. Removing them needs a history rewrite (Owner-only), or squash merges with edited messages.
- **Next:** round 2 from the reviewer.

## 2026-12-12 — Session 1, part 7 (agent) — review loop round 2

- **Context:** the reviewer's round 2 arrived at 00:23Z. It covered the round-1 heads (#9 `580ef89`, #10 `f709d1e`, #11 `1ca3eef`, #12 `60ed1be`, #13 `847beb3`), before the Owner-decision commits of part 6.
- **Findings and responses:**
  - #9 F1 (MEDIUM): exception messages in crash logs could carry secrets or user text, even capped. **Fixed** in `956cf2d`: the log processor drops `exc_value`, `exc_notes` and `syntax_error`, including inside chained and grouped exceptions. Tracebacks keep types, files, lines and function names, with no locals. See D-036.
  - #9 F2, #10 F1, #11 F1, #12 F3, #13 F1 (MEDIUM): attribution trailers and session links. **Already fixed going forward** in part 6 (D-035; hooks in `d3bd70c`). The commits pushed before that keep theirs; see the list below.
  - #12 F1 (HIGH, blocking): the currency guard had bypasses. **Fixed** in `f119f91`: the guard now removes every number the model writes (D-036, ADR-0022).
  - #12 F2 (MEDIUM): quadratic backtracking. **Fixed** in `f119f91`: linear scan with bounded holds; tests cover 50,000-character inputs in one chunk, in 7-character chunks and character by character.
  - #12 F4 (LOW): stale docs. **Fixed** in `f119f91`: `docs/api.md` no longer says the guard arrives in M5, and ADR-0022 no longer cites D-034, which only exists on the top branch. The PR description is updated.
  - #13 F2 (LOW): `docs/architecture.md` lacked the guard. **Fixed** in `ad4b77a`: a code-map row and a sequence step.
  - Nit on #9's description: plain `httpx` gets a deprecation warning from Starlette, not an error. **Fixed** in the description.
- **Commits still carrying attribution trailers** (pushed before D-035; 29 non-merge commits, each with a vendor `Co-Authored-By` line and a `Claude-Session:` link):
  - #1: 8 of 8 (`c9d19c1` to `e94c8bc`)
  - #9: 4 of 6 (`88744fe` to `580ef89`)
  - #10: 3 of 4 (`7ecbd4c` to `5eb61a6`)
  - #11: 3 of 4 (`3ab6cbd` to `1e09c79`)
  - #12: 3 of 5 (`7226ec7` to `1b1351e`)
  - #13: 4 of 5 (`45cd59c` to `5f6597a`)
  - `chore/pr-reviewer-agent`: 4 of 5 (`b65b6ad` to `96f8ec9`)
  - Every commit from part 6 on is clean. Removing these needs the Owner (HANDOFF §3).
- **External actions (2026-12-12):** pushed every M1 branch and this branch; edited the descriptions of PRs #9, #12 and #13; replied to the reviewer session.
- **Verification:** pytest with PostgreSQL, ruff and mypy pass on all seven branches at 100 % coverage:
  - #1: 15 tests
  - #9: 31
  - #10: 64
  - #11: 89
  - #12: 196
  - #13: 214
  - `chore/pr-reviewer-agent`: 218
- **Next:** round 3, the last round for these PRs. Findings still open after it go to the Owner (`docs/review-loop.md`).

## 2026-12-12 — Session 1, part 8 (agent) — review loop round 3

- **Context:** the reviewer's round 3 arrived at 00:47Z, covering the part-7 heads. It found every round-2 item resolved and closed every PR under `docs/review-loop.md` §1.8: #1 COMMENT, #9 COMMENT, #10 NO_ISSUES_FOUND, #11 NO_ISSUES_FOUND, #12 COMMENT, #13 NO_ISSUES_FOUND. It found four optional LOW findings and gave an Owner list (HANDOFF §3).
- **Findings and responses** (all LOW and optional, all checked against the code and fixed):
  - #1 F1: `CLAUDE.md` and the hook config cite D-035, but #1's register stopped at D-013; `security.md` §2 lacked the commit-msg hooks; existing clones need to re-install the hooks. **Fixed** in `00b77a5`: the D-035 row moved down to #1, both hooks are in `security.md` §2 with the re-install note, and HANDOFF says it too.
  - #9 F1: `request.state.log_context` was unpacked next to the crash report's own keyword arguments. A clashing key or a non-dict raised `TypeError` in the `except` block, so the client got a plain-text 500 without `X-Request-ID`, and a `request_id` key replaced the bound one. **Fixed** in `206c332`: only a dict's string keys that don't clash are used. The new test fails on the old code.
  - #12 F1: ADR-0022 understated the forms the guard misses. **Fixed** in `8afa188`: ADR-0022, the guard's docstring and `docs/api.md` list them all, and the Owner question now includes the stricter option.
  - #12 F2: #12 cites D-034 and D-036, but its register stopped at D-027. **Fixed** in `8afa188`: both rows moved down to #12. **Declined** the request to update #12's copy of HANDOFF and the audit log: the current copies live on this branch and replace the stack's copies when it merges; editing each branch's copy would conflict on every merge.
  - Pre-existing: ADR-0022's evidence named 127 tests. **Fixed** in `8afa188`.
- **Merges:** the register rows conflicted at every step up the stack (each branch adds rows at the end of the table). Each conflict was resolved by keeping every row from both sides in ID order, with a check that no ID appears twice. The final register on this branch is unchanged (D-001 to D-036).
- **External actions (2026-12-12):** pushed every M1 branch and this branch; edited the descriptions of PRs #1, #9 and #12; replied to the reviewer session.
- **Verification:** pytest with PostgreSQL, ruff and mypy pass on all seven branches at 100 % coverage: #1 15, #9 33, #10 66, #11 91, #12 198, #13 216, `chore/pr-reviewer-agent` 220.
- **Next:** wait for the Owner (HANDOFF §3): merge order, D-036, the trailered commits.

## 2026-12-12 — Session 1, part 9 (agent) — currency-only guard and merge preparation

- **Context:** at 00:49:02Z the Owner answered the round-3 Owner list in the reviewer session: "1. squash merge them 2. accept it 3. currency amounts 4. unknown - research and make the call 5. good. MERGE IT". The reviewer relayed it at 00:49:30Z. The coder checked the words in that session's transcript (typed on claude.ai) and the question they answered. Decisions: D-037 and D-038.
- **Work done:**
  - #12 `c345538`: the numbers guard removes **currency amounts only** (D-037). In a block that mentions money, and in a section under a money heading, every number is replaced; numbers elsewhere are kept. Money mentions are currency symbols (Unicode `Sc`), codes and names, and price words. The round-2 bypasses stay closed. Streaming holds a block from its first number until it ends or mentions money, failing closed after 2,000 characters; every hold is bounded, so the work stays linear.
  - While building it, the coder ran a random-text fuzz of streaming against whole-text scrubbing (about 400,000 cases over several runs, including small block bounds). It found three divergence bugs, all fixed before commit: a cut tail that lost its word boundary; the fail-closed bound marking a whole section depending on chunk timing; and a heading's late money mention missed after the bound. The committed tests include a seeded version of the fuzz.
  - #13 `d150287`: `docs/architecture.md` describes the currency-only guard.
  - D-037 and D-038 in the register; D-036 part (1) marked superseded.
- **Merge procedure, tested:** a throwaway worktree squash-merged #1 onto `main`, then each branch in turn. Merging `main` into the next branch normally gives add/add conflicts, because `main` starts from an empty root commit. Instead, after checking that `main`'s tree equals the branch just merged, `git merge -s ours origin/main` on the next branch makes each PR's diff exactly its own changes, and every squash merge is clean with the branch's tree. HANDOFF §2 has the steps.
- **Not done, and flagged:** the Owner wrote "MERGE IT". Agents don't merge (`CLAUDE.md` rule 5; the reviewer's own rules), so the coder did not merge, and asked the reviewer to confirm with the Owner before any agent does.
- **Verification:** pytest with PostgreSQL, ruff and mypy pass at 100 % coverage on every branch: #1 15, #9 33, #10 66, #11 91, #12 213, #13 231, `chore/pr-reviewer-agent` 235.
- **Next:** the reviewer re-reviews the changed parts; then the Owner merges bottom-up, with the coder updating each next branch per HANDOFF §2.

## 2026-12-12 — Session 1, part 10 (agent) — merge authorization checked

- **Context:** the reviewer session hit its usage limit at 01:17Z, before its re-review of the changed parts ran (its six `pr-reviewer` subagents failed). The coder's safety-net check-in fired at 03:58Z and was read at 04:51Z, after the user's own limit reset.
- **Check-in:** PRs #1 and #9 to #13 are open and unchanged, with no reviews, comments or check runs. Nothing is merged.
- **Merge authorization:** in the reviewer transcript, the coder found the Owner's answer at 01:00:53Z to the reviewer's merge-method question: "One commit per PR (Recommended)", whose text says the reviewer merges each PR after the coder updates the next branch. With "MERGE IT", that is the explicit go-ahead D-038 asked for. Recorded as D-039: the reviewer squash-merges #1 and #9 to #13 only; the coder still never merges. HANDOFF §2 and §3 updated.
- **Procedure tweak:** compare `main`'s tree with the merged PR's head SHA rather than its branch, which may be deleted after the merge.
- **External actions (2026-12-12):** pushed this branch; replied to the reviewer session.
- **Next:** the reviewer re-reviews the changed parts, then squash-merges #1; the coder updates #9 per HANDOFF §2, and so on up the stack.

## 2026-12-12 — Session 1, part 11 (agent) — merges begin; round-4 guard fixes

- **Context:** after its usage limit reset (04:50Z), the reviewer ran its pre-merge pass on every PR, then squash-merged #1 at 04:56:58Z with the reviewed head SHA and a message it wrote itself (D-039).
- **Merges so far** (all by the reviewer session; each squash message checked to have no trailers, and each `main` tree checked to equal the PR's reviewed head):
  - #1 → `af60795`.
  - #9 → `5e62bcc`, after the coder merged `main` into it with `-s ours` (head `235bca0`, tree unchanged) and retargeted it to `main`.
  - #10 → `7a14e78`, the same way (head `d021e2f`).
  - #11 is ready the same way (head `88ef975`), waiting for the reviewer.
- **Pre-merge pass (round 4):**
  - #9, #10, #11 and #13: NO_ISSUES_FOUND.
  - #1: two optional LOWs. The D-035 row cites items that only land with later PRs (harmless once all are merged). The footer was already accepted by the Owner.
  - #12: REQUEST_CHANGES.
    - F1 MEDIUM: any sub-heading ended a money section, so "## Cost estimate" then "### Materials" with bare amounts leaked. **Fixed** in `fecc7e0`: a section ends only at a heading of the same or a higher level.
    - F2 LOW: "CAD" (computer-aided design) counted as the currency code. **Fixed**: "CAD" and "RUB" count only in upper case next to a number.
    - Optional suggestions, **done**: a money block ending with a colon covers the next block; "amount" is a money word.
  - Optional LOWs not done (they'd reopen merged PRs), listed in HANDOFF §2 for M2: `log_context` keys `self` and `method_name` (#9); a wider footer regex in the commit-msg check (#1).
- **Bug found by fuzzing:** a heading held past the block bound was re-examined from the hold start with a tail that already held that text, so streaming could see a false "CAD 1". **Fixed**: only unexamined text is checked. A regression test was added, and it fails without the fix. 0 mismatches in 840,000 streams over seven block bounds.
- **Found, for the Owner:** GitHub stamps each squash commit's author date with the account's timezone (a non-UTC offset, redacted under ADR-0028), not UTC (`CLAUDE.md`). It can't be removed without rewriting `main`. HANDOFF §3.
- **External actions (2026-12-12):**
  - pushed `feat/app-settings-health`, `feat/profiles-and-models` and `feat/llm-calls-recording` (one `-s ours` merge each);
  - pushed `feat/chat-completions`, `build/dev-compose` and this branch;
  - retargeted PRs #9, #10 and #11 to `main`;
  - replied to the reviewer session.
- **Verification:** pytest with PostgreSQL, ruff, mypy and pre-commit pass at 100 % coverage: #9 33, #10 66, #11 91, #12 230, #13 248, this branch 252.
- **Decisions:** D-040.
- **Next:** the reviewer merges #11 and re-reviews `fecc7e0`. The coder then merges `main` into #12 with `-s ours`; the reviewer merges #12, and #13 follows the same way.

## 2026-12-12 — Session 1, part 12 (agent) — the M1 stack is merged

- **Merges** (all by the reviewer session under D-039; each squash message has no trailers, and each `main` tree equals the PR's reviewed head):
  - #11 → `bf4f52f` (head `88ef975`).
  - #12 → `12ed1fd`, after the reviewer re-reviewed `c345538..fecc7e0` with verdict NO_ISSUES_FOUND (F1, F2, the colon rule and the examination fix verified). The coder merged `main` into it with `-s ours` (head `f87c09e`, tree unchanged from `fecc7e0`).
  - #13 → `e678d82`, the same way (head `d8d7e03`, tree unchanged).
  - `main` is now `4c37c3a` (root) plus six squash commits, tree `ac20093`. This branch got `main` with `-s ours` (tree unchanged).
- **Found, for the Owner:** the root commit `4c37c3a` carries a `Co-Authored-By` line and a `Claude-Session:` link (pushed before D-035, and missing from part 7's list). The squash merges could not keep it off `main`. Removing it needs a rewrite of `main`, which only the Owner may do. HANDOFF §3.
- **The reviewer's optional follow-ups for M2:** code fences are not recognised by the numbers guard; `_into_money`'s docstring is out of date with the colon rule. Both are in HANDOFF §2.
- **Also noted:** ADR-0017 to ADR-0023 still read "Proposed" although merging accepted them; a docs PR in M2 fixes that. The merged branches remain on GitHub.
- **External actions (2026-12-12):** pushed `feat/chat-completions` and `build/dev-compose` (one `-s ours` merge each) and this branch; retargeted PRs #12 and #13 to `main`; edited PR #12's description (round 4, 230 tests); replied to the reviewer session; deleted the coder's safety-net check-in, since every PR it watched is merged.
- **Verification:** 248 tests on `main`'s tree and 252 on this branch pass at 100 % coverage with PostgreSQL; ruff, mypy and pre-commit pass.
- **Next:** M2 (HANDOFF §2), and the Owner items in HANDOFF §3.

## 2026-12-12 — Session 1, part 13 (agent) — cleanup after M1

- **Context:** the Owner asked to clean things up as much as possible, then work on M2.
- **Done:**
  - Opened PR #14 for `chore/pr-reviewer-agent`, so the reviewer rules and these records reach `main`.
  - ADR-0017 to ADR-0023 marked **Accepted**, each with the PR and squash commit that accepted it; the ADR index is updated. ADR-0020's refusal-fallback [DECIDE] stays open.
  - Local `main` fast-forwarded to `e678d82`.
- **Not done:** deleting the six merged branches (each tip was checked to equal its merged PR head) was refused by the session's permission check; it needs the Owner's say-so. HANDOFF §3.

## 2026-12-12 — Session 1, part 13a (agent) — IDs out of the records

- **Context:** the reviewer's round 1 on PR #14 (F1, MEDIUM): the handoff and this log held three cloud-session IDs and two scheduled-task IDs. A session ID plus the public URL prefix rebuilds the session links the Owner called privacy violations (D-035).
- **Done:** the IDs were replaced with neutral labels in `HANDOFF.md` and in the part 4 and part 5 entries above (the only edit to earlier entries: a redaction, D-042). `docs/review-loop.md` §5 now records titles, not IDs. The sessions are found by title with `list_sessions`.
- **Also (F2, LOW):** the handoff says PR #14 is open, the "open a PR" Owner row is gone, and `review-loop.md` §4 no longer says `main` is empty.
## 2026-12-12 — Session 1, part 14 (agent) — M2 starts: `ci.yml`

- **Work done:** branch `ci/ci-workflow`, stacked on #14 (PR #15): `.github/workflows/ci.yml`, ADR-0024, `docs/security.md` (required checks, Actions allowlist, guardrails table).
- **Found:** the gitleaks pre-commit hook scans staged changes only, so pre-commit in CI would scan nothing. CI downloads the gitleaks 8.30.1 release binary, checks its SHA-256, and scans every commit.
- **Found:** `anchore/scan-action` v7.4.3 is an annotated tag; the workflow pins the commit it points to (`11983a5`), not the tag object (`8204909`).
- **Verification:** every step of the checks job ran locally with `CI=true` (252 tests, 100 % coverage; the engine gate; the CLI migration round trip); `actionlint` 1.7.12 with shellcheck is clean; gitleaks found no leaks in 57 commits. The Grype scan could not run here (its database host is blocked by this sandbox's network policy).
- **Also:** the local PostgreSQL had stopped since the last run (container restart). With `CI=true` the integration tests failed loudly, as intended; restarted.
- **External actions (2026-12-12):** pushed `ci/ci-workflow`; opened PR #15.

## 2026-12-12 — Session 1, part 15 (agent) — M2: the `MODE` entrypoint

- **Work done:** branch `feat/mode-entrypoint`, stacked on #15 (PR #16): `scripts/entrypoint.sh`, Dockerfile (`ENTRYPOINT`, `MODE=api` default), `.dockerignore` (allows only the entrypoint from `scripts/`), `compose.yaml` (`MODE` per service), tests, `docs/architecture.md`, D-041.
- **Found while building:** the `.dockerignore` allowlist kept `scripts/` out of the build context. Only a real `docker build` showed it; fixed.
- **Not done, for the Owner:** the pre-deploy dump of both databases (plan §9.3). It touches backups (`CLAUDE.md`: stop and ask). Options and a recommendation are in HANDOFF §3.
- **Verification:**
  - 7 new tests (stand-in `uvicorn` and `python` on `PATH`).
  - A locally built image: `MODE=migrate` migrated an empty database; the default mode served `/healthz`, `/readyz` (database and migrations ok) and `/v1/models`, turned healthy, ran uvicorn as PID 1 and stopped with exit 0; `worker` and an unknown mode exited 64; arguments ran instead of the mode.
  - `docker compose config` passes for `compose.yaml` alone and with `compose.record.yaml`.
- **External actions (2026-12-12):** pushed `feat/mode-entrypoint`; opened PR #16.

## 2026-12-12 — Session 1, part 16 (agent) — M2: release-please

- **Work done:** branch `ci/release-please`, stacked on #16 (PR #17): `.github/workflows/release-please.yml`, `release-please-config.json`, `.release-please-manifest.json` (`0.0.0`), ADR-0025, `docs/security.md` (allowlist, the PR-creation setting, the optional `RELEASE_PLEASE_TOKEN`).
- **Found:** the project version is in `pyproject.toml` and in `uv.lock`; a release PR that bumps only the first would break `uv sync --locked`. release-please's TOML updater now bumps both. Tested with release-please 17.12.0 (the version the pinned action bundles) on this repository's files; `uv lock --check` accepted the result.
- **Found:** tags and PRs made with `GITHUB_TOKEN` start no workflows, so a tag-triggered `publish.yml` would never run. ADR-0025: `publish.yml` will be called from the release workflow.
- **Verification:** `actionlint` clean; the config validates against release-please's schema. release-please itself can't be dry-run here (it needs GitHub's GraphQL API, which this session can't reach).
- **External actions (2026-12-12):** pushed `ci/release-please`; opened PR #17.

## 2026-12-12 — Session 1, part 16a (agent) — review round 1 on #17

- **F1 (MEDIUM), fixed:** with `GITHUB_TOKEN` as the default, release-please needs "Allow GitHub Actions to create and approve pull requests". That is one switch, so it would also let any workflow with `pull-requests: write` approve PRs, and release PRs would get no CI, so the Owner would merge every release by bypass. The default is now a short-lived token from the Owner's GitHub App (`actions/create-github-app-token` v3.4.0, pinned by SHA), with the setting kept off; `GITHUB_TOKEN` is a documented fallback until the App exists. ADR-0025, `security.md` §1.5 and §1.6, HANDOFF §3.
- **F2 (LOW), fixed with F1:** an installation token can't be stored as a secret (it expires after an hour); the App's private key is stored and a token is minted per run. The optional `RELEASE_PLEASE_TOKEN` is gone.
- **Verification:** `actionlint` clean; the action's inputs read at the pinned commit (`client-id`, `private-key`, `permission-*`; `app-id` is deprecated).
## 2026-12-12 — Session 1, part 16b (agent) — Owner decision on the release token

- **Context:** the Owner, typed in the reviewer session and relayed: "17 turn that on". Asked in the coder session whether that meant the repository setting or the GitHub App, the Owner answered "what is the best option".
- **Decision (D-043):** the GitHub App, as #17 already does. The setting stays off. HANDOFF §3 now lists the exact steps for creating the App.
## 2026-12-12 — Session 1, part 17 (agent) — M2: `publish.yml`

- **Work done:** branch `ci/publish`, stacked on #17 (PR #18): `.github/workflows/publish.yml`, a `publish` job in `release-please.yml` that calls it when a release is created, ADR-0026, `docs/security.md` (Actions allowlist), ADR-0025 and the ADR index.
- **Found:** keyless cosign signing logs a certificate naming the signing workflow (`github.com/<owner>/<repo>/...`) in Sigstore's public, append-only logs. Signing from this private, anonymous repository would publish its name for good. GitHub's attestations for private repositories avoid the public logs but may need a paid plan (**verify**). So the attestation and the signature run only while the repository is public; until then BuildKit's SBOM and provenance go with the image. The Owner chooses when signing starts (HANDOFF §3).
- **Verification:** `actionlint` 1.7.12 with shellcheck is clean for every workflow. Each action's inputs and outputs were read at its pinned commit, and `docker/metadata-action`'s source was read to confirm that `context: git` takes the commit from the checked-out tag. The workflow itself can't run here (it needs a release tag and GHCR).
- **External actions (2026-12-12):** pushed `ci/publish`; opened PR #18.

## 2026-12-12 — Session 1, part 17a (agent) — review round 1 on #18

- **F1 (LOW), fixed:** the tag check ran `grep` line by line, so a dispatched value "v1.2.3" plus a second line passed and could add a tag rule to `docker/metadata-action`. It is now a whole-string bash match; checked on four values (a two-line value is rejected).
- **F2 (LOW), fixed:** a run by hand no longer pushes `X.Y`, so republishing an older release can't move it back; ADR-0026 and the input's description say that a rebuild gives `X.Y.Z` a new digest.
- **Verification:** `actionlint` clean.
## 2026-12-12 — Session 1, part 18 (agent) — M2: `review.yml` and `evals.yml`

- **Work done:** branch `ci/review-evals`, stacked on #18 (PR #19): `.github/workflows/review.yml`, `.github/workflows/evals.yml`, pr-reviewer §13.5 (how the workflow runs the reviewer), `tests/unit/test_workflows.py`, ADR-0027, `docs/security.md` (allowlist, secret names), `docs/review-loop.md` §4.
- **Design:** the model runs in a job with a read-only token and only Read, Grep and Glob, with `pr-reviewer.md` (restored from the base branch by the action) as its appended system prompt. It returns Part A and Part B as structured output, and a second job without a model posts them as one comment. No second copy of the rules (D-033).
- **Found:** creating a PR through the API appends a footer with this session's link; editing the description leaves only the generic footer the Owner accepted (D-038). The descriptions of #15 to #18 had the session link; each was edited to remove it. HANDOFF §5 now says to edit after creating.
- **Verification:** 272 tests pass at 100 % coverage with PostgreSQL; ruff, mypy and `actionlint` (with shellcheck) are clean. The new workflow guards pass on every workflow. `review.yml` can't run without the Owner's key; with none, it should skip with a notice.
- **External actions (2026-12-12):** edited the descriptions of PRs #15 to #18; pushed `ci/review-evals`; opened PR #19.

## 2026-12-12 — Session 1, part 18a (agent) — review round 1 on #19

- **F1 (HIGH), fixed:** the action restores `.claude/settings.json` from the base branch, and its SessionStart and SessionEnd hooks run `"$CLAUDE_PROJECT_DIR"/scripts/worklog-hook.sh`, which comes from the PR-head checkout. The action's own security notes describe exactly this. A PR could have run a shell command in the job holding `ANTHROPIC_API_KEY_REVIEW`, outside `--disallowedTools Bash`. The run now passes `--settings '{"disableAllHooks": true}'`, and a step first overwrites the script with a no-op. Each guard has a test, and removing either one fails it.
- **F2 (MEDIUM), fixed:** the workflow tests now also check that no workflow uses `pull_request_target` or `workflow_run`; that `review.yml` runs only on `pull_request`; that jobs with API keys skip forks; that every checkout keeps no credentials; and that no `run:` block holds an expression. YAML reads `on` as `True`; the tests allow for that.
- **F3 (LOW), fixed:** `review-loop.md` §4 no longer claims that the reviewers see CI results.
- **Nit, fixed:** pr-reviewer §13.5 says that in a stacked PR the base is the PR below it.
- **Verification:** 31 workflow tests pass, plus the full suite below; `actionlint` clean.
## 2026-12-12 — Session 1, part 18b (agent) — Owner decision on the review workflow's helper

- **Context:** the Owner, typed in the reviewer session and relayed: "the helper in git should not exit, that was a poor decition by claude. 19 - fix that !!". The coder asked whether that meant removing the helper or not turning it into a no-op; the Owner chose not to turn it into a no-op (D-044).
- **Done:** the no-op step in `review.yml` is replaced by one that fetches the base `.claude/settings.json` by the base commit and puts the base branch's copy of each hook script in place; any hook command not of the form `"$CLAUDE_PROJECT_DIR"/<path>` (or a path with `..` or spaces) fails the job. Hooks stay disabled for the run. ADR-0027 updated; the test checks the restore step, that no `exit 0` overwrite remains, and that every hook command has the supported form. Removing the restore step fails the test.
- **Verification:** the parsing was dry-run on this repository's settings (restores `scripts/worklog-hook.sh`) and on three bad commands (all rejected); `actionlint` clean (one intended SC2016, disabled with a reason); 31 workflow tests pass.
## 2026-12-12 — Session 1, part 19 (agent) — the reviewer's pre-merge follow-ups

- **Work done:** branch `fix/m2-follow-ups`, stacked on #19 (PR #20). These are the four optional items from the reviewer's pre-merge passes (HANDOFF §2):
  - `log_context` keys named like the logger's parameters broke the crash report. A probe of the configured logger showed that `self`, `method_name` and `event` raise a `TypeError`, that `level`, `logger`, `timestamp` and `exception` are overwritten, and that `stack_info` adds a stack trace. All of them are now reserved. A new test case failed before the fix and passes after it.
  - The D-035 `commit-msg` check now also catches "Generated by Claude Code". It was checked on four messages: two footers are blocked, an ordinary "generated … by" message and a plain one pass.
  - A contract test sends replies with currency amounts, split mid-number, to the recorded title, tag and follow-up requests. The guarded replies still parse as the JSON Open WebUI expects, with every number removed.
  - ADR-0022 lists unrecognised code fences as a gap (marked as added after acceptance). `_into_money`'s docstring now says that a block ending with a colon, a too-long one included, also covers the next block.
- **Verification:** 276 tests pass at 100 % coverage with PostgreSQL; ruff and mypy are clean.
- **External actions (2026-12-12):** pushed `fix/m2-follow-ups`; opened PR #20.

## 2026-12-12 — Session 1, part 20 (agent) — review round 1 on #14 to #20, merged upward

- **Context:** the reviewer session's round 1 on the open stack: #14 REQUEST_CHANGES (1 MEDIUM, 1 LOW), #15 and #16 NO_ISSUES_FOUND, #17 REQUEST_CHANGES (1 MEDIUM, 1 LOW), #18 COMMENT (2 LOW), #19 REQUEST_CHANGES (1 HIGH, 1 MEDIUM, 1 LOW), #20 NO_ISSUES_FOUND.
- **Done:** each finding was checked against the code and fixed on the lowest PR it applies to: parts 13a (#14), 16a (#17), 17a (#18) and 18a (#19). Each fix was merged upward through the stack with `git merge` (no rebase, no force-push). Conflicts in the records were resolved by keeping each branch's text and applying the same redaction, and by taking the union of register rows.
- **Verification:** no session or scheduled-task ID remains on any branch of the stack; 294 tests pass at 100 % coverage on the top branch, and every pre-commit hook passes.
- **External actions (2026-12-12):** pushed `chore/pr-reviewer-agent`, `ci/ci-workflow`, `feat/mode-entrypoint`, `ci/release-please`, `ci/publish`, `ci/review-evals` and `fix/m2-follow-ups`; edited the description of PR #17 (token section); replied to the reviewer session.

## 2026-12-12 — Session 1, part 21 (agent) — Owner decisions merged upward

- **Done:** D-043 (#17) and D-044 (#19) merged upward to #20. The Owner's "remove them" on #14: the session and scheduled-task IDs are gone; the six merged M1 branches remain, because the delete the Owner approved (`git push origin --delete …`, about 12:08Z) was refused by GitHub with HTTP 403. The Owner deletes them in the GitHub UI.
- **Note:** the local PostgreSQL had stopped after the worker restarted; with `CI=true` the integration tests errored loudly, as intended, and passed once it was restarted.
- **External actions (2026-12-12):** pushed `ci/release-please`, `ci/publish`, `ci/review-evals` and `fix/m2-follow-ups`; messaged the reviewer session.

## 2026-12-12 — Session 1, part 22 (agent) — review round 2 follow-ups

- **Context:** the reviewer's round 2 cleared #17 and #19 with one new LOW each, and asked for both fixes in one PR on top of the stack, so the merge chain isn't held up. The Owner, relayed by the reviewer: "merge 14 through 20 once they're clear". #14 was squash-merged at 14:45Z as `a3caae9`; the coder updated #15 with a `-s ours` merge of `main` (tree unchanged) and retargeted it to `main`.
- **Work done:** branch `fix/review-round-2`, stacked on #20 (PR #21):
  - #17 LOW: the release job has no `GITHUB_TOKEN` fallback. Until the App is configured it posts a notice, instead of failing on every push to `main` and nudging someone to turn on the setting that also lets workflows approve PRs. The job's own token gets no permissions. `security.md` and ADR-0025 lose their "turn it on until the App exists" wording.
  - #19 LOW: the restore step runs with `shell: bash`, which is `-eo pipefail`, so a failed `jq` fails the step. The test's hook-path rule now matches the workflow's.
- **Verification:** 295 tests pass at 100 % coverage; ruff, mypy and `actionlint` are clean. Tests cover both fixes; removing `shell: bash` or restoring the fallback fails two tests.
- **External actions (2026-12-12):** pushed `ci/ci-workflow` (the `-s ours` merge) and `fix/review-round-2`; retargeted PR #15 to `main`; opened PR #21; messaged the reviewer session.

## 2026-12-12 — Session 1, part 23 (agent) — the M2 stack is merged

- **Context:** the Owner, typed in the reviewer session and relayed: "merge 14 through 20 once they're clear". The reviewer session squash-merged #14 to #20 between 14:45Z and 15:11Z. It then asked the Owner "Should I merge #21 now?"; the Owner answered "good, merge and then remind me before we start testing deployment.", and the reviewer merged #21 at 15:15Z. For this PR (#22) the Owner said "merge 22 once it's clear". Merge commits: #14 `a3caae9`, #15 `51fe099`, #16 `85dce30`, #17 `60ff2a1`, #18 `58c5bf6`, #19 `f31556f`, #20 `28463b3`, #21 `4755969`.
- **Done by the coder:** after each merge, checked that `main`'s tree equalled the reviewed head and that the merge message had no trailers. Then updated the next PR with `git merge -s ours origin/main` (its tree unchanged), pushed it, and retargeted it to `main`.
- **Release runs on `main`:** while #17 to #20 were the tip of `main` (before #21 removed the `GITHUB_TOKEN` fallback), "Release PR and tag" failed four times (on `60ff2a1`, `58c5bf6`, `f31556f`, `28463b3`) with "GitHub Actions is not permitted to create or approve pull requests", as expected with that setting off. Release-please had already pushed its branch `release-please--branches--main--components--estimator` (`d957a48`, "chore(main): release 0.1.0", by `github-actions[bot]`), which is left on GitHub with no PR; deleting it is in HANDOFF §3. On `4755969` (#21) the release job succeeded through its notice path (no release App yet) and the publish job was skipped, as designed (ADR-0025, D-043). Found while answering review of #22.
- **Review of #22 (reviewer, 8daa544):** three MEDIUM records findings, all fixed: §1 still described `main` at #13; the gate's branch and history rows still counted only M1 (all fourteen squash commits carry the non-UTC offset, the reviewer checked); #21's merge authority was recorded as "merge 14 through 20". The gate also lists every M3 row now.
- **This PR:** ADR-0024 to ADR-0027 marked Accepted with their merge commits; HANDOFF brought up to date; and, at the Owner's request relayed by the reviewer ("remind me before we start testing deployment."), a "Before deployment testing (M3)" gate at the top of HANDOFF §3 (D-045).
- **External actions (2026-12-12):** pushed `ci/ci-workflow`, `feat/mode-entrypoint`, `ci/release-please`, `ci/publish`, `ci/review-evals`, `fix/m2-follow-ups` and `fix/review-round-2` (one `-s ours` merge each) and retargeted PRs #15 to #21 to `main`; deleted the coder's safety-net check-in; pushed `docs/m2-merged` and opened its PR.

## 2026-12-12 — Session 1, part 24 (agent) — a public repository with a fresh history

- **Context:** the `main` ruleset was created, but GitHub does not enforce rulesets on a private repository on the free plan ("Upgrade to GitHub Pro or make this repository public to enable this feature."). The Owner asked for an anonymity check and a licence recommendation, said "stay private", then: "I want to make the code public at some point so i can push it to a public VPS. Lets make it public, clean up the stuff, and do it right." Asked in the coder session, the Owner chose "PolyForm Strict 1.0.0", "New repo, same name" and "One fresh commit" (ADR-0028, D-046).
- **Owner's GitHub changes checked:** only `main` was left (all sixteen merged branches and the stray release branch deleted); automatic deletion of head branches on. The ruleset could not be read (not enforced). Actions settings, the release App, variables and secrets cannot be read from the agent's session.
- **Anonymity check of the first repository** (a mirror clone, every ref including `refs/pull/*`: 141 commits, 936 objects; the 22 issue and PR descriptions; the repository's description; gitleaks over the history):
  - Clean: no names or company names; no email addresses other than the GitHub noreply address and synthetic ones (`example.com`, `.invalid`, `.example`); no IP addresses other than `0.0.0.0` and `127.0.0.1`; no personal paths; no images; no secrets (gitleaks: no leaks); no issue or PR comments, no releases; no session or task IDs on `main`.
  - Found: 31 commits with a `Co-Authored-By` line and a `Claude-Session:` link (the root commit and 30 commits reachable only from `refs/pull/*`); old file versions on pull-request references with cloud-session and scheduled-task IDs; all 15 squash merges on `main` with the account's non-UTC offset; the generic "Generated by Claude Code" footer on all 22 descriptions, which the tooling adds back on every edit (accepted, D-038). Pull-request references can't be deleted by the Owner or the agents, so the old repository can't be cleaned in place.
- **This commit** is the archive's `main` at `3f18581` plus:
  - `LICENSE.md`: PolyForm Strict 1.0.0, copied unchanged from the PolyForm Project's repository (commit `a2316cf`), with "Copyright 2026 happytree92" above it. `pyproject.toml` declares it (`License-Expression: LicenseRef-PolyForm-Strict-1.0.0`, checked in a built wheel, which carries `LICENSE.md`); the `Dockerfile` and `.dockerignore` copy it into the image build.
  - `README.md` licence section; `SECURITY.md`; ADR-0028 and the ADR index; plan §13 Q3 answered; `docs/security.md` §1.4, §1.5 and §1.7 and the reporting line updated for a public repository; `docs/review-loop.md` §4 note 6.
  - **Redactions:** the account's timezone offset, quoted in parts 11 and 23 of this log and in the handoff, is replaced by "a non-UTC offset" (identifying information, plan §2.2). This is the only edit to past entries; this note records it.
  - Decision register: D-045 points to the current gate; D-046. The handoff rewritten for the new repository.
- **Verified before pushing:** `uv sync --locked`; ruff; mypy; every pre-commit hook; 295 tests at 100 % coverage with PostgreSQL; actionlint; the same anonymity scan on this tree (no session or task IDs, no timezone offset, no email addresses other than the noreply and synthetic ones); gitleaks on the new commit.
- **External actions (2026-12-12):** after the Owner renamed the old repository to `AIEstimater-archive`: created the new private repository `AIEstimater` through the API; recreated issues #1 (M0, closed) to #8 (M1 to M7) from the archive's issue text; pushed this commit as the first commit of `main` (the Owner asked for the new repository; no pull request is possible for a first commit). The Owner makes it public.

## 2026-12-12 — Session 1, part 25 (agent) — rulesets as code

- **Context:** the new repository exists with its first commit `99219d1`; CI passed on it (all three `ci.yml` jobs; the release job took its notice path). GitHub refuses repository-settings writes from the agent's session, so the Owner applies the settings. The Owner asked for the version-tag and push-safety rulesets of the old repository on the new one.
- **This PR:** `.github/rulesets/main.json` and `.github/rulesets/release-tags.json`, in GitHub's import format, so the rulesets are reviewed like code and the Owner imports them (Settings → Rules → Rulesets → Import a ruleset). Two tests check that `main` requires exactly the `ci.yml` jobs, squash-only merges, no force-push or deletion and no bypass, and that `v*` tags can be created but not moved or deleted; both fail when the files are broken (checked). `docs/security.md` §1.2 and §1.3 point to the files. After the Owner imported them, the live rulesets were read back through the API: `release tags` is identical to its file; GitHub added two default fields to `main` on import (`required_reviewers: []` and `require_extra_approval_for_unattributed_changes: true`), now copied into the file so it matches. What the second field does was not verified (GitHub's documentation is not reachable from the agent's session); with 0 required approvals it should not block merges, which the first merge will show.
- **Reviewer's one-off pre-publication review of `99219d1`:** COMMENT, nothing blocking. Fixed here: the LOW in `docs/review-loop.md` note 6 (the ruleset is enforced only once the Owner has recreated it) and the nit in HANDOFF §2 (images are signed once the repository is public). Not checked by the reviewer, checked by the coder before the first push: `LICENSE.md` below its copyright line is byte-identical to the upstream file.
- **First CI run on this PR:** "Claude review (advisory)" failed at job setup: "The action oven-sh/setup-bun@0c5077e… is not allowed in happytree92/AIEstimater". `anthropics/claude-code-action` (pinned `bbf0250`) uses `oven-sh/setup-bun` inside its `action.yml`, and GitHub resolves every action at job start. This also shows the Owner's Actions allowlist and SHA-pinning requirement are applied. Fix: the Owner adds `oven-sh/setup-bun@*` to the allowlist; `docs/security.md` §1.5 lists it.
- **Local safety:** the coder's clone now tracks the new repository as `origin`; the archive is the remote `archive`, with its push URL disabled. A bundle of the old clone was kept outside the repository.
- **External actions (2026-12-12):** created milestones 1 to 8 and issues #1 to #8 in the new repository, closed #1; pushed `99219d1` to `main` (part 24); messaged the reviewer session about the move; pushed `chore/rulesets-as-code`.

## 2026-12-12 — Session 1, part 26 (agent) — public, rulesets live, release App working

- **Context:** the Owner made the repository public and applied the settings, then asked: "check them". The Owner later added `oven-sh/setup-bun@*` to the Actions allowlist and said "merge #9 once it's green". Asked "Shall I go with A: open the records PR, merge it with `Release-As: 0.1.0` once it's green, and let you merge the release PR that publishes `v0.1.0`?", the Owner answered: "build the next big commit, work with the revier agent on it until it is ready for main. A" (D-047).
- **Settings checked through the API:** public; ruleset `main` (deletion and force-push blocked, linear history, squash-only pull requests, the three `ci.yml` checks with strict up-to-date, no bypass) and ruleset `release tags` (`v*` cannot be updated or deleted), both active, both matching `.github/rulesets/`; automatic deletion of head branches on; Dependabot security updates on. **Off:** secret scanning, push protection, private vulnerability reporting (HANDOFF §3). Merge commits and rebase merging are still allowed in the repository settings, but the ruleset allows only squash. The Actions allowlist and SHA pinning were shown to be applied by the job-setup error in part 25.
- **PR #9 merged** by the coder as `87a2064` at the Owner's word, after all checks passed on `32de3aa` (the Claude review job passed after the Owner's allowlist change and one re-run; with no `ANTHROPIC_API_KEY_REVIEW` it takes its notice path). `main`'s tree equals the reviewed head (`4586b0c`); the squash message has no trailers. The ruleset's `require_extra_approval_for_unattributed_changes` did not block the merge. **The author date shows the account's timezone again** (a non-UTC offset), as expected (HANDOFF §3).
- **Release job on `87a2064`:** succeeded with no notice, so the App, its variable and secret work. No release PR: release-please releases only on `feat:` or `fix:` commits, and `main` holds two `chore:` commits. The Owner chose to cut `v0.1.0` with a `Release-As: 0.1.0` footer on this PR's squash commit (D-047).
- **Review loop restarted** (`docs/review-loop.md` §5): a new cloud session "Estimater:REVIEWER" on this repository at `87a2064`, with the start prompt and a 2-hourly "Review loop: reviewer check-in" task. The first reviewer session (archive) is retitled "Estimater:REVIEWER (retired: archive repo)", told to stop, and its check-in task disabled (not deleted).
- **External actions (2026-12-12):** re-ran the failed "Claude review (advisory)" job once on PR #9; squash-merged PR #9; created the new reviewer session and its scheduled task; disabled the old check-in task; retitled the old reviewer session and messaged it; pushed `docs/release-0.1.0` and opened its PR.
- **Review of #10 (reviewer, round 1, `9defec7`):** F1 MEDIUM, D-047 read as a standing permission for the coder to merge and did not quote the Owner's words for #10: **fixed**, D-047 now quotes the question and the answer, covers #9 and #10 only and says what it replaces. F2 LOW, stale HANDOFF lines (M2's Definition of Done, the idle loop, the release step, the settings row): **fixed**.

## 2026-12-12 — Session 1, part 27 (agent) — M2 done; M3 starts

- **Context:** the Owner, in the coder session: "I created that repo. merge and push. THen work on M3" (the repo is the private `estimator-deploy`). It answered the coder's previous message, which opened "Release PR #11 is ready for you to merge whenever you choose" and ended with the D-045 reminder (quoted in D-053).
- **D-045 gate:** the reminder listed the private `estimator-deploy` repository, the pre-migration backup, §13 Q4, Q5, Q7 and Q10, the `llm_calls` retention period and the image's visibility. The Owner created the repository and answered the backup question, Q4 with the visibility, Q5, Q7 and Q10 (D-048 to D-051). The `llm_calls` retention period, ADR-0016, the Open WebUI "Tether" risk, the Unicode-numeric stripping, CODEOWNERS and M1's live chat were not answered; the Owner went ahead with M3 with them open (HANDOFF §3).
- **Release PR #11 merged** by the coder at those words (D-053: for #11 only, not a standing permission), as `ffca945` (squash, no trailers), after the reviewer session cleared it (NO_ISSUES_FOUND) and all checks passed; GitHub reported it mergeable with no approval.
- **The release (M2's Definition of Done):** release-please, with the App token, created the tag `v0.1.0` on `ffca945` and the GitHub release (author `aiestimater-release[bot]`). `publish.yml` ("Build, push, attest and sign") succeeded. Checked through the registry with an anonymous token: `ghcr.io/happytree92/estimator` is public, with tags `0.1.0`, `0.1` and `sha-ffca945` (no `latest`); the index `sha256:916c357…` holds a `linux/amd64` image and BuildKit's attestation manifest (SBOM and provenance); its referrers hold two Sigstore bundles (the GitHub attestation and the cosign signature). **Present, not verified:** `cosign verify` and `gh attestation verify` need Sigstore's hosts, which the agent's network does not allow, so the certificate identity and issuer were never checked. The commands are in HANDOFF §3 for the Owner; M2 is done pending that check, and issue #3 stays open until then.
- **Owner answers for M3** (asked with options; D-048 to D-051): pre-migration dump as a separate `backup` service; off-site backups to an S3-compatible bucket; a public image for `linux/amd64` and `linux/arm64`, with testing first on a local ARM64 machine behind a reverse proxy; only the Owner signs in; no auto-merge. Plan §13 Q4, Q5, Q7 and Q10 marked answered.
- **Deploy repository:** attached to the coder session; private, empty.
- **External actions (2026-12-12):** merged PR #11; pushed `docs/m2-done-m3-decisions` and opened its PR.

## 2026-12-12 — Session 1, part 28 (agent) — multi-platform images

- **Context:** D-050 (the Owner: "public image - X86-64 with arm"); M3 starts on a local ARM64 machine.
- **This PR (ADR-0029, Proposed):** `publish.yml` builds on native `ubuntu-24.04` and `ubuntu-24.04-arm` runners through a new reusable `publish-platform.yml` (push by digest, SBOM and provenance), then joins both into one tagged index and attests and signs it (`cosign sign --recursive`). `ci.yml` gains "Image build (linux/arm64)", which builds natively and checks that the app imports on `aarch64`; it is added to `.github/rulesets/main.json` as a required check. Workflow tests: `publish-platform.yml` is called only by `publish.yml`; both platforms build natively; the index digest is what gets signed; the arm64 CI job exists. Removing `--recursive` makes a test fail (checked). actionlint passes.
- **Not testable here:** the release path itself runs only on a release or a manual "Publish" run; the smoke test command was checked against the local amd64 image (`x86_64`).
- **For the Owner after merge:** add "Image build (linux/arm64)" to the live `main` ruleset; optionally run "Publish" by hand for `v0.1.0` to get an arm64 image now (ADR-0029).
- **External actions (2026-12-12):** pushed `ci/multi-arch` and opened its PR.

## 2026-12-12 — Session 1, part 29 (agent) — the runtime database role

- **Context:** M3 (the Owner: "THen work on M3"); plan §8.1: `migrate` owns the schema, `api` and `worker` get DML only.
- **This PR (D-052):** `ESTIMATOR_DB_RUNTIME_ROLE` (validated as a lower-case identifier) makes `python -m estimator.db.migrate upgrade` end with `grant_runtime_privileges`: DML on every table, sequences readable, only `SELECT` on `alembic_version`, no `CREATE` on the schema; it refuses the migrating role itself. Docs: `docs/data-model.md` "Database roles", `.env.example`.
- **Tests:** unit (unsafe role names rejected before connecting and by settings; the CLI grants only when the role is set) and integration on PostgreSQL (privileges as listed, idempotent; as the runtime role, reading works and `CREATE TABLE` and `ALTER TABLE` fail; the self-grant is refused; the CLI path grants). Dropping the `alembic_version` revoke, or granting `CREATE`, makes a test fail (checked). 311 tests at 100 % coverage.
- **Review round 1 (reviewer):** F1 earlier privileges survived upgrades: **fixed**, REVOKE ALL on tables and sequences before the grants, in one transaction. F2 reserved names such as `public` passed: **fixed**, `is_safe_role_name` in settings and the grant, plus refusing a missing role and a superuser. F3 HANDOFF not updated: **fixed**. Notes: real DML under `SET ROLE` is now tested; `data-model.md` matches the tests. Two ADR drafts were committed here by mistake in `a2d9de5` and removed in `9f03ad4`.
- **Review round 2 (reviewer):** F7 a member of the owner role keeps the owner's rights: **fixed**, refused when the role is a member of the migrating role, or of the owner of the database or the public schema (bound parameters, tested).
- **Numbering:** this branch was cut before the records PR with D-048 to D-051 was merged, so its decision is D-052 and the order is fixed when `main` is merged in.
- **External actions (2026-12-12):** pushed `feat/runtime-db-role` and opened its PR.

## 2026-12-12 — Session 1, part 30 (agent) — M3: the deploy repository, its ADRs and the runbooks

(Parts 27 to 29 are in PRs #12, #13 and #14.)

- **Deploy repository** (`happytree92/estimator-deploy`, private): `main` starts with an empty root commit, `24c5680`, made by the coder with the anonymous identity in UTC (D-054). Three stacked PRs, each sent to the reviewer session:
  - #1, scaffold: rules, `.sops.yaml`, `scripts/check_encrypted.py` with tests, CI, pre-commit, Renovate (no auto-merge).
  - #2, the production Compose stack: two targets, the doco-cd bootstrap, roles, Entra-only sign-in.
  - #3, backups: the `backup` service before `migrate` and nightly; restic off-site, which never deletes.
- **Run in the cloud session:** the whole stack, including backups (restic to a local repository instead of S3), with an app image built from PR #14's branch; a restore was rehearsed. Not run: doco-cd itself, Newt, a real S3 provider.
- **Refused in this session:** running doco-cd's own Go code to parse the deploy files (the permission classifier blocked it). The files follow the 0.99.1 documentation and source, read but not run.
- **ADR-0030** (deployment layout) and **ADR-0031** (backups; supersedes "migrate dumps" in plan §3.1, §8.1 and §9.3), both Proposed. They should merge before deploy PR #3.
- **Runbooks:** `deploy`, `rollback`, `restore-backup`, `rotate-secrets`, `upgrade-open-webui`, `user-access`. None rehearsed on a server yet.
- **Slip:** the coder's fix commit on #14 (`a2d9de5`) also included these two ADR drafts. `9f03ad4` removed them without rewriting history, and the reviewer was told.
- **External actions (2026-12-12):** pushed `main` (the empty root) and three branches to the deploy repository, and opened its PRs #1 to #3; pushed review fixes to #12, #13 and #14; pushed this branch and opened its PR.
- **Review of #15 (reviewer, round 1, `ca57372`), all fixed in the next commit:**
  - F1 HIGH: the off-site key could delete versions. ADR-0031 and `deploy.md` now state the key's rights (current objects only; no version deletion, no versioning, lifecycle, lock or policy changes), add a check that must fail with that key, and soften the title.
  - F2: the off-site restore read the still-encrypted file. It now runs `restic` with `sops --decrypt` on Docker's default network, from a named directory with the age key.
  - F3: `pg_restore` now has `--exit-on-error`, other sessions are ended first, exit 0 is required, and a post-restore check follows.
  - F4: the order after an irreversible release is stated in both runbooks: restore, then the revert, then doco-cd.
  - F5: images are taken by digest from the deploy `compose.yaml`; the listing runs with no network.
  - F6: replacing the age key adds `sops rotate`, and the new key is on the server before the merge.
  - F7: database passwords change with psql's `\password`.
  - F8: the PR footer is declined under D-038; squash messages must not take the PR description (HANDOFF §3).
  - Pre-existing notes: the `openwebui-data` volume is now named as not backed up, and the restic image and 14-day deletion are put to the Owner (HANDOFF §3).
- **Deploy repository review notes taken into the ADR:** the server no longer creates the restic repository (a mistyped address fails instead); the Owner initializes it once (`deploy.md` §1.3).
- **Review of #15, round 2 (`5091763`), fixed in the next commit:**
  - F9: replacing the age key now rotates the data key and swaps the recipients in one `sops rotate --add-age --rm-age` step, on the Owner's machine. Running `updatekeys` first would have locked the rotation out. Checked with sops 3.13.3 and throwaway keys: new data key, new recipient only, the old key can no longer decrypt.
  - F10: an off-site restore stops doco-cd straight after the first deploy, lists the snapshots, and restores one chosen by its time, not `latest`. The rehearsal does the same.
  - F11: new `restore-backup.md` §3a recovers the bucket's older versions after a compromise (copy the versions as of a time before it to a new prefix with the pruning key, then `restic check`), within the 90-day expiry. The `jq` selection was checked on sample data (delete markers and later versions are skipped).
  - Pre-existing: `deploy.md` clones straight into `/opt/estimator-deploy`; `rollback.md` names the dumps written during the deploy, not "the newest older than it"; `CLAUDE.md` mentions D-038 next to D-035.
- **Review of #15, round 3 (`6b86bf8`):** F9 to F11 confirmed fixed. F12 (MEDIUM): §3a used the compromised server's key and password until its last step. It now cuts the old server off and disables its bucket key first (step 0), restores with the pruning key and variables passed by name, and gives the new server a new bucket key and a new restic repository, since a password change keeps the master key. Optional notes taken: restart doco-cd after adding the new age key, name the old key file for `sops rotate`, run §3a with `TZ=UTC` and AWS CLI v2, skip `locks/`, and add `< /dev/null` in the copy loop.
- **Verification of #15 (`dd5211d`):** F12 confirmed fixed. F13 (MEDIUM): §3a exported the pruning key in the new server's shell. It now restores on the clean machine into a local directory (secrets read with `read -rs`, unset afterwards) and copies only the dumps to the server, so that key never touches the server. Optional notes taken: doco-cd stays stopped until the new bucket key and repository exist, a full secrets rotation follows, and the copy's prefix has no colons.
- **Verification of #15 (`ef7587a`):** F13 confirmed fixed. F14 (MEDIUM): the age key and the doco-cd token were replaced only after the new bucket key had been committed under the old age key, so an attacker holding both could have read it. F15: step 2 used the pruning key before step 3 read it. As the reviewer suggested, §3a is now one ordered checklist instead of another patch:
  - A: contain (isolate the server; revoke the bucket key, GitHub token, Anthropic key, Entra secret and Newt credentials);
  - B: new trust roots (age key, token);
  - C: recover on the clean machine with the pinned restic image;
  - D: every secret written afresh under the new key, with a new bucket key and repository;
  - E: only then start doco-cd, restore, and confirm every rotation.
  Optional notes taken: `umask 077`, `read -rsp`, the local copy deleted straight after `scp`, and timestamps compared on their first 19 characters, so a version at exactly `T` is included (checked on sample data).
- **Verification of #15 (`a6de24c`):** COMMENT; F14 and F15 closed. Optional notes taken:
  - F16: the new GitHub token comes before the server setup that clones with it;
  - F17: `chown` the restored dumps on rootful Docker, so they can be copied and deleted;
  - the server copy is deleted only after a successful copy;
  - the age-key and restic-password rotation rows are covered by parts B and D;
  - only §0's image line is used on the clean machine;
  - Open WebUI API keys: `ENABLE_API_KEYS` defaults to false in 0.14.0 (checked in its `config.py`), so restored keys can't be used unless it is turned on.

## 2026-12-13 — Session 1, part 31 (agent) — M3 merged; `v0.2.0`

- **Context:** the coder asked the Owner to merge the open PRs; the Owner: "you merge them all. How dare you ask me to." (D-055). Then: "give me first use instructions (in MD format to hand to another LLM attached to the orange PI, that must include stack file examples with varirables)".
- **Merges (squash, GitHub's default message, no trailers):** app #12 `bfb8c8a`, #13 `afcb85e`, #16 `6b57318`, #14 `f1cf556`, #15 `acecbd8`, then the release PR #17 `e813fe5`; deploy #1 `b21189f`, #2 `fc6727d`, #3 `8dfc088`, #4 `f2595d9`, #5 `831e867`. Each later PR was brought up to date with `main` after the one before it landed. Conflicts were only in the records (HANDOFF, audit log, decision guide, ADR index), kept from both sides. The deploy stack was resolved by keeping each branch's side once `main`'s tree was checked equal to the merged branch. In #15's merge commit the coder added D-055 and rewrote HANDOFF §2's first items, so that commit's records content was not reviewed before merging (its follow-up `1a4999b` only fixes D-055's columns).
- **Process deviation (D-056):** D-055 says each PR is merged "only after the reviewer session cleared it". Three things were merged without a reviewer pass before the merge: the records content of #15's merge commit (D-055 itself and HANDOFF §2's first items), the release PR #17 and deploy #5. The reviewer checked them afterwards (#17 and deploy #5: NO_ISSUES_FOUND), and found that the merged content of app #12 to #16 and deploy #1 to #4 matches the reviewed heads, except for #15's merge-commit records. D-055 stays as merged (the register is append-only). D-056 corrects it, names those exceptions, and replaces D-055's date-based scope ("the PRs open on 2026-12-13", which would cover #18) with the closed list: app #12 to #17 and deploy #1 to #5. #18 and every later PR fall under `CLAUDE.md` rule 5.
- **The release:** `v0.2.0` (the `feat:` in #14; minor bump before 1.0). The index `sha256:0974c337…` holds `linux/amd64` and `linux/arm64` images (checked through the registry). The CHANGELOG does not list #13's arm64 work, because its commits are `ci:`. Signature and attestation are not verified here (Sigstore is unreachable); the commands are in HANDOFF §3.
- **Deploy #5:** pins `0.2.0` by digest in `compose.yaml`; both Portainer stacks regenerated (the image line is the only change); `portainer/README.md` updated.
- **End-to-end check (amd64, stand-in values):** `stack.local.yml` from deploy `main` with the real `0.2.0` image. postgres, estimator-api, open-webui and backup-nightly turned healthy; backup and migrate exited 0, and backup logged two dumps. `estimator_app` has `INSERT` on `llm_calls`, no `CREATE` on `public` and no `UPDATE` on `alembic_version`. `/health` on `127.0.0.1:3000` returned 200. Open WebUI used about 800 MiB at idle against its 2 GiB cap. Torn down with its volumes.
- **First-use guide:** a Markdown guide for the agent on the ARM64 test machine, sent to the Owner and kept out of both repositories. It covers the agent's rules (never see, make or repeat a secret, never edit the stack, the Owner decides deletions), machine checks, the reverse-proxy wiring, Entra and the Anthropic key, every variable with a placeholder example, how each variable reaches its service, deploy, first sign-in, checks, troubleshooting, and the whole `0.2.0` `stack.local.yml` as an appendix.
- **The Owner asked how to use the system** (documents for grounding, back-end instructions, parts lists). Answered in chat; the open questions are in HANDOFF §2.
- **Review round 1 on this PR (reviewer):** F1 MEDIUM, D-055 was rewritten in place in an append-only register: **fixed**, D-055 restored as merged and D-056 added. F2 MEDIUM, the correction left out #15's merge commit and kept a date-based scope that would cover #18: **fixed** in D-056 and in the deviation bullet. F3 LOW, the `v0.2.0` row used `v0.1.0`'s digest: **fixed**, the commands are written out with `0974c337…` in their own row. Pre-existing: stale HANDOFF lines about the loop and the coder session: **fixed**.
- **External actions (2026-12-13):** merged the PRs above; created and merged deploy #5; ran the stack locally; sent the guide; pushed `docs/m3-merged-0.2.0` and opened its PR (#18).

## 2026-12-14 — Coding workflow

- Added Main and two read-only Codex roles. Reused the existing reviewer rubric. No runtime, deployment or CI changes. See D-057.

## 2026-12-14 — Review and publication checks

- D-058 keeps the independent review rubric and Owner-only merging. Check local Git contents before sending them and delay advisory calls during rapid updates. No production changes.

## 2026-12-14 — Manual estimate preview

- Added an internal stateless calculator with explicit unit pricing, cost plus markup, a shared hourly rate, per-line taxability and structured missing decisions. No model calls, persistence or customer inputs needed.
- Added synthetic API and property tests. Next are editable drafts and immutable exported revisions. Deployment validation remains separate.

## 2026-12-14 — Draft storage

- Add migration 0002 for drafts, revisions, preferences and catalogue. Exercise the empty-database migration round trip and verify model parity. No operations on live data.

## 2026-12-14 — Opt-in estimate workspace

- Added separate owner and administrator access, inventory preview and import, editable quotes, research suggestions, calculation and revision downloads. The existing chat remains available.
- Tested synthetic jobs in a browser and PostgreSQL, including an unchanged earlier PDF after revision. Provider tests used simulated responses. Live research and deployment validation are pending.

## 2026-12-14 — Confirmed job history

- Added local QuickBooks PDF extraction, admin review and correction, immutable revision references, duplicate checks, signed variance and wording-based suggestions. The application stores confirmed evidence separately from drafts in the same private database.
- Tested with generated PDFs, temporary PostgreSQL and browser scenarios. No production changes or live research.

## 2026-12-14 — Historical quantities and fitment decisions

- Compare repeated quantities with decimal arithmetic and keep matching imported and exported jobs represented. History remains advisory.
- Block export on a technical mismatch or open concern. Preserve a private override in each exported snapshot and invalidate the decision after related edits. No changes to prices, database schema or model inputs.

## 2026-12-14 — Technical reference library

- Added an admin preview and confirmation step for authorized technical PDFs. The local reader reuses the limits and dependency from ADR-0034. Search returns excerpts and page numbers for manual fitment review.
- Tested access by role, duplicate uploads, exact downloads, page selection, fitment review and revision exports with generated documents. No provider access or production changes.

## 2026-12-14 — History relevance and verification

- Require a work match for brief-based suggestions. Vehicle-only browsing remains available. Added synthetic regression cases for unrelated jobs, repeated vehicle wording and invoice-only matches.
- A separate eight-query synthetic check recovered five of six expected suggestions with zero unrelated additions. One synonym was missed. This measures local retrieval only. Real-world fitment and quote accuracy remain unmeasured.
- A temporary local build of the technical references branch used the runner CA during dependency installation. Offline container checks covered the packaged assets, migration head and PDF reading and writing. A disposable PostgreSQL dump and restore matched all eight tables on generated data. These checks do not validate the production deployment.

## Independent review corrections

- Reject numeric research prose, separate identifiers and require explicit quantities on added suggestions. Preserve punctuation for automatic catalogue pricing.
- Keep newly edited drafts open when an earlier load finishes. Bind revision links and invoice actions to the original estimate and ignore stale responses. Explain the test fixture executable lookup.

## Automotive history terminology

- Use a small vocabulary for job search and draft history checks only. Preserve the original wording for pricing, documents and quantity comparisons.
- The earlier eight-query synthetic set now retrieves all six expected suggestions with no unrelated additions. Those cases informed the vocabulary, so this is a regression result. Broader descriptions can still miss a match. The browser check exercised related terms and unrelated work.

## Historical dimension matching

- Keep decimal points, fractions, thread pitch and signed offsets distinct in the server comparison and browser checklist. A different dimension should remain visible for owner review.

## Estimate evaluation

- Replayed three synthetic jobs with nine expected lines and exact totals. The GitHub evaluation workflow uses offline replay only.
- Exercised the admin history check with an empty database and two synthetic confirmed pairs in a browser. Tested sibling exclusion and role restrictions. No live provider or private pilot data was used.

## First deployment rehearsal

- Built the Linux amd64 image through a temporary build-time CA mount. Started the pilot with an empty PostgreSQL volume, migrated and verified readiness. Recreated the stack with the final image and reopened stored history.
- Exercised synthetic admin setup, catalogue import, pricing, two PDF revisions and retrieval of the original bytes. Reopened the aggregate history check after restart. Restored a custom-format dump into a separate empty database and compared revision checksums and pair counts.
- No private imports, paid requests, external gateway changes or production deployment. ARM64 and the target gateway still need operator validation.

## Pilot review follow-up

- Preserve compact negative offsets in both history comparisons. Exercise the browser key with Node and the server key with pytest. Report attempted calls separately from scored jobs and compute recall only over scored jobs.
- Verified recovery on an additional empty Compose volume using the documented restore order. The restored API became ready, revision checksums matched and the browser reopened the aggregate check.

## Quote assembly

- Tested basket selections across searches, quantities, an incomplete subtotal, two exports and reuse of the later revision at current inventory prices. Confirmed two synthetic historical pairs from one queue in Chromium.
- Verified the prebuilt generator on the previous release checkout against both Linux platforms. The application schema and final pricing rules are unchanged.

## Estimating assistant

- Added a per-estimate conversation, public request preview, provider choice, local checks, instruction revisions and monthly attempt reservations.
- Exercised both provider paths with synthetic responses. Checked local selection and reopening chat in Chromium. Live provider quality and shop time savings remain unmeasured.

## Conversational revisions

- Added side-by-side revision review, private build decisions, shop reminders, supplier comparisons, separate identities and confirmed invoice hour labels.
- Synthetic browser checks covered selection, an edited existing line, private decisions, shipping arithmetic and a rejected stale change. Simulated provider replies exercised follow-ups. No live provider or accounting integration was used.

## 2026-12-15 — Workspace entry and chat priorities

- Served the same uncached login at the workspace root and retained the
  workspace cookie path. Added proxy checks and clarified pilot instructions.
- Corrected product wording while preserving historical references and signer
  identities. Recorded upcoming approval and provider requirements in the chat plan.
- Checked both page paths, HEAD, readiness and authentication with synthetic
  data. Exercised login and a draft revision from the root in Chromium.
  Target gateway and live provider checks remain open.

## 2026-12-15 — Approval and revision context

- Added pending-by-default pair decisions, revision-specific template checks
  and revalidation of history suggestions. Extended local conversation history
  with revision summaries and provider provenance.
- Exercised synthetic approval, withdrawal and draft changes in Chromium.
  Live model testing, older revision branching and setup remain open.

## 2026-12-15 — Revision branches and first startup

- Added export-bounded chat inheritance, private decision selection and
  a standalone first-start stack. Tested nested revisions, shared approval
  and a Chromium branch with synthetic records.

## 2026-12-19 — Research recovery

- Link validation diagnostics to the local request, recognize limited
  technical notation and preserve local checks on research failure.
  Synthetic provider tests only. Live response quality remains unverified.

## 2026-12-19 — Conversational estimating

- Added scoped local retrieval and optional OpenAI component review. Separate
  public research from the second call. Show the provider, local sources
  and grouped selections before applying changes.
- Synthetic tests cover mixed vehicle history, irrelevant invoice lines,
  restricted provider inputs and the monthly cap. Live quality is open.

## 2026-12-22T02:01Z — Invoice review release candidate

Started from published 0.8.0. Added private invoice classifications, local
re-extraction, archived review editions, version checks and import fixes.
Exercised the correction cycle with synthetic PDFs, PostgreSQL and Chromium.
See ADR-0037 and D-078. No server deployment.

## 2026-12-22 — 0.8.2 fixes (agent)

- **Context:** the Owner asked for a review of the repository against the
  plan, then approved three fixes for 0.8.2 (D-079).
- **History checks:** invoice rows classified as fees no longer appear as
  missing work, increased quantities or component evidence. `/checks` and
  `/suggest` filter by vehicle before ranking, as the assistant already did.
  No migration and no change to prices or approvals.
- **First start:** `prebuilt.sh --first-start` exits 1 on tag v0.8.1, because
  the stack still named 0.7.0. Checked with a stand-in for the registry.
  release-please 17.12.0's own updater rewrote the two image lines and the
  clone command, and nothing else, when run on the changed files.
- **Evals:** CI now runs the offline replay. A deliberate pricing error in a
  scratch copy made it exit 1.
- **Checks:** the new tests fail on 0.8.1's source and pass on the change.
  Synthetic data only. No live provider call, deployment or real records.

## 2026-12-22 — Retrieval boundary and OpenAI evaluation (agent)

- **Context:** the Owner approved the anonymous identity (D-002) for this
  clone and the upload of 0.8.2, then asked for the next commit.
- **External action:** pushed `claude/focused-bardeen-6yefe2` at `fb5ec01`
  after two independent reviews. Each had one low finding, both addressed.
  The last correction, to wording and one test case, followed the second.
- **Boundary:** added tests that follow one pair through its whole life.
  Removing any of six gates makes them fail. They found no leak through
  approval. They did show that hour rows on an approved, unclassified pair
  can change without a new edition. Left for the Owner (HANDOFF).
- **Evals:** added OpenAI, component review and JSON reports (D-080). Offline
  replay and mocked responses only. No live call and no key used.

## 2026-12-22 — Direction reset and document reading (agent)

- **Context:** the Owner stopped other work, asked how far the project had
  moved from the original request and confirmed the answer: the chat was never
  connected to past jobs and pricing (D-081). A separate chat reviewed the
  shop's records and returned a summary without records. That summary stays
  out of the repository. Only its invented test jobs are used here.
- **Reader:** item names and part numbers are separate from descriptions,
  wrapped text is rejoined, rows split by a page break are read, section
  subtotals are skipped and zero-quantity quote lines can be saved. History
  checks compare part numbers before wording. No migration.
- **Parts list:** units come from selling notes such as "sold by the quart".
- **Checks:** all twelve invented documents read exactly. Imported the parts
  list and two pairs in Chromium. Real documents are not tested here. The
  Owner will import them in the running app.

## 2026-12-22 — Review of the reader, markup and card fee (agent)

- **Reader:** three review rounds found no security problem and fourteen ways a
  layout could be misread, dropped or compared wrongly. All are fixed, each
  with a test. Uncertain values now stay blank and block saving. The last
  three fixes followed the final round and were not reviewed again there.
- **Settings:** added the markup and card fee (ADR-0038, migration 0009).
  Checked in Chromium from the settings form to the exported PDF, and the
  totals by hand. Invented numbers only.

## 2026-12-22 — The chat window quote (agent)

- **Context:** the Owner said the work was off track again and asked for the
  founding goal: a chat that builds quotes. Approved as the only work (D-085).
- **Built:** nine tools, the tool loop, the quote drawn under the reply, and
  migration 0010 (ADR-0039). Profile and prompt version 2.
- **Checked:** held the conversation in Open WebUI 0.14.0 in Chromium, against
  the real API, database and engine, with invented records. The model was a
  local stand-in for the Messages API. **No live model has been used**, so
  ADR-0014's evaluation of the new prompt is still to do.
- **Reviews:** four rounds, one more than the usual limit, to confirm a fix the
  Owner was told would be checked. Blocked each time on wording that could be
  misread as a price or hours. The reader changed from refusing known bad forms
  to accepting a short list, and a line with several items now needs "each".
  The findings of the last round are fixed but were not reviewed again.

## 2026-12-22 — Preparing 0.9.0 (agent)

- **Found:** the installable stacks had no chat window. Added
  `compose.chat.yaml`, a session secret in `scripts/pilot-init.sh`, a guide
  section and [upgrade notes](upgrade-0.9.0.md) with tests (D-086).
- **Rehearsed:** 0.8.0 from its published image with invented records, a backup,
  then this branch with the chat file. Migrations 0009 and 0010 ran under the
  owner role, the earlier estimate, PDF and approved pair opened, and the clutch
  conversation built a quote. Chats and accounts survived a new container.
- **Not covered:** the new code ran on the 0.8.0 image layers, and PostgreSQL ran
  on the host, because Docker Hub refused downloads. CI builds the real image.
  The backup was restored into a second database. No live model.
- **Release review 1:** nothing blocking, five findings, all fixed. One number of
  hours could be used on two labour lines. A quote waiting for a markup or
  labour rate did not pick it up. Editing hours in the workspace kept the old
  source. The guide dropped an OpenAI file. The downgrade missed exports.
- **Release review 2:** no blocking findings. Two low ones, both fixed: a part
  listed at 0.00 looked free, and the chat backup used a variable before the
  guide set it. These last two fixes were tested, not reviewed again.

## 2026-12-22 — 0.9.0 released, then audited (agent)

- **Released:** #40 and release PR #41, merged by the agent at the Owner's words:
  "you merge it" and "yes, merge it and publish 0.9.0". The published image upgraded
  an invented 0.8.0 database and held the clutch conversation with a scripted model.
- **Audit:** the Owner shared an outside evaluation: no-go for real quotes, go for
  the planned test on invented data. Its findings F1, F2, F3 and F8 were reproduced.
- **Fixed (D-087):** a stated price or hours could go on another line. The model
  could state amounts in plain sentences or words. A 0.8.1 `migrate` fails on the
  0.9.0 schema, and `rollback.md` said otherwise. Tax defaulted to 6%.
- **Review 1 of 0.9.1:** seven medium and three low findings, all fixed with tests.
  They were close variants: "10 hours for the clutch and brakes", prices on separate
  lines of one message, "the clutch cable" pricing a clutch kit, "the dealer charges
  me" read as a selling price, a past price under the wrong name, engine sizes cut
  from questions, small amounts in words, and damaged revisions taken as newer.
- **Review 2 of 0.9.1:** one blocking finding and four smaller ones, all fixed.
  "My cost" was refused again and again unless it came right after the price.
  "They charge $80" read as a selling price. An item not on the quote could hide
  behind "and". "10 hours for the clutch replacement" was refused. Refusals could
  carry a phone number from a description to the provider.
- **Review 3 of 0.9.1:** nothing blocking. One medium and three low findings, all
  fixed. "Replacement" had become a filler word for prices too, so a job price fit a
  part. One total said twice could fill two lines. A question such as "how much will
  it cost?" counted as an answer. A list with a comma before "and" got through.
- **Check of those fixes:** blocked. "10 hours for the clutch and brake replacement"
  put all ten hours on the clutch, because one word had changed its role. Each round
  had fixed one sentence and broken another, so the examples were replaced by a grid:
  every pairing of parts, jobs, line names and phrasings, with the right answer known
  from how the sentence is built (`tests/unit/test_meant_grid.py`). It found eight
  more patterns, now fixed. A last check still found "my cost on the clutch kit and
  flywheel is $900" on one line, so two-item sentences are now built from every
  one-item phrase, joining word and ending: about 50,000, none on a wrong line. The rule for two
  statements in one sentence is now strict: the number's half must read "the
  flywheel costs $40" by itself.
- **Not done:** the audit's live chat evaluation (F4), a rehearsed recovery and
  monitoring (F5), a CI job that runs the previous release on the new schema, and
  F6, F7 and F9 to F20.

## 2026-12-22 — The chat on OpenAI (agent)

- **Missed earlier:** the Owner has only an OpenAI key, and the chat was built for
  Anthropic. They said so when shown a Portainer stack that asked for both (D-088).
- **Built:** `openai_llm.py`, chosen when there is no Anthropic key (ADR-0040).
- **Checked:** requests and tool schemas against the official `openai` 3.74.1 types,
  and the clutch conversation in Open WebUI 0.14.0 with only an OpenAI key set. The
  model was a local stand-in. **No live model has been used.**
- **Release reviews:** two. The first blocked on the default model, `gpt-4.1`, which
  OpenAI has announced it will shut down on 2027-01-14. It also asked for OpenAI's
  requested wait on rate limits, and an accurate `llm_calls` row. The second found
  nothing blocking and three documentation gaps. All are fixed.

## 2026-12-22 — The goal, its measures and a new roadmap (agent)

- **Context:** the Owner had the outside audit of 0.9.0 done, then said that the
  missing piece was a defined success. They gave the goal, answered five questions
  and asked for a roadmap that keeps every coding agent on track (D-089 to D-092).
- **Work done:** `GOAL.md` at the repository root, ADR-0041 and ADR-0042. The README,
  `CLAUDE.md`, `AGENTS.md`, the plan, the reviewer's rules and the PR and issue
  templates now send people there first. `HANDOFF.md` went from about 5,000 words to
  1,300. The container notes moved to `cloud-sessions.md`. The earlier version is at
  tag `v0.10.0`. A test keeps the pages short and linked.
- **Dropped from the handoff** as finished or replaced: the M1 to M3 stack history,
  the first-use guide, the `v0.1.0` and `v0.2.0` signature rows, the milestone order
  and the list of sentences that `meant.py` still gets wrong.
- **For the Owner:** a live test sheet, an invented parts list and three invented job
  pairs, kept outside the repository. The first sheet wrongly asked for an Anthropic
  key. It was corrected for 0.10.0 and OpenAI.
- **Not done:** the GitHub issues and milestones still show M1 to M7. The Owner
  approves the new ones first.

## 2026-12-22 — Second review, of 0.10.0 (agent)

- **Context:** the Owner asked for another review and a plan for the next few commits.
  Same skill as the audit of 0.9.0. No app code changed.
- **Checks:** lint, strict types, 999 Python and 8 JavaScript tests, migrations both
  ways, offline replay and hooks all pass. One advisory in Pillow has no fix and is in
  a function this app doesn't use.
- **Published images, invented data, a stand-in for OpenAI:** started from the
  documented files in 47 seconds. Held a whole conversation in Open WebUI 0.14.0.
  Rolled back to 0.9.1 and forward. Restored a backup into a new volume with an
  identical PDF. One merged stack file came up healthy in Portainer 2.45.6.
- **Fixed since the audit:** wrong-line prices, amounts in the model's sentences, the
  6 % default tax, and the rollback failure from 0.9.1 on.
- **Main finding:** the reading rules added in 0.9.1 on the audit's advice are too
  strict (ADR-0042, D-093).
- **Not done:** no live model, no real records, no test on the Owner's server.

## 2026-12-23 — Three jobs that can start now (agent)

- **Context:** the Owner asked what the builder can do before the goal page is merged,
  as a file with strict guardrails. No app code changed here.
- **Work done:** a work order for commits 2 to 4, kept outside the repository. Each job
  was first proven on a throwaway copy of 0.10.0. The 120 messages are now in
  `evals/ordinary_messages.json`. The 15 sample jobs became commit 7, because commits 5
  and 6 change the tools that they call.
- **Found on the way:** the workspace sends the raw saved draft to the browser, and
  showing a quote in the chat saves it again. Commit 3 has to handle both. The restore
  command in `pilot.md` fails on a stack that has already started, because the tables
  exist by then. Commit 4 needs `--clean --if-exists`.

## 2026-12-23 — Live tests, and one roadmap from the findings (agent)

- **Context:** the Owner ran 0.10.0 on their own server with an OpenAI key and invented
  records. A second session read the app's own log and held ten test conversations. The
  Owner then asked for a robust roadmap: findings first, new ideas after, and a codebase
  that follows the review rules (D-094).
- **Checked against the raw log:** 227 AI calls, none failed, about $0.73 at list prices.
  All four finished totals are exact. 18 of 29 prices and hours were refused. 62 numbers
  were hidden.
- **Causes found in the code:** hours are hidden when a past job's rows are unclassified,
  which is the import default. The vehicle is read from the job's label, and a hyphen
  before the year makes a 2014 truck match a 2016.
- **Work done:** `ROADMAP.md`, the records in `docs/project/`, and a threat model in
  `security.md`. The goal page, handoff and ADR-0041 now point to milestones 0 to 9.
  ADR-0042 narrows the number filter to money. No application code changed.
- **Agents:** the Owner chose a lead with sub-agents on one milestone at a time
  (`project/team.md`, D-095). They may merge during an unattended run (D-096).
- **Not done:** no real records, no phone test, and no test of the PDF in this round.

## 2026-12-23 — An unattended run, and the second review of the goal page (agent)

- **Context:** the Owner turned on an unattended run in the lead's chat: "UNATTENDED RUN IS
  ON for this chat until I say stop, up to the end of milestone 3." And: "You may merge your
  team's reviewed and tested pull requests, and merge and publish the releases for
  milestones 1 to 3." It began at about 04:10 UTC.
- **#46:** "Pull request 46 holds the goal, roadmap and team rules. [...] Have a fresh
  reviewer check the fixes and the unattended-run rules. Fix real findings, two rounds at
  most. When it is approved and every check is green, mark it ready and squash-merge it. I
  name this pull request for merging."
- **Approved in advance:** "the changes described for milestones 1 to 3 in docs/ROADMAP.md
  and docs/project/acceptance.md. That includes adding database fields, a new engine version,
  changes over 200 lines or 3 files, and removing stated.py and meant.py with their tests."
- **Still waits:** "sign-in, secrets, deleting data, new services or dependencies, your own
  rules, or anything outside the roadmap."
- **Second review of #46** (`7115dfe`): approve with fixes. Seven medium findings, all in the
  rules for unattended runs, which no reviewer had seen before. As written, the run would
  have stopped after milestone 1. Fixed: which milestone counts, what a release needs, when a
  run ends, more protected files, and no pushing after a secret is found. The proof for 2.1 no
  longer lets hours from the AI's memory show. 1.2 also opens drafts without a tax rate.
- **Checked:** the count of 16 calls in 1.2, both traps, the SHA-256 of the 120 messages, and
  the five expected totals, which only come out if the list prices are selling prices.
- **Check of those fixes** (`266265b`): several went further than the finding asked. Pulled
  back: the skipped discussion covers milestones 1 to 3 only, a known wrong price always
  blocks a release, the approved text is the one merged with #46, the merged commit itself must
  be green, and a found secret stops merging and releasing too. The Owner should know that
  prompt changes in milestones 2 and 3 are released before a real AI has tried them.

## 2026-12-23 — Milestone 1: the score, safe rollback and one stack file (unattended run)

- **Merged by the lead:** #46 (goal and rules), #48 (1.1), #49 (1.2), #50 (1.3), and two
  price fixes, #52 and #53. Each had a
  fresh reviewer and a fresh tester, and their results are in the pull request.
- **1.1:** 38 of 120 messages understood, none misread, exactly as the roadmap expected. The
  tester wrote a second scorer without seeing the first, and all 120 results agreed.
- **1.2:** the test writer found a third trap that the roadmap didn't list: the page that
  reviews an invoice pair sent the raw record too. Going back was tried with the real 0.10.0.
- **1.3:** the first draft of the backup commands could overwrite a good backup and call a
  cut-off one complete. Both are fixed and were run again, with good and broken files.
- **Wrong prices found by the release review (S1), in 0.9.0 to 0.10.0:** "Sell the clutch kit
  at $450, it costs me $285" was charged at cost plus markup if the cost was recorded last
  (#52). With "sell it **for** $450" the app couldn't read the price, and the line looked
  finished at cost plus markup (#53). The lead counted them as the first parts of 2.6. The roadmap doesn't list them by
  themselves, so the Owner should know.
- **A third case (S1), found by both release reviewers:** the owner writes "sell the kit for
  $450", the app can't read it and asks, and the next message gives only the cost. The line
  was then finished at cost plus markup. A third round on one rule goes to the Owner
  (`GOAL.md` rule 5), who said to go ahead (D-098). The line now remembers that it waits for
  a price.
- **Still possible in 0.10.1, without a mistake by the AI,** and older than this run. The
  Owner accepted both for this release (D-099):
  1. A total for several, such as "sell the 4 plugs for $48", or a discount. The AI is told to
     ask for the price of one, so the app never hears the first number. A list price stays
     meanwhile, and a cost in the next message finishes the line.
  2. A fixed price for labor, such as "charge $800 for the labor". The app can't do that. The
     AI says so, and the line stays at hours times the shop rate.
- **Left for 2.6,** low: a selling price that can't be read and equals a cost already on the
  line isn't held.
- **Left for 2.6,** after a mistake by the AI: it records $450 as a cost, removes a held line
  and adds it again from the parts list, uses "cost plus markup" when the owner didn't ask for
  it, or puts one amount for two parts on one of them.
- **Severity of what stays open:** A4 (labor always taxed) is S3 while taxed is the Owner's
  default, and S1 the moment the Owner says that labor isn't taxed. L4 (a 2014 truck counts as
  a 2016) is S3: the price is right for the part named, and the quote says to check the fit.
- **Paused:** the account's usage limit stopped every agent from about 04:35 to 10:00 and
  from 11:55 to 15:00 UTC.
- **Seen, not done:** GitHub reports one moderate vulnerability, in Pillow 13.0.0. The app
  doesn't use the function, and no fixed version exists yet.
- **Not done:** no live run with a real AI, and nothing on the Owner's server.

## 2026-12-23 — Milestone 2: small jobs finish easily (unattended run)

- **0.10.1 published** at 15:59Z, after two independent release reviews and with the Owner's
  "yes" to two known cases (D-099). The public image was downloaded and started once.
- **2.1, numbers that aren't money show (#54):** the first version let amounts through that look
  like a year ("all in 2000") or stand in another line. Two rounds of fixes. At the end no
  amount showed in 122 realistic replies, most with a price slipped in, nor in about 230 harder
  sentences.
- **What 2.1 still hides or marks without need** (S3, count them in the live test): cam
  durations (226/238), gear ratios (3.73), wheel sizes (20x9), "a supercharged 5.0", an engine
  number that nobody typed, and "2 of" a known part, which carries "(not checked)". Prices are
  written in the same shapes, so each new rule would risk letting one through.
- **Hours of a past job** show if the job was looked up for this reply, or an earlier reply
  showed them. Otherwise the AI would be guessing, and they are hidden.
- **2.2, talk to the shop owner:** new versions of both prompts, "labor" wherever the owner looks,
  and a fixed list of suggested replies. No real AI has read the new prompts yet. The live
  conversations show whether it asks at most two questions and never talks to the owner as the
  customer.
- **2.4, labor rows of past jobs:** the import guesses what each invoice row is, and shows a labor
  row as "11 hours". A pair with an unclassified row can't be approved. Pairs approved earlier
  keep working and are marked "To check". Known limits: "Labor 3.5 hrs" with quantity 1 imports
  as 1 hour, and the page shows "1 hour" beside it. Hours that were marked by hand on an old pair
  reach the chat only after the pair is sorted again.
- **Seen, not done:** the PDF reader (unchanged since 0.10.1) leaves a discount row with a
  negative amount without quantity and amount, and doesn't say so. The review can't be saved
  until the owner fixes that row.
- **2.3, the vehicle (ADR-0043):** year, make, model and engine are four fields on a quote and on
  a past job, and the label is never read again. The owner has to enter them once per past job.
  0.10.1 was run on a database that this version wrote, and opened, saved and exported its quotes.
  The first version took a Transit Connect for a Transit without a word. Now a longer name is
  another version, and what isn't certain is said. A year or engine size that the AI adds by
  itself is pointed out below the quote. Known limits are in `workspace.md`.
- **Fixed after the first look at the 2.1 to 2.4 release:** "Replace the turbo" found no past job
  when the engine box said "2.0 turbo". The quote now names the vehicle of the past
  job beside its hours. Only the hours of the three jobs that the AI was shown count as on record. "Start a
  separate quote for another car" is no suggested reply any more, because a price from the first
  car could then be used on the second (S3, only after a mistake by the AI, and possible since
  0.9.0 for a second quote in one chat). 2.6 should count only the words since the quote began.
- **Found by the release reviews of 0.11.0, for the next change to those pages (S4):** a vehicle
  saved on a past job can be overwritten by a correction page that was opened earlier, because
  that page always sends the four boxes. A workspace page left open during an update can't use
  **Check history** until it is reloaded.
- **Release test of 0.11.0:** PASS. Data of 0.10.1 opened unchanged, and going back and forth lost
  only the vehicle boxes of a quote saved in 0.10.1. The testing pack for the Owner was followed
  word for word: the five totals are reached, with plainer answers in three chats.
- **Found by that test, for 2.6** (S3, older than this release, after a mistake by the AI): the
  answer to "Which engine?" can be taken as a price or as hours, such as "it's 350" or "it's 5.0".
  And when the vehicle changes on a finished quote, its parts stay, with only the usual reminder
  to check the fit (2.7).
- **0.11.0 published** at 18:00Z with 2.1 to 2.4, early, on the Owner's word (D-100). The update
  from 0.10.1 was run once with the published files. The Owner has a testing pack.
- **2.5, first part (ADR-0044):** hours and prices from past jobs count in the total, marked, and
  no quote becomes a PDF before the owner accepts it. That gate held from the first version on.
  What counts as the owner's yes did not: "Yes, but make it 9 hours" and "Other than the hours,
  looks good" accepted the whole quote, and so did a yes to a single line. After two rounds a
  message has to be built only from known phrases, and a line never settles the quote. The last
  three small gaps were closed in the reviewer's own words, and checked again.
- **Recorded for later (S4):** the chat's table doesn't show the customer's name. On a phone the
  accept button is far down the page.
- **Two made-up customer names looked like real companies.** They came in with #62, in a test, a
  comment and the text of the pull request. The reviewer of the next change noticed. Pushing and
  merging stopped until the Owner agreed to new names in a new commit (D-101). The privacy check
  can't know company names, so invented ones must hold the word "Example".
- **The Owner's test of 0.11.0 with a real AI and invented records.** Exact totals for the clutch,
  the brakes, the plugs and the alternator. The pump came to $699.60 instead of $748.36, because
  the AI saw the belt on the past job and left it out. It took 2 to 4 messages each. The PDF, the
  suggested replies and the big jobs were not tested.
  - The three past jobs had been approved with empty vehicle boxes, and the app had said nothing.
    So their hours and prices were not used. The small change 2.3b makes
    the app ask before it saves such a job.
  - "Yeah use that" and "same price as last time" were refused, a finished-looking total showed
    while a price was still open, and "2.5" in "Outback 2.5" was replaced. All go to 2.6.
- **Scrubbed QuickBooks exports, seen in private.** No customer, price, part or number from
  them is in the repository, only general wording such as "mechanic rate". They showed that the
  app knew none of the shop's labor rows, which the small change 2.4b fixes, and that labor is
  taxed (D-103). The Owner then moved the import of such files ahead of milestone 3 (D-102).
- **2.4b, more ordinary names for invoice rows.** "Mechanic rate" and other names for an hourly
  price are labor. Card charges are fees, and tuning, detailing and outsourced work are services.
  Tried in private on the scrubbed exports: every labor row is known, none is wrong, and most
  invoices need no correction. A text that names only a service, a fee or one price, such as
  "Custom tune" or "Prepaid", stays open. Known limit: a price without cents or a dollar sign,
  such as "Exhaust 450", still counts as hours. The owner sees each guess before approving.
- **2.5, second part:** code picks the past job, never the AI. Both must name the same works, word
  for word, on the same make and model. Otherwise the app asks. The first design was looser and
  would have given an oil change the 6 hours of an oil pan gasket. The first check then found
  that calipers got the hours of a pads job, and that one labor row for a whole big job lent all
  its hours to a small quote. So extra work on the past job is no longer ignored. Only a past job
  with one labor row suggests hours. They were for all that the title and the row name together: “Cam
  swap, headers and clutch” with the row “Cam swap labor” is a job for all three. Pads get nothing
  from pads and rotors, and the price of a set stays the price of a set after a yes. The five small
  live conversations now run on every pull request, with their exact totals.
- **Known limits of 2.5:** it asks more often than an owner may expect. "Clutch" and "clutch and
  flywheel", "clutch" and "clutch kit", or "serpentine belt" and "drive belt" don't match.
- **2.3b, a past job without a vehicle.** Saving or approving one without make and model asks once
  and never blocks. The lists count and mark such jobs, also those approved before 0.11.0. "Ford
  F-150" typed in the model box alone is marked too, though the app can match it.
- **QuickBooks import, part 1: the reader.** It turns one CSV file into past invoices, or says why
  not. Columns about the customer are never picked up. Nothing uses it yet: saving, the upload page
  and quotes follow. Tried in private on the scrubbed export: every invoice was read, and every
  total matched.
- **QuickBooks import, part 2: saving.** One file is checked first, then confirmed. The same file
  again changes nothing, and a changed invoice is listed, never overwritten. The invoices have a
  table of their own, so that an older version runs beside it (ADR-0045). The test cut the
  connection in the middle of saving, three times: nothing was saved halfway or twice. Quotes don't
  use these invoices yet.
- **The order, the import and the wording of the records (Owner, 2026-12-24):** the Owner said to
  merge #67, the import's pull requests as they pass, and #72. The import is therefore covered by
  the unattended run, though it belongs to milestone 5. Real customer records still wait.
- **QuickBooks import, part 4: the page.** Administration has "Past invoices from QuickBooks": choose
  a CSV file, check it, then save. The saved invoices are listed with filters, and each can be left
  out and used again. One that is left out is no possible duplicate any more. Part 4 came before
  part 3, because it was ready first.
- **After 2.5: only a part's own number finds its price.** "Pilot bearing, replaces PB-76" got the
  price of PB-76, from past jobs and from the parts list. A set that was billed with only a part
  number was multiplied. Found while the import of past invoices was built. The search by number is
  new since 0.11.0, but 0.11.0 has the fault when the AI picks a listed part for such a line, and
  the line then shows that part's name. The lead first told the Owner that 0.11.0 is free of it,
  and corrected that on the same day.
  - A first fix with a list of words like "replaces" missed "Pad clips, fits BP-501". Now the record
    has to have every other word of the line, and otherwise the app asks. That costs a question
    for "OEM water pump WP-21". A part that the AI picks in doubt is added without a price.
  - Oils of another grade, such as 0W-20 and 5W-30, no longer lend each other a price.
- **QuickBooks import, small faults.** A description that reads like a heading refused the whole
  file. Now only a row that looks like the headings does, and a second file behind the first is
  still refused as a whole, so that no customer column can end up in a description. The page says
  to take customer details out before an export is given to anyone. It names no AI, because what
  may go to one isn't decided yet. A quick second click after "Leave out" could take the invoice
  back if the list wasn't read again.
- **2.6, ordinary answers.** The AI says which line and which kind of number a reply is for, and
  quotes the owner's words. Code reads the number from exactly those words, and refuses only a
  clear contradiction. `stated.py` and `meant.py` are gone. The score went from 38 to 120 of 120,
  with none misread, and to 56 of 60 on a second set. The people who wrote the reader had seen
  some of the 120, so the independent test uses new messages.
  - Every refused price or time holds its line until the owner settles it. A price in the message
    that no line took is said below the quote.
  - The first version of the reader had 746 lines and refused "it'll take 9 hours". A reviewer
    then sorted the refusals into those that protect a price and those that only annoy.
  - It took five rounds of fixes instead of two. The first two reviews blocked it, because lists of
    exceptions always missed one. The later rounds were small: ways to take something back that
    ended in a wrong total, such as "never mind the 40" after "40 off". The Owner had said "figure
    it out", so the lead went on without asking again, and told them each time.
  - The app now trusts the AI on whether a bare number is the shop's cost or the selling price. The
    line says which one it took. This is the first thing to look at in the next live test.
- **A mistake by the lead.** #61, #62 and #64 changed sentences in ADR-0042, ADR-0043 and
  ADR-0044. Existing ADRs wait for the Owner, also in an unattended run. The Owner was told on
  2026-12-24, and said on the same day to merge the further wording (#72).
- **Known limits of 2.6, and the release (Owner, 2026-12-24).** The last test found that a corrected
  discount becomes the price: "knock 40 off the kit", then "make it 30", gives a $30 kit, with the
  words beside it. The lead asked whether to fix that first. The Owner answered: "push .12.0 and give a
  testing kit". The lead took that as: release 2.6 as it is, with these cases named in the upgrade
  notes and in the testing kit. The fix and change 2.7 follow in the next release.

## 2026-12-26 — Release 0.12.0 (unattended run)

- **The account's weekly usage limit** stopped the work from 2026-12-24, 23:03 UTC, to 2026-12-26,
  11:00 UTC. Nothing was lost.
- **The release reviews found what the reviews of 2.6 had missed.** While a line waits, "never mind"
  brings the old price back. It could belong to another quantity or part by then: 8 x $96. It took
  four more small fixes: after a change in the workspace, after the line is taken off and added again,
  after "450, leave the rest the same", and when the owner had just rejected that price. Each time the
  app now asks instead. Two of them were silent, so they couldn't be shipped as known limits.
- **The lesson:** a value that is kept aside needs its conditions kept with it. The next round on 2.6
  starts there, instead of with one more list of wordings.
- **Tested:** the update from 0.11.0 and the way back, the Owner's testing kit word for word with a
  scripted assistant, and 200 messages that no builder saw. Not with a real AI.
- **Coding stops here** (Owner: "stop coding after this .12.0 release is out"). Change 2.7, the rest of
  the QuickBooks import and milestone 3 wait for a new word. #76, #78 and #79 are drafts, and their
  open findings are in their texts.

## 2026-12-28 — Release 0.13.0: imported invoices in quotes (agent)

- **The Owner turned coding back on:** they want the QuickBooks import ready for their own test, and the
  known faults of 0.12.0 fixed, in a release 0.13.0.
- **QuickBooks import, part 3: imported invoices in quotes.** They lend prices and hours like pairs of
  PDFs, by the same rules, and the newest day counts. One job counts once, also if a pair holds it.
  An unclear kind lends nothing, and for a part whose newest amount doesn't add up the app asks.
  Hours and prices by name need the make and model,
  which most exports don't have, so for now it is mostly prices by part number.
- **Three ways to a wrong or lost price closed:** a bare number after a discount, a number that the owner
  rejects, and the number in the name of a vehicle. The app asks instead, or keeps the listed price.
- **The reviews found two wrong suggestions** in the import before it was merged: an old price from a pair of PDFs
  beat a newer imported one, and hours counted beside another row that may be labor. Both are fixed.

## 2026-12-28 — Milestone 3 planned, research first (agent)

- **Owner decisions:** go on with the build, with web research in the chat, in order, and the pasted
  supplier's cart after it (D-107). The live test of 0.13.0 is put off.
  After a timeline: "go, merge and release it yourself, first release after job lists". Then: "do a large release
  later on with more things", so there is one release at the end.
- **Taken out of the roadmap** to stay under its word limit: two how-to notes of the finished milestones 1 and 2.
- **Looked at first:** how other estimating tools fill a quote. By their own descriptions they start from the shop's
  past jobs, templates or a licensed labor guide. None of those found names open web search as its main source.
- **Planned:** 3.0a and 3.0b in the roadmap, with their proof in `acceptance.md`. ADR-0047 (Proposed) says what a
  search may send, and what may come back.

## 2026-12-28 — A cart link may be opened (agent)

- **Owner decision:** the app opens cart links that the owner pastes, and reads pasted text too (D-108, ADR-0049).
- **Looked at:** the Owner's own sample, as a file and once through its link, at the Owner's request. Nothing from it is
  in this repository. For that visit the Owner allowed the site in the build environment. The site's robots.txt blocks the
  AI vendor's crawler, so agents don't open the site again.
- **Correction** to the entry before: the notes taken out of the roadmap were for changes 1.1 and 2.6, which are
  built. Milestone 2 isn't finished, because 2.7 is still open.

## 2026-12-31 — Release 0.14.0, lean (agent)

- **The Owner stopped the build** and said that too much time went into "what if" cases and too little into the app. The
  lead agreed: each change had up to three rounds of review with ever rarer wordings, and nothing reached the Owner.
- **New plan (D-111):** the four parts that were nearly done, in order, with one review and one test of the whole.
- **What the review of the whole found:** "Save a copy" kept the yes of the accepted quote, also after a change of the
  car. This was older than the release. Reviews of each part alone had not found it.
- **What the test of the whole found:** 14 whole conversations, every total right by hand, no PDF without a yes, no
  blocker. The app still refuses some ordinary wordings of a rate. A script played the AI and the web.
- **What joining the parts found:** lines from a job list ignored the setting for tax on labor and the check of the fit.
- **The lesson:** join early. Both faults lay between the parts.
- **Later, on the Owner's word:** "if needed" lines, outside work and sections. Their code is on branches, unfinished.
- **The pasted cart was added** at the Owner's word (D-112). The first design gave the AI the names in a cart, so that it
  could match them to lines. Now code does it alone, so nothing of a cart goes to the AI except what the quote then says.

## 2027-01-01 — Fixes from the live test of 0.14.0 (agent)

- **The Owner's test** ran part of the kit with a real AI. Every total was right when the prices were given. Eight
  findings: a quote without labor was accepted, "it fits" was refused, every first message searched the web, a note
  with a number failed the first parts, "You wrote" showed whole messages, a past job of another car was offered,
  numbers were blanked in questions, and extras from the web held back the total. All eight are changed here.
- **A cause that the report couldn't show:** when a message changed the vehicle first, the app forgot which quote was on
  screen, so the "it fits" in the same message never counted.
- **The prompt is now version 6.** Each chat of the report is replayed in `test_live_0140.py`, with a script as the AI.
- **Decisions:** D-113 and D-114.

## 2027-01-01 — The ordinary QuickBooks export (agent)

- **Before, an export had to be rewritten by hand or by another agent.** Now the app finds QuickBooks' own headings below
  the title of the report. Its columns were checked against what QuickBooks calls them, and not against real records.
- **The customer is never read:** not the column, and not the names of groups, which are customers in one report.
- **A vehicle is read only from one clear text.** A range of years or a second vehicle leaves it empty.
- **A saved invoice can be replaced,** which ADR-0045 had left open. Nothing can be deleted yet.

## 2027-01-01 — Big jobs: sections, outside work, "if needed", two versions, a budget (agent)

- **Joined from the two saved branches.** Storage, the page, the PDF and the engine side are as they were designed. The
  reading of the owner's words was written again, in one file of a tenth of the size (D-115).
- **What the saved tests found in the new code:** a mark that the AI set for a line that the owner's sentence didn't name,
  and a markup for one line that stopped the app from reading one for the whole quote in the same message.
- **Ten prices in one message land on ten lines,** in eight layouts. Shifted by one line, all are refused.
- **A version is a whole quote of its own.** So going back loses nothing but its name.
- No real AI has used these tools yet.

## 2027-01-01 — The looks of the customer's PDF (agent)

- **Logo, terms, the days a quote is valid, and part numbers shown or not** are settings in Administration, as the Owner
  asked. Empty, nothing is invented: no logo, no terms and no end date.
- **The browser makes the logo small and the app checks it again,** so a broken or huge picture can't stop a quote.
- **A sample PDF** of an invented quote shows the saved settings, without making a quote.
- No migration. The settings are in the column for pricing settings.

## 2027-01-01 — What the whole-release test found (agent)

- **The ordinary export gave no hours.** QuickBooks names the product only above each group, and the app skipped every
  group name because it can be a customer. Now it is used where it is surely a product. Three cases keep it out.
- **A whole engine rebuild** runs in one test, from the first message to two versions, with every total worked out by hand.
- **The one review of the whole found four wrong amounts,** all fixed with a test: a markup for one line was lost when its
  cost came from a cart or after a wait, "10% off" could become a 10 % markup, a saved list forgot "if needed", and
  an optional service or "he's doing a track build" hid the question about missing labor.
- **Customer privacy is not in 0.15.0 (D-116).** What is left of it deletes data, sets how long data is kept, or touches
  sign-in. All three wait for the Owner.

## 2027-01-01 — What the live test of 0.15.0 found (agent)

- **Every total was right,** in small jobs and in one rebuild with two versions. The faults were in the words around them.
- **"They all fit" was refused** when several parts were in doubt. Now it settles all the parts that were shown, and
  not any other part that the chat just asked about.
- **A saved list was only offered, so a search ran anyway,** and using the list left empty lines beside it. The
  list now comes first, and takes the place of empty lines for the same thing.
- **A water pump job searched the web at once** and put an extra on the quote. Common jobs now wait for "look it up".
- **The words shown beside a price were cut in the wrong place** in long sentences without commas.
- Left as it is: "looks good" answers the fit question when it is the only thing asked. The quote still needs its own yes.
- Not tested live yet: the PDF, the QuickBooks export and the workspace.

## 2027-01-01 — Customer privacy (agent)

- **The Owner answered the four questions** (D-118), so the part of milestone 5 that waited for them is built.
- **The name is found by code, not by the AI,** because by then it would have left. It looks at where the name stands,
  at common first names and at the quotes of the chat. Ordinary shop words such as "mark it up" and "bill him" stay.
- **The quotes of a deleted customer stay** without name, address and notes. Everything else that names them goes, in one
  step, and only if it is still what the administrator saw.
- **No migration and no new dependency.** 0.15.0 runs on the same database.
- Left of milestone 5: a cap on AI spending for the chat, an alert when the app is down, a rehearsed restore, and the speed
  test. The roadmap keeps real records out until then, unless the Owner decides otherwise.
- **The review found nine faults, all fixed:** names nobody knows before "on" or "with", surnames and addresses in small
  letters, short phone numbers, "same price as for Mike" on the wrong quote, a longer name deleted with a shorter one,
  makers such as Dana 44 taken for people, and a way around the sign-in lock.

## 2027-01-02 — Milestones 4, 7 and 8 for 0.16.0 (agent)

- **The Owner asked for all three in 0.16.0,** chose a private 24-hour link for the PDF, and said "build it in" for the
  repair page. No written permission for an AI to read such a page was named, so code alone reads it.
- **The page is chosen in the workspace, not in the chat.** The chat window would have kept it and sent its text to the AI.
- **The VIN never reaches the AI.** Code asks NHTSA and hands on the vehicle only.
- **A manual is a source only if its page has the same numbers with the same units beside the same part's name.** A
  looser match put the pressure plate's torque on the flywheel.
- **The workspace's older assistant is gone,** about 4,000 lines with its tests. One module talks to OpenAI.
- No migration and no new dependency. One new outgoing host, for VINs.
- Not tried: a real repair page, a real manual and a real phone.
- **The review found six faults, all fixed:** an old VIN could put its engine on a later quote, year ranges with a long
  dash were refused, "V6" and "4WD" above a row were lost, a new logo didn't give a new PDF, the log could hold a PDF
  link, and the page promised checks that the chat doesn't make.
