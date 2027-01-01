# Handoff: start here

**Read [`GOAL.md`](../GOAL.md) before this page.** This page says where the work stands and what comes next. Every session rewrites it and keeps it to about a page. History belongs in [`audit-log.md`](audit-log.md).

Last updated: 2027-01-01, during the work on 0.15.0.

## 1. Where things stand

**Current milestone: 2, small jobs finish easily.** All of its changes are built, and it waits for the Owner's live test. 0.10.1 to 0.13.0 are released (D-099 to D-106). **0.14.0 is a lean release (D-111):** missing rates and the fit of parts (2.7), research in the chat (3.0a), own job lists (3.0b), and the pasted cart (6, D-112). Its known problems are in the [upgrade notes](upgrade-0.9.0.md). In the Owner's last test with a real AI (0.11.0), four of five small jobs reached the exact total. Milestone 0 waits for the Owner (§3).

- **A real AI has run 0.10.0.** With invented records, four of four small jobs reached the right total. None of four big jobs did.
- **The AI is good. The app around it gets in the way.** In 0.10.0 it refused 18 of 29 prices and hours, hid 62 numbers that none of our checks found wrong, and mixed up a 2014 truck with a 2016. In the test of 0.11.0 the last two were fixed, except for one hidden number.
- **Every pull request prints the reply score:** 120 of 120 ordinary messages understood (38 before 2.6), none misread. The authors saw some of them. Of 200 others, 132 were understood, 48 rightly asked about, 20 asked about needlessly and none misread.
- **Going back a version is safe from 0.10.1 on,** and there is [one page for Portainer](portainer.md).
- **It isn't ready for real quotes or real records.**

[`ROADMAP.md`](ROADMAP.md) has every finding and the milestone that closes it. Results to beat are in [`project/quality.md`](project/quality.md). The last check-in is in [`project/STATUS.md`](project/STATUS.md).

## 2. The next pull requests

**All but the last go into 0.15.0 (D-113, D-114, D-116),** in this order, each in its own pull request. One review and one test of the whole follow, as in D-111.

| # | What | Where it stands |
|---|---|---|
| - | Fixes from the live test of 0.14.0 | Built |
| 5, Load | The ordinary QuickBooks Online export, search and corrections | Built |
| 3.1 to 3.5 | Sections, outside work, "if needed" lines, many prices in one message, two versions and a budget | Built |
| 4 | The looks of the PDF, with its settings in Administration | Built |
| 5, Protect | Customer privacy. Not in 0.15.0 (D-116): it needs the Owner's answers (§3) | Waits for the Owner |

Numbers and "done when" are in [`ROADMAP.md`](ROADMAP.md).

**Later (moves no milestone, so don't build):** more AI providers, comparing suppliers, placing orders, browser setup, accounting links, a price list for fixed-price work.

## 3. Waiting on the Owner

| Item | Needed for | Default until answered |
|---|---|---|
| Private vulnerability reporting, secret scanning, push protection, and `.github/rulesets/main.json` imported again (`security.md` §1) | 0 | Off |
| Set a spending limit on the AI key | Now | Unknown |
| Close the old milestone issues, two old pull requests and merged branches. Remove `review.yml`, which needs an Anthropic key? | 0 | Left as they are |
| Where the year, make, model and engine appear on a real invoice. A description only. | 2.3 | Typed in on review |
| What is missing from the cam, rebuild and stroker parts lists? | 3 | The AI's lists |
| Is a rebuild quoted as one price or in sections? What markup goes on outside machine work? | 3 | Sections, and the usual markup |
| PDF: fill in logo, terms, days valid and part numbers in Administration | 4 | None, and part numbers shown |
| How the chat hands over the PDF without a second sign-in | 4 | The workspace |
| May the customer's name go to the AI provider? How long are AI messages kept (`llm_calls`)? May old ones and customer records be deleted, and by whom? | 5 | Sent when typed, and kept |
| May the app block sign-in for a while after repeated wrong passwords? | 5 | No block |
| May past invoices without customer details be loaded before the rest of milestone 5 is done? | 5 | No, invented records only |
| Backups (ADR-0031), and Open WebUI letting users add models (`security.md` §3) | 5 | As written |
| A changed hour row doesn't change an approved pair's edition | 5 | Unchanged |
| How shipping and core charges are billed, and how the chat window's own copy of a pasted cart is removed. The Owner has shown a sample page, which isn't in this repository. | 6 | The app asks for shipping. A core charge is its own taxed line without markup. The copy: not started |
| Written permission to send a repair-information page to an AI | 7 | Not started |
| Confirm the ADRs still marked Proposed: 0006, 0013, 0015, 0016, 0029 to 0034 | Any time | Followed as written |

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

- **The Owner merges.** An agent merges only a PR the Owner names in writing (D-047), or during an unattended run that the Owner turned on ([`team.md`](project/team.md), D-096). For the build of milestone 3 and the pasted cart (6) the Owner gave the lead leave to merge and release (D-107, D-109), under the same conditions.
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
