# Estimator — Developer Plan

| | |
|---|---|
| **Document version** | 0.1 (planning) |
| **Date** | 2026-12-11 |
| **Audience** | Coding agents (e.g. Claude Code) and human reviewers |
| **Authority** | Source of truth for rules, architecture and security. **[`GOAL.md`](../GOAL.md) wins on scope and order** (ADR-0041). Changes go through a PR plus an ADR. |
| **Owner** | "the Owner" — the human who approves PRs, holds all secrets and operates production |

> **Read §2 before writing any code, and the sections your task touches.** If anything here conflicts with a later instruction, stop and ask the Owner. If something here says **verify**, check the current official documentation for the version you are pinning — do not rely on memory (environment variable names, action versions and APIs change).

---

## Contents

1. [What we are building](#1-what-we-are-building)
2. [Rules of engagement](#2-rules-of-engagement)
3. [Architecture](#3-architecture)
4. [Decisions already made (seed ADRs)](#4-decisions-already-made-seed-adrs)
5. [Repositories and layout](#5-repositories-and-layout)
6. [Tech stack](#6-tech-stack)
7. [Component specifications](#7-component-specifications)
8. [Security baseline](#8-security-baseline)
9. [CI/CD and release chain](#9-cicd-and-release-chain)
10. [Milestones](#10-milestones)
11. [First steps](#11-first-steps)
12. [Documentation requirements](#12-documentation-requirements)
13. [Open questions for the Owner](#13-open-questions-for-the-owner)
14. [Appendices: templates](#14-appendices-templates)

---

## 1. What we are building

> **[`GOAL.md`](../GOAL.md) now defines the goal, the measures of success and what is not being built** (ADR-0041, 2026-12-22). This section is the original v1 scope, kept for context.

A **self-hosted AI estimating assistant**. Users chat with it in a web UI; it produces estimates grounded in the organization's own historical invoices. A deterministic pricing engine computes every number. The language model only interprets requests, calls tools and explains results.

### 1.1 Goals (v1)

- Chat-based estimating through a prebuilt web UI (Open WebUI).
- Ingest historical invoices into structured line items, with human review before data is trusted.
- Produce estimates where every price, quantity and total is computed by code and traceable to its source data.
- Pinned models and versioned instruction sets ("profiles") controlled through git, not through a UI.
- A clean, anonymous, public-ready repository: anyone can clone it and run it with their own configuration.
- A secure, boring release chain: PR → review → release → signed image → GitOps deploy → one-commit rollback.
- A complete decision log (ADRs) and a work/time log for the project.

### 1.2 Non-goals (v1)

- No multi-tenant SaaS. One instance serves one organization (see ADR-0015).
- No horizontal scaling, Kubernetes or multi-server setups. One VPS, Docker Compose, for the life of the project.
- No custom web front end. The UI is Open WebUI.
- No third-party integrations beyond the model provider.
- No fine-tuning, no local LLM hosting.

---

## 2. Rules of engagement

These rules are binding on every agent session. `CLAUDE.md` must contain a condensed copy of this section (see §11).

### 2.1 Workflow

1. **Never commit directly to `main`.** Work on a branch: `feat/…`, `fix/…`, `chore/…`, `docs/…`, `refactor/…`, `test/…`, `ci/…`.
2. **One logical change per PR.** Keep diffs reviewable (aim for under ~400 changed lines, excluding lockfiles and generated files). Split larger work.
3. **Conventional Commits** for every commit (`feat:`, `fix:`, `docs:`, `chore:`, `refactor:`, `test:`, `ci:`, `build:`, `perf:`; add `!` or a `BREAKING CHANGE:` footer for breaking changes). release-please builds the changelog and versions from these.
4. **Every PR** must: pass CI, include tests for changed behaviour, update affected docs, reference any ADR it creates or follows, and fill in the PR template (Appendix 14.3).
5. **The agent never approves its own work or force-pushes, and the Owner merges.** Two exceptions: a pull request the Owner names in writing (D-047), and an unattended run that the Owner turns on, under the rules in `docs/project/team.md` (D-096).
6. **Never bypass guardrails**: no `--no-verify`, no disabling or skipping CI checks, no lowering coverage thresholds, no `# type: ignore` / `noqa` without a comment explaining why.
7. **Never rewrite published history, delete tags, delete packages or change repository visibility.** Those are Owner-only actions.
8. **The agent has no production access.** It writes code, config and runbooks; the Owner executes anything that touches the VPS, secrets or GitHub settings (ADR-0016).

### 2.2 Anonymity and secrets — hard rules

Violating any of these is a stop-the-line event.

- **No secrets in the repository, ever**: API keys, tokens, passwords, private keys, connection strings with credentials, signed URLs.
- **No identifying information**: no real person or company names, no personal or work email addresses (GitHub noreply only), no domains, hostnames, IP addresses, internal paths, customer names, or screenshots of real data.
- **Git identity is repo-local and anonymous**: `user.name` = the project handle, `user.email` = that handle's GitHub noreply address. Commit with `TZ=UTC` so timestamps don't reveal a timezone. If the git identity isn't set this way, **stop and ask the Owner**.
- **Configuration comes only from environment variables.** Every variable is documented in `.env.example` with a safe placeholder value.
- **Real data never enters the repository or CI.** Test fixtures and demo data are synthetic and produced by `scripts/seed_synthetic.py`.
- **If you discover a secret or identifying information in the repository or its history: stop and tell the Owner.** Do not just delete it in a new commit; it needs rotation and an Owner decision about rewriting history.

### 2.3 Engineering rules

- **The model never produces a number the user acts on.** Prices, quantities, rates, percentages, subtotals, tax and totals are computed by `estimator.engine`, returned through tool results and rendered by code. The model may only refer to them. This is enforced by tests (§7.4) — treat it as the core invariant of the product.
- **Money is `Decimal` (or integer cents), never `float`.** Rounding rules are explicit and documented in `docs/data-model.md`.
- **The engine is pure.** `estimator.engine` has no I/O, no network, no database and no clock access; inputs in, results out. It is versioned with `ENGINE_VERSION`.
- **Pin everything.** Python dependencies go through `uv.lock`. Docker base images are pinned by digest. GitHub Actions are pinned by full commit SHA, with a version comment. Third-party images in the deploy repo are pinned by version and digest. **Never use `latest` or a floating tag.**
- **New dependencies need justification** in the PR: why it's needed, maintenance status, licence, alternatives considered. Prefer the standard library and existing dependencies. **No third-party LLM gateway or proxy libraries** (ADR-0009).
- **Type hints everywhere.** `ruff` and `mypy` must pass, with `mypy --strict` on `estimator.engine` and `estimator.tools`.
- **Tests:** at least 95 % line and branch coverage on `estimator.engine`, at least 80 % overall. Use property-based tests (Hypothesis) for engine arithmetic. Unit tests make no network calls; model calls are mocked. Evals are separate (§7.9).
- **Migrations:** Alembic only, using expand/contract. App version N−1 must run against schema N. Every migration has a working downgrade, or is explicitly marked irreversible with an ADR and a MAJOR version bump.
- **Logging:** structured JSON to stdout. Never log secrets, tokens, or full prompt or response bodies to stdout; those go only into the `llm_calls` table (§7.8).
- **Keep it boring.** Pick the simplest thing that meets the requirement. Do not add services, frameworks or abstractions ahead of need.

### 2.4 Stop and ask the Owner when…

- A change would alter or contradict a decision in §4.
- You want to add a container, an external SaaS or a paid dependency.
- The change touches authentication, authorization, secrets handling, backups or data deletion.
- A migration is destructive or irreversible.
- A domain or data-model requirement is ambiguous (see §13). **Do not invent the business taxonomy.**
- You would need real data, real credentials or production access to proceed.
- An action is irreversible (deleting tags or packages, force-pushing, making the repository public).
- You've been blocked for more than ~30 minutes of work on the same problem.

When you ask, give a recommendation, the options with trade-offs, and what you will do by default if there's no answer. Then work on something else that isn't blocked.

### 2.5 Definition of Done (every PR)

- [ ] CI green (lint, types, tests, migration round-trip, secret scan, image build, vulnerability scan).
- [ ] Tests added or updated; coverage thresholds met.
- [ ] Docs updated (§12), including `.env.example` for any new variable.
- [ ] ADR written if the change meets the ADR criteria (§12.2).
- [ ] No secrets or identifying information (self-checked against §2.2).
- [ ] Automated reviewer comments addressed or answered.
- [ ] Worklog entry for the session (§12.3).

---

## 3. Architecture

### 3.1 Runtime (Stage 1: one VPS, Docker Compose)

```mermaid
flowchart LR
  U[User browser] --> P[Pangolin server]
  P -- tunnel --> N[newt]
  subgraph VPS["VPS — Docker Compose"]
    N --> OW["open-webui :8080"]
    OW -- "OpenAI-compatible API (internal)" --> API["estimator-api :8000"]
    API --> PG[("postgres + pgvector")]
    W[estimator-worker] --> PG
    M["migrate (one-shot)"] --> PG
    OW --> PG
    D[doco-cd]
  end
  API -- Messages API --> A[Anthropic]
  W -- extraction --> A
  D -- polls --> DR[("private deploy repo")]
  D -- pulls images --> R[("GHCR")]
```

| Service | Image | Role | Port | Reachable by |
|---|---|---|---|---|
| `newt` | official, pinned | Outbound tunnel to the Owner's Pangolin server | none | outbound only |
| `open-webui` | official, pinned | Chat UI. Connects **only** to `estimator-api`. | 8080 (internal) | `newt` |
| `estimator-api` | ours (`MODE=api`) | OpenAI-compatible "Estimator" model, orchestrator, tools, engine, admin API | 8000 (internal) | `open-webui` |
| `estimator-worker` | ours (`MODE=worker`) | Background jobs: invoice extraction and validation | none | — |
| `migrate` | ours (`MODE=migrate`) | Runs once per deploy: backup both databases, then `alembic upgrade head` | none | — |
| `postgres` | `pgvector/pgvector`, pinned | Databases `estimator` and `openwebui`, each with its own role | 5432 (internal) | api, worker, migrate, open-webui |
| `doco-cd` | official, pinned | GitOps agent: polls the deploy repo and applies Compose | none | outbound only |

**No host ports are published in production.** The Pangolin resource targets `http://open-webui:8080` over the shared Docker network.

### 3.2 Request flow (estimating)

1. The user sends a message in Open WebUI with the model **"Estimator"** selected.
2. Open WebUI calls `POST /v1/chat/completions` on `estimator-api` with an internal bearer token.
3. The API loads the **profile** for that model (pinned model ID, prompt version, allowed tools, limits). It **ignores any client-supplied system prompt, tools or sampling parameters.**
4. The orchestrator runs a tool loop against the Anthropic Messages API. Tools call the engine and query the database.
5. The engine computes estimate lines and totals, each with provenance (source invoices, sample size, window).
6. The API streams the model's prose back over SSE, then **appends the engine-rendered estimate block** as the final content. Numbers in the block come only from the engine.
7. Every model call is recorded in `llm_calls` with the profile, prompt version, model ID, engine version, tokens and latency.

### 3.3 Ingestion flow

`upload → raw document stored (immutable, SHA-256 named) → job queued → worker extracts with a schema-bound model call → deterministic validators → status pending_review → Owner approves → promoted to canonical tables`

Nothing extracted by a model is used for pricing until a human approves it.

### 3.4 Release chain

```mermaid
flowchart LR
  A[Agent branch] --> B[PR] --> C["CI + Claude review"] --> D[Owner merges] --> E[release-please PR] --> F["Tag vX.Y.Z"] --> G["Publish signed image to GHCR"] --> H["Renovate PR in deploy repo"] --> I[Owner merges] --> J["doco-cd polls → migrate → services updated"]
```

**Rollback** = revert the version-bump commit in the deploy repo. doco-cd applies the previous version on its next poll.

---

## 4. Decisions already made (seed ADRs)

Decided in the planning session of **2026-12-11**. In M0 the agent writes each of these as an ADR file using the template (Appendix 14.1), with the context and rationale given here. **Accepted** ADRs are not reopened without the Owner. **Proposed** ADRs need the Owner to confirm them before the milestone that depends on them.

| ADR | Decision | Status | Rationale (short) |
|---|---|---|---|
| 0001 | Record decisions as ADRs (public, in the app repo). Keep the work/time log private (deploy repo). | Accepted | The Owner wants a full decision history; the time log is personal and stays out of the public repo. |
| 0002 | Two repositories: a public-ready **app repo** (code, generic examples) and a private **deploy repo** (real Compose, encrypted secrets, real prompts/profiles, worklog). | Accepted | Keeps the app repo anonymous and shareable. Rollback is a one-line revert in the deploy repo. |
| 0003 | Single VPS running Docker Compose for the life of the project. | Accepted | The workload is small; the scaling limits are model rate limits and cost, not CPU. |
| 0004 | Python + FastAPI + PostgreSQL (pgvector available). | Accepted | One language for the API, worker and engine; strong document/data tooling; same language as Open WebUI. |
| 0005 | A deterministic pricing engine owns every number; the model never produces one. | Accepted | Industry pattern for AI pricing and quoting. Prevents invented prices and makes estimates reproducible and testable. |
| 0006 | Structured line items first. Description matching starts with Postgres full-text search + `pg_trgm`; embeddings are deferred until evals show they're needed, and would then come from a local model in the worker. | Proposed | Similarity search on vectors is the wrong tool for numbers. Text search may be enough, avoids another provider, and keeps data on the VPS. |
| 0007 | Open WebUI as the front end, pinned to an exact release and hardened (§8.2). | Accepted | Python stack, single container, uses our Postgres. The Owner delegated this choice. Known risk: its 2026 security-advisory record, mitigated by isolation and prompt patching. |
| 0008 | The estimator is exposed to Open WebUI as an OpenAI-compatible **model**; prompts, model pins, tools and the provider key live only in `estimator-api`. | Accepted | Keeps prompts and pins in git and under evals. Open WebUI holds no provider key. The UI can be swapped out. |
| 0009 | No third-party LLM gateway; a thin in-app profile layer. | Accepted | Fewer moving parts. Self-hosted gateways have been supply-chain targets (two LiteLLM compromises in 2026). |
| 0010 | Release chain: Conventional Commits, release-please, SemVer, signed images with provenance on GHCR. | Accepted | Clean, automatic versioning; every deploy is an immutable, verifiable artifact. |
| 0011 | GitOps deploy: deploy repo + doco-cd (polling) + SOPS/age + Renovate. | Accepted | No inbound access to the VPS; secrets encrypted in git; version bumps arrive as reviewable PRs. |
| 0012 | Ingress through Pangolin with a Newt tunnel container; no published host ports. | Accepted | The Owner already runs Pangolin. Nothing on the VPS listens publicly. |
| 0013 | Background jobs run from the same image in worker mode, with a Postgres-backed queue (Procrastinate) behind a small `jobs` interface. | Accepted (library: Proposed) | No Redis. Procrastinate is MIT-licensed and Postgres-only, but is looking for maintainers; the interface allows swapping to a hand-rolled `SKIP LOCKED` queue. |
| 0014 | An eval suite gates every change to prompts, profiles, model IDs and the orchestrator. | Accepted | Pinned models still get retired; evals let model upgrades happen on our schedule, with evidence. |
| 0015 | Single-tenant: one instance per organization. "Sharing" means others run their own copy. | Proposed | Avoids tenant isolation complexity. Must be confirmed before M4 because it shapes the schema. |
| 0016 | Agents have no production access; the Owner runs production steps from runbooks. | Proposed | Least privilege, and forces runbooks to be complete and tested. |

---

## 5. Repositories and layout

### 5.1 App repo (public-ready) — `estimator`

```
estimator/
├── .claude/
│   └── settings.json            # project hooks (worklog). No secrets, no personal paths.
├── .github/
│   ├── workflows/
│   │   ├── ci.yml
│   │   ├── review.yml           # Claude reviewer
│   │   ├── release-please.yml
│   │   ├── publish.yml          # on tag: build, sign, attest, push to GHCR
│   │   └── evals.yml            # manual / label-triggered
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── ISSUE_TEMPLATE/
├── .pre-commit-config.yaml
├── .env.example
├── .gitignore
├── CLAUDE.md
├── README.md
├── LICENSE                      # Owner decision (§13 Q3)
├── CHANGELOG.md                 # generated by release-please — do not edit by hand
├── Dockerfile                   # one image; MODE=api|worker|migrate
├── compose.yaml                 # local/dev example: open-webui, api, worker, migrate, postgres
├── pyproject.toml
├── uv.lock
├── src/estimator/
│   ├── settings.py              # pydantic-settings; env vars only
│   ├── api/                     # FastAPI app: health, openai_compat, admin
│   ├── orchestrator/            # profiles, tool loop, Anthropic client wrapper
│   ├── tools/                   # tool registry: each tool = JSON schema + handler
│   ├── engine/                  # PURE pricing logic, ENGINE_VERSION
│   ├── ingest/                  # extraction, validators, review workflow
│   ├── jobs/                    # queue interface + task definitions
│   ├── db/                      # SQLAlchemy models, session, alembic/
│   ├── observability/           # llm_calls recorder, metrics helpers
│   └── cli.py                   # `estimator ingest|review|eval|stats|seed`
├── profiles/                    # EXAMPLE profiles (generic)
├── prompts/                     # EXAMPLE prompt templates (generic)
├── evals/                       # harness + synthetic golden set
├── scripts/
│   ├── seed_synthetic.py
│   ├── worklog-hook.sh
│   └── entrypoint.sh
├── tests/
│   ├── unit/
│   ├── integration/             # uses a Postgres service container
│   └── contract/                # recorded Open WebUI request fixtures
└── docs/
    ├── DEVELOPER_PLAN.md        # this file
    ├── architecture.md
    ├── data-model.md
    ├── api.md                   # OpenAI-compatible contract + admin API
    ├── prompts-and-profiles.md
    ├── security.md
    ├── adr/
    │   ├── 0000-template.md
    │   └── 0001-….md …
    └── runbooks/
        ├── deploy.md
        ├── rollback.md
        ├── restore-backup.md
        ├── rotate-secrets.md
        ├── upgrade-open-webui.md
        ├── user-access.md
        └── incident-first-steps.md
```

### 5.2 Deploy repo (private) — `estimator-deploy`

```
estimator-deploy/
├── compose.yaml                 # production: every image pinned by version + digest
├── .doco-cd.yml                 # doco-cd deployment config (verify schema for pinned version)
├── .sops.yaml                   # age recipients
├── secrets/
│   ├── estimator.enc.env        # SOPS-encrypted
│   ├── openwebui.enc.env
│   ├── postgres.enc.env
│   └── newt.enc.env
├── config/
│   ├── profiles/                # REAL profiles (mounted read-only into estimator-api)
│   └── prompts/                 # REAL prompt templates
├── renovate.json
├── worklog/
│   ├── sessions.csv             # automatic, from the Claude Code hook
│   └── YYYY-MM.md               # session summaries
└── README.md                    # pointers to the app repo runbooks
```

---

## 6. Tech stack

Pin exact versions when implementing. Record the chosen versions in the relevant ADR or PR. **Verify** current stable releases; don't assume.

| Area | Choice | Notes |
|---|---|---|
| Language | Python (latest stable CPython supported by all dependencies) | Record the version in the M0 ADR |
| Packaging | `uv` with `uv.lock` | Reproducible installs in the Docker build |
| Web | FastAPI + Uvicorn | Async; SSE streaming for chat |
| Settings | `pydantic-settings` | Env vars only; fail fast on missing required config |
| Database | PostgreSQL via the `pgvector/pgvector` image | `pg_trgm` + full-text search first (ADR-0006) |
| ORM / migrations | SQLAlchemy 2.x (async) + psycopg 3 + Alembic | Expand/contract migrations |
| Jobs | Procrastinate behind `estimator.jobs` | ADR-0013 |
| Model provider | Anthropic Messages API, official Python SDK | Tool use + structured outputs |
| Logging | `structlog` (JSON) | |
| Testing | pytest, pytest-asyncio, Hypothesis, coverage | |
| Quality | ruff (lint + format), mypy | |
| Hooks | pre-commit (ruff, mypy, gitleaks, detect-private-key, check-added-large-files, end-of-file-fixer) | |
| Front end | Open WebUI, official image | Exact release + digest |
| Ingress | Newt container → Owner's Pangolin | |
| Deploy | doco-cd, SOPS + age, Renovate | |
| CI | GitHub Actions (pinned SHAs) | |
| Registry | GHCR | |
| Signing | cosign (keyless) + GitHub build provenance attestations | |

**Example profile models** (the Owner confirms in §13 Q9): chat profile `claude-sonnet-5-5`; extraction profile `claude-haiku-5-5`. Use exact model ID strings, never aliases.

---

## 7. Component specifications

### 7.1 OpenAI-compatible endpoint (`estimator.api.openai_compat`)

- `GET /v1/models` lists the enabled profiles as models (e.g. `estimator`, `estimator-tasks`).
- `POST /v1/chat/completions` supports `stream: true` (SSE: `data: {chunk}\n\n`, terminated by `data: [DONE]`) and `stream: false`.
- Auth: `Authorization: Bearer <ESTIMATOR_API_KEY>`. This is an internal key shared only with Open WebUI. Compare in constant time.
- **The server owns the system prompt, tools, model and sampling.** Drop client system messages and ignore client `tools`, `temperature`, `top_p`, `max_tokens`. Keep only user/assistant turns.
- Contract tests replay **recorded Open WebUI requests** (`tests/contract/`) for the pinned Open WebUI version. Re-record them whenever Open WebUI is upgraded.
- **Background task calls:** Open WebUI makes extra model calls (chat titles, tags, follow-up suggestions, autocomplete). These must not run the full tool loop. Expose a cheap, tool-less `estimator-tasks` profile and set it as Open WebUI's task model, or disable those features. **Verify** the setting names for the pinned version.
- If Open WebUI can forward user identity headers (**verify**), record the user on each estimate for auditing.

### 7.2 Profiles (`estimator.orchestrator.profiles`)

A YAML file per profile, loaded at startup and validated with Pydantic:

```yaml
id: estimator
version: 3                     # bump on any change
display_name: Estimator
model: claude-sonnet-5-5       # exact model ID, never an alias
max_tokens: 4096
temperature: 0.2
system_prompt: prompts/estimator.v3.md
tools: [search_similar_jobs, get_price_stats, create_estimate, add_line, remove_line, get_estimate]
limits:
  max_tool_iterations: 8
  request_timeout_s: 120
  max_input_tokens: 60000
```

- The SHA-256 of the profile plus its prompt file is computed at load time and stored on every `llm_calls` row and estimate.
- Real profiles and prompts live in the deploy repo (`config/`) and are mounted read-only. The app repo ships only generic examples.

### 7.3 Orchestrator (`estimator.orchestrator`)

- Runs a tool loop with a hard iteration cap, a per-request timeout and a token budget from the profile.
- Tool errors go back to the model as tool results marked as errors. They never crash the request.
- **The model can never run arbitrary SQL or code.** Tools are a fixed, typed allowlist.
- Retries with backoff on provider 429/5xx errors; surfaces a clean error to the UI on final failure.

### 7.4 Tools and the numbers invariant (`estimator.tools`)

v1 tools (names are illustrative; finalize in M5):

| Tool | Purpose |
|---|---|
| `search_similar_jobs(query, filters)` | Find comparable past jobs or invoices by description and filters |
| `get_price_stats(item_key or description, window, filters)` | Median, p25, p75, n, most recent, with outliers removed (rule documented) |
| `create_estimate()` | Start a draft estimate and return its ID |
| `add_line(estimate_id, item_key, quantity, unit, note)` | Add a line; the **engine** prices it |
| `remove_line(estimate_id, line_id)` | Remove a line |
| `get_estimate(estimate_id)` | Engine-computed estimate with provenance |

**The numbers invariant, enforced:**
1. Only engine results contain monetary values. Tool schemas never accept a price from the model.
2. The final response appends an **engine-rendered estimate block** after the model's prose.
3. A post-check scans the model's prose for currency amounts. Any amount not exactly equal to a value in the engine output for this request is stripped and replaced with a pointer to the estimate block, and the event is logged.
4. Tests cover: a model that tries to state a total, a model that rounds differently, and a model that invents a line price. All three must be neutralized.
5. If the sample size for an item is below `MIN_SAMPLES` (configurable), the engine flags the line **"needs manual price"** instead of guessing.

### 7.5 Engine (`estimator.engine`)

- Pure functions, typed inputs and outputs, `Decimal` throughout, explicit rounding policy, `ENGINE_VERSION` constant.
- Every computed value carries **provenance**: source invoice line IDs, statistics window, n, outlier rule applied.
- Covered by Hypothesis property tests: totals equal the sum of lines, adding then removing a line leaves the estimate unchanged, the result doesn't depend on line order, and rounding is idempotent.

### 7.6 Data model (generic — confirm the domain in §13 Q1 before M4)

| Table | Key fields |
|---|---|
| `source_documents` | id, sha256 (unique), original_filename, mime, storage_path, uploaded_at, uploaded_by, status |
| `invoices` | id, source_document_id, invoice_date, customer_ref (pseudonymous — §13 Q8), subtotal, tax, total, status (`extracted` / `pending_review` / `approved` / `rejected`), review_notes |
| `invoice_lines` | id, invoice_id, raw_description, item_key (nullable FK), category, quantity, unit, unit_price, line_total |
| `items` | key, name, unit, category, aliases (text[]) — the catalog. **Taxonomy defined by the Owner.** |
| `estimates` | id, created_at, created_by, profile_id, profile_hash, model_id, engine_version, status, conversation_ref |
| `estimate_lines` | id, estimate_id, item_key, quantity, unit, unit_price, line_total, flags, provenance (JSONB) |
| `llm_calls` | id, ts, purpose, profile_id, profile_hash, model_id, input_tokens, output_tokens, latency_ms, est_cost, request (JSONB), response (JSONB), estimate_id |

Money columns are `NUMERIC(12,2)` (or integer cents). Document the choice in `docs/data-model.md`, with a Mermaid ER diagram.

### 7.7 Ingestion (`estimator.ingest`)

- **v1 entry points:** the CLI `estimator ingest <path>` and an authenticated admin API endpoint. The upload UI is an open question (§13 Q6).
- Raw files are stored immutably under their SHA-256. Duplicates are detected and rejected.
- **Extraction** uses a schema-bound model call (tool use with a strict JSON schema) and the extraction profile.
- **Validators** (deterministic):
  - `quantity × unit_price ≈ line_total` (within a tolerance)
  - the sum of the lines plus tax ≈ the total
  - dates are plausible
  - currency is consistent
  - required fields are present
- Any validator failure sets `pending_review` and records the reasons. **Everything** waits for human approval in v1.
- **Review:** in v1 this is done through the CLI (`estimator review`) or the admin API. A side-by-side review page can come later.

### 7.8 Observability

- `GET /healthz` (process alive) and `GET /readyz` (database reachable, migrations at head, profiles loaded).
- The `llm_calls` table is the source of truth for cost and debugging. `estimator stats` prints token spend by day, profile and model.
- FastAPI's `/docs` is **disabled in production**; it's available in dev only.
- No external observability stack in v1.

### 7.9 Evals (`evals/`)

- **Golden set:** cases of request plus expected outcome (expected line items, acceptable range for the total).
- **Metrics:** line-item recall and precision, absolute percentage error on the total, rate of the numbers-invariant guard firing (target 0), latency, cost.
- The app repo ships a **synthetic** golden set. The Owner keeps a **private** golden set built from real approved jobs, on the VPS or in the deploy repo.
- `estimator eval --profile <file> [--golden <path>]` prints a summary table and exits non-zero below thresholds.
- `evals.yml` runs on demand or when a PR has the `run-evals` label, using a CI API key with a spend limit.
- **Changes to profiles, prompts or model IDs in the deploy repo must include the eval summary in the PR description.**

---

## 8. Security baseline

### 8.1 Network and data

- No published host ports in production. Use separate Docker networks where practical (edge: newt ↔ open-webui; app: open-webui ↔ api; data: api / worker / migrate / open-webui ↔ postgres).
- **Separate Postgres roles:** `migrate` owns the estimator schema. `api` and `worker` get DML only. `openwebui` can reach only its own database.
- Encrypted nightly backups of both databases and the raw-document volume to an off-site target (§13 Q7). The `migrate` service also takes a pre-deploy dump.
- **Restore is rehearsed** before v1.0.0 and quarterly afterwards. Record the date in `docs/runbooks/restore-backup.md`.

### 8.2 Open WebUI hardening (verify every variable name for the pinned version)

- `ENABLE_PERSISTENT_CONFIG=false`, so environment variables, and therefore git, stay the source of truth instead of values saved in its database. **Verify** the behaviour.
- Sign-in through Microsoft Entra ID (OAuth/OIDC). Variables to verify include `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET`, `MICROSOFT_CLIENT_TENANT_ID`, `MICROSOFT_REDIRECT_URI`, `OPENID_PROVIDER_URL` and `WEBUI_URL`.
- `ENABLE_SIGNUP=false` turns off local sign-up. If `ENABLE_OAUTH_SIGNUP=true`, restrict **who** can sign in on the Entra side (app assignment required, assigned group only). New users default to a pending role (**verify** the variable).
- Disable direct connections, user-added tool servers, community sharing, the Ollama connection, and workspace tools/functions for non-admins (they run Python on the server).
- The only model connection is the internal OpenAI-compatible URL of `estimator-api`. **No provider keys in Open WebUI.**
- `WEBUI_SECRET_KEY` is set from secrets and never left at its default.
- **Patching:** subscribe to Open WebUI's GitHub security advisories. Security releases are merged within 7 days. Other upgrades follow `docs/runbooks/upgrade-open-webui.md`: read the release notes, back up, re-record the contract fixtures, upgrade, and smoke test.

### 8.3 Secrets

- SOPS + age in the deploy repo. The age private key exists only on the VPS, plus an offline backup kept by the Owner.
- **Separate Anthropic keys** for dev, CI review, CI evals and production, each with a spend limit set by the Owner.
- The VPS's GitHub access is a **read-only** token for the deploy repo plus a **package-read-only** token for GHCR. **Verify** whether a fine-grained token works for GHCR pulls; if not, use a classic token with only `read:packages`.
- Rotation procedure documented in `docs/runbooks/rotate-secrets.md`.

### 8.4 Supply chain

- Actions pinned by SHA. Images pinned by digest. Lockfiles committed.
- **Jobs that scan or test third-party code get no secrets.** Only `publish.yml` has `packages: write` and `id-token: write`, and only on tag events.
- If Trivy is used for image scanning, pin it by SHA. (A poisoned Trivy action was the entry point for the March 2026 LiteLLM compromise.) Grype is an acceptable alternative.
- Images are signed with cosign (keyless) and carry build-provenance attestations. Verifying signatures at deploy time is a v1.x stretch goal.
- No self-hosted GitHub runners (the repo may become public).

### 8.5 GitHub settings (Owner applies; agent provides the checklist in `docs/security.md`)

Branch protection on `main`:
- PR required, with the Owner's approval
- required status checks
- linear history
- no force-push or deletion

Also: secret scanning with push protection, Dependabot alerts, 2FA on the account, and Actions restricted to pinned, allowed actions.

---

## 9. CI/CD and release chain

### 9.1 Workflows

| Workflow | Trigger | Does | Permissions |
|---|---|---|---|
| `ci.yml` | PR, push to `main` | ruff, mypy, pytest (Postgres service container), Alembic round-trip (`upgrade head → downgrade base → upgrade head`), gitleaks, Docker build (no push), image vulnerability scan | `contents: read` |
| `review.yml` | PR opened / synchronized | `anthropics/claude-code-action` (pinned SHA) reviews against `CLAUDE.md` and the checklist in Appendix 14.4 | `contents: read`, `pull-requests: write`; secret: review-only API key |
| `release-please.yml` | push to `main` | Maintains the release PR; on merge, creates the tag and GitHub release | `contents: write`, `pull-requests: write` |
| `publish.yml` | tag `v*` | Builds the image; tags `X.Y.Z`, `X.Y`, `sha-<short>`; pushes to GHCR; SBOM + provenance attestation; cosign sign | `contents: read`, `packages: write`, `id-token: write`, `attestations: write` |
| `evals.yml` | manual, `run-evals` label | Runs evals on the synthetic set | secret: eval API key with a spend cap |

### 9.2 Versioning

- SemVer. Stay on `0.x` until the v1 milestones are complete; `1.0.0` marks the first production-ready release.
- **MAJOR:** irreversible migration, breaking change to the env/config contract, or breaking change to the API contract.
- **MINOR:** new feature or backward-compatible schema expansion.
- **PATCH:** fixes.

### 9.3 Deploy (deploy repo)

1. Renovate opens a PR bumping the `estimator` image (and Open WebUI, Postgres, Newt and doco-cd on their own schedules). **Never auto-merge majors or Open WebUI.** Whether estimator patches may auto-merge is §13 Q10 (default: no).
2. The Owner merges.
3. doco-cd polls the deploy repo, decrypts SOPS secrets, and applies Compose.
4. `migrate` runs first (`depends_on: condition: service_completed_successfully`): it dumps both databases, then runs `alembic upgrade head`.
5. Changed services restart. The Owner runs the smoke test from `docs/runbooks/deploy.md`.

### 9.4 Rollback

Revert the version-bump commit in the deploy repo. Thanks to expand/contract, version N−1 runs on schema N. If a release was marked irreversible, follow `restore-backup.md` using the pre-deploy dump.

---

## 10. Milestones

**[`GOAL.md`](../GOAL.md) holds the current roadmap (ADR-0041, 2026-12-22).** Its
milestones 0 to 9 replace everything in this section, which is kept for reference.
Don't plan work from the lists below.

**Delivery order proposed 2026-12-14 (D-059, ADR-0032).** Validate M3
separately. Pull manual pricing forward. Keep the existing API and chat
available. The milestone numbers below remain historical references.

1. Manual preview, editable automotive drafts, immutable export revisions
   and a single itemized PDF. Confirm labour and unresolved prices first.
2. Catalogue import, parts search, active permitted research and assisted
   drafts. Preserve owner edits and keep alternatives internal. Only items
   added to the quote persist. Never modify the imported catalogue.
3. Original estimate and invoice pairs, technical documents, separate
   verified application history, administration and reconciliation.
4. Time a real private pilot against the manual baseline, evaluate using
   held-out jobs and validate recovery before a production rollout.

ADR-0033 introduces the optional workspace alongside the existing chat UI.
See [workspace setup and limits](workspace.md) for the current development
preview. Production rollout and live provider evaluation are still pending.


Track each milestone as a GitHub milestone with issues. A milestone is done only when its Definition of Done is met.

| ID | Milestone | Deliverables | Definition of Done | Blocked by |
|---|---|---|---|---|
| **M0** | Bootstrap and guardrails | Repo skeleton (§5.1), `CLAUDE.md`, ADR template + ADRs 0001–0016, pre-commit, `.gitignore`, `.env.example`, PR/issue templates, worklog hook, security checklist for the Owner, GitHub issues for M1–M7 | Owner merges PR #1. `pre-commit run --all-files` passes. gitleaks is clean. | — |
| **M1** | Walking skeleton (local) | FastAPI with `/healthz`, `/readyz`, `/v1/models`, streaming `/v1/chat/completions` backed by a minimal tool-less profile; `compose.yaml` with open-webui + api + postgres; settings; structured logging; `llm_calls` recording | `docker compose up` → chat with "Estimator" in Open WebUI → streamed reply → row in `llm_calls`. Contract fixtures recorded. | M0 |
| **M2** | CI and release chain | All workflows in §9.1, release-please config, Claude review prompt, image build with `MODE` switch, `migrate` entrypoint | A merged `feat:` produces a release PR. Merging it tags `v0.1.0` and publishes a signed image with provenance. | M1 |
| **M3** | Production pipeline | Deploy repo scaffold (§5.2), prod `compose.yaml`, `.doco-cd.yml`, `.sops.yaml`, Renovate config, Newt service, Postgres roles, backup job, runbooks (deploy, rollback, restore, rotate-secrets, upgrade-open-webui, user-access) | The Owner deploys `v0.1.x` by merging a bump. A rollback is rehearsed. A restore is rehearsed. Open WebUI hardening checklist verified. | M2 + Owner (VPS, Pangolin resource, Entra app, keys) |
| **M4** | Data model and ingestion | Schema + migrations, synthetic seed generator, `estimator ingest` / `review` CLI, admin ingest API, extraction profile, validators, Procrastinate jobs | Synthetic invoices ingest end-to-end. Validators catch seeded errors. Nothing is promoted without approval. | M3, §13 Q1, Q2 (ADR-0015), Q8 |
| **M5** | Engine, tools, orchestrator | `estimator.engine` with property tests, the §7.4 tools, the tool loop, the estimate block renderer, the numbers guard | All invariant tests in §7.4 pass. An end-to-end estimate on synthetic data shows provenance for every line. | M4 |
| **M6** | Evals and observability | Eval harness + synthetic golden set + thresholds, `evals.yml`, `estimator stats`, cost tracking | `estimator eval` runs locally and in CI. Baseline results recorded in an ADR. | M5 |
| **M7** | Hardening → v1.0.0 | Threat model in `docs/security.md`, review of Open WebUI settings, dependency audit, docs complete, a load sanity check (a handful of concurrent chats) | The Owner signs off and tags `1.0.0`. Restore rehearsed within the last 30 days. | M6 |

---

## 11. First steps

### 11.1 Agent — first session (M0)

1. **Read this whole document.** In the PR description (not in chat), write a 5–10 line summary of your understanding, including the numbers invariant and the anonymity rules.
2. **Check the environment:**
   - `git config user.name` and `user.email` are set **repo-locally** to the project handle and its noreply address. If not, **stop and ask the Owner.**
   - Export `TZ=UTC` for the session.
   - Confirm `uv`, `docker`, `pre-commit` and `gitleaks` are available, and record their versions in the worklog.
3. Create the branch `chore/bootstrap`.
4. Create:
   - the skeleton (§5.1) with empty packages and placeholder tests
   - `pyproject.toml` + `uv.lock`
   - `.gitignore` (Python, `.env*` except `.env.example`, `data/`, `*.dump`, `*.sql.gz`, IDE files)
   - `.env.example`
   - `.pre-commit-config.yaml`
5. Write `CLAUDE.md`: a condensed §2, the commands (`uv run pytest`, `uv run ruff check`, `uv run mypy`, `docker compose up`), the repo map, and links to this plan and the ADRs. Keep it under ~150 lines.
6. Write `docs/adr/0000-template.md` (Appendix 14.1) and ADRs **0001–0016** from §4.
7. Add the worklog hook (§12.3): `scripts/worklog-hook.sh` and `.claude/settings.json` with `SessionStart` and `SessionEnd` command hooks. The script **does nothing** unless `ESTIMATOR_WORKLOG_FILE` is set, so the public repo contains no personal paths.
8. Add `.github/PULL_REQUEST_TEMPLATE.md` (Appendix 14.3) and the issue templates.
9. Write `docs/security.md`, starting with the Owner's GitHub settings checklist (§8.5).
10. Create GitHub issues for M1–M7 from §10. **Issue text must follow §2.2** (no identifying information).
11. Run `pre-commit run --all-files` and gitleaks. Open **PR #1**. Write the worklog entry.
12. **Stop.** Wait for the Owner's review before starting M1.

### 11.2 Owner — parallel setup checklist

- [ ] Create the anonymous GitHub handle (2FA on), the **private** `estimator` repo (it can be made public later), and the **private** `estimator-deploy` repo.
- [ ] Apply the branch protection and security settings (§8.5).
- [ ] Set the repo-local git identity for the agent's working copy.
- [ ] Create Anthropic keys (dev, CI review, CI evals, prod) with spend limits. Add the CI keys as repository secrets.
- [ ] Answer §13 Q1, Q2 and Q8 before M4. Q3 is needed before going public (answered: ADR-0028).
- [ ] For M3: provision the VPS (Docker installed, firewall closed for inbound traffic except management), create the Pangolin site and resource, generate the age key, register the Entra app, and choose the backup target.

---

## 12. Documentation requirements

Documentation is part of the deliverable, not an afterthought. A PR that changes behaviour without updating the docs is not done.

### 12.1 Required documents

| Document | Location | Update when | Public? |
|---|---|---|---|
| `README.md` | app repo | Any user-facing change. Must include a quickstart that runs on synthetic data. | Yes |
| `CLAUDE.md` | app repo | Any change to rules, commands or layout. Must stay consistent with §2. | Yes |
| Developer plan | `docs/DEVELOPER_PLAN.md` | Only through a PR + ADR | Yes |
| Architecture | `docs/architecture.md` | Components, flows or networks change. Keep the Mermaid diagrams current. | Yes |
| Data model | `docs/data-model.md` | Any migration. ER diagram, money and rounding rules. | Yes |
| API contract | `docs/api.md` | Any endpoint change | Yes |
| Prompts and profiles | `docs/prompts-and-profiles.md` | Process changes: versioning rules, eval requirement | Yes |
| Security | `docs/security.md` | Any security-relevant change. Threat model by M7. | Yes |
| ADRs | `docs/adr/NNNN-kebab-title.md` | Per the criteria in §12.2 | Yes |
| Changelog | `CHANGELOG.md` | Automatic (release-please). Never edit by hand. | Yes |
| Runbooks | `docs/runbooks/*.md` | When an operational procedure changes. Each has a "Last rehearsed:" date. | Yes (generic) |
| `.env.example` | app repo | Every new or changed variable: description, default, required or optional | Yes |
| Worklog | deploy repo `worklog/` | Every agent session (§12.3) | **No** |

### 12.2 When to write an ADR

Write one for any of these:
- a new dependency, service or external provider
- a schema or data-model decision
- a security posture change
- any deviation from this plan
- a choice between real alternatives
- a change to profiles or models that ships to production (include the eval results)

**Rules:**
- Accepted ADRs are immutable. To change one, write a new ADR marked "Supersedes ADR-NNNN" and set the old one's status to "Superseded by ADR-MMMM".
- Timestamps are ISO 8601 in UTC.
- Record **who decided**: Owner, or agent-proposed and Owner-approved.
- Link the PR.

### 12.3 Work and time log

The Owner wants a record of how much time went into the project and how it was built. This is for information only.

**Automatic rows** come from the hook (`scripts/worklog-hook.sh`, wired to the `SessionStart` and `SessionEnd` hooks in `.claude/settings.json`):
- It reads the hook's JSON input on stdin.
- If `ESTIMATOR_WORKLOG_FILE` is set, it appends a CSV row: `utc_timestamp,event,session_id,reason,git_branch`.
- Otherwise it exits 0 silently. It must never block the session and always exits 0.
- The Owner points `ESTIMATOR_WORKLOG_FILE` at `estimator-deploy/worklog/sessions.csv`. That path goes in the Owner's local settings, never in the app repo.

**Session summary.** The agent writes one at the end of every session to `worklog/YYYY-MM.md` (Appendix 14.2) if it has access. Otherwise it puts the summary in the PR description under a **Worklog** heading, and the Owner copies it over.

**Seed entry (planning):**

```
## 2026-12-11 — Planning session (chat, outside the repo)
- Duration: (Owner to fill in)
- Done: requirements, architecture brainstorm, research on comparable stacks and on AI pricing patterns, review of scalability/upgrade paths, front-end selection, deploy design.
- Decisions: ADR-0001 … ADR-0016 (see DEVELOPER_PLAN.md §4).
- Next: M0 bootstrap by a coding agent.
```

### 12.4 Writing style for all docs

- Plain, short sentences. Lead with the answer. Commands in code blocks that can be copied and run as-is.
- Dates in ISO 8601 UTC. Reference decisions as `ADR-NNNN`.
- **§2.2 applies to every document, issue, PR and commit message.**

---

## 13. Open questions for the Owner

| # | Question | Needed before | Default if unanswered |
|---|---|---|---|
| Q1 | What is being estimated, and what is the line-item taxonomy (categories, units, labor vs material vs service)? | M4 | D-059: automotive parts, labour, services, materials, fees and customer-supplied items. Labour in hours. Preserve units on catalogue import. |
| Q2 | Confirm single-tenant per instance (ADR-0015). | M4 | Single-tenant |
| Q3 | Licence for public release (e.g. MIT, Apache-2.0)? | Making the repo public | **Answered 2026-12-12:** PolyForm Strict 1.0.0; the repository is published with a fresh history (ADR-0028) |
| Q4 | VPS CPU architecture and size? | M3 | **Answered 2026-12-12:** build `linux/amd64` and `linux/arm64`; testing starts on a local ARM64 machine (8 cores, 16 GB) behind a reverse proxy, then a VPS (D-050) |
| Q5 | Expected number of users; which Entra group gets access? | M3 | **Answered 2026-12-12:** Owner only for now (D-051) |
| Q6 | v1 invoice upload method: CLI/admin API only, or a small upload page exposed as a second Pangolin resource behind SSO? | M4 | Private admin upload page (D-059) |
| Q7 | Off-site backup destination? | M3 | **Answered 2026-12-12:** an S3-compatible bucket at another provider, encrypted before upload; the Owner picks the provider (D-049) |
| Q8 | Customer details on invoices: keep, pseudonymize or strip? | M4 | Private application storage only. Keep identifying fields out of research, model inputs and both repositories. |
| Q9 | Default models per profile and the monthly spend cap? | M1 / M3 | Examples in §6; caps set by the Owner on the keys |
| Q10 | May estimator **patch** releases auto-merge in the deploy repo? | M3 | **Answered 2026-12-12:** no (D-051) |

---

## 14. Appendices: templates

### 14.1 ADR template (`docs/adr/0000-template.md`)

```markdown
# ADR-NNNN: <short decision title>

- Status: Proposed | Accepted | Superseded by ADR-MMMM | Rejected
- Date: YYYY-MM-DDTHH:MMZ
- Decided by: Owner | Agent-proposed, Owner-approved
- PR: #<number>
- Supersedes: ADR-XXXX (if any)

## Context
What problem or force makes this decision necessary? Facts only.

## Options considered
1. Option A — pros / cons
2. Option B — pros / cons
3. Option C — pros / cons

## Decision
The chosen option, stated plainly.

## Consequences
What becomes easier, what becomes harder, what we must now do (follow-up issues), and how we would know this was wrong.

## Evidence (optional)
Eval results, benchmarks, links to official docs consulted (with access date).
```

### 14.2 Session summary template (`worklog/YYYY-MM.md`)

```markdown
## YYYY-MM-DD — Session <n> (<agent/human>)
- Start / end (UTC): HH:MM – HH:MM  (duration: Xh Ym)
- Milestone / issue: M?, #?
- Goal:
- Done:
- PRs: #
- Decisions: ADR-NNNN (or "none")
- Problems / blockers:
- Questions for Owner:
- Next session should:
```

### 14.3 PR template (`.github/PULL_REQUEST_TEMPLATE.md`)

```markdown
## Milestone
<!-- Which milestone in GOAL.md does this move, and what shows that it did? Or "upkeep". If neither, don't build it. -->

## What and why
<!-- 2–5 sentences. Link the issue. -->

## How
<!-- Key implementation notes; anything a reviewer could miss. -->

## Decisions
<!-- ADR-NNNN created/followed, or "none". -->

## Testing
<!-- What you ran, and what new tests cover. -->

## Checklist
- [ ] CI green
- [ ] Tests added/updated; coverage thresholds met
- [ ] Docs updated (README / architecture / data-model / api / runbooks / .env.example as relevant)
- [ ] No secrets or identifying information (DEVELOPER_PLAN §2.2)
- [ ] Numbers invariant respected (no model-produced prices/totals)
- [ ] Migrations are expand/contract and round-trip cleanly (if any)
- [ ] Eval summary attached (if prompts/profiles/models/orchestrator changed)

## Worklog
<!-- Session summary if it couldn't be written to the private worklog. -->
```

### 14.4 Automated reviewer checklist (used in `review.yml`)

The Claude reviewer must check, and comment on, each of these:

1. **Secrets and anonymity:** any key, token, credential, personal or company name, email, domain, hostname, IP or real-looking customer data in code, tests, docs, commit messages or fixtures.
2. **Numbers invariant:** any path where a model-produced number could reach the user or the database; any monetary value accepted as a tool input from the model.
3. **Engine purity:** I/O, clock, randomness or database access inside `estimator.engine`; `float` used for money.
4. **Migrations:** expand/contract compliance, a working downgrade, compatibility with app version N−1.
5. **Pinning:** unpinned actions, images or dependencies; any use of `latest`.
6. **Dependencies:** new packages without justification; any LLM gateway or proxy library.
7. **Security:** authentication on new endpoints, input validation, SQL built from strings, a widened network exposure, secrets reachable from jobs that run untrusted code.
8. **Tests and docs:** missing tests for changed behaviour, missing doc or `.env.example` updates, a missing ADR where §12.2 requires one.
9. **Scope:** changes beyond the PR's stated purpose, or that move no step in `GOAL.md`. Suggest splitting or dropping them.

The reviewer is advisory. The Owner makes the final decision.
