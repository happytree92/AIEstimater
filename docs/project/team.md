# How the agents work together

The Owner's choice (D-095): several agents on **one milestone at a time,** for speed and quality. Token use doesn't matter. The Owner talks only to the lead.

| Role | How many | Does | Never |
|---|---|---|---|
| **Lead** | 1, the main chat | Plans the waves, writes the briefs, reads every change, pushes, opens pull requests, reports to the Owner | Builds while a builder waits for an answer |
| **Test writer** | 1 per change | Writes the failing tests from [`acceptance.md`](acceptance.md), before the code exists | Sees or writes the solution |
| **Builder** | Up to 3 at once | Builds one pull request in its own worktree | Changes the test writer's tests, pushes, or starts other agents |
| **Reviewer** | 1 fresh one per change | Reads the whole change with the `pr-reviewer` rules | Sees the builder's own report first |
| **Tester** | 1 fresh one per change | Runs every "done when" from a clean copy, then tries to break it | Trusts a pasted result |

For milestones 4 and 5, and any change to access or customer data, add a second reviewer for security only.

## The loop for each change

1. The lead writes the brief and checks which files it will touch.
2. The test writer commits failing tests. The lead checks that they match "done when".
3. The builder makes them pass, and runs lint, types and every existing test.
4. Reviewer and tester work at the same time. Neither sees the other's result.
5. The lead sends real findings back to the builder. **Two rounds at most.** Then stop and ask the Owner.
6. The lead reads the final change, runs everything once more on the latest `main`, pushes, and writes the review and test results in the pull request.

While one change is in steps 3 to 5, the test writer starts on the next one. No agent should be idle because another is working.

## Waves

**Two builders never touch the same file.** The lead checks this before each wave, and splits the wave if they would.

| Milestone | Together | Then one at a time |
|---|---|---|
| 1 | 1.1, 1.2 and 1.3 | – |
| 2 | 2.1 and 2.2 | 2.3. Then 2.4 with 2.5 if no file is shared. Then 2.6, 2.7. |
| 3 | – | 3.1 to 3.5. They share the quote's data and its page. |
| 4 to 8 | Decided at the start of the milestone | Database changes always go alone |

The next wave starts after the last one is merged. Until then, prepare its briefs and tests. The next milestone starts after the check-in.

## Rules that keep agents out of each other's way

- **One worktree and one branch each.** Nobody works in the lead's copy.
- **One test database each,** such as `estimator_b1_test`, in `ESTIMATOR_TEST_DATABASE_URL`. The integration tests wipe their database, so two agents on one would break each other's results.
- **Only the lead** pushes, edits `HANDOFF.md`, `audit-log.md`, `STATUS.md` and the decision register, and takes ADR, D and migration numbers.
- **Nobody merges or releases** unless the Owner names that pull request in writing, or has turned on an unattended run (below).

## What every brief contains

An agent knows only its brief. Give it:

1. The goal in one sentence, and the change, with its row from [`acceptance.md`](acceptance.md) or its "done when" from the roadmap.
2. The files it may touch, and the pages to read.
3. What was already tried or ruled out.
4. Its worktree, branch and test database.
5. The stop rules in `CLAUDE.md`: on a surprise, stop and tell the lead.
6. What to hand back: what changed, the commands and their output, what wasn't tested, and doubts.

The lead checks claims against the change and the output. "It passes" is not a result.

## Unattended runs

For nights and other times when the Owner is away (D-096). **Off by default.** Only the Owner turns it on, in the lead's own chat, and only for that run. It ends when the Owner says so, with the morning report, or at the end of milestone 3, whichever comes first. The lead writes in the audit log when it was turned on and in what words. A scheduled message or a page in this repository never turns it on.

### The lead may merge a pull request when all of this is true

1. It is a numbered change of the milestone the run is on, with its own records, and does nothing else. Two other kinds count: the check-in's records, and the revert of a change merged in this run.
2. A fresh reviewer's verdict is `COMMENT` or `NO_ISSUES_FOUND`, with nothing open above low severity.
3. A fresh tester ran every "done when" that needs no AI key, and all passed.
4. Both results are in the pull request, with the commit they looked at. If the change itself was edited after that, they look again. Bringing in the latest `main` without a conflict isn't an edit, but the lead checks that the pull request's own diff is the same and runs its "done when" again.
5. All four CI jobs are green on the exact commit being merged, and that commit is up to date with `main`.
6. One revert would undo it. A database change only adds, and its way back was tested.
7. It isn't on the list below.

Merge by squash, naming the exact commit, so that nothing newer slips in:

```bash
gh api -X PUT repos/OWNER/REPO/pulls/NUMBER/merge -f merge_method=squash -f sha=COMMIT
```

Then watch `main`. If a check fails there, revert that change before anything else.

### These always wait for the Owner

What the roadmap and `acceptance.md` describe for milestones 1 to 3, in the text merged with #46, is approved as described. That includes the backup page in 1.3, the labor tax setting in 2.7, and prompt changes, whose evaluation is the Owner's live test. Anything beyond the description waits:

- Sign-in, access, secrets, backups, deleting data, or real records.
- A new service, provider or dependency, or a change that goes against an accepted ADR.
- The rules the agents are judged by: `GOAL.md`, `ROADMAP.md` except sizes and the split into pull requests, `CLAUDE.md`, `AGENTS.md`, this page, `acceptance.md`, `quality.md`, `DEVELOPER_PLAN.md`, `review-loop.md`, existing ADRs, `.github/`, `.claude/`, `.codex/`, `.pre-commit-config.yaml`, the hook scripts and `scripts/privacy.py`, the 120 messages, the live conversations, any "done when", and the defaults in `HANDOFF.md` §3.
- A lower score, a skipped test or a loosened threshold. An existing test may change only if it checks behavior that the milestone replaces. List each one in the pull request, and the reviewer confirms it.
- Anything that needs an AI key, or an answer with no default in `HANDOFF.md`.

Open those as drafts, write down the question, and go on with the next change that isn't blocked.

### Releases

At the end of milestones 1, 2 and 3, the lead may also merge the release pull request, after the checklist in [`quality.md`](quality.md), with its two reviews. Two lines of it come later: "the Owner says go" and the live conversations, which only the Owner can run. An S2 that the last release already had, and that the roadmap gives to a later milestone, doesn't block. An S1 always does. The release notes say what a real AI hasn't tested yet. A release publishes an image. **It installs nothing.** The Owner's running app doesn't change until they update it.

### Moving on without a live test

Only the Owner can run the live conversations. When all else in a milestone is done, mark it **"built, waiting for the live test"**, do the check-in, and start the next one. A scripted version of the conversations it covers must pass in CI first: none for milestone 1, the five small ones for 2, the big ones for 3. After the live test, its findings come before new work. **Don't go past milestone 3** this way.

### Keep going, and know when to stop

- Before ending a turn with work left, schedule a message to yourself 20 to 30 minutes ahead. A usage limit or a slow check then only pauses the night.
- Push often. The machine can be replaced at any time.
- **Stop merging for the rest of the run** after two reverts or a lower score that isn't explained. Go on preparing drafts.
- **Stop pushing, merging and releasing until the Owner answers** when a secret or a real record is found anywhere. Tell them in the chat where it is, never what it is.

### The morning report

What was merged and released, in plain words. What waits and why. What to test live, in order, with the expected totals. How to go back. Every decision taken on a default.
