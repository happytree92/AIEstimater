# Handoff: start here

**The goal and roadmap are in [`GOAL.md`](../GOAL.md). Read it before this page.** This page says where the work stands. Every session rewrites it and keeps it to about a page. History belongs in [`audit-log.md`](audit-log.md).

Last updated: 2026-12-22.

## 1. Where things stand

**Current step: 1, numbers you can trust.**

- **0.9.0 is released.** The chat builds a quote from the parts list and approved past jobs, and the workspace exports the PDF. An audit found wrong-line prices and made-up amounts. **Don't use 0.9.0 for real quotes.**
- **0.9.1 is in PR #42** (D-087). It fixes those, the rollback failure and the 6 % default tax. One full review is done and its findings are fixed. D-069 asks for a second before it is published.
- **No real AI model has run the chat.** Every test uses a scripted stand-in.

Where to look: `src/estimator/tools/` (what the chat can do to a quote), `src/estimator/api/quote_chat.py` (the loop), `prompts/estimator.v2.md` (the instructions), `tests/integration/test_quote_chat.py` (whole conversations), ADR-0039 and ADR-0041 (the design).

## 2. Next action

1. **Finish step 1:** the second review of #42, then the Owner merges it and the 0.9.1 release PR.
   The Owner then takes a first look with a real model on invented records. They hold a test sheet and will share the filled-in tables. Turn each problem into a sample job.
2. **Start step 2** with the sample jobs, so that every later change is scored. At least 15 invented jobs with the expected parts, hours, total and a limit on messages. They run offline in CI with a scripted model, and the Owner runs them live. Agents never use a live key or ask for one (D-086). The live run feeds the keep, trim or rebuild checkpoint in `GOAL.md`.
3. **Then build ADR-0041:** suggested hours and prices, marked and counted, and accepted in ordinary words. Today "yes", "go with 11 hours" and "yes 11 hours is fine" are all refused.

When adding wording to `stated.py`, add it to the accept lists and to `tests/unit/test_stated.py`. Never add a new form without a test.

**Known gaps for later steps**

- Step 3: the PDF is only in the workspace, behind a second password. A link from the chat touches access, so it needs an ADR. The PDF has no logo, terms or expiry date.
- Step 4: each invoice must be matched to a quote and approved by hand, and an invoice without a quote can't be used. Invoice dates aren't stored. Two-word makes can miss past jobs. The import reads PDFs only.
- Step 4: past-job search reads every record on each call, and slows down with thousands.
- Step 5: the runbooks have never been rehearsed on a server, and nothing monitors the app.

**Later (moves no step, so don't build):** service research (`feat/technical-estimates`), more AI providers, supplier price comparison, browser setup, accounting links, a price list for fixed-price work.

## 3. Waiting on the Owner

| Item | Needed for | Default until answered |
|---|---|---|
| Merge #42, then the 0.9.1 release PR | Step 1 | 0.9.0 stays the latest release |
| Turn on private vulnerability reporting, secret scanning and push protection (`security.md` §1.4). Re-import `.github/rulesets/main.json` so the arm64 build is required. | Now | Off |
| Add `ANTHROPIC_API_KEY_REVIEW` with a spend cap (`security.md` §1.6) | Now | PRs get no automatic review, and the check passes by skipping |
| Is labour taxed? | Step 2 | Taxed, as today |
| First live test of 0.9.1 with the test sheet, on a separate installation. The Owner has a key. | Right after 0.9.1 | No live evidence |
| May the customer's name go to the AI provider? The PDF needs a name, and anything typed in the chat is sent. Plan §13 Q8 says to keep it out. | Step 3 | It is sent when typed |
| Logo, terms and expiry date for the PDF | Step 3 | None |
| One QuickBooks Online export of past invoices, checked privately for these columns: date, number, customer, item, description, quantity, rate, amount. The same for estimates. Report only the column names. | Step 4 | PDF import only |
| How long to keep AI prompts and answers (`llm_calls`) | Step 4 | Kept forever |
| Changing hour rows on an approved, unclassified pair doesn't change its edition, so an older proposal can still be saved. Recommended: advance the edition. | Step 4 | Unchanged |
| Backups (ADR-0031): restic, deleting local dumps after 14 days, and not backing up files attached in chats | Step 4 | As listed |
| Open WebUI lets signed-in users add their own models (`security.md` §3) | Step 5 | Accounts for the owner only |
| Verify the signature of the release being deployed (`runbooks/deploy.md`) | Step 5 | Unverified |
| Confirm or reject the ADRs still marked Proposed: 0006, 0013 (library), 0015, 0016, 0029 to 0034 | Any time | Followed as written |
| Monthly spend cap (plan §13 Q9), and the refusal fallback (ADR-0020) | Any time | Examples in plan §6, fallback on |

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
- **Real records stay out** of this repository, its issues and coding sessions ([`privacy.md`](privacy.md)).
- **`AIEstimater-archive` must never be made public** (ADR-0028). PR numbers and SHAs in records before audit log part 24 refer to it.
- **Never downgrade a populated database.** Going from 0.9.x back to 0.8.x needs the backup ([upgrade notes](upgrade-0.9.0.md)).

## 6. Where things are

| Need | Look in |
|---|---|
| What to build, and in what order | [`GOAL.md`](../GOAL.md) |
| Engineering rules, commands, Definition of Done | [`CLAUDE.md`](../CLAUDE.md), then plan §2 |
| Decisions | [`adr/`](adr/README.md), then the register in [`decision-guide.md`](decision-guide.md) |
| History, and the longer handoff before this rewrite | [`audit-log.md`](audit-log.md), and `docs/HANDOFF.md` at tag `v0.9.0` |
| Security settings and open risks | [`security.md`](security.md) |
| Reviews | [`review-loop.md`](review-loop.md), `.claude/agents/pr-reviewer.md` |
