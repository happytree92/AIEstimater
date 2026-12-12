# ADR-0027: The Claude review workflow, and the evals placeholder

- Status: Accepted
- Date: 2026-12-12T12:00Z
- Decided by: Agent-proposed; accepted when PR #19 was merged (`f31556f`, 2026-12-12, by the reviewer session with the Owner's go-ahead: "merge 14 through 20 once they're clear"); hook handling per D-044, and `shell: bash` added in #21 (`4755969`, merged with the Owner's "good, merge and then remind me before we start testing deployment.")
- PR: #19 (squash commit `f31556f`)

## Context
DEVELOPER_PLAN §9.1 asks for `review.yml`: `anthropics/claude-code-action`, pinned by SHA, reviewing every PR against `CLAUDE.md` and Appendix 14.4, with `contents: read`, `pull-requests: write` and a review-only key. It also asks for `evals.yml` (by hand or the `run-evals` label, an eval key with a spend cap); the eval harness arrives in M6 (ADR-0014).

The repository already has a reviewer: `.claude/agents/pr-reviewer.md`, the Owner's instruction set plus repository rules (D-031, D-033). Its operator notes ask for least privilege, no shell, rules loaded from the base branch, and a human who decides. A second copy of the rules would drift (D-033).

`claude-code-action` v1.0.298, on a pull request, restores `.claude/`, `CLAUDE.md` and the files named by `--append-system-prompt-file` from the PR's base branch before Claude starts. It skips fork PRs unless told otherwise, and its structured output (`--json-schema`) is the documented way to pass results to later steps.

## Options considered
1. **One job with `pull-requests: write`, Claude posting its own comments** (the action's example): simplest, but the model that reads untrusted PR content holds a token that can write.
2. **Two jobs:** the model runs with a read-only token and only Read, Grep and Glob, and returns its review as structured output; a second job, with no model, posts it as one comment. A hijacked reviewer can at most change the text of that one comment.
3. **Load the rules as a subagent** (`.claude/agents/`) behind a main agent: the main agent would need tools to prepare the change set, and how the action loads project subagents is unverified. Appending the rules file as the system prompt gives the same rules with fewer moving parts.

## Decision
- **`review.yml`** runs on `pull_request` (opened, synchronize, reopened, ready for review), not on drafts or forks, with option 2:
  - Job `review` (`contents: read`, `pull-requests: read`): checks out the PR head without saved credentials, writes the change set to `.review-input/` (`meta.json`, `pr.diff`, `commits.txt`; pr-reviewer §13.1), and runs the action with `--append-system-prompt-file .claude/agents/pr-reviewer.md`, `--allowedTools Read,Grep,Glob`, Bash and every write and web tool disallowed, `--max-turns 40` and a JSON schema for Part A and Part B. pr-reviewer §13.5 tells the reviewer how it is run there.
  - **Hooks are off** (review round 1, #19 F1): the action restores `.claude/settings.json` from the base branch, but its hooks run `scripts/worklog-hook.sh` from the PR-head checkout, which would be PR code running in the job that holds the key, outside the tool restrictions. The run passes `--settings '{"disableAllHooks": true}'`, and a step first puts the base branch's copy of every hook script in place (fetched by the base commit), so a hook could only run the base's code. The helper itself is not changed or turned off (Owner, D-044). Tests check both.
  - Job `comment` (`pull-requests: write`, no model, no third-party action): posts Part A and Part B as one comment, marked so it is updated in place on each push. `@` in the model's text is broken with a zero-width space, so it can't notify anyone.
  - Key: repository secret `ANTHROPIC_API_KEY_REVIEW`. Without it, the job skips the review with a notice and succeeds.
  - Model: repository variable `REVIEW_MODEL`, default `claude-sonnet-5-5`.
  - The review is advisory: it is not a required status check.
- **`evals.yml`** reserves the triggers (`workflow_dispatch`; `pull_request` labelled `run-evals`, not from forks), `contents: read` and the secret name `ANTHROPIC_API_KEY_EVALS`. Until M6 it only prints a notice.
- `tests/unit/test_workflows.py` guards what must not drift (widened in review round 1, #19 F2): no `pull_request_target` or `workflow_run` trigger anywhere; `review.yml` runs only on `pull_request`; jobs with API keys skip forks; every checkout keeps no credentials; no expression inside a `run:` block; hooks are off for the reviewer; every action pinned by full SHA with a version comment, explicit read-only top-level permissions, package/OIDC/attestation writes only in the publish path, and the reviewer job's read-only token, tools and rules file.

## Consequences
- Easier: every PR gets an independent review in CI, with the same rules as the review loop, and a least-privilege setup that matches the operator notes better than the reviewer cloud session (`docs/review-loop.md` §4).
- Harder: a stacked PR's base is the PR below it, which the coder controls, so the rules come from there; only PRs based on `main` get rules from a protected branch, once the Owner protects it. The workflow file itself runs from the PR (as for any `pull_request` workflow), so a PR can change its own review; branch protection and the Owner's review are the control.
- The action refuses pull requests opened by bots unless they are allowed (`allowed_bots`); none are allowed.
- Owner actions (`docs/security.md` §1.5, §1.6): allow `anthropics/claude-code-action`; create the review and eval keys with spend caps and add them as `ANTHROPIC_API_KEY_REVIEW` and `ANTHROPIC_API_KEY_EVALS`; optionally set `REVIEW_MODEL`.
- How we would know this was wrong: a review that posts more than one comment per PR, a run that writes to the repository, a review with no findings where the reviewer session finds real ones, or a spend cap hit by reviews.

## Evidence
- `anthropics/claude-code-action` v1.0.298 (`bbf0250`, the commit the annotated tag points to): `action.yml` inputs and defaults (`allow_fork_prs` false, `restrict_untrusted_prs` true, `display_report` false, `show_full_output` false), `docs/security.md` (files restored from the base branch, including `--append-system-prompt-file`), `docs/solutions.md` and `docs/usage.md` (`--json-schema`, `structured_output`), read at the pinned commit on 2026-12-12.
- `actionlint` 1.7.12 with shellcheck reports no problems; `jq`'s zero-width-space rewrite was checked locally.
- **Not tested here:** a real run. It needs the secret. With no secret, the first run should skip with a notice.
