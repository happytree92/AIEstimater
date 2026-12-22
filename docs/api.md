# API

`estimator-api` serves four groups of endpoints. Only `open-webui` can reach it in production; it publishes no host port (DEVELOPER_PLAN §3.1).

| Group | Endpoints | Auth | Status |
|---|---|---|---|
| Health | `GET /healthz`, `GET /readyz` | none | available |
| OpenAI-compatible | `GET /v1/models`, `POST /v1/chat/completions` | internal bearer key | available |
| Estimate preview | `POST /v1/estimates/preview` | internal bearer key | stateless |
| Admin | ingest and review | to be decided | M4 |

Interactive docs (`/docs`, `/openapi.json`) are served only when `ESTIMATOR_ENV=dev` (DEVELOPER_PLAN §7.8).

Every response carries an `X-Request-ID` header. The same ID appears as `request_id` on every log line written while serving that request, so a user report can be matched to the logs.

An unhandled error returns `500` with a generic body in the OpenAI error shape (`{"error": {"message": "Internal server error. Reference: <request_id>.", "type": "server_error", "code": "internal_error", ...}}`), still with `X-Request-ID`. Nothing about the cause reaches the client.

The crash report is one `unhandled_error` log line with:
- `request_id`, `method`, `path`, the matched `route` (for example `/v1/chat/completions`), `status` and `duration_ms`;
- `exc_type` and the traceback as structured data (file, line and function per frame). The traceback has no frame locals and no exception messages or notes, because those can quote input or a provider's response;
- any safe identifiers the handler put in `request.state.log_context`, such as the chat profile. Only a dict is used, and keys that would replace the report's own fields (`request_id`, `method`, `route` and so on) are ignored, so a handler mistake can't break the report or the 500.

Headers, bodies and prompt text are never in it.

## Health

### `GET /healthz`

Liveness: answers while the process can serve requests. No dependencies are checked.

```json
{"status": "ok"}
```

### `GET /readyz`

Readiness: runs every registered check. Returns `200` when all pass and `503` when any fails. A check's value is `ok` or a short reason that never contains secrets or connection details.

```json
{"status": "not_ready", "checks": {"database": "unreachable", "profiles": "ok"}}
```

Registered checks:

| Check | Fails when |
|---|---|
| `profiles` | No enabled profile |
| `database` | `SELECT 1` fails (5-second connect timeout) |
| `migrations` | The schema is unmigrated or behind this code's head revision. A newer, unknown revision counts as ready: that is the rollback case (ADR-0021). |

## OpenAI-compatible endpoints

### Authentication

Every `/v1/*` request needs `Authorization: Bearer <ESTIMATOR_API_KEY>`. The key is compared in constant time. A missing or wrong key returns `401` with `WWW-Authenticate: Bearer`.

### Errors

Errors under `/v1/` use the OpenAI format, so Open WebUI can display them:

```json
{"error": {"message": "Invalid or missing API key.", "type": "authentication_error", "param": null, "code": "invalid_api_key"}}
```

Invalid request bodies return `400` with `code: "invalid_request"` and `param` set to the first offending field. Submitted values are never echoed back.

### `GET /v1/models`

Lists every enabled profile as a model (ADR-0008, `docs/prompts-and-profiles.md`).

```json
{
  "object": "list",
  "data": [
    {"id": "estimator", "object": "model", "created": 1797022000, "owned_by": "estimator", "name": "Estimator"},
    {"id": "estimator-tasks", "object": "model", "created": 1797022000, "owned_by": "estimator", "name": "Estimator (background tasks)"}
  ]
}
```

`created` is the time profiles were loaded (Unix seconds).

## Logging

Logs are JSON lines on stdout. Each has `event`, `level`, `logger` and `timestamp` (ISO 8601, UTC). Each request produces one `request` event with `method`, `path`, `status`, `duration_ms` and `request_id`. Probe requests (`/healthz`, `/readyz`) log at debug level only. Request and response bodies, headers and query strings are never logged.

### `POST /v1/chat/completions`

Runs one turn of a chat against the profile named by `model` (ADR-0022). The model always streams from the provider; the client chooses `stream: true` (SSE) or `stream: false` (one JSON body).

**What is read from the request**

| Field | Use |
|---|---|
| `model` | Profile id. An unknown or disabled profile returns `404` `model_not_found`. |
| `messages` | Only `user` and `assistant` **text** is kept. Consecutive same-role turns are merged. The conversation is trimmed to start and end with a user turn. No user text left: `400` with `param: "messages"`. |
| `stream` | `true` for server-sent events. |
| `stream_options.include_usage` | Adds a final usage chunk to the stream. |

**What is ignored, by design (§7.1):** client `system`/`developer` messages, `tools`, `tool_calls`, `role: "tool"` results, images, `temperature`, `top_p`, `max_tokens`, `seed`, `stop`, `response_format`, `reasoning_effort` and any unknown field. The profile alone decides the system prompt, model, `max_tokens` and `effort`.

**Headers recorded (if present and safe):** `X-OpenWebUI-User-Id` → `llm_calls.user_ref`, `X-OpenWebUI-Chat-Id` → `llm_calls.conversation_ref`. Other forwarded headers, such as the user's name and email, are not stored.

**Non-streaming response**

```json
{
  "id": "chatcmpl-…", "object": "chat.completion", "created": 1797026126, "model": "estimator",
  "choices": [{"index": 0, "message": {"role": "assistant", "content": "…"}, "finish_reason": "stop"}],
  "usage": {"prompt_tokens": 42, "completion_tokens": 6, "total_tokens": 48}
}
```

**Streaming response** (`Content-Type: text/event-stream`): one `chat.completion.chunk` per text delta. The first chunk carries `"role": "assistant"`. A final chunk has an empty `delta` and the `finish_reason`. An optional usage chunk has `choices: []`. The stream ends with `data: [DONE]`.

**`finish_reason`:** `stop` (finished), `length` (hit the profile's `max_tokens`), `content_filter` (the model declined; the text then ends with a short note asking the user to rephrase).

**Currency amounts written by the model are removed** (numbers invariant, plan §7.4; ADR-0022, D-037). Until the M5 pricing engine exists, every number in a block (paragraph, list or table) that mentions money is replaced with `[number removed]`, and so is every number in the next block if that block ends with a colon ("**Costs:**"). A heading that mentions money covers its section up to the next heading of the same or a higher level, sub-headings included. A money mention is a currency symbol, code or name (`$`, `€`, `USD`, "dollars", "yen"), or a price word such as "cost", "price", "total", "rate", "fee" or "amount"; "CAD" and "RUB" count only in upper case next to a number. So `$1,200`, `1,200 US dollars`, "Total: 4,800" and the cells of a table headed "Cost ($)" are all removed, while "2 coats over 5,000 sq ft" and "the CAD drawing shows a 12 m wall" are kept. In money context, list numbering at a line start becomes `1.`, so lists still render 1, 2, 3. Amounts written as words, numeral symbols, and bare figures in a block with no money mention are not caught; ADR-0022 lists every gap. In a stream, a block that contains a number is held until it ends or mentions money (at most 2,000 characters, after which it is treated as money), so a chunk boundary can't split an amount past the guard.

**Errors**

| When | Non-streaming, or before any text was streamed | After text was streamed |
|---|---|---|
| Provider rate limit (after SDK retries) | `429` `upstream_rate_limited` | `data: {"error": …}` then `[DONE]` |
| Provider unavailable or unreachable | `502` `upstream_unavailable` / `upstream_connection` | same, in-stream |
| Provider rejected the request | `502` `upstream_rejected` | same, in-stream |
| Provider rejected our key | `502` `upstream_auth` | same, in-stream |
| Profile `limits.request_timeout_s` exceeded | `504` `upstream_timeout` | same, in-stream |
| Any other error (a bug) | `500` `internal_error`: a generic body whose message names the request ID, plus `X-Request-ID` and an `unhandled_error` crash report | `data: {"error": {"type": "server_error", "code": "internal_error", …}}` then `[DONE]`, plus a `chat_stream_error` crash report |

Messages are generic. Provider error text is never passed to the client; the exception class goes to the logs and `llm_calls.error_type`.

**Recording:** every call writes one `llm_calls` row, whether it ends `ok`, `refusal`, `error`, `timeout` or `cancelled` (the client went away before `[DONE]`). It also writes one `chat_completion` log line with status, latency, time to first token, token count and served model, but never content.

**Not enforced yet:** `limits.max_input_tokens` and `limits.max_tool_iterations`, which arrive with the tool loop in M5. M5 also narrows the numbers guard to numbers that differ from the engine output (§7.4).

## Internal estimate preview

`POST /v1/estimates/preview` uses the existing server-side bearer key.
Never send that key to a browser or expose this operation as a model tool.
The API does not save, export or send the estimate anywhere.

Synthetic request with an explicit tax rate and shared hourly rate:

```json
{
  "tax_percent": "5",
  "hourly_rate": "80",
  "lines": [
    {"line_id":"p1","description":"Demo part","kind":"part","quantity":"2","taxable":true,"unit_cost":"10","markup_percent":"25"},
    {"line_id":"l1","description":"Demo installation","kind":"labour","quantity":"1.5","taxable":true,"hours_confirmed":true}
  ]
}
```

Expect a subtotal of 145.00, tax of 7.25 and total of 152.25. Decimal
results are strings. Each line returns its ID, pricing basis, unit price,
amount and any issues. The estimator can edit and resubmit the draft.

Use one to 500 lines with distinct IDs. For part, fee, service or material,
provide `unit_price` directly or `unit_cost` and `markup_percent`. An
explicit selling price may retain cost but excludes markup. Labour uses
the common rate. Customer-supplied lines use `customer_supplied` and
always contribute zero. Neither accepts individual prices. Set `taxable`
on every line. Missing decisions yield HTTP 200 and null totals. Invalid
inputs or overflow yield HTTP 400. See [rounding rules](data-model.md).

## Workspace conversation

The workspace conversation POST accepts an optional boolean
`public.component_review` (default false). OpenAI can request one additional
call for sanitized inventory and approved invoice categories. The response
includes `turn.activity`, `turn.reviewed` and per-item `reasons`. Older
turns may omit these fields. The approval and generation checks still apply.

## Invoice review editions

Admin requests under the workspace API can supply an invoice `categories`
array to `POST /pairs` with confirmation. Use one entry per invoice line.
Valid values are `unknown`, `part`, `material`, `hours`, `service` and `fee`.

- `GET /pairs/{key}/extract?version=N` previews the original documents.
- `PUT /pairs/{key}` accepts the current version, categories and a complete
  confirmation with a nonempty note. Withdraw approval before editing.
- `GET /pairs/{key}/previous` returns one archived review. Pass its cursor
  as `before` for the next older review. These three endpoints require admin.

Use the version from approval detail. Refresh on 409. Suggestions include
an edition. Submit `pairs` as objects containing `id` and `edition` for
draft creation and updates. A legacy integer denotes the original edition.

Each estimate and invoice line has `description`, `quantity`, `amount` and an
optional `item` (up to 160 characters): the printed item name or part number.
Quantity may be zero. Lines saved earlier have no `item`.
A preview can return blank quantities or amounts, and `check`, a list of notes
for the review. `check` is ignored and never stored if you send it back.

## Workspace history checks

`POST /checks` accepts `query`, `scope` and an optional `vehicle` (up to
160 characters). With a vehicle, only approved pairs whose label matches it
are returned. See the [matching limits](workspace.md#check-quantities-and-fitment).
Without one, the work alone decides, as in earlier versions.
`POST /suggest` applies the same filter with its required `vehicle`. In
both, `unmatched` and `increases` omit invoice rows classified as `fee`.

## Markup and card fee

`PUT /settings` (admin) accepts `markup_percent` and `card_fee`, an object with
`percent` (above 0, up to 100), `base` (`total` or `subtotal`) and `taxable`.
Omitting either keeps its value and `null` clears it. A document may carry its
own `card_fee`. Totals then include `card_fee`. The model never sets either.

## Quotes in the chat

A profile that lists `tools` runs a tool loop behind `POST /v1/chat/completions`
(ADR-0039). The response format is unchanged. The model's reply comes first,
then the quote as a Markdown table drawn by the app. Quotes need the
`X-OpenWebUI-Chat-Id` header, which Open WebUI sends when
`ENABLE_FORWARD_USER_INFO_HEADERS` is on. A chat over the profile's
`max_input_tokens` returns 400 with `context_length_exceeded`. Each model call
writes its own `llm_calls` row with the same request ID.
