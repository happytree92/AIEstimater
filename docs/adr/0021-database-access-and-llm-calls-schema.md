# ADR-0021: Database access stack and the `llm_calls` schema

- Status: Accepted
- Date: 2026-12-11T21:55Z
- Decided by: Agent-proposed; accepted when PR #11 was merged (`bf4f52f`, 2026-12-12, by the reviewer session with the Owner's go-ahead, D-039)
- PR: #11 (squash commit `bf4f52f`)

## Context

M1 must record every model call in `llm_calls` (DEVELOPER_PLAN §10, §3.2 step 7). The plan fixes the stack: SQLAlchemy 2 (async), psycopg 3 and Alembic with expand/contract migrations (§6, §2.3). It also lists the table's key fields (§7.6).

Several details are still open:
- how migrations ship and run;
- which fields beyond §7.6 are needed;
- how readiness should treat the schema version so that rollback (app N−1 on schema N, §9.4) keeps working.

## Options considered

Running migrations:
1. **Migrations inside the package**, run through `python -m estimator.db.migrate`, with a synchronous psycopg engine. Pros: the image needs no `alembic.ini`, and migrations need no event loop. Cons: a small wrapper module.
2. An `alembic.ini` at the repo root, plus the Alembic CLI in the image. Cons: the configuration has to be copied into the image, and configparser mangles `%` in URLs.

Readiness and schema version:
1. **Ready at head or at an unknown (newer) revision; not ready when behind.** Pros: rollback stays ready. Cons: a garbage revision would also count as "newer".
2. Ready only at exactly head. Cons: a rollback to N−1 would report not ready and could block it.

Status columns:
1. **Text plus application enums.** Pros: new values need no migration. Cons: the database doesn't enforce the values.
2. `CHECK` constraints or PostgreSQL enums. Cons: every new value needs a migration, and enum changes are awkward under expand/contract.

## Decision

- **Dependencies:**

| Package | Version | Licence | Why |
|---|---|---|---|
| sqlalchemy[asyncio] | 2.1.10 | MIT | ORM and async engine (plan §6). The asyncio extra pulls greenlet 3.5.6 (MIT AND PSF-2.0). |
| psycopg[binary] | 3.3.10 | LGPL-3.0-only | PostgreSQL driver, sync and async (plan §6). The binary wheel bundles libpq. |
| alembic | 1.20.1 | MIT | Migrations (plan §6). Pulls Mako (MIT). |

- psycopg is LGPL-3.0. We import it unmodified as a separate library, which the LGPL allows whatever licence the project chooses. Note it for §13 Q3 (licence).
- Migrations live in `estimator/db/migrations` and are run with `python -m estimator.db.migrate upgrade|downgrade|current|head`. The M2 `migrate` service runs `upgrade`. Developers can also use `uv run alembic …` through `[tool.alembic]` in `pyproject.toml`.
- Revision IDs are sequential (`0001`, `0002`, …).
- `llm_calls` holds the §7.6 fields, plus:

| Added field | Why |
|---|---|
| `request_id` | Links a row to the API's request logs |
| `profile_version` | The "prompt version" required by §3.2 step 7 |
| `served_model` | Refusal fallbacks can answer with another model (ADR-0020) |
| `provider_request_id` | Anthropic support and debugging |
| `user_ref`, `conversation_ref` | Open WebUI user and chat IDs, when forwarded (§7.1) |
| `stream` | Streaming flag |
| `status` | ok, refusal, error, timeout or cancelled |
| `stop_reason`, `error_type` | Why the call ended |
| `cache_read_input_tokens`, `cache_creation_input_tokens` | Cost accuracy in M6 |
| `ttft_ms` | Streaming latency |

- `estimate_id` exists without a foreign key; the key is added in an expand migration when `estimates` exists (M5). `engine_version` is added the same way in M5.
- Strings are `TEXT`. Status and purpose are application enums, with no database constraints. `est_cost` is `NUMERIC(12,6)` USD and stays empty until M6.
- `/readyz` gains two checks:
  - `database`: `SELECT 1`, with a 5-second connect timeout.
  - `migrations`: uses the readiness rule above.
- A failed `llm_calls` write is logged and swallowed. The answer has already been sent, so failing the request afterwards would not recover the row.
- External services are created in `build_services(settings)` and passed to `create_app`. Tests pass in-memory fakes instead.

## Consequences

- Easier:
  - The image runs migrations without extra configuration.
  - The integration tests catch any model change that lacks a migration.
  - Rollback keeps `/readyz` green.
- Harder: an unknown revision is treated as newer. If someone writes a bogus `version_num`, readiness won't catch it. The `migrate` service and `current` command will.
- Follow-up:
  - M2 CI runs the integration tests against a PostgreSQL service container, with `ESTIMATOR_TEST_DATABASE_URL` set and `CI=true`, so skipping becomes failing.
  - M3 adds the database roles.
  - M5 adds `engine_version` and the `estimate_id` foreign key.
  - M6 fills `est_cost`.
  - The Owner decides a retention period for `llm_calls` (it holds prompts).
- How we would know this was wrong: lost `llm_calls` rows show up in the logs as `llm_call_record_failed`. If that happens, a durable outbox becomes worth its cost.

## Evidence

- PyPI, checked 2026-12-11:
  - SQLAlchemy 2.1.10 (2026-12-04): cp315 wheels.
  - psycopg-binary 3.3.10 (2026-12-08): cp315 wheels.
  - alembic 1.20.1 (2026-10-22).
  - greenlet 3.5.6: cp315 wheels.
- Local verification on PostgreSQL 16:
  - `upgrade head → downgrade base → upgrade head` works.
  - `alembic check` reports no drift.
  - Readiness is ready at head and at an unknown newer revision, and not ready when unmigrated.
  - 80 tests pass at 100 % coverage.
