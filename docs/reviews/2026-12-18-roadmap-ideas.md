# Roadmap review and ideas

- **Date:** 2026-12-18
- **Input:** `docs/DEVELOPER_PLAN.md` §10 (including the D-059 reorder), `docs/chat-plan.md` (0.7.1 and 0.8.0), `docs/HANDOFF.md`, `docs/workspace.md`, and the code at `f9beb5e`.
- **Companion:** the bug list in [`2026-12-18-code-review.md`](2026-12-18-code-review.md). Its IDs are cited below as `CR-…`.

None of this is decided. Anything that adds a service, a provider or a dependency, or that touches auth or data deletion, needs an ADR and the Owner's sign-off (`CLAUDE.md`). Ideas that need the Owner to define business taxonomy are flagged **[Owner]** and say only *what to ask*, not the answer.

---

## Part 1: What's wrong with the roadmap itself

1. **There are two roadmaps, and they disagree.**
   - Plan §10 still lists M3 to M7, with Definitions of Done such as "estimator eval runs in CI" and "end-to-end estimate shows provenance for every line".
   - `chat-plan.md` lists 0.7.1 (a browser wizard) and 0.8.0 (supplier research and evaluation).
   - The D-059 paragraph says "milestone numbers remain historical references". So which DoD gates 1.0.0?
   - **Fix:** retire M4 to M7. Replace them with a version-based roadmap whose Definition of Done is measurable, and map every old DoD item onto it, or explicitly drop it.
2. **Features are outrunning validation.** Every handoff bullet ends with "live provider evaluation … remain open", and the same goes for "real-world quoting time unmeasured" and "production validation remain open". Seven feature releases have shipped and the M3 deploy DoD is still not met. Nobody has timed a real quote.
   - **Recommendation:** freeze features after 0.7.1 until the private pilot (D-059 step 4) has produced one number: *minutes to an exported quote, versus the manual baseline*.
3. **0.8.0 adds supplier research while the current research path is broken.** CR-H2 shows the research guard rejects realistic answers. Building supplier comparison on top multiplies the problem. **Fix CR-H2 first, and measure the research acceptance rate** before you widen it.
4. **The evaluation story is backwards.** ADR-0014 says evals *gate* model and prompt changes. Today `evals.yml` is an offline replay with no live key and no thresholds recorded in an ADR, and the guard firing rate is not measured. Ship the eval gate *before* 0.8.0 changes prompts.
5. **The core invariant has no end state.** Plan §7.4 says the guard keeps only amounts that match engine output. The chat path still uses the interim "strip all money" guard (D-037), and nothing schedules the switch. The workspace sidesteps this by never letting the model price anything, which is good. But Open WebUI chat is still open. **Decide:** either retire the Open WebUI estimating chat, or schedule the engine-matching guard.

---

## Part 2: Ideas

Each idea is tagged:
- **Value:** H, M or L
- **Effort:** S (≤ 1 day), M (≤ 1 week) or L (longer)
- **Needs:** ADR, Owner, or nothing

### A. The numbers invariant, made provable

| # | Idea | Value | Effort | Needs |
|---|---|---|---|---|
| A1 | **Guard corpus as a first-class artifact.** A YAML corpus of about 300 adversarial strings (both bypasses and false positives) with expected outputs. It runs in unit tests and in evals. Every production guard event that a human flags becomes a new case. | H | S | — |
| A2 | **Property-based fuzz of the guard.** Hypothesis generates `<money word> <filler> <number format>` combinations: thousands separators, `k`, ISO glued to digits, Unicode digits, spelled-out numbers. Assert that every one is stripped. | H | S | — |
| A3 | **Typed answer rendering instead of regex scrubbing.** The model returns structured blocks (`prose`, `line_ref(id)`, `total_ref`). Code renders every number from engine IDs, so the guard becomes a backstop, not the main control. | H | L | ADR |
| A4 | **Guard telemetry.** Count events per profile and pattern in `llm_calls` (not the content), and add an `estimator stats guard` report. The plan's target is 0. Measure it. | M | S | — |
| A5 | **Unit-aware number classifier** shared by the chat guard and the research guard (CR-H2). One module that labels each number as `money`, `quantity`, `spec` (torque/psi/V), `identifier` (LS3/T56) or `year`. It ends the duplicated, inconsistent regex lists. | H | M | — |
| A6 | **Owner answer for the Unicode-numeric question,** which has been open since M3. Default to stripping in money context. "m²" is not an automotive concern. | L | S | Owner |

### B. The estimating engine (bringing back plan §7.5)

| # | Idea | Value | Effort | Needs |
|---|---|---|---|---|
| B1 | **Provenance on every line.** `source: catalogue(sku, imported_at) / history(pair_ids, n, median, p25-p75) / manual(user, ts)` stored with the line and printed in an internal (not customer) appendix to the PDF. | H | M | — |
| B2 | **The plan's Hypothesis properties, for real:** order independence, add-then-remove gives the identity, total = Σ lines + tax, rounding idempotence. Today there are 6 example tests. | H | S | — |
| B3 | **`get_price_stats` from approved pairs.** Median and IQR of the *invoiced* unit price per SKU/labour code, with outlier removal and `MIN_SAMPLES` → "needs manual price". All the data is already there after ADR-0034. | H | M | — |
| B4 | **Labour-hours model from approved pairs.** For each task, quoted hours vs invoiced hours. Show "you under-quote brake jobs by 0.6 h on average". This is probably the most valuable insight the app can produce. | H | M | — |
| B5 | **Engine versioning that is actually used.** Store `engine_version` on every export revision. When the engine changes, re-price old drafts in a *diff view* ("v manual-1: $X → v2: $Y"). Never silently. | M | S | — |
| B6 | **Discounts, core charges and credits.** **[Owner]** Ask: are negative lines allowed, and how do they interact with tax (CR-L18)? Without an answer, real invoices with core credits can never reconcile. | H | S | Owner |
| B7 | **Shop supplies and environmental fees** as percentage-of-labour rules with caps, computed by the engine. **[Owner]** Ask for the rule. | M | S | Owner |
| B8 | **Multi-rate tax** (parts taxed, labour not, or the reverse, depending on jurisdiction). Make it configuration, not code. | M | M | ADR |

### C. Workspace UX: where the time savings actually come from

| # | Idea | Value | Effort | Needs |
|---|---|---|---|---|
| C1 | **Instrument time-to-quote before anything else.** Store timestamps for draft created, first line added and exported, plus the edit count, all locally. Show a private dashboard. This is the pilot metric D-059 asks for, and it costs almost nothing. | H | S | — |
| C2 | **Keyboard-first line entry.** `/` focuses part search, Enter adds, `Ctrl+D` duplicates a line, `Alt+↑/↓` reorders. Estimators type; they don't mouse. | H | S | — |
| C3 | **Job templates from approved pairs:** "Front brake pads and rotors, 2015–2019 platform" → one click loads the lines, editable. This builds on the existing repeat-job assembly. | H | M | — |
| C4 | **Good / Better / Best options** on one quote (OEM vs aftermarket vs performance) with the customer choosing. The engine computes each option independently. | H | M | ADR |
| C5 | **Proper conflict handling** (fixes CR-M5): optimistic locking UI with a three-way merge view ("server changed qty to 2, you changed price"). | M | M | — |
| C6 | **Offline-tolerant drafts.** IndexedDB queue for edits while the shop Wi-Fi drops; replay on reconnect with the generation check. | M | M | — |
| C7 | **Mobile and tablet layout** for walk-around estimates at the vehicle. The CSS is already custom, so this is cheap to add now and expensive later. | M | M | — |
| C8 | **Photo attachments on a draft** (damage, part tags), stored locally and kept out of model input unless explicitly sent. | M | M | ADR (storage, backup scope) |
| C9 | **VIN decode** to fill year, make, model and engine. It needs a decision on the data source. NHTSA vPIC is free, but it is an external call. | H | S | ADR, Owner |
| C10 | **"What changed since last export" banner** on every draft. `since_export` already exists in `build.py`, so surface it. | M | S | — |
| C11 | **Customer-facing PDF variants:** itemised, summary-only and parts-hidden, all from the same frozen revision. | M | S | — |
| C12 | **Search across all estimates** (customer, vehicle, part, free text) with Postgres FTS, which also replaces the full-list refetch (CR-M14). | M | S | — |

### D. History, reconciliation and learning

| # | Idea | Value | Effort | Needs |
|---|---|---|---|---|
| D1 | **Quote-vs-invoice variance report** across all approved pairs: by category, by labour task and by month. Shows where estimates are systematically wrong. | H | M | — |
| D2 | **Missed-work detector, measured.** For every approved pair, flag lines on the invoice that were absent from the estimate, then rank the most-missed items by vehicle platform. Show them as checklist prompts on new drafts. This partly exists, so add recall and precision numbers. | H | M | — |
| D3 | **Bulk import wizard** with a dry run: parse N PDFs, show a table of pass/fail validator results, approve in batches. Pairing one at a time won't scale past the pilot. | H | M | — |
| D4 | **Void or re-pair action** (CR-M8), with an audit trail. | M | S | ADR, Owner |
| D5 | **Staleness weighting:** down-weight pairs older than N months in price and hour statistics. Parts prices drift. | M | S | — |
| D6 | **Duplicate-job detection on import** (same vehicle and date range, similar lines) to stop the same job being counted twice. | M | S | — |
| D7 | **Explainability panel:** "this suggestion came from jobs #0412, #0533 and #0610 (approved)". Clicking opens the frozen revision. It builds trust faster than any accuracy number. | H | S | — |

### E. Research and suppliers (0.8.0), redesigned

| # | Idea | Value | Effort | Needs |
|---|---|---|---|---|
| E1 | **Fix CR-H2 first.** Then add a research acceptance-rate metric (accepted proposals / calls). If it is under ~50 %, don't ship 0.8.0. | H | S | — |
| E2 | **Supplier adapters behind one interface:** CSV price-file import first (zero network, zero ToS risk), live APIs later. Most suppliers send price files anyway. | H | M | ADR |
| E3 | **Price freshness on every catalogue line** ("price from file dated …, 47 days old"), and a warning beyond a threshold. | M | S | — |
| E4 | **Research cache keyed by (vehicle, part, question),** with a TTL. It saves quota and makes results reproducible for evals. | M | S | — |
| E5 | **A research budget per draft, not only per month,** so one runaway job can't burn the month's quota. | M | S | — |
| E6 | **Record exactly what left the box** (CR-L13), and show a "sent to provider" preview the owner can expand. This is a data-boundary audit for the privacy story. | H | S | — |
| E7 | **Citation verification:** fetch each cited URL's title from the provider's citation metadata, and drop sources that weren't cited (CR-L12). | M | S | — |

### F. The browser setup wizard (0.7.1)

| # | Idea | Value | Effort | Needs |
|---|---|---|---|---|
| F1 | **Make the setup code single-use, expiring, and printed only to container logs.** Compare it in constant time. Lock setup once it completes. Test two concurrent setups, as the plan says, and also replay after a restart. | H | S | — |
| F2 | **Use argon2id for the new password hashes** (needs a dependency and an ADR). Check what the current workspace uses, and migrate on the next login. | H | S | ADR |
| F3 | **Encrypt provider keys at rest** with a key derived from a host-supplied secret, so they are never stored in plain text in Postgres. | H | M | ADR |
| F4 | **The wizard's last step runs a self-test:** DB ready, a synthetic draft and export, a backup directory that is writable, the provider key valid (optional), plus a "download recovery kit" (restore instructions and a key fingerprint). | H | M | — |
| F5 | **Login rate limiting and lockout** (CR-M17). Do this in the same release, because the wizard creates the first passwords. | H | S | — |
| F6 | **Optional TOTP for the admin account.** | M | M | ADR |

### G. Operations and reliability

| # | Idea | Value | Effort | Needs |
|---|---|---|---|---|
| G1 | **A scheduled restore drill.** A monthly job restores the latest dump into a throwaway container, runs `/readyz` and checks the export checksums, then reports the result. M7 requires a restore within the last 30 days, so automate that. | H | M | — |
| G2 | **Renovate in this repository** (CR-M12), with grouped weekly PRs and automerge off. | H | S | — |
| G3 | **A `/metrics` endpoint (Prometheus text) on an internal port only:** request latency, guard events, provider errors, quota used. No external stack is needed to read it. | M | S | ADR (plan says no external observability) |
| G4 | **`llm_calls` retention job.** **[Owner]** Ask for the retention period, open since M3. Default to purge or redact after N days, with a monthly aggregate table kept. | H | S | Owner |
| G5 | **Log rotation and disk-space alarms** in the compose files (CR-L22). A single-host box dies of a full disk, not of load. | M | S | — |
| G6 | **A safer downgrade policy** (CR-M4). Plus a `migrate --plan` dry run that prints what each downgrade would drop. | H | S | Owner |
| G7 | **Load test from M7, done cheaply.** A Locust or `k6` script for 5 concurrent drafts plus 2 chats against the single worker. It would have found CR-M7. | M | S | — |
| G8 | **Per-route timing budget in CI.** A pytest that fails if `/discuss` with 100 synthetic references takes more than N ms. | M | S | — |

### H. Developer experience and process

| # | Idea | Value | Effort | Needs |
|---|---|---|---|---|
| H1 | **Rewrite `HANDOFF.md` to one page** (CR-H3): current version, what is broken, the next three actions, what is waiting on the Owner. History goes to the audit log. Today a new session has to read 170 lines of M1-era stack instructions. | H | S | — |
| H2 | **A devcontainer or `mise`/`.tool-versions`** that pins uv ≥ 0.13.14 and Python 3.15. Every reviewer in this pass failed to run the tests because the toolchain wasn't installable as documented. | H | S | — |
| H3 | **JS toolchain** (CR-M15): pinned Node, ESLint with `no-unsanitized`, `node --test` coverage with a floor. Optionally, type-check the JS through JSDoc with `tsc --checkJs`, without a build step. | H | S | ADR (dev deps) |
| H4 | **Playwright smoke test in CI** with synthetic data: log in, create a draft, add lines, export the PDF, check the checksum. The audit log says this is done by hand "in Chromium" every release, so automate it. | H | M | — |
| H5 | **Contract test for `.env.example` vs `Settings`** (CR-M13). | M | S | — |
| H6 | **Release-version consistency test** (CR-M11) across `pyproject.toml`, the compose files and `pilot.md`. | M | S | — |
| H7 | **ADR hygiene:** a CI check that fails if code imports a module (`workspace`, `openai_client`) whose governing ADR is still *Proposed* after N releases. It forces the Owner to decide. | M | S | — |
| H8 | **Split `routes.py` (791 lines) and `app.js` (1,091 lines)** by feature: drafts, history, assistant, settings. They are already the merge-conflict hotspots. | M | M | — |
| H9 | **Hold the reviewer's prompt at the base SHA** (CR-L23), so a PR can't change its own review instructions. | H | S | — |

### I. Bigger bets (post-1.0, for discussion only)

| # | Idea | Value | Effort | Needs |
|---|---|---|---|---|
| I1 | **Accounting handoff beyond CSV:** a QuickBooks import file with stable revision IDs (already planned). Then idempotent API sync. | H | L | ADR, Owner |
| I2 | **Customer approval link:** a signed, expiring URL showing the frozen PDF, with accept/decline per option (C4). Deferred in the chat plan, and the obvious next revenue lever. | H | L | ADR, security review |
| I3 | **Embeddings for history search** (ADR-0006 says text first). Only worth it once FTS recall is *measured* as insufficient on the private golden set. | M | M | ADR |
| I4 | **Technician feedback loop:** after the job, the technician marks actual hours and surprises on a tablet, which feeds D1 and D2 directly instead of waiting for the invoice. | H | M | Owner |
| I5 | **Multi-location in one tenant** (one shop, several bays or sites) without breaking ADR-0015. | L | L | ADR |
| I6 | **Local model option** for the private assistant. Non-goal today; revisit only if provider cost or privacy forces it. | L | L | ADR |

---

## Part 3: A proposed sequence

1. **0.7.1, "make it trustworthy":**
   - CR-H1 with A1, A2 and A5
   - CR-H2
   - CR-M2, CR-M6 and CR-M17
   - the F1 to F5 wizard
   - C1 instrumentation
   - H1, H2 and H4
2. **0.7.2, "make it measurable":**
   - the eval gate with recorded thresholds (Part 1 #4)
   - G1 restore drill and G4 retention
   - D7 explainability
   - B2 properties
   - CR-M4 downgrade guards
3. **The pilot.** Run it for 2 to 4 weeks, collect the C1 numbers, and freeze features.
4. **0.8.0, decided by the pilot's data:**
   - If time is lost on pricing: B1, B3, B4 and E2.
   - If time is lost on missed work: D1 and D2.
   - If time is lost on typing: C2 and C3.
5. **1.0.0:** the old M7 hardening list, plus everything still marked *Proposed* either accepted or deleted.
