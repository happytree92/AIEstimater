# ADR-0023: Container image and the local development stack

- Status: Accepted
- Date: 2026-12-11T22:45Z
- Decided by: Agent-proposed; accepted when PR #13 was merged (`e678d82`, 2026-12-12, by the reviewer session with the Owner's go-ahead, D-039)
- PR: #13 (squash commit `e678d82`)

## Context

The M1 Definition of Done is `docker compose up` → chat with "Estimator" in Open WebUI → streamed reply → row in `llm_calls`, with contract fixtures recorded (DEVELOPER_PLAN §10). The plan's rules apply:
- one image with a `MODE` switch (§5.1, finished in M2);
- images pinned by digest (§2.3);
- separate Docker networks where practical (§8.1);
- no published host ports in production (§3.1);
- Open WebUI hardened (§8.2);
- contract tests replaying *recorded* Open WebUI requests (§7.1).

## Options considered

Installing dependencies in the image:
1. **uv from its official image, pinned by digest, then `uv sync --locked --no-dev --no-editable` into `/opt/venv` in a build stage.** Only the venv and the example config are copied into a clean runtime stage. Pros: the same lockfile as development and CI, and a small runtime with no build tools. Cons: two stages.
2. `pip install` from an exported requirements file. Cons: a second dependency format to keep in sync with `uv.lock`.

Recording contract fixtures:
1. **A small standard-library recording proxy between Open WebUI and the API** (`scripts/record_openwebui_requests.py` and the `compose.record.yaml` overlay). A `drive` mode generates chats and background tasks through Open WebUI's own HTTP API. Pros: it records exactly what Open WebUI sends; nothing is added to the app; it can be repeated on every upgrade. Cons: the requests come from Open WebUI's API rather than a clicking browser, which can differ in fields such as `chat_id`.
2. Hand-written fixtures based on reading Open WebUI's source. Cons: not "recorded" as the plan requires, and easy to get wrong.
3. Request logging inside the API. Cons: more surface in production code for a test-only need.

## Decision

- **Image** (`Dockerfile`):
  - two stages, using option 1 above;
  - base `python:3.15.3-slim` and `ghcr.io/astral-sh/uv:0.13.14`, both pinned by digest;
  - runs as uid 10001 (non-root);
  - `HEALTHCHECK` on `/healthz` using Python's standard library (the slim image has no curl);
  - the default command is the API server.
- **`.dockerignore`** uses an allowlist (`pyproject.toml`, `uv.lock`, `README.md`, `src/`, `profiles/`, `prompts/`). `.env`, `.git`, data and caches can't leak into the image.
- **Development stack** (`compose.yaml`): `postgres` (pgvector 1.0.0 on PostgreSQL 18.7), one-shot `migrate`, `estimator-api`, and `open-webui` 0.14.0. Every image is pinned by version and digest.
  - Networks: `app` (Open WebUI ↔ API) and `data` (`internal: true`, so the database has no route out).
  - Dev-only ports bind to `127.0.0.1`.
  - The database init script creates one owner role per database. Production roles come in M3.
- Secrets come from a git-ignored `.env`, used only for Compose's variable substitution. Each required value fails fast with `${VAR:?…}`.
- **Open WebUI** settings follow `docs/open-webui.md`:
  - the environment stays authoritative (`ENABLE_PERSISTENT_CONFIG=false`);
  - `estimator-api` is the only connection;
  - background tasks go to `estimator-tasks`;
  - built-in tools, plugins, code execution, web search, image generation and community sharing are off;
  - `OFFLINE_MODE` is on;
  - user and chat IDs are forwarded.
- **Contract fixtures** are recorded with option 1 and stored in `tests/contract/fixtures/` with credentials and personal headers redacted.
  - `meta.json` names the Open WebUI version; a test fails if `compose.yaml` pins a different one.
  - The contract tests replay every fixture against the app and check:
    - each request is accepted;
    - the client's prompt and parameters are ignored;
    - tasks go to `estimator-tasks`.

## Consequences

- Easier: one command starts the whole product locally. An Open WebUI upgrade that changes requests shows up as failing contract tests.
- Harder: running the stack needs a real `ANTHROPIC_API_KEY`. There is no built-in fake provider, on purpose. Image builds behind a TLS-intercepting proxy need the proxy's CA passed as a build secret, which the HANDOFF notes describe for the cloud container.
- Follow-up:
  - M2: the `MODE` entrypoint, image build and scan in CI, publishing, signing.
  - M3: the production Compose file in the deploy repo (no host ports, `edge` network for Newt, roles per §8.1, egress limits for Open WebUI, Entra ID sign-in).
  - Re-record the fixtures from a real browser session once someone uses the UI.
- How we would know this was wrong: the contract tests keep passing while real UI chats fail. That would mean the API-driven recordings miss fields the browser sends.

## Evidence

Checked locally on 2026-12-11, with a stand-in for the Anthropic API because no key was available:
- Image: builds; runs as uid 10001; Python 3.15.3; the package and migrations are present; no dev tools.
- `docker compose up`: postgres healthy, migrate exited 0, API `/readyz` green (profiles, database, migrations), Open WebUI healthy on PostgreSQL with tools and functions disabled.
- Through Open WebUI's API: sign-up made the first account admin. Open WebUI listed `estimator` and `estimator-tasks`.
- A streamed chat with `estimator` returned the reply and wrote an `llm_calls` row with the user ID. A title request went to `estimator-tasks` (Haiku) and was recorded.
- Six fixtures recorded: models, chat, chat-stream, title, tags, follow-ups. Contract tests: 17 pass.
- Image digests (pulled 2026-12-11):
  - `python:3.15.3-slim` = `3.15-slim` = `sha256:b70a7fb3…`
  - `pgvector/pgvector:1.0.0-pg18` = `pg18` = `sha256:63e9cea0…`
  - `ghcr.io/astral-sh/uv:0.13.14` = `sha256:c27ad011…`
  - `ghcr.io/open-webui/open-webui:v0.14.0` = `sha256:91698f9f…` (matches the research in `docs/open-webui.md`)
