# Open WebUI: pinned version notes

These are facts about the pinned Open WebUI release that `estimator-api` and the Compose files depend on. They were checked against the release's own source, not from memory (DEVELOPER_PLAN §8.2 says **verify**). Re-check every item when upgrading Open WebUI (`docs/runbooks/upgrade-open-webui.md`, M3) and re-record the contract fixtures.

- **Version:** 0.14.0, released 2026-12-07.
- **Image:** `ghcr.io/open-webui/open-webui:v0.14.0@sha256:91698f9fdb11b70a07db780f95a1d4dd06ffdfa36a0830424bb0ff4312e12c10`. This is the multi-arch index, covering linux/amd64 and linux/arm64. Floating tags such as `latest` and `main` point elsewhere.
- **Source checked:** the `open-webui` 0.14.0 wheel on PyPI and the Dockerfile at tag v0.14.0. Checked 2026-12-11.

## Container

- Python 3.12. Listens on port 8080. Runs as root by default. Data lives in `/app/backend/data`.
- Health check: `GET /health` returns `{"status": true}`. `/ready` also checks the database.
- `WEBUI_SECRET_KEY` **must be set explicitly**. Otherwise the start script generates one at `/app/backend/.webui_secret_key`, outside the data volume, so sessions break on every container rebuild.

## Configuration persistence (important)

Settings are stored in a key/value `config` table. With `ENABLE_PERSISTENT_CONFIG=true`, which is the default, an environment value applies only on first start; after that the database value wins. **Set `ENABLE_PERSISTENT_CONFIG=false`** so environment variables, and therefore git, stay authoritative (plan §8.2). OAuth settings always come from the environment (`ENABLE_OAUTH_PERSISTENT_CONFIG` defaults to false).

## Variables we set (and why)

| Variable | Value | Why / default |
|---|---|---|
| `ENABLE_PERSISTENT_CONFIG` | `false` | Environment (git) stays authoritative |
| `DEFAULT_PROMPT_SUGGESTIONS` | JSON list of `title` (two lines) and `content` | The examples on the start screen. Invented shop jobs instead of Open WebUI's own |
| `WEBUI_SECRET_KEY` | secret | Required; see above |
| `DATABASE_URL` | `postgresql://…/openwebui` | Default is SQLite in the data dir |
| `ENABLE_OPENAI_API` | `true` | Our only connection |
| `OPENAI_API_BASE_URLS` | `http://estimator-api:8000/v1` | `;`-separated. An empty value defaults to api.openai.com, so always set it |
| `OPENAI_API_KEYS` | `ESTIMATOR_API_KEY` value | Sent as `Authorization: Bearer` |
| `ENABLE_OLLAMA_API` | `false` | Default **true** |
| `SYSTEM_MODEL_EXTERNAL` | `estimator-tasks` | **Renamed** from `TASK_MODEL_EXTERNAL` (old name still read as a fallback). Routes title, tag and follow-up calls to the cheap profile |
| `ENABLE_TITLE_GENERATION` / `ENABLE_TAGS_GENERATION` / `ENABLE_FOLLOW_UP_GENERATION` | Owner's choice | Default true. They use the task model |
| `ENABLE_AUTOCOMPLETE_GENERATION` | `false` | Default false |
| `ENABLE_SEARCH_QUERY_GENERATION` / `ENABLE_RETRIEVAL_QUERY_GENERATION` | `false` | Default true; not used |
| `ENABLE_COMMUNITY_SHARING` | `false` | Default **true** |
| `ENABLE_CODE_EXECUTION` / `ENABLE_CODE_INTERPRETER` | `false` | Default **true**; runs code |
| `ENABLE_WEB_SEARCH` / `ENABLE_IMAGE_GENERATION` | `false` | Default false |
| `DEFAULT_MODEL_METADATA` | `{"capabilities":{"builtin_tools":false}}` | Built-in tools are on by default and are sent as `tools` on every chat |
| `ENABLE_FORWARD_USER_INFO_HEADERS` | `true` | Sends `X-OpenWebUI-User-Id` (and Name, Email, Role) and `X-OpenWebUI-Chat-Id`. We record only the user ID and chat ID |
| `ENABLE_SIGNUP` | dev: `true` (first user becomes admin); prod: `false` + Entra ID (M3) | Default true |
| `DEFAULT_USER_ROLE` | `pending` | Default `pending` |
| `ENABLE_PLUGINS` | `false` | Master switch: when false, `ENABLE_TOOLS`, `ENABLE_FUNCTIONS` and `ENABLE_TOOL_SERVERS` are all off (server-side Python and tool servers; each defaults true) |
| `OFFLINE_MODE` | `true` | No Hugging Face downloads or version checks. The image already has telemetry off (`SCARF_NO_ANALYTICS`, `DO_NOT_TRACK`, `ANONYMIZED_TELEMETRY=false`) |
| `DEFAULT_MODELS` | `estimator` | Preselected model |
| `WEBUI_URL` | `http://localhost:3000` in dev | Required for OAuth in production |

Variables that **no longer exist** in 0.14.0:
- `ENABLE_DIRECT_CONNECTIONS` and `USER_PERMISSIONS_FEATURES_DIRECT_TOOL_SERVERS`, removed in 0.13.4 when "Tether" replaced them.
- `ENABLE_EVALUATION_ARENA_MODELS`, removed in 0.13.5.
- `ENABLE_API_KEY`: the real name is `ENABLE_API_KEYS`, which defaults to false.

`BYPASS_MODEL_ACCESS_CONTROL` defaults to false. Non-admin users then see a connection model only after an admin grants access. Production access is set up in M3 (`docs/runbooks/user-access.md`).

## What Open WebUI sends to `estimator-api`

**Model list:** `GET {base}/models` with the bearer key. It reads `id` and `name`, overwrites `owned_by`, and keeps all other fields.

**Chat:** `POST {base}/chat/completions`, `stream: true`. The body can include fields we must accept and ignore:
- `temperature`, `top_p`, `max_tokens`, `seed`, `stop`
- `logit_bias`, `response_format`, `reasoning_effort`
- custom parameters
- `tools`, when built-in tools are on
- `stream_options: {"include_usage": true}`, only when the model's `usage` capability is set

`metadata` is stripped before sending. Messages can contain:
- `system`, only from model or user system prompts, RAG context and similar;
- `assistant` messages with `tool_calls`, and `role: "tool"` items;
- content as a string or as a list of parts.

A streaming response is recognised only if its `Content-Type` contains `text/event-stream`.

**Background tasks** (title, tags, follow-ups, queries): the same endpoint, sent to the task model (`SYSTEM_MODEL_EXTERNAL`). The body is `{model, messages: [{role: "user", content: <template>}], stream: false}`, and the template starts with `### Task:` and asks for JSON. The task type isn't in the body; if needed, a header template such as `{{TASK}}` in `OPENAI_API_CONFIGS` can carry it.

**Avoid model ids starting with `o<digit>` or `gpt-5`**: Open WebUI rewrites the request for those (for example `max_completion_tokens`, and the `developer` role).

## Verified at runtime (2026-12-11, local stack)

- Started healthy on PostgreSQL, with tools and functions disabled ("Tools and Functions are disabled, skipping their dependencies").
- The first sign-up became admin. The model list showed `estimator` and `estimator-tasks`; `owned_by` was overwritten to `openai`.
- Chats via `POST /api/chat/completions` reached `estimator-api` with `X-OpenWebUI-User-Id` and the other user headers. Title, tags and follow-up requests (`/api/v1/system_model/*/completions`) went to `estimator-tasks`, as one user message starting `### Task:`.
- With `DEFAULT_MODEL_METADATA` disabling built-in tools, no `tools` field was sent.
- The recorded requests are in `tests/contract/fixtures/`.

## Open risk: "Tether" user-added models

Since 0.13.4, the Tether feature lets a signed-in user add their own models from a desktop app. We found **no setting that disables it**. Users could therefore reach models other than `estimator-api` through Open WebUI, which weakens ADR-0008 ("the only model connection is estimator-api"). This must be assessed before production (M3 hardening, `docs/security.md`). Options include network egress rules for the `open-webui` container, a version that predates Tether, or an upstream setting if one appears. **Owner decision.**
