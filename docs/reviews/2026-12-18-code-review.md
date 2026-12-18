# Code review: `main` at `f9beb5e` (v0.7.0)

- **Date:** 2026-12-18
- **Reviewer stance:** read-only and skeptical. Nothing was changed.
- **Audience:** the developer who fixes these findings.

## How to use this file

Findings are grouped by severity. Every finding has an ID. Reference that ID in the fix PR (for example `fix: guard tax words in numbers guard (CR-H1)`). One logical fix per PR (`CLAUDE.md` rule 2).

**What was verified, and how:**
- **Reading.** Every finding comes from reading the code at `f9beb5e`. Line numbers are approximate: confirm them before you edit.
- **Running code.** Python tests could not run in the review container: `uv` 0.11 was installed, and the lockfile needs ≥ 0.13.14 and Python 3.15. Instead, `numbers_guard.py` was run on its own (standard library only) against the strings quoted in CR-H1 and CR-M1. `node --test tests/unit/history.test.mjs` passed 4 of 4.
- **Suspected findings.** These are marked *Suspected*. Each needs a failing test before you fix it.

**Severity scale:**
- **High:** breaks the core invariant, or breaks a main feature in normal use.
- **Medium:** a security weakness, data loss or performance problem that real use will hit.
- **Low:** an edge case, defence in depth or hygiene.
- **Nit:** cosmetic.

## Summary

| Severity | Count | Themes |
|---|---|---|
| High | 3 | The numbers guard misses money phrasing. Research nearly always gets rejected. Governance has drifted from the plan. |
| Medium | 17 | Unbounded request bodies and queries, data-destroying downgrades, an autosave deadlock, XSS hardening, release drift, the token limit is never enforced |
| Low | 26 | Hygiene, edge cases, docs drift |
| Nit | ~20 | Listed at the end |

**The bottom line, bluntly:**
- **The project's headline promise is not delivered in code.** The promise is that the model never produces a number the user acts on. The interim regex guard lets ordinary estimating phrasing through, for example "the estimate comes to 4,500". It also strips torque and voltage specs out of the automotive answers it does block.
- **The research feature has the opposite problem.** Its guard is so strict that it rejects almost every realistic answer, and each rejection still uses up the monthly call quota.
- **Meanwhile the architecture in the plan no longer exists.** About 3,000 lines of custom front end were built on *Proposed* ADRs, and `tools/`, `ingest/` and `jobs/` are still empty packages.

---

## High

### CR-H1: The numbers guard misses common ways of writing money (core invariant)

**Where:** `src/estimator/orchestrator/numbers_guard.py:67-90`, the money word list and the currency-code regex.

**Verified:** each of these passes through unchanged.

| Input | Why it gets through |
|---|---|
| `The estimate comes to 4,500 for the whole job.` / `Estimated: 1,200` / `The bill is 900.` / `Deposit of 500 required.` / `Ballpark: 4500` | The domain words (estimate, bill, deposit, ballpark) aren't price words |
| `VAT 250 on top.` / `GST 45.50 applies. HST 13%.` | No tax words |
| `Labor is 95/hr.` / `Labour: 6 hours at 85 per hour, so 510 all in.` | No rate words |
| `USD1200`, `1200USD` | No `\b` between the code and the digits |
| `about 3.2k for parts` | `k` suffix |
| `The job costs\n\n4,500.` | The money word is in the *previous* block |
| `**Price**\n\n- Pads 120\n- Rotors 240` | A bold label with no colon |

**Failure scenario:** before M5 there is no engine output to match against, so the guard is the only control. The model writes "The estimate comes to 4,500" and the customer gets quoted that number.

**Fix:**
1. Add these words: `estimates?|estimated|bill(ed|s)?|deposits?|labou?r|hourly|per hour|/hr|vat|gst|hst|pst|ballpark|retainer|allowance|contingency|overhead|profit`.
2. Match ISO codes glued to digits: `(?<![A-Za-z])(USD|EUR|…)(?=\s?\d)` and `\d\s?(USD|…)(?![A-Za-z])`.
3. Treat `\d+(\.\d+)?\s?[kK]\b` as money.
4. Carry money context from a block that ends with a money word (not only a colon), and from bold or emphasised labels.
5. Add a **golden corpus test file** (`tests/unit/orchestrator/fixtures/guard_corpus.yaml`) with these strings and the expected output. Treat every new bypass found later as a corpus addition.
6. Record any phrasing the Owner accepts as a gap in ADR-0022. Right now its gap list is stale.

### CR-H2: The research path rejects nearly every realistic answer and still uses up quota

**Where:** `src/estimator/workspace/suggest.py:140-181`, `automotive.md`, `orchestrator/llm.py:147-151`, `workspace/assistant.py:97`.

**(a) Verified.** The whole response is discarded, with a 502 "No usable research returned", when *any* character in `answer`, `questions`, an item `description` or an edit `target`/`replacement` is `isnumeric()`, or matches `NUMBER_WORD`. `NUMBER_WORD` includes `one`, `half`, `quarter` and `pair`. In an automotive shop the normal vocabulary trips it: `LS3`, `T56`, `5W-30`, `E85`, `Stage 2`, `quarter panel`, `half shaft`, `one-piece`.
- `automotive.md` makes it worse. It tells the model to "identify the outgoing component", which means naming a part number.
- An edit target can never contain a part number, so "replace the T56" is impossible.
- The `attempt` event is written *before* the call, so every rejection counts against `monthly_calls`.

**(b) Suspected, high likelihood.**
- `AnthropicClient.stream` yields every `text_stream` chunk, including the preamble written before server-side `web_search` ("I'll search for…"). `research()` concatenates the text and calls `json.loads` on it, which fails, and the user gets a 502.
- `stop_reason == "pause_turn"` (server tools) is treated as a failure, not resumed.

**Fix:**
- Parse JSON from the last text block only. Better: force a tool call or use structured output, so the reply is valid JSON by construction.
- Replace the reject-on-any-digit rule with the money and quantity scrubber: currency, `x hours`, `qty`, and measure patterns. Allow alphanumeric identifiers.
- Reconcile `automotive.md` with `SYSTEM`.
- Charge the attempt only on success, or refund it on 502.
- Handle `pause_turn` by continuing the turn.
- Add a test with a realistic recorded research reply that contains part codes.

### CR-H3: The code no longer matches the plan, and the docs pretend it does

This is a governance finding, not a code bug, and it is the one the Owner should care about most.

**Where the code contradicts the plan:**

| Plan says (§1.2, §5, §7, Accepted ADRs) | Code does |
|---|---|
| "No custom web front end. The UI is Open WebUI." (ADR-0007, *Accepted*) | `workspace/static/` is about 2,600 lines of custom JS plus its own login |
| "No third-party integrations beyond the model provider." | `workspace/openai_client.py` adds a second provider and web research |
| §7.4 tools, the §7.5 engine with provenance and property tests, §7.7 `estimator.ingest`, the CLI (`estimator ingest/review/eval/stats`) | `tools/` is 4 lines, `ingest/` and `jobs/` are 1 line each, and there is no CLI entry point. The engine is `preview.py` (`ENGINE_VERSION = "manual-1"`) plus `comparison.py`, with 6 + 1 tests and no provenance |
| An Accepted ADR changes only through a superseding ADR (ADR README) | ADR-0032, 0033 and 0034 are *Proposed*, yet the product is built on them. ADR-0007 was never superseded |
| `CLAUDE.md` repo map | Does not mention `src/estimator/workspace/`, now the largest package |

**`docs/HANDOFF.md` contradicts itself:**
- The header bullets say 0.7.0. §1 to §2 still say "Current milestone: M3", "295 tests at 100 % coverage" and "evals.yml only reserves the triggers until M6".
- They also describe a Dockerfile CA workaround that the Dockerfile now handles itself.
- ADR-0027:28 also claims evals only prints a notice. `evals.yml` actually runs an offline replay.

**Fix:**
1. Write ADR-0035 *"Custom workspace alongside Open WebUI"*, superseding ADR-0007 in part. Have the Owner accept 0032 to 0034, or reject them.
2. Update the §1.2 non-goals and the §5 and `CLAUDE.md` repo maps.
3. Rewrite `HANDOFF.md` from scratch. Delete the M1 to M3 history from it; it already lives in `audit-log.md`.
4. Either delete the empty `tools/`, `ingest/` and `jobs/` packages, or put an issue link in each `__init__.py` docstring.

---

## Medium

### CR-M1: The numbers guard strips safety-relevant technical specs (false positives)

**Where:** `numbers_guard.py`. `pounds?` is in the currency list, and `rate`, `charge`, `pay` and `amount` taint the whole block.

**Verified:** each of these gets numbers removed:
- `Torque the caliper bolts to 80 foot-pounds.`
- `Tire weighs 25 pounds.`
- `Charge the battery to 12.6 V`
- `Fuel pressure 58 psi; flow rate 1.5 L/min`
- `Pay attention: torque the 4 lug nuts to 100 ft-lb`
- `about 5 ml`
- `As quoted in the manual, gap is 0.044 in.`

**Why it matters:** a shop assistant that hides torque specs is a safety problem, not an inconvenience.

**Fix:** never treat a number as money when a unit follows it (`ft-?lbs?|foot-pounds?|lbs?|psi|v|volts?|mm|in|ml|l/min|nm|°[cf]?|rpm|kpa|bar`). Restrict the weak words (`rate`, `charge`, `pay`, `amount`, `quote`) to a window of about 3 tokens around a number. Add these strings to the corpus from CR-H1, with the expected output *unchanged*.

### CR-M2: Unbounded request bodies are read before authentication

**Where:** `workspace/routes.py:78` (router-level `Depends(session)`), `api/chat_completions.py`; there is no size middleware.

**Problem:** FastAPI parses the full JSON body before it resolves dependencies.

**Failure scenario:** an unauthenticated `POST /workspace/api/pairs` with a 2 GB body runs the single worker out of memory, and the docs require a single worker.

**Fix:** add ASGI middleware that rejects bodies by `Content-Length` and by streamed byte count. Use about 15 MB for `/workspace/api/*` and about 1 MB for `/v1/*`. Do this in addition to the gateway limit.

### CR-M3: `max_input_tokens` is validated and then ignored

**Where:** `orchestrator/profiles.py:50`. No reader in `orchestrator/chat.py` or `api/chat_completions.py`.

**Problem:** a 300-turn Open WebUI history is billed in full. Alternatively, the provider returns 400, which is reported as a generic 502.

**Fix:** trim the oldest turns to the budget, or return 400 `context_length_exceeded`. Add a test.

### CR-M4: Migration downgrades silently destroy data

**Where:**
- 0002 drops everything.
- 0003 drops `reconciliations`.
- 0005 drops `assistant_events`.
- 0006 drops `customers`, `vehicles` and `build`.
- 0007 drops `decision` and `approved_chain`.

**Problem:** 0008 does this correctly: it locks, refuses if there is data, and says "restore a backup". The others don't.

**Failure scenario:** a rollback runs `downgrade -1` twice and loses every approval decision, with no warning.

**Fix:** apply 0008's guard to every downgrade that drops data, or have the Owner accept the data loss in an ADR. `CLAUDE.md` already requires one of the two.

### CR-M5: Autosave failure deadlocks navigation and logout

**Where:** `workspace/static/app.js:156-193` (`persist` and `flush`), `:866`, `:874`, `:1053`.

**Problem:** New, Open and Logout all `await flush()`, which retries until it succeeds.

**Failure scenario:**
- A 409 (another tab exported and bumped `generation`) traps the user.
- So does a 422 (a field such as `1/2`).
- A reload then shows a prompt and the edits are lost.

**Fix:** on a 409, stop autosaving and offer *Reload* or *Save as copy*. Let navigation continue after an explicit discard. Logout never waits on `flush`.

### CR-M6: No security headers. `money()` output goes into `innerHTML` unescaped

**Where:**
- `app.js:13-14` (`money`) and `:352`.
- The same pattern in `history.js:20-24, 79-80, 139, 148`, `assembly.js:64, 223` and `revisions.js:126`.
- No CSP, `nosniff`, `frame-ancestors` or `Referrer-Policy` anywhere in `src/`.

**Verified:** typing `<img src=x onerror=alert(1)>` into the hourly-rate field runs script, through `draw()` on every keystroke. Today this is self-XSS only. Server values are safe only because the server happens to validate them as Decimal.

**Fix:**
- `money()` should validate against `/^-?\d+(\.\d+)?$/` and return `—` otherwise, and its output should be escaped.
- Add a header middleware for `/workspace`: `Content-Security-Policy: default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'` plus `X-Content-Type-Options: nosniff`. There are no inline handlers today, so the CSP should work as is.

### CR-M7: Full-table work on the event loop for every assistant turn

**Where:**
- `references.lookup` (`references.py:47-62`) lowercases every page of every PDF in Python, 3 times per `discuss`. A blank query returns the first 40 pages of everything.
- `history.records()` (`history.py:272-292`) loads every approved review JSON, with no limit.
- `suggest.resolve()` loads the entire catalogue on every call.

**Problem:** with about 100 references, roughly 200 MB of string work blocks the loop, including login.

**Fix:**
- Store references as a `reference_pages` table with `tsvector` or `pg_trgm` and `LIMIT`.
- Pre-filter records in SQL, or run `rank` in the threadpool.
- Look up catalogue codes with `= ANY(:codes)` on expression indexes.

### CR-M8: A wrongly paired invoice can never be paired correctly

**Where:** `history.py:160-176`, `models.py:151-155`. `estimate_hash`, `invoice_hash` and `invoice_ref` are globally unique. Rejected rows stay, and there is no void action.

**Fix:** make the unique indexes partial (`WHERE decision <> 'rejected'`), or add an admin *void pair* action. This touches data deletion, so it needs an ADR and the Owner's sign-off.

### CR-M9: Lost update between `PUT /settings` and `/remember`

**Where:** `routes.py:132-152` vs `599-611`.

**Problem:** `/remember` locks `Shop FOR UPDATE`. `update_settings` reads without a lock and then calls `merge()`. A stale admin form silently deletes the owner's saved rule.

**Fix:** use `with_for_update=True`, plus a `generation` column and a 409 for a stale form.

### CR-M10: *Suspected:* `LOG_LEVEL=DEBUG` sends full prompts to stdout

**Where:** `observability/logging.py:65-67`.

**Problem:** the root level applies to every library. The Anthropic SDK logs `Request options` (including `messages`) at DEBUG. That breaks "never log prompt bodies".

**Fix:** pin the `anthropic`, `httpx`, `httpcore` and `openai` loggers at INFO or higher whatever `LOG_LEVEL` is. Add a test that asserts it.

### CR-M11: The next release breaks the first-start install

**Where:** `compose.first-start.yaml:24,37`, `tests/unit/test_pilot.py:37`, `docs/pilot.md:24`. All hard-code `0.7.0`. `release-please-config.json` `extra-files` updates only `uv.lock`.

**Problem:** after v0.8.0, `scripts/prebuilt.sh --first-start` exits silently at line 16 (`set -eu` plus a grep count of 0).

**Fix:** add the files to `extra-files` with `x-release-please-version` markers. Make the test assert that the version equals `pyproject.toml`'s.

### CR-M12: The pinned dependencies have no bump mechanism in this repository

**Where:** `Dockerfile:3` says "Renovate bumps them". Renovate exists only in the deploy repo.

**Problem:** there is no `renovate.json` or `dependabot.yml` here, so these never get bump PRs:
- the base images
- the compose images
- the action SHAs
- the pre-commit revs
- `uv.lock`

**Why it matters:** SHA pinning without a bump bot means you are slowly accumulating CVEs.

**Fix:** add Renovate (docker, github-actions, pre-commit, pep621/uv) with digest pinning and a weekly schedule. Alternatively, correct the comment and document a manual cadence.

### CR-M13: `.env.example` is missing variables

**Missing:**
- `ESTIMATOR_OPENAI_KEY` and `ESTIMATOR_OPENAI_MODEL` (`settings.py:111-112`)
- `ANTHROPIC_API_KEY_EVALS` (`evals/run.py`)
- `PILOT_*`, documented only in `docs/pilot.md`

**Fix:** add them, plus a unit test that compares the `Settings` fields and `os.getenv` names in `src/` and `evals/` against the keys in `.env.example`.

### CR-M14: Every autosave refetches every estimate ever saved

**Where:** `app.js:182, 698` → `GET /estimates` (`routes.py:340-349`). There is no `LIMIT`, and no sequence guard on the responses.

**Fix:** paginate on the server with server-side search. Refresh the list only when id, customer or vehicle changes. Drop out-of-order responses.

### CR-M15: The front end is effectively untested and unlinted

**Where:** about 2,600 lines of JS, 4 tests (`tests/unit/history.test.mjs`), no ESLint, no coverage. `ci.yml:68` uses the runner's unpinned Node.

**Fix:**
- Add `actions/setup-node` pinned by SHA, plus `.nvmrc`.
- Add ESLint with `eslint-plugin-no-unsanitized`.
- Run `node --test --experimental-test-coverage` with a floor.
- Move `esc`, `money` and `cents` into a pure module with tests. Test `persist`/`flush` and the `requestSeq` guards.

### CR-M16: The provider stream isn't closed on disconnect, and `llm_calls` writes can be lost

**Where:** `api/chat_completions.py:135, 321-327, 360-363`.

**Problem:**
- The `deltas`/`events` generators are never `aclose()`d, so the provider keeps generating, and billing, until garbage collection.
- `asyncio.shield(run.record())` inside a cancelled anyio scope raises at once, and the task it creates is left without a reference.

**Fix:** call `aclose()` in `finally`. Run `record()` under `anyio.CancelScope(shield=True)`, or hold strong references in a set of background tasks.

### CR-M17: Login has no throttling, and body-less POSTs are open to same-site CSRF

**Where:** `routes.py:81-110`.

**Problem:**
- Login has no limit on attempts.
- `SameSite=Strict` ignores ports, so Open WebUI on `:3000` and the API on `:8000` count as the same site.
- `POST /assistant/test` is a paid call, and `/history-check` and `/logout` need no body, so a page on a sibling port can trigger all three with the admin cookie.

**Fix:** add per-IP backoff in process (there is one worker). Require a custom header (`X-Requested-With`), or check `Origin`, on every state-changing route.

---

## Low

| ID | Where | Problem | Fix |
|---|---|---|---|
| CR-L1 | `observability/llm_calls.py:79` | The recorder catches only `SQLAlchemyError` and `OSError`, so a serialisation or timeout error turns a successful answer into a 500, or masks a `ProviderError` | Catch `Exception` and log only the type |
| CR-L2 | `api/health.py:53`, `db/migrate.py:62` | Unauthenticated `/readyz` exposes schema revisions. Checks have no timeout (pool checkout can block for 30 s) | Return reason codes only, and wrap checks in `asyncio.timeout` |
| CR-L3 | `settings.py:137` | Key-distinctness is checked only when a workspace password is set, so `ESTIMATOR_API_KEY == ANTHROPIC_API_KEY` is allowed | Always check the keys are pairwise distinct |
| CR-L4 | `db/migrate.py:125` | The runtime role can `UPDATE`/`DELETE` the "append-only" `estimate_exports` and `llm_calls` | Revoke `UPDATE`/`DELETE` on those tables |
| CR-L5 | migration `0003:24-27`, `models.py:141` | A composite FK with MATCH SIMPLE allows `estimate_id` set while `revision` is NULL | `CHECK ((estimate_id IS NULL) = (revision IS NULL))` |
| CR-L6 | `engine/comparison.py:17-21` | `delivered` has no NUMERIC(12,2) bound and returns `str` | Reuse `_money`, return `Decimal` |
| CR-L7 | `engine/preview.py:54-57` | `unit_cost` without a markup, and `hours_confirmed` on non-labour lines, are silently ignored | Reject them with a validation error |
| CR-L8 | `workspace/extract.py:30-35`, `Record` validators | `\u0000` in text makes jsonb throw a DataError (500). It is stripped only on the technical-PDF path | Strip control characters in shared validation |
| CR-L9 | `routes.py:705-707` | The privacy guard is a whole-field substring match. A multi-line address leaks line by line, and the customer "Al" blocks "aluminium" | Match per line and per token on word boundaries |
| CR-L10 | `build.py:213`, `routes.py:252, 477` | *Suspected:* `extra="forbid"` re-validation of stored snapshots will 500 on old jobs after any field rename | Lenient legacy validation, or snapshot migrations |
| CR-L11 | `pdf.py:64-86` | *Suspected:* tall `contact`/`address` content raises reportlab `LayoutError` | Cap the lines, or move them out of the Table |
| CR-L12 | `orchestrator/llm.py:149-154` | "Sources" lists every search-result URL, not what was cited | Use the text-block `citations` |
| CR-L13 | `suggest.py:443` | Research stores `{"research": True}` in `llm_calls.request`, so there is no record of what left the box | Store the system hash plus the user content |
| CR-L14 | `routes.py` (`approval_review`, `hour_units`, `decide`, `confirm_hours`) | `db.get(Reconciliation)` loads two PDF blobs (up to 10 MB) to read JSON | `defer()` the blob columns |
| CR-L15 | path and query ints in `routes.py` | Values over bigint cause a 500 | `Path(le=2**63-1)` / `Query(le=…)` |
| CR-L16 | `app.js:13-14` | `money("-1234.50")` gives `$-1,234.50`, and `money("1234")` gives `$1234` (no thousands separator) | Format the sign first, and group the integer part regardless of decimals |
| CR-L17 | `revisions.js:24-31`, `history.test.mjs:52` | *Suspected:* "replace" keeps the old `expected_code`/`reference`, so every replacement is flagged as a fitment conflict and blocks export | Clear the fitment fields, or document why they are kept |
| CR-L18 | `engine/preview.py:23`, `history.js:347` | Negative money is rejected, so discount and core-credit lines can't be imported and the subtotal check can never pass | **An Owner domain question (plan §13)**: don't invent the answer |
| CR-L19 | `index.html:208`, `#issues`, `#toast` | Accessibility problems: the dialog has no `aria-labelledby`; the live region updates on every keystroke; `role="alert"` is used for "Draft saved"; the menu has no `aria-expanded` | Fix each |
| CR-L20 | `scripts/prebuilt.sh`, `scripts/pilot-init.sh:6` | Each check exits with no message | `|| { echo "…" >&2; exit 1; }` |
| CR-L21 | `ci.yml:21`, `evals.yml` | CI uses Python `3.15` (floating patch) while the image pins 3.15.3. CI uses pgvector/glibc while the pilot uses `postgres:18-alpine`/musl | Pin the patch version, and test against the pilot's image |
| CR-L22 | `compose.pilot.yaml` | `api` stays on the internet-facing `gateway` network when `ESTIMATOR_LOCAL_ONLY=true`. No log rotation | Use an internal network for local-only, and add `logging: max-size` |
| CR-L23 | `review.yml:132` | *Suspected:* `--append-system-prompt-file .claude/agents/pr-reviewer.md` is read from the PR-head checkout. A PR can rewrite its own reviewer's instructions unless the action restores `.claude/` | Check out the reviewer prompt from the base SHA into a separate path |
| CR-L24 | `evals/run.py:196` | `recorder.calls[-1]` raises IndexError, or reports a stale latency, when no call was recorded | Compare the call count before and after |
| CR-L25 | `models.py:78` | The comment promises an `llm_calls → estimates` FK in "an expand migration". None of 0002 to 0008 adds it | Add the FK, or delete the comment |
| CR-L26 | `api/middleware.py:104-118` | Streaming responses are logged as 200, with a duration measured when the headers go out | Log on stream completion |

## Nits

1. **`esc` doesn't escape `'`.** `app.js:7-12`. It is safe only because every attribute uses double quotes.
2. **`renderTurn` trusts server-side `https` filtering.** `assistant.js:39`. Check `startsWith("https://")` on the client too.
3. **`exportPdf` guesses the next `revision`/`generation` client-side.** `app.js:802`. Read them from the response instead.
4. **Page sizes are hard-coded on the client.** `history.js:97` uses `25` and `assembly.js:251` uses `40`. Return `has_more` from the server.
5. **`Number(q) > 0` accepts `0x10`, `1e3` and `Infinity`.** `history.js:354`. Use the regex from `assembly.js:191`.
6. **`code: p.sku || p.name` puts the product name in the part-number field.** `assembly.js:38`.
7. **The PDF prints `Sales tax (6.0000%)`.** `pdf.py:125`. Normalise the Decimal.
8. **`automotive.md` is re-read with sync I/O on every call.** `suggest.py:104`. Load it once.
9. **`history.read` doesn't catch `OSError` from fork.** `history.py:91`.
10. **`IDENTIFIER` treats any `@` as an email address.** `suggest.py:293`. For example, "boost @ 3000rpm" is blocked.
11. **`normalize` drops all non-ASCII letters.** `catalogue.py:27`.
12. **`labour()` takes its labels from whichever job comes last.** `build.py:115`. The output depends on ordering.
13. **The inventory diff ignores changes to `lookup` normalisation.** `routes.py:170`.
14. **`/start` hides `guidance` from non-admins, but `/assistant` returns it.** `routes.py:127` vs `621`.
15. **Streamed chunks have no `role: assistant` on an empty answer.** `chat_completions.py:249-294`. The intermediate chunks also lack `usage: null` when `include_usage` is set.
16. **`*.yml` profiles are silently ignored.** `profiles.py:129`.
17. **`ProfileRegistry` is a frozen dataclass wrapping a mutable dict.** Use `MappingProxyType`.
18. **Every `llm_calls` row stores the full system prompt.** Store `profile_hash` and deduplicate.
19. **`review.yml:169` only looks for its comment in the first 100.** Long PRs get duplicate review comments.
20. **The amd64 CI image is built but never started.** Only the arm64 build is smoke-tested.

## Checked and found sound

- **Auth:** `hmac.compare_digest` with an empty-token guard. The cookie is `HttpOnly` and `SameSite=Strict`.
- **Money:**
  - Python money is `Decimal` end to end. Unit prices are quantised before amounts. The rounding matches `docs/data-model.md`.
  - No price from the model reaches a line. `resolve()` prices only from the catalogue.
  - The JS has no float math on money. Subtotal checks use `BigInt` cents.
- **Streaming guard:** chunked `feed()` gives the same result as `scrub()` in randomized chunking tests.
- **PDF parsing:** a sandboxed subprocess (`-I`, empty env, RLIMIT_AS, a CPU limit, a timeout).
- **Workflows:**
  - `permissions: {}` at the top level.
  - No `pull_request_target`.
  - No `github.event.*` interpolated into `run:`.
  - Actions pinned by SHA.
  - `persist-credentials: false`.
- **Containers:** they run as uid 10001. Ports bind to `127.0.0.1`. Secrets fail fast with `:?`. `.dockerignore` is an allowlist.
- **Runtime role grants:** the role is quoted, and the code refuses superusers and owner membership.

## Suggested fix order

1. **Core invariant and its tests:** CR-H1 and CR-M1, as one PR with the corpus.
2. **Research:** CR-H2, then CR-L12 and CR-L13 together.
3. **Body limits, headers and CSRF:** CR-M2, CR-M6 and CR-M17, as separate PRs.
4. **Migration downgrade guards:** CR-M4. Get the Owner's decision first.
5. **Release drift:** CR-M11, then CR-M12 and CR-M13.
6. **Autosave and performance:** CR-M5, CR-M14 and CR-M7.
7. **Governance clean-up:** CR-H3. Owner input is needed. Can run in parallel.
8. **Lows and nits:** batched by file.
