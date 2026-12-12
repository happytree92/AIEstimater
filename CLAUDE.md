# CLAUDE.md

**New session? Start with [`docs/HANDOFF.md`](docs/HANDOFF.md)**: current state, next action and the resume checklist.

Rules for coding agents in this repository. This is a condensed copy of [DEVELOPER_PLAN §2](docs/DEVELOPER_PLAN.md#2-rules-of-engagement). **The plan is the source of truth**: read it in full before your first change. If anything conflicts with a later instruction, stop and ask the Owner. Where the plan says **verify**, check current official docs for the pinned version.

## What this is

A self-hosted AI estimating assistant. Open WebUI is the chat UI. `estimator-api` exposes an OpenAI-compatible "Estimator" model. A deterministic pricing engine computes every number; the model only interprets, calls tools and explains.

## Core invariant

**The model never produces a number the user acts on.** Prices, quantities, rates, percentages, subtotals, tax and totals are computed by `estimator.engine`, returned through tool results and rendered by code. Tool schemas never accept a price from the model. A post-check strips model-written amounts that don't match engine output. See [ADR-0005](docs/adr/0005-deterministic-pricing-engine.md) and plan §7.4.

## Workflow

1. Never commit to `main`. Branch: `feat/…`, `fix/…`, `chore/…`, `docs/…`, `refactor/…`, `test/…`, `ci/…`.
2. One logical change per PR, ideally under ~400 changed lines (excluding lockfiles and generated files).
3. Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `refactor:`, `test:`, `ci:`, `build:`, `perf:`; `!` or `BREAKING CHANGE:` for breaking changes).
4. Every PR passes CI, adds tests for changed behaviour, updates docs, references its ADRs and fills in the PR template.
5. You never merge, approve or force-push. The Owner approves and merges.
6. Never bypass guardrails: no `--no-verify`, no skipped or disabled checks, no lowered coverage thresholds, no `# type: ignore[code]` / `# noqa: CODE` without a comment saying why.
7. Never rewrite published history, delete tags or packages, or change repository visibility.
8. No production access. You write code, config and runbooks; the Owner runs anything touching the VPS, secrets or GitHub settings.

## Anonymity and secrets (stop-the-line)

- No secrets in the repo, ever: keys, tokens, passwords, private keys, credentialed connection strings, signed URLs.
- No identifying information: no real person or company names, no email addresses except GitHub noreply, no domains, hostnames, IPs, internal paths, customer names or screenshots of real data. Use `example.com` / `*.example` for examples.
- Git identity is repo-local and anonymous (project handle + its GitHub noreply address). Commit with `TZ=UTC`. If `git config --local user.email` is not a noreply address, **stop and ask the Owner**.
- Configuration comes only from environment variables, each documented in `.env.example` with a safe placeholder.
- Real data never enters the repo or CI. Fixtures and demo data are synthetic (`scripts/seed_synthetic.py`, from M4).
- If you find a secret or identifying information in the repo **or its history**: stop and tell the Owner. Don't just delete it in a new commit.
- No tool attribution in commit messages or PR descriptions: no `Co-Authored-By` lines with a non-noreply email, no `Claude-Session:` trailers, no claude.ai session links and no "Generated with" footers (Owner decision D-035). The `commit-msg` hook enforces part of this.
- This applies to every file, issue, PR description and commit message.

## Engineering rules

- Money is `Decimal` (or integer cents), never `float`. Rounding rules live in `docs/data-model.md`.
- `estimator.engine` is pure: no I/O, network, database, clock or randomness. Versioned by `ENGINE_VERSION`.
- Pin everything: `uv.lock`; Docker images by digest; GitHub Actions and pre-commit hook repos by full commit SHA with a version comment. Never `latest` or a floating tag.
- New dependencies need a justification in the PR (why, maintenance, licence, alternatives). Prefer the standard library. **No third-party LLM gateway or proxy libraries** (ADR-0009).
- Type hints everywhere. `ruff` and `mypy` pass; mypy is `strict` for the whole package and must stay strict for `estimator.engine` and `estimator.tools`.
- Coverage: ≥ 95 % line and branch on `estimator.engine`, ≥ 80 % overall. Hypothesis property tests for engine arithmetic. Unit tests make no network calls; model calls are mocked.
- Migrations: Alembic only, expand/contract. App N−1 must run on schema N. Every migration has a working downgrade, or an ADR + MAJOR bump.
- Logging: structured JSON to stdout. Never log secrets or full prompt/response bodies (those go only to the `llm_calls` table).
- Keep it boring. No services, frameworks or abstractions ahead of need.

## Stop and ask the Owner when

- a change contradicts a decision in plan §4 or an Accepted ADR;
- you want a new container, external SaaS or paid dependency;
- it touches authentication, authorization, secrets, backups or data deletion;
- a migration is destructive or irreversible;
- a domain or data-model requirement is ambiguous (plan §13). **Do not invent the business taxonomy**;
- you would need real data, real credentials or production access;
- an action is irreversible;
- you've been blocked for ~30 minutes on the same problem.

Give a recommendation, the options with trade-offs and your default if there's no answer. Then work on something unblocked. The full procedure is in [`docs/decision-guide.md`](docs/decision-guide.md).

## Commands

```bash
uv sync --locked                    # install the pinned toolchain and dependencies
uv run pre-commit install           # once per clone
uv run pytest                       # tests + coverage (fails under 80 %)
uv run ruff check                   # lint
uv run ruff format                  # format
uv run mypy                         # type-check (strict)
uv run pre-commit run --all-files   # every hook, including gitleaks
docker compose up --build           # local stack: Open WebUI on localhost:3000 (needs .env)
```

Export `TZ=UTC` in your shell before committing.

## Repository map

| Path | What |
|---|---|
| `src/estimator/api/` | FastAPI app: health, OpenAI-compatible endpoint, admin API |
| `src/estimator/orchestrator/` | Profiles, tool loop, Anthropic client wrapper |
| `src/estimator/tools/` | Tool registry: JSON schema + typed handler per tool |
| `src/estimator/engine/` | **Pure** pricing logic, `ENGINE_VERSION` |
| `src/estimator/ingest/` | Extraction, validators, review workflow |
| `src/estimator/jobs/` | Queue interface + tasks (Procrastinate behind it) |
| `src/estimator/db/` | SQLAlchemy models, sessions, Alembic |
| `src/estimator/observability/` | `llm_calls` recorder, metrics |
| `profiles/`, `prompts/` | **Generic examples only.** Real ones live in the private deploy repo. |
| `evals/` | Eval harness + synthetic golden set |
| `tests/` | `unit/`, `integration/` (Postgres), `contract/` (recorded Open WebUI requests) |
| `scripts/` | `worklog-hook.sh`, later `seed_synthetic.py`, `entrypoint.sh` |
| `docs/` | Plan, ADRs, security, runbooks |
| `.claude/` | Worklog hooks (`settings.json`) and the `pr-reviewer` subagent (`agents/`) |

## Definition of Done (every PR)

- [ ] CI green (lint, types, tests, migration round-trip, secret scan, image build, vulnerability scan)
- [ ] Tests added or updated; coverage thresholds met
- [ ] Docs updated, including `.env.example` for any new variable
- [ ] ADR written if needed (plan §12.2: new dependency/service/provider, schema decision, security change, deviation from the plan, real alternatives, production profile/model change)
- [ ] No secrets or identifying information
- [ ] Automated reviewer comments addressed or answered
- [ ] Handoff updated (ADR-0018): `docs/HANDOFF.md` rewritten, a new entry appended to `docs/audit-log.md`, small decisions added to the register in `docs/decision-guide.md`
- [ ] Worklog entry: the session summary (plan Appendix 14.2) goes in the PR under **Worklog**

## Links

- [Handoff](docs/HANDOFF.md) · [Audit log](docs/audit-log.md) · [Decision guide](docs/decision-guide.md) · [Review loop](docs/review-loop.md)
- [Developer plan](docs/DEVELOPER_PLAN.md) · [ADRs](docs/adr/) · [ADR template](docs/adr/0000-template.md) · [Security](docs/security.md)
- Milestones: plan §10. Open questions for the Owner: plan §13.
