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
