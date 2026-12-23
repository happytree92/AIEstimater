# ADR-0041: One goal, three measures and one roadmap

- Status: Accepted
- Date: 2026-12-22T21:50Z
- Decided by: Owner (goal, scope, measures), agent-proposed (milestones, rules, thresholds)
- PR: pending
- Changes: DEVELOPER_PLAN §1 (goals) and §10 (milestones). Builds on D-081 and D-085.

## Context

An audit of 0.9.0 found that no measurable success criteria had ever been set. The chat, which was the founding goal, arrived only in 0.9.0, after a separate workspace that now holds twice as much code as the chat and pricing core. Scope lived in the plan, the handoff, a chat plan and the decision register, in different orders.

The Owner then defined success: "This is JUST an estimator - not an invoice generator. If the owner comes to this chat window (the app) and gives info and gets a great looking, accurate qoute back, within 5 minutes of chatting with the bot - then we have success." And: "THIS IS NOT shop management software, an invoice generator, or anything like that."

Two releases later the same day, two more things showed what a missing shared page costs. 0.9.0 and 0.9.1 could not run the chat for the Owner at all, because nobody had asked which AI account they have. And two agents, working at the same time, gave the same decision numbers to different decisions.

## Options considered

1. Correct the plan, handoff and chat plan separately. No new file. They would drift apart again.
2. One short page at the repository root that wins on scope and order, linked first from every entry point. One more file, and older documents need a pointer to it.
3. Rewrite the app now. A clean slate, but it throws away a tested pricing engine, document reader and chat tools that the goal needs, before anyone has seen the chat run with a real model.

## Decision

Option 2: [`GOAL.md`](../../GOAL.md).

- It holds the goal, the three measures, the Owner's setup, what is not being built, the milestones and the rules for each change. [`docs/ROADMAP.md`](../ROADMAP.md) holds each milestone's findings, changes and "done when". The plan stays the source of truth for engineering rules, architecture and security.
- The measures are the Owner's: 5 minutes, a total within 10 % with no major part missing, and a PDF ready to email with no other work. The Owner is the only user.
- Milestones 0 to 9 replace the old M1 to M7 and the order in plan §10. Work that the goal still needs is in one of them. The rest is dropped.
- **The live tests of 2026-12-23 set the order.** Their findings come first, in milestones 1 to 5. The Owner's two ideas, a supplier's cart and a repair-information PDF, follow as milestones 6 and 7.
- The workspace gets fixes only, unless a milestone needs more.
- **Keep, trim or rebuild is decided part by part, on evidence.** The Owner said that a complete rewrite is acceptable if it gives the best result. The pricing engine, records and tools fit the goal and work. The code that reads the owner's replies does not, so that part is rebuilt (ADR-0042). The chat window stays, because the Owner liked it in the live tests.
- **Two rounds of fixes to one rule, then stop.** The rules that read prices and hours went through more than three rounds, each fixing one sentence and breaking another.
- `HANDOFF.md` becomes a short page about the current step and the next commits. A test keeps both pages short and keeps the entry points linked to `GOAL.md`.

## Consequences

- Easier: an agent can tell in a minute whether a piece of work belongs. Reviews can reject work that moves no milestone.
- Harder: useful ideas wait. Agents must show progress on a measure, not only passing tests.
- Follow-up: the Owner approves closing the old milestone issues.
- How we would know this was wrong: PRs keep being labelled upkeep, or ten real jobs meet the measures and the owner still doesn't use the app.
