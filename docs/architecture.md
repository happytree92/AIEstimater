# Architecture

This page shows what exists today. The target design is in [DEVELOPER_PLAN §3](DEVELOPER_PLAN.md#3-architecture), and decisions are in the [ADRs](adr/). Keep the diagrams current (§12.1).

The [estimate workspace](workspace.md) is opt-in alongside Open WebUI. FastAPI serves the UI and its session-authenticated routes. PostgreSQL stores settings, inventory, editable drafts and exported snapshots (ADR-0033). The stateless engine prices both previews and exports (ADR-0032). Only the explicit research action calls the model from this workspace. The local PDF reader and job history compare confirmed pairs (ADR-0034). Technical reference pages use the same local reader with a separate private table (D-064).

## Local development stack (`compose.yaml`)

```mermaid
flowchart LR
  B[Browser] -- "localhost:3000" --> OW["open-webui :8080<br/>v0.14.0"]
  B -- "optional /workspace/ on localhost:8000" --> API
  Dev[curl / docs] -. "localhost:8000 (dev only)" .-> API
  subgraph app["network: app"]
    OW -- "OpenAI-compatible API<br/>Bearer ESTIMATOR_API_KEY" --> API["estimator-api :8000"]
  end
  subgraph data["network: data (internal, no internet)"]
    PG[("postgres 18 + pgvector<br/>DBs: estimator, openwebui")]
    M["migrate (one-shot)"]
  end
  API --> PG
  OW --> PG
  M --> PG
  API -- "HTTPS" --> A[Anthropic or OpenAI]
```

| Service | Image | Role | Started after |
|---|---|---|---|
| `postgres` | `pgvector/pgvector:1.0.0-pg18`, by digest | Two databases (`estimator`, `openwebui`), each with its own owner | — |
| `migrate` | `estimator:dev`, `MODE=migrate` | Runs `python -m estimator.db.migrate upgrade head`, then exits | postgres healthy |
| `estimator-api` | `estimator:dev`, `MODE=api` | `uvicorn estimator.api.app:create_app --factory` | migrate completed successfully |
| `open-webui` | `ghcr.io/open-webui/open-webui:v0.14.0`, by digest | Chat UI; its only model connection is `estimator-api` | api healthy, postgres healthy |

- **Networks.** `data` is `internal`: `postgres` and `migrate` have no route to the internet. `estimator-api` also joins `app` so it can reach Anthropic, and Open WebUI joins `app` to reach the API. Production adds an `edge` network for the Newt tunnel and publishes **no** host ports (ADR-0012). In dev, ports bind to `127.0.0.1` only.
- **Open WebUI settings** are in `compose.yaml` and explained in [`open-webui.md`](open-webui.md). Background calls (titles, tags, follow-ups) go to the `estimator-tasks` profile.

## Request flow (chat)

```mermaid
sequenceDiagram
  participant U as User (browser)
  participant OW as Open WebUI
  participant API as estimator-api
  participant DB as postgres
  participant AN as Anthropic
  U->>OW: message, model "Estimator"
  OW->>API: POST /v1/chat/completions (stream) + user/chat id headers
  API->>API: load profile; keep only user/assistant text
  API->>AN: messages.stream(model, system, messages, max_tokens, effort)
  AN-->>API: text deltas, then final message (usage, stop reason)
  API->>API: take out amounts the model wrote, mark what is not checked
  API-->>OW: SSE chunks, finish_reason, [DONE]
  API->>DB: INSERT llm_calls (profile hash, served model, tokens, status, …)
  OW-->>U: streamed answer
```

The `estimator` profile runs a tool loop between the model, the shop's records and the pricing engine. The app then draws the quote under the reply (DEVELOPER_PLAN §3.2, ADR-0039). The model never receives the shop's prices. `estimator.tools.prose` takes out every amount the model writes, and hours that nobody gave, and marks other numbers that nobody gave as "not checked" (ADR-0042).

Values from past jobs, and quantities the model picks, are suggested: they count in the total, marked, and there is no PDF until the owner accepts the quote in the chat or the workspace. `Document.for_customer` is the one gate before a PDF or a frozen export (ADR-0044).

## Code map

| Module | Responsibility | ADR |
|---|---|---|
| `estimator.settings` | Environment-only settings; fails at startup on bad values | 0019 |
| `estimator.api.app` | App factory: profiles, services, routers, middleware, lifespan | 0019 |
| `estimator.api.health` | `/healthz`, `/readyz` with a check registry | 0019, 0021 |
| `estimator.api.openai_compat` | `GET /v1/models` | 0008, 0020 |
| `estimator.api.chat_completions` | `POST /v1/chat/completions` (SSE and JSON) | 0022 |
| `estimator.api.services` | Builds the database, recorder and LLM client; tests swap in fakes | 0021 |
| `estimator.orchestrator.profiles` | Profile schema, loader, SHA-256 | 0020 |
| `estimator.orchestrator.chat` | OpenAI → provider message conversion | 0022 |
| `estimator.orchestrator.llm` | The only code that calls Anthropic | 0022 |
| `estimator.orchestrator.openai_llm` | The chat on OpenAI, when there is no Anthropic key | 0040 |
| `estimator.tools.prose` | Takes amounts out of the model's sentences and marks what nobody checked | 0042 |
| `estimator.tools.agreed` | Whether the owner's words can be a yes to the quote | 0044 |
| `estimator.workspace.documents` | The quote: real and suggested values, accepting, and the gate before a PDF | 0042, 0044 |
| `estimator.orchestrator.numbers_guard` | The older filter, only for the workspace's assistant until milestone 4 | 0022 |
| `estimator.db` | Models, async sessions, migrations (`python -m estimator.db.migrate`) | 0021 |
| `estimator.observability` | JSON logging; the `llm_calls` recorder | 0019, 0021 |

## Container image

One image (`Dockerfile`) for every process mode (ADR-0023):
- **Base:** `python:3.15.3-slim`, pinned by digest.
- **Build:** dependencies from `uv.lock`, installed by uv 0.13.14 from its official image, also pinned by digest.
- **Runtime:** a non-root user (uid 10001), and a health check against `/healthz`.

- **Entrypoint:** `scripts/entrypoint.sh` (D-041). `MODE` selects the process: `api` (the default), `migrate`, or `worker` (exits with code 64 until the job queue arrives in M4). Arguments, if given, run instead (`docker run <image> python -c ...`). The process replaces the script, so it receives signals directly.

Releases are built for amd64 and arm64, attested and signed (`publish.yml`, ADR-0026).

### Workspace component review

The public research pass may request inventory and approved history tools.
The workspace filters those sources locally. A separate OpenAI pass can
review fixed component names without web tools. See ADR-0035. A changed
evidence set invalidates the refined answer. Pricing stays in the engine.

Invoice reprocessing reuses the bounded local reader. A preview makes no
writes. Correction and approval serialize on the reconciliation row.
Archived reviews remain in private events outside retrieval. See ADR-0037.
