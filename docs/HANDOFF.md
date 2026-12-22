# Handoff: start here

Last updated 2026-12-22 UTC · Release **0.8.1** · Next **0.9.0 preparation**

Read [AGENTS.md](../AGENTS.md), [CLAUDE.md](../CLAUDE.md), the
[founding plan](DEVELOPER_PLAN.md), [roadmap](chat-plan.md) and
[0.9.0 acceptance plan](plan-0.9.0.md). The owner chose the build order
in D-078. Use medium reasoning by default and keep routine reviews focused.
Use synthetic fixtures only. Keep shop data, credentials and deployment
configuration out of GitHub. **Do not deploy to the owner's server.**

## 1. Current state

| Item | Verified state |
| --- | --- |
| Released code | [v0.8.1](https://github.com/happytree92/AIEstimater/releases/tag/v0.8.1) at `12fe649` through [#37](https://github.com/happytree92/AIEstimater/pull/37) and [#38](https://github.com/happytree92/AIEstimater/pull/38) |
| Container | `ghcr.io/happytree92/estimator:0.8.1`. Index and both linux/amd64 and linux/arm64 signatures verified along with workflow provenance. No deployment. |
| Storage | Alembic head `0008`. No migration in 0.8.1. Keep older writers offline. |
| Verification | 498 Python tests, four JavaScript tests, three scripted jobs, 100% engine coverage. Synthetic Chromium and PostgreSQL correction workflow passed. |
| Planning | [#39](https://github.com/happytree92/AIEstimater/pull/39) carries the 0.9.0 plan and handoff. Check its merge status before starting. [#18](https://github.com/happytree92/AIEstimater/pull/18) is historical M3 documentation. Preserve newer records when reconciling it. |

0.8.0 introduced grouped research and controlled OpenAI component review
([ADR-0035](adr/0035-component-review.md), #35 and #36). Only approved
categories go to the optional second call, with web tools disabled.
0.8.1 added [private invoice corrections](workspace.md#correct-or-reprocess-a-pair)
and reprocessing ([ADR-0037](adr/0037-invoice-reviews.md)). Withdraw approval
before editing. Preserve original PDFs, frozen exports and prior reviews.
Fresh extraction clears classifications. Require fresh approval and reject
stale evidence by edition. One outcome per chain can inform other jobs.

## 2. Next action

Start from the latest main on a new branch. If #39 is still open, read
its docs from `docs/prepare-0.9.0`. Do not start from the older service branch.

1. Reproduce the [release baseline](plan-0.9.0.md#baseline-at-12fe649).
   Start with `test_reprocess_and_reclassify` and
   `test_reprocess_export_rejects_conflicts` in
   [the integration suite](../tests/integration/test_workspace.py).
2. Trace a corrected synthetic invoice from review to search, templates,
   missing work, labour and evaluation. Prove that a stale selection fails
   after withdrawal, correction and reapproval, even with the same pair ID.
   Check both pair ID and edition through draft save and component review.
3. Follow the [acceptance matrix](plan-0.9.0.md#acceptance-matrix). Preserve
   explicit owner confirmation, local pricing and deterministic arithmetic.
   No live accuracy, time savings or production readiness have been established.

### Unpublished service research

`feat/technical-estimates` is local only. Its four commits start at
`v0.8.0` and end at `21a3356fe61eded1391df564015223700b162e9f`.
A normal GitHub clone will not contain it. [ADR-0036](adr/0036-service-research.md)
and D-077 preserve the scope. If a transfer bundle accompanies this handoff,
use a clone containing v0.8.0, with the bundle outside the repository.

```sh
git bundle verify ../technical-estimates-21a3356.bundle
git fetch ../technical-estimates-21a3356.bundle refs/heads/feat/technical-estimates
git rev-parse FETCH_HEAD
```

Check that the full SHA matches before creating a local branch from FETCH_HEAD.
If the bundle is absent, continue the retrieval tests independently. Keep
service research separate until reviewed. A trial merge against 0.8.1
identified conflicts in the workspace integration tests, handoff, ADR index,
API, architecture, audit log and decision guide. Keep both test sets,
preserve approval editions and avoid duplicating decision records.

The candidate proposes engine clarification, cited capacity, oil grade,
filter codes and labour time. Exact inventory codes still need compatible
units. The owner checks the source content before applying measurements.
Three reviews led to fixes. The final combined-labour and confirmation-reset
fixes passed local tests but still need independent review. The browser run
used a simulated provider. No approval to publish that branch was inferred.

## 3. Waiting on the Owner

No owner input is needed to begin synthetic retrieval tests. Before
deployment testing, remind the owner and wait for authorization under D-045.
A release never authorizes deployment. The following remain separate gates.

- Confirm provider access, spending limits and pinned profiles before
  paid testing. Use dedicated capped credentials. Keep private evaluation
  and pilot timing outside the public repository.
- Before production, confirm access protections, review ownership, the
  Open WebUI Tether risk, backup policy and retention for `llm_calls`.
  Do not delete data by default. Rehearse rollback and a restore within
  the 1.0 window. Require owner sign-off.
- Reconcile proposed ADRs on tenancy, queueing, search and production access
  with [plan §13](DEVELOPER_PLAN.md#13-open-questions-for-the-owner).
  Keep the private admin upload workflow and existing automotive taxonomy.
  Leave missing or unsupported prices manual. Do not invent statistics rules.
- The [earlier owner checklist](https://github.com/happytree92/AIEstimater/blob/v0.8.1/docs/HANDOFF.md#3-waiting-on-the-owner)
  preserves the original M3 items. Recheck their status before relying on
  old settings. Never publish the private archive.

## 4. Resume checklist (fresh clone or container)

Check the repository-local anonymous Git identity and UTC settings per
[CLAUDE.md](../CLAUDE.md). Use uv 0.13.14 or later and a disposable
PostgreSQL test database per [README](../README.md). Set
`ESTIMATOR_TEST_DATABASE_URL` for the integration suite.

```sh
export TZ=UTC
git status -sb
git fetch origin main --tags
uv sync --locked
bash scripts/install-hooks.sh
uv run --locked pre-commit run --all-files
```

Run the baseline commands in the 0.9.0 plan. Follow
[the review loop](review-loop.md) and AGENTS.md. Run privacy, test and
image checks before two full independent release reviews. Fix findings
between passes and stop at the review cap. Check the actual PR and release
metadata, CI, signatures and provenance. The owner merges ordinary PRs.

## 5. Known gotchas

- GitHub reported one [moderate dependency alert](https://github.com/happytree92/AIEstimater/security/dependabot/1).
  The integration received HTTP 403 on the detail request. Verify its
  current status with authorized access. The 0.8.1 image scan passed the
  fixable high and critical gate with five medium, two low and one
  negligible finding. No link between these findings and the alert is known.
- The checked-in first-start stack pins 0.7.0. For the 0.8.1 image,
  follow the [generated Compose instructions](pilot.md#alternative-with-a-generated-compose-file).
- A signed image does not establish the version running on a host.
  Never run a schema downgrade against populated production storage.

## 6. Where things are

See the [decision guide](decision-guide.md), [ADR index](adr/README.md),
[append-only audit log](audit-log.md), [evaluation guide](../evals/README.md),
[security checklist](security.md) and [runbooks](runbooks/README.md).
The [founding milestones](DEVELOPER_PLAN.md#10-milestones) remain the
completion criteria. Open issues #2–#8 track M1–M7.
