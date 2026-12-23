# AI Estimator

**The goal: the owner of an auto shop describes a job in the chat and, within 5 minutes, has an accurate, professional quote ready to email.** The [goal and roadmap](GOAL.md) decide what gets built. This is an estimator. It is not shop management, invoicing or accounting software.

Today the chat builds a quote from the shop's parts list and approved past jobs, and a deterministic engine calculates the totals. The [estimate workspace](docs/workspace.md) is the back office for settings, imports, edits and the customer PDF. A real AI has run it with invented records: the small jobs finished, and the big ones didn't. **Don't use it for real quotes or real customer records yet.** The [roadmap](docs/ROADMAP.md) says what comes first.

The assistant groups proposed changes and labels local evidence. Optional OpenAI component review can use a second call without web access. See [data boundaries](docs/workspace.md#data-boundaries).

Admins can [correct invoice classifications and reprocess stored PDFs](docs/workspace.md#correct-or-reprocess-a-pair) before approving reuse.

## First deployment

Use the **[Docker pilot guide](docs/pilot.md)** and [first-start stack](compose.first-start.yaml) for a private shop trial.
It runs the estimating workspace and PostgreSQL without an AI key.
The optional research overlay enables external requests. Use invented
records only. Real ones wait for milestone 5 of the [roadmap](docs/ROADMAP.md).

| Task | Guide |
| --- | --- |
| Install with Portainer, update, back up or restore | [Portainer guide](docs/portainer.md) |
| Install, connect Pangolin, update or recover | [Pilot operations](docs/pilot.md) |
| Upgrade from 0.8.x and test the chat | [Upgrade to 0.10.0](docs/upgrade-0.9.0.md) |
| Chat about a job and review proposed lines | [Estimating assistant](docs/workspace.md#estimating-assistant) |
| Preview revisions and confirm historical hours | [Revision workflow](docs/workspace.md#revise-a-draft) |
| Set rates, import inventory, check work and export | [Workspace guide](docs/workspace.md) |
| Check suggestions against confirmed invoices | [History evaluation](docs/workspace.md#testing-history-suggestions) |
| Run synthetic checks | [Evaluation guide](evals/README.md) |
| Contribute without exposing private data | [Privacy](docs/privacy.md) |

The pilot is for internal estimating. The owner reviews each quote and sends
the exported PDF. Live research quality and real-world time savings still
need validation. See [architecture](docs/architecture.md) for development context.

## Principles

- **The model never produces a number the user acts on.** Prices, quantities and totals come from `estimator.engine` and are traceable to source data ([ADR-0005](docs/adr/0005-deterministic-pricing-engine.md)).
- **Self-hosted and single-tenant.** One instance serves one organization. To share it, others run their own copy.
- **Private settings.** Store shop preferences in the database. Deployment variables are documented in [`.env.example`](.env.example).
- **No real data in the repository.** Tests and demos use synthetic data.

## Quickstart

This separate developer stack includes Open WebUI chat. It needs Docker with Compose, and an Anthropic API key with a spend limit.

1. Copy the example settings:

   ```bash
   cp .env.example .env
   ```

2. In `.env`, set every value in the **Docker Compose** section and set `ANTHROPIC_API_KEY`. Generate each password and key with `openssl rand -hex 32`.

   For the estimate workspace, also set two distinct passwords per [workspace setup](docs/workspace.md).

3. Start the stack:

   ```bash
   docker compose up --build
   ```

4. For estimates, open <http://127.0.0.1:8000/workspace/>. For chat, open <http://localhost:3000> and create an account. The first account becomes the admin.

5. Choose **Estimator** and send a message. Each answer is recorded in the `llm_calls` table:

   ```bash
   docker compose exec postgres psql -U postgres -d estimator -c "select ts, profile_id, status, output_tokens from llm_calls order by id desc limit 5"
   ```

Use synthetic data in development. Manage production separately through the private deployment repository.

## Development

Requirements: [uv](https://docs.astral.sh/uv/) 0.13.14 or later, git, bash. Docker from M1.

```bash
uv sync --locked
```

```bash
bash scripts/install-hooks.sh
```

```bash
uv run pytest
```

```bash
uv run ruff check && uv run ruff format --check
```

```bash
uv run mypy
```

```bash
uv run pre-commit run --all-files
```

uv installs the pinned Python version (see `.python-version`) on first use.

Run the API locally (JSON logs on stdout; `/docs` is served only when `ESTIMATOR_ENV=dev`):

```bash
ESTIMATOR_ENV=dev uv run uvicorn estimator.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

The endpoints are documented in [`docs/api.md`](docs/api.md). The API needs PostgreSQL: set `ESTIMATOR_DATABASE_URL`, `ESTIMATOR_API_KEY` and `ANTHROPIC_API_KEY` (see `.env.example`), then apply migrations:

```bash
uv run python -m estimator.db.migrate upgrade
```

Integration tests run against a disposable database (its schema is dropped and recreated):

```bash
ESTIMATOR_TEST_DATABASE_URL=postgresql+psycopg://postgres@localhost:5432/estimator_test uv run pytest
```

Picking up the work? Start with [`GOAL.md`](GOAL.md), then [`docs/HANDOFF.md`](docs/HANDOFF.md). Contributor and agent rules live in [`CLAUDE.md`](CLAUDE.md) and [the developer plan](docs/DEVELOPER_PLAN.md#2-rules-of-engagement). Decisions are recorded as [ADRs](docs/adr/).

## Repository map

| Path | What |
|---|---|
| `src/estimator/` | The application: `api`, `orchestrator`, `tools`, `engine`, `ingest`, `jobs`, `db`, `observability` |
| `tests/` | `unit/`, `integration/` (Postgres), `contract/` (recorded Open WebUI requests) |
| `profiles/`, `prompts/` | Generic example profiles and prompt templates |
| `evals/` | Eval harness and synthetic golden set |
| `scripts/` | Helper scripts, including the worklog hook |
| `docs/` | Developer plan, ADRs, security notes and runbooks |

## Licence

[PolyForm Strict 1.0.0](LICENSE.md) (ADR-0028). In short: you may use the software for noncommercial purposes, but you may not change it, build on it or redistribute it. Any other use needs the licensor's permission. The licence text is what counts.
