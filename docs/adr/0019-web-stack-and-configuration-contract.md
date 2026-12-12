# ADR-0019: Web stack dependencies and the configuration contract

- Status: Accepted
- Date: 2026-12-11T21:25Z
- Decided by: Agent-proposed; accepted when PR #9 was merged (`5e62bcc`, 2026-12-12, by the reviewer session with the Owner's go-ahead, D-039)
- PR: #9 (squash commit `5e62bcc`)

## Context

M1 starts the API (DEVELOPER_PLAN §10). The plan already chooses FastAPI + Uvicorn, `pydantic-settings` and `structlog` (§6, ADR-0004). Three things are still open: the exact versions and extras, how environment variables are named, and what the logs look like. The environment-variable names are a public contract: changing them breaks every deployment, and the plan treats that as a MAJOR version change (§9.2).

## Options considered

Uvicorn install:
1. **Plain `uvicorn`.** Pure Python on asyncio and h11. Cons: slower than the native extras, which doesn't matter for a handful of users.
2. **`uvicorn[standard]`.** Adds uvloop, httptools, watchfiles, websockets and python-dotenv. Cons: more native packages to pin and patch for no measurable gain at this size.

Environment-variable names:
1. **One `ESTIMATOR_` prefix for everything the app reads**, except the provider key, which keeps its standard name `ANTHROPIC_API_KEY`. Pros: our variables are obviously ours, and the provider key is where operators expect it. Cons: one exception to remember.
2. Unprefixed names (`DATABASE_URL`, `LOG_LEVEL`). Cons: they collide with other containers' variables in a shared Compose file.

Access logging:
1. **Our own request-log middleware**, which writes one JSON event per request with a request ID, and turns off Uvicorn's access log. Pros: consistent JSON, and the request ID links log lines to user reports. Cons: about 40 lines of code.
2. Uvicorn's access log. Cons: plain text, no request ID, and it logs query strings.

## Decision

- **Runtime dependencies:**

| Package | Version | Licence | Why |
|---|---|---|---|
| fastapi | 0.167.0 | MIT | HTTP API (plan §6) |
| uvicorn | 0.56.0 | BSD-3-Clause | ASGI server, plain install (plan §6) |
| pydantic-settings | 2.16.4 | MIT | Settings from environment variables, failing fast (plan §6) |
| structlog | 26.1.0 | MIT OR Apache-2.0 | JSON logging (plan §6) |

- **Dev dependency:** `httpx2` 2.18.1 (BSD-3-Clause), the HTTP client the Starlette 1.x test client is built on. Starlette still falls back to the older `httpx` package, but with a deprecation warning, which our `filterwarnings = error` setting turns into a test failure. Provenance is under Evidence.
- **Configuration contract:**
  - Every variable the app reads uses the `ESTIMATOR_` prefix. The provider key will be `ANTHROPIC_API_KEY`, added with the chat endpoint.
  - The app reads only process environment variables, never a `.env` file. Compose or the shell provides them.
  - Defaults are production-safe: `ESTIMATOR_ENV` defaults to `prod`, which hides `/docs`.
  - An invalid or missing required value stops startup with a validation error.
  - Secrets use pydantic's `SecretStr`, so they are masked when settings are printed or logged.
  - Every variable is documented in `.env.example`. Renaming one or changing its meaning is a breaking change (MAJOR).
- **Logging contract:** JSON lines on stdout with `event`, `level`, `logger` and a UTC ISO 8601 `timestamp`. Every request gets a `request_id`, which is returned in the `X-Request-ID` header. There is one `request` event per request; `/healthz` and `/readyz` are logged at debug level. Bodies, headers and query strings are never logged.
- **Start command:** `uvicorn estimator.api.app:create_app --factory`. M2 wraps this in the image entrypoint (`MODE=api`).

## Consequences

- Easier: operators can recognise every setting by its prefix, a bad configuration fails at startup rather than mid-request, and logs can be parsed without guessing.
- Harder: each new setting needs an `.env.example` entry in the same PR, and renaming one needs a MAJOR release.
- Follow-up: PR B adds `ESTIMATOR_API_KEY` and `ESTIMATOR_CONFIG_DIR`, PR C adds `ESTIMATOR_DATABASE_URL`, and PR D adds `ANTHROPIC_API_KEY`.
- How we would know this was wrong: plain Uvicorn becomes a measurable bottleneck (it won't at this scale), or operators keep confusing the prefixed and unprefixed variables.

## Evidence

- PyPI, checked 2026-12-11: fastapi 0.167.0 (2026-12-10), uvicorn 0.56.0 (2026-12-07), pydantic-settings 2.16.4 (2026-12-03), structlog 26.1.0 (2026-06-06), httpx2 2.18.1 (2026-12-07). All pure Python. CPython 3.15 is supported through the pinned pydantic-core wheels (ADR-0017).
- Starlette 1.10.0 raises `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead`. Our pytest setting `filterwarnings = error` turns that into a failure.
- `httpx2` provenance, checked 2026-12-12 (automated reviewer finding, round 1):
  - Starlette 1.10.0's own `starlette/testclient.py` imports `httpx2` first (`import httpx2 as httpx`) and falls back to `httpx` only with the warning above. Its package metadata lists `httpx2>=2.0.0` in the `full` extra, and its README names `httpx2` as the `TestClient` requirement.
  - PyPI: `httpx2` 2.18.1 ("The next generation HTTP client.") and its dependency `httpcore2` 2.18.1 both give their source as the `pydantic/httpx2` repository on GitHub, under BSD-3-Clause. The third locked package, `httpx2-jsfetch` 1.0, is an optional Pyodide transport from the same family, also BSD-3-Clause.
  - `uv.lock` resolves all three from `https://pypi.org/simple`, with hashes.
  - Alternative considered: keep `httpx` and add a `filterwarnings` exception for the deprecation. Rejected, because it pins tests to a path Starlette has deprecated.
- **Decision on `httpx2` (Owner asked the agent to research and decide, 2026-12-12): keep it.**
  - The official Anthropic SDK that the plan requires (`anthropic` 2.20.0, plan §6, added in PR D) depends on `httpx2>=2.0.0,<3` at runtime. Dropping `httpx2` would mean dropping the SDK.
  - FastAPI 0.167.0 lists `httpx2>=2.0.0` in its `standard` and `all` extras, next to the older `httpx`.
  - PyPI shows 29 releases of `httpx2` and `httpcore2` since 2026-05-11, the latest on 2026-12-07, each with a changelog in the same source repository.
  - Not checked: the maintainers' identities beyond PyPI's project links. GitHub access in the agent's environment is limited to this repository. The registry, lockfile and two independent dependents (the Anthropic SDK and FastAPI) agree.
- Local run: all logs, including Uvicorn's own, come out as JSON, and `/docs` returns 200 only with `ESTIMATOR_ENV=dev`.
