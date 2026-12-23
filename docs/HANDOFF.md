# Handoff: start here

**The goal and roadmap are in [`GOAL.md`](../GOAL.md). Read it before this page.** This page says where the work stands and what the next commits are. Every session rewrites it and keeps it to about a page. History belongs in [`audit-log.md`](audit-log.md).

Last updated: 2026-12-23, after 0.10.0.

## 1. Where things stand

**Current step: 2, a full quote first, by talking.**

- **0.10.0 is released.** The chat builds a quote on an OpenAI or Anthropic key, and the workspace exports the PDF. The published images were started, rolled back and restored with invented data.
- **It is safe but too strict.** It takes 32 % of ordinary messages and never misread one (ADR-0042). The first quote is never complete: past hours don't count until the user types them.
- **It finds similar past jobs well:** 26 of 28 in an invented set. With nothing relevant, it returned unrelated jobs 5 times of 8.
- **No real AI has run the chat.** It isn't ready for real quotes.

Where to look: `src/estimator/tools/`, `src/estimator/api/quote_chat.py`, `prompts/estimator.v2.md`, `tests/integration/test_quote_chat.py`, ADR-0039 and ADR-0042.

## 2. The next commits

One PR each. **Commits 2 to 4 can start now, in any order.** The Owner has a work order for them. The rest go in order, after commit 1. **Claim one before starting** with a draft PR. Take the next free ADR and D numbers from `main` just before merging.

| # | Commit | Done when | Size |
|---|---|---|---|
| 1 | `docs: set the goal, its measures and the roadmap` | This page and `GOAL.md` are on `main` | S |
| 2 | `test: score how the chat reads ordinary messages` | CI prints how many of [the 120](../evals/ordinary_messages.json) are understood and misread. It fails on any misread, or if the score differs from the recorded one. | S |
| 3 | `fix: open drafts that a newer version saved` | Stored drafts ignore fields they don't know. Released as 0.10.1, before commit 5 adds one. | S |
| 4 | `chore: add one stack file for Portainer` | One file starts everything in Portainer with an OpenAI key. One page covers install, update, backup, restore and rollback. | S |
| 5 | `feat: suggest hours and prices in the first quote` | "Need a clutch in a 2015 Mustang GT" gets a full, marked total in the first reply. Nothing comes from an unrelated job. The export waits for acceptance. Each suggestion has its own field, so older versions show the value as missing. New `ENGINE_VERSION`. | M |
| 6 | `feat: accept and correct a quote in ordinary words` | At least 90 % of the 120 messages are understood and none is misread. "Yes" accepts. `stated.py` and `meant.py` are gone, and the three protections in ADR-0042 have tests. | M |
| 7 | `test: score the chat on 15 sample jobs` | CI prints parts, hours, total and messages needed. The Owner can run them live with an OpenAI key. | M |

Then release 0.11.0. The Owner runs the 15 jobs live and settles the keep, trim or rebuild table in `GOAL.md`. Then step 3.

**Don't extend `stated.py` or `meant.py`.** Commit 6 removes them.

**Known gaps for later steps**

- Step 3: the PDF takes six more steps and a second password. A link from the chat needs an ADR on access.
- Step 4: each past job takes 13 clicks or entries to import and approve. An invoice without a quote can't be used, and invoice dates aren't stored.
- Step 5: nothing monitors the app.

**Later (moves no step, so don't build):** service research, more AI providers, supplier price comparison, browser setup, accounting links, a price list for fixed-price work.

## 3. Waiting on the Owner

| Item | Needed for | Default until answered |
|---|---|---|
| Merge the goal and roadmap (commit 1) | Commits 5 to 7 | They wait |
| First live test of 0.10.0 with the OpenAI key and invented records. The Owner has a test sheet. | Commit 5 | No live evidence |
| Turn on private vulnerability reporting, secret scanning and push protection (`security.md` §1.4). Re-import `.github/rulesets/main.json` so the arm64 build is required. | Now | Off |
| The automatic PR review needs an Anthropic key, which the Owner doesn't have. Remove `review.yml`, or keep it switched off? | Any time | It passes by skipping. Agents record their review in the PR. |
| Is labour taxed? | Commit 5 | Taxed, as today |
| Phone or computer? It decides whether Open WebUI stays. | Step 3 | Both |
| PDF: logo, terms and expiry date, and whether customers see part numbers | Step 3 | None, and part numbers shown |
| May the customer's name go to the AI provider? The PDF needs a name, and anything typed in the chat is sent. Plan §13 Q8 says to keep it out. | Step 3 | It is sent when typed |
| The column names of one QuickBooks Online export of past invoices, and of estimates. Never the data. | Step 4 | PDF import only |
| How long to keep AI prompts and answers (`llm_calls`) | Step 4 | Kept forever |
| Changing hour rows on an approved, unclassified pair doesn't change its edition, so an older proposal can still be saved. Recommended: advance the edition. | Step 4 | Unchanged |
| Backups (ADR-0031): restic, deleting local dumps after 14 days, and not backing up files attached in chats | Step 4 | As listed |
| Open WebUI lets signed-in users add their own models (`security.md` §3) | Step 5 | Accounts for the owner only |
| Verify the signature of the release being deployed (`runbooks/deploy.md`) | Step 5 | Unverified |
| Confirm or reject the ADRs still marked Proposed: 0006, 0013 (library), 0015, 0016, 0029 to 0034 | Any time | Followed as written |

When you squash-merge, keep GitHub's default message or write your own. Never paste the PR description (D-035, D-038).

## 4. Resume checklist (fresh clone or container)

Set the repo-local anonymous identity. If you can't, stop and ask (plan §2.2).

```bash
git config --local user.name happytree92
```

```bash
git config --local user.email 167467677+happytree92@users.noreply.github.com
```

```bash
export TZ=UTC
```

```bash
uv sync --locked && bash scripts/install-hooks.sh
```

```bash
uv run pytest && uv run pre-commit run --all-files
```

Then read `GOAL.md`, this page and `CLAUDE.md`. Open the plan or an ADR only when your task touches it. In a cloud container, see [`cloud-sessions.md`](cloud-sessions.md).

## 5. Rules that are easy to miss

- **The Owner merges.** An agent merges only a PR the Owner names, on the Owner's words (D-055, D-056).
- **The Owner has only an OpenAI key and deploys with Portainer.** Test any stack change with that key alone (D-088). Agents never use a live key or ask for one (D-086).
- **Real records stay out** of this repository, its issues and coding sessions ([`privacy.md`](privacy.md)).
- **`AIEstimater-archive` must never be made public** (ADR-0028). PR numbers and SHAs in records before audit log part 24 refer to it.
- **Never downgrade a populated database.** Going from 0.9.x or later back to 0.8.x needs the backup ([upgrade notes](upgrade-0.9.0.md)).

## 6. Where things are

| Need | Look in |
|---|---|
| What to build, and in what order | [`GOAL.md`](../GOAL.md) |
| Engineering rules, commands, Definition of Done | [`CLAUDE.md`](../CLAUDE.md), then plan §2 |
| Decisions | [`adr/`](adr/README.md), then the register in [`decision-guide.md`](decision-guide.md) |
| History, and the longer handoff before this rewrite | [`audit-log.md`](audit-log.md), and `docs/HANDOFF.md` at tag `v0.10.0` |
| Security settings and open risks | [`security.md`](security.md) |
| Reviews | [`review-loop.md`](review-loop.md), `.claude/agents/pr-reviewer.md` |
