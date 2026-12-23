# Project status

Newest entry first. Don't delete old ones. Scores follow the `project-lifecycle` skill: 3 strong (current, owned and shown to be used), 2 adequate (exists and is used, small gaps), 1 weak (partial, unowned or stale), 0 missing.

## Baseline

- **Tier:** M. One user, but it holds money and, later, customer details.
- **Sponsor and product owner:** the Owner. **Tech lead:** the building agent.
- **Success measures:** [`GOAL.md`](../../GOAL.md).

| Record | Where |
|---|---|
| Brief and measures | [`GOAL.md`](../../GOAL.md) |
| Requirements | [`requirements.md`](requirements.md) |
| Risks and experiments | [`risks.md`](risks.md) |
| Architecture and decisions | [`architecture.md`](../architecture.md), [`adr/`](../adr/README.md) |
| Security and threat model | [`security.md`](../security.md) |
| Ways of working | [`team.md`](team.md), [`CLAUDE.md`](../../CLAUDE.md), [`review-loop.md`](../review-loop.md) |
| Plan | [`ROADMAP.md`](../ROADMAP.md), [`HANDOFF.md`](../HANDOFF.md) |
| Testing, release and running | [`quality.md`](quality.md), [`live-conversations.md`](live-conversations.md), [`runbooks/`](../runbooks/README.md) |

---

## Check-in 2026-12-23, end of milestone 1 (for 0.10.1): 🟡 At risk

**Why:** the project's records are now on `main` and in use, and milestone 1 is built, waiting for the live test. But the app still understands only 38 of 120 ordinary messages, and no big job reaches a total. That is what milestones 2 and 3 are for.

| Phase | 0.10.0 | Now | Evidence, and what is missing |
|---|---|---|---|
| 1 Initiation | 1 | 2 | `GOAL.md` is merged and every pull request names its milestone. No date on a measure. |
| 2 Requirements | 1 | 2 | Journeys and targets. `acceptance.md` has a proof for each change in milestones 2 and 3, and the test writers of 2.1 and 2.2 used it. |
| 3 Risk | 1 | 2 | Register reviewed today, see below |
| 4 Architecture | 2 | 2 | ADR-0041 and 0042 |
| 5 Security | 1 | 1 | The threat model is merged, and our own hooks scan every commit. **GitHub's secret scanning, push protection and private reporting are still off,** though `security.md` sends people to private reporting. |
| 6 Ways of working | 1 | 2 | Each change had a test writer or builder, a fresh reviewer and a fresh tester. Their findings are in the pull requests. |
| 7 Foundations | 2 | 2 | Every merge was green on the merged commit |
| 8 Planning | 1 | 2 | The roadmap is merged and followed |
| 9 Build | 1 | 2 | Changes of about 300, 806 and 325 lines. 806 is twice our guide of 400. Most of it is tests. |
| 10 Testing | 2 | 2 | The reply score runs on every pull request. It missed a wrong price that a release reviewer then found, see R2. No live run since 0.10.0. |
| 11 Release | 2 | 2 | Going back was tried with the real 0.10.0 and 0.9.1 |
| 12 Operations | 1 | 1 | Backup, restore and going back rehearsed on a test machine, not on the Owner's server. No monitoring. |
| 13 Review | 2 | 2 | This page |
| **Total** | **18 of 39** | **24 of 39** | |

**Milestone 0** stays open: phase 5 is at 1 until the Owner turns on the GitHub settings. The old issues, pull requests and branches also wait for the Owner. **Milestone 1** is built, waiting for the live test: every change shows its score, and going back a version is safe from 0.10.1 on. **0.10.1 isn't published yet,** see R2.

**Last actions:** 1 and 3 done. 2 waits for the Owner. 4 waits for 0.10.1.

**Risks reviewed.** R2 (a wrong number reaches a customer): the release review found wrong prices that a quote could show in 0.9.0 to 0.10.0 (S1). A selling price that the owner gave could be dropped, and the line charged at cost plus markup, when they also gave their cost or when the app couldn't read the price. Two fixes are merged. **One case is still open,** and it holds back 0.10.1: the app can't read "sell it for $450", asks, and the next message gives only the cost. The score counts misreads, 0 today, but it had no message that showed this. It did catch a mistake in the second fix. R6 (records are lost): the first draft of the backup steps could overwrite a good backup and call a broken one complete. The tester found it before it was published. R9 (two agents on the same thing): no clash, one branch and one copy each. New: the build is paced by the account's usage limit, which stopped all agents for hours once.

**Actions**

1. Turn on secret scanning, push protection and private vulnerability reporting, and import the ruleset again. Owner, S.
2. Milestone 2: small jobs finish easily. Agents, M.
3. Run the live conversations on 0.10.1 or later. Owner, S.
4. Rehearse one backup and restore on the real server. Owner, S.

**Lessons**

- A tester who follows a page like a tired owner finds what reading it can't.
- Asking a separate agent to break the design first found ways to get an unaccepted PDF before any code was written.
- A check that always says "complete" is worse than none.
- Review the whole release, not only its parts. The wrong price was in code that no change had touched.

**Next check-in:** the end of milestone 2.

---

## Check-in 2026-12-23 @ `b4b0960` (0.10.0): 🟡 At risk

**Why:** the first live tests with a real AI finished every small job and no big one. The app refuses clear answers and hides correct numbers. No application code has changed since the last review.

| Phase | 0.9.0 | 0.10.0 | What is missing |
|---|---|---|---|
| 1 Initiation | 1 | 1 | The goal page isn't on `main` |
| 2 Requirements | 1 | 1 | No journeys or quality targets on `main` |
| 3 Risk | 1 | 1 | No register on `main` |
| 4 Architecture | 2 | 2 | – |
| 5 Security | 1 | 1 | No threat model on `main`. GitHub settings are off. |
| 6 Ways of working | 1 | 1 | Reviews aren't recorded |
| 7 Foundations | 2 | 2 | Now proven with the real AI service |
| 8 Planning | 1 | 1 | No roadmap on `main` |
| 9 Build | 1 | 1 | The last two changes were very large |
| 10 Testing | 2 | 2 | No score for understanding the owner |
| 11 Release | 1 | 2 | Rollback works from 0.9.1 on |
| 12 Operations | 1 | 1 | No monitoring, and no rehearsal on the Owner's server |
| 13 Review | 1 | 2 | – |
| **Total** | **16 of 39** | **18 of 39** | |

The branch with this page adds the missing records for phases 1, 2, 3, 5, 8 and 10. They count once they are merged and used, not before.

**Actions**

1. Merge the goal page, the roadmap and these records. Owner, S.
2. Turn on the three GitHub security settings. Owner, S.
3. Milestone 1: the score, safe rollback and one stack file. Agent, S each.
4. Milestone 2: small jobs finish easily. Agent, M.

**Lessons**

- A rule that blocks wrong numbers must also be scored on the right ones it blocks.
- One evening with a real AI taught us more than a thousand scripted tests.
- Ask for the owner's real setup first. Two releases couldn't run on it.

**Next check-in:** the end of milestone 0.
